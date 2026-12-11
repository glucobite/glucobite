"""B1 (2026-08-26): vydávání, ověřování a ODVOLÁVÁNÍ dlouhodobých device tokenů.

CO SE ŘEŠÍ
----------
``routers/auth.py::create_device_token`` vydával 365denní JWT bez ``jti``
a bez záznamu v DB. Takový token **nešlo odvolat** — ani odpojením hodinek,
ani změnou hesla (ta sahá jen na ``refresh_tokens``). Jediná páka byla rotace
``JWT_SECRET_KEY``, tedy odhlášení všech uživatelů naráz. Pro publikaci
widgetu v Connect IQ Store je to blokátor.

JAK TO FUNGUJE
--------------
* Při vydání se do JWT přidá náhodný ``jti`` a do ``device_tokens`` se založí
  řádek. Token samotný ani jeho hash se do DB **neukládá** — JWT drží podpis,
  z DB se čte jen „platí ještě tenhle ``jti``?".
* Odvolání = ``revoked_at``. Podpis zůstane platný (nejde ho zneplatnit), ale
  ověření token odmítne dřív, než se dostane k datům.

⛔ FAIL-OPEN JE ZÁMĚRNÝ — A JE PŘESNĚ OHRANIČENÝ
------------------------------------------------
``assert_not_revoked`` pustí dál token, který ``jti`` **vůbec nemá**. To je
jediná ústupka zpětné kompatibilitě: majitelovy hodinky běží právě teď na
tokenu vydaném před touhle změnou a nasazení je nesmí odstřihnout.

Fail-open **neplatí**, jakmile ``jti`` v tokenu je:
  * ``jti`` bez řádku v DB → **odmítnuto** (token z jiné instance / smazaný
    záznam / podvržený claim),
  * ``jti`` s vyplněným ``revoked_at`` → **odmítnuto**.

Jediná další fail-open větev je **nedostupná DB vrstva** (typicky nasazený kód
před migrací 0075): tam se chováme jako dnes, tedy pustíme dál a zalogujeme
``device_token.check_failed``. Bez toho by nasazení v nesprávném pořadí shodilo
ingest z hodinek. Až budou všechny hodinky na tokenu s ``jti``, dá se obojí
zavřít přepnutím :data:`DEVICE_TOKEN_REQUIRE_JTI` na ``True``.

⚠️ Tenhle modul **nesmí importovat routery ani ``auth_service``** — volá se
z obou a kruhový import by shodil start aplikace.
"""
from __future__ import annotations

import asyncio
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.device_token import DeviceToken
from utils.logging import get_logger

logger = get_logger(__name__)

#: Doba platnosti device tokenu. 365 dní = dosavadní chování (M144); zkrátit
#: jde teprve tehdy, až bude v appce viditelné „hodinky je potřeba znovu
#: spárovat" — jinak tokeny tiše dojdou uprostřed noci.
DEVICE_TOKEN_TTL = timedelta(days=365)

#: ⛔ Přepínač uzavření fail-openu (viz docstring modulu). ``True`` = token bez
#: ``jti`` se odmítne. **Nezapínat, dokud běží hodinky se starým tokenem** —
#: pozná se podle toho, že ve výpisu ``GET /auth/device-tokens`` chybí.
DEVICE_TOKEN_REQUIRE_JTI = False

#: Jak často nejvýš aktualizovat ``last_seen_at``. Hodinky se ozývají každých
#: 5 minut; zápis při každém požadavku by byl jen IO navíc bez užitku.
LAST_SEEN_MIN_INTERVAL = timedelta(hours=1)


class DeviceTokenRevoked(Exception):
    """Token má ``jti``, ale ten v DB neplatí (odvolaný / neznámý)."""


@dataclass(frozen=True)
class DeviceIdentity:
    """Co o zařízení víme z jeho tokenu (ne z těla požadavku)."""

    user_id: int
    jti: Optional[str]
    device_id: Optional[str]
    device_model: Optional[str]
    device_type: str = "garmin_ciq"


def new_jti() -> str:
    """Náhodný ``jti``. 16 bajtů (~128 bitů) — kolize je vyloučená a `jti`
    není tajemství, takže delší hodnota nic nepřidá."""
    return secrets.token_urlsafe(16)


