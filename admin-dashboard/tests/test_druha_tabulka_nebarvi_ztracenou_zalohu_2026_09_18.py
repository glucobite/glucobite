"""⚪ VYMĚNĚNÝ SENZOR ⛔ NENÍ PORUCHA — ⭐ a musí to vědět OBĚ tabulky.

⛔⛔ CO SE STALO (18. 9. 2026)
-----------------------------
Po sundání k-prahu se na `/system` objevila karta **„📡 Čerstvost ingestů“**,
kterou do té doby backend posílal celou jako `suppressed` — ⛔ nebylo ji vidět.
A hned začala barvit platformu **natrvalo oranžově**:

    ⏳ Libre — Zastaralé (naposledy před ~518 h)

⚠️ Přitom **Dexcom tekl před 6 minutami**. Pacient ⛔ nepřišel o měření —
⭐ **vyměnil senzor**. Poplach ⛔ správně nešel ven (`classify_ingest` to
zařadilo jako ⚠️ *tichou poznámku*, `cgm_backup_lost`), ⛔ ale ŘÁDEK dostal
odznak a `dashboard.js` počítá stav platformy ze **všech** `status-badge`.

⭐⭐ PŘESNĚ NAŠE VLASTNÍ PRAVIDLO: *„Dva seznamy téhož se vždycky rozejdou.“*
Tabulka **„🚰 Tok dat ze zdrojů“** se tohle naučila už **9. 9. 2026**
(nález D-03) — má větev `backup_lost` ⇒ `tok_state = none`. Druhá tabulka
ho ⛔ nedostala, ⭐ protože byla v tu chvíli **neviditelná**, takže se
⛔ neučila nic. ⇒ *Kus obrazovky, který nikdo nevidí, se neučí z chyb.*

⭐ ČÍM SE TO ROZHODUJE — a proč ⛔ NE „záměrem“
----------------------------------------------
Rozhoduje **FAKT**: *„jiný CGM zdroj teče čerstvě.“* ⛔ Ne vůle uživatele.

🔴 Zvažovalo se pustit CGM do registru **záměrů** (`user_data_sources`), aby
šlo říct „mám Libre, ale nepoužívám ho“. ⛔ **Zamítnuto**: `classify_ingest`
přeskakuje CGM řádky ve stavech `None` / `not_instrumented` /
`not_configured`, takže kdyby oba CGM zdroje skončily mimo hlídání,
``glucose_flowing`` by bylo ``None`` ⇒ ⛔ **žádný poplach „NEPŘITÉKÁ
GLYKÉMIE"**. ⇒ Vznikla by cesta, jak **vůlí uživatele** (nebo proklikaným
wizardem, který píše ``dont_use`` sám) umlčet nejdůležitější poplach systému.

⭐ Fakt tuhle díru ⛔ nemá: podmínka *„teče jiný CGM“* při výpadku obou
⛔ **neplatí**, takže pojistka drží sama od sebe.
"""

from __future__ import annotations

from pathlib import Path

from app.policy import CGM_INGEST_SOURCES, classify_ingest


_SABLONY = Path(__file__).parents[1] / "app" / "templates"


# ═══════════════════════════════════════════════════════════════════════════
# 1 · ⭐ VERDIKT — chování, ⛔ ne text
# ═══════════════════════════════════════════════════════════════════════════

def test_mlcici_cgm_pri_tekoucim_druhem_je_TICHA_POZNAMKA():
    """⭐ Libre mlčí, Dexcom teče ⇒ ⚠️ tichá poznámka, ⛔ NE poplach."""
    verdikt = classify_ingest([("dexcom", "ok"), ("libre", "stale")])

    assert verdikt.glucose_flowing is True
    assert "libre" in verdikt.cgm_backup_lost
    assert "libre" not in verdikt.alerting, (
        "⛔ Ztráta zálohy ⛔ NESMÍ jít ven jako poplach — glykémii známe."
    )


def test_kdyz_mlci_OBA_CGM_zdroje_poplach_JDE_VEN():
    """⛔⛔ POJISTKA. Tohle je ten důvod, proč se rozhoduje FAKTEM.

    ⚠️ Kdyby se stav odvozoval od **záměru** uživatele, šlo by sem dojít
    i s tekoucím senzorem. Takhle ⛔ ne: podmínka „teče jiný CGM“ prostě
    neplatí a `backup_lost` se vyprázdní samo.
    """
    verdikt = classify_ingest([("dexcom", "stale"), ("libre", "stale")])

    assert verdikt.glucose_flowing is False
    assert verdikt.cgm_backup_lost == (), (
        "⛔ Když neteče NIC, ⛔ není co označit za „jen záloha“ — je to porucha."
    )
    assert "dexcom" in verdikt.alerting and "libre" in verdikt.alerting


