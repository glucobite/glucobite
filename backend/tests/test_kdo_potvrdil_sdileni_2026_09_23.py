"""🔎 KDO potvrzení sdílení tvrdí — verze klienta na tokenu (2026-09-23).

═══════════════════════════════════════════════════════════════════════════
⭐ CO SE TU HLÍDÁ
═══════════════════════════════════════════════════════════════════════════

Od 18. 9. 2026 (migrace 0084) se na ``report_tokens`` zapisuje **čas**, kdy
člověk potvrdil úkon „vydávám veřejný odkaz ven". ⛔ Nezapisovalo se, **která
verze appky** potvrzení vydala — a tedy **které znění věty** člověk viděl
(znění žije v ``.arb`` appky, mění se jen s verzí APK).

⇒ 23. 9. 2026: sloupec ``report_tokens.sharing_ack_client`` (migrace 0088),
pole ``sharing_ack_client`` v těle ``POST /export/generate``, brána
``_kdo_potvrdil``. Appka posílá ``DeviceContext.knownAppVersion`` — tentýž
řetězec jako ``app_version`` v heartbeatu dohledu. ⛔ Žádný nový mechanismus.

═══════════════════════════════════════════════════════════════════════════
🔴 FAIL-SAFE — chybějící údaj je NEZNALOST, ⛔ ne nula
═══════════════════════════════════════════════════════════════════════════

* APK ≤ 1.9.1+16 pole ⛔ neumí poslat ⇒ sloupec ``NULL`` = ❔ **nevíme**.
* ⛔ NIKDY se nedosazuje výchozí hodnota („unknown", verze serveru, ...).
* ⛔ NEBLOKUJE: zpráva pro lékaře vznikne stejně jako dřív.
* ⭐ Verze se zapíše JEN spolu s potvrzením — verze bez potvrzení by tvrdila
  „tenhle klient potvrdil", což se ⛔ nestalo.

⚠️ Testy běží BEZ DB (``--noconftest``).

Spuštění::

    DATABASE_URL=postgresql+asyncpg://u:p@localhost/x JWT_SECRET_KEY=x \\
    python -m pytest tests/test_kdo_potvrdil_sdileni_2026_09_23.py -q --noconftest
"""
import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
_EXPORT = _BACKEND / "routers" / "export_report.py"
_MIGRACE = _BACKEND / "migrations" / "versions" / "0088_report_token_sharing_ack_client.py"

_NYNI = datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc)


class _Telo:
    """Minimální náhrada ``ExportGenerateBody`` — jen to, co brána čte."""

    def __init__(self, potvrzeno, klient=None):
        self.sharing_acknowledged = potvrzeno
        self.sharing_ack_client = klient
        self.exclude_sources = []


def _kdo():
    from routers.export_report import _kdo_potvrdil

    return _kdo_potvrdil


# ═══════════════════════════════════════════════════════════════════════════
# A — ⭐ potvrzení + verze ⇒ doklad, KDO tvrdí
# ═══════════════════════════════════════════════════════════════════════════

def test_potvrzeni_s_verzi_zanecha_doklad_kdo():
    """⭐⭐ *Čas říká „někdo tehdy"; verze říká „tohle znění".*"""
    assert _kdo()(_Telo(True, "1.9.2+17"), _NYNI) == "1.9.2+17"


def test_verze_se_orizne_o_bile_znaky_ale_neprepisuje():
    """⭐ Řetězec se ukládá tak, jak přišel (jen bez okrajových mezer)."""
    assert _kdo()(_Telo(True, "  1.9.2+17 "), _NYNI) == "1.9.2+17"


# ═══════════════════════════════════════════════════════════════════════════
# B — ❔ NEVÍME — ⛔ nikdy výchozí hodnota, ⛔ nikdy blokace
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("klient", [None, "", "   "])
def test_chybejici_verze_je_nevime(klient):
    """🔴 Starší APK pole neposílá ⇒ ``None`` = ❔ *nevíme*.

    ⛔ Ne ``"unknown"``, ⛔ ne ``""``, ⛔ ne verze serveru. *Chybějící údaj
    je NEZNALOST, ⛔ ne nula.*
    """
    assert _kdo()(_Telo(True, klient), _NYNI) is None


def test_bez_tela_je_nevime_a_nespadne():
    """⭐ Požadavek úplně bez těla (APK ≤ 1.9.0+15) ⛔ nesmí spadnout."""
    assert _kdo()(None, None) is None


def test_verze_bez_potvrzeni_se_nezapise():
    """🔴 Verze bez potvrzení nemá co dokládat.

    🪤 Kdyby se zapsala, sloupec by tvrdil „klient 1.9.2+17 něco potvrdil"
    u tokenu, kde ``sharing_acknowledged_at`` je NULL. ⛔ Dvě kolonky
    dokladu by si odporovaly.
    """
    assert _kdo()(_Telo(None, "1.9.2+17"), None) is None


