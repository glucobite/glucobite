"""Pizza efekt: RUČNÍ ZADÁNÍ vs. MĚŘENÍ (2026-08-07).

PROČ TENHLE MODUL EXISTUJE
--------------------------
Uživatel může mít pizzu rozepsanou do pěti katalogových položek podle pizzerie, takže
automatická detekce (≥3 vyhodnocené protokoly na JEDNO ``meal_id``) na žádné
z nich nedosáhne a appka mlčí — přestože uživatel dávno ví, že „po hodině je
nutné kompenzovat znovu". Nově to smí zadat ručně.

Tenhle soubor hlídá čtyři věci, a ta poslední je nejdůležitější:

  1. ruční zadání funguje **od prvního jídla** (bez jediného protokolu),
  2. když data dorostou a **souhlasí**, appka to potvrdí,
  3. když se **rozejdou**, appka to OZNÁMÍ a uživatelovu hodnotu NEPŘEPÍŠE,
  4. ⛔ **ruční zadání NEZMĚNÍ VÝŠI doporučené dávky** — ani o desetinu.

Bod 4 je pojistka celého návrhu. Bolus kalkulačka je klinické jádro
projektu; ručně zadaný příznak smí spustit PŘIPOMÍNKU, ne přepočítat
jednotky. Test to neověřuje čtením kódu, ale **porovnáním výsledku** stejného
výpočtu se zadáním a bez něj (viz sekce D).

JAK SPOUŠTĚT
------------
    cd backend && python -m pytest tests/test_delayed_absorption_2026_08.py -q

Nevyžaduje PostgreSQL — sekce A–C jsou čistě funkční, sekce D používá FakeDb
z golden sady bolus kalkulačky.
"""
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from services import delayed_absorption as da
from tests.test_bolus_golden import (
    FakeDb,
    bez_vypocteneho_isf,  # noqa: F401 — V2c-B/K5-2: autouse, vypočtený ISF mimo FakeDb
    FakeResult,
    _fresh_cgm_ts,
    _profile_row,
    _proto,
    _server_iob,
)


# ── override: golden harness nepotřebuje PostgreSQL ─────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul reálnou DB nepotřebuje."""
    yield


# ── stavební kameny ─────────────────────────────────────────────────────────

def _measured(
    *, detected=False, delay=None, protocols=0, with_second_dose=0,
    avg_second_dose=None, reason=None,
):
    """Výstup ``_detect_from_protocols`` v tom tvaru, jaký reálně vrací."""
    return {
        "detected": detected,
        "reason": reason or ("pattern_detected" if detected else
                             ("no_pattern" if protocols >= 3 else "insufficient_data")),
        "frequency": f"{with_second_dose}/{protocols}",
        "avg_second_rise_time_min": (delay + 15) if delay is not None else None,
        "avg_second_rise_magnitude": 2.1 if detected else None,
        "avg_second_dose": avg_second_dose,
        "avg_second_delay_min": delay,
        "suggested_notification_delay_min": delay,
        "protocols_with_second_dose": with_second_dose,
        "protocols_successful_with_second": with_second_dose,
        "protocol_count": protocols,
        # 2026-09-02: pruhlednostni pole k druhe davce. Tenhle modul je
        # neoveruje (na to je tests/test_second_dose_portion_2026_09.py), ale
        # tvar musi sedet — docstring `_measured` slibuje „jak to realne vraci".
        "avg_second_dose_per_portion": None,
        "second_dose_basis": (
            "unscaled_no_portion_context" if avg_second_dose is not None else None
        ),
        "second_dose_portion_multiplier": None,
        "second_dose_measured_portion_range": None,
        "second_dose_sample_count": with_second_dose,
    }


def _declared(has=True, delay=60, source=da.SOURCE_DECLARED, reviewed=None):
    return da.DeclaredSecondRise(
        has_second_rise=has,
        delay_min=delay,
        source=source,
        reviewed_delay_min=reviewed,
    )


