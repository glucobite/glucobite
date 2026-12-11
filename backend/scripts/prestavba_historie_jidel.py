"""⭐ NEW17 (V2b-A2, 2026-09-25): jednorázová PŘESTAVBA CELÉ historie jídel.

═══ ROZHODNUTÍ MAJITELE ═══
Q4 A 🔁 — *„přezkoumat celou databázi až do začátku a celé to přestavět"*.
KOLO-3 C-1: 303 z 628 jídel mělo přiřazenou dávku, kterou historie neviděla;
přestavba naposledy běžela ručně 3. 7. 2026 (C-3).

═══ CO DĚLÁ ═══
Pro každého uživatele (nebo jen ``--uzivatel``) a KAŽDÉ nesmazané jídlo od
prvního (⛔ bez stropu 365 dní admin endpointu):
  1. sestaví protokol znovu (``meal_protocol_service.build_protocol`` — co smí
     do historie, rozhoduje builder: K2-2 B jen přiřazené dávky, prostřik
     nikdy (DK3), IOB skupina NEW13; skript vlastní pravidla ⛔ nemá),
  2. zahodí staré vyhodnocení a vyhodnotí VŠE znovu (``evaluate_pending_
     outcomes`` opakovaně, ne 20/h; pravidla C03 rozhoduje služba),
  0. (V2b-OPRAVY) sloučí DUPLICITNÍ protokoly jednoho jídla (souběh přestaveb
     před zavedením zámku): ponechá nejnovější (max id), starší přesune do
     archivní tabulky ``meal_protocols_duplicity_<RRRRMMDD_HHMMSS>`` (celé
     řádky + ``sloucen_do`` + ``bolus_suggestions_ids``), přepojí na ponechaný
     protokol ``bolus_suggestions.meal_protocol_id`` a teprve pak je odstraní.
     Nanečisto je jen vypíše. Protokoly SMAZANÝCH jídel zneplatní (⛔ nemaže),
  3. vypíše souhrn PŘED a PO ve tvaru dotazů C-1 / C-2 (vyjasneni/R2.md bod C)
     a seznam jídel z katalogu, u kterých se změní zdroj návrhu
     (≥ 3 úspěšná jídla s vlastní dávkou ⇒ „Z historie", K5-3),
  3b. ⭐ N1 (Q-A1 B): počet uložených protokolů, u kterých se změní IOB
     skupina / sdílený bolus / výsledek (řádek „N1: změní se …").
  4. ⭐ O94 B (V3-5, DK11 „nic potichu"): sekce „O94: jídla, u kterých se
     změní rozpoznání pizza efektu / čas připomínky" — pro každé jídlo
     z katalogu PŘED (dnešní aplikace: detekce před O94, data před
     přestavbou) a PO (O94 B, data po přestavbě): nabídka ano/ne, typický
     čas připomínky, druhá dávka. Příčina „O94" = na datech po přestavbě
     dá stará a nová detekce jiný výsledek. ⚠️ Změna nabídky mění i pravidlo
     5 h pro výběr korekcí ISF ⇒ po přestavbě přepočítat ISF (B2 1.1).
     ⭐ V4-PIZZA (O102 B + O103 B): tatáž sekce ukazuje i jejich dopad —
     PO = O94 B + O102 B + O103 B, u každého jídla PŘÍČINA po vrstvách
     („přestavba dat" / „O94" / „O102" / „O103"; vrstvy se počítají na
     datech po přestavbě: dnešní aplikace → O94 B → + O102 B → + O103 B),
     mezistav „samotné O94 B" a ⚠️ ZMĚNA ČÍSLA druhé dávky: vysvětlená
     (O102 = jiný počet večerů v průměru, nebo přestavba dat), jinak ⛔
     (O94 ani O103 číslo měnit nesmí ⇒ prověřit, NESPOUŠTĚT ostře).

═══ BEZPEČNOST ═══
  * Výchozí režim = NANEČISTO: všechno proběhne v transakci, vypíše se
    výsledek a transakce se ⛔ VRÁTÍ (nic se nezapíše). ⚠️ Po dobu běhu drží
    zámky řádků ``meal_protocols`` ⇒ pouštět v klidu (ne při jídle).
  * ``--zaloha`` = kopie CELÉ tabulky ``meal_protocols`` do nové tabulky
    ``meal_protocols_zaloha_<RRRRMMDD_HHMMSS>`` (zůstane i po nanečisto).
  * ``--ostre`` zapíše. ⛔ Bez ``--zaloha`` odmítne. Zápis je jedna transakce:
    buď se přestaví všechno, nebo nic.
  * Idempotentní: druhý běh nic nezmění (PŘED = PO).
  * ⛔ Spouští MAJITEL při nasazení (po V2b-A1), ⛔ nikdy ne subagent.

═══ POUŽITÍ (na serveru) ═══
    docker exec glucobite python -m scripts.prestavba_historie_jidel                    # 1) nanečisto
    docker exec glucobite python -m scripts.prestavba_historie_jidel --zaloha --ostre   # 2) záloha + ostře
    docker exec glucobite python -m scripts.prestavba_historie_jidel                    # 3) kontrola: změní se 0
    (volitelně ``--uzivatel 1``; opakovatelné)

Návrat sloučených duplicit (jen při potížích, v psql; sloupce navíc vynechat):
    INSERT INTO meal_protocols SELECT <sloupce meal_protocols>
      FROM meal_protocols_duplicity_<razitko>;

Návrat ze zálohy (jen při potížích, v psql):
    BEGIN; DELETE FROM meal_protocols;
    INSERT INTO meal_protocols SELECT * FROM meal_protocols_zaloha_<razitko>; COMMIT;
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

# K5-3 (V2b-A1): „≥ 3 úspěšná podání (jídla s vlastní dávkou) ⇒ předvybraná
# záložka Z historie". Tady JEN pro výpis „u kterých jídel se změní zdroj
# návrhu" — ⛔ o návrhu rozhoduje bolus_calculator_service.
PRAH_HISTORIE_K5_3 = 3

# C-1 (vyjasneni/R2.md bod C) — přehled jednoho uživatele.
_SQL_C1 = text("""
WITH me AS (
  SELECT id FROM meal_events WHERE user_id = :uid AND deleted_at IS NULL
),
vazba AS (
  SELECT meal_event_id FROM insulin_doses
  WHERE user_id = :uid AND is_deleted = false AND is_prime = false
    AND insulin_type = 'rapid' AND meal_event_id IS NOT NULL
  GROUP BY meal_event_id
),
p AS (
  SELECT mp.meal_event_id,
         bool_or(mp.success IS TRUE) AS success,
         bool_or(mp.outcome_evaluated IS TRUE) AS outcome_evaluated,
         bool_or(mp.shared_bolus IS TRUE) AS shared_bolus,
         bool_or(mp.iob_cluster_bucket IS NULL) AS bez_iob,
         bool_or(EXISTS (SELECT 1 FROM jsonb_array_elements(mp.actions) a
                 WHERE a->>'type' = 'bolus' AND a->>'linked_to' = 'this_meal')) AS ma_vlastni,
         bool_or(EXISTS (SELECT 1 FROM jsonb_array_elements(mp.actions) a
                 WHERE a->>'type' = 'bolus')) AS ma_nejakou,
         count(*) AS kusu
  FROM meal_protocols mp WHERE mp.user_id = :uid
  GROUP BY mp.meal_event_id
)
SELECT
  count(*) AS jidel_celkem,
  count(*) FILTER (WHERE vazba.meal_event_id IS NOT NULL) AS jidel_s_prirazenou_davkou,
  count(*) FILTER (WHERE p.meal_event_id IS NULL) AS jidel_bez_protokolu,
  count(*) FILTER (WHERE vazba.meal_event_id IS NOT NULL
                     AND p.meal_event_id IS NOT NULL AND NOT p.ma_vlastni)
                                             AS "C04_davka_je_ale_v_historii_chybi",
  count(*) FILTER (WHERE p.ma_vlastni) AS historie_s_vlastni_davkou,
  count(*) FILTER (WHERE p.ma_nejakou AND NOT p.ma_vlastni)
                                             AS "C01_historie_jen_s_cizi_ci_volnou_davkou",
  count(*) FILTER (WHERE p.meal_event_id IS NOT NULL AND NOT p.ma_nejakou) AS historie_bez_davky,
  count(*) FILTER (WHERE p.meal_event_id IS NOT NULL AND NOT p.outcome_evaluated) AS nevyhodnoceno,
  count(*) FILTER (WHERE p.success AND p.outcome_evaluated) AS uspesnych,
  count(*) FILTER (WHERE p.success AND p.outcome_evaluated AND NOT p.shared_bolus AND p.ma_nejakou)
                                             AS pouzitelne_s_jakoukoli_davkou,
  count(*) FILTER (WHERE p.success AND p.outcome_evaluated AND NOT p.shared_bolus AND p.ma_vlastni)
                                             AS pouzitelne_s_vlastni_davkou,
  count(*) FILTER (WHERE p.meal_event_id IS NOT NULL AND p.bez_iob) AS bez_iob_skupiny,
  count(*) FILTER (WHERE p.kusu > 1) AS jidel_s_vice_protokoly
