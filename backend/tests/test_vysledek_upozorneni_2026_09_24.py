# -*- coding: utf-8 -*-
"""🔴 POJISTKA: měříme, jak dopadla upozornění — ⛔ ale ⛔ NIKDY na úkor alarmu.

## Proč tenhle soubor vznikl (rozhodnutí majitele 24. 9. 2026)

Do dneška se ⛔ nikde neagregovalo, **jak dopadlo** upozornění. Per-notifikační
sloupec ``notification_log.outcome`` sice existoval, ⛔ ale nikdo ho nesčítal
⇒ ⛔ nešlo říct, kolik varování bylo trefných.

⭐⭐ *Alarm, jehož úspěšnost nikdo neměří, se nedá zlepšit — jen vypnout.*

## ⛔⛔ MANTINEL, KTERÝ TENHLE SOUBOR ZAMYKÁ

``docs/BACKLOG.md`` u téhle položky výslovně varuje: *„sahá do smyček
s alarmovou cestou"*. ⇒ Zamykají se tu ČTYŘI věci najednou:

  1. ❔ **„nevíme" ⛔ NENÍ „miss"** — jinak výpadek CGM vyrobí statistiku
     o planých poplaších a někdo podle ní alarmy utlumí.
  2. 🔴 **Selhání zápisu výsledku ⛔ neshodí ani nezdrží alarm** (kotva).
  3. ⭐ **Jeden přepínač** to celé vypne a ⛔ nic se tím nerozbije.
  4. ⚖️ **Bez souhlasu se ⛔ nezapisuje** — ⛔ ale alarm dojde.

⚠️ ⛔ Tenhle soubor ⛔ NEHLÍDÁ klasifikaci samotnou (prahy 3.9 / threshold /
tolerance) — ta se ⛔ neměnila a je popsaná v modulu monitoru.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from tasks import notification_outcome_monitor as nom
from tasks import task_registry as reg

_BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _cisty_registr(monkeypatch):
    """Každý test začíná s prázdným procesním registrem a ZAPNUTÝM přepínačem
    (jednotlivé testy si ho vypnou samy)."""
    from config import settings

    reg.reset_for_tests()
    monkeypatch.setattr(settings, "task_outcome_recording_enabled", True, raising=False)
    yield
    reg.reset_for_tests()


def _soucty(nazev: str = reg.TASK_NOTIFICATION_OUTCOME) -> dict:
    """Součty výsledků jedné smyčky ze ``snapshot()`` (tj. to, co uvidí dohled
    na ``GET /api/health/ops``) — ⛔ ne z vnitřního dictu."""
    t = reg.snapshot()["tasks"][nazev]
    return {
        "hit": t["outcome_hit"],
        "miss": t["outcome_miss"],
        "unknown": t["outcome_unknown"],
        "total": t["outcome_total"],
        "rate": t["outcome_hit_rate_pct"],
    }


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⭐ Trefa ⇒ hit · planý poplach ⇒ miss · ❔ nejasné ⇒ NEVÍME (⛔ ne miss)
# ═══════════════════════════════════════════════════════════════════════════

def test_trefa_se_zapise_jako_hit():
    nom._zapis_vysledek(notif_id=1, outcome=nom.OUTCOME_HIT, souhlas=True)
    assert _soucty()["hit"] == 1
    assert _soucty()["miss"] == 0


def test_plany_poplach_se_zapise_jako_miss():
    nom._zapis_vysledek(notif_id=2, outcome=nom.OUTCOME_MISS, souhlas=True)
    assert _soucty()["miss"] == 1
    assert _soucty()["hit"] == 0


def test_nejasny_pripad_je_nevime_a_NIKDY_ne_miss():
    """🔴 JÁDRO. ``na`` (nelze vyhodnotit — chybí predikce, nezařaditelný typ)
    ⛔ NESMÍ spadnout do ``miss``. ⭐ Planý poplach a *„nevíme"* jsou různé
    odpovědi; slití by z výpadku dat udělalo obvinění alarmu."""
    nom._zapis_vysledek(notif_id=3, outcome=nom.OUTCOME_NA, souhlas=True)
    s = _soucty()
    assert s["unknown"] == 1
    assert s["miss"] == 0, "❔ „nevíme“ se započítalo jako planý poplach"


def test_nevime_neredi_uspesnost():
    """⭐ Jmenovatel úspěšnosti je ``hit + miss`` — ⛔ **bez** ❔ ``unknown``.
    Nevyhodnotitelné případy ⛔ nesmí táhnout úspěšnost dolů; jejich počet je
    vidět zvlášť."""
    nom._zapis_vysledek(notif_id=10, outcome=nom.OUTCOME_HIT, souhlas=True)
    nom._zapis_vysledek(notif_id=11, outcome=nom.OUTCOME_MISS, souhlas=True)
    for i in range(8):
        nom._zapis_vysledek(notif_id=20 + i, outcome=nom.OUTCOME_NA, souhlas=True)
    s = _soucty()
    assert s["rate"] == 50.0, "❔ unknown se vlilo do jmenovatele"
    assert s["total"] == 10


def test_bez_dat_je_uspesnost_NEVIME_a_ne_nula_procent():
    """⭐ Dokud není co počítat, ``outcome_hit_rate_pct`` je ``None``.
    ⛔ Ne 0.0 — *nula procent úspěšnosti je tvrzení; „nevíme" je pravda.*"""
    assert _soucty()["rate"] is None
    assert _soucty()["total"] == 0


