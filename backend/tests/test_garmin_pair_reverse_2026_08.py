"""Garmin párování OTOČENĚ — hodinky vydají kód, appka ho potvrdí (0077).

CO SE TÍMHLE HLÍDÁ (a proč to vzniklo)
--------------------------------------
Původní směr („appka vydá kód → hodinky ho zkonzumují") počítal s tím, že se
kód zadá v **App Settings widgetu v Garmin Connect Mobile**. To u
**SIDELOADOVANÉ** Connect IQ aplikace vůbec nejde — nepublikovaná appka se
v Garmin Connect Mobile neobjeví, takže App Settings nemá a kód není kam
zadat. Párování bylo tím pádem pro testera nepoužitelné.

Nový směr je stejný jako u párování televize:
    /pair-init (hodinky) → uživatel opíše v appce → /pair-lookup (appka JEN
    ČTE) → dialog „Spárovat Venu Sq 2?" → /pair-confirm (appka)
    → /pair-poll (hodinky) → device token

⭐⛔ PROČ JSOU LOOKUP A CONFIRM DVA KROKY (2026-08-27, druhá vlna)
------------------------------------------------------------------
Původní ``/pair-claim`` vracel ``device_model`` **a zároveň** kód rovnou svázal
s účtem. Appka přitom model potřebuje k tomu, aby se uživatele ZEPTALA — takže
se ptala až potom, co server párování dokončil. „Zrušit" v dialogu tím pádem
neodvolalo nic: hodinky si token přes ``/pair-poll`` vyzvedly tak jako tak
a jediná obrana proti podstrčenému kódu byla čistě kosmetická.

⛔ INVARIANTY, KTERÉ TENHLE MODUL BRÁNÍ
---------------------------------------
1. **``device_id`` musí sedět při vyzvednutí tokenu.** Jinak by si cizí
   zařízení mohlo vyzvednout token ke kódu, který právě potvrdil někdo jiný —
   stačilo by kód vidět přes rameno na displeji.
2. **Jednorázovost.** Vyzvednutý kód je pryč; druhý pokus nic nedostane.
3. **Jedna chybová hláška.** Neexistuje / prošlý / už potvrzený musí být venku
   NEROZLIŠITELNÉ, jinak jde hádáním zjišťovat, který kód existuje.
4. **V DB nikdy plaintext kód.** Kód visí na displeji a projde rukama.
5. **Kratší TTL (5 min)** než u staré cesty — kód je na displeji na očích.
6. **Rate limity jsou zadrátované v endpointech**, ne „doporučené".
7. ⭐ **``/pair-lookup`` NIC NEMĚNÍ V DB** a **poll po lookupu bez confirmu
   NEDOSTANE token**. To jsou dva testy, kvůli kterým celá druhá vlna vznikla —
   kdyby padly, je „Zrušit" v dialogu zase jen dekorace.
8. ⭐ **Bez lookupu se párování nedokončí** (``pairing_id``), takže cestu
   nejde „zjednodušit" zpátky na jedno volání ani omylem.

⚠️ ÚTOK PODSTRČENÝM KÓDEM — server ho sám nepozná. Útočník si nechá vygenerovat
kód na svých hodinkách a podstrčí ho oběti k potvrzení. Obrana je v appce:
``/pair-lookup`` vrací ``device_model`` a appka ho MUSÍ uživateli ukázat
a vyžádat explicitní potvrzení. Tady se testuje jen to, že ho server opravdu
vrací (test ``test_lookup_returns_device_model_for_the_user_to_verify``)
a že se do potvrzení nic nestalo — zbytek je na mobilu.

DB: in-memory **SQLite** (aiosqlite), PostgreSQL se nevyžaduje.

Spuštění (z adresáře backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_garmin_pair_reverse_2026_08.py -q --noconftest
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from fastapi import HTTPException, Response  # noqa: E402
from fastapi.security import HTTPAuthorizationCredentials  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    async_sessionmaker,
    create_async_engine,
)

from middleware import rate_limit  # noqa: E402
from models.base import Base  # noqa: E402
from models.device_token import DeviceToken  # noqa: E402
from models.garmin_pair_code import GarminPairCode  # noqa: E402
from models.user import User  # noqa: E402
from routers import garmin_ciq  # noqa: E402
from services import device_token_service as dts  # noqa: E402
from services import garmin_pair_service as gps  # noqa: E402

WATCH = "venusq2-a1b2c3d4"
OTHER_WATCH = "fenix7-deadbeef"


# ── override: tenhle modul nepotřebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest.fixture(autouse=True)
def _limiter_off(monkeypatch):
    """Vypni rate limiter a vyprázdni kbelíky PŘED KAŽDÝM testem.

    ⚠️ PROČ TO TU MUSÍ BÝT (a proč to jinde v testech garmin widgetu není):
    ``/pair-lookup`` i ``/pair-confirm`` volají ``garmin_pair_user_limit``
    **v těle endpointu**, ne jako FastAPI dependency — potřebují ověřeného
    uživatele, kterého dependency k dispozici nemá. Testy volají funkce
    endpointů přímo, takže dependencies obcházejí, ale tenhle limit ne.

    Kbelíky jsou navíc GLOBÁLNÍ (in-memory modul), zatímco každý test má
    čerstvou SQLite. Uživatel proto pořád dokola dostane ``id = 1`` a pokusy
    z předchozích testů by se sčítaly, až by některý dostal 429. ⚠️ Od druhé
    vlny je to ještě citlivější: jedno párování v testu = DVĚ volání
    (lookup + confirm) ze SDÍLENÉHO kbelíku, takže rozpočet 10 by došel
    dvakrát rychleji.

    Limiter se sice sám vypíná v ``ENVIRONMENT=test``, ale na tom se testy
    NESMÍ vézt — kdo pustí pytest bez té proměnné, dostal by záhadné 429.
    """
    monkeypatch.setattr(rate_limit, "_ENABLED", False)
    monkeypatch.setattr(rate_limit, "_buckets", {})
    yield


@pytest_asyncio.fixture
async def db():
    """Čerstvá in-memory SQLite session jen s tabulkami, které testy potřebují.

    ``users`` tu být MUSÍ (na rozdíl od ``test_garmin_widget_v2_2026_08.py``):
    šťastný průběh dojde až k vydání tokenu, které si účet ověřuje.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                User.__table__,
                GarminPairCode.__table__,
                DeviceToken.__table__,
            ],
        )
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


@pytest_asyncio.fixture
async def user(db):
    """Majitel hodinek."""
    row = User(
        email="pacient-a@example.test",
        username="pacient-a",
        hashed_password="x",
        is_active=True,
    )
    db.add(row)
    await db.commit()
    return row


class _FakeUser:
    """Minimum, co endpointy ``/pair-*`` z ``current_user`` potřebují."""

    def __init__(self, user_id: int) -> None:
        self.id = user_id


async def _lookup(db, code: str, user_id: int):
    """Krok „appka se zeptá, s čím se páruje" — ⛔ nic přitom nemění."""
    return await garmin_ciq.pair_lookup(
        garmin_ciq.PairLookupRequest(code=code),
        current_user=_FakeUser(user_id),
        db=db,
    )


async def _confirm(db, code: str, user_id: int, pairing_id: str):
    """Krok „uživatel v dialogu potvrdil" — teprve tohle sváže s účtem."""
    return await garmin_ciq.pair_confirm(
        garmin_ciq.PairConfirmRequest(code=code, pairing_id=pairing_id),
        current_user=_FakeUser(user_id),
        db=db,
    )


async def _pair_in_app(db, code: str, user_id: int):
    """Celý mobilní průběh: lookup → (uživatel klikne Ano) → confirm.

    ⚠️ Testy ho volají místo bývalého jednoho ``/pair-claim``. Že se to
    ZÁMĚRNĚ nedá zkrátit na jedno volání, hlídá
    ``test_confirm_without_a_preceding_lookup_is_refused``.
    """
    look = await _lookup(db, code, user_id)
    return await _confirm(db, code, user_id, look.pairing_id)


