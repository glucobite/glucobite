"""⭐ Chybový log je MĚŘIDLO — regresní sada (2026-09-11).

PROČ EXISTUJE
-------------
10. 9. 2026 přišel z dohledu poplach *„1× nová chyba — `_TypeError` (nový)"*.
⛔ **Nikdo ho nedohledal.** Kolem něj bylo ~40 řádků hluku a ten jediný řádek,
o který šlo, v něm zapadl; našel se až o den později cíleným SQL dotazem.

Hluk měl dvě příčiny a obě opravuje tenhle balík:

  **A — do grupovacího sloupce tekl volný text.** `error_kind` (plaintext,
  String(80), vstupuje do `fingerprint`) dostal uříznutý slovník z odpovědi
  Dexcomu::

      {'timestamp': <redacted-num>, 'path': '/ShareWebServices/Ser

  ⇒ každý takový řádek má VLASTNÍ druh chyby, ⛔ nic se nespočítá dohromady
  a porucha se v agregaci rozdrolí. ⭐ Oprava: `error_kind`/`error_code` je
  KRÁTKÝ IDENTIFIKÁTOR (`utils/log_redaction.normalize_error_kind`), volný
  text jde do (šifrovaného) `detail`.

  **B — do měřidla tekl očekávaný provoz.** `passlib` × `bcrypt 4.x` hlásí při
  každém startu neškodné „(trapped) error reading bcrypt version" — 33× za
  4 dny. ⭐ Oprava: JMENOVITÝ filtr (logger A ZÁROVEŇ text), spočítaný.

⚠️ Je to táž nemoc, jakou projekt 10. 9. léčil u poplachů o zálohách:
⛔ stav, který je v pořádku, se hlásí jako chyba.

CO TAHLE SADA HLÍDÁ
-------------------
  A  Payload v `error_kind` → krátký identifikátor; ⛔ nic se neztratí
  B  Dva různé payloady téhož druhu → TÝŽ `error_kind` (agregace je spojí)
  C  Normální druhy chyb → ⛔ BEZE ZMĚNY (`_TypeError`, `json.decoder.…`)
  D  Jmenovitý filtr ⛔ NESMÍ spolknout nic jiného než přesně ten jeden řádek
  E  Redakce PHI dál funguje a klíče zůstávají v mezích sloupců

Testy NEVYŽADUJÍ PostgreSQL (DB vrstva se vůbec nevolá).

    cd backend && python -m pytest \
        tests/test_error_log_is_a_measuring_device_2026_09_11.py -q
"""
import json
import re
from datetime import datetime, timezone

import pytest

from schemas.app_error import AppErrorItem
from services.app_error_service import AppErrorService
from utils.log_redaction import normalize_error_kind
import utils.logging_telemetry as tel

# ── Skutečné tvary z produkce (11. 9. 2026, dotaz do app_error_log) ─────────
# Dvě RŮZNÁ provedení TÉŽE poruchy — jiný čas, jiná cesta, jiný stav.
PAYLOAD_A = (
    "{'timestamp': 1757612345678, 'path': "
    "'/ShareWebServices/Services/Publisher/ReadPublisherLatestGlucoseValues', "
    "'status': 500}"
)
PAYLOAD_B = (
    "{'timestamp': 1757699999999, 'path': "
    "'/ShareWebServices/Services/General/LoginPublisherAccountById', "
    "'status': 403}"
)
BCRYPT_MESSAGE = "(trapped) error reading bcrypt version"
BCRYPT_TRACE = (
    "Traceback (most recent call last):\n"
    '  File "/usr/local/lib/python3.12/site-packages/passlib/handlers/bcrypt.py",'
    " line 620, in _load_backend_mixin\n"
    "AttributeError: module 'bcrypt' has no attribute '__about__'"
)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


@pytest.fixture(autouse=True)
def clean_collector():
    tel.collector.reset()
    yield
    tel.collector.reset()


def _capture_log(level: str, event_dict: dict, logger_name: str = "pydexcom"):
    """Projde přesně tou cestou, kterou v provozu jede structlog processor."""
    return tel.telemetry_processor(None, level, {"logger": logger_name, **event_dict})