def test_neznama_hodnota_spadne_do_nevime_a_ne_do_miss():
    """Obrana proti překlepu/rozšíření slovníku: co registr nezná, je ❔, ⛔ ne
    planý poplach."""
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, "neco_uplne_jineho", key="x")
    s = _soucty()
    assert s["unknown"] == 1 and s["miss"] == 0


# ═══════════════════════════════════════════════════════════════════════════
# 2) 🔴🔴 KOTVA: selhání zápisu ⛔ NESHODÍ ani nezdrží alarm
# ═══════════════════════════════════════════════════════════════════════════

def test_kotva_vybuch_pri_zapisu_vysledku_NESHODI_vyhodnoceni(monkeypatch, caplog):
    """🔴🔴 KOTVA. Kdyby ``record_outcome`` vybuchl, ⛔ NESMÍ to propadnout ven.
    Výjimka se zaloguje a jede se dál — měření je best-effort, ⛔ nikdy ne
    podmínka provozu."""
    def _vybuch(*a, **kw):
        raise RuntimeError("simulovaný výbuch zápisu výsledku")

    monkeypatch.setattr(nom, "record_outcome", _vybuch)

    # ⛔ Žádný pytest.raises — přesně o to jde: ⛔ nic nesmí vyletět.
    vysledek = nom._zapis_vysledek(
        notif_id=42, outcome=nom.OUTCOME_HIT, souhlas=True
    )
    assert vysledek is None, "při selhání se ⛔ nesmí vrátit polovičatý záznam"


def test_kotva_ani_sam_registr_nevyhodi_kdyz_je_uvnitr_rozbito(monkeypatch):
    """🔴 Tatáž kotva o patro níž: i kdyby se rozbil vnitřek registru,
    ``record_outcome`` ⛔ nevyhodí."""
    def _vybuch(*a, **kw):
        raise RuntimeError("rozbitý registr")

    monkeypatch.setattr(reg, "_get_or_create", _vybuch)
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_HIT, key="k1")
    # ⭐ Doběhlo bez výjimky — a snapshot je dál čitelný (dohled nezčerná).
    assert isinstance(reg.snapshot(), dict)


def test_kotva_zapis_vysledku_je_cista_pamet_bez_DB_a_bez_cekani():
    """🔴 PROČ zápis ⛔ nemůže alarm ZDRŽET: ``record_outcome`` je synchronní
    práce s procesní pamětí — ⛔ žádné ``await``, ⛔ žádná DB, ⛔ žádná síť.
    ⭐ Kdyby se to jednou změnilo (někdo tam přidá DB zápis), spadne tenhle
    test dřív, než to pocítí noční alarm."""
    assert not inspect.iscoroutinefunction(reg.record_outcome)
    zdroj = inspect.getsource(reg.record_outcome)
    for zakazane in ("await ", "AsyncSessionLocal", "requests.", "httpx", "sleep"):
        assert zakazane not in zdroj, (
            f"record_outcome obsahuje {zakazane!r} — ⛔ zápis výsledku ⛔ nesmí "
            "nic čekat ani sahat ven"
        )