FROM me
LEFT JOIN vazba ON vazba.meal_event_id = me.id
LEFT JOIN p     ON p.meal_event_id     = me.id
""")

# C-2 — po jídlech z katalogu: kolik úspěšných jídel s VLASTNÍ dávkou.
_SQL_C2 = text("""
SELECT m.id, m.name,
  count(*) FILTER (
    WHERE mp.success IS TRUE AND mp.outcome_evaluated IS TRUE
      AND mp.shared_bolus IS NOT TRUE
      AND EXISTS (SELECT 1 FROM jsonb_array_elements(mp.actions) a
                  WHERE a->>'type' = 'bolus' AND a->>'linked_to' = 'this_meal')
  ) AS pouzitelnych
FROM meal_protocols mp
JOIN meal_events me ON me.id = mp.meal_event_id AND me.deleted_at IS NULL
JOIN meals m ON m.id = mp.meal_id
WHERE mp.user_id = :uid
GROUP BY m.id, m.name
""")


# ⭐ N1 (Q-A1 B, 28. 9. 2026): otisk NEJNOVĚJŠÍHO protokolu každého jídla ⇒
# nanečisto ukáže, u kolika uložených záznamů se přestavbou změní IOB skupina
# (CL-NEW-01: dávka až do max DIA), sdílený bolus (SO-CL-02) a výsledek
# (úspěch / vyhodnocení) — DK11: nic potichu.
_SQL_OTISK = text("""
SELECT DISTINCT ON (meal_event_id)
       meal_event_id, iob_cluster_bucket, shared_bolus, success, outcome_evaluated
