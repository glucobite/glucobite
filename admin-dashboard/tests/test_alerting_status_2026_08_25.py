"""OPS vlna 0 / KROK 6 — stav hlídače alertů musí jít zjistit ZVENČÍ.

PROČ TENHLE TEST EXISTUJE
-------------------------
Do 25. 8. 2026 nebylo jak poznat, jestli dohledový dashboard vůbec umí
zakřičet. `/ready` vracelo `ready` úplně stejně s hlídačem i bez něj; jediná
stopa po chybějícím secretu `ha-webhook-url` byla JEDNA řádka
`alert_watcher.disabled_missing_or_invalid_config` v logu při startu.

To je porušení pravidla o pozitivní detekci: hlídá se STAV („umí to zakřičet?"),
ne příznak selhání. Dohled, o kterém nevíš, jestli hlídá, je horší než žádný —
protože se na něj spoléháš.

Rozlišujeme tři stavy, a hlavně dva poslední od sebe:
  armed         — běží
  off           — vypnuto VĚDOMĚ (ALERTING_ENABLED=false)
  misconfigured — ⛔ zapnuto, ale nepostavil se → NECHODÍ NIC
"""
from __future__ import annotations

from app.config import DashboardSettings
from app.main import create_app
from fastapi.testclient import TestClient


class _FakeBackend:
    """Minimální náhrada DashboardApiClient — testujeme jen stavové pole."""


def _client(*, alerting_enabled: bool, watcher: object | None) -> TestClient:
    settings = DashboardSettings(alerting_enabled=alerting_enabled)
    app = create_app(
        settings=settings,
        api_client=_FakeBackend(),  # type: ignore[arg-type]
        alert_watcher=watcher,  # type: ignore[arg-type]
    )
    return TestClient(app)


class _StubWatcher:
    async def run(self) -> None:  # pragma: no cover — jen drží task naživu
        import asyncio

        await asyncio.Event().wait()


def test_armed_kdyz_hlidac_bezi():
    with _client(alerting_enabled=True, watcher=_StubWatcher()) as client:
        assert client.get("/ready").json()["alerting"] == "armed"
        assert client.get("/health").json()["alerting"] == "armed"


def test_off_kdyz_je_alerting_vedome_vypnuty():
    with _client(alerting_enabled=False, watcher=None) as client:
        assert client.get("/ready").json()["alerting"] == "off"


def test_misconfigured_kdyz_je_zapnuty_ale_hlidac_chybi():
    """⛔ Tenhle stav je celý smysl změny.

    Zapnutý alerting bez postaveného hlídače = uživatel si myslí, že je hlídaný,
    a přitom nechodí NIC. Dřív k nerozeznání od `armed`.
    """
    with _client(alerting_enabled=True, watcher=None) as client:
        assert client.get("/ready").json()["alerting"] == "misconfigured"
        assert client.get("/health").json()["alerting"] == "misconfigured"


def test_alerting_nikdy_neshodi_ready_na_503():
    """Dashboard bez notifikací je pořád užitečný a NESMÍ kvůli nim spadnout deploy.

    `redeploy.sh` čeká na `/ready` — kdyby `misconfigured` vracelo 503,
    chybějící webhook by shodil celé nasazení dohledu.
    """
    with _client(alerting_enabled=True, watcher=None) as client:
        response = client.get("/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