def test_kotva_alarmova_cesta_o_zapisu_vysledku_VUBEC_NEVI():
    """🔴🔴 Nejtvrdší podoba kotvy: soubory, kterými se alarm VYVOLÁVÁ a
    DORUČUJE, ⛔ vůbec ⛔ nesmí ``record_outcome`` znát.

    ⭐ Proč strukturálně, ⛔ a ne přes běh: *„nezdrží to alarm" se nejlíp dokáže
    tím, že na té cestě ta věc ⛔ vůbec není.* Výsledek se zapisuje AŽ POTOM,
    v samostatné smyčce o ~90 min později.
    """
    alarmova_cesta = [
        ("routers/notifications.py", "zápis vyvolané notifikace z mobilu"),
        ("tasks/proactive_alerts_monitor.py", "serverové vyvolání jemných alertů"),
        # ⭐ 2026-09-24 (b) — rozšíření o zbytek cesty, kterou alarm VZNIKÁ
        # a DORUČUJE se (rozhodnuto při průchodu všech smyček, viz
        # ``task_registry.OUTCOME_TASKS``):
        ("tasks/post_meal_monitor.py", "rozhodnutí o post-meal alertu (mobil ho pak zobrazí)"),
        ("routers/post_meal_alerts.py", "výdej čekajících post-meal alertů mobilu"),
        ("tasks/risk_monitor.py", "výpočet hypo skóre (mobil z něj dělá lokální alarm)"),
        ("routers/statistics.py", "GET /hypo-risk — skóre, které mobil polluje"),
        ("routers/glucose.py", "příjem CGM — vstup celé alarmové cesty"),
    ]
    for rel, proc in alarmova_cesta:
        text = (_BACKEND / rel).read_text(encoding="utf-8")
        assert "record_outcome" not in text, (
            f"{rel} ({proc}) sahá na record_outcome — ⛔ zápis výsledku ⛔ nepatří "
            "na cestu, po které se alarm doručuje"
        )


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⭐ Jeden přepínač to vypne — a ⛔ nic se nerozbije
# ═══════════════════════════════════════════════════════════════════════════

def test_vypnuto_prepinacem_nic_nezapisuje(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "task_outcome_recording_enabled", False)
    nom._zapis_vysledek(notif_id=7, outcome=nom.OUTCOME_HIT, souhlas=True)
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_MISS, key="y")
    s = _soucty()
    assert (s["hit"], s["miss"], s["unknown"], s["total"]) == (0, 0, 0, 0)


def test_vypnuto_prepinacem_NIC_NEROZBIJE(monkeypatch):
    """⛔ Vypnutí ⛔ nesmí nic shodit: ``_zapis_vysledek`` jen vrátí ``None``
    (⇒ do ``extra`` se nic nepřidá), ``snapshot()`` zůstane čitelný a smyčka
    běží dál."""
    from config import settings

    monkeypatch.setattr(settings, "task_outcome_recording_enabled", False)
    assert nom._zapis_vysledek(notif_id=8, outcome=nom.OUTCOME_HIT, souhlas=True) is None

    snap = reg.snapshot()
    assert "tasks" in snap and reg.TASK_NOTIFICATION_OUTCOME in snap["tasks"]
    # ⭐ Liveness (tick/success/error) na přepínači ⛔ NEZÁVISÍ — dohled o smyčce
    # ví pořád, jen přestane znát úspěšnost.
    reg.record_tick(reg.TASK_NOTIFICATION_OUTCOME, interval_sec=1800)
    reg.record_success(reg.TASK_NOTIFICATION_OUTCOME, processed=3)
    t = reg.snapshot()["tasks"][reg.TASK_NOTIFICATION_OUTCOME]
    assert t["tick_count"] == 1 and t["processed_count"] == 3


def test_prepinac_existuje_a_je_jeden():
    """⭐ Jeden přepínač, ⛔ ne dva rozcházející se. Vypíná ZÁROVEŇ součty
    v registru i obohacení ``notification_log.extra``."""
    from config import settings

    assert hasattr(settings, "task_outcome_recording_enabled")
    assert "task_outcome_recording_enabled" in inspect.getsource(reg._outcomes_enabled)
    assert "task_outcome_recording_enabled" in inspect.getsource(nom._zapis_vysledek)


# ═══════════════════════════════════════════════════════════════════════════
# 4) ⚖️ Bez souhlasu se ⛔ nezapisuje — ⛔ ale alarm DOJDE
# ═══════════════════════════════════════════════════════════════════════════