# ═══════════════════════════════════════════════════════════════════════════
# A. RUČNÍ ZADÁNÍ FUNGUJE OD PRVNÍHO JÍDLA
#    (kvůli tomuhle celá věc vznikla — dřív appka mlčela navždy)
# ═══════════════════════════════════════════════════════════════════════════

def test_declaration_works_with_zero_protocols():
    """Nula protokolů, uživatel řekl „po hodině" → appka funguje HNED.

    Přesně situace „Pizza - Pizzeti": jedno jídlo v historii, detekce nemá
    z čeho počítat. Uživatelovo vědění je v tu chvíli jediný podklad, který
    existuje — a je lepší než žádný.
    """
    v = da.reconcile(measured=_measured(protocols=0), declared=_declared(delay=60))

    assert v["detected"] is True                          # appka NEmlčí
    assert v["suggested_notification_delay_min"] == 60    # a ví KDY
    assert v["source"] == da.SOURCE_DECLARED
    assert v["status"] == da.STATUS_DECLARED_ONLY
    assert v["needs_user_decision"] is False              # není o čem rozhodovat


def test_declaration_never_invents_second_dose_units():
    """⛔ Ruční zadání NESMÍ vyrobit počet jednotek druhé dávky.

    Deklarace nese jen ČAS. Když měření jednotky nezná, zůstávají prázdné —
    připomínka pak vyjde ve tvaru „zkontrolujte se", ne „píchněte si X U".
    """
    v = da.reconcile(measured=_measured(protocols=1), declared=_declared())

    assert v["avg_second_dose"] is None
    assert v["second_dose_source"] is None
    assert v["measured"]["avg_second_dose"] is None


def test_measured_units_survive_declaration():
    """Když jednotky NAMĚŘENÉ jsou, deklarace je nezahodí (jen upřesní čas)."""
    v = da.reconcile(
        measured=_measured(detected=True, delay=55, protocols=4,
                           with_second_dose=3, avg_second_dose=2.0),
        declared=_declared(delay=60),
    )
    assert v["avg_second_dose"] == 2.0
    assert v["second_dose_source"] == da.SOURCE_DETECTED


def test_declared_no_second_rise_silences_reminder_but_keeps_measurement():
    """„Tohle jídlo ho NEMÁ" je informace, ne prázdno — a smí umlčet připomínku.

    Naměřený nález se přitom NEZAHAZUJE: zůstává v `measured` a rozpor se
    ohlásí. Umlčuje se PŘIPOMÍNKA, ne data.
    """
    v = da.reconcile(
        measured=_measured(detected=True, delay=70, protocols=4,
                           with_second_dose=3, avg_second_dose=2.0),
        declared=_declared(has=False, delay=None),
    )
    assert v["detected"] is False                       # připomínka nepřijde
    assert v["measured"]["detected"] is True            # ale měření je vidět
    assert v["status"] == da.STATUS_CONFLICT_PRESENCE
    assert v["needs_user_decision"] is True


def test_no_declaration_behaves_exactly_as_before():
    """Bez deklarace se nic nemění — regrese na dosavadní chování."""
    m = _measured(detected=True, delay=45, protocols=5, with_second_dose=4,
                  avg_second_dose=1.5)
    v = da.reconcile(measured=m, declared=None)

    assert v["detected"] == m["detected"]
    assert v["suggested_notification_delay_min"] == m["suggested_notification_delay_min"]
    assert v["avg_second_dose"] == m["avg_second_dose"]
    assert v["frequency"] == m["frequency"]
    assert v["source"] == da.SOURCE_DETECTED
    assert v["status"] == da.STATUS_DETECTED_ONLY
    assert v["declared"] is None


def test_empty_measurement_dict_is_tolerated():
    """Volající si detekci mockují na `{"detected": False}` — nesmí to spadnout."""
    v = da.reconcile(measured={"detected": False}, declared=None)
    assert v["detected"] is False
    assert v["status"] == da.STATUS_UNKNOWN
    assert v["transparency"]["protocol_count"] == 0