FROM meal_protocols
WHERE user_id = :uid AND meal_event_id IS NOT NULL
ORDER BY meal_event_id, id DESC
""")


async def _otisk_protokolu(session: AsyncSession, uid: int) -> dict[int, tuple]:
    rows = (await session.execute(_SQL_OTISK, {"uid": uid})).all()
    return {int(r[0]): (r[1], bool(r[2]), r[3], bool(r[4])) for r in rows}


def _zmeny_protokolu(pred: dict[int, tuple], po: dict[int, tuple]) -> dict:
    """Počty změněných uložených protokolů (jen jídla, která protokol měla
    PŘED i PO; nově založené zvlášť)."""
    spolecne = set(pred) & set(po)
    return {
        "iob_skupina": sum(1 for m in spolecne if pred[m][0] != po[m][0]),
        "sdileny_bolus": sum(1 for m in spolecne if pred[m][1] != po[m][1]),
        "vysledek": sum(1 for m in spolecne if pred[m][2:] != po[m][2:]),
        "nove_zalozenych": len(set(po) - set(pred)),
    }


async def _c1(session: AsyncSession, uid: int) -> dict:
    row = (await session.execute(_SQL_C1, {"uid": uid})).mappings().one()
    return {k: int(v or 0) for k, v in row.items()}


async def _c2(session: AsyncSession, uid: int) -> dict[int, tuple[str, int]]:
    rows = (await session.execute(_SQL_C2, {"uid": uid})).all()
    return {int(r[0]): (r[1], int(r[2] or 0)) for r in rows}


def _zmena_zdroje(pred: dict, po: dict) -> list[dict]:
    """Jídla z katalogu, u kterých se přestavbou překročí práh K5-3 (oběma směry)."""
    vysledek = []
    for mid in sorted(set(pred) | set(po)):
        nazev = (po.get(mid) or pred.get(mid))[0]
        a = pred.get(mid, (nazev, 0))[1]
        b = po.get(mid, (nazev, 0))[1]
        if (a >= PRAH_HISTORIE_K5_3) != (b >= PRAH_HISTORIE_K5_3):
            vysledek.append({
                "meal_id": mid, "nazev": nazev, "pred": a, "po": b,
                "zdroj_pred": "historie" if a >= PRAH_HISTORIE_K5_3 else "gramy",
                "zdroj_po": "historie" if b >= PRAH_HISTORIE_K5_3 else "gramy",
            })
    return vysledek


def _nejvic_ziskaji(pred: dict, po: dict, n: int = 15) -> list[tuple]:
    rozdily = []
    for mid in set(pred) | set(po):
        nazev = (po.get(mid) or pred.get(mid))[0]
        a, b = pred.get(mid, (nazev, 0))[1], po.get(mid, (nazev, 0))[1]
        if a != b:
            rozdily.append((b - a, nazev, a, b))
    rozdily.sort(key=lambda r: (-abs(r[0]), r[1]))
    return rozdily[:n]


# ⭐ O94 B (V3-5) — jídla z katalogu s vyhodnocenými protokoly (pro výpis).
_SQL_O94_JIDLA = text("""
SELECT DISTINCT m.id, m.name
FROM meal_protocols mp
JOIN meals m ON m.id = mp.meal_id
WHERE mp.user_id = :uid AND mp.outcome_evaluated IS TRUE
ORDER BY m.id
""")


#: ⭐ Režimy detekce pro výpis (DK11). Klíč = vrstva, hodnota = skryté
#: parametry ``_detect_from_protocols`` (⛔ aplikace je nepředává):
#:   * ``produkce`` = dnešní aplikace na serveru (před O94: křivka ze všech
#:     bodů + ``cgm_before``, brána cesty z dávek, vrchol má přednost, −15);
#:   * ``o94``      = O94 B (čistá křivka), ještě bez O102 / O103;
#:   * ``o102``     = O94 B + O102 B (cesta z dávek bez CGM), čas ještě po staru;
#:   * ``nove``     = O94 B + O102 B + O103 B (dnešní kód, bez parametrů).
_REZIMY_PIZZY = ("produkce", "o94", "o102", "nove")
#: Vrstva → příčina změny mezi ní a předchozí vrstvou (na datech PO přestavbě).
_PRICINA_VRSTVY = {"o94": "O94", "o102": "O102", "nove": "O103"}
_POPIS_PRICINY = {
    "přestavba dat": "přestavba dat",
    "O94": "O94 (čistá křivka)",
    "O102": "O102 (cesta z dávek bez CGM)",
    "O103": "O103 (tvůj obvyklý čas)",
}


def _parametry_rezimu(rezim: str) -> dict:
    from services import meal_protocol_service as mps

    if rezim == "produkce":
        return {"_krivka_vzestupu": mps._krivka_pizzy_puvodni,
                "_brana_davek_z_krivky": True, "_cas_z_vrcholu_prednost": True}
    if rezim == "o94":
        return {"_brana_davek_z_krivky": True, "_cas_z_vrcholu_prednost": True}
    if rezim == "o102":
        return {"_cas_z_vrcholu_prednost": True}
    if rezim == "nove":
        return {}
    raise ValueError(f"neznámý režim {rezim!r}")


async def _pizza_prehled(session: AsyncSession, uid: int, *, rezim: str) -> dict[int, dict]:
    """⭐ O94 B / V4-PIZZA (DK11): co by appka u každého jídla z katalogu
    nabídla — výsledná hodnota jako `detect_delayed_absorption` (měření
    sladěné s ručním zadáním) v režimu ``rezim`` (viz `_REZIMY_PIZZY`).
    Číslo druhé dávky = průměr BEZ přepočtu na porci (jako detail jídla).
    ⛔ Jen čte, nic nemění."""
    from services import delayed_absorption as da
    from services import meal_protocol_service as mps

    parametry = _parametry_rezimu(rezim)
    vysledek: dict[int, dict] = {}
    for mid, nazev in (await session.execute(_SQL_O94_JIDLA, {"uid": uid})).all():
        mereni = await mps._detect_from_protocols(session, uid, int(mid), **parametry)
        deklarace = await mps._load_second_rise_declaration(session, uid, int(mid))
        r = da.reconcile(measured=mereni, declared=deklarace)
        vysledek[int(mid)] = {
            "nazev": nazev,
            "detected": bool(r.get("detected")),
            "delay": r.get("suggested_notification_delay_min"),
            "dose": r.get("avg_second_dose"),
            "vzorku": int(mereni.get("second_dose_sample_count") or 0),
            "frequency": mereni.get("frequency"),
            "rucni": deklarace.has_second_rise is not None,
        }
    return vysledek


def _ukazane_cislo(z: dict | None):
    """Číslo druhé dávky, které appka UKÁŽE (jen když nabídku dává)."""
    return z["dose"] if z and z["detected"] else None


def _o94_klic(z: dict | None) -> tuple:
    return (bool(z and z["detected"]), z["delay"] if z else None, _ukazane_cislo(z))


def _zmena_cisla(pred: dict | None, vrstvy: dict[str, dict | None]) -> dict | None:
    """⭐ V4-PIZZA: změnilo se ukázané číslo druhé dávky? Vysvětlení po
    vrstvách. Velikost se měnit NEMÁ — smí se pohnout jen tím, že:
      * přestavba dat změní dávky / porce v protokolech („přestavba dat"),
      * O102 B změní POČET večerů v průměru (``vzorku``).
    Jiná změna (O94, O103, O102 při stejném počtu večerů) ⇒ ``chyba`` ⛔."""
    po = vrstvy["nove"]
    if _ukazane_cislo(pred) == _ukazane_cislo(po):
        return None

    def u(x):
        return f"~{x} U" if x is not None else "—"

    duvody: list[str] = []
    chyba = False
    retez = [("přestavba dat", pred, vrstvy["produkce"])] + [
        (_PRICINA_VRSTVY[b], vrstvy[a], vrstvy[b])
        for a, b in zip(_REZIMY_PIZZY, _REZIMY_PIZZY[1:])
    ]
    for pricina, a, b in retez:
        da_, db_ = (a or {}).get("dose"), (b or {}).get("dose")
        if da_ == db_:
            continue
        na, nb = (a or {}).get("vzorku", 0), (b or {}).get("vzorku", 0)
        if pricina == "přestavba dat":
            duvody.append(f"přestavba dat — jiné dávky/porce v protokolech "
                          f"(večerů {na} → {nb})")
        elif pricina == "O102" and na != nb:
            duvody.append(f"O102 — průměr z {na} → {nb} večerů (vzorec beze změny)")
        else:
            chyba = True
            duvody.append(f"⛔ {pricina} změnil číslo {u(da_)} → {u(db_)} při "
                          f"{na} → {nb} večerech — to nesmí (prověřit, NESPOUŠTĚT ostře)")
    if not duvody:
        duvody.append(f"hodnota z tvých dávek stejná, číslo se jen ukáže/skryje se "
                      f"změnou nabídky (večerů v průměru {(pred or {}).get('vzorku', 0)} → "
                      f"{(po or {}).get('vzorku', 0)})")
    return {
        "pred": _ukazane_cislo(pred), "po": _ukazane_cislo(po), "chyba": chyba,
        "text": f"číslo druhé dávky {u(_ukazane_cislo(pred))} → "
                f"{u(_ukazane_cislo(po))}: " + "; ".join(duvody),
    }


def _zmena_o94(pred: dict, vrstvy: dict[str, dict]) -> list[dict]:
    """Jídla, u kterých se změní nabídka (ano/ne), čas připomínky nebo
    ukázané číslo druhé dávky. ``pred`` = dnešní aplikace nad daty PŘED
    přestavbou; ``vrstvy`` = `_REZIMY_PIZZY` nad daty PO přestavbě.
    ``priciny`` = vrstvy, na kterých se výsledek pohnul (přestavba dat →
    O94 → O102 → O103); ``pricina_o94`` = je mezi nimi O94 (dřívější klíč)."""
    po = vrstvy["nove"]
    klice = ("detected", "delay", "dose", "frequency")
    vysledek = []
    for mid in sorted(set(pred) | set(po)):
        a, b = pred.get(mid), po.get(mid)
        if _o94_klic(a) == _o94_klic(b):
            continue
        priciny = []
        if _o94_klic(a) != _o94_klic(vrstvy["produkce"].get(mid)):
            priciny.append("přestavba dat")
        for x, y in zip(_REZIMY_PIZZY, _REZIMY_PIZZY[1:]):
            if _o94_klic(vrstvy[x].get(mid)) != _o94_klic(vrstvy[y].get(mid)):
                priciny.append(_PRICINA_VRSTVY[y])
        o94_b = vrstvy["o94"].get(mid)
        vysledek.append({
            "meal_id": mid, "nazev": (b or a)["nazev"],
            "pred": {k: (a or {}).get(k) for k in klice},
            "o94_b": {k: (o94_b or {}).get(k) for k in klice},
            "po": {k: (b or {}).get(k) for k in klice},
            "priciny": priciny,
            "pricina_o94": "O94" in priciny,
            "rucni": bool((b or a).get("rucni")),
            "zmena_cisla": _zmena_cisla(a, {r: vrstvy[r].get(mid) for r in _REZIMY_PIZZY}),
        })
    return vysledek


def _o94_text(z: dict) -> str:
    def ano(x):
        return "ANO" if x.get("detected") else "NE"

    def cas(x):
        return f"{x['delay']} min" if x.get("delay") is not None else "—"

    def davka(x):
        if not x.get("detected"):
            return "—"
        return f"~{x['dose']} U" if x.get("dose") is not None else "bez čísla (změř se)"

    a, b = z["pred"], z["po"]
    priciny = " + ".join(_POPIS_PRICINY[p] for p in z["priciny"]) or "—"
    radek = (f"   {z['nazev']}: nabídka {ano(a)} → {ano(b)} · čas po jídle {cas(a)} → "
             f"{cas(b)} · druhá dávka {davka(a)} → {davka(b)} · četnost "
             f"{a.get('frequency') or '—'} → {b.get('frequency') or '—'} · příčina: "
             f"{priciny}")
    o = z.get("o94_b") or {}
    if {"O102", "O103"} & set(z["priciny"]):
        radek += (f" · (samotné O94 B: {ano(o)}, {cas(o)}, {davka(o)}, "
                  f"{o.get('frequency') or '—'})")
    if z["rucni"]:
        radek += " · ruční zadání u jídla platí přednostně"
    if bool(a.get("detected")) != bool(b.get("detected")):
        radek += " · ⚠️ mění i pravidlo 5 h pro korekce ISF"
    if z.get("zmena_cisla"):
        znak = "⛔" if z["zmena_cisla"]["chyba"] else "⚠️"
        radek += f" · {znak} {z['zmena_cisla']['text']}"
    return radek


async def _uzivatele(conn: AsyncConnection) -> list[int]:
    r = await conn.execute(text(
        "SELECT DISTINCT user_id FROM meal_events WHERE deleted_at IS NULL ORDER BY user_id"
    ))
    return [int(x[0]) for x in r.all()]


async def _zalohuj(conn: AsyncConnection, vypis: Callable) -> str:
    razitko = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    tabulka = f"meal_protocols_zaloha_{razitko}"
    poradi = 1
    while (await conn.execute(text("SELECT to_regclass(:t)"), {"t": tabulka})).scalar():
        poradi += 1  # dva běhy v téže sekundě ⇒ nepřepsat existující zálohu
        tabulka = f"meal_protocols_zaloha_{razitko}_{poradi}"
    await conn.execute(text(f'CREATE TABLE "{tabulka}" AS SELECT * FROM meal_protocols'))
    pocet = (await conn.execute(text(f'SELECT count(*) FROM "{tabulka}"'))).scalar()
    vypis(f"💾 Záloha: tabulka {tabulka} ({pocet} řádků meal_protocols)")
    return tabulka


# V2b-OPRAVY (revize V2b bod 1): duplicitní protokoly jednoho jídla (souběh
# přestaveb před zavedením zámku). Ponechá se NEJNOVĚJŠÍ (nejvyšší id) — ten
# aktualizuje ``build_protocol`` a počítá ``suggest_dose``.
_SQL_DUPLICITY = text("""
SELECT mp.id, mp.meal_event_id,
       (SELECT max(p2.id) FROM meal_protocols p2
         WHERE p2.meal_event_id = mp.meal_event_id) AS ponechat
FROM meal_protocols mp
WHERE mp.user_id = :uid AND mp.meal_event_id IS NOT NULL
  AND EXISTS (SELECT 1 FROM meal_protocols p2
               WHERE p2.meal_event_id = mp.meal_event_id AND p2.id > mp.id)
ORDER BY mp.meal_event_id, mp.id
""")


async def _archiv_duplicit(session: AsyncSession, souhrn: dict) -> str:
    """Tabulka ``meal_protocols_duplicity_<RRRRMMDD_HHMMSS>`` = celé řádky
    odstraněných duplicit + ``sloucen_do`` (ponechaný protokol) +
    ``bolus_suggestions_ids`` (návrhy, které se přepojily). Založí se jednou
    za běh, jen když nějaká duplicita existuje."""
    if souhrn.get("archiv_duplicit"):
        return souhrn["archiv_duplicit"]
    razitko = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    tabulka = f"meal_protocols_duplicity_{razitko}"
    poradi = 1
    while (await session.execute(text("SELECT to_regclass(:t)"), {"t": tabulka})).scalar():
        poradi += 1
        tabulka = f"meal_protocols_duplicity_{razitko}_{poradi}"
    await session.execute(text(
        f'CREATE TABLE "{tabulka}" AS SELECT mp.*, NULL::integer AS sloucen_do, '
        f'NULL::integer[] AS bolus_suggestions_ids FROM meal_protocols mp WITH NO DATA'
    ))
    souhrn["archiv_duplicit"] = tabulka
    return tabulka


async def _sloucit_duplicity(
    session: AsyncSession, uid: int, souhrn: dict, vypis: Callable,
) -> list[dict]:
    """⭐ V2b-OPRAVY bod 1: sloučí duplicitní protokoly jídel uživatele.

    Pro každé jídlo s víc protokoly: ponechá NEJNOVĚJŠÍ (max ``id``); starší
    ⛔ nemaže natvrdo bez stopy — nejdřív je celé (i s tím, kam se sloučily a
    které návrhy dávky na ně odkazovaly) zkopíruje do archivní tabulky
    ``meal_protocols_duplicity_<razitko>``, přepojí ``bolus_suggestions.
    meal_protocol_id`` na ponechaný protokol a teprve pak je odstraní
    (tabulka ``meal_protocols`` příznak smazání nemá). Nanečisto se všechno
    jen vypíše (savepoint se vrátí, archiv nevznikne). Idempotentní."""
    rows = (await session.execute(_SQL_DUPLICITY, {"uid": uid})).all()
    if not rows:
        return []
    archiv = await _archiv_duplicit(session, souhrn)
    podle_jidla: dict[int, dict] = {}
    for pid, me_id, ponechat in rows:
        z = podle_jidla.setdefault(int(me_id), {
            "meal_event_id": int(me_id), "ponechano": int(ponechat), "odstraneno": [],
        })
        z["odstraneno"].append(int(pid))
    for z in podle_jidla.values():
        ids = z["odstraneno"]
        await session.execute(text(
            f'INSERT INTO "{archiv}" SELECT mp.*, CAST(:ponechat AS integer), '
            f'ARRAY(SELECT bs.id FROM bolus_suggestions bs '
            f'WHERE bs.meal_protocol_id = mp.id ORDER BY bs.id) '
            f'FROM meal_protocols mp WHERE mp.id = ANY(CAST(:ids AS integer[]))'
        ), {"ponechat": z["ponechano"], "ids": ids})
        v_archivu = (await session.execute(text(
            f'SELECT count(*) FROM "{archiv}" WHERE id = ANY(CAST(:ids AS integer[]))'
        ), {"ids": ids})).scalar()
        if int(v_archivu or 0) != len(ids):  # ⛔ bez zálohy nic neodstranit
            raise RuntimeError(
                f"archiv duplicit nesedí (jídlo {z['meal_event_id']}: "
                f"{v_archivu} ≠ {len(ids)}) — nic se neodstraňuje")
        await session.execute(text(
            "UPDATE bolus_suggestions SET meal_protocol_id = CAST(:ponechat AS integer) "
            "WHERE meal_protocol_id = ANY(CAST(:ids AS integer[]))"
        ), {"ponechat": z["ponechano"], "ids": ids})
        await session.execute(text(
            "DELETE FROM meal_protocols WHERE id = ANY(CAST(:ids AS integer[]))"
        ), {"ids": ids})
        vypis(f"   duplicita: jídlo {z['meal_event_id']} — ponechán protokol "
              f"{z['ponechano']}, do archivu {archiv} přesunuto {ids}")
    return list(podle_jidla.values())


async def prestavba(
    conn: AsyncConnection,
    *,
    ostre: bool,
    zaloha: bool,
    user_ids: Optional[Iterable[int]] = None,
    vypis: Callable[[str], object] = print,
) -> dict:
    """Jádro skriptu nad JEDNÍM spojením (volající drží transakci).

    Záloha se udělá mimo vnitřní savepoint (zůstane i při nanečisto).
    Přestavba běží v savepointu: nanečisto ⇒ rollback, ostře ⇒ release
    (commit dělá volající). Vrací souhrn (pro testy a výpis)."""
    from services.meal_protocol_rebuild import prestav_okno

    if ostre and not zaloha:
        raise ValueError("--ostre bez --zaloha se nespouští")
    souhrn: dict = {
        "rezim": "OSTŘE" if ostre else "NANEČISTO",
        "zaloha": None,
        "archiv_duplicit": None,
        "uzivatele": {},
    }
    vypis(f"== Přestavba historie jídel — {souhrn['rezim']} ==")
    if zaloha:
        souhrn["zaloha"] = await _zalohuj(conn, vypis)

    ids = list(user_ids) if user_ids is not None else await _uzivatele(conn)
    savepoint = await conn.begin_nested()
    session = AsyncSession(
        bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False,
    )
    try:
        for uid in ids:
            pred = await _c1(session, uid)
            pred_c2 = await _c2(session, uid)
            # ⭐ O94 B / V4-PIZZA (DK11): PŘED = dnešní aplikace (detekce
            # před O94 / O102 / O103, data před přestavbou).
            pred_o94 = await _pizza_prehled(session, uid, rezim="produkce")
            duplicity = await _sloucit_duplicity(session, uid, souhrn, vypis)
            pred_otisk = await _otisk_protokolu(session, uid)
            v = await prestav_okno(session, uid, None, None)
            zmeny_protokolu = _zmeny_protokolu(
                pred_otisk, await _otisk_protokolu(session, uid))
            po = await _c1(session, uid)
            po_c2 = await _c2(session, uid)
            zmena = _zmena_zdroje(pred_c2, po_c2)
            vrstvy_o94 = {r: await _pizza_prehled(session, uid, rezim=r)
                          for r in _REZIMY_PIZZY}
            po_o94 = vrstvy_o94["nove"]
            zmena_o94 = _zmena_o94(pred_o94, vrstvy_o94)
            souhrn["uzivatele"][uid] = {
                "pred": pred, "po": po, "prestavba": v.jako_dict(),
                "duplicity": duplicity,
                "zmena_zdroje_navrhu": zmena,
                "nejvic_ziskaji": _nejvic_ziskaji(pred_c2, po_c2),
                "o94": zmena_o94,
                "zmeny_protokolu": zmeny_protokolu,
            }
            vypis(f"\n-- uživatel {uid}: přestavěno {v.prestaveno}, vyhodnoceno "
                  f"{v.vyhodnoceno}, chyb {v.chyb}, sloučeno duplicit "
                  f"{sum(len(d['odstraneno']) for d in duplicity)}, zneplatněno "
                  f"protokolů smazaných jídel {v.zneplatneno} --")
            vypis(f"N1: změní se u uložených protokolů — IOB skupina "
                  f"{zmeny_protokolu['iob_skupina']}, sdílený bolus "
                  f"{zmeny_protokolu['sdileny_bolus']}, výsledek (úspěch/"
                  f"vyhodnocení) {zmeny_protokolu['vysledek']}, nově založených "
                  f"{zmeny_protokolu['nove_zalozenych']}")
            vypis(f"{'C-1 údaj':<44}{'PŘED':>8}{'PO':>8}")
            for k in pred:
                znak = "" if pred[k] == po[k] else "  ←"
                vypis(f"{k:<44}{pred[k]:>8}{po[k]:>8}{znak}")
            vypis(f"C-2: jídel z katalogu, u kterých se změní zdroj návrhu "
                  f"(práh {PRAH_HISTORIE_K5_3}, K5-3): {len(zmena)}")
            for z in zmena:
                vypis(f"   {z['nazev']}: {z['pred']} → {z['po']} "
                      f"({z['zdroj_pred']} → {z['zdroj_po']})")
            for rozdil, nazev, a, b in souhrn["uzivatele"][uid]["nejvic_ziskaji"]:
                vypis(f"   C-2 {nazev}: {a} → {b}")
            vypis(f"O94 + O102 + O103: jídla, u kterých se změní rozpoznání pizza "
                  f"efektu / čas připomínky / číslo druhé dávky: {len(zmena_o94)} "
                  f"(z {len(set(pred_o94) | set(po_o94))} jídel z katalogu; PŘED = "
                  f"dnešní aplikace, PO = O94 B + O102 B + O103 B po přestavbě)")
            for z in zmena_o94:
                vypis(_o94_text(z))
            if any(z["zmena_cisla"] and z["zmena_cisla"]["chyba"] for z in zmena_o94):
                vypis("   ⛔ U některého jídla se číslo druhé dávky změnilo bez vysvětlení "
                      "⇒ NESPOUŠTĚT ostře, prověřit (velikost se měnit nemá).")
            if any(bool(z["pred"]["detected"]) != bool(z["po"]["detected"]) for z in zmena_o94):
                vypis("   ⚠️ Kde se mění nabídka ANO/NE, mění se i výběr korekcí pro ISF "
                      "(jídlo s pizza efektem ⇒ korekce až po 5 h) ⇒ po přestavbě "
                      "přepočítat ISF.")
        await session.close()
        if ostre:
            await savepoint.commit()
            vypis("\n✅ OSTŘE: změny zapsány (commit provede volající).")
        else:
            await savepoint.rollback()
            souhrn["archiv_duplicit"] = None  # nanečisto archiv nevznikl
            vypis("\nℹ️ NANEČISTO: nic se nezapsalo. Ostrý běh: --zaloha --ostre")
    except BaseException:
        await session.close()
        if savepoint.is_active:
            await savepoint.rollback()
        raise
    return souhrn


async def _hlavni(args: argparse.Namespace) -> int:
    from database import engine

    async with engine.connect() as conn:
        trans = await conn.begin()
        try:
            await prestavba(
                conn, ostre=args.ostre, zaloha=args.zaloha,
                user_ids=args.uzivatel or None,
            )
        except BaseException:
            await trans.rollback()
            raise
        await trans.commit()  # nanečisto: jen záloha (je-li); přestavba vrácena
    await engine.dispose()
    return 0


def _spust(args: argparse.Namespace) -> int:
    return asyncio.run(_hlavni(args))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.prestavba_historie_jidel",
        description="Přestavba celé historie jídel (výchozí: nanečisto).",
    )
    parser.add_argument("--nanecisto", action="store_true",
                        help="jen vypsat, co by se změnilo (výchozí)")
    parser.add_argument("--zaloha", action="store_true",
                        help="nejdřív zkopírovat meal_protocols do záložní tabulky")
    parser.add_argument("--ostre", action="store_true",
                        help="opravdu zapsat (vyžaduje --zaloha)")
    parser.add_argument("--uzivatel", type=int, action="append",
                        help="jen tento user_id (lze opakovat)")
    args = parser.parse_args(argv)
    if args.ostre and args.nanecisto:
        print("⛔ --ostre a --nanecisto se vylučují.", file=sys.stderr)
        return 2
    if args.ostre and not args.zaloha:
        print("⛔ --ostre bez --zaloha odmítám. Spusť: --zaloha --ostre", file=sys.stderr)
        return 2
    return _spust(args)


if __name__ == "__main__":
    sys.exit(main())
