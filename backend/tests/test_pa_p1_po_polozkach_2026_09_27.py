"""PA-P1 — inzulin a glykémie PO JEDNOTLIVÝCH POLOŽKÁCH (O48 + O138, PREDAT
V2a-7 = V5-6, projekt po auditu 3).

Rozhodnutí majitele:
  * **O48** ⚖️ (V2a-M2 O-M2-3): ``POST /insulin/doses/`` má odmítat **po
    položkách** (``rejected_items``), ne 422 na celý request — stejná zásada
    jako O2 c (DK11: jedna položka nesmí potichu zablokovat ostatní data).
  * **O138 → B** („dle doporučení", spolu s V2a-7): i ostatní vady glykémie
    (hodnota mimo rozsah, čas z budoucnosti, rozbitá položka) chodí po
    položkách (``code`` ``out_of_range`` / ``future_timestamp`` /
    ``invalid_item``).

Co tu hlídáme:

1. ⭐ Modelová situace O138: 60 nočních glykémií, jedna má čas +20 min ⇒
   59 uloženo + 1 v ``rejected_items`` (``future_timestamp``,
   ``permanent=false`` — za pár minut projde). Dnes: 422, neuloží se NIC.
2. ⭐ Hodnota 50 mmol/l ⇒ ``out_of_range``, ``permanent=true`` (dnes blokuje
   celou dávku napořád).
3. ⭐ O48: jedna vadná dávka (500 U / čas z budoucnosti / neznámý typ) ⇒
   ostatní dávky se ULOŽÍ (vstup IOB), vadná v ``rejected_items``.
4. ⛔ Pojistky GB-002 a rozsahů dál platí: vadná položka se ⛔ NEULOŽÍ, jen
   se místo 422 na všechno odmítne sama.
5. Kontrakt staré APK 1.16.0: ``index`` + ``reason`` zůstávají,
   ``accepted + duplicate + len(rejected) == odeslané``; důvod validace se
   ⛔ nikdy nekryje se speciálními důvody ``dose_deleted`` /
   ``edited_amount_exceeds_100_units`` (mobil podle nich maže / označuje).
6. DK11: WARNING v logu (⛔ bez markeru telemetrie, jako V5-Z2) + počítadlo
   ``rejected_invalid_count`` v odpovědi i v souhrnném logu.
7. Pojistky tvaru požadavku (prázdná / příliš velká dávka, chybějící pole
   ``readings``/``doses``) zůstávají **422** — to je rozbitý klient, ne
   vadná položka.

⭐ Testy bez označení „pojistka" na kódu před opravou SPADLY (viz záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/PA-P1.md``).
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

import services.insulin_service as insulin_service_mod
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose

URL_G = "/api/v1/glucose/readings/"
URL_I = "/api/v1/insulin/doses/"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _g(value: float = 6.0, *, ts: datetime | None = None, source: str = "libre_api",
       key: str | None = None) -> dict:
    return {
        "value": value,
        "timestamp": (ts or _now() - timedelta(minutes=5)).isoformat(),
        "source": source,
        "idempotency_key": key or str(uuid.uuid4()),
    }


def _d(amount: float = 4.0, *, ts: datetime | None = None, key: str | None = None,
       **kw) -> dict:
    return {
        "amount": amount,
        "insulin_type": kw.pop("insulin_type", "rapid"),
        "insulin_name": kw.pop("insulin_name", "NovoRapid"),
        "timestamp": (ts or _now() - timedelta(minutes=10)).isoformat(),
        "source": kw.pop("source", "manual"),
        "idempotency_key": key or str(uuid.uuid4()),
        **kw,
    }


async def _pocet_g(db, uid: int) -> int:
    return (await db.execute(
        select(func.count()).select_from(GlucoseReading).where(GlucoseReading.user_id == uid)
    )).scalar_one()


async def _davky(db, uid: int) -> list[InsulinDose]:
    return list((await db.execute(
        select(InsulinDose).where(InsulinDose.user_id == uid).order_by(InsulinDose.timestamp)
    )).scalars())


def _kontrakt_stare_apk(data: dict, odeslano: int) -> None:
    """Mobil 1.16.0: označí odeslané jen když počty sedí; čte ``index``."""
    rej = data["rejected_items"]
    assert data["accepted_count"] + data["duplicate_count"] + len(rej) == odeslano
    indexy = [r["index"] for r in rej]
    assert len(indexy) == len(set(indexy)), "jeden index = jedna položka"
    assert indexy == sorted(indexy)
    for r in rej:
        assert isinstance(r["index"], int) and 0 <= r["index"] < odeslano
        assert isinstance(r["reason"], str) and r["reason"]
        # Stará APK: `dose_deleted` ⇒ smaže dávku lokálně; tenhle důvod
        # smí dát JEN oprava smazané dávky, ⛔ nikdy validace.
        assert r["reason"] not in ("dose_deleted", "edited_amount_exceeds_100_units")


@pytest.fixture
def bez_prepoctu(monkeypatch):
    """Post-commit přepočet IOB by šel na ostrý engine na pozadí ⇒ zachytit."""
    volani: list = []

    def _fake(user_id, casy):
        volani.append((user_id, list(casy)))

    from services import recalc_invalidation

    monkeypatch.setattr(recalc_invalidation, "schedule_iob_recalc_after_dose_save", _fake)
    return volani


# ═════════════════════════════════════════════════════════════════════════════
# 1) GLYKÉMIE — O138 B
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o138_60_nocnich_jedna_z_budoucnosti(client, auth_headers, db, test_user):
    """⭐ Modelová situace O138: 60 nočních glykémií (po 5 min), jedna má kvůli
    špatně nastaveným hodinám čas o 20 min v budoucnosti. Dnes 422 ⇒ neuloží se
    ani jedna. Po opravě: 59 uloženo, ta jedna odmítnutá jako PŘECHODNÁ
    (za pár minut „zestárne" a projde) — mobil ji nechá čekat."""
    konec = _now() - timedelta(minutes=1)
    noc = [_g(5.5 + (i % 7) * 0.2, ts=konec - timedelta(minutes=5 * i)) for i in range(60)]
    noc[37]["timestamp"] = (_now() + timedelta(minutes=20)).isoformat()

    resp = await client.post(URL_G, json={"readings": noc}, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 59
    assert data["duplicate_count"] == 0
    assert len(data["rejected_items"]) == 1
    rej = data["rejected_items"][0]
    assert rej["index"] == 37
    assert rej["code"] == "future_timestamp"
    assert rej["permanent"] is False
    assert data["rejected_invalid_count"] == 1
    assert data["rejected_unknown_source_count"] == 0
    _kontrakt_stare_apk(data, 60)
    assert await _pocet_g(db, test_user.id) == 59


@pytest.mark.asyncio
async def test_o138_hodnota_50_mmol_trvale_odmitnuta_zbytek_ulozen(
    client, auth_headers, db, test_user
):
    """⭐ Vadný záznam 50 mmol/l by dnes blokoval celou dávku NAPOŘÁD (DK11).
    Po opravě: jen ta položka ``out_of_range`` + ``permanent=true``."""
    body = {"readings": [
        _g(6.2, ts=_now() - timedelta(minutes=15)),
        _g(50.0, ts=_now() - timedelta(minutes=10)),
        _g(0.2, ts=_now() - timedelta(minutes=9)),
        _g(5.9, ts=_now() - timedelta(minutes=5)),
    ]}
    resp = await client.post(URL_G, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 2
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (1, "out_of_range", True),
        (2, "out_of_range", True),
    ]
    assert data["rejected_invalid_count"] == 2
    _kontrakt_stare_apk(data, 4)
    assert await _pocet_g(db, test_user.id) == 2
    # ⛔ Mez rozsahu dál platí: nic mimo 0,5–40 v DB.
    hodnoty = (await db.execute(
        select(GlucoseReading.value).where(GlucoseReading.user_id == test_user.id)
    )).scalars().all()
    assert all(0.5 <= v <= 40.0 for v in hodnoty)


@pytest.mark.asyncio
async def test_o138_rozbita_polozka_je_invalid_item(client, auth_headers, db, test_user):
    """Chybějící pole, zdroj delší než DB sloupec, položka, která není objekt ⇒
    ``invalid_item`` + ``permanent=true``; platné položky vedle se uloží.
    (Dřív 422 na celou dávku — ``test_v5z2…::test_jina_chyba_polozky…``.)"""
    bez_klice = _g(6.0)
    del bez_klice["idempotency_key"]
    body = {"readings": [
        _g(6.1),
        bez_klice,
        _g(6.0, source="x" * 51),
        "neni-objekt",
        _g(6.3, ts=_now() - timedelta(minutes=2)),
    ]}
    resp = await client.post(URL_G, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 2
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (1, "invalid_item", True),
        (2, "invalid_item", True),
        (3, "invalid_item", True),
    ]
    _kontrakt_stare_apk(data, 5)
    assert await _pocet_g(db, test_user.id) == 2


@pytest.mark.asyncio
async def test_glykemie_roky_v_budoucnosti_je_trvala_a_neulozi_se(
    client, auth_headers, db, test_user
):
    """Rozbité hodiny (rok napřed) ⇒ ``future_timestamp`` TRVALE (čekáním se
    nespraví) — mobil ji přestane cyklit a ukáže. ⛔ Pojistka z 28. 8. 2026
    (hodnota z budoucnosti se nesmí stát navždy „nejnovější") dál drží."""
    body = {"readings": [_g(6.0), _g(4.0, ts=_now() + timedelta(days=365))]}
    resp = await client.post(URL_G, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    rej = resp.json()["rejected_items"]
    assert [(r["index"], r["code"], r["permanent"]) for r in rej] == [
        (1, "future_timestamp", True)
    ]
    assert await _pocet_g(db, test_user.id) == 1
    nejnovejsi = (await db.execute(
        select(func.max(GlucoseReading.timestamp)).where(GlucoseReading.user_id == test_user.id)
    )).scalar_one()
    assert nejnovejsi <= _now()


@pytest.mark.asyncio
async def test_glykemie_neznamy_zdroj_a_vadna_hodnota_spolu(client, auth_headers, db, test_user):
    """Kódy se nepletou: neznámý zdroj zůstává ``unknown_source`` (V5-Z2),
    vadná hodnota ``out_of_range``; počítadla zvlášť."""
    body = {"readings": [_g(6.0, source="juggluco_bridge"), _g(45.0), _g(6.2)]}
    resp = await client.post(URL_G, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert [(r["index"], r["code"]) for r in data["rejected_items"]] == [
        (0, "unknown_source"), (1, "out_of_range"),
    ]
    assert data["rejected_unknown_source_count"] == 1
    assert data["rejected_invalid_count"] == 1
    assert data["accepted_count"] == 1
    _kontrakt_stare_apk(data, 3)


@pytest.mark.asyncio
async def test_glykemie_prechodna_polozka_projde_po_zestarnuti(
    client, auth_headers, db, test_user, monkeypatch
):
    """Kontrakt ``permanent=false``: tatáž položka poslaná znovu, až čas
    serveru dožene hodiny telefonu, se uloží (mobil ji proto nechá čekat)."""
    from schemas import glucose as glucose_schema

    ts = _now() + timedelta(minutes=20)
    polozka = _g(6.0, ts=ts)
    r1 = await client.post(URL_G, json={"readings": [polozka]}, headers=auth_headers)
    assert r1.json()["rejected_items"][0]["permanent"] is False
    # Simulace „za 10 minut": povolená tolerance se posune (hodiny serveru).
    monkeypatch.setattr(glucose_schema, "MAX_FUTURE_GLUCOSE_SKEW", timedelta(minutes=30))
    r2 = await client.post(URL_G, json={"readings": [polozka]}, headers=auth_headers)
    assert r2.status_code == 201
    assert r2.json()["accepted_count"] == 1
    assert await _pocet_g(db, test_user.id) == 1


# ═════════════════════════════════════════════════════════════════════════════
# 2) INZULIN — O48
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o48_jedna_vadna_davka_neblokuje_ostatni(
    client, auth_headers, db, test_user, bez_prepoctu
):
    """⭐ Fronta v telefonu: 4 U k snídani, vadná dávka 500 U (překlep / chyba
    pera), 2 U korekce. Dnes 422 ⇒ server nemá ANI 4 U, ANI 2 U ⇒ IOB na
    serveru podhodnocený ⇒ větší návrh. Po opravě: 4 U + 2 U uložené,
    500 U odmítnutá ``out_of_range`` trvale."""
    body = {"doses": [
        _d(4.0, ts=_now() - timedelta(minutes=60)),
        _d(500.0, ts=_now() - timedelta(minutes=50)),
        _d(2.0, ts=_now() - timedelta(minutes=30)),
    ]}
    resp = await client.post(URL_I, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 2
    assert data["mutation_ack_version"] == 1
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (1, "out_of_range", True)
    ]
    assert data["rejected_invalid_count"] == 1
    _kontrakt_stare_apk(data, 3)
    assert [d.amount for d in await _davky(db, test_user.id)] == [4.0, 2.0]
    # Přepočet IOB se naplánoval pro obě PŘIJATÉ dávky (C21), ne pro odmítnutou.
    assert len(bez_prepoctu) == 1 and len(bez_prepoctu[0][1]) == 2


@pytest.mark.asyncio
async def test_o48_gb002_davka_z_budoucnosti_se_neulozi_ostatni_ano(
    client, auth_headers, db, test_user, bez_prepoctu
):
    """⛔ GB-002 dál platí (dávka z budoucnosti by vypadla z IOB): +1 h se
    ⛔ NEULOŽÍ — ale jen ona. Přechodná (hodiny telefonu napřed) ⇒
    ``permanent=false``; +3 dny ⇒ trvalá."""
    body = {"doses": [
        _d(3.0),
        _d(1.0, ts=_now() + timedelta(hours=1)),
        _d(1.5, ts=_now() + timedelta(days=3)),
    ]}
    resp = await client.post(URL_I, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (1, "future_timestamp", False),
        (2, "future_timestamp", True),
    ]
    _kontrakt_stare_apk(data, 3)
    davky = await _davky(db, test_user.id)
    assert [d.amount for d in davky] == [3.0]
    assert all(d.timestamp <= _now() + timedelta(minutes=2) for d in davky)


@pytest.mark.asyncio
async def test_o48_neznamy_typ_a_rozbita_davka_jsou_invalid_item(
    client, auth_headers, db, test_user, bez_prepoctu
):
    """Neznámý typ inzulinu (datový drift IOB), prázdné jméno, chybějící
    množství, položka, která není objekt ⇒ ``invalid_item`` trvale; platná
    dávka projde."""
    bez_mnozstvi = _d()
    del bez_mnozstvi["amount"]
    body = {"doses": [
        _d(2.0, insulin_type="novorapid"),
        _d(2.0, insulin_name=""),
        bez_mnozstvi,
        42,
        _d(5.0),
    ]}
    resp = await client.post(URL_I, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 1
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (0, "invalid_item", True),
        (1, "invalid_item", True),
        (2, "invalid_item", True),
        (3, "invalid_item", True),
    ]
    _kontrakt_stare_apk(data, 5)
    assert [d.amount for d in await _davky(db, test_user.id)] == [5.0]


@pytest.mark.asyncio
async def test_o48_vadna_oprava_nezmeni_ulozenou_davku(
    client, auth_headers, db, test_user, bez_prepoctu, monkeypatch
):
    """Oprava (``update_existing``) s časem z budoucnosti ⇒ odmítnutá jen ona,
    uložená dávka zůstává beze změny (GB-002 i pro opravy); jiná oprava
    v téže dávce projde."""
    async def _nic(*a, **k):
        return None

    monkeypatch.setattr(insulin_service_mod, "invalidate_after_dose_mutation", _nic)
    k1, k2 = str(uuid.uuid4()), str(uuid.uuid4())
    ts = _now() - timedelta(hours=1)
    r = await client.post(URL_I, json={"doses": [_d(8.0, ts=ts, key=k1), _d(2.0, ts=ts, key=k2)]},
                          headers=auth_headers)
    assert r.json()["accepted_count"] == 2

    body = {"doses": [
        _d(3.0, ts=_now() + timedelta(hours=2), key=k1, update_existing=True),
        _d(2.5, ts=ts, key=k2, update_existing=True),
    ]}
    resp = await client.post(URL_I, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["mutation_ack_version"] == 1
    assert [(r["index"], r["code"]) for r in data["rejected_items"]] == [(0, "future_timestamp")]
    assert data["duplicate_count"] == 1
    davky = {d.idempotency_key: d for d in await _davky(db, test_user.id)}
    assert davky[k1].amount == 8.0 and davky[k1].timestamp == ts
    assert davky[k2].amount == 2.5


@pytest.mark.asyncio
async def test_o48_odmitnuti_je_warning_v_logu_a_souhrn(
    client, auth_headers, monkeypatch, bez_prepoctu
):
    """DK11: každá odmítnutá položka = WARNING (index, kód, pole — ⛔ bez
    hodnoty dávky), souhrnný log nese počty podle kódu."""
    from schemas import batch_polozky

    spion = _SpionLog()
    monkeypatch.setattr(insulin_service_mod, "logger", spion)
    monkeypatch.setattr(batch_polozky, "logger", spion)
    body = {"doses": [_d(4.0), _d(500.0), _d(1.0, ts=_now() + timedelta(hours=1))]}
    resp = await client.post(URL_I, json=body, headers=auth_headers)
    assert resp.status_code == 201

    varovani = [u for u in spion.udalosti if u[1] == "insulin.batch_item_rejected"]
    assert [(u[0], u[2]["index"], u[2]["error_code"]) for u in varovani] == [
        ("warning", 1, "out_of_range"), ("warning", 2, "future_timestamp"),
    ]
    for _, _, kw in varovani:
        assert "500" not in str(kw), "hodnota dávky do logu nepatří"
        assert "error" not in kw, "⛔ marker telemetrie — stará APK by ji zaplavila"
    souhrn = [u for u in spion.udalosti if u[1] == "insulin.batch_processed"]
    assert souhrn and souhrn[0][2]["rejected"] == 2
    assert souhrn[0][2]["rejected_invalid"] == 2


@pytest.mark.asyncio
async def test_glykemie_odmitnuti_je_warning_v_logu(client, auth_headers, monkeypatch):
    from schemas import batch_polozky
    from services import glucose_service

    spion = _SpionLog()
    monkeypatch.setattr(glucose_service, "logger", spion)
    monkeypatch.setattr(batch_polozky, "logger", spion)
    resp = await client.post(URL_G, json={"readings": [_g(6.0), _g(55.0)]}, headers=auth_headers)
    assert resp.status_code == 201
    varovani = [u for u in spion.udalosti if u[1] == "glucose.batch_item_rejected"]
    assert len(varovani) == 1 and varovani[0][0] == "warning"
    assert varovani[0][2]["error_code"] == "out_of_range"
    assert varovani[0][2]["index"] == 1
    souhrn = [u for u in spion.udalosti if u[1] == "glucose.batch_processed"]
    assert souhrn and souhrn[0][2]["rejected_invalid"] == 1


def test_nove_klice_logu_jsou_na_allowlistu():
    """DK11: počítadlo z nových událostí nesmí z telemetrie tiše vypadnout
    jako neznámý klíč (vzor V5-Z2). ⛔ `user_id` dál NE."""
    from utils.log_redaction import LOG_CONTEXT_ALLOWLIST

    for klic in ("index", "error_code", "transient", "rejected", "rejected_invalid"):
        assert klic in LOG_CONTEXT_ALLOWLIST, klic
    assert "user_id" not in LOG_CONTEXT_ALLOWLIST


class _SpionLog:
    def __init__(self):
        self.udalosti: list[tuple[str, str, dict]] = []

    def _zapis(self, uroven):
        def f(event, **kw):
            self.udalosti.append((uroven, event, kw))
        return f

    def __getattr__(self, jmeno):
        if jmeno in ("warning", "info", "error", "debug", "exception"):
            return self._zapis(jmeno)
        raise AttributeError(jmeno)


# ═════════════════════════════════════════════════════════════════════════════
# 3) Rozdělení dávky na položky (jednotka) — NaN, pořadí indexů
# ═════════════════════════════════════════════════════════════════════════════

def test_nan_a_nekonecno_jsou_invalid_item():
    """Pojistka 2026-08-28 (NaN rozbil /sync/pull/v2) platí i po položkách."""
    from schemas.batch_polozky import rozdel_polozky
    from schemas.glucose import GlucoseReadingIngestItem
    from schemas.insulin import InsulinDoseItem

    platne, odmitnute = rozdel_polozky(
        [_g(math.nan), _g(6.0), _g(math.inf)], GlucoseReadingIngestItem,
        udalost="glucose.batch_item_rejected",
    )
    assert [i for i, _ in platne] == [1]
    assert [(r.index, r.code, r.permanent) for r in odmitnute] == [
        (0, "invalid_item", True), (2, "invalid_item", True),
    ]
    platne, odmitnute = rozdel_polozky(
        [_d(math.inf)], InsulinDoseItem, udalost="insulin.batch_item_rejected",
    )
    assert platne == [] and odmitnute[0].code == "invalid_item"


# ═════════════════════════════════════════════════════════════════════════════
# 4) Pojistky tvaru požadavku — dál 422 (rozbitý klient, ne vadná položka)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
@pytest.mark.parametrize("url,klic,strop", [(URL_G, "readings", 1440), (URL_I, "doses", 500)])
async def test_pojistka_tvar_pozadavku_zustava_422(client, auth_headers, url, klic, strop):
    assert (await client.post(url, json={klic: []}, headers=auth_headers)).status_code == 422
    assert (await client.post(url, json={}, headers=auth_headers)).status_code == 422
    assert (await client.post(url, json={klic: "x"}, headers=auth_headers)).status_code == 422
    polozka = _g() if klic == "readings" else _d()
    velka = {klic: [polozka] * (strop + 1)}
    assert (await client.post(url, json=velka, headers=auth_headers)).status_code == 422