def _rows():
    return tel.build_rows(tel.collector.drain())


class _FakeDb:
    """Mobilní ingest se tu volá jen kvůli `build_row` — DB se nedotkne."""

    async def execute(self, stmt):  # pragma: no cover
        raise AssertionError("build_row nesmí sahat na DB")


def _item(**over) -> AppErrorItem:
    base = dict(
        occurred_at=datetime.now(timezone.utc),
        source="background",
        severity="error",
        error_kind="_TypeError",
        error_code=None,
        screen="quick-add",
        app_version="1.3.1+6",
        platform="android",
        occurrence_count=1,
        idempotency_key="idem-1",
    )
    base.update(over)
    return AppErrorItem(**base)


# ═══════════════════════════════════════════════════════════════════════════
# A — PAYLOAD V `error_kind` → KRÁTKÝ IDENTIFIKÁTOR
# ═══════════════════════════════════════════════════════════════════════════

def test_a_dexcom_payload_becomes_a_short_kind_not_a_dictionary():
    """🔴 Přesný nález z produkce: slovník z odpovědi Dexcomu v `error_kind`.

    ⭐ Tvrdíme PŘESNOU výslednou hodnotu — „něco jiného než payload" by tenhle
    test splnil i tehdy, kdyby se tam dostal jiný nesmysl.
    """
    _capture_log("error", {"event": PAYLOAD_A}, logger_name="pydexcom")
    row = _rows()[0]

    assert row["error_kind"] == "unstructured_log.pydexcom"
    # ⛔ Volný text do plaintext sloupce `error_code` taky nepatří.
    assert row["error_code"] is None
    # ⭐ …a celý payload je ZACHOVANÝ — jen tam, kam patří (šifrované `detail`).
    assert row["detail"]["message"].startswith("{'timestamp': <redacted-num>")
    assert "ReadPublisherLatestGlucoseValues" in row["detail"]["message"]
    # Modul zůstává grupovacím řezem („odkud to teče").
    assert row["screen"] == "pydexcom"


def test_a_bucket_is_per_module_so_one_library_does_not_hide_another():
    """⛔ Kbelík pro nerozpoznaný tvar NESMÍ být globální.

    Kdyby byl, schovala by se nová chyba z jedné knihovny do šumu druhé —
    a poplach „nová chyba" (dohled grupuje podle `error_kind`) by o ní mlčel.
    ⭐ To je přesně ta nemoc, kterou tenhle balík léčí, jen o patro jinde.
    """
    _capture_log("error", {"event": PAYLOAD_A}, logger_name="pydexcom")
    _capture_log("error", {"event": "['unexpected', 'row']"}, logger_name="sqlalchemy.engine")
    kinds = {row["error_kind"] for row in _rows()}
    assert kinds == {"unstructured_log.pydexcom", "unstructured_log.sqlalchemy.engine"}


def test_a_sentence_message_keeps_its_identity_as_a_word_slug():
    """Věta ⇒ první tři ČISTĚ ABECEDNÍ slova. ⭐ Číslo (`504`) se do klíče
    nedostane, takže dvě provedení téže hlášky dají TÝŽ druh — a přitom se
    „JSON decode error" ⛔ neslije s „connection refused".
    """
    _capture_log(
        "error",
        {"event": "JSON decode error: error code: 504",
         "error_class": "json.decoder.JSONDecodeError"},
        logger_name="pydexcom",
    )
    row = _rows()[0]
    assert row["error_kind"] == "json.decoder.JSONDecodeError"
    assert row["error_code"] == "json_decode_error"
    # ⭐ `504` je to jediné zajímavé číslo v celé hlášce — musí přežít.
    assert row["detail"]["message"] == "JSON decode error: error code: 504"


def test_a_nothing_is_lost_when_the_kind_is_trimmed():
    """⛔ ZTRÁTA INFORMACE SE NEKONÁ. Co se z klíče odřízlo, je v `detail`."""
    _capture_log(
        "error",
        {"event": PAYLOAD_A, "error_class": "Exception: úplně jiný text"},
        logger_name="pydexcom",
    )
    row = _rows()[0]
    assert row["error_kind"] == "Exception"
    message = row["detail"]["message"]
    assert "Exception: úplně jiný text" in message
    assert "ReadPublisherLatestGlucoseValues" in message


