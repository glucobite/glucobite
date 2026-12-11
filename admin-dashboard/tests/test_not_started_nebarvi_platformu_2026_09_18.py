"""🕓 „JEŠTĚ NEZAČALO" ⛔ NENÍ PORUCHA — a ⛔ nesmí barvit platformu.

⛔⛔ CO SE STALO (18. 9. 2026)
-----------------------------
Hned po nasazení dohledu 1.12.0 svítila stránka `/study` **natrvalo oranžově**:

    ⚠️ Platforma vyžaduje pozornost — Stav: Zatím neměříme

Příčina ⛔ nebyla v datech. `study.html` vykresloval prázdný graf náboru jako
``empty_state('not_instrumented', 'Timeline zatím nemá body')`` — a
``not_instrumented`` **je ve `WARNING_STATES`**, takže `dashboard.js` z toho
odznaku obarvil **celou platformu**.

⚠️ Studie přitom ⛔ nikdy nezačala (0 účtů, 1 vydaný kód, expirovaný 23. 8.).
⇒ Ta oranžová tam měla svítit **do nekonečna** — tedy přesně ta *„trvale
oranžová platforma"*, o které tenhle projekt ví, že **naučí člověka barvu
přehlížet**. A to je horší než žádná barva.

⭐⭐ ROZDÍL, KTERÝ SE TÍM POJMENOVAL
-----------------------------------
  · ``not_instrumented`` = **my to neměříme** (backend to nesbírá)
    ⇒ ⚠️ barví platformu. ⭐ Správně — chybějící měřidlo je NÁŠ nedodělek.
  · ``not_started``      = **měříme, ale ono to ještě nezačalo**
    ⇒ ⛔ nebarví. Prázdná studie ⛔ není porucha dohledu.

🪤 ``not_started`` v projektu **existoval už od 31. 8.** (per-pacientský dohled,
`patients.html`, vlastní modrá ve `styles.css`) — ⛔ jen žil v LOKÁLNÍ mapě té
jedné šablony, takže ho ostatní stránky ⛔ neuměly použít a sáhly po tom, co
ve sdíleném makru bylo. ⇒ ⭐ *Slovo, které existuje jen v jedné šabloně,
ostatní stránky nemají jak použít — a použijí to špatné.*

📌 Táž třída jako ⚪ ``not_configured`` u zdrojů (D-03, 9. 9. 2026): „nikdo ho
nemá" ⛔ taky není porucha a ⛔ taky nesmí barvit.
"""

from __future__ import annotations

from pathlib import Path

from app.policy import CRITICAL_STATES, WARNING_STATES, browser_policy


_SABLONY = Path(__file__).parents[1] / "app" / "templates"


def test_not_started_nebarvi_platformu():
    """⛔⛔ Jádro věci. Kdyby `not_started` kdykoli přibylo do některé z těch
    dvou množin, začne „ještě nezačalo" barvit platformu — a tenhle test je
    jediné místo, kde se to pozná dřív než v prohlížeči."""
    assert "not_started" not in WARNING_STATES
    assert "not_started" not in CRITICAL_STATES

    # ⭐ A totéž SKRZ to, co se opravdu posílá do prohlížeče — ⛔ ne jen
    # z konstant. `dashboard.js` čte `DASHBOARD_POLICY`, ⛔ ne Python.
    policy = browser_policy()
    assert "not_started" not in policy["warningStates"]
    assert "not_started" not in policy["criticalStates"]


def test_not_instrumented_platformu_barvi_dal():
    """⭐ Protějšek. „My to neměříme" JE náš nedodělek a ⛔ nesmí zezelenat
    jen proto, že jsme si vedle něj postavili tišší stav."""
    assert "not_instrumented" in WARNING_STATES


def test_sdilene_makro_zna_not_started():
    """🪤 Do 18. 9. 2026 `not_started` ve sdíleném `status_badge` **CHYBĚL**
    a šablony proto sahaly po `not_instrumented`. ⇒ Hlídá se, že tam je."""
    macros = (_SABLONY / "macros.html").read_text(encoding="utf-8")
    assert "'not_started':" in macros, (
        "⛔ `not_started` zmizel ze sdíleného `status_badge` — ostatní stránky "
        "ho nemají jak použít a sáhnou po `not_instrumented`, který barví."
    )


def test_study_nehlasi_nezacatou_studii_jako_nemereni():
    """🔴 REGRESE 18. 9. 2026 — přesně ten řádek, který svítil oranžově.

    ⚠️ Test je psaný na VÝZNAM, ⛔ ne na počet výskytů: prázdný seznam kódů
    a prázdná timeline znamenají *„ještě nezačalo"*. ⭐ Třetí `empty_state`
    na té stránce (*„čeká na read-only agregát"*) ZŮSTÁVÁ `not_instrumented`
    schválně — tam backend data doopravdy nedává, a to ⭐ JE náš nedodělek.
    """
    study = (_SABLONY / "study.html").read_text(encoding="utf-8")

    assert "'not_started','Timeline zatím nemá body'" in study
    assert "'not_started','Zatím nebyl vydán žádný kód'" in study

    # ⛔ Zbýt smí právě JEDEN — ten o chybějícím agregátu.
    assert study.count("empty_state('not_instrumented'") == 1, (
        "⛔ Na /study je jiný počet `not_instrumented`, než se čeká. "
        "Když přibyl nový prázdný stav, rozhodni VĚDOMĚ: je to „ještě "
        "nezačalo\" (not_started, netiká), nebo „neměříme\" (not_instrumented, "
        "barví platformu)?"
    )
    assert "read-only agregát" in study