def test_bez_souhlasu_se_nic_nezapise():
    """⚖️ Výsledky alarmů jsou zdravotní data. ⛔ Bez ``care_analytics`` se
    ⛔ neuloží nic, co jde spojit s pacientem — ⛔ ani součet, ⛔ ani klíč
    v ``extra``."""
    assert nom._zapis_vysledek(notif_id=9, outcome=nom.OUTCOME_HIT, souhlas=False) is None
    assert _soucty()["total"] == 0


def test_bez_souhlasu_ALARM_PRESTO_DOJDE():
    """🔴🔴 ⭐ Zámek souhlasu je ⛔ VÝHRADNĚ na ZÁZNAMU VÝSLEDKU. Cesta, kterou
    se alarm doručuje, za ním ⛔ NENÍ — hlídá ji jmenovitě
    ``test_alarmova_cesta_neni_za_zamkem_2026_09_14.py``, na kterou se tenhle
    test ZÁMĚRNĚ odkazuje, aby se ty dvě pojistky nedaly „uklidit" odděleně."""
    kotva = _BACKEND / "tests" / "test_alarmova_cesta_neni_za_zamkem_2026_09_14.py"
    assert kotva.exists(), "⛔ zmizela pojistka alarmové cesty"

    # ⭐ Souhlas se v monitoru ptáme JEN na `care_analytics` a JEN kvůli záznamu.
    zdroj = inspect.getsource(nom)
    assert "CARE_ANALYTICS" in zdroj
    # ⛔ Monitor výsledků ⛔ nesmí být jediný, kdo rozhoduje o doručení: ⛔ žádné
    # odesílání/push v tomhle souboru.
    for zakazane in ("send_push", "push_service", "fcm", "notify_user"):
        assert zakazane not in zdroj, (
            f"monitor výsledků sahá na doručování ({zakazane}) — ⛔ vyhodnocení "
            "a doručení musí zůstat oddělené"
        )


def test_souhlas_je_fail_closed_kdyz_se_nejde_zeptat():
    """⚖️ Nejde-li se na souhlas zeptat (DB neodpoví), ⛔ NEZAPISUJE se.

    ⚠️ ⛔ Pozor na záměnu s ``utils/consent_pro_ulohy``, který je fail-OPEN:
    ⭐ tam by zastavení znamenalo noc bez alarmů, ⭐ tady jen chybějící statistiku.
    *Přísnost patří tam, kde selhání ⛔ nikoho neohrozí.*
    """
    zdroj = inspect.getsource(nom._ma_souhlas_care_analytics)
    assert "return False" in zdroj, "kontrola souhlasu ⛔ není fail-closed"


# ═══════════════════════════════════════════════════════════════════════════
# 5) ⭐ Idempotence: týž alarm dvakrát ⇒ ⛔ ne dva záznamy
# ═══════════════════════════════════════════════════════════════════════════

def test_tyz_alarm_vyhodnoceny_dvakrat_je_JEDEN_zaznam():
    """⭐ Smyčka běží dokola a tentýž řádek může projít víc tiků (retry, souběh
    instancí, restart transakce). ⛔ Bez idempotence by se „úspěšnost" dala
    nafouknout pouhým opakováním."""
    for _ in range(5):
        nom._zapis_vysledek(notif_id=123, outcome=nom.OUTCOME_HIT, souhlas=True)
    assert _soucty()["hit"] == 1
    assert _soucty()["total"] == 1


def test_idempotence_nesmi_spolknout_JINY_alarm():
    """⛔ Obrácená chyba: klíč ⛔ nesmí být tak hrubý, aby zahodil jiný alarm."""
    nom._zapis_vysledek(notif_id=201, outcome=nom.OUTCOME_HIT, souhlas=True)
    nom._zapis_vysledek(notif_id=202, outcome=nom.OUTCOME_HIT, souhlas=True)
    assert _soucty()["hit"] == 2


def test_idempotencni_pamet_je_ohranicena():
    """🪤 Proces běží měsíce ⇒ neohraničená množina klíčů = pomalý únik paměti."""
    assert reg._SEEN_MAX > 0
    for i in range(reg._SEEN_MAX + 50):
        reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_HIT, key=f"n:{i}")
    assert len(reg._seen_keys) <= reg._SEEN_MAX