async def _expire(db, code: str) -> None:
    """Posuň platnost kódu do minulosti (simulace prošlého okna)."""
    row = await db.scalar(
        select(GarminPairCode).where(
            GarminPairCode.code_hash == gps.hash_code(code)
        )
    )
    assert row is not None, "kód, který se má nechat projít, v DB není"
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()


async def _pair_watch(db, user_id: int, device_id: str = WATCH, model="venusq2"):
    """Celé párování od displeje po token. Vrací tělo ``/pair-poll``."""
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=device_id, device_model=model),
        db=db,
    )
    await _pair_in_app(db, init.code, user_id)
    return await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=device_id, code=init.code),
        response=Response(),
        db=db,
    )


# ═══════════════════════════════════════════════════════════════════════════
#  1. ŠŤASTNÝ PRŮBĚH — init → claim → poll → token
# ═══════════════════════════════════════════════════════════════════════════

async def test_full_happy_path_init_claim_poll_token(db, user) -> None:
    """Celá otočená cesta od displeje hodinek po device token.

    Tohle je jediný test, který drží, že ty tři endpointy do sebe opravdu
    zapadají. Kdyby se rozešly (jiné pojmenování pole, jiné device_id, jiný
    tvar odpovědi), párování by se rozbilo až na zápěstí.
    """
    # 1) Hodinky si vyžádají kód a zobrazí ho na displeji.
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    assert init.expires_in_seconds == 300, "TTL nové cesty musí být 5 minut"
    assert "-" in init.code, "kód se zobrazuje s oddělovačem kvůli přepisu"

    # 2) Uživatel kód opíše v appce. Ta se NEJDŘÍV zeptá, s čím se páruje…
    look = await _lookup(db, init.code, user.id)
    assert look.device_model == "venusq2"
    assert 0 < look.expires_in_seconds <= 300

    # …a teprve po jeho potvrzení párování dokončí.
    claim = await _confirm(db, init.code, user.id, look.pairing_id)
    assert claim.device_model == "venusq2"

    # 3) Hodinky se doptají a vyzvednou si token.
    response = Response()
    result = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=response,
        db=db,
    )
    assert response.status_code != 202
    assert result["device_token"]
    assert result["expires_in_days"] == 365
    # ⛔ user_hint nikdy nesmí nést celý e-mail (chodí BEZ autentizace).
    assert result["user_hint"] == "p***@example.test"
    assert "pacient-a@" not in result["user_hint"]

    # 4) Token je evidovaný (nález B1) a svázaný se SPRÁVNÝM zařízením.
    token_row = await db.scalar(select(DeviceToken))
    assert token_row is not None, "token se nezaevidoval → nešel by odvolat"
    assert token_row.user_id == user.id
    assert token_row.device_id == WATCH
    assert token_row.device_model == "venusq2"

    # 5) Kód je pryč — spotřeboval se.
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 0


async def test_init_row_has_no_user_until_the_app_confirms(db) -> None:
    """``user_id`` je NULL, dokud kód někdo nepotvrdí.

    Přesně kvůli tomu byl v migraci 0077 sloupec zesplavněn — kód vzniká
    dřív, než se ví, komu bude patřit.
    """
    await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    row = await db.scalar(select(GarminPairCode))
    assert row.user_id is None
    assert row.claimed_at is None
    assert row.device_id == WATCH


async def test_lookup_returns_device_model_for_the_user_to_verify(db, user) -> None:
    """⚠️ OBRANA PROTI PODSTRČENÉMU KÓDU.

    Útočník si nechá vygenerovat kód na SVÝCH hodinkách a podstrčí ho oběti
    („zadej si tohle do appky"). Server to nepozná — jediné, co má oběť
    k dispozici, je model hodinek, který jí appka ukáže PŘED potvrzením.
    Kdyby ho server nevracel, obrana by neexistovala.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=OTHER_WATCH, device_model="fenix7"),
        db=db,
    )
    look = await _lookup(db, init.code, user.id)
    assert look.device_model == "fenix7", (
        "bez modelu hodinek nemá uživatel jak poznat podstrčený kód"
    )
    # A hlavně: model se dozví DŘÍV, než cokoli vznikne (viz test níž).
    confirmed = await _confirm(db, init.code, user.id, look.pairing_id)
    assert confirmed.device_model == "fenix7", (
        "confirm musí vrátit TÝŽ model — jinak si appka nemá jak ověřit, "
        "že uživatel schválil to, co se opravdu svázalo"
    )


# ═══════════════════════════════════════════════════════════════════════════
#  1b. ⭐⛔ LOOKUP NIC NEMĚNÍ — JÁDRO OPRAVY (2026-08-27, druhá vlna)
# ═══════════════════════════════════════════════════════════════════════════
#
# Bývalý ``/pair-claim`` sváděl „řekni mi, s čím se páruju" a „sváž to
# s účtem" do jednoho volání. Appka ale model potřebuje k tomu, aby se
# uživatele zeptala — ptala se tedy AŽ POTOM, co server párování dokončil.
# Tlačítko „Zrušit" tím pádem neodvolávalo nic.
#
# Testy v téhle sekci hlídají, že to tak už není. Kdyby kterýkoli z nich
# spadl, je obrana proti podstrčenému kódu zase jen kosmetická.

async def test_lookup_changes_absolutely_nothing_in_the_database(db) -> None:
    """⛔⛔ NEJDŮLEŽITĚJŠÍ TEST DRUHÉ VLNY.

    Po lookupu musí být řádek ÚPLNĚ stejný jako před ním — hlavně ``user_id``
    a ``claimed_at`` pořád ``NULL``. Kdyby lookup cokoli zapsal, uživatel by
    v dialogu odmítal něco, co na serveru už dávno platí.

    Test porovnává VŠECHNY sloupce, ne jen ty dva: kdyby někdo v budoucnu
    přidal „jen nevinné" ``last_looked_up_at`` nebo úklid prošlých řádků,
    musí to spadnout tady a ne až v produkci.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )

    async def _snapshot():
        rows = (await db.execute(select(GarminPairCode))).scalars().all()
        return [
            {c.name: getattr(row, c.name) for c in GarminPairCode.__table__.columns}
            for row in rows
        ]

    before = await _snapshot()
    result = await _lookup(db, init.code, 1)
    assert result.device_model == "venusq2"

    # ⚠️ Čte se z ČERSTVÉ session, ne z identity mapy — jinak by test viděl
    # objekty, které si drží stav z doby před voláním, a prošel by i tehdy,
    # kdyby lookup zapisoval.
    db.expire_all()
    assert await _snapshot() == before, "lookup sáhl na DB → oprava je zpět v nule"

    row = await db.scalar(select(GarminPairCode))
    assert row.user_id is None, "lookup svázal kód s účtem"
    assert row.claimed_at is None, "lookup kód označil za potvrzený"


async def test_poll_after_lookup_without_confirm_gets_no_token(db, user) -> None:
    """⛔⛔ JÁDRO CELÉ OPRAVY.

    Tohle je přesně situace „uživatel dal v dialogu Zrušit": appka se zeptala
    (lookup), model se mu nezdál a párování nedokončila. Hodinky se pak ptají
    dál a NESMÍ dostat token — dřív ho dostaly, protože ``/pair-claim`` už
    stihl svázat.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    look = await _lookup(db, init.code, user.id)
    assert look.device_model == "venusq2"
    # ⛔ ŽÁDNÝ confirm — uživatel dal „Zrušit".

    response = Response()
    result = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=response,
        db=db,
    )
    assert response.status_code == 202, "po pouhém lookupu se čeká, nepáruje"
    assert result == {"status": "pending"}
    assert "device_token" not in result
    assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 0, (
        "hodinky dostaly token, i když uživatel párování nepotvrdil"
    )

    # A po potvrzení už samozřejmě ano — aby bylo jasné, že se tím neblokuje
    # legitimní průběh, jen se odsouvá na správné místo.
    await _confirm(db, init.code, user.id, look.pairing_id)
    ok = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    assert ok["device_token"]


async def test_confirm_without_a_preceding_lookup_is_refused(db, user) -> None:
    """⛔ Párování nejde dokončit „zkratkou" bez lookupu.

    ROZHODNUTÍ: přímé volání confirmu **NEPROJDE**. ``pairing_id`` je HMAC
    pod serverovým tajemstvím, takže si ho klient nespočítá. Důvod je ten
    samý, proč vznikla celá oprava — kdyby confirm šel zavolat samostatně,
    zůstalo by v API jednokrokové svázání a kdokoli (včetně příští verze
    appky, která to „zjednoduší") by mohl obejít dialog s modelem hodinek.

    ⚠️ Odpověď je STEJNÁ jako u neplatného kódu (``400 invalid_code``) —
    rozlišovat „špatný kód" od „chybějícího lookupu" by z endpointu udělalo
    orákulum na existenci kódů.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )

    for forged in ("-", "x", "0" * 32, "f" * 64):
        with pytest.raises(HTTPException) as exc:
            await _confirm(db, init.code, user.id, forged)
        assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")

    # ⛔ A hlavně: nepovedený pokus nesmí kód svázat ani spotřebovat.
    row = await db.scalar(select(GarminPairCode))
    assert row is not None and row.user_id is None and row.claimed_at is None

    # Řádný průběh (lookup → confirm) pořád projde.
    assert (await _pair_in_app(db, init.code, user.id)).device_model == "venusq2"


