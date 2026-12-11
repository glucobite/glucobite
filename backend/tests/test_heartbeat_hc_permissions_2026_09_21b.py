"""🩺 ``hc_permissions_granted`` v tepu telefonu (dávka C1, 2026-09-21).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Dohled do 21. 9. 2026 ⛔ nevěděl, jestli má appka oprávnění k Health
Connectu. Když ho uživatel odebere, data z Health Connectu přestanou chodit a
dohled to pozná až po prahu čerstvosti — ❔ „nevíme proč". Tep telefonu je
místo, kde telefon o sobě říká, co umí; tohle pole je chybějící sourozenec
``perm_notifications`` & spol.

🔴 Pořadí nasazení je **backend první**: kontrakt tepu má ``extra="forbid"``.
Kdyby mobil pole poslal dřív, než ho backend zná, skončil by KAŽDÝ tep 422
a dohled nad pacientem by přestal existovat. ⇒ První test tady je přesně
o tom: pole se PŘIJME, nespadne to.

⭐ Tři stavy: ``True`` / ``False`` / ``None`` = ❔ nevíme. ⛔ ``None`` NENÍ
``False`` — a tenhle soubor to hlídá na každé vrstvě zvlášť:
schéma → model + migrace → uložení → vyhodnocení pro dohled.

⚠️ Proč ``None`` ZÁMĚRNĚ ⛔ nedává nález ``hc_permissions_unknown``: Health
Connect ⛔ nesedí na cestě hypo alarmu, a do vydání APK, které pole posílá,
by takový nález přepnul CELOU kohortu z „ok" na „unknown". Poplach, který je
špatně hned první den, se do třetího dne naučí člověk ignorovat. ❔ se
ukazuje jen v bloku ``permissions`` (karta pacienta), ⛔ ne v nálezech.
"""
from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from sqlalchemy import Boolean, select  # noqa: E402

from models.device_monitor_heartbeat import DeviceMonitorHeartbeat  # noqa: E402
from schemas.monitor_heartbeat import MonitorHeartbeatIn  # noqa: E402
from services import monitor_heartbeat_service  # noqa: E402
from services.patient_ops_service import Thresholds, evaluate_patient  # noqa: E402

FIELD = "hc_permissions_granted"
TH = Thresholds()

_BACKEND = Path(__file__).resolve().parents[1]
_MIGRATION = _BACKEND / "migrations" / "versions" / "0085_device_monitor_heartbeat_hc_permissions.py"


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _healthy_hb(now: datetime, **overrides) -> dict:
    """Zdravý tep — kopie vzoru z ``test_patient_ops_2026_08``, ⛔ bez HC pole
    (přesně tak vypadá tep z dnešního APK, které pole ještě neposílá)."""
    base = {
        "received_at": now - timedelta(minutes=5),
        "monitoring_enabled": True,
        "fgs_running": True,
        "last_reading_source": "dexcom_g7",
        "consecutive_failures": 0,
        "watchdog_armed_for": now + timedelta(minutes=40),
        "perm_notifications": True,
        "perm_battery_unrestricted": True,
        "perm_exact_alarms": True,
        "perm_dnd_policy": True,
        "dnd_bypass_active": True,
        "alarm_low_enabled": True,
        "cgm_source": "dexcom",
        "cgm_source_connected": True,
    }
    base.update(overrides)
    return base


def _series(end: datetime, *, minutes_back: int, step_min: int = 5) -> list[datetime]:
    return [end - timedelta(minutes=o) for o in range(0, minutes_back + 1, step_min)]


def _evaluate(now: datetime, hb: dict) -> dict:
    # 🩺 B7 (30. 9. 2026): nálezy HC vznikají jen u pacienta, u kterého se
    # Health Connect OČEKÁVÁ (`hc_expected=True`). Tenhle soubor měří
    # tři stavy oprávnění ⇒ pacient HC používá. Neočekávaný HC hlídá
    # `test_b7_hc_volitelny_2026_09_30.py`.
    return evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=hb,
        thresholds=TH,
        hc_expected=True,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1) SCHÉMA — pole se PŘIJME (🔴 jinak by každý tep z nového APK byl 422)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("value", [True, False, None])