# ═══════════════════════════════════════════════════════════════════════════
# B. „BAVENÍ SE" — SHODA
# ═══════════════════════════════════════════════════════════════════════════

def test_agreement_when_measurement_confirms_the_user():
    """Uživatel řekl 60, appka naměřila 62 → SHODA, ne rozpor.

    Člověk mluví v kulatých číslech („po hodině" = 45–75 min). Kdyby byla
    tolerance užší, hlásila by appka rozpor při každé shodě a uživatel by si
    varování přestal všímat.
    """
    v = da.reconcile(
        measured=_measured(detected=True, delay=62, protocols=4,
                           with_second_dose=3, avg_second_dose=2.0),
        declared=_declared(delay=60),
    )
    assert v["status"] == da.STATUS_AGREEMENT
    assert v["source"] == da.SOURCE_BOTH
    assert v["needs_user_decision"] is False
    # Obě čísla zůstávají čitelná — UI má co ukázat („měřím ~62 min").
    assert v["declared"]["delay_min"] == 60
    assert v["measured"]["delay_min"] == 62


def test_agreement_boundary_is_inclusive():
    """Přesně na hranici tolerance je to ještě SHODA (a o minutu dál už ne)."""
    tol = da.AGREEMENT_TOLERANCE_MIN
    on_edge = da.reconcile(
        measured=_measured(detected=True, delay=60 + tol, protocols=4,
                           with_second_dose=3),
        declared=_declared(delay=60),
    )
    over = da.reconcile(
        measured=_measured(detected=True, delay=60 + tol + 1, protocols=4,
                           with_second_dose=3),
        declared=_declared(delay=60),
    )
    assert on_edge["status"] == da.STATUS_AGREEMENT
    assert over["status"] == da.STATUS_CONFLICT_TIMING


def test_measurement_without_verdict_is_not_a_conflict():
    """Málo dat ≠ „nemá to".

    `detected=False` při jednom protokolu znamená „nevím", ne „ne". Kdyby se
    z toho dělal rozpor, appka by uživatele obviňovala z omylu pokaždé, když
    ještě nic nenaměřila — a přesně tahle záměna je důvod, proč mlčela.
    """
    v = da.reconcile(measured=_measured(protocols=2), declared=_declared())
    assert v["status"] == da.STATUS_DECLARED_ONLY
    assert v["needs_user_decision"] is False


# ═══════════════════════════════════════════════════════════════════════════
# C. „BAVENÍ SE" — ROZPOR (oznámit, NEPŘEPSAT)
# ═══════════════════════════════════════════════════════════════════════════

def test_conflict_reports_but_never_overwrites_the_user():
    """Uživatel 60, měření 120 → ohlásit rozpor, ale platit dál to uživatelovo.

    Legitimní jsou obě vysvětlení: mohl se změnit jeho zvyk NEBO pizzerie
    recepturu. Ani jedno server nerozhodne za člověka.
    """
    v = da.reconcile(
        measured=_measured(detected=True, delay=120, protocols=5,
                           with_second_dose=4, avg_second_dose=3.0),
        declared=_declared(delay=60),
    )
    assert v["status"] == da.STATUS_CONFLICT_TIMING
    assert v["needs_user_decision"] is True
    # KLÍČOVÉ: výsledná hodnota je pořád uživatelova.
    assert v["suggested_notification_delay_min"] == 60
    assert v["source"] == da.SOURCE_DECLARED
    # A obě strany sporu jsou vidět, aby bylo o čem rozhodovat.
    assert v["declared"]["delay_min"] == 60
    assert v["measured"]["delay_min"] == 120


def test_acknowledged_conflict_stops_nagging_but_stays_visible():
    """„Viděl jsem to a zůstávám u svého" → appka přestane otravovat.

    Stav se ale NESCHOVÁ: `status` je dál rozpor, jen `needs_user_decision`
    spadne na False. Rozdíl mezi „neotravovat" a „zatajit".
    """
    v = da.reconcile(
        measured=_measured(detected=True, delay=120, protocols=5,
                           with_second_dose=4),
        declared=_declared(delay=60, reviewed=120),
    )
    assert v["status"] == da.STATUS_CONFLICT_TIMING
    assert v["needs_user_decision"] is False
    assert v["suggested_notification_delay_min"] == 60