async def test_confirm_refuses_a_pairing_id_belonging_to_another_code(
    db, user
) -> None:
    """⚠️ ZÁMĚNA KÓDU MEZI LOOKUPEM A CONFIRMEM.

    Scénář: appce se zobrazí dialog s modelem od kódu ``A`` (uživatelovy
    hodinky), ale potvrdí se kód ``B`` (útočníkovy). Uživatel by schválil
    něco jiného, než co se svázalo.

    ``pairing_id`` je odvozený z hashe konkrétního kódu, takže tahle záměna
    skončí na 400 — server nikdy nesváže kód, na který se appka neptala.

    ⚠️ Sama o sobě je záměna jinak nemožná: ``code_hash`` má UNIQUE index
    a ``device_id``/``device_model`` řádku se po vydání nemění, takže „hash
    kódu A" ukazuje pořád na tentýž řádek. Tohle je pojistka proti chybě
    v KLIENTOVI, ne proti souběhu na serveru.
    """
    mine = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    attacker = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=OTHER_WATCH, device_model="fenix7"),
        db=db,
    )

    look = await _lookup(db, mine.code, user.id)  # uživatel viděl „venusq2"
    with pytest.raises(HTTPException) as exc:
        await _confirm(db, attacker.code, user.id, look.pairing_id)
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")

    # Útočníkův kód zůstal nesvázaný.
    other = await db.scalar(
        select(GarminPairCode).where(
            GarminPairCode.code_hash == gps.hash_code(attacker.code)
        )
    )
    assert other.user_id is None and other.claimed_at is None


async def test_code_that_expires_between_lookup_and_confirm(db, user) -> None:
    """⚠️ OKNO JE 5 MINUT A UŽIVATEL SI DIALOG MŮŽE ROZMÝŠLET.

    Kód může vypršet mezi lookupem a confirmem. Musí to skončit obyčejným
    ``400 invalid_code`` — appka na to reaguje hláškou „Kód neplatí nebo
    vypršel, nechte si na hodinkách zobrazit nový", tedy stejně jako na
    překlep. Uživatel prostě začne znovu.

    ⛔ A hlavně: prošlý kód se nesmí svázat ani „na půl". Kdyby po neúspěšném
    confirmu zůstal ležet potvrzený řádek, hodinky by si z něj token
    vyzvedly.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    look = await _lookup(db, init.code, user.id)
    assert look.expires_in_seconds > 0

    await _expire(db, init.code)  # uživatel se v dialogu zamyslel

    with pytest.raises(HTTPException) as exc:
        await _confirm(db, init.code, user.id, look.pairing_id)
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")

    # Řádek zmizel a hodinky nedostanou nic.
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 0
    with pytest.raises(HTTPException):
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
            response=Response(),
            db=db,
        )
    assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 0


async def test_lookup_of_an_expired_code_fails_and_still_changes_nothing(db) -> None:
    """Prošlý kód neprojde ani lookupem — a ani tady se nic nemaže.

    ⚠️ Úklid prošlých řádků patří do ``create_init_code``/``create_code``.
    Kdyby mazal lookup, dal by se cizí rozdělaný řádek odstřelit voláním
    bez jakéhokoli vztahu k němu.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _expire(db, init.code)

    with pytest.raises(HTTPException) as exc:
        await _lookup(db, init.code, 1)
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 1


async def test_lookup_of_an_already_confirmed_code_fails(db, user) -> None:
    """Už potvrzený kód (čeká na vyzvednutí) se nesmí dát „prohlížet".

    Jinak by šlo cizí rozdělané párování sledovat opakovaným lookupem.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)

    with pytest.raises(HTTPException) as exc:
        await _lookup(db, init.code, user.id)
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")


async def test_lookup_leaks_nothing_beyond_the_device_model(db) -> None:
    """⛔ Z lookupu se nesmí dozvědět nic o CIZÍM rozdělaném párování.

    Volající zná jen osm znaků z displeje — a nemusí být majitel těch hodinek.
    Ven smí model zařízení a zbývající platnost, nic víc: žádné ``device_id``
    (ID instalace), žádná stopa po vlastníkovi, žádné ID řádku.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    payload = (await _lookup(db, init.code, 1)).model_dump()

    assert set(payload) == {"device_model", "expires_in_seconds", "pairing_id"}
    blob = str(payload)
    assert WATCH not in blob, "device_id uniklo z /pair-lookup"
    assert "user" not in blob.lower(), "z odpovědi jde vyčíst něco o vlastníkovi"


async def test_lookup_reports_the_remaining_time_not_the_full_ttl(db) -> None:
    """``expires_in_seconds`` je ZBYTEK okna, ne 300 natvrdo.

    Appka podle toho pozná, jestli má cenu dialog vůbec otevírat. Kdyby tam
    bylo pořád 300, ukázala by odpočet, který lže.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    row = await db.scalar(select(GarminPairCode))
    row.expires_at = datetime.now(timezone.utc) + timedelta(seconds=42)
    await db.commit()

    look = await _lookup(db, init.code, 1)
    assert 30 <= look.expires_in_seconds <= 42


def test_the_one_step_pair_claim_endpoint_is_gone() -> None:
    """⛔ REGRESNÍ POJISTKA: ``/pair-claim`` se nesmí vrátit.

    Byl to jednokrokový „ukaž model A ZÁROVEŇ sváž s účtem", tedy přesně ta
    vada, kvůli které vznikly ``/pair-lookup`` + ``/pair-confirm``. Kdyby ho
    někdo přidal zpátky (třeba jako „alias kvůli kompatibilitě"), obrana proti
    podstrčenému kódu je zase jen dekorace — appka by se opět musela ptát až
    po svázání.
    """
    paths = {getattr(r, "path", None) for r in garmin_ciq.router.routes}
    assert "/garmin-ciq/pair-claim" not in paths
    assert "/garmin-ciq/pair-lookup" in paths
    assert "/garmin-ciq/pair-confirm" in paths
    assert not hasattr(garmin_ciq, "pair_claim")


# ═══════════════════════════════════════════════════════════════════════════
#  2. POLL PŘED POTVRZENÍM → 202 pending
# ═══════════════════════════════════════════════════════════════════════════

async def test_poll_before_claim_returns_202_pending(db) -> None:
    """Hodinky se ptají ve smyčce, dokud uživatel kód nepotvrdí.

    202 (ne 400) je pro widget rozdíl mezi „ptej se dál" a „ukaž chybu
    a začni znovu".
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    response = Response()
    result = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=response,
        db=db,
    )
    assert response.status_code == 202
    assert result == {"status": "pending"}

    # ⚠️ Doptání NESMÍ kód spotřebovat — jinak by ho druhá otázka nenašla.
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 1


# ═══════════════════════════════════════════════════════════════════════════
#  3. ⛔ CIZÍ device_id NEDOSTANE TOKEN
# ═══════════════════════════════════════════════════════════════════════════