def test_neretezec_je_nevime():
    """🪤 Brána rozhoduje typem — cokoli, co není ``str``, je ❔ *nevíme*."""
    assert _kdo()(_Telo(True, 17), _NYNI) is None


# ═══════════════════════════════════════════════════════════════════════════
# C — ⭐ ŘETĚZ AŽ K DOKLADU: schéma, model, migrace, navázání
# ═══════════════════════════════════════════════════════════════════════════

def test_schema_ma_pole_a_vychozi_je_nevime():
    from schemas.export import ExportGenerateBody

    assert ExportGenerateBody().sharing_ack_client is None, (
        "🔴 Výchozí hodnota ⛔ není `None` ⇒ starší APK by se tvářilo, že "
        "poslalo verzi. ❔ Výchozí stav je *nevíme*."
    )
    telo = ExportGenerateBody(sharing_acknowledged=True, sharing_ack_client="1.9.2+17")
    assert telo.sharing_ack_client == "1.9.2+17"


def test_schema_ma_stejny_strop_jako_heartbeat():
    """⭐ „Tentýž způsob" jako heartbeat ⇒ i tentýž strop délky (32)."""
    from pydantic import ValidationError

    from schemas.export import ExportGenerateBody
    from schemas.monitor_heartbeat import MonitorHeartbeatIn

    hb = MonitorHeartbeatIn.model_fields["app_version"]
    ex = ExportGenerateBody.model_fields["sharing_ack_client"]
    hb_max = next((m.max_length for m in hb.metadata if hasattr(m, "max_length")), None)
    ex_max = next((m.max_length for m in ex.metadata if hasattr(m, "max_length")), None)
    assert hb_max == ex_max == 32
    with pytest.raises(ValidationError):
        ExportGenerateBody(sharing_ack_client="x" * 33)


def test_model_ma_sloupec_bez_defaultu():
    from models.report_token import ReportToken

    sloupec = ReportToken.__table__.columns["sharing_ack_client"]
    assert sloupec.nullable is True, (
        "🔴 Sloupec je NOT NULL ⇒ token vydaný starším APK by ⛔ nešel založit."
    )
    assert sloupec.default is None and sloupec.server_default is None, (
        "🔴🔴 Sloupec má DEFAULT ⇒ ❔ *nevíme* by se tiše změnilo v konkrétní "
        "verzi u KAŽDÉHO tokenu. ⛔ To je falešný doklad."
    )
    assert sloupec.type.length == 32


def test_migrace_je_additivni_nullable_bez_backfillu():
    zdroj = _MIGRACE.read_text(encoding="utf-8")
    assert 'revision = "0088"' in zdroj
    assert 'down_revision = "0087"' in zdroj
    assert "nullable=True" in zdroj
    assert "server_default" not in zdroj, (
        "🔴 Migrace dává sloupci server_default ⇒ vyrobila by doklad tam, "
        "kde ⛔ žádný nebyl."
    )
    kod = "\n".join(r for r in zdroj.splitlines() if not r.lstrip().startswith("#"))
    # ⛔ Backfill = UPDATE nad existujícími řádky. V kódu (mimo docstring)
    # nesmí být — docstring o něm mluvit smí (vysvětluje, proč se nedělá).
    telo_kodu = kod.split('"""')[-1]
    assert "UPDATE" not in telo_kodu.upper().replace("UPGRADE", ""), (
        "🔴 Migrace dělá backfill. ❔ Historický NULL je *nevíme* a zůstává."
    )
    assert "op.drop_table" not in zdroj and "op.drop_column(TABLE, COLUMN)" in zdroj


def test_endpoint_branu_vola_a_zapisuje_na_token():
    """🪤 Funkce, kterou nikdo nevolá, nic nedokládá."""
    strom = ast.parse(_EXPORT.read_text(encoding="utf-8"))
    generate = next(
        (u for u in ast.walk(strom)
         if isinstance(u, (ast.FunctionDef, ast.AsyncFunctionDef))
         and u.name == "generate_report"),
        None,
    )
    assert generate is not None
    volana = {
        u.func.id for u in ast.walk(generate)
        if isinstance(u, ast.Call) and isinstance(u.func, ast.Name)
    }
    assert "_kdo_potvrdil" in volana, "🔴 `generate_report` ⛔ nevolá `_kdo_potvrdil`."
    klice = {
        kw.arg for u in ast.walk(generate)
        if isinstance(u, ast.Call) and isinstance(u.func, ast.Name)
        and u.func.id == "ReportToken"
        for kw in u.keywords
    }
    assert "sharing_ack_client" in klice, (
        "🔴 Verze klienta se na `ReportToken` ⛔ nezapisuje ⇒ doklad se zahodí."
    )