def test_schema_prijme_vsechny_tri_stavy(value):
    """⭐ Tři stavy projdou ``extra="forbid"`` a NEPŘEKLOPÍ se navzájem."""
    payload = MonitorHeartbeatIn(device_id="abcd1234", hc_permissions_granted=value)
    assert getattr(payload, FIELD) is value


def test_schema_default_je_none_ne_false():
    """⛔ Starší APK pole neposílá ⇒ musí vyjít ❔ ``None``, ⛔ ne ``False``.
    ``False`` by z každého starého telefonu udělal „nemá oprávnění"."""
    payload = MonitorHeartbeatIn(device_id="abcd1234")
    assert getattr(payload, FIELD) is None


def test_schema_odmitne_nebool():
    """Pole je bool; řetězec „ano" ani číslo tudy neprojdou (pydantic strict
    není, ale nesmysl typu ``"maybe"`` musí spadnout na 422)."""
    with pytest.raises(ValidationError):
        MonitorHeartbeatIn(device_id="abcd1234", hc_permissions_granted="maybe")


def test_schema_stale_nema_float():
    """Pojistka z ``test_patient_ops_2026_08`` zopakovaná tady, aby bylo
    vidět, že bool ji nerozbil."""
    offenders = [
        n for n, f in MonitorHeartbeatIn.model_fields.items()
        if "float" in str(f.annotation).lower()
    ]
    assert offenders == []


# ═══════════════════════════════════════════════════════════════════════════
# 2) MODEL + MIGRACE 0085 — sloupec existuje, je nullable Boolean, bez defaultu
# ═══════════════════════════════════════════════════════════════════════════


def test_model_ma_sloupec_nullable_boolean_bez_defaultu():
    column = DeviceMonitorHeartbeat.__table__.columns[FIELD]
    assert isinstance(column.type, Boolean)
    assert column.nullable is True, "NULL = ❔ nevíme; NOT NULL by ❔ zakázalo."
    assert column.default is None and column.server_default is None, (
        "Default by z “nevíme” udělal tvrzení (starý řádek by najednou “měl”/“neměl”)."
    )


def test_migrace_0085_pridava_presne_tenhle_sloupec():
    """Migrace a model se nesmí rozejít v názvu ani tabulce — jinak nový kód
    padá na ``UndefinedColumn`` u KAŽDÉHO tepu. Čte se zdrojový text (AST),
    aby test nepotřeboval Alembic ani DB."""
    assert _MIGRATION.exists(), f"Chybí migrace {_MIGRATION}"
    tree = ast.parse(_MIGRATION.read_text(encoding="utf-8"))
    consts = {
        node.targets[0].id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Constant)
    }
    assert consts.get("revision") == "0085"
    assert consts.get("down_revision") == "0084", "Hlava před C1 byla 0084."
    assert consts.get("TABLE") == DeviceMonitorHeartbeat.__tablename__
    assert consts.get("COLUMN") == FIELD


def test_migrace_0085_je_jedina_s_touhle_revizi():
    """Dvě migrace se stejnou revizí = Alembic odmítne upgrade na serveru."""
    versions = _BACKEND / "migrations" / "versions"
    hits = [p.name for p in versions.glob("0085_*.py")]
    assert hits == [_MIGRATION.name], hits


def test_service_pole_propisuje_do_radku():
    """``record_heartbeat`` má EXPLICITNÍ allow-list — pole, které v něm
    není, se tiše zahodí a v DB zůstane NULL. Tohle by prošlo schématem i
    modelem a nikdo by si nevšiml."""
    assert FIELD in monitor_heartbeat_service._MAPPED_FIELDS


# ═══════════════════════════════════════════════════════════════════════════
# 3) VYHODNOCENÍ PRO DOHLED — tři stavy, tři různé výsledky
# ═══════════════════════════════════════════════════════════════════════════