async def test_poll_from_a_foreign_device_gets_no_token(db, user) -> None:
    """⛔ NEJDŮLEŽITĚJŠÍ TEST TOHOHLE MODULU.

    Kód je krátký a visí na displeji. Kdyby ``/pair-poll`` neověřoval
    ``device_id``, stačilo by ho vidět přes rameno a útočník by si vyzvedl
    token k účtu, který ho právě potvrdil, na SVOJE hodinky.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)

    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(device_id=OTHER_WATCH, code=init.code),
            response=Response(),
            db=db,
        )
    assert exc.value.status_code == 400
    assert exc.value.detail == "invalid_code"

    # Žádný token se nevydal…
    assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 0
    # …a hlavně: pokus cizího zařízení nesmí kód SPOTŘEBOVAT, jinak by šlo
    # legitimní párování shodit pouhým hádáním device_id.
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 1

    # Pravé hodinky si token pořád vyzvednou.
    ok = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    assert ok["device_token"]


async def test_pending_is_not_leaked_to_a_foreign_device(db) -> None:
    """Cizí zařízení se nesmí dozvědět ani to, že takový kód existuje.

    Kdyby na nepotvrzený kód dostalo 202 místo 400, byl by z ``/pair-poll``
    orákulum „tenhle kód existuje" — a hádání by se dalo dělat proti němu
    (má mnohem volnější rate limit než ``/pair-lookup`` a ``/pair-confirm``).
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(device_id=OTHER_WATCH, code=init.code),
            response=Response(),
            db=db,
        )
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")


# ═══════════════════════════════════════════════════════════════════════════
#  4. JEDNORÁZOVOST
# ═══════════════════════════════════════════════════════════════════════════

async def test_code_can_be_redeemed_only_once(db, user) -> None:
    """Druhé vyzvednutí téhož kódu nesmí vydat druhý token."""
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)
    first = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    assert first["device_token"]

    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
            response=Response(),
            db=db,
        )
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")
    assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 1


async def test_code_can_be_claimed_only_once(db, user) -> None:
    """Potvrzení je taky jednorázové — druhý účet už kód nepřevezme.

    ``UPDATE ... WHERE claimed_at IS NULL`` je atomický zámek; kdyby se
    zrušil, dva uživatelé by si mohli přepsat vlastnictví párování pod rukama.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    assert (
        await gps.claim_code(db, init.code, user.id)
    ).ok is True
    assert (await gps.claim_code(db, init.code, user.id)).ok is False

    row = await db.scalar(select(GarminPairCode))
    assert row.user_id == user.id, "druhý claim přepsal vlastníka"


# ═══════════════════════════════════════════════════════════════════════════
#  5. PROŠLÝ KÓD
# ═══════════════════════════════════════════════════════════════════════════

async def test_expired_code_cannot_be_claimed(db, user) -> None:
    """Prošlý kód neprojde potvrzením — a řádek rovnou zmizí.

    ⚠️ Kdyby zůstal ležet potvrzený, dal by se z něj přes ``/pair-poll``
    vyzvednout token i po vypršení okna.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _expire(db, init.code)

    assert (await gps.claim_code(db, init.code, user.id)).ok is False
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 0


async def test_expired_code_cannot_be_polled_even_after_claim(db, user) -> None:
    """Okno vyprší mezi potvrzením a vyzvednutím → token se nevydá."""
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)
    await _expire(db, init.code)

    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
            response=Response(),
            db=db,
        )
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")
    assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 0
    # Prošlý řádek zmizel — nejde ho uplatnit „na druhý pokus".
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 0


async def test_expired_unclaimed_code_is_not_pending(db) -> None:
    """Prošlý nepotvrzený kód nesmí hodinky nechat čekat donekonečna."""
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _expire(db, init.code)

    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
            response=Response(),
            db=db,
        )
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")


# ═══════════════════════════════════════════════════════════════════════════
#  6. ⛔ JEDNA HLÁŠKA PRO VŠECHNY DŮVODY
# ═══════════════════════════════════════════════════════════════════════════

async def test_one_error_message_for_every_bad_claim_reason(db, user) -> None:
    """⛔ NEEXISTUJE / PROŠLÝ / UŽ POTVRZENÝ musí být venku NEROZLIŠITELNÉ.

    ``/pair-lookup`` a ``/pair-confirm`` jsou místa, kde jde kód hádat. Kdyby
    se hlášky lišily, dalo by se hádáním zjišťovat, který kód existuje — a tím
    zúžit prostor pro hrubou sílu ze 31⁸ na mnohem míň.

    ⚠️ Od druhé vlny to musí platit pro OBA endpointy zvlášť. Lookup je navíc
    ten pohodlnější cíl: nemá vedlejší efekt, takže se na něm dá zkoušet
    donekonečna (respektive do vyčerpání limitu) bez jakékoli stopy v datech.
    """
    # 1) nikdy nevydaný
    never_issued = "AAAA-BBBB"
    # 2) prošlý
    expired = (
        await garmin_ciq.pair_init(
            garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
            db=db,
        )
    ).code
    await _expire(db, expired)
    # 3) už potvrzený
    claimed = (
        await garmin_ciq.pair_init(
            garmin_ciq.PairInitRequest(
                device_id=OTHER_WATCH, device_model="fenix7"
            ),
            db=db,
        )
    ).code
    await _pair_in_app(db, claimed, user.id)

    # 1) LOOKUP — hlášky se nesmí lišit…
    details = []
    for code in (never_issued, expired, claimed):
        with pytest.raises(HTTPException) as exc:
            await _lookup(db, code, user.id)
        details.append((exc.value.status_code, exc.value.detail))

    assert details == [(400, "invalid_code")] * 3, (
        "chybové odpovědi lookupu se liší → jde zjišťovat, který kód existuje"
    )

    # 2) …a totéž musí platit pro CONFIRM, včetně čtvrtého důvodu
    #    „pairing_id nesedí" (tj. pokus potvrdit bez předchozího lookupu).
    details = []
    for code in (never_issued, expired, claimed):
        with pytest.raises(HTTPException) as exc:
            await _confirm(db, code, user.id, gps.pairing_id_for(code))
        details.append((exc.value.status_code, exc.value.detail))
    with pytest.raises(HTTPException) as exc:
        await _confirm(db, never_issued, user.id, "0" * 32)
    details.append((exc.value.status_code, exc.value.detail))

    assert details == [(400, "invalid_code")] * 4, (
        "chybové odpovědi confirmu se liší → jde rozeznat neplatný kód "
        "od chybějícího lookupu"
    )


@pytest.mark.parametrize("blank", ["   ", "\t", " \n "])
def test_blank_device_id_is_rejected_by_validation(blank) -> None:
    """⚠️ Prázdné ``device_id`` nesmí projít.

    ``min_length=1`` samo o sobě mezery pustí. Řádek s prázdným zařízením je
    přitom nebezpečný: ``/pair-poll`` na ``device_id`` matchuje, takže by
    „prázdné" zařízení sedělo každému jinému prázdnému — a kdokoli by si mohl
    vyzvednout cizí token. Musí to spadnout na validaci (422), ne na 500
    a hlavně ne tiše projít.
    """
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        garmin_ciq.PairInitRequest(device_id=blank, device_model="venusq2")
    with pytest.raises(ValidationError):
        garmin_ciq.PairPollRequest(device_id=blank, code="K7M4-P2XQ")


@pytest.mark.parametrize("bogus", ["", "   ", "SHORT", "K7M4P2XQEXTRA", "????????"])
async def test_malformed_claim_codes_are_rejected(db, user, bogus) -> None:
    """Podvržený nebo pokažený kód nesmí projít — a existuje přitom platný jiný."""
    await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    assert (await gps.claim_code(db, bogus, user.id)).ok is False


# ═══════════════════════════════════════════════════════════════════════════
#  7. V DB NIKDY PLAINTEXT KÓD
# ═══════════════════════════════════════════════════════════════════════════