def test_moving_measurement_asks_again():
    """Když se měření pohne, je to NOVÁ informace → appka se zeptá znovu."""
    v = da.reconcile(
        measured=_measured(detected=True, delay=135, protocols=6,
                           with_second_dose=5),
        declared=_declared(delay=60, reviewed=120),   # odsouhlaseno bylo 120
    )
    assert v["needs_user_decision"] is True


def test_review_key_distinguishes_no_finding_from_delay_zero():
    """Sentinel „appka nic nenašla" se nesmí plést se zpožděním 0 min."""
    assert da.review_key_for(_measured(protocols=5)) == -1
    assert da.review_key_for(
        _measured(detected=True, delay=90, protocols=5, with_second_dose=3)
    ) == 90


# ── PRŮHLEDNOST: proč appka mlčí ────────────────────────────────────────────

def test_transparency_explains_the_silence():
    """„3 vyhodnocené, druhá dávka u 1 ze 3. Potřebuji aspoň 2."

    Přesně data z reálného katalogu („Pizza - pizza house"). Dřív
    existovala, ale nikam se nedostala — uživatel se nedozvěděl, PROČ mu
    appka nic nenabízí.
    """
    v = da.reconcile(
        measured=_measured(protocols=3, with_second_dose=1), declared=None
    )
    t = v["transparency"]
    assert t["protocol_count"] == 3
    assert t["protocols_with_second_dose"] == 1
    assert t["occurrences_needed"] == 2      # ceil(3 × 0,5)
    assert t["protocols_needed"] == 0        # protokolů je dost, vzorec ne
    assert t["reason"] == "no_pattern"


def test_transparency_counts_missing_protocols():
    """Když je málo záznamů, appka řekne KOLIK jich ještě chybí."""
    t = da.reconcile(measured=_measured(protocols=1), declared=None)["transparency"]
    assert t["protocols_needed"] == 2
    assert t["min_protocols"] == da.MIN_PROTOCOLS_FOR_DETECTION
    assert t["reason"] == "insufficient_data"


def test_declared_delay_is_clamped_to_documented_bounds():
    """Meze 20–300 min: pod 20 už nejde o DRUHÝ vzestup, nad 300 to nejde ověřit."""
    assert da.clamp_declared_delay(5) == da.DECLARED_DELAY_MIN_MINUTES
    assert da.clamp_declared_delay(9999) == da.DECLARED_DELAY_MAX_MINUTES
    assert da.clamp_declared_delay(None) is None
    assert da.clamp_declared_delay(60) == 60


def test_stored_source_vocabulary_matches_rescue_carbs():
    """Slovník je vědomě TENTÝŽ jako u `rescue_events.carbs_source`.

    `declared` = od uživatele — v obou doménách stejné slovo pro stejnou věc.
    `both` je závěr POROVNÁNÍ, ne původ řádku, takže do DB nepatří.
    """
    from services import rescue_carbs

    assert da.SOURCE_DECLARED == rescue_carbs.CARBS_SOURCE_DECLARED
    assert da.SOURCE_BOTH not in da.VALID_STORED_SOURCES
    assert da.VALID_STORED_SOURCES == {da.SOURCE_DECLARED, da.SOURCE_DETECTED}


# ═══════════════════════════════════════════════════════════════════════════
# D. ⛔ POJISTKA CELÉHO NÁVRHU: DÁVKA SE RUČNÍM ZADÁNÍM NEMĚNÍ
#
#    Neověřuje se čtením kódu, ale POROVNÁNÍM VÝSLEDKU: stejný vstup, jednou
#    bez deklarace a jednou s ní. Musí vyjít bit po bitu totéž — jinak ruční
#    příznak zasahuje do klinického jádra.
# ═══════════════════════════════════════════════════════════════════════════

