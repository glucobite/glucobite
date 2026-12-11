"""Balík P3b (28. 9. 2026) — anglický report pro lékaře.

⭐ Testy označené ⭐ „DNES SPADNE → PO OPRAVĚ PROJDE" (METODIKA, DK7) — ověřeno
puštěním proti kódu před P3b: 17/21 spadlo (záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/PA-P3b.md``). Zbylé 4 jsou
stráže (parita klíčů, placeholdery, cs fast-path, rychlost — ta padá až se
starým algoritmem a novým katalogem).

Jak vzniká EN report (P-05): šablona ``routers/report_html.py`` píše česky,
``utils.i18n.localize_report_html`` pro ne-cs jazyk nahradí známé české
fragmenty (``locales/cs.py`` ``REPORT_TEXTS``) anglickými (``locales/en.py``).
Česká cesta je fast-path — výstup se ⛔ nemění ani o bajt.

Co se hlídá:
* parita klíčů cs ⇔ en (``MESSAGES`` i ``REPORT_TEXTS``), žádné ``TODO EN``,
  žádná česká diakritika ani typická česká slova v anglických hodnotách,
  shodné placeholdery ``{x}`` a shodný počet uvozovek / ``<`` ``>`` (fragmenty
  se nahrazují i uvnitř JS řetězců a atributů);
* žádné „dvojité nahrazení" (český zdroj uvnitř anglického překladu);
* sémantika náhrady (hranice slova, číslo těsně před fragmentem, „{n} z {m}");
* EN render reportu (bez DB i s DB) neobsahuje české věty;
* rychlost: katalog má ~2 000 fragmentů — EN lokalizace velkého reportu
  nesmí trvat sekundy (dřívější ``re.sub`` s lookbehindem ~10 s).

⛔ Report popisuje data — P3b nemění žádný výpočet, dávku ani alarm.
"""
from __future__ import annotations

import html as _html
import math
import random
import re
import string
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from utils import i18n
from utils.i18n import localize_report_html

UTC = timezone.utc
_BACKEND = Path(__file__).resolve().parents[1]
_CZ_DIACRITICS = re.compile(r"[áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]")
#: Typická česká slova (i bez diakritiky, šablona píše ASCII češtinou).
#: ⚠️ Jen slova, která v angličtině nejsou (⛔ „data", „den" apod.).
_CZ_MARKERS = re.compile(
    r"\b(probrat|lekarem|lékařem|nedostatek|glykemie|glykemii|hypoglykemie|"
    r"hypoglykemii|obdobi|období|jidel|jidla|jidlo|davky|davka|davek|mereni|"
    r"pacient|pacienta|nocni|ranni|vecerni|odpoledni|cilem|neni|jsou|pouze|"
    r"potreba|zaznamu|senzoru|prumer|prumerna|zadne|zadna|nelze|dni|dnu|"
    r"hodnoceno|nehodnoceno|sacharidu|inzulinu|korekce|lecby|lecba)\b"
    # ⭐ R-2 / R-1.4 (3. 11. 2026, KONTROLA-R-1 §5): holá česká slova bez
    # diakritiky, která dřív prošla (R1-a „14 noci“ v EN); ⛔ ne zástupný
    # symbol formátu `{noc}` v katalogu.
    r"|(?<![{\w])(?:noci|noc)(?![}\w])"
    # Holá předložka „z“ („4 z 20“) — ⛔ ne „z-score“ / „Hz“ (bez písmene,
    # číslice / pomlčky těsně kolem).
    r"|(?<![\w-])z(?![\w-])",
    re.IGNORECASE,
)


def _visible_text(markup: str) -> str:
    """Viditelný text + texty v JS řetězcích (popisky grafů) bez kódu."""
    body = re.sub(r"<style\b.*?</style>", " ", markup, flags=re.S)
    scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", body, flags=re.S)
    body = re.sub(r"<script\b.*?</script>", " ", body, flags=re.S)
    titles = re.findall(r'\btitle="([^"]*)"', body)
    text = re.sub(r"<[^>]+>", " ", body)
    js_labels = []
    for code in scripts:
        # jen řetězce, které vypadají jako lidský text (mezera, žádný kód)
        for m in re.finditer(r"'([^'\\\n]{3,})'", code):
            s = m.group(1)
            if " " in s and not re.search(r"[{};=]|\w\(", s):
                js_labels.append(s)
    return _html.unescape(" ".join([text, *titles, *js_labels]))


