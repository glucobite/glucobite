"""v2 change-feed (`GET /api/v1/sync/pull/v2`) — testy proti TICHÉ ztrátě dat.

PROČ tenhle soubor vznikl (2026-08-05): v2 feed **běží na produkci** (migrace
0061/0062) a obsluhuje záchranné sacharidy, krevní tlak, HbA1c, váhu a stav
náplně pera — a **neměl jediný test**. Je to cesta „nový telefon = stejná
data". Když selže, pacient si přenese appku a **tiše mu chybí kus zdravotní
historie** (nebo mu naopak zůstane viset záznam, který jinde smazal).

Každý test tady odpovídá na otázku „co by pacient viděl, kdyby test
neexistoval?". Pokud odpověď není „tiše mu chybí data" / „vrátí se mu smazaná
data" / „dostane cizí data", test sem nepatří.

Pozn. k běhu: testy s fixturami ``client``/``db`` potřebují PostgreSQL (viz
conftest.py) → v sandboxu neběží, v CI ano. Čistě funkční testy kurzoru a
``parse_change_streams`` na konci souboru DB nepotřebují a jdou spustit i s
``--noconftest``.
"""
import base64
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from models.blood_pressure import BloodPressureReading
from models.glucose_reading import GlucoseReading
from models.health_readings import Hba1cReading, WeightReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.rescue_event import RescueEvent
from models.user import User
from services.sync_service import SyncService
from utils.security import hash_password

V2 = "/api/v1/sync/pull/v2"

# Přesně ten seznam, který posílá mobil (sync_service.dart::_changeFeedStreams).
# Kdyby se rozešly, nový telefon by tyhle domény nikdy nedostal.
ALL_STREAMS = "blood_pressure,hba1c_readings,weight_readings,rescue_events"

CORE = ("meal_events", "glucose_readings", "insulin_doses")
OPTIONAL = ("blood_pressure", "hba1c_readings", "weight_readings", "rescue_events")
EVERY_STREAM = CORE + OPTIONAL

_BASE = datetime(2026, 8, 1, 6, 0, 0, tzinfo=timezone.utc)


def _at(minutes: int) -> datetime:
    """Deterministický change-time.

    ``updated_at`` NIKDY nenecháváme na ``func.now()`` — v Postgresu je to
    ``transaction_timestamp()``, tedy uvnitř jedné testovací transakce
    KONSTANTA. Všechny řádky by měly identický change-time a test řazení by
    nic neotestoval.
    """
    return _BASE + timedelta(minutes=minutes)


# ── seed helpery (přímý zápis do DB, ne přes push endpoint) ─────────────────