def test_a_mobile_ingest_normalizes_the_same_way():
    """⛔ Klient je nedůvěryhodná strana a APK je zamrzlé ⇒ opravit se to dá
    jen na serveru. ⭐ Táž normalizace jako u serverové cesty."""
    row = AppErrorService(_FakeDb()).build_row(
        _item(error_kind=PAYLOAD_A, error_code="500 Internal Server Error"),
        user_id=1,
    )
    assert row["error_kind"] == "unstructured_log.quick-add"
    # „500 Internal Server Error" není kód, ale věta začínající číslem ⇒ do
    # `error_code` se nedostane nic (fallback je tam ZÁMĚRNĚ `None`)…
    assert row["error_code"] is None
    # …⭐ a celý text je i tak k dohledání v `detail`.
    assert "ReadPublisherLatestGlucoseValues" in row["detail"]["message"]
    assert "500 Internal Server Error" in row["detail"]["message"]


def test_a_empty_kind_is_still_rejected_not_bucketed():
    """⚠️ Prázdný druh chyby ⛔ NESMÍ spadnout do kbelíku — to by z „nepoužitelná
    položka" udělalo tichý řádek. Rozhodnutí zůstává na volajícím."""
    assert normalize_error_kind("") is None
    assert normalize_error_kind(None) is None
    assert AppErrorService(_FakeDb()).build_row(_item(error_kind="   "), user_id=1) is None
    assert tel.collector.capture(source="server_log", severity="error", error_kind="") is False


# ═══════════════════════════════════════════════════════════════════════════
# B — DVA RŮZNÉ PAYLOADY TÉHOŽ DRUHU → JEDNA SKUPINA
# ═══════════════════════════════════════════════════════════════════════════

def test_b_two_different_payloads_aggregate_into_one_group():
    """⭐⭐ TOHLE JE CELÝ SMYSL OPRAVY.

    Před ní měl každý payload vlastní `error_kind` ⇒ vlastní `fingerprint`
    ⇒ v agregaci jeden řádek s počtem 1. Třináct takových řádků vypadá jako
    třináct různých problémů a utopí v sobě jediný `_TypeError`.
    """
    _capture_log("error", {"event": PAYLOAD_A}, logger_name="pydexcom")
    _capture_log("error", {"event": PAYLOAD_B}, logger_name="pydexcom")

    rows = _rows()
    assert len(rows) == 1
    assert rows[0]["error_kind"] == "unstructured_log.pydexcom"
    assert rows[0]["occurrence_count"] == 2
    assert len({row["fingerprint"] for row in rows}) == 1


def test_b_the_needle_stays_findable_next_to_the_haystack():
    """Rekonstrukce 10. 9.: hromada dexcomího hluku + JEDEN `_TypeError`.

    ⭐ Po opravě je hluk JEDEN řádek a jehla je pořád vlastní řádek — tedy
    2 skupiny místo 41.
    """
    for i in range(40):
        _capture_log("error", {"event": PAYLOAD_A.replace("1757612345678", str(1757612345678 + i))})
    _capture_log("error", {"event": "quickadd.failed", "error_type": "_TypeError"},
                 logger_name="routers.meal_events")

    rows = _rows()
    assert len(rows) == 2
    by_kind = {row["error_kind"]: row for row in rows}
    assert set(by_kind) == {"unstructured_log.pydexcom", "_TypeError"}
    assert by_kind["unstructured_log.pydexcom"]["occurrence_count"] == 40
    assert by_kind["_TypeError"]["occurrence_count"] == 1