async def test_plaintext_code_is_never_stored_anywhere(db, user) -> None:
    """Kód visí na displeji a projde rukama — v DB smí být jen SHA-256 hash.

    Test kouká na ÚPLNĚ VŠECHNY sloupce řádku (ne jen na ``code_hash``), aby
    se kód nedal omylem odložit třeba do ``note`` nebo ``device_model``.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    raw = gps.normalize_code(init.code)

    async def _dump() -> str:
        rows = (await db.execute(select(GarminPairCode))).scalars().all()
        return " | ".join(
            str(getattr(row, col.name)) for row in rows
            for col in GarminPairCode.__table__.columns
        )

    before = await _dump()
    assert raw not in before, "plaintext kód v DB po /pair-init"
    assert init.code not in before, "kód i s oddělovačem v DB po /pair-init"
    assert gps.hash_code(raw) in before, "hash v DB chybí → nešlo by ho ověřit"

    look = await _lookup(db, init.code, user.id)
    # ⛔ Ani `pairing_id` nesmí být kód v přestrojení — je to HMAC.
    assert raw not in look.pairing_id
    assert init.code not in look.pairing_id

    await _confirm(db, init.code, user.id, look.pairing_id)
    after = await _dump()
    assert raw not in after, "plaintext kód v DB po /pair-confirm"
    assert init.code not in after
    assert look.pairing_id not in after, (
        "pairing_id se odložil do DB → lookup přestal být read-only"
    )

    # A ani token, který z kódu vznikne, si kód nikam neodloží.
    await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    tokens = (await db.execute(select(DeviceToken))).scalars().all()
    token_dump = " | ".join(
        str(getattr(row, col.name)) for row in tokens
        for col in DeviceToken.__table__.columns
    )
    assert raw not in token_dump, "plaintext kód se propsal do device_tokens"


# ═══════════════════════════════════════════════════════════════════════════
#  8. ÚKLID A ZNEPLATNĚNÍ PŘEDCHOZÍHO KÓDU
# ═══════════════════════════════════════════════════════════════════════════

async def test_new_init_invalidates_the_previous_unclaimed_code(db, user) -> None:
    """Na displeji nesmí viset kód, který server už nezná.

    Kdyby starý kód zůstal platný, uživatel by mohl potvrdit ten, který
    hodinky mezitím přestaly zobrazovat — a párování by se zaseklo.
    """
    first = (
        await garmin_ciq.pair_init(
            garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
            db=db,
        )
    ).code
    second = (
        await garmin_ciq.pair_init(
            garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
            db=db,
        )
    ).code

    assert (await gps.claim_code(db, first, user.id)).ok is False
    assert (await gps.claim_code(db, second, user.id)).ok is True
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 1


async def test_init_does_not_touch_other_watches(db, user) -> None:
    """Dvoje hodinky se nesmí párovat navzájem pod rukama."""
    mine = (
        await garmin_ciq.pair_init(
            garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
            db=db,
        )
    ).code
    await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=OTHER_WATCH, device_model="fenix7"),
        db=db,
    )
    assert (await gps.claim_code(db, mine, user.id)).ok is True


async def test_init_keeps_a_claimed_code_waiting_for_pickup(db, user) -> None:
    """Potvrzený, ale ještě nevyzvednutý kód nesmí zrušit jiné zařízení.

    Ruší se jen NEPOTVRZENÉ kódy téhož ``device_id`` — potvrzený řádek si
    zaslouží dožít, protože si pro něj hodinky možná zrovna jdou.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)
    await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=OTHER_WATCH, device_model="fenix7"),
        db=db,
    )
    result = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    assert result["device_token"]


async def test_cleanup_also_removes_expired_rows_with_null_user(db) -> None:
    """⚠️ ÚKLID MUSÍ POKRÝT I NOVOU CESTU.

    Řádky z ``/pair-init`` mají ``user_id = NULL``. Kdyby se úklid vázal na
    ``user_id``, tyhle by se nikdy nesmazaly a tabulka by tiše rostla —
    a to u endpointu BEZ autentizace.
    """
    stale = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=OTHER_WATCH, device_model="fenix7"),
        db=db,
    )
    await _expire(db, stale.code)
    row = await db.scalar(select(GarminPairCode))
    assert row.user_id is None, "předpoklad testu: řádek nemá vlastníka"

    # Úklid běží při KAŽDÉM vydání kódu — obě cesty.
    await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    remaining = (await db.execute(select(GarminPairCode.device_id))).scalars().all()
    assert remaining == [WATCH], "prošlý řádek s user_id = NULL se neuklidil"


async def test_legacy_path_cleanup_also_sweeps_null_user_rows(db, user) -> None:
    """Totéž, ale úklid spustí STARÁ cesta (``/pair-code``)."""
    stale = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _expire(db, stale.code)

    await gps.create_code(db, user.id)
    remaining = (await db.execute(select(GarminPairCode.user_id))).scalars().all()
    assert remaining == [user.id]