def test_cgm_skupina_zna_prave_dexcom_a_libre():
    """🪤 Kdyby do skupiny přibyl třetí zdroj, změní se význam slova
    „teče jiný CGM“ — a to je rozhodnutí, ⛔ ne úklid.

    ⭐ 27. 10. 2026 VĚDOMĚ ROZŠÍŘENO o ``syai`` — to rozhodnutí padlo: majitel
    25. 10. 2026 (Q5) *„bude to proste dalsi moznost pripojeni senzoru"*,
    runbook vlny Syai + R1 + Tvůj server §3.4 (dohled ``CGM_INGEST_SOURCES``
    + ``"syai"``). Protějšek: ``test_syai_cgm_skupina_2026_10_27.py``."""
    assert CGM_INGEST_SOURCES == frozenset({"dexcom", "libre", "syai"})


# ═══════════════════════════════════════════════════════════════════════════
# 2 · 🪤 OBĚ TABULKY, ⛔ ne jen ta viditelná
# ═══════════════════════════════════════════════════════════════════════════

def test_OBE_tabulky_na_system_znaji_ztracenou_zalohu():
    """🔴 REGRESE 18. 9. 2026 — jádro celého nálezu.

    ⚠️ Test schválně hlídá **obě** větve najednou: kdyby někdo opravil jen
    jednu (jako 9. 9.), spadne to tady, ⛔ ne až v prohlížeči za devět dní.
    """
    system = (_SABLONY / "system.html").read_text(encoding="utf-8")

    # 🚰 Tok dat ze zdrojů — větev z 9. 9. 2026
    assert "item.key in skupina.backup_lost" in system, (
        "⛔ Z první tabulky zmizela větev „ztracená záloha“ — vrátila by se "
        "oranžová platforma kvůli vyměněnému senzoru."
    )
    # 📡 Čerstvost ingestů — větev z 18. 9. 2026
    assert "item.source_key in skupina_ing.backup_lost" in system, (
        "⛔ Druhá tabulka o ztracené záloze neví ⇒ dá řádku odznak a "
        "`dashboard.js` z něj obarví celou platformu. ⭐ Pravidlo musí znát "
        "OBĚ tabulky — viz „dva seznamy téhož se vždycky rozejdou“."
    )


def test_druha_tabulka_pocita_TYZ_verdikt_a_neopisuje_ho():
    """⭐ ⛔ Žádné druhé pravidlo: volá se táž `ingest_group_summary` nad
    týmž `flow`. 🪤 Kdyby si druhá tabulka verdikt „opsala“ vlastní
    podmínkou, mohly by si obě tabulky protiřečit — a to je přesně ta
    třída chyby, kterou tenhle soubor existuje hlídat."""
    system = (_SABLONY / "system.html").read_text(encoding="utf-8")

    assert "{% set skupina_ing = ingest_group_summary(flow) %}" in system
    assert system.count("ingest_group_summary(flow)") == 2, (
        "⛔ Očekávají se právě DVĚ volání (jedno na tabulku). Víc = někdo "
        "přidal třetí místo; míň = jedna tabulka si verdikt opsala jinak."
    )


def test_radek_vymeneneho_senzoru_NEDOSTANE_odznak():
    """⛔⛔ Odznak je to jediné, co `dashboard.js` čte. ⇒ `radek_state = none`
    je celá ta oprava — ⭐ řádek ⛔ NEMIZÍ, jen přestane tvrdit poruchu."""
    system = (_SABLONY / "system.html").read_text(encoding="utf-8")

    zacatek = system.index("item.source_key in skupina_ing.backup_lost")
    vetev = system[zacatek : zacatek + 1200]

    assert "{% set radek_state = none %}" in vetev, (
        "⛔ Větev „vyměněný senzor“ musí končit `radek_state = none`, jinak "
        "řádek dostane odznak a platforma zežloutne."
    )
    # ⭐ Text musí říct, že glykémii ZNÁME — ⛔ ne jen „mlčí“.
    assert "glykémie teče" in vetev
    # ⛔⛔ A ⛔ NESMÍ tvrdit poruchu.
    for zakazane in ("porucha", "NEFUNGUJE", "selhal"):
        assert f"⚠️ {zakazane}" not in vetev


def test_vetev_stoji_PRED_obecnym_stale():
    """🪤 Pořadí větví rozhoduje. Kdyby „vyměněný senzor“ stál až za obecnou
    větví, ⛔ nikdy by se nespustil — Libre by spadlo do `stale` dřív."""
    system = (_SABLONY / "system.html").read_text(encoding="utf-8")

    vymeneny = system.index("item.source_key in skupina_ing.backup_lost")
    unknown = system.index("{% elif item.state == 'unknown' %}", vymeneny - 3000)
    assert vymeneny < unknown, (
        "⛔ Větev „vyměněný senzor“ musí stát PŘED obecnými větvemi."
    )