def _golden_db():
    """Přesně stejná sada dotazů jako GOLDEN #1 v tests/test_bolus_golden.py."""
    return FakeDb([
        FakeResult(scalar=0),                          # mixed insulin: žádný
        FakeResult(scalars_all=[_proto(6.0)] * 5),     # 5 úspěšných protokolů
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10: žádné bolusy
        FakeResult(scalars_all=[]),                    # historie protokolů
    ])


async def _suggest(monkeypatch, declaration, measured):
    """Spustí `suggest_dose` s daným ručním zadáním a daným MĚŘENÍM.

    Patchuje se až pod `detect_delayed_absorption` — tj. reálné sladění
    (`reconcile`) i reálná kalkulačka běží. Liší se JEDINÁ věc: deklarace.
    Žádný dotaz do DB navíc, takže sada FakeResult zůstává stejná jako
    v golden testu (a `db.remaining == 0` to hlídá).
    """
    async def _fake_detect(db, user_id, meal_id, **kwargs):
        # `**kwargs` od 2026-09-02: `detect_delayed_absorption` nove predava
        # dal kontext porce (prepocet DRUHE davky). Tahle sekce overuje, ze
        # se PRVNI davka nemeni, takze se kontext spolkne.
        return dict(measured)

    async def _fake_declaration(db, user_id, meal_id):
        return declaration

    monkeypatch.setattr(mps, "_detect_from_protocols", _fake_detect)
    monkeypatch.setattr(mps, "_load_second_rise_declaration", _fake_declaration)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))

    db = _golden_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert db.remaining == 0, "deklarace nesmí přidat dotaz do klinické cesty"
    return r, db


async def test_declaration_does_not_change_suggested_dose(monkeypatch):
    """⛔ POJISTKA: ruční zadání pizza efektu NEZMĚNÍ ANI JEDNU hodnotu dávky.

    Bolus kalkulačka je klinické jádro projektu. Ručně
    zadaný příznak smí spustit připomínku — nesmí přepočítat jednotky.
    """
    measured = _measured(protocols=0)   # appka zatím nic nenaměřila

    without, db_without = await _suggest(monkeypatch, da.NO_DECLARATION, measured)
    with_decl, db_with = await _suggest(monkeypatch, _declared(delay=60), measured)

    # Doporučená dávka i celý její rozpad jsou IDENTICKÉ.
    assert with_decl["suggested_dose"] == without["suggested_dose"] == 5.5
    assert with_decl["breakdown"] == without["breakdown"]
    assert with_decl["primary_source"] == without["primary_source"]
    assert with_decl["midi_suggestion"] == without["midi_suggestion"]
    assert with_decl["icr_suggestion"] == without["icr_suggestion"]
    assert with_decl["dose_limited"] == without["dose_limited"]
    assert with_decl["warnings"] == without["warnings"]
    # I uložený (a tedy potvrditelný) návrh nese stejné číslo.
    assert db_with.added[0].suggested_dose == db_without.added[0].suggested_dose == 5.5

    # Změnit se smí JEN připomínka a její popis.
    assert without["delayed_absorption"]["detected"] is False
    assert with_decl["delayed_absorption"]["detected"] is True
    assert with_decl["delayed_absorption"]["suggested_notification_delay_min"] == 60
    # …a jednotky druhé dávky zůstávají prázdné (nemá je odkud vzít).
    assert with_decl["delayed_absorption"]["avg_second_dose"] is None