async def register_issued_token(
    db: AsyncSession,
    *,
    user_id: int,
    jti: str,
    device_id: Optional[str] = None,
    device_model: Optional[str] = None,
    device_type: str = "garmin_ciq",
    expires_at: Optional[datetime] = None,
) -> DeviceToken:
    """Zaeviduj právě vydaný token. **Necommituje** — commit dělá volající,
    ať vydání tokenu a jeho evidence padnou nebo projdou společně."""
    row = DeviceToken(
        jti=jti,
        user_id=user_id,
        device_id=device_id,
        device_model=device_model,
        device_type=device_type,
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    return row


async def assert_not_revoked(db: AsyncSession, payload: dict) -> None:
    """Ověř, že device token z ``payload`` nebyl odvolán.

    Vyhazuje :class:`DeviceTokenRevoked`, když token ``jti`` MÁ a ten ``jti``
    v DB neexistuje nebo je odvolaný. Token **bez** ``jti`` projde (viz
    fail-open v docstringu modulu).

    🔴 **ZMĚNA 17. 9. 2026 — selhání SELECTu je FAIL-CLOSED.**
    Do té doby token při nedostupné DB **prošel** (ústup kvůli obavě, že
    tabulka nemusí existovat před migrací 0075). ⭐ Ten důvod odpadl —
    hlava schématu je 0083. ⇒ Když se odvolání ⛔ nedá ověřit, token
    ⛔ **neprojde**.
    ⚠️ Nic to nebere: při nedostupné DB nemá endpoint ⛔ stejně co vrátit,
    protože data leží v téže DB.

    Volá se z ``AuthService.get_current_user_from_token`` (tedy z každého
    požadavku hodinek) — proto je to jeden indexovaný SELECT a nic víc.
    """
    jti = payload.get("jti")
    if not jti:
        if DEVICE_TOKEN_REQUIRE_JTI:
            raise DeviceTokenRevoked("device token bez jti")
        return

    try:
        row = (
            await db.execute(
                select(DeviceToken.revoked_at).where(DeviceToken.jti == jti)
            )
        ).first()
    except DeviceTokenRevoked:
        # ⛔⛔ VLASTNÍ VÝJIMKU NEPOLYKAT.
        #
        # 🪤 Do 8. 9. 2026 tu bylo jen `except Exception`. To je správně pro
        # nedostupnou DB — ⛔ ale spolklo by to i `DeviceTokenRevoked`, kdyby
        # ji cokoli uvnitř `try` vyhodilo. ⇒ Odvolaný token by prošel jako
        # platný a widget by dál posílal data pod smazaným spárováním.
        # ⭐ Dnes ji uvnitř nic nevyhazuje, ale `try` je široký a ta chyba by
        # byla ⛔ tichá: fail-open je tu vědomý ústup pro JEDEN případ
        # (chybějící tabulka), ⛔ ne obecné pravidlo „při potížích pusť dál".
        raise
    except (asyncio.CancelledError, KeyboardInterrupt, SystemExit):
        # ⛔ Zrušení úlohy ani ukončení procesu NENÍ chyba dotazu.
        # Spolknout `CancelledError` znamená zablokovat vypínání serveru
        # a v asyncio je to klasická past.
        raise
    except Exception as exc:  # noqa: BLE001
        # 🔴 ZMĚNA 17. 9. 2026 — FAIL-OPEN → FAIL-CLOSED.
        #
        # ⬇️ Do 17. 9. tu stálo:
        #     logger.warning("device_token.check_failed", ...)
        #     return          # ⛔ token PROŠEL
        # s odůvodněním: *„nedostupná tabulka (kód nasazený před migrací
        # 0075) nesmí odstřihnout hodinky."*
        #
        # ⭐ TEN DŮVOD ODPADL. Migrace `0075_garmin_widget_v2` je v repu
        # dávno a hlava schématu je **0083** (17. 9. 2026). Tabulka
        # `device_tokens` tedy existuje na každé nasazené instanci.
        # ⚠️ Backlog přitom ještě včera tvrdil „hlava je 0082" — ⭐ i ten
        # ústup přežil svůj vlastní důvod o několik verzí.
        #
        # ⭐⭐ PROČ TO NIC NESTOJÍ: když SELECT selže, je nedostupná DB —
        # a **data pro hodinky leží v TÉŽE DB**. ⇒ Endpoint by stejně neměl
        # co vrátit a widget ukáže pomlčku tak jako tak.
        # ⇒ *Fail-open se platí jen tam, kde by fail-closed něco VZAL.
        # Když neubere nic, ⛔ není za co platit.*
        #
        # ⇒ Nově: odvolané hodinky ⛔ neprojdou ani během výpadku DB.
        # ⚠️ Log zůstává — ⛔ tichá změna chování by byla horší než ta díra.
        # ❓ Rozhodnutí majitele 16. 9. 2026.
        #
        # ═══════════════════════════════════════════════════════════════════
        # 🔴 DOPLNĚNO 17. 9. 2026 — JEDNA VÝJIMKA: CHYBĚJÍCÍ TABULKA
        # ═══════════════════════════════════════════════════════════════════
        # 🪤 Výše jsem napsal *„ten důvod odpadl, tabulka existuje všude"*.
        # ⛔ **Nebyla to celá pravda** a chytily mě až testy, které se ten den
        # poprvé po měsících podařilo spustit:
        #
        #   tests/test_garmin_widget_v2_2026_08.py::test_missing_table_fails_open
        #   „Kód nasazený PŘED migrací 0075 nesmí zastavit ingest z hodinek."
        #
        # ⭐ Ty testy ⛔ nepopisují minulost — popisují **okno při KAŽDÉM
        # nasazení**. Pořadí je `commit → backend → migrace`, takže mezi
        # startem nového kódu a doběhnutím migrace existuje chvíle, kdy nová
        # tabulka **ještě není**. V té chvíli by fail-closed **odstřihl
        # hodinky** — a to je přesně to, co se nikdy stát nesmí.
        #
        # ⭐⭐ PRAVIDLO: *„Ta situace už nemůže nastat" je tvrzení o ČASE,
        # ⛔ ne o kódu. Při každém dalším nasazení nastane znovu.*
        #
        # ⇒ Rozlišují se DVA různé druhy „nevím":
        #   1. 🟢 **tabulka neexistuje** = infrastruktura/okno nasazení
        #      ⇒ FAIL-OPEN, hodinky jedou dál (⭐ data stejně leží v téže DB,
        #        takže projít může leda prázdno)
        #   2. 🔴 **cokoli jiného** = skutečná vada kontroly
        #      ⇒ FAIL-CLOSED, odvolaný token ⛔ neprojde
        #
        # ❓ Rozhodnutí majitele 17. 9. 2026 („rozlišit oba případy").
        # 🛡️ Hlídají `test_missing_table_fails_open` (garmin_widget_v2)
        #    a `test_nedostupna_tabulka_hodinky_neodstrihne` (batch_isolation).
        _text = str(exc).lower()
        _chybi_tabulka = (
            "does not exist" in _text          # PostgreSQL, anglicky
            or "undefinedtable" in _text        # asyncpg třída výjimky
            or "neexistuje" in _text            # lokalizovaný server
        )
        if _chybi_tabulka:
            logger.warning(
                "device_token.check_skipped_missing_table",
                error=str(exc)[:200],
                # ⭐ Hlasitě: tohle smí nastat JEN v okně nasazení. Když to
                # v logu leží dýl než pár minut, migrace ⛔ nedoběhla.
                dopad="hodinky jedou dal (fail-open) — kontrola odvolani NEBEZI",
            )
            return
        logger.warning("device_token.check_failed", error=str(exc)[:200])
        raise DeviceTokenRevoked("kontrolu odvolání nelze provést") from exc

    if row is None:
        # `jti` bez evidence = token, o kterém nic nevíme. Tady už fail-open
        # neplatí: claim si nikdo nepřidá bez podpisu, takže tohle je buď
        # smazaný záznam, nebo token z jiné instalace.
        raise DeviceTokenRevoked("neznámý jti")
    if row[0] is not None:
        raise DeviceTokenRevoked("odvolaný token")


async def touch_last_seen(db: AsyncSession, jti: Optional[str]) -> None:
    """Zaznamenej „zařízení se ozvalo" — nejvýš jednou za
    :data:`LAST_SEEN_MIN_INTERVAL`.

    ⚠️ **Nikdy nevyhazuje.** Je to jen pohodlí pro výpis zařízení; kdyby zápis
    selhal, nesmí kvůli tomu propadnout příjem dat z hodinek.
    """
    if not jti:
        return
    try:
        cutoff = datetime.now(timezone.utc) - LAST_SEEN_MIN_INTERVAL
        await db.execute(
            update(DeviceToken)
            .where(
                DeviceToken.jti == jti,
                DeviceToken.revoked_at.is_(None),
                # NULL = ještě nikdy → OR podmínka přes coalesce by byla
                # zbytečně složitá; dvě jednoduché podmínky stačí.
                (DeviceToken.last_seen_at.is_(None))
                | (DeviceToken.last_seen_at < cutoff),
            )
            .values(last_seen_at=datetime.now(timezone.utc))
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("device_token.touch_failed", error=str(exc)[:200])


#: ⛔ Verze widgetu se vykresluje v dohledu, a přichází z CIZÍHO zařízení.
#: ⇒ Do DB smí jen přesný semver. ⛔ Ne „1.17.0-dev", ⛔ ne HTML, ⛔ ne nic
#: delšího. Co neprojde, se **zahodí potichu** — viz docstring níž.
_WIDGET_VERSION_RE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")

#: Jak často nejvýš přepisovat NEZMĚNĚNOU verzi. Změna se zapíše hned; tohle
#: je jen „pořád tam je" tep, aby ``widget_version_at`` neztrouchnivěl.
#: 288 cyklů denně → 1 zápis denně.
WIDGET_VERSION_REFRESH = timedelta(hours=24)


async def record_widget_version(
    db: AsyncSession, jti: Optional[str], raw: object
) -> None:
    """⌚ Zaznamenej verzi widgetu, kterou hodinky poslaly v dávce.

    ⚠️ **Nikdy nevyhazuje** — stejně jako :func:`touch_last_seen`. Je to
    doplňková informace pro dohled; ⛔ kdyby zápis selhal, ⛔ nesmí kvůli tomu
    propadnout příjem dat z hodinek. Zdravotní data mají přednost před
    inventářem.

    ⛔ PROČ SE NEPLATNÁ HODNOTA ZAHAZUJE POTICHU
    -------------------------------------------
    Alternativa by byla vrátit 4xx. ⛔ To by ale znamenalo, že **jedna pokažená
    verze zablokuje celou dávku vzorků** — hodinky by ji poslaly znovu, zase by
    spadla, a data by se zasekla NATRVALO. Je to přesně ten důvod, proč jsou
    ``metrics`` a ``activities`` v ``BatchRequest`` typované jako ``Any``.
    ⇒ Neplatná verze = server o verzi neví (což je pravda), ⛔ ne odmítnutá
    dávka.

    ⭐ ZÁPIS NENÍ PŘI KAŽDÉM CYKLU
    -----------------------------
    Hodinky se ozývají à 5 min. Zapisuje se, jen když se hodnota **změnila**,
    nebo když je poslední zápis starší než :data:`WIDGET_VERSION_REFRESH`.
    ⇒ 288 → ~1 zápis denně, a ``widget_version_at`` přitom pořád znamená
    „takhle čerstvá je ta informace", ⛔ ne „kdy se to naposledy přeinstalovalo".
    """
    if not jti or not isinstance(raw, str):
        return
    version = raw.strip()
    if not _WIDGET_VERSION_RE.match(version):
        # ⚠️ Logujeme useknuté, ⛔ ne celé: je to text z cizího zařízení.
        if version:
            logger.info("device_token.widget_version_ignored", value=version[:16])
        return
    try:
        now = datetime.now(timezone.utc)
        await db.execute(
            update(DeviceToken)
            .where(
                DeviceToken.jti == jti,
                DeviceToken.revoked_at.is_(None),
                # Změna → hned. Beze změny → nejvýš jednou za 24 h.
                (DeviceToken.widget_version.is_distinct_from(version))
                | (DeviceToken.widget_version_at.is_(None))
                | (DeviceToken.widget_version_at < now - WIDGET_VERSION_REFRESH),
            )
            .values(widget_version=version, widget_version_at=now)
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("device_token.widget_version_failed", error=str(exc)[:200])


async def list_for_user(db: AsyncSession, user_id: int) -> list[DeviceToken]:
    """Zařízení uživatele — i odvolaná (ať je v appce vidět historie)."""
    rows = await db.execute(
        select(DeviceToken)
        .where(DeviceToken.user_id == user_id)
        .order_by(DeviceToken.created_at.desc())
    )
    return list(rows.scalars().all())


async def revoke(db: AsyncSession, *, user_id: int, token_id: int) -> bool:
    """Odvolej JEDNO zařízení uživatele. Vrací ``False``, když řádek nepatří
    tomuhle uživateli nebo neexistuje (volající → 404).

    ⚠️ Podmínka ``user_id`` je v UPDATE záměrně: bez ní by šlo odvolat cizí
    zařízení znalostí ``id``. **Necommituje.**
    """
    result = await db.execute(
        update(DeviceToken)
        .where(
            DeviceToken.id == token_id,
            DeviceToken.user_id == user_id,
            DeviceToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    return bool(result.rowcount)


async def revoke_by_jti(db: AsyncSession, *, user_id: int, jti: Optional[str]) -> bool:
    """Odvolej PRÁVĚ TEN token, kterým se volající autentizoval.

    Používá ``POST /garmin-ciq/unpair``: hodinky odvolávají samy sebe, takže
    ``jti`` nepřichází z těla požadavku, ale z **ověřeného** tokenu.

    ⚠️ Podmínka ``user_id`` je tu i tak: ``jti`` sice nikdo cizí nezná, ale
    kdyby se sem někdy dostal ``jti`` z jiného zdroje než z ověřeného tokenu,
    nesmí jít odvolat cizí zařízení.

    Vrací ``True``, jen když se opravdu něco odvolalo. ``False`` znamená
    „už bylo odvolané" nebo „token ``jti`` vůbec nemá" (starý token před
    zavedením evidence, viz fail-open v docstringu modulu) — obojí je pro
    volajícího **úspěch**, endpoint je idempotentní. **Necommituje.**
    """
    if not jti:
        return False
    result = await db.execute(
        update(DeviceToken)
        .where(
            DeviceToken.jti == jti,
            DeviceToken.user_id == user_id,
            DeviceToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    return bool(result.rowcount)


async def revoke_superseded(
    db: AsyncSession,
    *,
    user_id: int,
    device_id: Optional[str],
    device_type: str = "garmin_ciq",
    keep_jti: Optional[str] = None,
) -> int:
    """Odvolej starší tokeny TÉHOŽ zařízení téhož uživatele. Vrací počet.

    ⛔ **Proč to musí být.** Trojí spárování jedněch hodinek k jednomu účtu
    zanechávalo **tři současně platné roční tokeny**. Uživatel v seznamu
    zařízení vidí tři řádky, odvolá „ty svoje" a přesto zůstane platný token,
    o kterém neví — a odpárování na hodinkách (které smaže jen jejich
    ``Storage``) ho neodvolá vůbec.

    ⚠️ **POŘADÍ JE NOSNÉ.** Volá se PŘED :func:`register_issued_token`, takže
    právě vydávaný token v DB ještě není a nemůže se sám zabít.
    ``keep_jti`` je druhá pojistka pro případ, že by někdo pořadí prohodil.

    ⚠️ Co se ZÁMĚRNĚ nefiltruje pryč a co ano:
      * ``user_id`` — bez něj by přepárování shodilo hodinky někoho jiného,
        kdo má (náhodou nebo schválně) stejné ``device_id``,
      * ``device_type`` — token k jinému typu zařízení s touhle změnou nemá nic
        společného,
      * ``device_id IS NULL`` se nikdy netrefí (SQL ``= NULL`` nikdy neplatí),
        takže tokeny z ``/auth/device-token`` (ty ``device_id`` neevidují)
        zůstávají — a je to správně, nevíme, kterých hodinek jsou,
      * už **prošlé** tokeny se nechávají být: odvolávat je je bezúčelné
        a v seznamu zařízení by to lhalo o tom, co se stalo.

    **Necommituje** — commit dělá volající společně s vydáním nového tokenu,
    ať odvolání a vydání padnou nebo projdou dohromady.
    """
    normalized = (device_id or "").strip()
    if not normalized:
        # Bez identity zařízení nejde říct, co je „ten samý" token. Odvolat
        # všechno by odstřihlo i legitimní jiné hodinky téhož účtu.
        return 0

    now = datetime.now(timezone.utc)
    conditions = [
        DeviceToken.user_id == user_id,
        DeviceToken.device_id == normalized,
        DeviceToken.device_type == device_type,
        DeviceToken.revoked_at.is_(None),
        (DeviceToken.expires_at.is_(None)) | (DeviceToken.expires_at > now),
    ]
    if keep_jti:
        conditions.append(DeviceToken.jti != keep_jti)

    result = await db.execute(
        update(DeviceToken).where(*conditions).values(revoked_at=now)
    )
    count = int(result.rowcount or 0)
    if count:
        logger.info(
            "device_token.superseded",
            user_id=user_id,
            revoked=count,
            device_type=device_type,
        )
    return count


async def revoke_all_for_user(db: AsyncSession, user_id: int) -> int:
    """Odvolej všechna zařízení uživatele. Vrací počet. **Necommituje.**

    Určeno pro budoucí napojení na změnu/reset hesla — dnes to volá jen
    uživatel sám z appky. (Pozor: připojení na změnu hesla by při dnešním
    fail-openu stejně neodstřihlo tokeny BEZ ``jti``.)
    """
    result = await db.execute(
        update(DeviceToken)
        .where(DeviceToken.user_id == user_id, DeviceToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    return int(result.rowcount or 0)
