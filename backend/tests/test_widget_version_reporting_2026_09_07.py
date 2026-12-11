"""⌚ Hodinky hlásí svoji verzi — a nesmí tím nic rozbít (2026-09-07, migrace 0080).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Garmin widget byl **jediná ze čtyř součástí projektu, jejíž verzi nešlo zjistit
na dálku**. Od widgetu 1.17.0 ji posílá v těle ``POST /api/v1/garmin-ciq/batch``
a od migrace ``0080`` ji server ukládá do ``device_tokens``.

⭐ Tenhle test ⛔ nehlídá, že to „funguje". Hlídá **tři způsoby, jak by to
mohlo uškodit** — a všechny tři jsou v projektu doložené tím, že se to už
někdy stalo:

1. ⛔⛔ **Pokažená verze nesmí odmítnout celou dávku.** Kdyby ``widget_version``
   bylo v Pydanticu přísně typované, jedna vadná hodnota by poslala celou
   dávku vzorků do 422 — hodinky by ji zopakovaly, zase by spadla, a data by
   se zasekla **natrvalo**. Je to týž důvod, proč jsou ``metrics``
   a ``activities`` typované jako ``Any``.
2. ⛔ **Volný text z cizího zařízení se nesmí dostat do dohledu.**
   ``VARCHAR(32)`` uloží cokoli; filtr je v aplikaci a musí být těsný.
3. ⛔ **Nový klíč v per-pacientském řezu shodí CELÝ dohled.** Dohled má
   fail-closed allow-list (``api_client._PATIENT_KEYS``) — neznámý klíč na
   první úrovni = ``patient_ops_contract_mismatch`` a stránka Pacienti
   se nevykreslí vůbec. ⇒ Nová pole musí být **uvnitř ``app``**.

⛔ Tenhle soubor ZÁMĚRNĚ nesahá na DB ani na síť (``db`` je atrapa) — musí jít
spustit i tam, kde testovací Postgres není.

    cd backend && pytest tests/test_widget_version_reporting_2026_09_07.py
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

import pytest

from services.device_token_service import (
    WIDGET_VERSION_REFRESH,
    _WIDGET_VERSION_RE,
    record_widget_version,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]


class _FakeDb:
    """Atrapa session. ⭐ Jediné, co nás zajímá, je JESTLI se zapisovalo."""

    def __init__(self) -> None:
        self.calls: list[object] = []

    async def execute(self, statement):  # noqa: ANN001
        self.calls.append(statement)
        return None


# ═══════════════════════════════════════════════════════════════════════════
# 1) Filtr tvaru — ⛔ do zobrazovaného pole nesmí volný text
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("good", ["1.17.0", "0.0.1", "12.3.45", "999.999.999"])
def test_plain_semver_passes(good):
    assert _WIDGET_VERSION_RE.match(good), good


@pytest.mark.parametrize(
    "bad",
    [
        "1.17",                      # neúplné
        "1.17.0.1",                  # čtyři složky
        "1.17.0-dev",                # suffix
        "v1.17.0",                   # prefix
        "1. 17.0",                   # mezera UVNITŘ (strip řeší jen okraje)
        "<script>alert(1)</script>",  # ⛔ tohle se vykresluje v dohledu
        "1.17.0; DROP TABLE users",
        "1111.0.0",                  # čtyřmístná složka
        "",
        "   ",
        "nesmysl",
    ],
)
def test_junk_is_rejected(bad):
    assert not _WIDGET_VERSION_RE.match(bad.strip()), bad


def test_regex_is_anchored_at_both_ends():
    """🪤 Neukotvený regex by pustil ``zlo1.17.0zlo``.

    ⛔ Tohle není teoretická obava: hodnota jde z **cizího zařízení** rovnou
    do pole, které dohled vykresluje.
    """
    assert _WIDGET_VERSION_RE.pattern.startswith("^")
    assert _WIDGET_VERSION_RE.pattern.endswith("$")
    assert not _WIDGET_VERSION_RE.match("zlo1.17.0")
    assert not _WIDGET_VERSION_RE.match("1.17.0zlo")


# ═══════════════════════════════════════════════════════════════════════════
# 2) Zápis — ⛔ nikdy nevyhazuje, ⭐ a nezapisuje nesmysly
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw", [None, "", "   ", "1.17", "1.17.0-dev", 0, 1.17, [], {"v": "1.17.0"}, b"1.17.0"]
)
async def test_bad_value_writes_nothing(raw):
    """⛔ Ani špatný TYP nesmí skončit zápisem — a ⛔ nesmí vyhodit."""
    db = _FakeDb()
    await record_widget_version(db, "jti-abc", raw)
    assert db.calls == [], f"{raw!r} se nemělo zapsat"


@pytest.mark.asyncio
async def test_missing_jti_writes_nothing():
    """⭐ Bez ``jti`` není ke komu verzi přiřadit. ⛔ Ne hádat, ⛔ ne zapsat všem."""
    db = _FakeDb()
    await record_widget_version(db, None, "1.17.0")
    await record_widget_version(db, "", "1.17.0")
    assert db.calls == []


@pytest.mark.asyncio
async def test_good_value_writes_once():
    db = _FakeDb()
    await record_widget_version(db, "jti-abc", "1.17.0")
    assert len(db.calls) == 1


@pytest.mark.asyncio
async def test_surrounding_whitespace_is_tolerated():
    """⭐ Mezery kolem jsou vada přenosu, ⛔ ne útok. Ořízne se a uloží."""
    db = _FakeDb()
    await record_widget_version(db, "jti-abc", "  1.17.0\n")
    assert len(db.calls) == 1


@pytest.mark.asyncio
async def test_db_failure_never_propagates():
    """⛔⛔ NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    ⭐ Verze widgetu je **inventář**. Kdyby její zápis shodil ``/batch``,
    přišly by hodinky o možnost odeslat **naměřená data** kvůli kosmetickému
    údaji. ⇒ Zdravotní data mají přednost před inventářem.
    """
    class _AngryDb:
        async def execute(self, statement):  # noqa: ANN001
            raise RuntimeError("DB je pryč")

    await record_widget_version(_AngryDb(), "jti-abc", "1.17.0")  # ⛔ nesmí vyhodit


def test_refresh_interval_is_a_day_not_every_cycle():
    """⭐ Hodinky se ozývají à 5 min = 288× denně.

    Zápis při každém cyklu by byl 288 zbytečných UPDATE. ⛔ Ale úplně bez
    obnovy by ``widget_version_at`` ztrouchnivěl a přestal znamenat
    „takhle čerstvá je ta informace". ⇒ Kompromis: **změna hned, jinak 1×/den**.
    """
    assert timedelta(hours=1) < WIDGET_VERSION_REFRESH <= timedelta(days=7)


# ═══════════════════════════════════════════════════════════════════════════
# 3) Kontrakt ``/batch`` — ⛔ pokažená verze nesmí zaseknout data NATRVALO
# ═══════════════════════════════════════════════════════════════════════════

def test_batch_request_never_422s_on_a_broken_widget_version():
    """⛔⛔ Kdyby tohle spadlo, jedna vadná verze **natrvalo zasekne** vzorky.

    Hodinky posílají dávku znovu, dokud ji server nepotvrdí. 422 nad polem,
    které hodinky pošlou v každém cyklu, = nekonečná smyčka bez dat.
    ⇒ ``widget_version`` musí být volné (``Any``) a validovat se až v kódu.
    """
    from routers.garmin_ciq import BatchRequest

    for junk in ("1.17.0-dev", "x" * 500, 42, {"v": 1}, [], None, True):
        request = BatchRequest(metrics={}, widget_version=junk)
        assert request.widget_version == junk or request.widget_version is junk


def test_batch_request_still_works_without_the_field():
    """⭐ Widgety < 1.17.0 pole neposílají. ⛔ Nesmí kvůli tomu přestat fungovat."""
    from routers.garmin_ciq import BatchRequest

    assert BatchRequest(metrics={}).widget_version is None


# ═══════════════════════════════════════════════════════════════════════════
# 4) Řez pro dohled — ⛔ nový klíč nahoře by shodil CELOU stránku Pacienti
# ═══════════════════════════════════════════════════════════════════════════

def _patient(**kwargs):
    from services.patient_ops_service import evaluate_patient

    base = dict(
        now=datetime(2026, 9, 7, 12, 0, tzinfo=timezone.utc),
        label="P-abc123",
        cgm_last_at=None,
        night_timestamps=[],
        heartbeat=None,
    )
    base.update(kwargs)
    return evaluate_patient(**base)


def test_widget_fields_live_inside_app_not_at_top_level():
    """⛔⛔ Dohled má FAIL-CLOSED allow-list.

    ``admin-dashboard/app/api_client.py`` dělá ``set(patient) - _PATIENT_KEYS``
    a při neznámém klíči vyhodí ``patient_ops_contract_mismatch`` — ⛔ celá
    stránka Pacienti se pak nevykreslí. ⇒ ``widget_version`` patří **dovnitř
    ``app``**, ⛔ ne jako nový klíč pacienta.
    """
    patient = _patient(widget_version="1.17.0")
    povolene = {
        "label", "state", "reasons", "cgm", "night_window",
        "heartbeat", "permissions", "watchdog", "app",
    }
    assert set(patient) <= povolene, (
        f"Nový klíč nahoře: {set(patient) - povolene}. ⛔ Dohled by celý spadl "
        "do stavu NEVÍME — rozšiř _PATIENT_KEYS v api_client.py ve STEJNÉM commitu."
    )
    assert patient["app"]["widget_version"] == "1.17.0"


def test_no_watch_means_none_not_missing_key():
    """⭐ Když se hodinky neozvaly, klíč tam **je** a je ``None``.

    🪤 Chybějící klíč a ``None`` vypadají v Jinja stejně (obojí falsy) — ale
    ``Undefined`` se chová jinak při porovnání a už jednou to porušilo
    „pravidlo tří stavů". ⇒ Klíč musí existovat vždy.
    """
    patient = _patient()
    assert patient["app"]["widget_version"] is None
    assert patient["app"]["widget_version_at"] is None


def test_widget_version_at_is_an_iso_string_not_a_datetime():
    """⛔ Řez jde přes JSON. ⭐ A ⛔ žádný ``float`` — dohled má detektor
    (``_assert_no_floats``), který by celý řez označil za únik zdravotních dat.
    """
    seen = datetime(2026, 9, 7, 11, 30, tzinfo=timezone.utc)
    patient = _patient(widget_version="1.17.0", widget_version_at=seen)
    hodnota = patient["app"]["widget_version_at"]
    assert isinstance(hodnota, str) and hodnota.endswith("Z"), hodnota
    assert not isinstance(patient["app"]["widget_version"], float)


# ═══════════════════════════════════════════════════════════════════════════
# 5) Migrace — ⭐ existuje, navazuje a je vratná
# ═══════════════════════════════════════════════════════════════════════════

def test_migration_0080_follows_0079_and_is_reversible():
    path = (
        _REPO_ROOT / "backend" / "migrations" / "versions"
        / "0080_device_token_widget_version.py"
    )
    assert path.exists(), "Migrace 0080 chybí — bez ní backend pole zahodí."
    src = path.read_text(encoding="utf-8")
    assert re.search(r'^revision = "0080"', src, re.MULTILINE)
    assert re.search(r'^down_revision = "0079"', src, re.MULTILINE)
    # ⭐ Vratnost není formalita: bez `downgrade` se z nasazení nedá couvnout.
    assert "def downgrade" in src
    assert src.count("op.drop_column") == 2, "downgrade musí zahodit OBA sloupce"
    # ⛔ Aditivní migrace: nesmí nic mazat ani přepisovat v `upgrade`.
    upgrade = src.split("def upgrade")[1].split("def downgrade")[0]
    for zakazane in ("drop_table", "drop_column", "alter_column", "execute("):
        assert zakazane not in upgrade, (
            f"upgrade() obsahuje {zakazane} — migrace 0080 má být ČISTĚ aditivní."
        )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