# ═══════════════════════════════════════════════════════════════════════════
# C — NORMÁLNÍ DRUHY CHYB: ⛔ BEZE ZMĚNY
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("kind", [
    "_TypeError",                    # Dart (mobil, 1.3.1+6 — jehla z 10. 9.)
    "json.decoder.JSONDecodeError",  # pydexcom
    "AttributeError",
    "DioException.badResponse.409",
    "dexcom.fetch_failed",
    "llu_relogin_failed",
    "504",                           # holý číselný kód smí zůstat kódem
])
def test_c_ordinary_kinds_pass_through_untouched(kind):
    """⛔ Drtivá většina provozu se NESMÍ hnout — ani o znak, ani v otisku."""
    assert normalize_error_kind(kind, fallback="unstructured_log.x") == kind


def test_c_server_and_mobile_rows_keep_their_kind():
    _capture_log("error", {"event": "dexcom.fetch_failed", "error_class": "json.decoder.JSONDecodeError"},
                 logger_name="services.dexcom_share_service")
    row = _rows()[0]
    assert row["error_kind"] == "json.decoder.JSONDecodeError"
    assert row["error_code"] == "dexcom.fetch_failed"

    mobile = AppErrorService(_FakeDb()).build_row(
        _item(error_kind="_TypeError", error_code="type_error"), user_id=1
    )
    assert mobile["error_kind"] == "_TypeError"
    assert mobile["error_code"] == "type_error"


def test_c_formatted_exception_still_collapses_to_the_class():
    assert normalize_error_kind("AttributeError: 'NoneType' object has no attribute 'x'") == "AttributeError"
    assert normalize_error_kind("Exception: něco se nepovedlo") == "Exception"


# ═══════════════════════════════════════════════════════════════════════════
# D — JMENOVITÝ FILTR (passlib × bcrypt)
# ═══════════════════════════════════════════════════════════════════════════

def test_d_the_bcrypt_noise_is_not_collected():
    """33× za 4 dny při každém startu — a hashování hesel přitom funguje."""
    _capture_log(
        "warning",
        {"event": BCRYPT_MESSAGE, "exception": BCRYPT_TRACE},
        logger_name="passlib.handlers.bcrypt",
    )
    assert tel.collector.pending() == 0


def test_d_the_filter_counts_itself():
    """🔴 Filtr, o kterém není vidět, že funguje, je sám tichá díra.

    ⭐ Dohled musí umět odlišit „jev přestal" od „filtr polyká víc, než měl".
    """
    for _ in range(3):
        _capture_log("warning", {"event": BCRYPT_MESSAGE, "exception": BCRYPT_TRACE},
                     logger_name="passlib.handlers.bcrypt")
    status = tel.collector.status()
    assert status["noise_filtered"] == 3
    assert status["noise_filter_rules"] == {"passlib_bcrypt_version": 3}
    assert tel.pipeline_status()["noise_filtered"] == 3


def test_d_filter_never_swallows_another_attributeerror():
    """🔴🔴 NEJDŮLEŽITĚJŠÍ TEST CELÉHO BALÍKU.

    Filtr je vázaný na KONKRÉTNÍ logger A ZÁROVEŇ konkrétní text. ⛔ Nikdy
    „všechny AttributeError". Tady je skutečná chyba téhož druhu odjinud —
    ⭐ musí projít a mít vlastní řádek.
    """
    _capture_log(
        "error",
        {"event": "report.section_degraded", "section": "nutrition",
         "error_class": "AttributeError"},
        logger_name="routers.export_report",
    )
    rows = _rows()
    assert len(rows) == 1
    assert rows[0]["error_kind"] == "AttributeError"
    assert rows[0]["error_code"] == "report.section_degraded"
    assert tel.collector.status()["noise_filtered"] == 0


def test_d_filter_is_bound_to_the_logger_and_to_the_message():
    """Čtyři sousedé filtru, které ⛔ NESMÍ chytit."""
    cases = [
        # táž zpráva, JINÝ logger (kdyby ji někdo zalogoval u nás)
        ("services.auth", BCRYPT_MESSAGE),
        # TÝŽ logger, jiná zpráva — skutečný problém passlibu
        ("passlib.handlers.bcrypt", "password hash verification failed"),
        # TÝŽ logger, jiná „trapped" hláška (pybcrypt, ne bcrypt)
        ("passlib.handlers.bcrypt", "(trapped) error reading pybcrypt version"),
        # podřízený logger — shoda je na PŘESNÉ jméno, ne na prefix
        ("passlib.handlers.bcrypt.extra", BCRYPT_MESSAGE),
    ]
    for logger_name, message in cases:
        tel.collector.reset()
        _capture_log("warning", {"event": message, "exception": BCRYPT_TRACE},
                     logger_name=logger_name)
        assert tel.collector.pending() == 1, f"filtr spolkl {logger_name} / {message!r}"
        assert tel.collector.status()["noise_filtered"] == 0