async def test_legacy_path_does_not_delete_a_claimed_reverse_pairing(db, user) -> None:
    """⚠️ Stará cesta nesmí sáhnout na potvrzené párování z nové cesty.

    ``create_code`` ruší předchozí kódy téhož uživatele. Kdyby to dělalo
    i pro potvrzené řádky, stačilo by si v appce omylem nechat vydat starý
    kód a hodinkám by se párování rozpadlo těsně před vyzvednutím.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)
    await gps.create_code(db, user.id)  # stará cesta

    result = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    assert result["device_token"]


async def test_legacy_path_still_works_unchanged(db, user) -> None:
    """⛔ ZPĚTNÁ KOMPATIBILITA: už rozdané widgety běží na staré cestě.

    Migrace 0077 přidala ``device_id`` jako NOT NULL — stará cesta ho nezná
    a musí vkládat zástupnou konstantu, jinak by ``/pair-code`` spadl.
    """
    code, ttl = await gps.create_code(db, user.id)
    assert ttl == 600, "stará cesta má pořád 10 minut"

    row = await db.scalar(select(GarminPairCode))
    assert row.device_id == gps.LEGACY_DEVICE_ID
    assert row.user_id == user.id
    assert row.claimed_at is None

    assert await gps.consume_code(db, code) == user.id


# ═══════════════════════════════════════════════════════════════════════════
#  9. TTL A RATE LIMITY
# ═══════════════════════════════════════════════════════════════════════════

def test_reverse_pairing_ttl_is_shorter_than_the_legacy_one() -> None:
    """Kód z nové cesty visí na DISPLEJI, kde ho vidí každý poblíž.

    Kratší okno zároveň zmenšuje prostor pro „útok podstrčeným kódem".
    """
    assert gps.INIT_TTL == timedelta(minutes=5)
    assert gps.INIT_TTL < gps.DEFAULT_TTL


@pytest.mark.parametrize(
    "path,limiter",
    [
        ("/garmin-ciq/pair-init", "garmin_pair_init_rate_limit"),
        ("/garmin-ciq/pair-lookup", "garmin_pair_lookup_rate_limit"),
        ("/garmin-ciq/pair-confirm", "garmin_pair_confirm_rate_limit"),
        ("/garmin-ciq/pair-poll", "garmin_pair_poll_rate_limit"),
        ("/garmin-ciq/unpair", "garmin_unpair_rate_limit"),
    ],
)
def test_new_endpoints_declare_their_rate_limit(path, limiter) -> None:
    """Regrese: limit musí být ZADRÁTOVANÝ v endpointu, ne jen „doporučený".

    Bez téhle kontroly by šlo ``dependencies=[...]`` při refaktoru vypustit
    a nic by se nerozsvítilo — endpoint by dál fungoval, jen bez ochrany.
    """
    route = next(
        r for r in garmin_ciq.router.routes if getattr(r, "path", None) == path
    )
    names = [d.call.__name__ for d in route.dependant.dependencies if d.call]
    assert limiter in names


@pytest.fixture
def _limiter_on(_limiter_off, monkeypatch):
    """Zapni limiter a vyprázdni kbelíky.

    ⚠️ Limiter se v ``ENVIRONMENT=test`` VYPÍNÁ, aby nerozhazoval ostatní
    testy. Testy „limit funguje" ho proto zapínají explicitně — jinak by byly
    zeleně nefunkční.

    ⚠️ Závislost na ``_limiter_off`` je ZÁMĚRNÁ, i když ta fixture je autouse:
    zaručuje POŘADÍ (nejdřív vypnout a vyprázdnit, potom zapnout). Bez toho by
    autouse fixture mohla limiter vypnout až po tomhle zapnutí.
    """
    monkeypatch.setattr(rate_limit, "_ENABLED", True)
    monkeypatch.setattr(rate_limit, "_buckets", {})
    yield


class _FakeRequest:
    """Minimum, které ``middleware.rate_limit._client_ip`` potřebuje."""

    def __init__(self, ip: str = "203.0.113.7") -> None:
        self.headers = {"x-real-ip": ip}
        self.client = None


def test_confirm_is_the_tightest_limit(_limiter_on) -> None:
    """``/pair-confirm`` mění kód na přístup k datům → 5 / 15 min na IP."""
    request = _FakeRequest()
    for _ in range(5):
        rate_limit.garmin_pair_confirm_rate_limit(request)
    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_pair_confirm_rate_limit(request)
    assert exc.value.status_code == 429


def test_lookup_limit_is_just_as_tight(_limiter_on) -> None:
    """⚠️ NOVÝ ENDPOINT, NA KTERÉM JDE HÁDAT „ZADARMO".

    ``/pair-lookup`` nic nemění, takže útočníka nic nestojí zkusit to znovu —
    tím je pohodlnějším orákulem než ``/pair-confirm``, ne méně pohodlným.
    Limit proto NESMÍ být volnější než u confirmu. Kdyby se sem někdy dostala
    „vždyť to jen čte" úvaha a limit se uvolnil, rozdělení claimu na dva kroky
    by hádání kódu zlevnilo — a bezpečnostní oprava by byla čistý ústup.
    """
    request = _FakeRequest("203.0.113.11")
    for _ in range(5):
        rate_limit.garmin_pair_lookup_rate_limit(request)
    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_pair_lookup_rate_limit(request)
    assert exc.value.status_code == 429


def test_lookup_and_confirm_share_the_per_user_brake(_limiter_on) -> None:
    """⭐ Rozdělení na dva kroky NESMÍ zvětšit rozpočet pokusů na účet.

    Per-IP limit se dá ředit rotací IP; kbelík na ``user_id`` ne. A protože ho
    lookup i confirm SDÍLEJÍ, platí na účet pořád deset pokusů za čtvrt hodiny
    — stejně jako když byl endpoint jeden. Kdyby měl každý krok vlastní
    kbelík, útočník s účtem by měl rázem dvojnásobek.
    """
    # Sedm přes lookup + tři přes confirm = deset, tedy plný rozpočet.
    for _ in range(7):
        rate_limit.garmin_pair_user_limit(42)
    for _ in range(3):
        rate_limit.garmin_pair_user_limit(42)
    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_pair_user_limit(42)
    assert exc.value.status_code == 429

    rate_limit.garmin_pair_user_limit(43)  # jiný uživatel projde


def test_a_legitimate_pairing_fits_in_the_per_user_budget(_limiter_on) -> None:
    """Sdílený kbelík nesmí rozbít běžné použití.

    Jedno párování = dvě volání (lookup + confirm), takže do rozpočtu 10 se
    vejde pět celých párování po sobě. Kdyby to bylo těsnější, uživatel, který
    si hodinky odpojí a hned zase připojí, by dostal 429 bez vlastní viny.
    """
    for _ in range(5):
        rate_limit.garmin_pair_user_limit(77)  # lookup
        rate_limit.garmin_pair_user_limit(77)  # confirm


def test_init_limit_stops_table_flooding(_limiter_on) -> None:
    """``/pair-init`` je bez auth a každé volání zakládá řádek v DB."""
    request = _FakeRequest("198.51.100.9")
    for _ in range(6):
        rate_limit.garmin_pair_init_rate_limit(request)
    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_pair_init_rate_limit(request)
    assert exc.value.status_code == 429


def test_poll_limit_is_loose_enough_for_real_polling(_limiter_on) -> None:
    """⚠️ Hodinky se ptají ve smyčce 5 minut.

    Při kadenci 5 s je to ~60 dotazů na jedno párování. Kdyby tu byla pětka
    jako u ``/pair-claim``, párování by se rozbilo po prvních vteřinách.
    """
    request = _FakeRequest("192.0.2.5")
    for _ in range(60):  # reálné doptávání celého okna
        rate_limit.garmin_pair_poll_rate_limit(request)

    for _ in range(30):  # zbytek rozpočtu
        rate_limit.garmin_pair_poll_rate_limit(request)
    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_pair_poll_rate_limit(request)
    assert exc.value.status_code == 429


def test_unpair_limit_exists_and_bites(_limiter_on) -> None:
    """``/garmin-ciq/unpair`` — 10 / 15 min na IP.

    Endpoint jede na device tokenu, takže se na něm nedá nic hádat (kdo token
    má, přístup už má). Limit je proti zacyklenému widgetu a proti zápisovému
    floodu do ``device_tokens`` — a nesmí být tak přísný, aby uživateli
    zabránil odpárovat a hned zase spárovat.
    """
    request = _FakeRequest("198.51.100.44")
    for _ in range(10):
        rate_limit.garmin_unpair_rate_limit(request)
    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_unpair_rate_limit(request)
    assert exc.value.status_code == 429


# ═══════════════════════════════════════════════════════════════════════════
#  10. ⛔⛔ CESTY SE NESMÍ KŘÍŽIT (2026-08-27, TŘETÍ VLNA)
# ═══════════════════════════════════════════════════════════════════════════
#
# Obě cesty (stará „appka → hodinky", nová „hodinky → appka") bydlí v JEDNÉ
# tabulce a liší se jediným rozlišovačem: ``device_id == LEGACY_DEVICE_ID``.
# Dokud se ten rozlišovač nepoužíval, každá funkce viděla i řádky té druhé
# cesty — a z toho plynuly tři nezávislé vady najednou. Testy v téhle sekci
# hlídají, že se to nevrátí.

async def test_legacy_pair_cannot_touch_a_reverse_path_code(db, user) -> None:
    """⛔⛔ STARÁ ``/pair`` NESMÍ SÁHNOUT NA KÓD Z ``/pair-init``.

    Původní ``consume_code`` mazal řádek jen podle ``code_hash``. Řádky nové
    cesty mají ``user_id NULL`` → ``int(None)`` → **HTTP 500, a řádek už byl
    smazaný**. Tři následky naráz:

      1. **500 místo 400** — a tedy i zápis do ``app_error_log`` a odtud do
         dohledového dashboardu (falešný poplach z útoku, který je „jen"
         hádání kódu),
      2. **orákulum** — 500 vs 400 prozradí, že takový kód existuje, čímž
         padá invariant „jedna hláška pro všechny důvody",
      3. **DoS bez přihlášení** — kdo vidí kód na displeji hodinek, umí
         opakovaně shazovat rozdělané párování.

    Test je proto DVOJÍ: musí přijít 400 **a** řádek musí zůstat ležet.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )

    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_device(
            garmin_ciq.PairRequest(code=init.code, device_id=WATCH),
            db=db,
        )
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code"), (
        "stará cesta na kódu nové cesty spadla jinak než na 400 — "
        "buď 500 (TypeError), nebo dokonce vydala token"
    )

    # ⚠️ Čte se po SLOUPCÍCH, ne přes ORM objekt: dotaz na sloupce jde vždycky
    # do DB, kdežto objekt z identity mapy by mohl ukazovat stav z doby před
    # voláním — a test by prošel, i kdyby řádek zmizel.
    rows = (
        await db.execute(
            select(GarminPairCode.user_id, GarminPairCode.claimed_at)
        )
    ).all()
    assert rows == [(None, None)], (
        "⛔ stará /pair sáhla na rozdělané párování nové cesty"
    )

    # …a legitimní průběh nové cesty pořád projde až k tokenu.
    await _pair_in_app(db, init.code, user.id)
    ok = await garmin_ciq.pair_poll(
        garmin_ciq.PairPollRequest(device_id=WATCH, code=init.code),
        response=Response(),
        db=db,
    )
    assert ok["device_token"]


async def test_legacy_pair_ignores_a_confirmed_reverse_pairing(db, user) -> None:
    """A totéž pro POTVRZENÝ řádek nové cesty (ten už ``user_id`` má).

    Bez rozlišovače by na něm ``consume_code`` nespadl — vydal by token
    komukoli, kdo kód zná, a to úplně mimo kontrolu ``device_id``, na které
    stojí obrana ``/pair-poll``.
    """
    init = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    await _pair_in_app(db, init.code, user.id)

    assert await gps.consume_code(db, init.code) is None
    assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 0
    # Řádek zůstal — hodinky si pro něj pořád přijdou.
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 1