def test_false_je_nalez_degraded_ne_critical():
    """Oprávnění PROKAZATELNĚ chybí ⇒ VIDĚT ano, budit ne. Health Connect
    ⛔ nenese glykémii, hypo alarm to neohrožuje."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now, hc_permissions_granted=False))
    assert "hc_permissions_missing" in result["reasons"]
    assert result["state"] == "degraded"
    assert result["permissions"][FIELD] is False


def test_none_neni_false_a_nedava_nalez():
    """❔ Nevíme ⇒ ⛔ žádný nález, stav zůstává ``ok`` — jinak by dnešní APK
    (pole neposílá) přepnulo celou kohortu do ``unknown``. ❔ je vidět
    v bloku ``permissions`` jako ``None``."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now))  # pole úplně chybí
    assert "hc_permissions_missing" not in result["reasons"]
    assert "hc_permissions_unknown" not in result["reasons"]
    assert result["state"] == "ok"
    assert FIELD in result["permissions"], "❔ musí být v kartě vidět, ne chybět."
    assert result["permissions"][FIELD] is None

    # Explicitní ``None`` (telefon poslal null) se chová STEJNĚ jako chybějící.
    explicit = _evaluate(now, _healthy_hb(now, hc_permissions_granted=None))
    assert explicit["reasons"] == result["reasons"]
    assert explicit["permissions"][FIELD] is None


def test_true_je_zelena():
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now, hc_permissions_granted=True))
    assert "hc_permissions_missing" not in result["reasons"]
    assert result["state"] == "ok"
    assert result["permissions"][FIELD] is True


def test_hc_pole_je_vnorene_ne_novy_klic_pacienta():
    """Dohled má fail-closed allow-list klíčů PRVNÍ úrovně pacienta
    (``api_client._PATIENT_KEYS``). Nový klíč nahoře by shodil CELÝ řez do
    „nevíme". Pole proto musí bydlet uvnitř ``permissions``."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now, hc_permissions_granted=False))
    assert set(result) == {
        "label", "state", "reasons", "cgm", "night_window",
        "heartbeat", "permissions", "watchdog", "app",
    }


def _walk(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)
    else:
        yield value


def test_vystup_stale_bez_floatu():
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now, hc_permissions_granted=False))
    assert not any(isinstance(v, float) for v in _walk(result))


# ═══════════════════════════════════════════════════════════════════════════
# 4) KONEC-KONEC PŘES DB — endpoint přijme pole a uloží ho (tři stavy)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [True, False, None])
async def test_endpoint_prijme_a_ulozi_tri_stavy(client, auth_headers, db, test_user, value):
    """🔴 To hlavní z C1: tep s novým polem ⛔ NESMÍ skončit 422 — a to, co
    telefon poslal, musí být v řádku beze změny (``None`` zůstane NULL)."""
    resp = await client.post(
        "/api/v1/monitor-heartbeat",
        json={"device_id": f"hc-test-{value}", "hc_permissions_granted": value},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text

    row = (
        await db.execute(
            select(DeviceMonitorHeartbeat).where(
                DeviceMonitorHeartbeat.user_id == test_user.id,
                DeviceMonitorHeartbeat.device_id == f"hc-test-{value}",
            )
        )
    ).scalar_one()
    assert getattr(row, FIELD) is value


@pytest.mark.asyncio
async def test_endpoint_dalsi_tep_bez_pole_prepise_na_null(client, auth_headers, db, test_user):
    """Tep je POSLEDNÍ ZNÁMÝ STAV, ne historie: když další tep pole nenese
    (starší APK po downgrade), řádek má ❔ NULL, ⛔ ne zkamenělé ``False``."""
    for body in (
        {"device_id": "hc-test-seq", "hc_permissions_granted": False},
        {"device_id": "hc-test-seq"},
    ):
        resp = await client.post("/api/v1/monitor-heartbeat", json=body, headers=auth_headers)
        assert resp.status_code == 200, resp.text

    row = (
        await db.execute(
            select(DeviceMonitorHeartbeat).where(
                DeviceMonitorHeartbeat.user_id == test_user.id,
                DeviceMonitorHeartbeat.device_id == "hc-test-seq",
            )
        )
    ).scalar_one()
    assert getattr(row, FIELD) is None


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