def _czech_hits(markup: str) -> list[str]:
    text = _visible_text(markup)
    hits = sorted({m.group(0) for m in _CZ_MARKERS.finditer(text)})
    hits += sorted(set(_CZ_DIACRITICS.findall(text)))
    return hits


def _render(locale: str, *, tir: float = 70.0, tbr1: float = 3.0) -> str:
    """Plný render ``_build_html`` bez DB (vzor test_report_v10_2026_09_27)."""
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=max(0.0, 100 - tir - tbr1),
            below_target_percent=tbr1, total_readings=4000, avg_glucose=8.5,
            sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": tir},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


# ═════════════════════════════════════════════════════════════════════════════
# (1) Katalog cs ⇔ en
# ═════════════════════════════════════════════════════════════════════════════

def test_parita_klicu_cs_en():
    assert set(cs.MESSAGES) == set(en.MESSAGES)
    assert set(cs.REPORT_TEXTS) == set(en.REPORT_TEXTS)


def test_en_katalog_nema_todo():
    """⭐ Dnes spadne: P4 nechal v ``en.py`` 7× ``# TODO EN`` s českým textem."""
    src = (_BACKEND / "locales" / "en.py").read_text(encoding="utf-8")
    assert "TODO EN" not in src
    assert [k for k, v in en.REPORT_TEXTS.items() if "TODO" in v] == []


def test_en_hodnoty_bez_cestiny():
    """⭐ Dnes spadne: ``report.pattern.*`` a ``report.v10.*`` byly v en česky."""
    bad = {k: v for k, v in {**en.MESSAGES, **en.REPORT_TEXTS}.items()
           if _CZ_DIACRITICS.search(v) or _CZ_MARKERS.search(_html.unescape(v))}
    assert bad == {}


def test_en_neni_jen_zkopirovana_cestina():
    """Anglická hodnota se smí rovnat české jen u mezinárodních výrazů."""
    same = sorted(k for k in cs.REPORT_TEXTS
                  if cs.REPORT_TEXTS[k] == en.REPORT_TEXTS[k])
    assert same == ["report.bolus_timing", "report.data_label",
                    "report.disclaimer.label", "report.table.status",
                    "report.title", "report.trend"]


def _placeholders(s: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(s) if f is not None}


def test_placeholdery_shodne():
    for key in cs.MESSAGES:
        assert _placeholders(cs.MESSAGES[key]) == _placeholders(en.MESSAGES[key]), key
    for key in cs.REPORT_TEXTS:
        a, b = cs.REPORT_TEXTS[key], en.REPORT_TEXTS[key]
        assert set(re.findall(r"\{[^{}]*\}", a)) == set(re.findall(r"\{[^{}]*\}", b)), key


def test_uvozovky_a_tagy_shodne():
    """Fragment se nahrazuje i uvnitř JS řetězce / atributu — jiný počet
    uvozovek nebo ``<``/``>`` by rozbil skript nebo HTML."""
    for key in cs.REPORT_TEXTS:
        a, b = cs.REPORT_TEXTS[key], en.REPORT_TEXTS[key]
        for ch in "'\"<>`":
            assert a.count(ch) == b.count(ch), (key, ch)
        assert "\\" not in b, key


def test_zadne_dvojite_nahrazeni():
    """Český zdroj nesmí být uvnitř anglického překladu jiného fragmentu —
    jinak by se přepsal podruhé (pořadí nahrazování je od nejdelšího)."""
    pairs = [(cs.REPORT_TEXTS[k], en.REPORT_TEXTS[k]) for k in cs.REPORT_TEXTS
             if cs.REPORT_TEXTS[k] != en.REPORT_TEXTS[k]]
    targets = [b for _, b in pairs]
    bad = []
    for old, _ in pairs:
        single = not any(ch.isspace() for ch in old)
        for tgt in targets:
            out = i18n._replace_fragment(
                tgt, old, "\x00", guard_start=old[0].isalnum(),
                guard_end=old[-1].isalnum(), letters_only=not single)
            if "\x00" in out:
                bad.append((old, tgt))
    assert bad == []