async def test_declaration_does_not_change_dose_even_when_it_contradicts_data(
        monkeypatch):
    """Ani ROZPOR s naměřenými daty dávkou nehne — jen se ohlásí."""
    measured = _measured(detected=True, delay=120, protocols=5,
                         with_second_dose=4, avg_second_dose=3.0)

    without, _ = await _suggest(monkeypatch, da.NO_DECLARATION, measured)
    with_decl, _ = await _suggest(monkeypatch, _declared(delay=60), measured)

    assert with_decl["suggested_dose"] == without["suggested_dose"] == 5.5
    assert with_decl["breakdown"] == without["breakdown"]

    pizza = with_decl["delayed_absorption"]
    assert pizza["status"] == da.STATUS_CONFLICT_TIMING
    assert pizza["needs_user_decision"] is True
    assert pizza["suggested_notification_delay_min"] == 60   # uživatel platí
    # Naměřené jednotky se nezahazují — jen se dávky netýkají.
    assert pizza["avg_second_dose"] == 3.0


async def test_suggestion_record_carries_the_source(monkeypatch):
    """Auditní záznam musí nést, ČÍM byl pizza příznak podložený.

    Bez toho by report sčítal „appka to naměřila" a „pacient to uvedl"
    do jednoho čísla — pro lékaře dvě různá tvrzení.
    """
    _, db = await _suggest(monkeypatch, _declared(delay=60), _measured(protocols=0))
    saved = db.added[0]
    assert saved.delayed_absorption is True
    assert saved.delayed_absorption_source == da.SOURCE_DECLARED
    assert saved.suggested_second_dose is None       # jednotky jen z měření
    assert saved.suggested_second_delay_min == 60


async def test_suggestion_record_source_is_detected_without_declaration(monkeypatch):
    """Beze změny chování tam, kde uživatel nic nezadal."""
    measured = _measured(detected=True, delay=45, protocols=5,
                         with_second_dose=4, avg_second_dose=1.5)
    _, db = await _suggest(monkeypatch, da.NO_DECLARATION, measured)
    saved = db.added[0]
    assert saved.delayed_absorption is True
    assert saved.delayed_absorption_source == da.SOURCE_DETECTED
    assert saved.suggested_second_dose == 1.5


# ═══════════════════════════════════════════════════════════════════════════
# E. Sladění běží uvnitř `detect_delayed_absorption` (ne až u volajícího)
# ═══════════════════════════════════════════════════════════════════════════

async def test_detect_reconciles_measurement_with_declaration(monkeypatch):
    """`detect_delayed_absorption` je jediný vstupní bod a vrací UŽ SLADĚNO.

    Kdyby sladění dělal každý volající sám, dřív nebo později by na něj jeden
    z nich zapomněl a ruční zadání by se v té cestě tiše ztratilo.
    """
    async def _fake_detect(db, user_id, meal_id, **kwargs):
        return _measured(protocols=1)

    monkeypatch.setattr(mps, "_detect_from_protocols", _fake_detect)
    monkeypatch.setattr(
        mps, "_load_second_rise_declaration",
        lambda db, uid, mid: _async(_declared(delay=90)),
    )

    v = await mps.detect_delayed_absorption(None, 1, 10)
    assert v["detected"] is True
    assert v["suggested_notification_delay_min"] == 90
    assert v["source"] == da.SOURCE_DECLARED


async def test_load_declaration_skips_missing_meal():
    """`meal_id = 0` (položka z databáze potravin / čárový kód) není chyba."""
    db = FakeDb([])   # nesmí se ptát DB vůbec
    decl = await mps._load_second_rise_declaration(db, 1, 0)
    assert decl.is_empty
    assert db.consumed == 0


async def test_load_declaration_reads_the_meal_row():
    """Deklarace se čte z řádku jídla (jeden dotaz, filtrovaný i na uživatele)."""
    row = SimpleNamespace(
        second_rise_declared=True,
        second_rise_delay_min=75,
        second_rise_source=da.SOURCE_DECLARED,
        second_rise_declared_at=None,
        second_rise_reviewed_delay_min=None,
        second_rise_reviewed_at=None,
    )
    db = FakeDb([FakeResult(fetchone=row)])
    decl = await mps._load_second_rise_declaration(db, 1, 10)
    assert decl.has_second_rise is True
    assert decl.delay_min == 75
    assert db.remaining == 0


async def _async(value):
    return value