def test_d_every_rule_is_named_and_specific():
    """⛔ Gate na budoucí přírůstky: pravidlo ⛔ nesmí být obecné.

    ⭐ Musí mít id, PŘESNÉ jméno loggeru a dost dlouhý úsek zprávy, aby
    nemohlo zabrat na něco jiného. (Zdůvodnění patří do komentáře nad
    seznamem — to test uhlídat neumí, ale review ano.)
    """
    ids = set()
    for rule in tel._NOISE_FILTER_RULES:
        rule_id, logger_name, prefix = rule
        assert rule_id and rule_id not in ids
        ids.add(rule_id)
        assert logger_name and " " not in logger_name
        assert len(prefix) >= 10, f"příliš obecný filtr: {prefix!r}"


# ═══════════════════════════════════════════════════════════════════════════
# E — REDAKCE PHI A MEZE SLOUPCŮ
# ═══════════════════════════════════════════════════════════════════════════

PHI_NEEDLES = [
    "3.2",                       # glykémie mmol/L
    "4,5",                       # dávka inzulínu
    "Rizoto s kuřetem",          # název jídla
    "pacient-a@example.test",
    "ABC123456789",              # sériové číslo pera
]


def test_e_payload_with_phi_still_leaks_nothing():
    """⛔ Nová cesta (payload → `detail`) NESMÍ obejít redakci."""
    _capture_log(
        "error",
        {"event": (
            "{'glucose': 3.2, 'meal': 'Rizoto s kuřetem', 'dose': '4,5', "
            "'email': 'pacient-a@example.test', 'pen_serial': 'ABC123456789'}"
        )},
        logger_name="pydexcom",
    )
    row = _rows()[0]
    assert row["error_kind"] == "unstructured_log.pydexcom"
    scanned = {
        k: v for k, v in row.items()
        if k not in ("occurred_at", "fingerprint", "idempotency_key")
    }
    blob = re.sub(r"sn#[0-9a-f]+", "sn#<hash>",
                  json.dumps(scanned, default=str, ensure_ascii=False))
    for needle in PHI_NEEDLES:
        assert needle not in blob, f"PHI uniklo do řádku: {needle!r}"


def test_e_clinical_words_never_become_the_group_key():
    """⚠️ I samotné SLOVO je informace o pacientovi (proto `redact_log_context`
    nevrací ani názvy zahozených klíčů). ⭐ Slovní otisk se na něm zastaví."""
    assert normalize_error_kind("glykemie 3.2 mimo rozsah", fallback="unstructured_log.x") == "unstructured_log.x"
    assert normalize_error_kind("bolus nelze uložit", fallback="unstructured_log.x") == "unstructured_log.x"


def test_e_keys_fit_into_their_columns():
    """`error_kind` je String(80), `error_code` String(60) — ⛔ přetečení by
    znamenalo tvrdou chybu zápisu, tedy ztrátu CELÉ dávky chyb."""
    monster = "A" * 500 + " " + "b" * 500
    _capture_log("error", {"event": monster, "error_class": monster},
                 logger_name="x" * 200)
    row = _rows()[0]
    assert len(row["error_kind"]) <= 80
    assert row["error_code"] is None or len(row["error_code"]) <= 60
    assert len(row["screen"]) <= 60

    mobile = AppErrorService(_FakeDb()).build_row(
        _item(error_kind=monster[:200], error_code="c" * 60), user_id=1
    )
    assert len(mobile["error_kind"]) <= 80
    assert len(mobile["error_code"]) <= 60