def test_osirele_klice_v3_3_smazany():
    """PREDAT V3-3: klíče textů, které report už nevypisuje (burnout,
    „kompenzovatelné" jídlo), pryč z obou katalogů."""
    for key in ("report.sections.adherence", "report.burnout_risk",
                "report.meal_best", "report.meal_worst"):
        assert key not in cs.REPORT_TEXTS and key not in en.REPORT_TEXTS


# ═════════════════════════════════════════════════════════════════════════════
# (2) Sémantika náhrady
# ═════════════════════════════════════════════════════════════════════════════

def test_kratky_fragment_neprepise_vnitrek_slova():
    out = i18n._replace_fragment("poslednich 5 dni", "dni", "days",
                                 guard_start=True, guard_end=True)
    assert out == "poslednich 5 days"


def test_viceslovny_fragment_hned_za_cislem():
    """⭐ Dnes spadne: „{n}x pod 3,0 mmol/L…" navazuje na číslo bez mezery —
    s hranicí ``\\w`` se nenašlo a EN report zůstal česky."""
    src = ("<strong>Závažné hypoglykemie:</strong> 19x pod 3,0 mmol/L. Bezpečnostní "
           "priorita — dávkování a načasování inzulinu probrat s lékařem.")
    assert localize_report_html(src, "en") == (
        "<strong>Severe hypoglycaemia:</strong> 19x below 3.0 mmol/L. Safety "
        "priority — discuss insulin dosing and timing with the clinician.")


def test_viceslovny_fragment_neprepise_zacatek_delsiho_slova():
    out = i18n._replace_fragment("bez hypoglykemie; bez hypo 5", "bez hypo", "no hypo",
                                 guard_start=True, guard_end=True, letters_only=True)
    assert out == "bez hypoglykemie; no hypo 5"


def test_cislo_z_cislo():
    """⭐ Dnes spadne: „4 z 20 příhod", „<b>0</b> z 30" zůstávalo česky."""
    assert localize_report_html("(4 z 20 x)", "en") == "(4 of 20 x)"
    assert localize_report_html("<b>0</b> z 30 |", "en") == "<b>0</b> of 30 |"
    assert localize_report_html("4 z 20", "cs") == "4 z 20"


def test_nahrada_je_doslovna():
    assert i18n._replace_fragment("a X b", "X", r"\1", guard_start=True,
                                  guard_end=True) == r"a \1 b"


def test_cesky_render_fast_path():
    markup = _render("cs")
    assert localize_report_html(markup, "cs") is markup


# ═════════════════════════════════════════════════════════════════════════════
# (3) EN render bez češtiny
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("tir,tbr1", [(70.0, 3.0), (45.0, 9.0), (92.0, 0.5)])
def test_en_render_bez_ceskych_vet(tir, tbr1):
    """⭐ Dnes spadne: minimální EN report měl ~130 českých textových uzlů
    (nadpisy sekcí, vysvětlivky, „probrat s lékařem" …)."""
    markup = _render("en", tir=tir, tbr1=tbr1)
    assert '<html lang="en"' in markup
    assert _czech_hits(markup) == []


def test_en_render_popisky_dnu_anglicky():
    assert translator_days("en") == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert translator_days("cs") == ["Po", "Út", "St", "Čt", "Pá", "So", "Ne"]


def translator_days(loc: str) -> list[str]:
    return i18n.translator(loc)("report.weekdays_short").split(",")