async def test_poll_is_not_an_oracle_for_legacy_codes(db, user) -> None:
    """⛔⛔ ``/pair-poll`` S ``device_id = "legacy-app"`` MUSÍ VRÁTIT 400.

    Všechny řádky staré cesty mají tutéž konstantu v ``device_id``, a to je
    přesně ta hodnota, kterou si volající ``/pair-poll`` posílá SÁM. Kontrola
    „patří ten kód tomuhle zařízení?" tím pro starou cestu degenerovala na
    „napiš ``legacy-app``" — a neautentizovaný útočník rozlišil ``202``
    (kód existuje) od ``400`` (neexistuje).

    ⚠️ Cena toho rozdílu: hádání by se přesunulo z ``/pair`` (5 / 15 min,
    tedy 480 pokusů/den/IP) na ``/pair-poll`` (90 / 5 min = 25 920/den/IP),
    tedy **54× levněji**.
    """
    legacy_code, _ = await gps.create_code(db, user.id)

    with pytest.raises(HTTPException) as exc:
        await garmin_ciq.pair_poll(
            garmin_ciq.PairPollRequest(
                device_id=gps.LEGACY_DEVICE_ID, code=legacy_code
            ),
            response=Response(),
            db=db,
        )
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code"), (
        "202 na kód staré cesty → /pair-poll je orákulum na jeho existenci"
    )

    # ⛔ A pokus nesmí kód spotřebovat — jinak by šlo cizí párování shazovat.
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 1
    assert await gps.consume_code(db, legacy_code) == user.id


async def test_poll_with_the_reserved_device_id_never_yields_a_token(db, user) -> None:
    """Ani ``ready`` větev se přes rezervovanou hodnotu nedá otevřít.

    ⚠️ Sem se dá dostat jedině tehdy, kdyby se rezervovaná hodnota dala
    protlačit do ``/pair-init``. Test to zkouší obejít voláním služby napřímo,
    protože právě takhle by se vada vrátila — přes „pomocný skript", který
    Pydantic validaci mine.
    """
    with pytest.raises(ValueError):
        await gps.create_init_code(db, device_id=gps.LEGACY_DEVICE_ID)
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 0


async def test_pair_init_cannot_wipe_the_legacy_codes_of_all_users(db, user) -> None:
    """⛔⛔ ``/pair-init`` BYL NEAUTENTIZOVANÝ ``DELETE`` DO CIZÍCH ŘÁDKŮ.

    Mazal ``WHERE device_id = <z těla requestu> AND claimed_at IS NULL``.
    ``device_id`` je přitom libovolný text od kohokoli — jedno volání
    s ``legacy-app`` tedy smazalo **nepotvrzené kódy VŠECH uživatelů** ze
    staré cesty, a rozpočet 6 / 10 min stačil na trvalé znefunkčnění.

    Dvě nezávislé pojistky, test ověřuje obě:
      1. rezervovaná hodnota neprojde ani validací požadavku (422),
      2. i kdyby prošla, ``DELETE`` má řádky staré cesty vyloučené.
    """
    from pydantic import ValidationError

    legacy_code, _ = await gps.create_code(db, user.id)

    # 1) Pydantic (endpoint → 422).
    with pytest.raises(ValidationError):
        garmin_ciq.PairInitRequest(
            device_id=gps.LEGACY_DEVICE_ID, device_model="venusq2"
        )

    # 2) Služba — přímé volání (skript, budoucí jiný router).
    with pytest.raises(ValueError):
        await gps.create_init_code(db, device_id=gps.LEGACY_DEVICE_ID)

    # ⛔ A hlavně: kód staré cesty tohle všechno přežil a dál platí.
    assert await gps.consume_code(db, legacy_code) == user.id


async def test_reverse_path_cannot_hijack_a_legacy_code(db, user) -> None:
    """⛔ Kód staré cesty nejde „převzít" přes ``/pair-lookup`` + ``/pair-confirm``.

    Řádky staré cesty jsou taky ``claimed_at IS NULL``, takže je nová cesta
    bez rozlišovače viděla. Útočník, který cizí kód zná, by si na něj přepsal
    ``user_id`` — a hodinky, které ho pak uplatní přes ``/pair``, by se
    spárovaly K JEHO ÚČTU a posílaly mu cizí data.

    ⛔ Odpověď je STEJNÁ jako u neplatného kódu (jedna hláška pro všechny
    důvody), takže se z ní nedá poznat, že takový kód existuje.
    """
    victim = User(
        email="obet@example.com", username="obet", hashed_password="x", is_active=True
    )
    db.add(victim)
    await db.commit()
    victim_id = victim.id

    legacy_code, _ = await gps.create_code(db, victim_id)

    with pytest.raises(HTTPException) as exc:
        await _lookup(db, legacy_code, user.id)
    assert (exc.value.status_code, exc.value.detail) == (400, "invalid_code")

    # I přímé volání primitiva (kdyby někdo obešel router) musí selhat.
    assert (await gps.claim_code(db, legacy_code, user.id)).ok is False

    rows = (
        await db.execute(
            select(GarminPairCode.user_id, GarminPairCode.claimed_at)
        )
    ).all()
    assert rows == [(victim_id, None)], "kód staré cesty se přepsal na cizí účet"
    # A původní majitel ho pořád uplatní.
    assert await gps.consume_code(db, legacy_code) == victim_id


# ═══════════════════════════════════════════════════════════════════════════
#  11. ⭐ PŘEPÁROVÁNÍ ODVOLÁVÁ PŘEDCHOZÍ TOKEN
# ═══════════════════════════════════════════════════════════════════════════

async def _revoked_flags(db) -> list[bool]:
    """``[byl odvolán?]`` v pořadí vydání.

    ⚠️ Dotaz na SLOUPEC, ne na ORM objekt: hromadný ``UPDATE`` nemusí
    propsat nový stav do objektů, které si session drží, a test by pak četl
    hodnotu z doby před odvoláním.
    """
    rows = (
        await db.execute(
            select(DeviceToken.revoked_at).order_by(DeviceToken.id)
        )
    ).scalars().all()
    return [value is not None for value in rows]


async def test_repairing_the_same_watch_revokes_the_previous_token(db, user) -> None:
    """⛔ Trojí spárování jedněch hodinek NESMÍ nechat tři platné roční tokeny.

    Vydání nového tokenu dřív předchozí nijak nerušilo. Uživatel pak v seznamu
    zařízení viděl tři řádky, odvolal „ty svoje" — a přesto zůstal platný
    token, o kterém nevěděl. Platnost je přitom 365 dní.
    """
    for _ in range(3):
        assert (await _pair_watch(db, user.id))["device_token"]

    assert await _revoked_flags(db) == [True, True, False], (
        "po přepárování zůstal platný i některý ze starých tokenů"
    )

    jtis = (
        await db.execute(select(DeviceToken.jti).order_by(DeviceToken.id))
    ).scalars().all()
    # A ověření, které běží při KAŽDÉM požadavku hodinek, to vidí stejně.
    for old in jtis[:-1]:
        with pytest.raises(dts.DeviceTokenRevoked):
            await dts.assert_not_revoked(db, {"jti": old})
    await dts.assert_not_revoked(db, {"jti": jtis[-1]})  # nesmí vyhodit


async def test_repairing_never_touches_another_user_or_another_watch(db, user) -> None:
    """⚠️ Odvolání se musí trefit PŘESNĚ do ``(user_id, device_id)``.

    Dvě chyby, které by tady byly fatální:
      * odvolat podle samotného ``device_id`` → přepárování jednoho člověka
        shodí hodinky jinému (``device_id`` si generují hodinky samy, kolize
        ani zlomyslná shoda nejsou vyloučené),
      * odvolat všechno uživatelovo → kdo má dvoje hodinky, přijde
        přepárováním těch prvních o ty druhé.
    """
    other_user = User(
        email="druhy@example.com",
        username="druhy",
        hashed_password="x",
        is_active=True,
    )
    db.add(other_user)
    await db.commit()

    # Cizí účet, STEJNÉ device_id.
    await _pair_watch(db, other_user.id, WATCH)
    # Tentýž účet, JINÉ hodinky.
    await _pair_watch(db, user.id, OTHER_WATCH, model="fenix7")
    # A teď dvakrát ty naše.
    await _pair_watch(db, user.id, WATCH)
    await _pair_watch(db, user.id, WATCH)

    assert await _revoked_flags(db) == [False, False, True, False], (
        "odvolání sáhlo mimo (user_id, device_id) — cizí nebo druhé hodinky"
    )


