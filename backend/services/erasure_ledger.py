"""Deník odvolání mimo databázi (SECOPS06, rozhodnutí Q23 A — vlna V5-B).

🗣️ Proč: obnova zálohy (``scripts/restore.sh``) dělá ``DROP DATABASE`` a
nahraje celou starou zálohu. Všechno, co se stalo PO záloze, je pryč — i to,
že někdo **odvolal souhlas s tréninkem** nebo si **smazal účet**. Tombstone
``training_suppressions`` žije v téže databázi, takže ho obnova smaže taky.

⭐ Řešení (Q23 A): malý **append-only** soubor MIMO databázi
(``<data>/erasure_ledger.jsonl``, vedle ``uploads/``). Kopíruje se se zálohou
na NAS (``scripts/backup.sh`` — předáno) a po obnově se **přehraje**
(``scripts/prehraj_denik_odvolani.py``): znovu vloží tombstony a zablokuje
obnovené smazané účty. ⛔ ``restore.sh`` se kvůli tomu NEBLOKUJE (DK10) —
jen varování + povinný krok.

Co v deníku JE: pseudonym (``gb-<hmac>``), čas, důvod, účel souhlasu.
⛔ Co v něm NENÍ: user_id, e-mail, jméno, žádná zdravotní data.

Zápis:
  * ⭐ až PO úspěšném commitu. Kdyby se zapsalo dřív a commit selhal,
    přehrání by po obnově zablokovalo účet, který se ve skutečnosti nesmazal.
  * ⛔ Nikdy neshodí operaci (odvolání / smazání už proběhlo). Selhání zápisu
    je ``logger.error`` (⇒ telemetrie / dohled) — ⛔ ne ticho (DK11).

Přehrání (:func:`prehrat_denik`):
  * pro každý pseudonym platí **poslední vůle** (odvolal → znovu udělil
    ⇒ nic; smazal účet ⇒ potlačit + zablokovat),
  * ⭐ výchozí režim je **nanečisto** (jen vypíše),
  * idempotentní (co už platí, nepřepisuje),
  * ⛔ nic NEMAŽE — obnovený smazaný účet jen zablokuje (``is_active=False``,
    připojení vypnutá, refresh tokeny odvolané); smazání je výslovný krok,
  * ⛔ neblokuje účet založený AŽ PO události (po obnově se čísla účtů
    mohou použít znovu ⇒ jiný člověk) — jen to ohlásí.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

VERZE_ZAZNAMU = 1
NAZEV_SOUBORU = "erasure_ledger.jsonl"

DUVOD_ODVOLANI = "consent_revoked"
DUVOD_SMAZANI_UCTU = "account_deleted"
DUVOD_ZNOVUUDELENI = "consent_regranted"

_UCEL_TRENINK = "model_training"


def cesta_deniku() -> Path:
    """``<data>/erasure_ledger.jsonl`` — rodič ``settings.upload_dir``.

    ⛔ ZÁMĚRNĚ bez vlastní proměnné prostředí: brána testů běží uvnitř
    produkčního kontejneru a conftest natvrdo přesměrovává jen ``UPLOAD_DIR``.
    Kdyby cesta šla přebít z ``.env``, testy by psaly „smazané účty" do
    OSTRÉHO deníku — se stejným pseudonymizačním klíčem, takže testovací
    účet č. 1 = skutečný účet č. 1 ⇒ přehrání by ho zablokovalo.
    ⭐ Ne uvnitř ``uploads/``: obnova archivu uploads ho nesmí přepsat starší
    kopií."""
    return Path(settings.upload_dir).parent / NAZEV_SOUBORU


def _cas_iso(cas: Optional[datetime]) -> str:
    cas = cas or datetime.now(timezone.utc)
    if cas.tzinfo is None:
        cas = cas.replace(tzinfo=timezone.utc)
    return cas.astimezone(timezone.utc).isoformat()


def zapis_udalost(
    subject_id: str,
    duvod: str,
    *,
    ucel: Optional[str] = None,
    cas: Optional[datetime] = None,
) -> bool:
    """Připíše jeden řádek. Vrací True/False — ⛔ nikdy nevyhodí výjimku.

    Volat AŽ PO commitu operace, kterou řádek dokládá."""
    zaznam = {
        "v": VERZE_ZAZNAMU,
        "at": _cas_iso(cas),
        "subject_id": subject_id,
        "reason": duvod,
        "purpose": ucel,
    }
    radek = (json.dumps(zaznam, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    cesta = cesta_deniku()
    try:
        cesta.parent.mkdir(parents=True, exist_ok=True)
        # O_APPEND: jeden krátký zápis = celý řádek (append-only, nic se nepřepisuje).
        fd = os.open(str(cesta), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
        try:
            os.write(fd, radek)
            os.fsync(fd)
        finally:
            os.close(fd)
        return True
    except Exception as e:  # noqa: BLE001 — operace už proběhla, deník ji nesmí shodit
        logger.error(
            "erasure_ledger.zapis_selhal",
            reason=duvod, error=type(e).__name__,
        )
        return False


def nacti_denik(cesta: Optional[Path] = None) -> tuple[list[dict], list[int]]:
    """Vrací (události, čísla vadných řádků). Vadný řádek se ⛔ nezahazuje
    potichu — volající ho vypíše."""
    cesta = Path(cesta) if cesta else cesta_deniku()
    udalosti: list[dict] = []
    vadne: list[int] = []
    if not cesta.exists():
        return udalosti, vadne
    with open(cesta, encoding="utf-8") as fh:
        for cislo, radek in enumerate(fh, start=1):
            if not radek.strip():
                continue
            try:
                z = json.loads(radek)
                at = datetime.fromisoformat(z["at"])
                if at.tzinfo is None:
                    at = at.replace(tzinfo=timezone.utc)
                if not isinstance(z.get("subject_id"), str) or not z.get("reason"):
                    raise ValueError("chybí subject_id / reason")
                z["_at"] = at
                z["_radek"] = cislo
                udalosti.append(z)
            except Exception:  # noqa: BLE001
                vadne.append(cislo)
    udalosti.sort(key=lambda z: (z["_at"], z["_radek"]))
    return udalosti, vadne


def _je_treninkova(z: dict) -> bool:
    if z["reason"] == DUVOD_SMAZANI_UCTU:
        return True
    return z.get("purpose") == _UCEL_TRENINK and z["reason"] in (
        DUVOD_ODVOLANI, DUVOD_ZNOVUUDELENI,
    )


async def prehrat_denik(
    db: AsyncSession,
    *,
    cesta: Optional[Path] = None,
    ostre: bool = False,
) -> dict:
    """Přehraje deník nad (obnovenou) databází.

    Vrací souhrn (seznamy pseudonymů / čísel účtů), ⭐ stejný nanečisto
    i ostře. Ostře zapíše a commitne; nanečisto nic nezapíše.
    """
    from models.training_suppression import TrainingSuppression
    from models.user import User
    from repositories.refresh_token_repo import RefreshTokenRepository
    from services.audit_service import AuditService
    from services.integrations_disconnect import disconnect_all_integrations
    from services.training_suppression import opakuj_nedokonceny_vymaz, suppress_subject
    from utils.pseudonym import pseudonymous_subject_id

    udalosti, vadne = nacti_denik(cesta)

    # poslední vůle per pseudonym (jen události, které se týkají datasetu)
    posledni: dict[str, dict] = {}
    smazani: dict[str, dict] = {}
    jine_odvolani: list[dict] = []
    for z in udalosti:
        if _je_treninkova(z):
            posledni[z["subject_id"]] = z
        if z["reason"] == DUVOD_SMAZANI_UCTU:
            smazani[z["subject_id"]] = z
        elif z["reason"] == DUVOD_ODVOLANI and z.get("purpose") != _UCEL_TRENINK:
            jine_odvolani.append(z)

    # pseudonym → existující účet (pseudonym je HMAC z user_id, jinak nejde)
    ucty = (await db.execute(select(User.id, User.created_at, User.is_active))).all()
    podle_pseudonymu = {
        pseudonymous_subject_id(uid): (uid, vytvoren, aktivni)
        for uid, vytvoren, aktivni in ucty
    }

    def _novy_ucet(sid: str, z: dict) -> Optional[int]:
        """Účet se stejným pseudonymem, ale založený AŽ PO události ⇒ jiný člověk."""
        ucet = podle_pseudonymu.get(sid)
        if ucet is None or ucet[1] is None:
            return None
        vytvoren = ucet[1] if ucet[1].tzinfo else ucet[1].replace(tzinfo=timezone.utc)
        return ucet[0] if vytvoren > z["_at"] else None

    tombstony = {
        r.subject_id: r
        for r in (await db.execute(select(TrainingSuppression))).scalars().all()
    }

    potlacit: list[str] = []
    preskoceno_novy_ucet: list[int] = []
    for sid, z in posledni.items():
        if z["reason"] == DUVOD_ZNOVUUDELENI:
            continue  # poslední vůle = souhlas; ⛔ skript nikdy neruší tombstone
        novy = _novy_ucet(sid, z)
        if novy is not None:
            preskoceno_novy_ucet.append(novy)
            continue
        t = tombstony.get(sid)
        if t is not None and not t.superseded:
            continue  # už platí
        if t is not None and t.superseded and t.superseded_at is not None:
            sup = t.superseded_at if t.superseded_at.tzinfo else t.superseded_at.replace(tzinfo=timezone.utc)
            if sup > z["_at"]:
                continue  # databáze zná pozdější výslovné znovuudělení
        potlacit.append(sid)

    zablokovat: list[int] = []
    for sid, z in smazani.items():
        ucet = podle_pseudonymu.get(sid)
        if ucet is None:
            continue  # účet v obnovené DB není ⇒ nic k blokování
        if _novy_ucet(sid, z) is not None:
            if ucet[0] not in preskoceno_novy_ucet:
                preskoceno_novy_ucet.append(ucet[0])
            continue
        if ucet[2]:
            zablokovat.append(ucet[0])

    jine = sorted({
        (podle_pseudonymu.get(z["subject_id"], (None,))[0], z.get("purpose"))
        for z in jine_odvolani
        if z["subject_id"] not in smazani
    }, key=lambda t: (t[0] is None, t[0] or 0, t[1] or ""))

    souhrn = {
        "rezim": "ostre" if ostre else "nanecisto",
        "udalosti": len(udalosti),
        "vadne_radky": vadne,
        "potlacit": sorted(potlacit),
        "zablokovat_ucty": sorted(zablokovat),
        "preskoceno_novy_ucet": sorted(preskoceno_novy_ucet),
        # Odvolání jiných účelů (např. integrace) skript ⛔ nepřehrává —
        # dotýká se sběru, na kterém mohou viset alarmy ⇒ ruční krok.
        "jina_odvolani_k_rucni_kontrole": [
            {"user_id": uid, "purpose": ucel} for uid, ucel in jine
        ],
    }

    if not ostre:
        return souhrn  # nanečisto: výš jsou jen SELECTy, nic se nezapsalo

    for sid in potlacit:
        z = posledni[sid]
        duvod = DUVOD_SMAZANI_UCTU if z["reason"] == DUVOD_SMAZANI_UCTU else DUVOD_ODVOLANI
        await suppress_subject(db, sid, reason=duvod)
    if potlacit:
        souhrn["artefakty"] = await opakuj_nedokonceny_vymaz(db)

    tokeny = RefreshTokenRepository(db)
    audit = AuditService(db)
    for uid in zablokovat:
        await db.execute(update(User).where(User.id == uid).values(is_active=False))
        await disconnect_all_integrations(db, uid)
        await tokeny.revoke_all_for_user(uid)
        await audit.log(
            action="account.blocked_after_restore",
            user_id=uid,
            entity_type="user",
            entity_id=uid,
            new_value={"reason": "erasure_ledger_replay"},
        )
    await db.commit()
    logger.warning(
        "erasure_ledger.prehrano",
        potlaceno=len(potlacit), zablokovano=len(zablokovat),
        vadne_radky=len(vadne),
    )
    return souhrn