async def _glucose(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = GlucoseReading(
        user_id=user_id,
        value=6.5,
        timestamp=updated,
        source="mock",
        idempotency_key=str(uuid.uuid4()),
        is_deleted=deleted,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


async def _insulin(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = InsulinDose(
        user_id=user_id,
        amount=3.0,
        insulin_type="rapid",
        insulin_name="NovoRapid",
        timestamp=updated,
        source="mock",
        idempotency_key=str(uuid.uuid4()),
        is_deleted=deleted,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


async def _meal_event(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = MealEvent(
        user_id=user_id,
        meal_name_snapshot="Test jídlo",
        idempotency_key=str(uuid.uuid4()),
        timestamp=updated,
        portion_value=1.0,
        portion_unit="porce",
        source="mobile",
        deleted_at=updated if deleted else None,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


async def _bp(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = BloodPressureReading(
        user_id=user_id,
        timestamp=updated,
        systolic=125,
        diastolic=78,
        pulse=64,
        idempotency_key=str(uuid.uuid4()),
        is_deleted=deleted,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


async def _hba1c(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = Hba1cReading(
        user_id=user_id,
        measured_at=updated,
        value=6.8,
        idempotency_key=str(uuid.uuid4()),
        is_deleted=deleted,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


async def _weight(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = WeightReading(
        user_id=user_id,
        measured_at=updated,
        value=82.5,
        idempotency_key=str(uuid.uuid4()),
        is_deleted=deleted,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


async def _rescue(db, user_id: int, *, updated: datetime, deleted: bool = False):
    row = RescueEvent(
        user_id=user_id,
        timestamp=updated,
        unit_type="kostky",
        amount=2.0,
        is_deleted=deleted,
        updated_at=updated,
    )
    db.add(row)
    await db.flush()
    return row


_SEEDERS = {
    "meal_events": _meal_event,
    "glucose_readings": _glucose,
    "insulin_doses": _insulin,
    "blood_pressure": _bp,
    "hba1c_readings": _hba1c,
    "weight_readings": _weight,
    "rescue_events": _rescue,
}

_MODELS = {
    "meal_events": MealEvent,
    "glucose_readings": GlucoseReading,
    "insulin_doses": InsulinDose,
    "blood_pressure": BloodPressureReading,
    "hba1c_readings": Hba1cReading,
    "weight_readings": WeightReading,
    "rescue_events": RescueEvent,
}


async def _seed_one_of_each(db, user_id: int, *, updated: datetime) -> dict:
    """Po jednom řádku do KAŽDÉHO streamu. Vrací {stream: id}."""
    out = {}
    for name, seeder in _SEEDERS.items():
        row = await seeder(db, user_id, updated=updated)
        out[name] = row.id
    return out


async def _pull(client, headers, *, cursor=None, limit=None, streams=ALL_STREAMS):
    params = {}
    if cursor is not None:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = limit
    if streams is not None:
        params["streams"] = streams
    return await client.get(V2, params=params, headers=headers)


def _ids(body: dict, stream: str) -> list:
    return [item["id"] for item in body.get(stream, [])]


# ── fixtura druhého uživatele (severka = multi-user) ────────────────────────

_PW_B = "IzolaceFeed123!"


@pytest_asyncio.fixture
async def user_b(db) -> User:
    u = User(
        email="feed_b@glucobite.local",
        username="feed_user_b",
        hashed_password=hash_password(_PW_B),
        is_active=True,
        is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def headers_b(client, user_b) -> dict:
    r = await client.post(
        "/api/v1/auth/login", json={"email": user_b.email, "password": _PW_B}
    )
    assert r.status_code == 200, f"login B failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ── 1) ČISTÝ NOVÝ TELEFON ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_novy_telefon_stahne_kompletni_historii_vsech_streamu(
    client, db, test_user, auth_headers
):
    """Prázdný kurzor = nový telefon → MUSÍ přijít VŠECHNO, ze všech 7 streamů.

    Kdyby tenhle test neexistoval: uživatel přenese appku na nový telefon,
    přihlásí se — a tiše mu chybí celá historie tlaku / HbA1c / váhy /
    záchranných sacharidů (nebo klidně i glykémií), aniž by appka cokoli
    hlásila.
    """
    first = await _seed_one_of_each(db, test_user.id, updated=_at(0))
    second = await _seed_one_of_each(db, test_user.id, updated=_at(10))

    resp = await _pull(client, auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    for stream in EVERY_STREAM:
        got = _ids(body, stream)
        assert got == [first[stream], second[stream]], (
            f"stream {stream}: nový telefon nedostal kompletní historii "
            f"(dostal {got})"
        )
    assert body["has_more"] is False
    assert body["next_cursor"]


@pytest.mark.asyncio
async def test_novy_telefon_dostane_i_zaznamy_starsi_nez_legacy_okno(
    client, db, test_user, auth_headers
):
    """Legacy pull jede v ~90denním okně; v2 feed NESMÍ nic takového mít.

    Kdyby tenhle test neexistoval: pacientovi s dvouletou historií by se na
    novém telefonu objevil jen poslední čtvrtrok — a report/statistiky by
    tiše počítaly z useknutých dat.
    """
    old = datetime(2024, 1, 15, 8, 0, tzinfo=timezone.utc)
    ancient_bp = await _bp(db, test_user.id, updated=old)
    ancient_gl = await _glucose(db, test_user.id, updated=old)

    body = (await _pull(client, auth_headers)).json()
    assert ancient_bp.id in _ids(body, "blood_pressure")
    assert ancient_gl.id in _ids(body, "glucose_readings")


# ── 2) PŘÍRŮSTKOVÝ PULL ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_prirustkovy_pull_nic_nezdvoji_a_nic_nevynecha(
    client, db, test_user, auth_headers
):
    """Druhý pull s kurzorem vrátí JEN nové řádky — a všechny.

    Kdyby tenhle test neexistoval: buď se historie donekonečna duplikuje
    (dvakrát započítaný inzulín → špatné IOB), nebo se přeskočí záznam,
    který se pak už nikdy nedotáhne.
    """
    g1 = await _glucose(db, test_user.id, updated=_at(0))
    b1 = await _bp(db, test_user.id, updated=_at(1))

    first = (await _pull(client, auth_headers)).json()
    assert _ids(first, "glucose_readings") == [g1.id]
    assert _ids(first, "blood_pressure") == [b1.id]
    cursor = first["next_cursor"]

    # Nic nového → druhý pull MUSÍ být prázdný (jinak nekonečná duplikace).
    repeat = (await _pull(client, auth_headers, cursor=cursor)).json()
    for stream in EVERY_STREAM:
        assert _ids(repeat, stream) == [], f"{stream} se zopakoval po kurzoru"
    assert repeat["has_more"] is False

    # Nový zápis (i s velmi starým klinickým časem — pozdní offline zápis)
    # se musí objevit, protože feed jede po CHANGE-time, ne po timestampu.
    g2 = GlucoseReading(
        user_id=test_user.id,
        value=4.1,
        timestamp=datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc),  # dávno
        source="mock",
        idempotency_key=str(uuid.uuid4()),
        updated_at=_at(50),  # ale změněno TEĎ
    )
    db.add(g2)
    await db.flush()

    third = (
        await _pull(client, auth_headers, cursor=repeat["next_cursor"])
    ).json()
    assert _ids(third, "glucose_readings") == [g2.id], (
        "pozdní offline zápis se ztratil — feed se řídí klinickým časem "
        "místo change-time"
    )


@pytest.mark.asyncio
async def test_shodny_updated_at_se_nepreskoci(client, db, test_user, auth_headers):
    """Řádky se STEJNÝM change-time (jeden batch) se stránkují dle id.

    Kdyby tenhle test neexistoval: dávkový import (tři glykémie zapsané
    v jedné transakci mají identický ``updated_at``) by se na hranici
    stránky utnul a zbytek by se **už nikdy** nedotáhl — kurzor by je
    přeskočil.
    """
    same = _at(0)
    ids = [(await _glucose(db, test_user.id, updated=same)).id for _ in range(3)]

    seen = []
    cursor = None
    for _ in range(5):  # tvrdý strop = pojistka proti zacyklení
        body = (
            await _pull(client, auth_headers, cursor=cursor, limit=1)
        ).json()
        seen.extend(_ids(body, "glucose_readings"))
        cursor = body["next_cursor"]
        if not body["has_more"]:
            break

    assert sorted(seen) == sorted(ids)
    assert len(seen) == len(set(seen)), "stejný řádek přišel dvakrát"


# ── 3) TOMBSTONES ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tombstone_dorazi_a_uz_se_nevrati(client, db, test_user, auth_headers):
    """Smazání na serveru se propíše feedem — a nezacyklí se.

    Kdyby tenhle test neexistoval: záznam smazaný na telefonu A by na
    telefonu B (nebo po reinstalaci) zůstal navěky — smazaná dávka inzulínu
    by dál žrala IOB a zkreslovala doporučení bolusu.
    """
    seeded = await _seed_one_of_each(db, test_user.id, updated=_at(0))
    first = (await _pull(client, auth_headers)).json()
    cursor = first["next_cursor"]

    # Soft delete VŠEHO. `updated_at` posuneme ručně — onupdate=func.now() je
    # uvnitř jedné transakce konstanta, takže by se tombstone za kurzor nedostal.
    for stream, row_id in seeded.items():
        obj = await db.get(_MODELS[stream], row_id)
        if stream == "meal_events":
            obj.deleted_at = _at(20)
        else:
            obj.is_deleted = True
        obj.updated_at = _at(20)
    await db.flush()

    # ⛔⭐ BEZ TOHOHLE ŘÁDKU TEST LŽE (2026-09-03, K2 brána)
    # ------------------------------------------------------
    # Od migrace 0070/0071 se feed neřadí podle `updated_at`, ale podle
    # `(change_txid, change_seq)` — a ty plní **trigger v databázi**, ne
    # aplikace. SQLAlchemy nemá u těch sloupců `server_onupdate`, takže po
    # UPDATE hodnoty NEPŘENAČÍTÁ: v identity mapě zůstane `change_seq`
    # z INSERTu. Request klienta sdílí s testem jednu session (viz
    # `conftest.py` a `repositories/change_feed_keyset.py` — „výjimka vlastní
    # transakce"), takže i po novém SELECTu dostane ten samý objekt se STAROU
    # pozicí → `next_cursor` se neposune → tombstone se vrátí i podruhé
    # a test hlásí zacyklený change-feed.
    #
    # ⚠️ Je to artefakt SDÍLENÉ SESSION V TESTU, ne závada feedu: v provozu má
    # každý request vlastní session (prázdná identity mapa) a `/sync/pull/v2`
    # jenom čte, takže se stará hodnota nemá kde vzít. Ověřeno čtením
    # `sync_service.pull_change_feed` + reprodukcí staleness na samostatném
    # modelu s triggerem.
    #
    # `expire_all()` = „zapomeň, co si pamatuješ, přečti to znovu z DB".
    db.expire_all()

    after = (await _pull(client, auth_headers, cursor=cursor)).json()
    for stream in EVERY_STREAM:
        items = after.get(stream, [])
        assert [i["id"] for i in items] == [seeded[stream]], (
            f"{stream}: tombstone feedem neprošel → smazaný záznam zůstane "
            "na druhém zařízení navždy"
        )
        item = items[0]
        if stream == "meal_events":
            flag = item.get("deleted_at") is not None
        else:
            flag = item.get("is_deleted")
        assert flag, f"{stream}: řádek přišel, ale BEZ příznaku smazání"

    # A po zpracování se už nevrací (jinak by klient mazal donekonečna).
    again = (await _pull(client, auth_headers, cursor=after["next_cursor"])).json()
    for stream in EVERY_STREAM:
        assert _ids(again, stream) == []


@pytest.mark.asyncio
async def test_tombstone_na_novem_telefonu_nevzkrisi_data(
    client, db, test_user, auth_headers
):
    """Řádek smazaný PŘED prvním pullem nesmí dorazit jako aktivní.

    Kdyby tenhle test neexistoval: uživatel si na novém telefonu „vzkřísí"
    záznamy, které kdysi vědomě smazal (např. chybně načtenou dávku pera) —
    a ty pak zase ovlivní IOB a statistiky.
    """
    dead = await _bp(db, test_user.id, updated=_at(0), deleted=True)
    body = (await _pull(client, auth_headers)).json()
    rows = [r for r in body["blood_pressure"] if r["id"] == dead.id]
    if rows:
        assert rows[0]["is_deleted"] is True, (
            "smazaný tlak přišel na nový telefon jako AKTIVNÍ → vzkříšení dat"
        )


# ── 4) RESET KURZORU PŘI 400 ────────────────────────────────────────────────

@pytest.mark.parametrize(
    "bad_cursor",
    [
        "tohle-neni-kurzor",
        "!!!!",
        # validní base64 s nepodporovanou verzí
        "eyJ2Ijo5OTl9",
    ],
)
@pytest.mark.asyncio
async def test_rozbity_kurzor_vraci_400_ne_500(client, auth_headers, bad_cursor):
    """Rozbitý kurzor = 400, nikdy 5xx.

    Klient na 400 kurzor zahodí a natáhne historii od nuly (mobil,
    ``retriedFromZero``). Na 500 by jen hlásil chybu a **sync by stál** —
    uživatel by tiše přestal dostávat data.
    """
    resp = await _pull(client, auth_headers, cursor=bad_cursor)
    assert resp.status_code == 400, f"dostal {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_naivni_timestamp_v_kurzoru_vraci_400(client, auth_headers):
    """Kurzor s časem BEZ zóny → 400 (a klient restartuje od nuly).

    Kdyby ho server přijal, posunul by se o hodiny (v Praze 1–2 h) a klient
    by tiše přeskočil celý blok záznamů.
    """
    raw = json.dumps({"v": 1, "glucose_readings": ["2026-08-01T06:00:00", 5]})
    naive = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    resp = await _pull(client, auth_headers, cursor=naive)
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_po_resetu_kurzoru_dojedou_kompletni_data(
    client, db, test_user, auth_headers
):
    """Po zahození rozbitého kurzoru přijde ZASE celá historie.

    Kdyby tenhle test neexistoval: reset kurzoru by mohl skončit u
    prázdného/částečného feedu a uživateli by po jedné chybě zmizela část
    historie natrvalo.
    """
    seeded = await _seed_one_of_each(db, test_user.id, updated=_at(0))

    assert (await _pull(client, auth_headers, cursor="rozbito")).status_code == 400
    body = (await _pull(client, auth_headers)).json()  # restart od nuly
    for stream in EVERY_STREAM:
        assert seeded[stream] in _ids(body, stream)


# ── 5) STRÁNKOVÁNÍ ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_strankovani_poslada_vsechny_stranky(
    client, db, test_user, auth_headers
):
    """Víc stránek se poskládá celé, bez duplicit a bez děr.

    Kdyby tenhle test neexistoval: u uživatele s velkou historií (běžně
    desítky tisíc CGM hodnot) by se stáhla první stránka a zbytek by se
    tiše ztratil — appka by přitom hlásila „synchronizováno".
    """
    ids = [(await _glucose(db, test_user.id, updated=_at(i))).id for i in range(5)]

    seen = []
    cursor = None
    pages = 0
    while True:
        body = (
            await _pull(client, auth_headers, cursor=cursor, limit=2)
        ).json()
        seen.extend(_ids(body, "glucose_readings"))
        cursor = body["next_cursor"]
        pages += 1
        assert pages <= 6, "stránkování se zacyklilo"
        if not body["has_more"]:
            break

    assert seen == ids, "stránky se neposkládaly do kompletní historie"
    assert len(seen) == len(set(seen))


@pytest.mark.asyncio
async def test_has_more_zohlednuje_i_vedlejsi_streamy(
    client, db, test_user, auth_headers
):
    """``has_more`` musí zvednout i stream, kde zbývá jen tlak.

    Kdyby tenhle test neexistoval: klient by po první stránce skončil s
    ``has_more=false``, přestože polovina naměřených tlaků ještě čeká —
    a dotáhla by se až náhodou, při dalším syncu.
    """
    ids = [(await _bp(db, test_user.id, updated=_at(i))).id for i in range(3)]

    page1 = (await _pull(client, auth_headers, limit=2)).json()
    assert _ids(page1, "blood_pressure") == ids[:2]
    assert page1["has_more"] is True

    page2 = (
        await _pull(client, auth_headers, cursor=page1["next_cursor"], limit=2)
    ).json()
    assert _ids(page2, "blood_pressure") == ids[2:]
    assert page2["has_more"] is False


# ── 6) IZOLACE UŽIVATELŮ (severka = multi-user) ─────────────────────────────

@pytest.mark.asyncio
async def test_feed_nikdy_nevrati_cizi_data(
    client, db, test_user, auth_headers, user_b, headers_b
):
    """B nesmí ve feedu vidět ANI JEDEN řádek uživatele A.

    Kdyby tenhle test neexistoval: druhý uživatel (beta tester / účastník
    studie) by si na svůj telefon stáhl cizí glykémie a dávky inzulínu.
    To není „chybí data", to je únik zdravotních dat.
    """
    a_ids = await _seed_one_of_each(db, test_user.id, updated=_at(0))
    b_ids = await _seed_one_of_each(db, user_b.id, updated=_at(1))

    body_b = (await _pull(client, headers_b)).json()
    for stream in EVERY_STREAM:
        got = _ids(body_b, stream)
        assert a_ids[stream] not in got, f"{stream}: B VIDÍ data uživatele A"
        assert got == [b_ids[stream]], f"{stream}: B nedostal svá data ({got})"


@pytest.mark.asyncio
async def test_cizi_kurzor_neprosakne_data(
    client, db, test_user, auth_headers, user_b, headers_b
):
    """Kurzor uživatele A podstrčený uživatelem B nevydá data A.

    Kurzor je opaque, ale klient si ho může podstrčit. Filtr ``user_id`` je
    v repozitáři, ne v kurzoru — tohle to dokazuje útokem, ne čtením kódu.
    """
    await _seed_one_of_each(db, test_user.id, updated=_at(0))
    cursor_a = (await _pull(client, auth_headers)).json()["next_cursor"]

    b_ids = await _seed_one_of_each(db, user_b.id, updated=_at(100))
    body = (await _pull(client, headers_b, cursor=cursor_a)).json()
    for stream in EVERY_STREAM:
        assert _ids(body, stream) == [b_ids[stream]]


@pytest.mark.asyncio
async def test_feed_bez_tokenu_nic_nevyda(client):
    """Bez přihlášení feed nic nevydá (fail-closed)."""
    r = await client.get(V2)
    assert r.status_code in (401, 403)


# ── 7) OPT-IN STREAMY (starší APK nesmí „vyzobat" historii) ─────────────────

@pytest.mark.asyncio
async def test_starsi_klient_neposune_kurzor_novych_streamu(
    client, db, test_user, auth_headers
):
    """Starý APK (bez ``streams=``) NESMÍ posunout kurzor nových domén.

    Kdyby tenhle test neexistoval: uživatel na starší verzi appky by
    kurzorem „přejel" přes svoji historii tlaku/HbA1c/váhy/rescue, a po
    aktualizaci na novou verzi by tahle data **už nikdy nepřišla**. Přesně
    ten typ ztráty, který nikdo nezpozoruje.
    """
    seeded = await _seed_one_of_each(db, test_user.id, updated=_at(0))

    # Starý klient: bez parametru streams → jen 3 klinické streamy.
    old = (await _pull(client, auth_headers, streams=None)).json()
    for stream in CORE:
        assert _ids(old, stream) == [seeded[stream]]
    for stream in OPTIONAL:
        assert _ids(old, stream) == [], f"{stream} se servíroval nevyžádaný"

    # Nový APK se stejným (starým) kurzorem → historie dorazí KOMPLETNÍ.
    new = (await _pull(client, auth_headers, cursor=old["next_cursor"])).json()
    for stream in OPTIONAL:
        assert _ids(new, stream) == [seeded[stream]], (
            f"{stream}: historii spolkl starší klient → po updatu appky "
            "už nikdy nedorazí"
        )


@pytest.mark.asyncio
async def test_preklep_ve_streams_nezastavi_glukozu(
    client, db, test_user, auth_headers
):
    """Nesmysl v ``streams=`` nesmí shodit klinický sync (fail-open).

    Kdyby tenhle test neexistoval: překlep v jednom query parametru by
    uživateli zastavil sync glykémií a inzulínu — tedy i alarmy a IOB.
    """
    seeded = await _seed_one_of_each(db, test_user.id, updated=_at(0))
    resp = await _pull(client, auth_headers, streams="blood_presure,,,neexistuje")
    assert resp.status_code == 200
    body = resp.json()
    for stream in CORE:
        assert _ids(body, stream) == [seeded[stream]]


# ── Čistě funkční část (BEZ DB — spustitelné i v sandboxu) ──────────────────

def test_parse_change_streams_je_fail_open():
    """Neznámý/prázdný ``streams`` = jen klinické jádro, NIKDY výjimka."""
    assert SyncService.parse_change_streams(None) == SyncService.CORE_CHANGE_STREAMS
    assert SyncService.parse_change_streams("") == SyncService.CORE_CHANGE_STREAMS
    assert (
        SyncService.parse_change_streams("nesmysl")
        == SyncService.CORE_CHANGE_STREAMS
    )
    # Nikdo si nemůže „odhlásit" klinické jádro.
    assert set(SyncService.CORE_CHANGE_STREAMS).issubset(
        set(SyncService.parse_change_streams("blood_pressure"))
    )


def test_parse_change_streams_prijme_mobilni_konstantu():
    """Řetězec, který posílá mobil, musí server rozeznat CELÝ.

    Kdyby se rozešly (překlep na jedné straně), server by ty streamy ani
    nečetl → na novém telefonu by tiše chyběl tlak/HbA1c/váha/rescue.
    """
    parsed = SyncService.parse_change_streams(ALL_STREAMS)
    assert set(parsed) == set(SyncService.CORE_CHANGE_STREAMS) | set(
        SyncService.OPTIONAL_CHANGE_STREAMS
    )


def test_kurzor_prezije_round_trip_vcetne_volitelnych_streamu():
    """Zakódovaný kurzor se dekóduje na TOTÉŽ — jinak se pozice ztratí."""
    positions = {
        "meal_events": (datetime(2026, 8, 1, 6, 0, tzinfo=timezone.utc), 7),
        "glucose_readings": (datetime(2026, 8, 1, 6, 5, tzinfo=timezone.utc), 9),
        "insulin_doses": (None, 0),
        "blood_pressure": (datetime(2026, 8, 1, 6, 6, tzinfo=timezone.utc), 3),
        "hba1c_readings": (None, 0),
        "weight_readings": (None, 0),
        "rescue_events": (datetime(2026, 8, 1, 6, 7, tzinfo=timezone.utc), 1),
    }
    decoded = SyncService._decode_change_cursor(
        SyncService._encode_change_cursor(positions)
    )
    assert decoded == positions


def test_stary_kurzor_bez_novych_streamu_je_dotahne_od_nuly():
    """v1 kurzor (bez nových klíčů) → nové streamy od nuly = plná historie.

    Kdyby se místo toho dosadilo „teď", uživatel s existující instalací by
    historii tlaku/HbA1c/váhy nedostal NIKDY.
    """
    legacy = SyncService._encode_change_cursor(
        {
            "meal_events": (datetime(2026, 8, 1, 6, 0, tzinfo=timezone.utc), 7),
            "glucose_readings": (None, 0),
            "insulin_doses": (None, 0),
        }
    )
    decoded = SyncService._decode_change_cursor(legacy)
    for stream in SyncService.OPTIONAL_CHANGE_STREAMS:
        assert decoded[stream] == (None, 0)


@pytest.mark.parametrize("bad", ["nope", "!!!!", "eyJ2Ijo5OTl9"])
def test_rozbity_kurzor_hodi_valueerror(bad):
    """Rozbitý kurzor → ValueError (router z něj dělá 400, ne 500)."""
    with pytest.raises(ValueError):
        SyncService._decode_change_cursor(bad)


def test_naivni_timestamp_v_kurzoru_je_odmitnut():
    """Kurzor bez timezone = odmítnout.

    Tichý posun o hodiny (a v Praze o 1–2 h) by v change-feedu znamenal
    přeskočené hodiny záznamů. Radši 400 + restart od nuly.
    """
    raw = json.dumps({"v": 1, "glucose_readings": ["2026-08-01T06:00:00", 5]})
    naive = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    with pytest.raises(ValueError):
        SyncService._decode_change_cursor(naive)