# ═══════════════════════════════════════════════════════════════════════════
#  12. ⭐ ODPÁROVÁNÍ Z HODINEK ODVOLÁ TOKEN I NA SERVERU
# ═══════════════════════════════════════════════════════════════════════════

async def _authenticate(db, token: str):
    """Projdi PŘESNĚ tou cestou, kterou jdou ``/batch`` i ``/current``.

    Obě visí na ``get_device_context``, takže tohle je věrné „co udělá server,
    až se hodinky příště ozvou" — ne domněnka o tom, co by udělal.
    """
    return await garmin_ciq.get_device_context(
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
        db=db,
    )


async def test_unpair_makes_the_token_stop_working(db, user) -> None:
    """⛔⛔ JÁDRO NÁLEZU: ``unpair()`` na hodinkách byl jen LOKÁLNÍ.

    Smazal ``jwt_token`` ze ``Storage`` a tím to skončilo — na serveru token
    platil dál **365 dní**. Uživatel, který si hodinky odpojil (třeba proto,
    že je někomu předává), byl přesvědčený, že přístup zrušil.
    """
    paired = await _pair_watch(db, user.id)
    token = paired["device_token"]

    ctx = await _authenticate(db, token)  # před odpárováním token funguje
    assert ctx.user.id == user.id
    assert ctx.token_device_id == WATCH

    result = await garmin_ciq.unpair_device(ctx=ctx, db=db)
    assert (result.status, result.revoked) == ("unpaired", True)

    with pytest.raises(HTTPException) as exc:
        await _authenticate(db, token)
    assert exc.value.status_code == 401, (
        "token po /unpair pořád platí → odpárování je jen kosmetika"
    )


def test_batch_and_current_go_through_the_same_gate() -> None:
    """Pojistka k testu výš: ``/batch`` i ``/current`` opravdu visí na
    ``get_device_context``.

    Kdyby některý z nich přešel na jiné ověření, přestal by ho test
    ``test_unpair_makes_the_token_stop_working`` pokrývat — a nikdo by si toho
    nevšiml, protože ten test by dál procházel.
    """
    for path in ("/garmin-ciq/batch", "/garmin-ciq/current", "/garmin-ciq/unpair"):
        route = next(
            r for r in garmin_ciq.router.routes if getattr(r, "path", None) == path
        )
        calls = {d.call for d in route.dependant.dependencies if d.call}
        assert garmin_ciq.get_device_context in calls, (
            f"{path} nejede přes get_device_context → odvolání tokenu ho "
            f"nemusí zastavit"
        )


async def test_unpair_revokes_only_its_own_token(db, user) -> None:
    """⛔ Odpárování jedněch hodinek nesmí shodit jiné zařízení.

    ``jti`` se bere z OVĚŘENÉHO tokenu, ne z těla požadavku — a i tak je
    v podmínce ``user_id``, aby se to nedalo obejít jinou cestou.
    """
    other_user = User(
        email="treti@example.com",
        username="treti",
        hashed_password="x",
        is_active=True,
    )
    db.add(other_user)
    await db.commit()

    mine = await _pair_watch(db, user.id, WATCH)
    second_watch = await _pair_watch(db, user.id, OTHER_WATCH, model="fenix7")
    foreign = await _pair_watch(db, other_user.id, "fenix8-cafebabe", model="fenix8")

    ctx = await _authenticate(db, mine["device_token"])
    await garmin_ciq.unpair_device(ctx=ctx, db=db)

    # Ostatní tokeny fungují dál.
    assert (await _authenticate(db, second_watch["device_token"])).user.id == user.id
    assert (
        await _authenticate(db, foreign["device_token"])
    ).user.id == other_user.id

    # A cizí `jti` nejde odvolat ani „ručně" podstrčeným kontextem.
    forged = garmin_ciq.DeviceContext(
        user=_FakeUser(user.id),
        jti=(
            await db.scalar(
                select(DeviceToken.jti).where(DeviceToken.user_id == other_user.id)
            )
        ),
        token_device_id="fenix8-cafebabe",
    )
    assert (await garmin_ciq.unpair_device(ctx=forged, db=db)).revoked is False
    assert (
        await _authenticate(db, foreign["device_token"])
    ).user.id == other_user.id


async def test_unpair_is_idempotent(db, user) -> None:
    """Opakované odpárování nesmí nic rozbít.

    Druhé volání týmž tokenem už neprojde ověřením (401) — pro hodinky je to
    totéž jako úspěch, protože svůj ``Storage`` mažou tak jako tak. A přímé
    zavolání služby podruhé vrátí ``False`` („nebylo co odvolávat"), ne chybu.
    """
    paired = await _pair_watch(db, user.id)
    ctx = await _authenticate(db, paired["device_token"])

    assert (await garmin_ciq.unpair_device(ctx=ctx, db=db)).revoked is True
    assert (await garmin_ciq.unpair_device(ctx=ctx, db=db)).revoked is False

    with pytest.raises(HTTPException) as exc:
        await _authenticate(db, paired["device_token"])
    assert exc.value.status_code == 401

    # Pořád je to JEDEN řádek a je odvolaný.
    assert await _revoked_flags(db) == [True]


async def test_unpair_of_a_token_without_jti_does_not_explode(db, user) -> None:
    """Starý token (před evidencí ``jti``) odvolat nejde — a nesmí to spadnout.

    Fail-open na chybějící ``jti`` je záměrný (viz ``device_token_service``).
    Endpoint proto vrátí ``revoked=False``: hodinky ``Storage`` vyčistí,
    a že se na serveru nedalo nic odvolat, je vidět v odpovědi i v logu.
    """
    ctx = garmin_ciq.DeviceContext(
        user=_FakeUser(user.id), jti=None, token_device_id=WATCH
    )
    result = await garmin_ciq.unpair_device(ctx=ctx, db=db)
    assert (result.status, result.revoked) == ("unpaired", False)


# ═══════════════════════════════════════════════════════════════════════════
#  13. KOLIZE HASHE KÓDU (P2)
# ═══════════════════════════════════════════════════════════════════════════

async def test_init_survives_a_code_collision(db, monkeypatch) -> None:
    """Kolize na ``ix_garmin_pair_codes_code_hash`` → jeden retry, ne 500.

    Při 31⁸ je to prakticky nemožné, ale „prakticky nemožné" a „vrátí uživateli
    500" se k sobě nehodí. ⚠️ Retry musí zopakovat CELÝ blok včetně úklidu —
    ``ROLLBACK`` po kolizi zahodí i ty ``DELETE``.
    """
    first = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=OTHER_WATCH, device_model="fenix7"),
        db=db,
    )
    colliding = gps.normalize_code(first.code)

    issued: list[str] = []

    def _generate() -> str:
        # 1. pokus: kód, který v tabulce UŽ JE (jiné zařízení, takže ho úklid
        # nesmaže) → IntegrityError. 2. pokus: normální nový kód.
        issued.append(colliding if not issued else "K7M4P2XQ")
        return issued[-1]

    monkeypatch.setattr(gps, "generate_code", _generate)

    second = await garmin_ciq.pair_init(
        garmin_ciq.PairInitRequest(device_id=WATCH, device_model="venusq2"),
        db=db,
    )
    assert len(issued) == 2, "kolize se neopakovala (nebo se opakovala moc)"
    assert gps.normalize_code(second.code) == "K7M4P2XQ"

    # Oba řádky existují a oba jsou použitelné — úklid se po rollbacku zopakoval.
    devices = set(
        (await db.execute(select(GarminPairCode.device_id))).scalars().all()
    )
    assert devices == {WATCH, OTHER_WATCH}