# ═══════════════════════════════════════════════════════════════════════════
# 6) ⭐ Tvar dat pro MODELY A/B/C
# ═══════════════════════════════════════════════════════════════════════════

def test_zaznam_nese_co_modely_potrebuji():
    """⭐ Majitel to řekl jmenovitě: *co se předpovědělo, co se stalo, jak
    dlouho předem, jaký byl zdroj.* První dvě už sloupce nesly
    (``predicted_value`` / ``threshold`` / ``type`` × ``outcome``); ⭐ zbylé dvě
    přibyly sem."""
    zaznam = nom._zapis_vysledek(
        notif_id=301, outcome=nom.OUTCOME_HIT, souhlas=True,
        lead_min=17.5, zdroj="dexcom", pocet_cteni=9,
    )
    assert zaznam is not None
    assert zaznam["vysledek"] == "hit"
    assert zaznam["lead_min"] == 17.5      # „jak dlouho předem"
    assert zaznam["zdroj"] == "dexcom"     # „jaký byl zdroj"
    assert zaznam["pocet_cteni"] == 9      # z kolika bodů (confidence)
    assert zaznam["okno_min"] == nom.EVAL_WINDOW_MIN


def test_zaznam_je_VERZOVANY():
    """⭐ Táž disciplína jako ``MODEL_B_CONTRACT_VERSION``: kdo trénuje, musí
    poznat, podle jakých pravidel řádek vznikl. ⛔ Změna významu polí = nová
    verze, ⛔ ne tiché přepsání starých řádků jiným významem."""
    zaznam = nom._zapis_vysledek(
        notif_id=302, outcome=nom.OUTCOME_MISS, souhlas=True
    )
    assert zaznam["kontrakt"] == nom.VYSLEDEK_KONTRAKT_VERZE
    # ⭐ 2026-09-25 VĚDOMĚ UPRAVENO (V1-G2, NEW01/NEW02/C16 — ROZHODNUTI-FINAL
    # sekce 5: „změna významu = nová verze“): ``miss`` nově jen při pokrytí
    # okna ⇒ význam ``vysledek`` se změnil ⇒ aktuální kontrakt je v2. Verze
    # z 24. 9. zůstává pojmenovaná (staré řádky ji nesou a ⛔ nepřepisují se).
    assert nom.VYSLEDEK_KONTRAKT_VERZE.startswith("notif-outcome-v2-")
    assert "2026-09-24" in nom.VYSLEDEK_KONTRAKT_VERZE_V1


def test_zaznam_neobsahuje_primy_identifikator_ani_volny_text():
    """⛔ Do plaintextového ``extra`` ⛔ nepatří přímý identifikátor ani volný
    text (řádek sám je user-scoped; PHI v textu je šifrované — viz D-02
    v ``models/notification_log``)."""
    zaznam = nom._zapis_vysledek(
        notif_id=303, outcome=nom.OUTCOME_HIT, souhlas=True,
        lead_min=5.0, zdroj="libre", pocet_cteni=4,
    )
    assert "user_id" not in zaznam
    assert set(zaznam) == {
        "vysledek", "lead_min", "zdroj", "pocet_cteni", "okno_min", "kontrakt",
    }


def test_lead_time_se_pocita_shodne_s_klasifikaci():
    """⭐ „Jak dlouho předem" se odvozuje PŘES ``_classify`` na rostoucí
    předponě ⇒ ⛔ nemůže se s klasifikací rozejít.

    Scénář: hypo alarm, glykemie klesá a pod 3.9 se dostane ⭐ až u TŘETÍHO
    čtení ⇒ index 2 (⛔ ne 0 a ⛔ ne poslední).
    """
    values = [5.6, 4.4, 3.6, 3.2]
    assert nom._classify("low", 5.6, None, None, values, None) == nom.OUTCOME_HIT
    assert nom._prvni_potvrzeni("low", 5.6, None, None, values, None) == 2


def test_lead_time_u_planeho_poplachu_neexistuje():
    """⛔ U miss žádné potvrzení není ⇒ ``None``. ⭐ ⛔ Ne nula — nula by se
    v datech četla jako *„naplnilo se okamžitě"*."""
    values = [7.0, 7.2, 6.9]
    assert nom._classify("low", 7.0, None, None, values, None) == nom.OUTCOME_MISS
    assert nom._prvni_potvrzeni("low", 7.0, None, None, values, None) is None
