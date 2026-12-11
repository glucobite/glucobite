"""🔒 Dvě tiché díry z rozboru widgetu — obě opravené 8. 9. 2026.

⭐ SPOLEČNÝ JMENOVATEL: obojí byla **ochrana, která nechránila**.
V obou případech kód *vypadal*, že problém řeší, a v obou by při skutečném
selhání propadl někam, kde by ho nikdo nehledal.

    1. ``assert_not_revoked()`` — široký ``except Exception`` kolem SELECTu.
       Fail-open je tam ZÁMĚR (kód nasazený před migrací nesmí odstřihnout
       hodinky), ⛔ ale spolkl by i ``DeviceTokenRevoked``: odvolaný token by
       prošel jako platný. ⇒ Vlastní výjimka i ``CancelledError`` se teď
       propouštějí dál.

    2. Ukládání aktivit v ``/garmin-ciq/batch`` — holý ``try/except``.
       Zachytil výjimku, ⛔ ale neoddělil zápis od transakce: po chybě je
       v PostgreSQL **celá transakce vadná** a následný ``commit()`` selže
       ``InFailedSqlTransaction``. ⇒ Jeden pokažený trénink by shodil zápis
       vzorků, které už byly uložené — tedy přesně to, čemu měl ten ``try``
       zabránit. ⇒ ``async with db.begin_nested()`` (SAVEPOINT).

⛔ Tenhle soubor ZÁMĚRNĚ nesahá na DB ani na síť — je to čtení zdrojáku
(``ast``) a jeden běh s atrapou. Musí jít spustit i tam, kde Postgres není.

    cd backend && pytest tests/test_batch_isolation_2026_09_08.py
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from services.device_token_service import DeviceTokenRevoked, assert_not_revoked

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ROUTER = _REPO_ROOT / "backend" / "routers" / "garmin_ciq.py"


# ═══════════════════════════════════════════════════════════════════════════
# 1) assert_not_revoked — fail-open ANO, ⛔ ale ne přes vlastní verdikt
# ═══════════════════════════════════════════════════════════════════════════

class _RozbitaDb:
    """SELECT spadne — atrapa nedostupné tabulky (kód před migrací 0075)."""

    async def execute(self, statement):  # noqa: ANN001
        raise RuntimeError("relation \"device_tokens\" does not exist")


class _OdvolavaDb:
    """SELECT sám vyhodí ``DeviceTokenRevoked``.

    ⚠️ Dnes to reálně nenastane — a právě proto to test hlídá. Ten ``try`` je
    široký a kdyby se dovnitř někdy dostalo rozhodnutí o platnosti tokenu,
    ⛔ spolklo by se **potichu**.
    """

    async def execute(self, statement):  # noqa: ANN001
        raise DeviceTokenRevoked("odvolaný token")


class _ZrusenaDb:
    async def execute(self, statement):  # noqa: ANN001
        import asyncio

        raise asyncio.CancelledError()


@pytest.mark.asyncio
async def test_nedostupna_tabulka_hodinky_neodstrihne():
    """⭐ Fail-open, který tam patří: rozbitý SELECT ⛔ nesmí odmítnout token."""
    await assert_not_revoked(_RozbitaDb(), {"jti": "abc"})  # ⛔ nesmí vyhodit


@pytest.mark.asyncio
async def test_odvolany_token_se_NEPOLYKA():
    """⛔⛔ NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    Kdyby se ``DeviceTokenRevoked`` spolkla, prošel by **odvolaný** token jako
    platný a widget by dál posílal data pod smazaným spárováním.
    ⭐ Fail-open je vědomý ústup pro JEDEN případ, ⛔ ne pravidlo
    „při potížích pusť dál".
    """
    with pytest.raises(DeviceTokenRevoked):
        await assert_not_revoked(_OdvolavaDb(), {"jti": "abc"})


@pytest.mark.asyncio
async def test_zruseni_ulohy_neni_chyba_dotazu():
    """⛔ Spolknutá ``CancelledError`` blokuje vypínání serveru.

    ⭐ Klasická asyncio past: široký ``except Exception`` ji nechytí (dědí
    z ``BaseException``), ale jakmile ji někdo do chytaných přidá, server
    přestane jít zastavit. Test drží, že se propouští dál.
    """
    import asyncio

    with pytest.raises(asyncio.CancelledError):
        await assert_not_revoked(_ZrusenaDb(), {"jti": "abc"})


@pytest.mark.asyncio
async def test_token_bez_jti_projde_beze_zmeny():
    """⭐ Regrese: chování pro tokeny bez ``jti`` se ⛔ nemění."""
    await assert_not_revoked(_RozbitaDb(), {})  # ⛔ nesmí vyhodit


# ═══════════════════════════════════════════════════════════════════════════
# 2) Aktivity v /batch běží v SAVEPOINTU
# ═══════════════════════════════════════════════════════════════════════════

def test_ukladani_aktivit_je_v_savepointu():
    """⛔⛔ Bez SAVEPOINTU ta ochrana NECHRÁNÍ.

    Po chybě uvnitř transakce PostgreSQL odmítne cokoli dalšího
    (``InFailedSqlTransaction``) ⇒ následný ``commit()`` vzorků selže.
    ⭐ Jeden pokažený trénink by tedy shodil data ze senzorů — přesně to,
    čemu měl ten ``try`` zabránit.

    ⚠️ Hledá se **tvar kódu** přes ``ast``, ⛔ ne podřetězec: v souboru je
    u toho místa dlouhý komentář, který slova ``begin_nested`` i ``try``
    obsahuje, a textový test by prošel i nad odstraněnou ochranou.
    """
    strom = ast.parse(_ROUTER.read_text(encoding="utf-8"))

    volani_ulozeni = []   # `_store_activities(...)` uvnitř `async with`
    for uzel in ast.walk(strom):
        if not isinstance(uzel, ast.AsyncWith):
            continue
        # Je to `async with db.begin_nested():`?
        je_savepoint = any(
            isinstance(polozka.context_expr, ast.Call)
            and isinstance(polozka.context_expr.func, ast.Attribute)
            and polozka.context_expr.func.attr == "begin_nested"
            for polozka in uzel.items
        )
        if not je_savepoint:
            continue
        for vnitrni in ast.walk(uzel):
            if (
                isinstance(vnitrni, ast.Call)
                and isinstance(vnitrni.func, ast.Name)
                and vnitrni.func.id == "_store_activities"
            ):
                volani_ulozeni.append(vnitrni)

    assert volani_ulozeni, (
        "`_store_activities` neběží uvnitř `async with db.begin_nested()`. "
        "⛔ Bez savepointu shodí jeden pokažený trénink i zápis vzorků."
    )


def test_v_routeru_je_prave_jedno_volani_ulozeni_aktivit():
    """⭐ Pojistka proti tomu, aby vedle chráněné cesty vznikla druhá.

    🪤 Kdyby někdo přidal další ``_store_activities(...)`` mimo savepoint,
    test výš by pořád procházel — našel by to první. ⇒ Hlídá se i počet.
    """
    strom = ast.parse(_ROUTER.read_text(encoding="utf-8"))
    vsechna = [
        u for u in ast.walk(strom)
        if isinstance(u, ast.Call)
        and isinstance(u.func, ast.Name)
        and u.func.id == "_store_activities"
    ]
    assert len(vsechna) == 1, (
        f"`_store_activities` se volá {len(vsechna)}×. ⭐ Chráněná cesta má "
        "být jedna — jinak se ta druhá dřív nebo později obejde bez savepointu."
    )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