def test_popisy_vzorcu_heatmapy_cs_beze_zmeny():
    """cs text popisu vzorce je 1:1 dřívější f-string (fast-path zachován) —
    ⭐ RUN5-NAL-4 (3. 11. 2026): jen desetinná ČÁRKA místo tečky (koordinátor
    run6; čísla a zaokrouhlení beze změny)."""
    tr = i18n.translator("cs")
    assert (tr("report.hm_pattern.hypo_cluster", days="Po, Út", hours="3", avg=3.456)
            == "Hypo cluster: Po, Út v 3h (průměr 3,5 mmol/L)")
    assert (tr("report.hm_pattern.out_of_range", hours="5", avg=12.0,
               direction=tr("report.hm_pattern.dir_high"))
            == "Stabilně mimo cíl: 5h (průměr 12,0 mmol/L, vysoká)")
    assert (tr("report.hm_pattern.most_stable", hours="2-3", sd=0.456)
            == "Nejstabilnější glykemie: 2-3h (průměrná SD 0,46 mmol/L)")


def test_en_lokalizace_je_rychla():
    """⭐ Dnes spadne (s katalogem P3b): ``re.sub`` s lookbehindem ×2 000
    fragmentů nad ~0,5 MB reportem trval ~10 s na render."""
    markup = _render("cs") * 6
    t0 = time.perf_counter()
    localize_report_html(markup, "en")
    assert time.perf_counter() - t0 < 4.0


# ═════════════════════════════════════════════════════════════════════════════
# (4) EN report z DB (celá cesta: data v jazyce reportu + render)
# ═════════════════════════════════════════════════════════════════════════════

async def _seed(db, uid: int, days: int) -> None:
    from models.glucose_reading import GlucoseReading
    from models.insulin_dose import InsulinDose
    from models.meal_event import MealEvent

    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start = now - timedelta(days=days + 5)
    rng = random.Random(7)
    rows, t = [], start
    while t <= now:
        hour = t.hour + t.minute / 60
        base = 7.5 + 2.5 * math.sin((hour - 6) / 24 * 2 * math.pi)
        if t.day % 3 == 0 and 2 <= hour < 3:
            base = 3.0
        if t.day % 4 == 0 and 13 <= hour < 16:
            base = 14.5
        rows.append(GlucoseReading(
            user_id=uid, value=round(max(2.2, min(22.0, base + rng.gauss(0, 1.0))), 1),
            timestamp=t, source="dexcom", idempotency_key=str(uuid.uuid4()),
            is_calibration=False, is_deleted=False))
        t += timedelta(minutes=5)
    db.add_all(rows)
    d = start
    while d <= now:
        for h, name in ((7, "Ovesna kase"), (12, "Kureci s ryzi"), (18, "Pizza")):
            ts = d.replace(hour=h, minute=rng.randint(0, 59))
            db.add(MealEvent(user_id=uid, meal_name_snapshot=name,
                             idempotency_key=str(uuid.uuid4()), timestamp=ts,
                             portion_value=1.0, portion_unit="porce", source="mobile",
                             estimated_carbs=float(rng.randint(20, 80))))
            db.add(InsulinDose(user_id=uid, amount=float(rng.randint(3, 10)),
                               insulin_type="rapid", insulin_name="NovoRapid",
                               timestamp=ts - timedelta(minutes=rng.randint(-10, 20)),
                               source="nfc", idempotency_key=str(uuid.uuid4())))
        db.add(InsulinDose(user_id=uid, amount=18.0, insulin_type="long",
                           insulin_name="Tresiba", timestamp=d.replace(hour=22, minute=0),
                           source="manual", idempotency_key=str(uuid.uuid4())))
        d += timedelta(days=1)
    await db.flush()


@pytest.mark.db
async def test_en_report_z_db_bez_ceskych_vet(db, test_user):
    """⭐ Dnes spadne: EN report z reálných dat měl ~380 českých uzlů
    (vzorce „… probrat s lékařem", heatmapa „Po, Ut v 3h", tabulky, legendy)."""
    from models.report_token import ReportToken

    await _seed(db, test_user.id, 21)
    rt = ReportToken(user_id=test_user.id, period_days=21, token="x" * 32,
                     expires_at=datetime.now(UTC) + timedelta(days=1))
    markup = await rh._build_report_artifact(rt, "en", db)
    assert _czech_hits(markup) == []
    # data reportu v jazyce reportu (P3b: zkratky dnů a popisy vzorců heatmapy)
    assert '"day_name": "Po"' not in markup
    assert re.search(r'"day_name": "(Mon|Tue|Wed|Thu|Fri|Sat|Sun)"', markup)
