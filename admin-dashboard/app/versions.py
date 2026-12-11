"""⭐ VERZE A KOMPATIBILITA — jediný STROJOVĚ ČITELNÝ zdroj pravdy (2026-09-02).

PROČ TENHLE SOUBOR VZNIKL
-------------------------
Matice kompatibility existovala jen v markdownu
(``docs/prirucka/40-VERZE-A-KOMPATIBILITA.md``, kapitola 3.2). Markdown je pro
člověka výborný a ⛔ **nikam se neruší** — ale dohled ho nepřečte, takže na
otázku *„má tenhle pacient verzi, která je problém?"* uměla obrazovka odpovědět
jen číslem bez významu (``appka 1.0.1+2``) a zbytek se musel dohledat ručně.

Tady je **ta samá matice v datech**. Markdown zůstává zdrojem *vysvětlení*
(proč, co konkrétně nepojede, historie), tenhle soubor je zdrojem *verdiktu*.

⭐ JAK SE TO UDRŽUJE (a proč to nezestárne potichu)
--------------------------------------------------
⛔ **Žádný generátor.** Generátor, na který se zapomene, je horší než tabulka,
protože vypadá živě. Údržba je **jedna položka při vydání**:

  1. Vydáváš **APK**? → přidej klíč do :data:`APP_COMPATIBILITY` a přepiš
     :data:`CURRENT_APP_VERSION`.
  2. Vydáváš **backend**? → přidej klíč do :data:`BACKEND_COMPATIBILITY`
     a přepiš :data:`BACKEND_VERSION_EXPECTED`.
  3. Vydáváš **dohled**? → zvedni :data:`DASHBOARD_VERSION`.

🔒 A zapomenout na to **nejde potichu**: ``tests/test_versions_2026_09_02.py``
porovnává tenhle soubor s changelogy v ``docs/changelog/`` (stejný trik, jakým
mobil hlídá ``AppBuildInfo`` proti ``pubspec.yaml``). ⇒ **Rozjezd shodí testy,
ne testera.**

⛔ CO TENHLE SOUBOR NESMÍ ZPŮSOBIT
----------------------------------
* ⛔ **Nic neblokuje.** Závazné rozhodnutí majitele: *VAROVAT, NIKDY
  NEBLOKOVAT — alarm nesmí zmlknout kvůli číslu verze* (příručka 40, kap. 0.1).
  Dohled je navíc **pozorovatel**: nemá jak cokoli zakázat, a tak to zůstane.
* ⛔ **Nebarví stav platformy.** Verdikt se v šablonách vykresluje třídou
  ``patient-flag``, ⛔ **ne** ``status-badge`` — ``dashboard.js`` čte stav
  platformy právě z ``status-badge``. Kdyby verdikt „❔ nevíme" byl
  ``status-badge state-unknown``, rozsvítil by celou platformu žlutě
  (``policy.WARNING_STATES`` obsahuje ``unknown``) — a to u neznámé verze
  telefonu ⛔ není pravda a naučilo by to varování ignorovat.

⭐ TŘI STAVY, ⛔ NE DVA (+ „známá závada" od 26. 9. 2026, UX01)
-------------------------------------------------------------
    ✅ víme, že je to v pořádku · ⚠️ starší vydání — viz omezení ·
    ⛔ známá závada — viz omezení · ❔ **NEVÍME**

⛔ Chybějící údaj **nikdy** nesmí vypadat jako „v pořádku". Neznámou verzi
(nová APK, kterou matice ještě nezná; telefon, který se nikdy neozval) vrací
tenhle modul jako ❔ — s textem, který říká, **co s tím**.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Optional

from markupsafe import Markup, escape


# ═══════════════════════════════════════════════════════════════════════════
# 1) ČÍSLA VERZÍ — co je „teď"
# ═══════════════════════════════════════════════════════════════════════════

#: ⭐ Verze dohledového centra (semver). ⛔ Při bumpu se mění TOHLE
#: a nadpis v ``docs/changelog/CHANGELOG-DASHBOARD.md``.
DASHBOARD_VERSION = "1.18.11"

#: Verze backendu, proti které je tenhle dohled napsaný. ⚠️ Dohled je
#: **pozorovatel** — nesmí backend nutit ke změně; tohle je očekávání, ⛔ ne
#: požadavek. Když běží starší, dohled degraduje na „nevíme", nespadne.
BACKEND_VERSION_EXPECTED = "1.56.11"

#: Nejnovější APK, které **opravdu existuje a jde předat**.
#: ⛔ Nikdy sem nepsat číslo z budoucnosti.
# ⭐ Zvednuto 18. 9. 2026 spolu se zápisem `## [1.9.0+15]` do CHANGELOG-APK.md.
# 🪤 Ráno tu chvíli stálo 1.9.0 BEZ toho zápisu a test
# `test_newest_released_apk_has_a_matrix_row` to zastavil — ⭐ přesně na to je:
# ⛔ „sem nikdy nepatří číslo, které ještě neexistuje". Pořadí je tedy
# **záznam v changelogu → teprve pak tohle**, ⛔ ne naopak.
# ⭐ Zvednuto 18. 9. 2026 večer spolu se zápisem `## [1.9.1+16]`.
# ⭐ 26. 9. 2026 (B1, po vlně V2c auditu) → 1.15.0 spolu se zápisem
# `## [1.15.0+23]`. 1.14.0+22 bylo 24. 9. POSTAVENO, ale ⛔ nevydáno (nikdy
# nešlo do telefonu) — její obsah jde ven v 1.15.0.
# ⭐ 27. 9. 2026 (B2, po vlnách V3–V6 auditu) → 1.16.0 spolu se zápisem
# `## [1.16.0+24]` (⏳ NEPOSTAVENO — brána G5 staví až proti tomuhle zápisu).
# ⭐ 28. 9. 2026 (B3, po noci 27.–28. 9. — PA-P1…P6) → 1.17.0 spolu se zápisem
# `## [1.17.0+25]` (⏳ NEPOSTAVENO — brána G5 staví až proti tomuhle zápisu).
# ⭐ 29. 9. 2026 (B4, po noci 28.–29. 9. — N5 + R1) → 1.18.0 spolu se zápisem
# `## [1.18.0+26]` (⏳ NEPOSTAVENO — brána G5 staví až proti tomuhle zápisu).
# ⭐ 29. 9. 2026 (B5, automatický prostřik u pera — PROSTŘIK-AUTO) → 1.19.0
# spolu se zápisem `## [1.19.0+27]` (⏳ NEPOSTAVENO — brána G5 staví až proti
# tomuhle zápisu).
# ⭐ 30. 9. 2026 (B6, tester č. 1 — P, T1, T2, TOOLS) → 1.20.0 spolu se zápisem
# `## [1.20.0+28]` (⏳ NEPOSTAVENO — brána G5 staví až proti tomuhle zápisu).
# ⭐ 30. 9. 2026 (B7, drobnosti podle testera — prostřik pera skrytý volbou,
# Menu a Přehled nahoře, Statistiky → Den kalendář) → 1.21.0 spolu se zápisem
# `## [1.21.0+29]` (⏳ NEPOSTAVENO; zápis v CHANGELOG-APK píše mobilní část B7).
# ⭐ 1. 10. 2026 (B8, opravy auditu B8-CGM / B8-AUTH + štítek potravin BLS)
# → 1.22.0 spolu se zápisem `## [1.22.0+30]` (⏳ NEPOSTAVENO).
# ⭐ 2. 10. 2026 (noční medicínský audit 1.–2. 10. + OPR-1 + Z-1/Z-5/Z-3 —
# stropy dávky, upozornění při korekci, kalkulačka Korekce, nastavení IOB)
# → 1.23.0 spolu se zápisem `## [1.23.0+31]` (⏳ NEPOSTAVENO).
# ⭐ 2. 10. 2026 večer (UX po instalaci 1.23.0 u majitele — tlačítko Korekce
# v kartě IOB a pod „+", křížek a vypínač rad ke korekci) → 1.23.1 spolu se
# zápisem `## [1.23.1+32]`.
# ⭐ 3. 10. 2026 (noc 3. 10. + OPR-2 + OPR-3: R7 připomínka rapid s perem, R8,
# C2, C3, B27.2 text nemoci, B25.4 banner recovery, B27.5) → 1.24.0 spolu se
# zápisem `## [1.24.0+33]`.
# ⭐ 7. 10. 2026 (balík U2: U2-1 důvod nenabídnutí „Z historie“, U2-2 Zkusit
# odeslat znovu, U2-3 historie jídla bez cizích jídel, U2-4 Korekce s perem)
# → 1.25.0 spolu se zápisem `## [1.25.0+34]` (⏳ NEPOSTAVENO — čeká na
# KONTROLA-U2).
# ⭐ 7. 10. 2026 (U2-F1, opravy po instalaci 1.25.0: F1-1 box důvodu čitelný,
# F1-6 27 textů čitelných v tmavém režimu, F1-5 věta historie tyká, F1-3
# historie i u naskenovaných potravin „podle názvu“) → 1.25.1 spolu se
# zápisem `## [1.25.1+35]` (⏳ NEPOSTAVENO — čeká na KONTROLA-U2-F1).
# ⭐ 8. 10. 2026 (U3, mobilní drobnosti: U3-1 ruční glykémie v Deníku jen
# zobrazení, U3-2 překlepy ARB, U3-3 texty podle jazyka, U3-4 šedá v tmavém
# režimu, U3-5 appka vyká) → 1.26.0 spolu se zápisem `## [1.26.0+36]`
# (⏳ NEPOSTAVENO — čeká na KONTROLA-U3).
# ⭐ 11. 10. 2026 (U4: vykání dokončeno mimo ARB — připomínky, Garmin,
# Statistiky, profil, náběh IOB, souhlasy; karta ISF s diakritikou, data
# podle jazyka, tlumená šedá v tmavém režimu; U4-K prompt pro AI v importu
# katalogu) → 1.27.0 spolu se zápisem `## [1.27.0+37]` (⏳ nepostaveno).
# ⭐ 11. 10. 2026 (U5: AI asistent katalogu přes „Sign in with ChatGPT" —
# přihlášení v Nastavení, Katalog → „Zeptat se ChatGPT", návrh jen do náhledu
# importu, štítek AI jen u jídla samotného, „Potvrdit hodnoty") → 1.28.0
# spolu se zápisem `## [1.28.0+38]` (⏳ nepostaveno).
# ⭐ 13. 10. 2026 (U6: „+" dole se schová s klávesnicí, podstránky katalogu /
# asistenta přes celou obrazovku, logo, limit asistenta 300 / 24 h, instrukce
# bez diagnózy K-U5-1, fotky pro asistenta, texty karty dávky vykají
# s diakritikou, rozpis výpočtu jde sbalit) → 1.29.0 spolu se zápisem
# `## [1.29.0+39]` (⏳ nepostaveno).
# ⭐ 13. 10. 2026 večer (U6-F2: tlačítko „Zobrazit / Skrýt výpočet“ na kartě
# dávky je vidět — barva `onPrimaryContainer`; řádek rozpisu u nuly „0.0“
# bez „+-“; jen zobrazení) → 1.29.1 spolu se zápisem `## [1.29.1+40]`
# (⏳ nepostaveno).
# ⭐ 15. 10. 2026 (U7 provozní opravy: sken EAN při přetížené databázi
# výrobků (503) řekne „zkuste za minutu, nebo zadejte ručně"; „Zkusit znovu"
# u výměny pera odečte stejnou zásobu) → 1.29.2 spolu se zápisem
# `## [1.29.2+41]` (⏳ nepostaveno).
# ⭐ 16. 10. 2026 (U8: „+" → Jídlo bez katalogu (sacharidy ručně), „+" →
# 🤖 Jídlo s AI (popis / fotka → povinná kontrola sacharidů → karta dávky),
# nejdřív hledání v katalogu bez diakritiky, AI dostane jen názvy jídel
# z katalogu) → 1.30.0 spolu se zápisem `## [1.30.0+42]` (⏳ nepostaveno).
# ⭐ 16. 10. 2026 odpoledne (U9, incident: přihlášení k serveru vypršelo po
# 30 dnech potichu — žlutý pruh „vyprší za X dní", červený pruh vede na
# přihlášení, notifikace při odhlášení na pozadí) → 1.31.0 spolu se zápisem
# `## [1.31.0+43]` (⏳ nepostaveno). 1.30.0+42 bylo 16. 10. 12:08 POSTAVENO,
# ⛔ ale nevydáno (rozhodnutí majitele: nejdřív oprava přihlášení U9) — obsah
# U8 jde ven v 1.31.0.
# ⭐ 16. 10. 2026 večer (U9-F1: pravdivý text o tom, co jde do ChatGPT —
# K-U8-2; refresh cookie se v popředí nezahodí — K-U9-2) → 1.31.1 spolu se
# zápisem `## [1.31.1+44]` (⏳ nepostaveno).
# ⭐ 16. 10. 2026 noc (U10: vlastní pořadí a skrývání dlaždic pod „+“ —
# podržení ⇒ režim úprav, Hypo nejde skrýt) → 1.31.2 spolu se zápisem
# `## [1.31.2+45]` (⏳ nepostaveno).
# ⭐ 18. 10. 2026 (U12: služba na pozadí konečně spustí svou smyčku —
# K-U11-1; „Zapsat dávku ručně" z karty dávky; pravdivý pruh „není
# přihlášený senzor"; Oura při otevření appky; texty) → 1.32.0 spolu se
# zápisem `## [1.32.0+46]` (⏳ nepostaveno).
# ⭐ 18. 10. 2026 večer (U14: vykání v notifikacích, texty alarmů, opakování
# alarmu nízké glykémie à 15 min, dotaz „Je to tatáž dávka?“, HbA1c na kartě
# pacienta, kontakt ze serveru, kontrast) → 1.33.0 spolu se zápisem
# `## [1.33.0+47]` (⏳ nepostaveno; zápis píše mobilní agent).
# ⭐ 19. 10. 2026 (U15 „rizika a drobnosti“: pojistka listu pod „+“ pro
# dlaždici bez definice — K-U10-1, pád dřív nehrozil (K-U15-1); desetinná čárka ve dvou notifikacích —
# K-U14-2; tlačítka bez rodu — U3) → 1.34.0 spolu se zápisem
# `## [1.34.0+48]` (⏳ nepostaveno; zápis píše mobilní agent).
# ⭐ 23. 10. 2026 (F9 „darování dat“: Nastavení → „Darovat data pro výzkum“ —
# průvodce, stav, odvolací kód; výchozí VYPNUTO na serveru ⇒ appka řekne proč,
# DK11) → 1.35.0 spolu se zápisem `## [1.35.0+49]` (⏳ nepostaveno).
# ⭐ 25. 10. 2026 (F9-S „přijímací schránka“: automatické odeslání balíčků po
# souhlasu, „Odeslat teď“, odvolání do schránky, stránka „Dokumenty k darování
# (NÁVRH)“, nabídka odvolání před výmazem účtu) → 1.36.0 spolu se zápisem
# `## [1.36.0+50]` (⏳ nepostaveno; zápis píše mobilní agent).
# ⭐ 27. 10. 2026 (velká vlna Syai + R1 + Tvůj server: Syai jako další senzor,
# adresa serveru z konfigurace sestavení + pole „Server“, identita server + id,
# R1 brána tokenu, neodeslané záznamy export / import / karanténa) → 1.37.0
# spolu se zápisem `## [1.37.0+51]` (⏳ nepostaveno).
# ⭐ 28. 10. 2026 (run po vlně: Syai pojistky před SYAI-2 — fronta se nemaže
# bez potvrzení, push Syai jen na server s `cgm_syai`, kalkulačka bere
# nejnovější hodnotu Syai (ZK-6); karanténa dávek, řádek zdroje, ZK-8, čárka
# mmol/L, applicationId / App Link z konfigurace sestavení) → 1.38.0 spolu se
# zápisem `## [1.38.0+52]` (⏳ nepostaveno).
# ⭐ 29. 10. 2026 (run2b: pozvánky domácnosti — registrace s kódem, správa
# pozvánek, odkaz glucobite://register; R-1 hystereze id 41; MD-1…MD-6;
# smazání účtu s upozorněním a exportem) → 1.39.0 spolu se zápisem
# `## [1.39.0+53]` (⏳ nepostaveno).
# ⭐ 29. 10. 2026 (run3: K-RUN-1 rozpoznání stejné dávky z pera bez porovnání
# typu, NS-1 Nastavení, R2-13…R2-17, VV-S7 Oura nenastavená na serveru)
# → 1.40.0 spolu se zápisem `## [1.40.0+54]` (⏳ nepostaveno).
# ⭐ 30. 10. 2026 (run4: NS-1 znovu — Nastavení bez obří mezery dole a bez
# přeskakování) → 1.41.0 spolu se zápisem `## [1.41.0+55]` (⏳ nepostaveno).
# ⭐ 31. 10. 2026 (run5: ZXing skener, upozornění na změnu pásma, RUN5-NAL,
# N4, N10, K-R5-3/-4/-5) → 1.42.0 spolu se zápisem `## [1.42.0+56]`
# (⏳ nepostaveno).
# ⭐ 3. 11. 2026 (run6: K9 Zpět nad kartou dávky, poslední bolus pod IOB,
# R1-C Dexcom přímo v telefonu, N-4, R3-9, N-3, NAL-3/4, R3-10/11/12)
# → 1.43.0 spolu se zápisem `## [1.43.0+57]` (⏳ nepostaveno).
# ⭐ 5. 11. 2026 (RUN8 + Den D: světlý režim, ruční glykémie upravit /
# smazat, darování výchozí interval 1 den, QR kód serveru, po smazání účtu
# co zbylo v telefonu) → 1.44.0 spolu se zápisem `## [1.44.0+58]`
# (⏳ nepostaveno).
# ⭐ 10. 11. 2026 (RUN9 – RUN9d: „Mám kód“, Nahlásit problém, proužek nové
# verze serveru, upozornění u reportu pro lékaře, zkouška alarmu nízké
# glykémie, světlý režim zbytek + kontrast, ID aplikace z podpisového klíče)
# → 1.45.0 spolu se zápisem `## [1.45.0+59]` (⏳ nepostaveno).
# ⭐ 16. 11. 2026 (RUN10 + darování: darování v Menu, bez plovoucího +,
# karta „Chcete pomoci výzkumu diabetu?“, odeslaný balíček bez Náhledu,
# cesty „Menu →“, Syai HC šetrné čtení) → 1.46.1 spolu se zápisem
# `## [1.46.1+61]` (⏳ nepostaveno).
# 🐞 17. 11. 2026 (karta darování mimo kartu glykémie, lidské názvy účelů
# darování) → 1.46.2 spolu se zápisem `## [1.46.2+62]` (⏳ nepostaveno).
# 📜 17. 11. 2026 (zásady ochrany dat ze serveru, překlady en / sk, kontrast
# pera, Z7-5) → 1.47.0 spolu se zápisem `## [1.47.0+63]` (✅ postaveno 17. 11.,
# nainstalováno u majitele 19. 11. 2026).
# 🌐 19. 11. 2026 (texty sladěné s webem R1–R5, R9, R11; vychází spolu
# s backendem 1.56.1 a dohledem 1.18.1) → 1.48.0 spolu se zápisem
# `## [1.48.0+64]` (stav sestavení viz CHANGELOG-APK.md).
# 🧪 19. 11. 2026 (G-6: jen testy, kód appky beze změny; vychází spolu
# s backendem 1.56.2 a dohledem 1.18.2) → 1.48.1 spolu se zápisem
# `## [1.48.1+65]` (stav sestavení viz CHANGELOG-APK.md).
# 🔔 25. 11. 2026 (vychází spolu s backendem 1.56.6 a dohledem 1.18.5) → 1.49.0
# spolu se zápisem `## [1.49.0+68]` (stav sestavení viz CHANGELOG-APK.md).
# 🔔 26. 11. 2026 (patch, jen APK; dohled 1.18.6 = jen matice) → 1.49.1 spolu se
# zápisem `## [1.49.1+69]`.
# 🔔 26. 11. 2026 večer (minor — cesta alarmu; dohled 1.18.7 = jen matice) → 1.50.0
# spolu se zápisem `## [1.50.0+70]`.
# ✍️ 2. 12. 2026 (minor — mez alarmu i bez „dokola“, texty; dohled 1.18.9) → 1.51.0
# spolu se zápisem `## [1.51.0+71]`.
# 🔔 7. 12. 2026 (minor — opakování alarmu za 15 min, Dexcom bez sítě; dohled 1.18.10) → 1.52.0
# spolu se zápisem `## [1.52.0+72]`.
CURRENT_APP_VERSION = "1.52.0"


# ═══════════════════════════════════════════════════════════════════════════
# 2) VERDIKTY — tři stavy a jejich vzhled
# ═══════════════════════════════════════════════════════════════════════════

VERDICT_OK = "ok"
VERDICT_OLDER_OK = "older_ok"
VERDICT_UNKNOWN = "unknown"
#: 🔴 UX01 (audit 2026-09-23, vlna V3-E, 26. 9. 2026): **známá závada**.
#: Řádek, jehož poznámka popisuje, že se **zastaví sběr dat** nebo **alarmy
#: bez varování** (alarmová / účetní cesta) — ⛔ to už není jen „starší".
#: Do 26. 9. takové řádky svítily ⚠️ „starší, ale funguje" (widget
#: 1.19.0–1.21.0: pozadí padá na Out Of Memory) nebo dokonce ✅ (APK
#: 1.0.0–1.3.2 s AUD-03/04/02, opraveno až v 1.4.0).
#: ⭐ Vzniká JEN výslovným zápisem u řádku, ⛔ nikdy heuristikou nad textem.
#: ⭐ Pro „potřebuje novou APK?" se chová jako ``VERDICT_OLDER_OK`` (vše, co
#: není ``VERDICT_OK``, je 🔴 — viz :func:`app_update_verdict`).
#: ⚠️ Musí zůstat jednoduché přiřazení textu: brána G4c
#: (``scripts/check-kompatibilita-apk.py``) čte konstanty přes ``ast``.
VERDICT_KNOWN_ISSUE = "known_issue"

#: verdikt → (ikona, krátký popisek, CSS třída)
#: ⚠️ Třídy jsou ``flag-*`` (viz docstring modulu) — ⛔ ne ``state-*``.
#: 🔴 UX01 (26. 9. 2026): ⚠️ se dřív jmenovalo „starší, ale funguje" — jenže
#: pod tím štítkem žily i verze, na kterých se data přestala sbírat. Štítek
#: ⛔ nesmí slibovat funkčnost; co konkrétně nepojede, říká ``note``.
_VERDICT_STYLE = {
    VERDICT_OK: ("✅", "v pořádku", "flag-ok"),
    VERDICT_OLDER_OK: ("⚠️", "starší vydání — viz omezení", "flag-warn"),
    # ``flag-outdated`` (červená, tučně) už ve ``styles.css`` je — ⛔ žádná
    # nová třída, ⛔ žádný ``status-badge`` (nebarví stav platformy).
    VERDICT_KNOWN_ISSUE: ("⛔", "známá závada — viz omezení", "flag-outdated"),
    VERDICT_UNKNOWN: ("❔", "nevíme", "flag-unknown"),
}


# ═══════════════════════════════════════════════════════════════════════════
# 3) MATICE — zrcadlo kapitoly 3.2 příručky 40, v datech
# ═══════════════════════════════════════════════════════════════════════════

#: Klíč = **jádro** semveru APK (``1.0.1``), ⛔ ne ``1.0.1+2``. Build číslo se
#: do porovnání záměrně nepočítá — stejně jako v mobilním ``AppVersionGate``
#: (příručka 40, kap. 1.5).
#:
#: ⭐ ``note`` musí říct, **co konkrétně nepojede**, ⛔ ne „možná problém".
#:
#: 🔴 OD 24. 9. 2026 TO HLÍDÁ BUILD APK (``mobile/build-apk.ps1``, brána G4c,
#: parser ``scripts/check-kompatibilita-apk.py``). 🗣️ Majitel: *„povinná zpráva
#: jako commit message — bez ní build neproběhne."* Při vydání nové APK musí
#: řádek **předchozí** verze říct, co na ní **přestane fungovat**:
#:   a) ``"verdict": VERDICT_OLDER_OK`` + ``note`` s tím, co konkrétně nepojede, nebo
#:   b) ``"verdict": VERDICT_OK`` + ``"prestava_fungovat": "nic nepřestává fungovat"``.
#: ⛔ ``TODO``/``TBD``/``doplnit``/prázdno neprojde. PROČ: 🔴 „starší, potřebuje
#: novou" vzniká JEN z ``VERDICT_OLDER_OK`` — bez zápisu tu poplach nikdy nepadne.
#: (🔴 Od 26. 9. 2026 i z ``VERDICT_KNOWN_ISSUE`` — :func:`app_update_verdict`
#: dává 🔴 všemu, co není ``VERDICT_OK``. Brána G4c od V3-Z (26. 9. 2026) bere
#: ``VERDICT_KNOWN_ISSUE`` u řádku PŘEDCHOZÍ verze stejně jako OLDER_OK —
#: build nezastaví, ⛔ ale ``note`` o závadě musí existovat (TODO/„nic" = STOP).)
#:
#: 🔴 UX01 (26. 9. 2026): závady alarmové cesty, které nesou VŠECHNA APK pod
#: 1.4.0 (nálezy externího auditu AUD-02/03/04, opraveno v ``## [1.4.0+9]``,
#: CHANGELOG-APK). Řádky 1.0.0–1.3.2 do té doby svítily ✅ / „starší, ale
#: funguje", protože poznámka vznikla PŘED nálezem. ⚠️ Jednoduché přiřazení
#: textu schválně — brána G4c čte matici přes ``ast`` (umí ``Jméno + "text"``).
_ZAVADA_APK_PRED_1_4_0 = (
    "⛔ **Známá závada (opraveno až v APK 1.4.0):** výpadek sítě ji může "
    "odhlásit a tím zastavit vyhodnocování hypo alarmů **bez varování** "
    "(AUD-03); jedna chyba bezpečného úložiště jí smaže databázi, přihlášení "
    "k CGM i prahy alarmů (AUD-04); po přepnutí účtu alarmuje podle prahů "
    "předchozího člověka (AUD-02). ⭐ Doporučení: pošlete člověku aktuální APK. "
    "─── Původní poznámka k vydání (psaná před nálezy AUD-02/03/04): "
)

#: 🔴 U12 / D2 A (majitel 18. 10. 2026 „D2 A"): závada alarmové cesty, kterou
#: nesou VŠECHNA APK před 1.32.0 — třída ``BackgroundCgmService`` neměla
#: ``@pragma('vm:entry-point')`` ⇒ Dart VM v release odmítla ``onStart``
#: a smyčka služby na pozadí se nikdy nespustila (K-U11-1, potvrzeno na
#: telefonu majitele 18. 10.). Vyhodnocení alarmů na pozadí jelo jen přes
#: pojistku WorkManager à ~15 min. ⚠️ Jednoduché přiřazení textu — brána
#: G4c čte matici přes ``ast``.
_ZAVADA_APK_K_U11_1 = (
    "⛔ **Známá závada (opraveno až v APK 1.32.0):** služba na pozadí neběží "
    "(K-U11-1) — alarmy na pozadí jen à ~15 min; aktualizujte na 1.32.0. "
    "─── "
)

#: 🧹 U14 (18. 10. 2026): doporučení pro VŠECHNA APK pod 1.32.0 — nejnovější
#: je 1.33.0 (přeskočit rovnou na ni). Stojí hned za ``_ZAVADA_APK_K_U11_1``;
#: ⚠️ jednoduché přiřazení textu — brána G4c čte matici přes ``ast``.
_DOPORUCENI_APK_U14 = (
    "⭐ Od 18. 10. (U14) doporučeno APK **1.33.0** (navíc vykání "
    "v notifikacích, texty alarmů, opakování alarmu nízké glykémie à 15 min, "
    "dotaz na dvojí zápis dávky). ─── "
)

APP_COMPATIBILITY: dict[str, dict[str, str]] = {
    "1.52.0": {
        # ⭐ 7. 12. 2026 (před Sestavou 1.0.0) — N-4 opakování alarmu nízké glykémie za 15 min
        # (tolerance 30 s), N-1 Dexcom bez internetu = věta o síti, N-2 „prostřik“. Viz CHANGELOG-APK
        # `## [1.52.0+72]`. ⛔ Výpočet dávky, IOB, prahy alarmů a ID kanálů beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔔 Alarm nízké glykémie se při trvale nízké hodnotě opakuje za 15 minut (dřív "
            "někdy až za 20). Připojení Dexcomu bez internetu hlásí výpadek sítě, ne „špatné údaje“. "
            "Výpočet dávky, IOB i prahy alarmů **beze změny** proti 1.51.0. Funguje s backendem ≥ 1.50.0; "
            "věta „účet je deaktivovaný“ až s backendem ≥ 1.56.6."
        ),
    },
    "1.51.0": {
        # ✅ 7. 12. 2026 — při vydání 1.52.0 zůstává VERDICT_OK: na 1.51.0 nic nepřestává
        # fungovat (jen opakování alarmu občas za ~20 min místo 15).
        "prestava_fungovat": "nic",
        # ⭐ 2. 12. 2026 (majitel „vsechno to co tu je udelat“) — mez 5 min i pro alarm
        # nízké glykémie při VYPNUTÉM „dokola“, doprovodná upozornění tiše při hrajícím
        # alarmu, srozumitelné chyby Dexcomu, sjednocené názvy, přetečení karty.
        # Viz CHANGELOG-APK `## [1.51.0+71]`. ⛔ Výpočet dávky, IOB, prahy alarmů a ID
        # kanálů beze změny; schéma Drift a oprávnění beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔔 Alarm nízké glykémie po 5 minutách ztichne i při vypnutém „hraje dokola“ "
            "(upozornění zůstane v liště, za 15 min se ozve znovu); srozumitelné chyby "
            "Dexcomu, sjednocené názvy (pomalý inzulín, prostřik, upozornění). Výpočet dávky, "
            "IOB i prahy alarmů **beze změny** proti 1.50.0. Funguje s backendem ≥ 1.50.0; "
            "věta „účet je deaktivovaný“ až s backendem ≥ 1.56.6."
        ),
    },
    "1.50.0": {
        # ✅ 2. 12. 2026 — při vydání 1.51.0 zůstává VERDICT_OK: na 1.50.0 nic
        # nepřestává fungovat (jen alarm bez „dokola“ může hrát déle než 5 min).
        "prestava_fungovat": "nic",
        # ⭐ 26. 11. 2026 večer (majitel „ano 1.50.0“) — „hraje dokola“ hraje vlastní přehrávač
        # (zvuk budíku + vibrace), cizí upozornění ho nepřeruší; mez 5 min; nehraje-li
        # přehrávač ⇒ postaru přes kanál. Viz CHANGELOG-APK `## [1.50.0+70]`. ⛔ Výpočet dávky,
        # IOB, prahy alarmů a ID kanálů beze změny; schéma Drift a oprávnění beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔔 Alarm nízké glykémie s volbou „hraje dokola“ už nepřeruší upozornění jiné "
            "aplikace (hraje ho aplikace sama jako budík, nejvýš 5 minut). Výpočet dávky, "
            "IOB i prahy alarmů **beze změny** proti 1.49.1. Funguje s backendem ≥ 1.50.0; "
            "věta „účet je deaktivovaný“ až s backendem ≥ 1.56.6."
        ),
    },
    "1.49.1": {
        # ✅ 26. 11. 2026 večer — při vydání 1.50.0 zůstává VERDICT_OK: na 1.49.1 nic
        # nepřestává fungovat (jen „dokola“ umí přerušit cizí upozornění).
        "prestava_fungovat": "nic",
        # ⭐ 26. 11. 2026 — patch po KONTROLE-VYDANI-1.49.0 (V-1): alarm „hraje dokola“
        # po 5 min opravdu ztichne (zrušit + ukázat tiše); věta u Jednotek; po dobrovolné
        # deaktivaci bez karty „Byli jste odhlášeni“. Přesný obsah viz CHANGELOG-APK
        # `## [1.49.1+69]`. ⛔ Výpočet dávky, IOB, prahy alarmů a ID kanálů beze změny;
        # schéma Drift beze změny; oprávnění beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔔 Oprava: alarm nízké glykémie „hraje dokola“ po 5 minutách opravdu "
            "ztichne (upozornění zůstane v liště). Upřesněná věta u Jednotek, po "
            "dobrovolné deaktivaci účtu bez karty „Byli jste odhlášeni“. Výpočet dávky, "
            "IOB i prahy alarmů **beze změny** proti 1.49.0. Funguje s backendem ≥ 1.50.0; "
            "věta „účet je deaktivovaný“ až s backendem ≥ 1.56.6."
        ),
    },
    "1.49.0": {
        # ✅ 26. 11. 2026 — při vydání 1.49.1 zůstává VERDICT_OK: na 1.49.0 nic nepřestává
        # fungovat (jen „hraje dokola“ hraje do otevření místo nejvýš 5 min).
        "prestava_fungovat": "nic",
        # ⭐ 25. 11. 2026 — web 10. / 14. / 15. kolo: alarm nízké glykémie volitelně
        # dokola (výchozí VYPNUTO), panel synchronizace, texty značek telefonů,
        # Libre 3 Plus, hláška deaktivovaného účtu, LibreLinkUp 429. Přesný obsah
        # viz CHANGELOG-APK `## [1.49.0+68]`. ⛔ Výpočet dávky, IOB, prahy alarmů
        # a ID kanálů beze změny; schéma Drift beze změny; oprávnění beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔔 Volitelně alarm nízké glykémie dokola (výchozí vypnuto), panel "
            "„Synchronizace“ (co čeká na odeslání), sjednocené tipy pro telefony "
            "Xiaomi / Huawei / Honor / Oppo / Vivo, Libre 3 Plus v nabídce. "
            "Výpočet dávky, IOB i prahy alarmů **beze změny** proti 1.48.2. Funguje "
            "s backendem ≥ 1.50.0; věta „účet je deaktivovaný“ až s backendem ≥ 1.56.6 "
            "(se starším zůstane „špatné údaje“)."
        ),
    },
    "1.48.2": {
        # ✅ 25. 11. 2026 — při vydání 1.49.0 zůstává VERDICT_OK: na 1.48.2 nic
        # nepřestává fungovat (nové funkce jsou jen v 1.49.0).
        # ⭐ 24. 11. 2026 — FIND-3395: texty nastavení IOB nejmenují cizí
        # systémy řízení inzulinu. Přesný obsah viz CHANGELOG-APK
        # `## [1.48.2+66]`. ⛔ Hodnoty předvoleb, výpočet dávky, IOB a alarmy
        # beze změny; schéma Drift beze změny; oprávnění beze změny.
        "verdict": VERDICT_OK,
        "prestava_fungovat": "nic",
        "note": (
            "🌐 Texty: nastavení Aktivní inzulin (pokročilé) nejmenuje jiné "
            "systémy — „Výchozí (6 h)“, „Kratší (5 h)“. Hodnoty předvoleb, "
            "výpočet dávky, IOB i alarmy **beze změny** proti 1.48.1. Obsahuje "
            "vše z 1.48.1. Funguje s backendem ≥ 1.50.0; zásady ze serveru až "
            "s backendem ≥ 1.56.0."
        ),
    },
    "1.48.1": {
        # ✅ 24. 11. 2026 — při vydání 1.48.2 zůstává VERDICT_OK: 1.48.2 mění
        # jen popisky, na 1.48.1 nic nepřestává fungovat (brána G4c, varianta b).
        # ⭐ 19. 11. 2026 — G-6 po KONTROLE generálky 1–3: jen testy (smyšlené
        # e-maily na example.com), kód appky beze změny. Přesný obsah viz
        # CHANGELOG-APK `## [1.48.1+65]`. ⛔ Výpočet dávky, IOB a alarmy beze
        # změny; schéma Drift beze změny; oprávnění beze změny.
        "verdict": VERDICT_OK,
        "prestava_fungovat": "nic",
        "note": (
            "🧪 Jen testy: smyšlené e-maily v testech na vyhrazené doméně "
            "example.com (G-6). Kód appky, texty, výpočet dávky, IOB i alarmy "
            "**beze změny** proti 1.48.0. Obsahuje vše z 1.48.0. Funguje "
            "s backendem ≥ 1.50.0; zásady ze serveru až s backendem ≥ 1.56.0."
        ),
    },
    "1.48.0": {
        # ⭐ 19. 11. 2026 — texty sladěné s webem (BACKLOG „🌐 Návod
        # aplikace × web“). Přesný obsah viz CHANGELOG-APK `## [1.48.0+64]`.
        # ⛔ Výpočet dávky, IOB a podmínky / prahy / časování / kanály / ID
        # alarmů beze změny; schéma Drift beze změny; oprávnění beze změny.
        # ✅ 19. 11. 2026 — při vydání 1.48.1 zůstává VERDICT_OK: 1.48.1 mění
        # jen testy, na 1.48.0 nic nepřestává fungovat (brána G4c, varianta b).
        "verdict": VERDICT_OK,
        "prestava_fungovat": "nic",
        "note": (
            "🌐 Texty sladěné s webem a návodem: obrazovka **„Upozornění“** "
            "(dřív „Notifikace“), „Rychlý pokles“, „Glykémie pod prahem a "
            "klesá“, „Riziko hypoglykémie“ bez „(AI)“, párování Garmin píše "
            "„widget GlucoBite“, texty obrazovky Upozornění přeložené do "
            "en / sk. 🧹 Smazané mrtvé nastavení odkladu alarmu (žádná "
            "obrazovka ho nenastavovala). Obsahuje vše z 1.47.0. ⚖️ Výpočet "
            "dávky, IOB a prahy / texty alarmů **beze změny**. Funguje "
            "s backendem ≥ 1.50.0; zásady ze serveru až s backendem ≥ 1.56.0."
        ),
    },
    "1.47.0": {
        # ⭐ 17. 11. 2026 — dlouhý běh. Přesný obsah viz CHANGELOG-APK
        # `## [1.47.0+63]`. ⛔ Výpočet dávky, IOB, trend a prahy / texty
        # alarmů beze změny; schéma Drift beze změny; oprávnění beze změny.
        # 🟡 19. 11. 2026 — VERDICT_OK → VERDICT_OLDER_OK při vydání 1.48.0.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "funguje, ale texty se liší od webu a návodu (obrazovka „Notifikace“ místo „Upozornění“, „Rychlý sestup“ místo „Rychlý pokles“, „Riziko hypoglykémie (AI)“, párování Garmin píše „aplikace GlucoBite“) a část textů obrazovky Upozornění je jen česky; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "📜 **Zásady ochrany dat ze serveru** provozovatele (Nastavení → "
            "Zásady ochrany dat; se serverem < 1.56.0 appka řekne, že je "
            "server neposkytuje, a ukáže obecný záložní text). 🌐 Další texty "
            "přeložené do en / sk (česky beze změny; alarmy na pozadí zatím "
            "jen česky). 🎨 Kontrast ikony pera ve světlém režimu. 🔄 Stránka "
            "Syai se obnovuje. Obsahuje vše z 1.46.2. ⚖️ Výpočet dávky, IOB a "
            "prahy / texty alarmů **beze změny**. Funguje s backendem ≥ 1.50.0; "
            "zásady ze serveru až s backendem ≥ 1.56.0."
        ),
    },
    "1.46.2": {
        # ⭐ 17. 11. 2026 — oprava karty darování (majitel „klidne ale pojdme
        # vydat nove APK s tou opravou“). Přesný obsah viz CHANGELOG-APK
        # `## [1.46.2+62]`. ⛔ Výpočet dávky, IOB, trend a prahy / texty
        # alarmů beze změny; schéma Drift beze změny; oprávnění beze změny.
        # 🟡 17. 11. 2026 — VERDICT_OK → VERDICT_OLDER_OK při vydání 1.47.0.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "funguje, ale zásady ochrany dat ukazuje jen z textu v appce (ne ze serveru) a část textů je jen česky; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🐞 Karta **„Chcete pomoci výzkumu diabetu?“** samostatně pod "
            "kartou glykémie (v 1.46.1 přetékala a uřízla tlačítka i graf). "
            "🏷️ Obrazovka „Souhlasy se změnily“ ukazuje lidské názvy účelů "
            "darování. Obsahuje vše z 1.46.1. ⚖️ Výpočet dávky, IOB a prahy "
            "/ texty alarmů **beze změny**. Funguje s backendem ≥ 1.50.0; "
            "souhlas darování bez „NÁVRH“ přichází z backendu ≥ 1.55.2."
        ),
    },
    "1.46.1": {
        # ⭐ 16. 11. 2026 — RUN10 + darování (majitel 13. 11. „ano, body 1-4
        # souhlasim“, „udělej tu kartu na Přehledu presne jak pises“).
        # Přesný obsah viz CHANGELOG-APK `## [1.46.1+61]`. ⛔ Výpočet dávky,
        # IOB, trend a prahy / texty alarmů beze změny; schéma Drift beze
        # změny; oprávnění beze změny.
        # 🟡 17. 11. 2026 — VERDICT_OK → VERDICT_OLDER_OK při vydání 1.46.2.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "funguje, ale karta „Chcete pomoci výzkumu diabetu?“ (ukáže se jen tomu, kdo nedaruje) přetéká kartu glykémie a uřízne tlačítka i graf; obrazovka „Souhlasy se změnily“ ukazuje u darování technické klíče místo názvů; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🔬 **Darování dat** v Menu › Záznamy a data (odkaz v Nastavení "
            "zůstává), průvodce darováním bez plovoucího +, texty bez slova "
            "„NÁVRH“. 💬 Karta na Přehledu **„Chcete pomoci výzkumu "
            "diabetu?“** (24 h po prvním Přehledu, jen když server darování "
            "nabízí a člověk ho nemá). 📦 Odeslaný balíček bez Náhledu / "
            "Stáhnout / Smazat (server ho po odeslání maže) + období jen "
            "datem. 🧭 Cesty v textech „Menu → …“ místo „Nastavení → …“ "
            "(cs / en / sk). 🔌 Syai přes Health Connect šetrněji (S-2: "
            "v tichu čtení jen každé 3 min, S-3: limit volání 30 s, S-4: "
            "telefon bez čtení na pozadí to řekne místo tlačítka Povolit). "
            "Obsahuje vše z 1.46.0. ⚖️ Výpočet dávky, IOB a prahy / texty "
            "alarmů **beze změny**. Funguje s backendem ≥ 1.50.0; souhlas "
            "darování bez „NÁVRH“ a dokumenty 0.3.0 přicházejí z backendu "
            "≥ 1.55.2."
        ),
    },
    "1.46.0": {
        # ⭐ 11. 11. 2026 — SYAI-HC (Syai přes Health Connect; majitel
        # „pojdme do toho rovnou to spust a udelej“). Přesný obsah viz
        # CHANGELOG-APK `## [1.46.0+60]`. ⛔ Výpočet dávky, IOB, trend a
        # prahy / texty alarmů beze změny; schéma Drift beze změny.
        # 🟡 16. 11. 2026 — VERDICT_OK → VERDICT_OLDER_OK při vydání 1.46.1
        # (RUN10 + darování). ⚠️ Jen starší, ⛔ ne známá závada.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.55.x funguje, ale chybí jí úpravy darování z RUN10: darování jen v Nastavení (ne v Menu), u odeslaného balíčku nabízí Náhled / Stáhnout, které už nejdou (server balíček po odeslání maže), texty radí „Nastavení →“ místo „Menu →“ a Syai přes Health Connect čte častěji (v tichu každou minutu); jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🔌 **Syai přes Health Connect**: appka Syai posílá hodnoty přímo "
            "jen do AndroidAPS, GlucoBite je proto čte z Health Connect (jen "
            "záznamy appky Syai, každou minutu, i na pozadí; zpoždění Syai "
            "2–5 min). Hodnoty jdou stejnou cestou jako u ostatních senzorů "
            "(alarmy, server, hodinky, kalkulačka; stáří hlídá stávající brána "
            "15 min). Nová oprávnění Health Connect: čtení glukózy a čtení na "
            "pozadí. Obsahuje vše z 1.45.0 (Mám kód, Nahlásit problém, proužek "
            "nové verze serveru, zkouška alarmu, světlý režim). ⚖️ Výpočet "
            "dávky, IOB a prahy / texty alarmů **beze změny**. Funguje "
            "s backendem ≥ 1.50.0; proužek nové verze serveru potřebuje "
            "backend ≥ 1.55.0."
        ),
    },
    "1.45.0": {
        # ⭐ 10. 11. 2026 — RUN9 + RUN9b + RUN9c + RUN9d (větve run9*-2026-11).
        # Přesný obsah viz CHANGELOG-APK `## [1.45.0+59]`. ⛔ Výpočet dávky,
        # IOB a logika / prahy alarmů beze změny (zkouška alarmu se jako
        # alarm nezapíše); schéma Drift beze změny.
        # 🟡 11. 11. 2026 — VERDICT_OK → VERDICT_OLDER_OK při vydání 1.46.0
        # (SYAI-HC). ⚠️ Jen starší, ⛔ ne známá závada. U majitele
        # nenainstalováno (přeskočeno rovnou na 1.46.0).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.55.x funguje, ale chybí jí příjem Syai přes Health Connect: hodnoty ze senzoru Syai nepřijdou (appka Syai je posílá přímo jen do AndroidAPS); jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🔑 **Mám kód** u Zapomenutého hesla (ruční zadání kódu obnovy od "
            "správce nebo z e-mailu). 🆘 **Nahlásit problém** (technický "
            "balíček s celým náhledem, odešle jen uživatel). 📣 proužek "
            "„Vyšla nová verze serveru“ (vidí ho všichni v domácnosti). 🩺 "
            "upozornění u odkazu na report pro lékaře, když je adresa serveru "
            "soukromá (+ PDF přes prohlížeč). 🧪 **Vyzkoušet alarm nízké "
            "glykémie** (stejný kanál jako hypo alarm, nezapíše se jako "
            "alarm). 🎨 světlý režim i na zbylých obrazovkách + kontrast 3 "
            "míst (WCAG AA). 🪪 vlastní sestavení má vlastní ID aplikace "
            "z podpisového klíče. ⚖️ Výpočet dávky, IOB a prahy / texty "
            "alarmů **beze změny**. Funguje s backendem ≥ 1.50.0; proužek "
            "nové verze serveru potřebuje backend **1.55.0** (se starším se "
            "neukáže, nic se nezablokuje)."
        ),
    },
    "1.44.0": {
        # ⭐ 5. 11. 2026 — RUN8 + Den D (větev run8-2026-11, spojeno do main).
        # Přesný obsah viz CHANGELOG-APK `## [1.44.0+58]`. ⛔ Výpočet dávky,
        # IOB a prahy / texty alarmů beze změny; schéma Drift beze změny.
        # 🟡 10. 11. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.45.0 (RUN9, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.55.0 funguje, ale chybí jí RUN9: Mám kód u Zapomenutého hesla, Nahlásit problém, proužek nové verze serveru, upozornění u odkazu na report pro lékaře, zkouška alarmu nízké glykémie a světlý režim na zbylých obrazovkách; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🌗 **Světlý režim** (Nastavení › Tmavý / světlý / podle systému; "
            "výchozí tmavý, barvy alarmů a hypo / hyper čitelné ≥ 4,5 : 1). "
            "📓 ruční glykémii v Deníku jde **upravit / smazat** (s potvrzením, "
            "fronta i bez sítě). 🔬 darování dat: výchozí interval **1 den** "
            "(uložený interval dárce se nepřepisuje). 🗑️ po smazání účtu "
            "nabídka, co s daty jen v telefonu. 📷 QR kód serveru při "
            "přihlášení (jen https). 🇸🇰 texty serveru česky, 🩸 Dexcom "
            "diagnostika (429 ≠ „nepřihlášen“), U3 tlačítka bez rodu. "
            "⚖️ Výpočet dávky, IOB a prahy / texty alarmů **beze změny**. "
            "Funguje s backendem ≥ 1.50.0; úprava / smazání ruční glykémie "
            "potřebuje backend **1.54.2** (se starším se změna na server "
            "nedostane, nic se nezablokuje)."
        ),
    },
    "1.43.0": {
        # ⭐ 3. 11. 2026 — run6 (větev run6-2026-11). Přesný obsah viz
        # CHANGELOG-APK `## [1.43.0+57]`. ⛔ Výpočet dávky, IOB a prahy /
        # texty alarmů beze změny; ⭐ alarmová cesta ROZŠÍŘENA (R1-C Dexcom
        # přímo v telefonu, aditivně, server zůstává zálohou).
        # 🟡 5. 11. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.44.0 (RUN8, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny, R1-C zůstává).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.54.2 funguje, ale chybí jí RUN8: světlý režim, úprava a smazání ruční glykémie v Deníku, výchozí interval darování 1 den, nabídka po smazání účtu, QR kód serveru a čitelnější barvy v tmavém režimu; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🩸 **R1-C** Dexcom Share přímo v telefonu i na pozadí (jako "
            "Libre; server zůstává zálohou, tentýž bod se nezdvojí; odklad "
            "5 → 30 min jen když Dexcom odmítne údaje — K-F9D-1). ↩️ **K9** "
            "systémové Zpět zavře kartu dávky, ne stránku pod ní. 💉 poslední "
            "bolus pod IOB (jen zobrazení). 🔒 **N-4** neodeslaný senzor "
            "blokuje přepnutí účtu i serveru. ✉️ R3-9 „poslat ověřovací "
            "e-mail znovu“, N-7 věty prvního správce en / sk, N-3, NAL-3/4, "
            "R3-10/11/12, K-RUN3-5, K-R5V-1 (`tz.local`). ⚖️ Výpočet dávky, "
            "IOB a prahy / texty alarmů **beze změny**. Funguje s backendem "
            "≥ 1.50.0; tlačítko R3-9 a jazyk vět prvního správce potřebují "
            "backend **1.54.0** (starší ⇒ věta „nejde“, nic se nezablokuje)."
        ),
    },
    "1.42.0": {
        # ⭐ 31. 10. 2026 — run5 (větev run5-open-2026-10). Přesný obsah viz
        # CHANGELOG-APK `## [1.42.0+56]`. ⛔ Výpočet dávky, IOB a prahy /
        # kanály / intervaly alarmů beze změny; schéma Drift beze změny.
        # 🟡 3. 11. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.43.0 (run6, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta jako dřív: Dexcom na pozadí ze serveru).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.54.0 funguje, ale chybí jí run6: Dexcom přímo v telefonu na pozadí (Dexcom-only uživatel má noční alarmy dál jen přes server), systémové Zpět nad kartou dávky couvne stránku pod ní (K9), poslední bolus pod IOB, blokace přepnutí účtu s neodeslaným senzorem (N-4) a tlačítko znovu poslat ověřovací e-mail; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "📷 **RUN4-ZX** skener čárových kódů ZXing místo Google ML Kit "
            "(kód EAN 1:1, bez mikrofonu — K-R5-3). 🌍 **RUN4-TZ** upozornění "
            "na změnu časového pásma (pásmo z Androidu, TZ-N5/N6; stejný "
            "posun ⇒ potichu, N-1). 🔍 **RUN5-NAL** N2–N21 a N4 (Přehled po "
            "přihlášení), senzory per účet (N3), 🔢 desetinná čárka (N10), "
            "DK11 léčba hypo. 🔑 R3-8 nápověda k instalačnímu kódu (K-R5-4). "
            "⚖️ Výpočet dávky, IOB a alarmy **beze změny** (N2 jen věta). "
            "Funguje s backendem ≥ 1.50.0; backend 1.53.0 přidává pásmo "
            "pacienta (TZ-N1/N2) a čárku v textech karty dávky."
        ),
    },
    "1.41.0": {
        # ⭐ 30. 10. 2026 — run4 (větev run4-ns1-kdst1-2026-10; NS-1 znovu).
        # Přesný obsah viz CHANGELOG-APK `## [1.41.0+55]`. ⛔ Výpočet dávky,
        # IOB a prahy / kanály / intervaly alarmů beze změny; schéma Drift
        # beze změny.
        # 🟡 31. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.42.0 (run5, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.53.0 funguje, ale chybí jí run5: skener ZXing, upozornění na změnu pásma, opravy z návodu (N2–N21, N4 Přehled po přihlášení, senzory po přepnutí účtu) a desetinná čárka; jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "⚙️ **NS-1 znovu** (majitel *„odelej vsecko“*; v 1.40.0 K11 "
            "neprošlo): Nastavení po sjetí dolů už nemá obří prázdnou mezeru "
            "pod „Odhlásit se“ a při posunu nahoru nepřeskakuje ani "
            "neodskakuje — `NastaveniSeznam` = `SingleChildScrollView` + "
            "`Column` (dlaždice se při posunu nestaví znovu), spodní odsazení "
            "jen přesah tlačítka „+“. Menu beze změny. ⚖️ Výpočet dávky, IOB "
            "a alarmy **beze změny**. Funguje s backendem ≥ 1.50.0 jako "
            "1.40.0; backend 1.52.0 nic nového nevyžaduje."
        ),
    },
    "1.40.0": {
        # ⭐ 29. 10. 2026 — run3 (větev run3-sdileni-2026-10; K-RUN-1, NS-1,
        # R2-13…R2-17, VV-S7, A2). Přesný obsah viz CHANGELOG-APK
        # `## [1.40.0+54]`. ⛔ Výpočet dávky, IOB vzorec a prahy / kanály /
        # intervaly alarmů beze změny; K-RUN-1 = schválená změna VSTUPU IOB
        # (majitel 29. 10. „za me ano“); schéma Drift beze změny.
        # 🟡 30. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.41.0 (run4, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.52.0 funguje, ale chybí jí run4: v Nastavení jde po sjetí úplně dolů zajet do velké prázdné mezery pod Odhlásit se a při posunu zpět nahoru seznam přeskakuje a odskakuje (NS-1); jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "💉 **K-RUN-1** (majitel *„za me ano“*): sken pera pozná tutéž "
            "dávku i po přepnutí typu inzulinu v peru (stejné pero + stejné "
            "jednotky v okně ±90 s, typ se už neporovnává) ⇒ stará dávka se "
            "neuloží podruhé a IOB se nezdvojí; stará dávka si nechá svůj typ. "
            "⚙️ **NS-1** Nastavení bez efektu roztažení a poslední řádek nad "
            "„+“; ikona Nastavení i v liště Menu. 📤 R2-13 export řekne "
            "„neuložen“ / „nevíme“, když sdílení neskončilo uložením. 🔌 R2-14 "
            "nečitelná odložená fronta Syai = „nevíme“ a ⛔ nesmaže se potichu; "
            "R2-15 selhání dotazu Syai do DB se ukáže v diagnostice. 🔐 R2-16 "
            "MAC v logu Libre 3 jen maskovaně. 💍 VV-S7 appka řekne, když Oura "
            "na serveru není nastavená. 🇸🇰 R2-17 slovenské texty, U15 čárka "
            "v dalších místech UI (jen zobrazení), A2 záložní App Link host "
            "neutrální. ⚖️ Výpočet dávky, IOB vzorec a alarmy **beze změny**. "
            "Funguje s backendem ≥ 1.50.0 (VV-S7 čte modul `oura`, se starším "
            "serverem jako dřív); backend 1.51.0 nic nového nevyžaduje."
        ),
    },
    "1.39.0": {
        # ⭐ 29. 10. 2026 — run2b (větev run2b-registrace-domacnost-2026-10;
        # VV-R1 B registrace + pozvánky domácnosti, smazání účtu, R-1, MD-1…
        # MD-6). Přesný obsah viz CHANGELOG-APK `## [1.39.0+53]`. ⛔ Výpočet
        # dávky, IOB a prahy / kanály / intervaly alarmů beze změny; schéma
        # Drift beze změny.
        # 🟡 29. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.40.0 (run3, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.51.0 funguje, ale chybí jí run3: po přepnutí typu inzulinu v peru může sken pera starou dávku uložit podruhé s novým typem a IOB pak vyjde vyšší (K-RUN-1), Nastavení se při posunu roztahuje a poslední řádek leží pod tlačítkem + a Menu nemá ikonu Nastavení nahoře (NS-1), export ukáže hotovo i když se sdílení zavřelo bez uložení (R2-13), nečitelnou odloženou frontu Syai potichu nezapočítá a při smazání účtu smaže (R2-14), MAC senzoru Libre 3 jde do logu celá (R2-16), u Oury neřekne, že ji server nemá nastavenou (VV-S7 Oura věta); jinak výpočet dávky, IOB vzorec a alarmy fungují jako dřív"
        ),
        "note": (
            "🏠 **Pozvánky domácnosti** (VV-R1 B, majitel *„prosim B -> "
            "jednoznacne“*): registrace s kódem pozvánky (lidské věty chyb), "
            "správce vytvoří / sdílí / zruší pozvánku (kód se ukáže jen "
            "jednou), odkaz `glucobite://register` otevře registraci "
            "s předvyplněným kódem (⛔ server se nikdy nezmění sám). "
            "🗑️ Smazání účtu nejdřív řekne, co se smaže (neodeslané, "
            "karanténa, fronta Syai), a nabídne export. 🔴 **R-1:** "
            "upozornění id 41 („Syai neposílá“) s hysterezí 10 min "
            "(⛔ blikání; text, kanál ani id beze změny). 🟡 MD-1 žlutá věta "
            "jen když opravdu chodí jiný zdroj; MD-2 UID / sériové číslo "
            "senzoru majitele pryč z kódu; MD-3 diagnostika bez těla 422; "
            "MD-4 prahy rychlosti na 2 místa; MD-6 varování IOB i ve volbě "
            "CGM × glukometr; V-4 selhání zápisu Syai do DB se ukáže. ⚖️ Výpočet dávky, IOB a alarmy **beze "
            "změny**. ⭐ **Pozvánky vyžadují backend ≥ 1.50.0** "
            "(`modules.household_invites`); se starším serverem jsou "
            "pozvánky skryté a registrace funguje jako dřív. Jinak funguje "
            "s backendem ≥ 1.49.0 jako 1.38.0."
        ),
    },
    "1.38.0": {
        # ⭐ 28. 10. 2026 — run po vlně (větev run-po-vlne-2026-10; Syai
        # pojistky před SYAI-2 + drobnosti z KONTROLA-VLNA). Přesný obsah viz
        # CHANGELOG-APK `## [1.38.0+52]`. ⛔ Výpočet dávky, IOB a prahy /
        # kanály / intervaly alarmů beze změny; ZK-6 = schválená změna VSTUPU
        # (majitel 27. 10. „ZK6 jednoznacne opravit“); schéma Drift beze změny.
        # 🟡 29. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.39.0 (run2b, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.50.0 funguje, ale chybí jí run2b: neumí registraci s kódem pozvánky domácnosti ani správu pozvánek (VV-R1 B) a neotevře odkaz glucobite://register, upozornění id 41 „Syai neposílá“ nemá hysterezi a může blikat (R-1), žlutá věta o jiném zdroji se ukáže i bez něj (MD-1), smazání účtu bez upozornění, co se smaže, a bez nabídky exportu; jinak výpočet dávky, IOB a alarmy fungují jako dřív"
        ),
        "note": (
            "🔌 **Syai pojistky před SYAI-2**: fronta Syai se nesmaže, dokud "
            "měření nepotvrdí server i lokální databáze (V-1 až V-4); push "
            "Syai jen na server, který ve `version-info` hlásí "
            "`modules.cgm_syai` (B-2) — jinak hodnoty počkají ve frontě "
            "a v telefonu (⛔ nesmažou se); varování „odesílatel“ je jen "
            "informativní žluté (D-6); „žádný živý zdroj“ hlásí i pozadí "
            "(ZK-7). 🧮 **ZK-6** (schválil majitel): kalkulačka bere "
            "**nejnovější** hodnotu Syai (dřív až ~4,5 min pozadu) — vzorec "
            "beze změny. 💉 Varování karantény počítá jen rychlý inzulin, "
            "⛔ nikdy potichu (D-3, D-4, D-5); řádek zdroje glykémie podle "
            "zařízení (D-1, D-9). 🗣️ Lidská věta při chybném e-mailu (ZK-8), "
            "bez rodu „(a)“, desetinná čárka u mmol/L. ⚙️ ID aplikace a host "
            "App Linku z konfigurace sestavení (VV-B8, VV-B5; výchozí = "
            "dnešní). ⚖️ Výpočet dávky, IOB a alarmy **beze změny**. "
            "⭐ **Push Syai vyžaduje backend ≥ 1.49.0** (`cgm_syai`); se "
            "starším serverem hodnoty Syai počkají ve frontě, ⛔ alarmy "
            "fungují dál (čtou se v telefonu). Bez Syai funguje s backendem "
            "≥ 1.48.0 jako 1.37.0."
        ),
    },
    "1.37.0": {
        # ⭐ 27. 10. 2026 — velká vlna „Syai + R1 + Tvůj server“ (větev
        # vlna-syai-r1-server-2026-10; runbook
        # docs/RUNBOOK-VLNA-SYAI-R1-SERVER-2026-10-25.md). Přesný obsah viz
        # CHANGELOG-APK `## [1.37.0+51]`. ⛔ Výpočet dávky, vstupy dávky, IOB
        # a prahy / kanály / intervaly alarmů beze změny; Drift v14 → v15
        # (jen nová samostatná tabulka karantény).
        # 🟡 28. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.38.0 (run po vlně, brána G4c). ⚠️ Jen starší, ⛔ ne známá
        # závada (alarmová cesta beze změny).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.49.0 funguje, ale chybí jí run po vlně: se Syai může kalkulačka v popředí brát hodnotu až ~4,5 min starou (ZK-6), fronta Syai nemá pojistky V-1 až V-4 (mazání dílů bez potvrzení obou kurzorů) a push Syai posune kurzor i při odmítnutí serverem (B-2), varování karantény dávek počítá i bazál a odmítnuté dávky a při chybě čtení zmizí potichu (D-3, D-4), při chybném e-mailu na přihlášení ukáže syrovou chybu (ZK-8); jinak výpočet dávky, IOB a alarmy fungují jako dřív"
        ),
        "note": (
            "🔌 **Syai** jako další plnohodnotná volba senzoru vedle Libre / "
            "Dexcom (příjem z oficiální appky Syai, výchozí nezapnuto; ověření "
            "odesílatele jen varuje, hodnota se bere vždy). 📱 **Tvůj server**: "
            "adresa z konfigurace sestavení + pole „Server“ na přihlášení, "
            "identita účtu = server + id; aktualizace z 1.36.0 adresu převezme "
            "(⛔ odhlášení, ⛔ smazání dat). 🔴 **R1:** při výpadku sítě / "
            "serveru čte služba na pozadí CGM a alarmuje dál (Libre, Syai). "
            "📤 Neodeslané záznamy blokují změnu serveru / účtu; export, "
            "import, karanténa. ⚖️ Výpočet dávky, IOB a prahy alarmů **beze "
            "změny**. ⭐ **Vyžaduje backend ≥ 1.48.0** kvůli zdroji "
            "`syai_app` — starší server hodnoty Syai odmítne po položkách "
            "(`unknown_source`; zůstanou v telefonu, ⛔ nesmažou se) ⇒ "
            "**server dřív než APK**. Bez Syai funguje i s backendem ≥ 1.36.0 "
            "jako 1.36.0 (server bez `modules` ve `version-info` ⇒ appka se "
            "chová jako dřív)."
        ),
    },
    "1.36.0": {
        # ⭐ 25. 10. 2026 — F9-S „přijímací schránka“ (větev f9-schranka-2026-10;
        # kontrakt docs/open-source-master-public-2026-10-16/priprava/
        # F9-S-SCHRANKA-KONTRAKT-2026-10-25.md). Přesný obsah viz CHANGELOG-APK
        # `## [1.36.0+50]` (píše mobilní agent). ⛔ Výpočet dávky, IOB, alarmy,
        # služba na pozadí a schéma Drift beze změny.
        # 🟡 27. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.37.0 (vlna Syai + R1 + Tvůj server, brána G4c). ⚠️ Jen
        # starší, ⛔ ne známá závada (R1 výpadek je dnešní chování, ⛔ regrese).
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.48.0 funguje, ale chybí jí vlna Syai + R1 + Tvůj server: neumí senzor Syai, adresa serveru je v ní natvrdo (pole „Server“ ani ověření přes version-info nemá), při výpadku sítě nebo serveru, kdy obnova přihlášení selže, služba na pozadí CGM nepřečte a nealarmuje (R1), změnu účtu nehlídá proti neodeslaným záznamům a neumí jejich export / import; jinak výpočet dávky, IOB a alarmy fungují jako dřív"
        ),
        "note": (
            "📮 **Přijímací schránka** (F9-S): po jednorázovém souhlasu server "
            "balíčky odesílá do schránky sám; appka ukáže „odesláno <datum>“, "
            "tlačítko „Odeslat teď“, odvolání do schránky a stránku "
            "„Dokumenty k darování (NÁVRH)“; před výmazem účtu nabídne "
            "odvolání (K-F9-1). Na serveru výchozí **VYPNUTO** ⇒ appka řekne "
            "proč (DK11). S backendem < 1.47.0 tlačítka schránky neukáže. "
            "⚖️ Výpočet dávky, IOB a alarmy **beze změny**. ⭐ **Vyžaduje "
            "backend ≥ 1.36.0** (jako 1.35.0); schránka až s backendem **≥ 1.47.0**."
        ),
    },
    "1.35.0": {
        # ⭐ 23. 10. 2026 — F9 „darování dat“ (větev f9-darovani-dat-2026-10;
        # spec docs/open-source-master-public-2026-10-16/priprava/
        # F9-IMPLEMENTACNI-SPEC.md). Přesný obsah viz CHANGELOG-APK
        # `## [1.35.0+49]`. ⛔ Výpočet dávky, IOB, alarmy (podmínky / prahy /
        # ID kanálů / služba na pozadí) a schéma Drift beze změny.
        # 🟡 25. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.36.0 (F9-S, brána G4c). ⚠️ Jen starší, ⛔ ne známá závada.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.47.0 funguje, ale chybí jí F9-S: neukáže odeslání do přijímací schránky (stav „odesláno“, „Odeslat teď“, odvolání do schránky), dokumenty k darování ani nabídku odvolání před výmazem účtu; balíček ve stavu „sent“ ukáže jako neznámý; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": (
            "🧬 **Darování dat pro výzkum** (F9): Nastavení → „Darovat data "
            "pro výzkum“ — průvodce (účel, kategorie, náhled), stav balíčků, "
            "odvolací kód se uloží do telefonu. ⛔ Nic se neodesílá samo. "
            "Na serveru je darování **výchozí VYPNUTO** ⇒ appka řekne proč "
            "(DK11). S backendem < 1.46.0 napíše „server darování zatím "
            "nezná“ a jinak funguje normálně. ⚖️ Výpočet dávky, IOB a alarmy "
            "**beze změny**. ⭐ **Vyžaduje backend ≥ 1.36.0** (jako 1.34.0); "
            "darování až s backendem **≥ 1.46.0**."
            " ⚠️ Od 25. 10. (F9-S) starší vydání: chybí přijímací schránka "
            "a dokumenty k darování ⇒ ⭐ doporučeno APK **1.36.0**."
        ),
    },
    "1.34.0": {
        # ⭐ 19. 10. 2026 — U15 „rizika a drobnosti“ (větev
        # u15-rizika-drobnosti-2026-10). ❔ Psáno souběžně s mobilním agentem —
        # přesný obsah viz CHANGELOG-APK `## [1.34.0+48]`. ⛔ Výpočet dávky,
        # IOB, podmínky / prahy / ID kanálů alarmů a schéma Drift beze změny.
        # 🟡 23. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.35.0 (F9, brána G4c). ⚠️ Jen starší, ⛔ ne známá závada.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.46.0 funguje, ale chybí jí F9: darování dat pro výzkum (průvodce, stav balíčků, odvolací kód) v Nastavení není; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": (
            "🔴 **List pod „+“ se otevře vždy** (K-U10-1): dlaždice bez "
            "definice se přeskočí, Hypo je v listu vždy (nová pojistka; pád "
            "listu dřív reálně nehrozil, chyběla jen pojistka — K-U15-1).🔢 Desetinná čárka i v notifikaci rizikového okna "
            "a kontroly po jídle (K-U14-2, jen text). 🗣️ Tlačítka bez rodových "
            "tvarů (U3). ⚖️ Výpočet dávky, IOB a alarmy **beze změny**. "
            "⭐ **Vyžaduje backend ≥ 1.36.0** (jako 1.33.0)."
            " ⚠️ Od 23. 10. (F9) starší vydání: chybí darování dat pro výzkum ⇒ ⭐ doporučeno APK **1.35.0**."
        ),
    },
    "1.33.0": {
        # ⭐ 18. 10. 2026 večer — U14 (větev u14-zbytky-zkusebny-2026-10;
        # zbytky zkušebny U11; rozhodnutí majitele 18. 10. „E1 - A, E2 - A,
        # E3 - B, E4 - A, E5 - A, E6 - A, E7 - C"). ⛔ Výpočet dávky, IOB
        # a prahy alarmů beze změny; E3 B mění jen OPAKOVÁNÍ stávajícího
        # alarmu nízké glykémie (⛔ žádná nová úroveň).
        # ❔ Psáno souběžně s mobilním agentem podle rozhodnutí v BACKLOG
        # „🧹 U14" — přesný obsah viz CHANGELOG-APK `## [1.33.0+47]`;
        # minimální backend ověří koordinátor (tady ≥ 1.36.0 jako 1.32.0).
        # 🟡 19. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.34.0 (U15, brána G4c). ⚠️ Jen starší, ⛔ ne známá závada.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.43.0 funguje, ale chybí jí U15: pojistka listu pod „+“ pro dlaždici bez definice (K-U10-1; pád dnes reálně nehrozí, chybí jen pojistka — K-U15-1), dvě notifikace (rizikové okno, kontrola po jídle) mají desetinnou tečku místo čárky a tlačítka mají rodové tvary; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": (
            "🔔 **Notifikace vykají** (U14, E1 A; význam beze změny). "
            "🚨 **Texty alarmů** (E2 A): „nad X a stoupá“, „(práh X)“, "
            "desetinná čárka, české názvy kanálů notifikací — ⛔ kdy a jak "
            "alarm zazvoní, beze změny. 🔁 **Alarm nízké glykémie se opakuje "
            "à 15 min**, dokud je hodnota pod prahem (E3 B; ⛔ žádná nová "
            "„urgentní“ úroveň — appka je doplňková k appce senzoru). "
            "💉 **NFC sken do 30 min po ručním zápisu podobné dávky ⇒ dotaz "
            "„Je to tatáž dávka?“** (E4 A; ⛔ nic se nesloučí samo). "
            "🧪 Karta pacienta ukáže nejnovější **HbA1c** z obou úložišť (E5 A). "
            "☎️ Kontakt z konfigurace serveru (E6 A). 🎨 Vyšší **kontrast** "
            "(E7 C; vzhled jinak beze změny). ⚖️ Výpočet dávky, IOB a prahy "
            "alarmů **beze změny**. ⭐ **Vyžaduje backend ≥ 1.36.0**."
            " ⚠️ Od 19. 10. (U15) starší vydání: chybí pojistka listu pod „+“ (K-U10-1), desetinná čárka ve dvou notifikacích a tlačítka bez rodu ⇒ ⭐ doporučeno APK **1.34.0**."
        ),
    },
    "1.32.0": {
        # ⭐ 18. 10. 2026 — U12 (větev u12-opravy-zkusebna-2026-10; nálezy
        # zkušebny U11 B1–B17 a K-U11-1; rozhodnutí majitele 18. 10. „R1 - A,
        # R3 - A, R5 - A + B"). ⛔ Výpočet dávky, IOB, logika / prahy / texty
        # alarmů, AuthInterceptor a schéma lokální databáze beze změny.
        # ⭐ Vyžaduje backend ≥ 1.36.0; Oura při otevření a věta „databáze
        # potravin nedostupná“ až s ≥ 1.41.0 (starší = ticho jako dřív).
        # 🟡 18. 10. 2026 večer — přepsáno z VERDICT_OK na VERDICT_OLDER_OK
        # při vydání 1.33.0 (U14, brána G4c). ⭐ K-U11-1 je tu opravená ⇒
        # ⚠️ jen starší, ⛔ ne známá závada.
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": (
            "s backendem 1.42.0 funguje, ale chybí jí U14: vykání v notifikacích, nové texty alarmů („nad X a stoupá“, „(práh X)“, desetinná čárka, české názvy kanálů), opakování alarmu nízké glykémie à 15 min (alarm zazvoní jen jednou na překročení prahu), dotaz „Je to tatáž dávka?“ při NFC skenu po ručním zápisu (dvojí zápis téže dávky se nehlídá), HbA1c na kartě pacienta, kontakt ze serveru a vyšší kontrast; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": (
            "🔴 **Služba na pozadí konečně spustí svou smyčku** (U12, K-U11-1): "
            "anotace `@pragma('vm:entry-point')` na třídě `BackgroundCgmService` "
            "— Dart VM v release dřív odmítla `onStart` („must be annotated“) "
            "a alarmy / data na pozadí jely jen přes pojistku WorkManager "
            "à ~15 min; teď kontrola alarmů à 60 s a sync à 5 min (logika, "
            "prahy a texty alarmů **beze změny**; ⚠️ vyšší spotřeba baterie "
            "než dosud). ✍️ **„Zapsat dávku ručně“** na kartě dávky (bez pera): "
            "přijme návrh a otevře ruční zápis předvyplněný hodnotou „Na pero“ "
            "(⛔ nic se neuloží samo). 🩸 Pruh / notifikace „není přihlášený "
            "žádný senzor“ tvrdí „nefungují … ani alarmy“ jen bez hodnot za "
            "30 min (jinak žlutě „hodnoty jdou jen ze serveru“). 💍 Oura "
            "`sync-if-stale` při otevření appky (brzda 10 min, jen popředí) "
            "a přenačtení odznaku. 🥫 „Databáze potravin je teď nedostupná“ "
            "místo „Žádné výsledky“. Texty: diakritika v Exportu pro lékaře, "
            "„Platí ještě 2 dny“, EN nadpis „Overview“, čip stáří syncu v EN, "
            "konec průvodce a dialog před reportem podle volby, jedno „Přidat "
            "pero“, písmo 200 % v listu „+“, „Nepřipojeno“ místo „Používáte, "
            "ale…“. ⚖️ Výpočet dávky, IOB, logika a texty alarmů, sync a schéma "
            "lokální databáze **beze změny**. ⭐ **Vyžaduje backend ≥ 1.36.0**; "
            "Oura při otevření a věta o nedostupné databázi potravin až "
            "s backendem **≥ 1.41.0**."
            " ⚠️ Od 18. 10. večer (U14) starší vydání: chybí vykání v notifikacích, nové texty alarmů, opakování alarmu nízké glykémie à 15 min, dotaz na dvojí zápis dávky, HbA1c na kartě pacienta, kontakt ze serveru a vyšší kontrast ⇒ ⭐ doporučeno APK **1.33.0**."
        ),
    },
    "1.31.2": {
        # ⭐ 16. 10. 2026 noc — U10, vlastní pořadí a skrývání dlaždic pod „+“
        # (větev u10-poradi-plus-v2-2026-10;
        # docs/audit-overeni-2026-10-02/OPRAVY-U10.md). ⛔ Jen zobrazení:
        # co dlaždice dělají, výpočet dávky, IOB, logika a texty alarmů, sync,
        # background isolát a schéma lokální databáze beze změny.
        # ⭐ Vyžaduje backend ≥ 1.36.0; žlutý pruh až s ≥ 1.40.0 (beze změny).
        # 🟡 18. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.32.0 (U12, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.41.0 funguje, ale chybí jí U12: služba na pozadí nespustí svou smyčku (K-U11-1, potvrzeno na telefonu) — alarmy a data se na pozadí vyhodnocují jen při pojistce WorkManager à ~15 min (v Doze i déle), ne po 60 s / 5 min; bez NFC pera „Přijmout doporučení“ dávku nezapíše (chybí „Zapsat dávku ručně“); pruh a notifikace tvrdí „nefungují … ani alarmy“, i když hodnoty ze serveru chodí; Oura se při otevření appky nesynchronizuje; výpočet dávky a IOB fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🧩 **Vlastní pořadí a skrývání dlaždic pod „+“** (U10): "
            "podržení dlaždice (nebo tlačítko „Upravit“) zapne režim úprav — "
            "dlaždice se jemně rozklepou (při systémovém „omezit animace“ "
            "bez kývání, jen rámeček), přetažením nebo šipkami (přístupná "
            "alternativa) se mění pořadí, oko dlaždici skryje / zobrazí; "
            "🔴 **Hypo (rychlá pomoc) nejde skrýt**, jen přesunout (zámek). "
            "Tlačítka „Hotovo“ a „Obnovit výchozí“. Skryté dlaždice ⛔ "
            "nezmizí potichu — pod nabídkou řádek „Skryté dlaždice: N · "
            "Upravit“. Výchozí pořadí = pořadí před U8 + dlaždice U8 na konci; "
            "uloženo jen v telefonu (při přepnutí účtu se smaže); jednorázový "
            "tip při prvním otevření „+“. Obsah 1.31.1 beze změny. ⚖️ Co "
            "dlaždice dělají, výpočet dávky, IOB, logika a texty alarmů, sync "
            "a schéma lokální databáze **beze změny**. ⭐ **Vyžaduje backend "
            "≥ 1.36.0**; žlutý pruh „vyprší za X dní“ až s backendem "
            "**≥ 1.40.0**."
            " ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.31.1": {
        # ⭐ 16. 10. 2026 večer — U9-F1, malá opravná dávka (větev
        # u9-f1-drobnosti-2026-10; docs/audit-overeni-2026-10-02/OPRAVY-U9.md
        # oddíl „U9-F1"). ⛔ Výpočet dávky, IOB, logika a texty alarmů, sync,
        # background isolát a schéma lokální databáze beze změny.
        # ⭐ Vyžaduje backend ≥ 1.36.0; žlutý pruh až s ≥ 1.40.0 (beze změny).
        # 🟡 16. 10. 2026 noc — přepsáno z VERDICT_OK na VERDICT_OLDER_OK
        # při vydání 1.31.2 (U10, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.40.1 funguje, chybí jen vlastní pořadí dlaždic pod „+“ (U10): dlaždice nejdou přeskládat ani skrýt, pořadí je pevné jako v 1.31.0; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🔎 **Pravdivý text o tom, co jde do ChatGPT** (U9-F1, K-U8-2): "
            "Nastavení, uvítání asistenta a úvod „Jídla s AI“ nově říkají, že "
            "v režimu „Jídlo s AI“ dostane ChatGPT i **názvy jídel z katalogu** "
            "(jen názvy, nejvýš 200) — nikdy glykémie, dávky ani sacharidy "
            "z katalogu (co appka posílá, se ⛔ nezměnilo). 🍪 **Přihlášení "
            "v popředí se nezahodí** (K-U9-2): když telefon refresh cookie "
            "po 30 dnech od přihlášení sám zahodí, i když server platnost "
            "posunul, obnova v popředí pošle uložené zrcadlo z bezpečného "
            "úložiště (totéž, co používá pozadí) ⇒ ⛔ zbytečné odhlášení po "
            "30+ dnech bez otevření appky; po odhlášení se nic neposílá. "
            "Obsah 1.31.0 (U9 + U8) beze změny. ⚖️ Výpočet dávky, IOB, logika "
            "a texty alarmů, sync a schéma lokální databáze **beze změny**. "
            "⭐ **Vyžaduje backend ≥ 1.36.0**; žlutý pruh „vyprší za X dní“ až "
            "s backendem **≥ 1.40.0**. "
            "⚠️ Od 16. 10. noc (U10) starší vydání: dlaždice pod „+“ nejdou přeskládat ani skrýt ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.31.0": {
        # ⭐ 16. 10. 2026 — U9, oprava přihlášení po incidentu 16. 10. (větev
        # u9-prihlaseni-prodluzovani-2026-10;
        # docs/audit-overeni-2026-10-02/OPRAVY-U9.md). Obsahuje i celé U8
        # (1.30.0+42 se nevydalo). ⛔ Výpočet dávky, IOB, logika a texty
        # alarmů, sync a schéma lokální databáze beze změny.
        # ⭐ Vyžaduje backend ≥ 1.36.0; datum platnosti přihlášení (žlutý
        # pruh) až s ≥ 1.40.0.
        # 🟡 16. 10. 2026 večer — přepsáno z VERDICT_OK na VERDICT_OLDER_OK
        # při vydání 1.31.1 (U9-F1, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.40.1 funguje, ale chybí jí U9-F1: text v Nastavení a v uvítání asistenta tvrdí, že do ChatGPT jde jen text a fotka, a úvod „Jídla s AI“ nezmiňuje, že ChatGPT dostane i názvy jídel z katalogu (posílá je i tahle verze); když telefon refresh cookie po 30 dnech od přihlášení sám zahodí, obnova v popředí ji nenahradí zrcadlem a po 30+ dnech bez otevření appky ji může odhlásit, i když pozadí přihlášení drží; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🔑 **Přihlášení k serveru nevyprší potichu** (U9, incident 16. 10.): "
            "s backendem **≥ 1.40.0** si appka pamatuje, do kdy přihlášení "
            "platí (`refresh_expires_at`), a **14 dní předem** ukáže na "
            "Přehledu žlutý pruh „Přihlášení k serveru vyprší za X dní — "
            "přihlaste se prosím znovu“ s tlačítkem rovnou na přihlášení (po "
            "něm zpět, data zůstávají). Červený pruh „Aplikace není přihlášená "
            "k serveru…“ vede nově na **přihlášení** (dřív na stránku senzoru). "
            "Když server na pozadí obnovu přihlášení 2× odmítne, telefon "
            "ukáže **jednu** notifikaci „GlucoBite: odhlášeno od serveru — "
            "alarmy na pozadí nefungují“ (kanál „Odhlášení z účtu“, ⛔ ne "
            "kanál hypo alarmu) s klepnutím na přihlášení. Obsahuje i celé "
            "U8 (jídlo bez katalogu, 🤖 jídlo s AI, hledání bez diakritiky) — "
            "1.30.0 se nevydalo. ⚖️ Výpočet dávky, IOB, logika a texty alarmů, "
            "sync a schéma lokální databáze **beze změny**. ⭐ **Vyžaduje "
            "backend ≥ 1.36.0**; žlutý pruh až s backendem **≥ 1.40.0** (se "
            "starším datum neznáme ⇒ pruh se neukáže, nic se nevymýšlí); "
            "uložení jídla z AI se štítkem AI až s **≥ 1.38.0**. "
            "⚠️ Od 16. 10. večer (U9-F1) starší vydání: nepravdivý text o tom, co jde do ChatGPT (chybí zmínka o názvech jídel z katalogu), a refresh cookie zahozená telefonem se v popředí nenahradí zrcadlem ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.30.0": {
        # ⭐ 16. 10. 2026 — U8, jídlo jedním tlačítkem (větev
        # u8-ai-jidlo-2026-10; docs/audit-overeni-2026-10-02/OPRAVY-U8.md).
        # ⛔ Výpočet dávky, IOB, alarmy, sync a schéma lokální databáze beze
        # změny — kalkulačka dostane jedno číslo sacharidů jako dnes.
        # ⭐ Vyžaduje backend ≥ 1.36.0; uložení jídla z AI do katalogu se
        # štítkem AI (`POST /meals/import?source=ai`) až s ≥ 1.38.0.
        # 🟡 16. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.31.0 (U9, brána G4c). ⛔ 1.30.0+42 bylo postaveno
        # 16. 10. 12:08, ale nikdy nevydáno (stejně jako 1.27.0).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "⛔ nikdy nevydáno (postaveno 16. 10. 12:08, obsah jde ven v 1.31.0); s backendem 1.40.0 by fungovala, ale chybí jí U9: nevaruje 14 dní předem, že přihlášení k serveru vyprší, červený pruh „není přihlášená k serveru“ vede na stránku senzoru místo přihlášení a odhlášení zjištěné na pozadí neohlásí notifikací; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🍽️ **Jídlo jedním tlačítkem** (U8): „+“ → **Jídlo bez katalogu** "
            "(U8-0) — sacharidy celkem ručně (povinné), název / porce "
            "volitelně ⇒ záznam jídla a karta dávky; uložení do katalogu "
            "výchozí NE. „+“ → **🤖 Jídlo s AI** (U8-1) — popis nebo fotka "
            "pro asistenta (Sign in with ChatGPT) ⇒ **povinná kontrola "
            "sacharidů** (bez „Sacharidy souhlasí“ se karta dávky neotevře) "
            "⇒ karta dávky s řádkem „🍽️ Sacharidy: odhad AI, potvrzeno vámi“; "
            "„Uložit do katalogu na příště“ předvyplněno ANO "
            "(`POST /meals/import?source=ai`); bez ChatGPT / sítě / při chybě "
            "věta proč a „Zadat sacharidy ručně“ (DK11). 🔎 Nejdřív hledání "
            "v katalogu (U8-2) — podobný název **bez diakritiky** a slova "
            "v libovolném pořadí (i v rychlém přidání); AI dostane navíc "
            "**jen názvy jídel z katalogu** (nejvýš 200) a appka shodu ověří "
            "(U8-3). ⚖️ Výpočet dávky, IOB, alarmy, sync a schéma lokální "
            "databáze **beze změny** (kalkulačka dostane jedno číslo "
            "sacharidů jako dřív). ⭐ **Vyžaduje backend ≥ 1.36.0**; uložení "
            "jídla z AI do katalogu se štítkem AI až s backendem **≥ 1.38.0** "
            "— se starším se uloží bez štítku AI (jako běžný import), "
            "případně ho server odmítne a jídlo se zapíše bez katalogu "
            "s větou proč. "
            "⛔ **Nikdy nevydáno** (postaveno 16. 10. 12:08, SHA "
            "`808BB736A3ADF4FD`) — obsah jde ven v **1.31.0** spolu s U9 "
            "⇒ ⭐ doporučeno APK **1.31.0**. "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.29.2": {
        # ⭐ 15. 10. 2026 — U7 provozní opravy (větev
        # u7-provozni-opravy-2026-10). ⛔ Výpočet dávky, IOB, alarmy, sync
        # a schéma lokální databáze beze změny. U7-1: sken EAN při 503
        # `off_rate_limited` (vlastní omezovač Open Food Facts na serveru)
        # ukáže vlastní větu + „Zadat ručně"; U7-3 (PA-4): „Zkusit znovu"
        # u výměny pera odečte stejnou zásobu jako první pokus.
        # ⭐ Vyžaduje backend ≥ 1.36.0; věta o přetížení až s ≥ 1.39.0.
        # 🟡 16. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.30.0 (U8, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.39.0 funguje, ale chybí jí U8: pod „+“ není Jídlo bez katalogu (sacharidy ručně) ani 🤖 Jídlo s AI (popis / fotka → kontrola sacharidů → karta dávky s řádkem „odhad AI, potvrzeno vámi“), appka nenabídne podobné jídlo z katalogu a rychlé přidání nehledá bez diakritiky ani se slovy v libovolném pořadí; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🛠️ **Provozní opravy** (U7): 🏷️ sken čárového kódu, když je "
            "databáze výrobků přetížená (server odpoví 503 `off_rate_limited`; "
            "od U7-1b stejně i 503 `off_unavailable`, když Open Food Facts sám "
            "neodpověděl), "
            "řekne „Databáze výrobků je teď přetížená. Zkuste to prosím za "
            "minutu, nebo zadejte hodnoty ručně.“ a nabídne **Zadat ručně** "
            "(⛔ ne „nenalezeno“ ani „bez spojení“; výrobek uložený v telefonu "
            "se ukáže s datem jako dřív). 💉 „Zkusit znovu“ po selhaném odečtu "
            "náplně ze zásob odečte **stejnou zásobu** jako první pokus (PA-4; "
            "dřív po změně seznamu zásob server odmítl, 409). Obsah 1.29.1 beze "
            "změny. ⚖️ Výpočet dávky, IOB, alarmy, sync a schéma lokální "
            "databáze **beze změny**. ⭐ **Vyžaduje backend ≥ 1.36.0**; věta "
            "o přetížené databázi výrobků až s backendem **≥ 1.39.0** (starší "
            "backend omezovač skenu nemá — sken se chová jako v 1.29.1). "
            "⚠️ Od vydání 1.30.0 (16. 10., U8) starší vydání: chybí jídlo bez "
            "katalogu a 🤖 jídlo s AI pod „+“, nabídka podobného jídla "
            "z katalogu a hledání bez diakritiky v rychlém přidání "
            "⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.29.1": {
        # ⭐ 13. 10. 2026 večer — U6-F2, oprava zobrazení karty dávky (větev
        # u6-f2-tlacitko-rozpisu-2026-10; commit 12adde1f). Nález majitele
        # 13. 10. 21:24 (snímek obrazovky APK 1.29.0, tmavé téma).
        # ⛔ Výpočet dávky, IOB, alarmy, sync a schéma lokální databáze beze
        # změny; jen vzhled tlačítka a text hodnoty řádku rozpisu. ⭐ Vyžaduje
        # backend ≥ 1.36.0; texty karty ze serveru s vykáním až s ≥ 1.38.1
        # (stejně jako 1.29.0).
        # 🟡 15. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při
        # vydání 1.29.2 (U7, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.39.0 funguje, ale chybí jí U7: když je databáze výrobků přetížená (server odpoví 503 „off_rate_limited“ nebo „off_unavailable“ — Open Food Facts sám neodpověděl, U7-1b), sken čárového kódu ukáže „Bez spojení se serverem — produkt … v telefonu uložený není“ místo věty „Databáze výrobků je teď přetížená … zadejte hodnoty ručně“ (akce Zadat ručně tam je); „Zkusit znovu“ u výměny pera po změně seznamu zásob náplň neodečte (PA-4); výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🎨 **Oprava zobrazení karty dávky** (U6-F2): tlačítko „Zobrazit / "
            "Skrýt výpočet“ je **vidět** — v 1.29.0 splývalo s kartou (barva "
            "akcentu na pozadí v barvě akcentu, kontrast 1 : 1; klepnutí fungovalo); "
            "teď obrysové tlačítko v barvě `onPrimaryContainer` (kontrast "
            "≥ 4,5 : 1 u všech akcentů). Řádek rozpisu (korekce, trend, aktivní "
            "inzulín, pojistka) s nulovou hodnotou ukáže „0.0“ místo „+-0.0“; "
            "nenulové hodnoty beze změny. Obsah 1.29.0 (U6) beze změny. "
            "⚖️ Výpočet dávky, IOB, alarmy, sync a schéma lokální databáze "
            "**beze změny** (jen zobrazení). ⭐ **Vyžaduje backend ≥ 1.36.0**; "
            "texty karty dávky, které posílá server, vykají s diakritikou až "
            "s backendem **≥ 1.38.1**. "
            "⚠️ Od vydání 1.29.2 (15. 10., U7) starší vydání: při přetížené "
            "databázi výrobků sken hlásí „bez spojení“ místo „zkuste za minutu“ "
            "a „Zkusit znovu“ u výměny pera může zásobu neodečíst ⇒ ⭐ doporučeno "
            "APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.29.0": {
        # ⭐ 13. 10. 2026 — U6, opravy po testu U5 + fotky pro asistenta +
        # texty karty dávky (větev u6-asistent-foto-texty-2026-10; commity
        # 3635a854 U6-1..4, 8e4b64bb U6-5, b3a174ac U6-6, 95e694d2 U6-7).
        # ⛔ Výpočet dávky, IOB, alarmy, sync a schéma lokální databáze beze
        # změny; U6-6 a U6-7 mění jen texty / zobrazení karty dávky.
        # ⭐ Vyžaduje backend ≥ 1.36.0; texty karty dávky ze serveru vykají
        # s diakritikou až s backendem ≥ 1.38.1.
        # 🟡 13. 10. 2026 večer — přepsáno z VERDICT_OK na VERDICT_OLDER_OK
        # při vydání 1.29.1 (U6-F2, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.38.1 funguje, ale chybí jí U6-F2: tlačítko „Zobrazit / Skrýt výpočet“ na kartě dávky není vidět (splývá s kartou, kontrast 1 : 1; klepnutí ale funguje — rozpis jde rozbalit naslepo nebo zapnout v Nastavení) a řádek rozpisu s nulovou hodnotou ukazuje „+-0.0“ místo „0.0“; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🛠️ **Opravy po testu U5 + 📷 fotky pro asistenta + 🗣️ texty "
            "karty dávky** (U6): plovoucí „+“ dole se schová s klávesnicí "
            "a podstránky katalogu / asistenta (vč. hledání jídla v rychlém "
            "přidání) jdou přes celou obrazovku (U6-1, U6-2); logo ChatGPT "
            "bez deformace (U6-2); limit asistenta **300 dotazů / 24 h** "
            "(U6-3, dřív 50); ⭐ instrukce pro ChatGPT **bez diagnózy** "
            "(U6-4 = oprava K-U5-1 — dřív zmiňovaly diabetes 1. typu "
            "a inzulín). 📷 Asistent přijme fotku (U6-5): etiketa z obalu nebo "
            "jídlo na talíři (dopta se na porci, odhad vždy „(odhad)“); "
            "fotka JPEG / PNG / WEBP / GIF přímo, ostatní (HEIC, BMP, "
            "animované) převedené na PNG; nejvýš 1,5 MB, jen v paměti a jen "
            "v jednom dotazu "
            "(⛔ nikam se neukládá). AI vidí jen text, který člověk napíše, "
            "a fotku, kterou sám přiloží (jen jídlo nebo obal) — ⛔ nikdy "
            "glykémie, dávky ani alarmy. 🗣️ Texty karty dávky vykají "
            "a mají diakritiku (U6-6, karta i záložní texty API klienta); "
            "rozpis výpočtu na kartě dávky jde sbalit — „Zobrazit / Skrýt "
            "výpočet“, v Nastavení přepínač (výchozí skryto); velké číslo, "
            "„Na pero“ a všechna upozornění a pojistky jsou vidět vždy "
            "(U6-7). ⚖️ Výpočet dávky, IOB, alarmy, sync a schéma lokální "
            "databáze **beze změny** (jen texty a zobrazení). ⭐ **Vyžaduje "
            "backend ≥ 1.36.0**; texty karty dávky, které posílá server, "
            "vykají s diakritikou až s backendem **≥ 1.38.1** — se starším "
            "karta ukáže staré texty serveru (tykání, bez diakritiky), "
            "upozornění na strop aktivního inzulinu se pozná u starého "
            "i nového textu; výpočet stejný. "
            "⚠️ Od vydání 1.29.1 (13. 10. večer, U6-F2) starší vydání: "
            "tlačítko „Zobrazit / Skrýt výpočet“ není vidět, nula v řádku "
            "rozpisu jako „+-0.0“ ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.28.0": {
        # ⭐ 11. 10. 2026 — U5, AI asistent katalogu přes „Sign in with
        # ChatGPT" (větev u5-ai-asistent-2026-10; commity 550380f3, 56f0798d,
        # 1768a8b2, 4e68b803; backend U5-1 51ab7da3). U5-8 (štítek ve výběru
        # jídla pro kalkulačku) ⛔ zrušen rozhodnutím majitele.
        # ⛔ Výpočet dávky, IOB, alarmy a karta dávky beze změny. Sync jen
        # `source: 'manual'` v PUT úpravy jídla katalogu (potvrzení AI položky).
        # ⭐ Vyžaduje backend ≥ 1.36.0; původ AI a potvrzení až s ≥ 1.38.0.
        # 🟡 13. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.29.0 (U6, brána G4c). Věta „AI vidí jen název potraviny a porci“
        # opravena na pravdivou (K-U5-1: instrukce 1.28.0 zmiňovaly diabetes).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.38.1 funguje, ale chybí jí U6: instrukce pro ChatGPT zmiňují diabetes 1. typu a inzulín (K-U5-1, opraveno v 1.29.0), asistent nepřijme fotku (etiketa / jídlo na talíři), limit asistenta je 50 dotazů / 24 h (v 1.29.0 300), plovoucí „+“ dole zakrývá pole a tlačítka a plave nad klávesnicí, logo v uvítání je roztažené, texty karty dávky z telefonu tykají a jsou bez diakritiky a rozpis výpočtu nejde sbalit; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🤖 **AI asistent katalogu přes „Sign in with ChatGPT“** (U5): "
            "přihlášení / odhlášení v Nastavení (tlačítko „Continue with "
            "ChatGPT“, PKCE, tokeny OpenAI jen v telefonu — ⛔ nikdy na náš "
            "server ani do logů); Katalog jídel → „Zeptat se ChatGPT“ ⇒ návrh "
            "položek jde **jen do náhledu importu**, nic se neuloží bez "
            "potvrzení; AI dostane text, který člověk napíše (⛔ dávky, "
            "glykémie, alarmy) — ⚠️ ale instrukce asistenta v 1.28.0 zmiňují "
            "diabetes 1. typu a inzulín (K-U5-1, opraveno v 1.29.0); "
            "limit **50 dotazů / 24 h**, web search, když "
            "ho účet dovolí. 🏷️ Štítek „makroživiny odhadnuté nebo nalezené "
            "pomocí AI“ **jen u jídla samotného** (katalog, detail, náhled "
            "importu; ⛔ ne ve výběru jídla pro kalkulačku — U5-8 zrušen); "
            "zmizí po „Potvrdit hodnoty“ nebo po úpravě makroživin "
            "(`source` `ai` → `manual`, PUT přes frontu). ⚖️ Výpočet dávky, "
            "IOB, alarmy a karta dávky **beze změny**; schéma lokální databáze "
            "beze změny. ⭐ **Vyžaduje backend ≥ 1.36.0**; původ AI "
            "(`POST /meals/import?source=ai`) a potvrzení (`PUT /meals/{id}` "
            "`source: 'manual'`) až s backendem **≥ 1.38.0** — se starším se "
            "návrh AI uloží jako běžný import (bez štítku AI) a potvrzení se "
            "ignoruje; asistent sám funguje. "
            "⚠️ Od vydání 1.29.0 (13. 10., U6) starší vydání: instrukce zmiňují "
            "diabetes (K-U5-1), chybí fotky pro asistenta, limit 300 / 24 h, "
            "opravy „+“ a loga a texty karty dávky s vykáním ⇒ ⭐ doporučeno "
            "APK **1.29.0**. ⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení "
            "karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.27.0": {
        # ⭐ 11. 10. 2026 — U4, vykání a katalog (větev
        # u4-vykani-katalog-2026-10; commity 5597b487, e4f02767).
        # ⛔ Výpočet dávky, IOB, alarmy, sync a karta dávky beze změny; žádný
        # nový endpoint ani pole. ⭐ Vyžaduje backend ≥ 1.36.0 (stejně jako
        # 1.26.0).
        # 🟡 11. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.28.0 (U5, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.38.0 funguje, ale chybí jí U5: není AI asistent katalogu (přihlášení „Sign in with ChatGPT“ v Nastavení, „Zeptat se ChatGPT“ v Katalogu jídel), položky navržené AI nemají štítek „makroživiny odhadnuté nebo nalezené pomocí AI“ a nejde je „Potvrdit hodnoty“ — import katalogu přes soubor / prompt (U4-K) funguje dál; výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🗣️ **Vykání dokončeno i mimo ARB** — připomínky dávky a výměny "
            "náplně, Garmin, Statistiky inzulinu, profil, karta náběhu IOB, "
            "souhlasy, senzor Dexcom, export (U4); ⭐ text připomínky dávky "
            "se změnil ⇒ po instalaci se připomínky **jednou přenasadí** "
            "(`specVersion` `u4-vykani-1`); karta ISF s diakritikou; 🌐 data "
            "podle jazyka; 🌙 tlumená šedá v tmavém režimu čitelná "
            "(`onSurfaceVariant`). 🤖 **Prompt pro AI v importu katalogu** "
            "(U4-K): odpověď jako blok kódu `json`, neověřitelné jídlo AI "
            "odhadne a označí „(odhad)“ v názvu ⇒ v náhledu žluté varování "
            "`odhad_ai`; import přečte JSON i z odpovědi s blokem a textem "
            "okolo (validace beze změny). ⚖️ Výpočet dávky, IOB, alarmy (texty "
            "alarmů beze změny), karta dávky a sync **beze změny**; žádný nový "
            "endpoint ani pole. ⭐ **Vyžaduje backend ≥ 1.36.0**; důvod "
            "nenabídnutí plně až s backendem **≥ 1.37.8**; „Zmrzlina 404“ "
            "(F1-2) až s backendem **≥ 1.37.9**. "
            "⚠️ Od vydání 1.28.0 (11. 10., U5) starší vydání: chybí AI asistent "
            "katalogu přes „Sign in with ChatGPT“ a štítek / potvrzení položek "
            "od AI ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.26.0": {
        # ⭐ 8. 10. 2026 — U3, mobilní drobnosti (větev
        # u3-mobil-drobnosti-2026-10; commity 94f9e755, 05594bb2, 8bfa99ee).
        # ⛔ Výpočet dávky, IOB, alarmy a sync beze změny; žádný nový endpoint
        # ani pole. ⭐ Vyžaduje backend ≥ 1.36.0 (stejně jako 1.25.1).
        # 🟡 11. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.27.0 (U4, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.37.9 funguje, ale chybí jí U4: část textů mimo ARB (připomínky dávky a výměny náplně, Garmin, Statistiky inzulinu, profil, karta náběhu IOB, souhlasy) dál tyká, karta ISF je bez diakritiky, některá data nejsou podle jazyka, tlumená šedá v tmavém režimu je stejně výrazná jako hlavní text, a prompt pro AI v importu katalogu neoznačuje odhady „(odhad)“ ani nepřečte JSON z odpovědi s textem okolo (U4-K) — výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🩸 **Ruční glykémie v Deníku** — jen zobrazení (čas, hodnota, "
            "„ruční měření“); ťuknutí řekne, proč ji zatím nejde upravit ani "
            "smazat, a stav odeslání (U3-1, DK11); ✏️ překlepy v textech "
            "(PA-7, nápověda jména „Jan / Novák“, „John / Doe“ — U3-2); "
            "🌐 texty podle jazyka — průvodce perem, dávka pod jídlem v Deníku, "
            "Statistiky bez dvojitého % v pruhu „Čas v rozmezí“, den nasazení "
            "senzoru (PA-5 / PA-6, U3-3); 🌙 poslední natvrdo šedé texty čitelné "
            "v tmavém režimu (U3-4); 🗣️ appka **vyká** — cs 79 a sk 93 textů "
            "v množném čísle bez rodu, obrazovka zápisu ruční glykémie z ARB "
            "(U3-5). ⚖️ Výpočet dávky, IOB, alarmy (texty alarmů beze změny) "
            "a sync **beze změny**; žádný nový endpoint ani pole. ⭐ **Vyžaduje "
            "backend ≥ 1.36.0**; důvod nenabídnutí plně až s backendem "
            "**≥ 1.37.8**; „Zmrzlina 404“ (F1-2) až s backendem **≥ 1.37.9**. "
            "⚠️ Od vydání 1.27.0 (11. 10., U4) starší vydání: chybí vykání "
            "mimo ARB, data podle jazyka, tlumená šedá v tmavém režimu a prompt "
            "pro AI v importu katalogu (U4-K) ⇒ ⭐ doporučeno APK **1.27.0**. "
            "⚠️ Od 11. 10. (U5) chybí i AI asistent katalogu ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.25.1": {
        # ⭐ 7. 10. 2026 — U2-F1, opravy po instalaci 1.25.0 u majitele
        # (docs/audit-overeni-2026-10-02/OPRAVY-U2-F1.md, větev
        # u2-f1-opravy-2026-10). ⛔ Výpočet dávky, IOB a alarmy beze změny
        # (F1-1 / F1-6 jen barvy textu).
        # ⭐ Vyžaduje backend ≥ 1.36.0 (stejně jako 1.25.0); důvod nenabídnutí
        # „Z historie“ (U2-1) plně až s backendem ≥ 1.37.8.
        # 🟡 8. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.26.0 (U3, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.37.9 funguje, ale chybí jí drobnosti U3: ruční glykémie se v Deníku neukazuje (U3-1), zůstaly překlepy v textech a nevhodný příklad jména v nápovědě (U3-2), část textů zůstane česky i v angličtině / slovenštině a Statistiky píšou procento v pruhu „Čas v rozmezí“ dvakrát (U3-3), tři natvrdo šedé texty jsou v tmavém režimu špatně čitelné (U3-4), appka místy tyká (U3-5) — výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🌙 **Čitelnost v tmavém režimu:** box s důvodem, proč se „Z historie“ "
            "nenabízí, je čitelný (F1-1) a dalších **27 textů** na průsvitném "
            "pozadí bere barvu z tématu (F1-6) — mezi nimi 🔴 **strop aktivního "
            "inzulinu** a **nedávno léčená hypoglykémie** (karta dávky i stránka "
            "Korekce); 🍽️ **historie i u naskenovaných potravin** — výskyty "
            "stejného názvu se štítkem „podle názvu“ (F1-3; shoda podle id má "
            "přednost, nikdy id 0, rýže dál neukáže pizzu); věta „historie se "
            "tady neukazuje“ v ARB a tyká (F1-5). ⚖️ Výpočet dávky, IOB a alarmy "
            "**beze změny** (jen barvy textu a zobrazení historie); token jídel "
            "a 30min okno pera pro jídla beze změny. ⭐ **Vyžaduje backend "
            "≥ 1.36.0**; důvod nenabídnutí plně až s backendem **≥ 1.37.8**; "
            "záznam jídla s vlastní smazanou položkou katalogu („Zmrzlina 404“, "
            "F1-2) projde až s backendem **≥ 1.37.9**. "
            "⚠️ Od vydání 1.26.0 (8. 10., U3) starší vydání: chybí ruční "
            "glykémie v Deníku (U3-1), opravy textů a vykání (U3-2, U3-3, U3-5) "
            "a šedá v tmavém režimu (U3-4) ⇒ ⭐ doporučeno APK **1.26.0**. "
            "⚠️ Od 11. 10. (U4) chybí navíc vykání mimo ARB a prompt katalogu "
            "⇒ ⭐ doporučeno APK **1.27.0**. "
            "⚠️ Od 11. 10. (U5) chybí i AI asistent katalogu ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.25.0": {
        # ⭐ 7. 10. 2026 — balík U2 (4 problémy, které vadí majiteli;
        # docs/audit-overeni-2026-10-02/OPRAVY-U2.md, větev
        # u2-mobil-a-r2-2026-10). ⛔ Výpočet dávky, IOB a alarmy beze změny.
        # ⭐ Vyžaduje backend ≥ 1.36.0 (stejně jako 1.24.0); důvod nenabídnutí
        # „Z historie“ (U2-1) plně až s backendem ≥ 1.37.8.
        # 🟡 7. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.25.1 (U2-F1, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.37.9 funguje, ale chybí jí opravy U2-F1: v tmavém režimu jsou nečitelné box s důvodem nenabídnutí „Z historie“ (F1-1) a další texty na průsvitném pozadí včetně stropu aktivního inzulinu a nedávno léčené hypoglykémie (F1-6), naskenované potraviny nemají historii výskytů (F1-3), věta „historie se tady neukazuje“ vyká (F1-5) — výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🍽️ **Historie jídla jen výskyty téhož jídla** (U2-3 — rýže už "
            "neukáže pizzu ani cizí „Guláš“; bez lokálního jídla věta proč); "
            "💉 **„Dám si korekci“ stránku zavře a zapamatuje si ji** (U2-4) — "
            "první dávka z pera v okně −2 / +10 min podle času v peru se přiřadí "
            "(bez prostřiků, do „skutečně podáno“ jen ta dávka), token se už "
            "nepřilepí k obědu ze stejného skenu, při přepnutí účtu se smaže; "
            "📤 **„Zkusit odeslat znovu“ vrátí odmítnuté záznamy do fronty "
            "a řekne výsledek** (U2-2), vazba dávky čekající déle než 2 h svítí "
            "v panelu s typem, časem, důvodem a co udělat; 🧾 karta jídla řekne, "
            "**proč se „Z historie“ nenabízí** (U2-1). ⚖️ Výpočet dávky, IOB "
            "a alarmy **beze změny**; token jídel a 30min okno pera pro jídla "
            "beze změny. ⭐ **Vyžaduje backend ≥ 1.36.0**; důvod nenabídnutí "
            "plně až s backendem **≥ 1.37.8** (se starším řekne „důvod nevíme — "
            "server ho neposílá“). "
            "⚠️ Od vydání 1.25.1 (7. 10., U2-F1) starší vydání: chybí čitelnost "
            "v tmavém režimu (F1-1, F1-6 — vč. stropu aktivního inzulinu a léčené "
            "hypo) a historie naskenovaných potravin (F1-3) ⇒ ⭐ pošlete člověku "
            "APK **1.25.1**. ⚠️ Od 8. 10. (U3) chybí navíc ruční glykémie "
            "v Deníku a opravy textů ⇒ ⭐ doporučeno APK **1.26.0**. ⚠️ Od "
            "11. 10. (U4) chybí i U4 ⇒ ⭐ doporučeno APK **1.27.0**. "
            "⚠️ Od 11. 10. (U5) chybí i AI asistent katalogu ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.24.0": {
        # ⭐ 3. 10. 2026 — noc 3. 10. 2026 + OPR-2 (R2–R8) + OPR-3
        # (docs/audit-medicinsky-2026-10/NOC-SOUHRN-2026-10-03.md,
        # docs/audit-overeni-2026-10-02/OPRAVY-OPR-2.md, OPRAVY-OPR-3.md).
        # ⭐ Vyžaduje backend ≥ 1.36.0 (stejně jako 1.23.x).
        # 🟡 7. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.25.0 (balík U2, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.37.8 funguje, ale chybí jí opravy U2: historie jídla může ukazovat výskyty jiných jídel (U2-3), „Dám si korekci“ otevře ruční zápis a token korekce se může přilepit ke starší dávce ze skenu, např. k obědu (U2-4), „Zkusit odeslat znovu“ nevrátí odmítnuté záznamy a vazba dávky na odmítnuté jídlo tiše čeká (U2-2), karta neřekne, proč se „Z historie“ nenabízí (U2-1) — výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "🩺 **Jeden text nemoci ze serveru bez rady k dávce** (B27.2, ketony "
            "nad 11,1) a **banner nízké recovery bez rady ke korekci** (B25.4); "
            "připomínka rychlého inzulinu se zruší jen dávkou se sedícím perem "
            "(R7); řetěz stropů bez čísla „z X U“ (R8); karta dávky bez šedého "
            "řádku „Zkušebně …“ (C2); rada N3 se po nové velké dávce vrátí (C3); "
            "mrtvá nastavení pryč (B27.5). ⚖️ Výpočet dávky počítá server — 🔒 R2 "
            "(Korekce 0 U, když aktivní inzulin korekci pokryje) a R3 (zbytek "
            "IOB < 0,05 U nespustí strop) platí s backendem 1.37.0 pro všechny "
            "appky. ⭐ **Vyžaduje backend ≥ 1.36.0**. "
            "⚠️ Od vydání 1.25.0 (7. 10.) starší vydání: chybí opravy U2 (historie "
            "jídla, Korekce s perem, Zkusit odeslat znovu, důvod nenabídnutí) "
            "⇒ ⭐ pošlete člověku APK **1.25.0**. ⚠️ Od 7. 10. (U2-F1) chybí navíc "
            "čitelnost v tmavém režimu a historie naskenovaných potravin ⇒ ⭐ "
            "aktuální je APK **1.25.1**. ⚠️ Od 8. 10. (U3) chybí i drobnosti "
            "U3 ⇒ ⭐ doporučeno APK **1.26.0**. ⚠️ Od 11. 10. (U4) chybí i U4 "
            "⇒ ⭐ doporučeno APK **1.27.0**. "
            "⚠️ Od 11. 10. (U5) chybí i AI asistent katalogu ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.23.1": {
        # ⭐ 2. 10. 2026 večer — UX podle majitele po instalaci 1.23.0
        # (jen zobrazení, ⛔ výpočet dávky ani IOB beze změny).
        # ⭐ Vyžaduje backend ≥ 1.36.0 (stejně jako 1.23.0).
        # 🟡 3. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.24.0 (brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.37.0 funguje, ale chybí jí: jeden text nemoci bez rady k dávce (B27.2 — ukazuje vlastní „Buďte opatrnější s dávkováním“), banner nízké recovery bez rady ke korekci (B25.4), připomínka rychlého inzulinu jen s perem (R7), skrytý šedý řádek „Zkušebně …“ (C2) a návrat rady N3 po nové dávce (C3) — výpočet dávky, IOB a alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "📱 **Jen úprava Přehledu (UX):** tlačítko **Korekce** je menší "
            "přímo v kartě aktivního inzulinu (se skrytou kartou z Přehledu "
            "zmizí) a kalkulačka korekce je nově i pod prostředním **„+“**; "
            "**rady ke korekci** jsou menší, na Přehledu mají **křížek** "
            "(skryje jen aktuální radu, při nové situaci se vrátí) a jdou "
            "vypnout natrvalo i v editoru Přehledu. ⚖️ Výpočet dávky, IOB "
            "ani alarmy **beze změny**. ⭐ **Vyžaduje backend ≥ 1.36.0** "
            "(stránka Korekce, nastavení IOB) — stejně jako 1.23.0. "
            "⚠️ S backendem 1.37.0 starší vydání: chybí B27.2, B25.4, R7, C2, C3 "
            "⇒ ⭐ pošlete člověku APK **1.24.0**. ⚠️ Od 7. 10. chybí navíc opravy "
            "U2 ⇒ ⭐ aktuální je APK **1.25.0**. ⚠️ Od 7. 10. (U2-F1) "
            "chybí i opravy F1 ⇒ ⭐ aktuální je APK **1.25.1**. ⚠️ Od 8. 10. "
            "(U3) chybí i drobnosti U3 ⇒ ⭐ doporučeno APK **1.26.0**. "
            "⚠️ Od 11. 10. (U4) chybí i U4 ⇒ ⭐ doporučeno APK **1.27.0**. "
            "⚠️ Od 11. 10. (U5) chybí i AI asistent katalogu ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.23.0": {
        # ⭐ 2. 10. 2026 — noční medicínský audit 1.–2. 10. 2026 (balíky B1,
        # B2/B2.1, B3, B6–B11, B18/B19, B30.2) + OPR-1 + Z-1/Z-5/Z-3
        # (docs/audit-medicinsky-2026-10/NOC-SOUHRN-2026-10-02.md,
        # docs/audit-overeni-2026-10-02/OPRAVY-OPR-1.md).
        # ⭐ Vyžaduje backend ≥ 1.36.0 (stránka Korekce, nastavení IOB).
        # 🟢 2. 10. 2026 večer — při vydání 1.23.1 zůstává VERDICT_OK.
        # 🟡 3. 10. 2026 — přepsáno na VERDICT_OLDER_OK při vydání 1.24.0.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.37.0 funguje, ale chybí jí: jeden text nemoci bez rady k dávce (B27.2 — ukazuje vlastní „Buďte opatrnější s dávkováním“), banner nízké recovery bez rady ke korekci (B25.4), připomínka rychlého inzulinu jen s perem (R7), skrytý šedý řádek „Zkušebně …“ (C2) a návrat rady N3 po nové dávce (C3) (a úprava Přehledu z 1.23.1) — výpočet dávky, IOB a "
            "alarmy fungují"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "💉 **Stropy dávky (B2, schváleno):** tvrdý strop **30 U**, "
            "upozornění nad **40 % TDD**, strop aktivního inzulinu jen při "
            "IOB > 0 s vysvětlením a tlačítkem; karta dávky s řádkem "
            "**„Na pero“** (krok pera, zaokrouhlení jen v zobrazení — B6); "
            "**upozornění při korekci** (po jídle, při poklesu, aktivní "
            "inzulin — B9); **pizza dávka** („Byla to pizza dávka?“ — B8); "
            "nová **kalkulačka Korekce** bez jídla (B10); **nastavení "
            "aktivního inzulinu** pro každého (B7); připomínka dávky se po "
            "zápisu dávky zruší a po smazání vrátí (B11, OPR-1); korekční cíl "
            "s vysvětlením (B1); statistiky podle konsenzu (B18/B19); šedý "
            "řádek rozpadu dávky a 🔬 karta doby náběhu jen **nanečisto** "
            "(B3, B30.2). 📡 CGM: auto re-login starého účtu během "
            "připojování nového se vynechá (Z-1), výpadek sítě při tichém "
            "re-loginu Dexcomu / LibreLinkUp nespustí 5/10min odklad (Z-5), "
            "dialog Dexcomu po předběhnutém připojení (Z-3). "
            "⚖️ Výpočet dávky u stávajících uživatelů **beze změny** kromě "
            "schválených stropů B2 (IOB bit po bitu stejný). "
            "⭐ **Vyžaduje backend ≥ 1.36.0** (stránka Korekce, nastavení "
            "IOB) — se starším serverem tyhle dvě věci nepojedou. "
            "⚠️ S backendem 1.37.0 starší vydání: chybí B27.2, B25.4, R7, C2, C3 "
            "(a úprava Přehledu z 1.23.1) ⇒ ⭐ pošlete člověku APK **1.24.0**. "
            "⚠️ Od 7. 10. chybí navíc opravy U2 ⇒ ⭐ aktuální je APK **1.25.0**. "
            "⚠️ Od 7. 10. (U2-F1) chybí i opravy F1 ⇒ ⭐ aktuální je APK **1.25.1**. "
            "⚠️ Od 8. 10. (U3) chybí i drobnosti U3 ⇒ ⭐ doporučeno APK **1.26.0**. "
            "⚠️ Od 11. 10. (U4) chybí i U4 ⇒ ⭐ doporučeno APK **1.27.0**. "
            "⚠️ Od 11. 10. (U5) chybí i AI asistent katalogu ⇒ ⭐ doporučeno APK **1.28.0**. "
            "⚠️ Od 13. 10. (U6) chybí i fotky pro asistenta, oprava instrukcí (K-U5-1) a texty karty dávky s vykáním ⇒ ⭐ doporučeno APK **1.29.0**. "
            "⚠️ Od 13. 10. večer (U6-F2) oprava zobrazení karty dávky ⇒ ⭐ doporučeno APK **1.29.1**. "
            "⚠️ Od 15. 10. (U7) chybí i hláška o přetížené databázi výrobků u skenu a oprava „Zkusit znovu“ u výměny pera ⇒ ⭐ doporučeno APK **1.29.2**. "
            "⚠️ Od 16. 10. (U8) chybí i jídlo bez katalogu a jídlo s AI pod „+“ ⇒ ⭐ doporučeno APK **1.30.0**. "
            "⚠️ Od 16. 10. odpoledne (U9) chybí i varování před vypršením přihlášení k serveru a červený pruh „není přihlášená k serveru“ nevede na přihlášení ⇒ ⭐ doporučeno APK **1.31.0** (1.30.0 se nevydalo). "
            "⚠️ Od 16. 10. večer (U9-F1) chybí i pravdivý text o tom, co jde do ChatGPT, a oprava zahozené refresh cookie ⇒ ⭐ doporučeno APK **1.31.1**. ⚠️ Od 16. 10. noc (U10) chybí i vlastní pořadí a skrývání dlaždic pod „+“ ⇒ ⭐ doporučeno APK **1.31.2**. ⚠️ Od 18. 10. (U12) chybí i oprava smyčky služby na pozadí (alarmy na pozadí jen à ~15 min přes pojistku WorkManager, K-U11-1), ruční zápis dávky z karty bez pera a pravdivý pruh „není přihlášený senzor“ ⇒ ⭐ doporučeno APK **1.32.0**."
        ),
    },
    "1.22.0": {
        # ⭐ 1. 10. 2026 — B8 (opravy auditu B8-CGM + B8-AUTH, štítek a
        # atribuce potravin BLS). API kontrakt beze změny ⇒ funguje
        # s backendem 1.34.x i 1.35.0; položky BLS v hledání nese až 1.35.0.
        # 🟡 2. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.23.0 (noční audit 1.–2. 10. + OPR-1, brána G4c).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "s backendem 1.36.0: upozornění 40 % TDD se ukáže s nadpisem "
            "„Dávku jsem upravil“, řádek „Na pero“ se neukáže; chybí "
            "kalkulačka Korekce, upozornění při korekci, nastavení aktivního "
            "inzulinu a opravy CGM Z-1 / Z-5"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **Funguje s backendem 1.36.0, ale chybí novinky APK 1.23.0:** "
            "nové oranžové upozornění nad 40 % TDD (`severity = \"warning\"`) "
            "ukáže pod nadpisem **„Dávku jsem upravil“** (zná jen critical / "
            "notice; dávka stejná, čísla „z → na“ se neukážou — NOC-PRESKOCENO "
            "B2-6); řádek **„Na pero“** na kartě dávky se neukáže (B6); "
            "chybí **kalkulačka Korekce** (B10), **upozornění při korekci** "
            "(B9), **nastavení aktivního inzulinu** (B7), „Byla to pizza "
            "dávka?“ (B8) a opravy CGM **Z-1** (auto re-login starého účtu "
            "během připojování nového) a **Z-5** (výpadek sítě při tichém "
            "re-loginu ⇒ až 5 / 10 min bez čerstvé glykémie). "
            "⭐ Výpočet dávky (počítá server, stropy B2 platí i pro ni), IOB "
            "i alarmy **fungují**. ⭐ Doporučení: pošlete člověku APK "
            "**1.23.0**. "
            "─── Původně v téhle verzi přibylo: "
            "🔐 **Ochrana při přepnutí účtu (B8):** pozdní přihlášení "
            "k Dexcomu / LibreLinkUp po přepnutí účtu, novém připojení nebo "
            "odpojení se zahodí (⛔ glykémie předchozího člověka už nemůže "
            "dorazit do alarmů nového); opožděná obnova přihlášení předchozího "
            "účtu ⛔ neodhlásí nový účet a nepřepíše jeho token. Relogin "
            "téhož účtu beze změny. "
            "🥗 Potraviny z obecné tabulky BLS mají čitelný štítek „Obecná "
            "tabulka (BLS)“ s upozorněním „průměrná hodnota — ověřte“; "
            "atribuce BLS (CC BY 4.0) v Nastavení → O aplikaci. "
            "⚖️ Výpočet dávky, IOB, prahy i vyhodnocení alarmů **beze změny**. "
            "✅ **Funguje s backendem 1.34.x i 1.35.0** (API kontrakt beze "
            "změny; položky BLS v hledání vrací až backend **1.35.0** po "
            "importu)."
        ),
    },
    "1.21.0": {
        # ⭐ 30. 9. 2026 — B7 (drobnosti podle testera č. 1). Jen zobrazení
        # v telefonu; API kontrakt beze změny ⇒ plně kompatibilní
        # s backendem 1.34.x (1.34.0 i 1.34.1).
        # 🟡 1. 10. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.22.0 (B8, brána G4c): chybí ochrana při přepnutí účtu.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "prestava_fungovat": (
            "chybí ochrana při přepnutí účtu (B8): pozdní přihlášení "
            "k CGM nebo obnova tokenu předchozího účtu může po přepnutí "
            "účtu zapsat cizí glykémii nebo odhlásit nový účet; potraviny "
            "BLS bez čitelného štítku"
        ),
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **Funguje; chybí ochrana při přepnutí účtu z APK 1.22.0 "
            "(B8):** když se na telefonu přepne účet (odhlásit A → přihlásit "
            "B) ve chvíli, kdy ještě běží přihlášení k Dexcomu / LibreLinkUp "
            "nebo obnova přihlášení účtu A, může pozdní odpověď zapsat "
            "glykémii A pod účet B (a do jeho alarmů), shodit CGM účtu B "
            "nebo účet B odhlásit. Bez přepínání účtů se to nestane. "
            "Potraviny z tabulky BLS (backend 1.35.0) ukáže jen se zdrojem "
            "„bls“, se štítkem „Etiketove“ a bez upozornění „průměrná "
            "hodnota“. "
            "⭐ Glykémie, alarmy, výpočet dávky i IOB **fungují stejně jako "
            "v 1.22.0** (bez přepínání účtů). Chybí i novinky APK 1.23.0 "
            "(kalkulačka Korekce, upozornění při korekci, nastavení "
            "aktivního inzulinu, „Na pero“, opravy CGM Z-1 / Z-5). "
            "⭐ Doporučení: pošlete člověku "
            "APK **1.23.0** (dřív 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "💉 **Prostřik pera** v Deníku a Posledních záznamech je skrytý "
            "volbou „Zobrazovat prostřik pera“ (⛔ výchozí vypnuto) s řádkem "
            "„N prostřiků skryto“; dávky přiřazené k jídlu se samostatně "
            "nezobrazují; v grafu Přehledu bez čar prostřiku. "
            "🧭 Menu a Přehled se vrací nahoru; Statistiky → Den má kalendář. "
            "⚖️ Výpočet dávky, IOB i alarmy **beze změny** (mění se jen "
            "zobrazení; prostřik se do IOB nepočítal ani dřív). "
            "✅ **Plně kompatibilní s backendem 1.34.x** (API kontrakt beze "
            "změny)."
        ),
    },
    "1.20.0": {
        # ⭐ 30. 9. 2026 — B6 (tester č. 1: balík P — čtení pera po incidentu
        # Echo Plus, vlny T1 + T2, TOOLS; docs/tester1/NASAZENI-B6.md).
        # Zpětně kompatibilní se serverem 1.33.x — nová pole backendu 1.34.0
        # (makra, snímek výživy, `dashboard_metrics`, import/export katalogu,
        # denní výživa) jsou aditivní; starý server ⇒ appka to řekne / dopočte.
        # 🟡 30. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.21.0 (B7, brána G4c): chybí jen drobnosti zobrazení.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **Funguje; chybí jen drobnosti zobrazení z APK 1.21.0:** "
            "prostřiky pera jsou v Deníku, Posledních záznamech i v grafu "
            "Přehledu vidět vždy (⛔ nejde je skrýt volbou „Zobrazovat "
            "prostřik pera“), dávky přiřazené k jídlu se ukazují i samostatně, "
            "Menu a Přehled se nevrací nahoru a Statistiky → Den nemá "
            "kalendář. Chybí i ochrana při přepnutí účtu z APK 1.22.0 "
            "(pozdní přihlášení k CGM / obnova tokenu předchozího účtu — "
            "riziko jen při přepínání účtů) a štítek potravin BLS. "
            "⭐ Glykémie, alarmy, výpočet dávky i IOB **fungují stejně jako "
            "v 1.22.0** (bez přepínání účtů). ⭐ Doporučení: pošlete člověku "
            "APK **1.23.0** (dřív 1.21.0 — B8 1. 10. 2026, 1.22.0 — noc "
            "audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "🖊️ **Čtení pera po incidentu Echo Plus:** korektní ukončení "
            "spojení s perem (`RLRQ` / `RLRE`), rychlé čtení se neutne "
            "uprostřed, dávky „bez velikosti“ už nezmizí potichu (sheet + "
            "varování u návrhu dávky, že IOB může být vyšší), ⛔ žádné "
            "automatické opakování skenu (90 s jen na přiložení, pauza 5 s), "
            "log posledních 50 čtení v diagnostice; Echo Plus jde zvolit, "
            "ruční zápis inzulinu po 0,5 U. "
            "🧭 Menu vždy otevře Menu; souhlas s propojením přímo v průvodci; "
            "🎨 barva zvýraznění (výchozí měděná = dosavadní vzhled), "
            "„Světlý“ režim skrytý; 🧩 Upravit přehled + 4 volitelné Garmin "
            "hodnoty; 🥗 makroživiny v katalogu (⛔ do dávky nevstupují), "
            "snímek výživy, Statistiky → Den → Výživa, import z AI a export "
            "katalogu (JSON, povinný náhled). "
            "⚖️ Výpočet dávky ani alarmová cesta beze změny. "
            "⚠️ Schéma Drift **v13 → v14** (jen nové nullable sloupce). "
            "✅ **Se serverem 1.33.x funguje** — import/export katalogu a denní "
            "výživa pak řeknou, že to server zatím neumí / dopočítají "
            "z telefonu; Garmin karta ukáže 4 dosavadní hodnoty. ⭐ Plně "
            "s backendem **1.34.0** (migrace 0095)."
        ),
    },
    "1.19.0": {
        # ⭐ 29. 9. 2026 — B5 (automatický prostřik u pera — PROSTŘIK-AUTO;
        # NASAZENI-B5.md). Zpětně kompatibilní se serverem 1.33.0 — nic
        # nového od serveru nepotřebuje: `is_prime` server přijímá (nová
        # dávka i oprava existující) odedávna; nastavení pravidla je jen
        # v telefonu (secure storage `pen_auto_prime`), ⛔ na server nejde.
        # 🟡 30. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.20.0 (brána G4c, docs/tester1/NASAZENI-B6.md).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **Funguje; chybí opravy čtení pera z APK 1.20.0** (incident "
            "Echo Plus 29. 9.): (1) dávky, které pero zapíše **bez velikosti**, "
            "appka **tiše zahodí** ⇒ aktivní inzulín (IOB) může být "
            "podhodnocený a nikdo se to nedozví; (2) spojení s perem se "
            "korektně neukončí a rychlé čtení se utne uprostřed; (3) po 45 s "
            "se čtení samo spustí znovu. Chybí i novinky 1.20.0 (Upravit "
            "přehled, makra a denní výživa, import / export katalogu, barva "
            "zvýraznění, Menu vždy Menu). "
            "⭐ Glykémie, prahové hypo/hyper alarmy a výpočet dávky "
            "**fungují** (dávku počítá server) — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (opravy pera obsahuje "
            "od 1.20.0; hlavně tomu, kdo používá pero s NFC; dřív 1.20.0 — "
            "B6 30. 9. 2026, 1.21.0 — B8 1. 10. 2026, 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "💉 **Automatické rozpoznání prostřiku pera** (🗣️ majitel 29. 9.): "
            "u pera nové nastavení „Automaticky rozpoznat prostřik“, ⛔ výchozí "
            "VYPNUTO (i u existujících per); nastavitelné — prostřik nejvýš "
            "2 U (0,5–4 U) a další dávka do 5 min (1–10 min). Záznam téhož pera "
            "(jen sken NFC) ≤ strop, po kterém do okna přijde další záznam, se "
            "označí jako prostřik ⇒ nepočítá se do aktivního inzulínu (IOB); "
            "po skenu hláška s „Vrátit“, v historii „prostřik (automaticky)“. "
            "⚖️ Výpočet dávky ani alarmová cesta beze změny — mění se jen "
            "klasifikace vstupu; zásoba v peru prostřik dál odečte (DK3). "
            "⚠️ Nastavení jen v telefonu (po přeinstalaci vypnuté). "
            "✅ **Se serverem 1.33.0 funguje** (zpětně kompatibilní) — API "
            "kontrakt beze změny: prostřik jde jako `is_prime` na existující "
            "endpointy dávek (nová dávka i oprava odeslané), server ho přijímá "
            "už dnes. "
            "⛔ Schéma Drift beze změny (v13)."
        ),
    },
    "1.18.0": {
        # ⭐ 29. 9. 2026 — B4 (noc 28.–29. 9.: N5 + oprava R1 z revize;
        # NASAZENI-B4.md). Zpětně kompatibilní se serverem 1.32.0 — API
        # kontrakt beze změny (generace účtu jede jen v `options.extra`
        # Dio = lokální metadata požadavku, ⛔ na server nejde).
        # 🟡 29. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.19.0 (brána G4c, NASAZENI-B5.md).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **Funguje; chybí automatický prostřik u pera** (přišel až "
            "v APK 1.19.0): prostřik načtený skenem pera se počítá jako dávka "
            "⇒ aktivní inzulín (IOB) je nadhodnocený, dokud ho člověk "
            "**ručně** neoznačí v historii („Průtok pera (priming)“). "
            "⭐ Glykémie, prahové hypo/hyper alarmy (s nastavenou prioritou) "
            "a výpočet dávky **fungují** (dávku počítá server; nadhodnocené "
            "IOB = bezpečnější směr) — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (automatický prostřik "
            "z 1.19.0 obsahuje; hlavně tomu, kdo prostřikuje před každou "
            "dávkou; dřív 1.19.0 — B5 29. 9. 2026, 1.20.0 — B6 30. 9. 2026, "
            "1.21.0 — B8 1. 10. 2026, 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "👥 **Přepnutí účtu během synchronizace** ⇒ nic z účtu A neodejde "
            "pod účet B ani se nezapíše do jeho telefonu (NEW-MOB-01, Q1 B; "
            "záznam počká ve frontě a odejde se správným účtem). "
            "🔗 Připojení Libre / Dexcomu, během kterého se změnil účet, se "
            "nedokončí — „Mezitím se změnil účet — připoj senzor znovu.“ "
            "(VINT-01); start appky zahodí přihlášení CGM jen když údaje zmizely "
            "**a** změnil se účet (R1). "
            "🩹 Oprava nebo smazání léčby hypa (i tlaku, HbA1c, váhy) během "
            "odesílání se neztratí (NEW-MOB-02). "
            "📡 Smazaný senzor „neožije“ (NEW-MOB-03). "
            "🍽️ Hledání v historii nezamění jídlo z katalogu (NEW-MOB-05). "
            "0️⃣ 0 g ≠ „nevím“ i při porovnání telefon × server (NEW-MOB-04). "
            "🔕 „Hlídám podle zálohy“ jen když záloha opravdu měří (VINT-05). "
            "✅ **Se serverem 1.32.0 funguje** (zpětně kompatibilní) — API "
            "kontrakt beze změny: generace účtu jede jen v `options.extra` "
            "(lokální metadata požadavku, ⛔ nejde na server), nová pole "
            "backendu 1.33.0 (`cgm_age_min`, `attempts`) appka nepotřebuje. "
            "⭐ Výběr zdroje pro alarm ani `checkGlucoseAlarm` se neměnil, "
            "výpočet dávky nedotčen. "
            "⛔ Schéma Drift beze změny (v13). ⚠️ Build jen arm64."
        ),
    },
    "1.17.0": {
        # ⭐ 28. 9. 2026 — B3 (noc 27.–28. 9.: PA-P1…P6, P3a, P3b;
        # NASAZENI-B3.md). Zpětně kompatibilní se serverem 1.31.0.
        # 🔴 29. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.18.0 (brána G4c, NASAZENI-B4.md).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **S backendem 1.33.0 funguje jako s 1.32.0** (nová pole "
            "`cgm_age_min` / `attempts` jen přibyla) — **ale nepojede na ní "
            "to, co opravuje až APK 1.18.0:** "
            "(1) 👥 **přepnutí účtu během synchronizace** může poslat záznamy "
            "účtu A (léčba hypa i další data) **pod účet B** nebo zapsat "
            "odpověď do telefonu nového účtu (NEW-MOB-01). "
            "(2) 🔗 **připojení Libre / Dexcomu rozběhnuté před změnou účtu "
            "se dokončí do nového účtu** — senzor předchozího člověka pod cizím "
            "účtem (VINT-01). "
            "(3) 🩹 **oprava nebo smazání léčby hypa (i tlaku, HbA1c, váhy) "
            "ve chvíli, kdy se záznam odesílá, se ztratí** — potvrzení ze "
            "serveru ho přepíše na „odesláno“, oprava na server nedojde "
            "a smazaný záznam na serveru zůstane (NEW-MOB-02). "
            "(4) 📡 senzor přidaný a hned smazaný může na serveru **„ožít“** "
            "(starší záloha doběhne po smazání — NEW-MOB-03). "
            "(5) 🍽️ záznam nalezený hledáním v historii se může přiřadit "
            "**jinému jídlu z katalogu** (výskyty, fotka, nabídka druhé dávky — "
            "NEW-MOB-05). "
            "(6) 0️⃣ při porovnání telefon × server se 0 g a „nevím“ u sacharidů "
            "pletou ⇒ rozdíl se nenabídne k rozhodnutí (NEW-MOB-04 zbytek). "
            "(7) 🔕 tichá hláška „hlídám podle zálohy“ svítí i když **záloha "
            "už taky neměří**, text natvrdo 15 min (VINT-05). "
            "⭐ Glykémie, prahové hypo/hyper alarmy (s nastavenou prioritou) "
            "a výpočet dávky **fungují** (dávku počítá server; výběr zdroje "
            "alarmu se v 1.18.0 neměnil); body 1–2 nastanou jen při přepnutí "
            "účtu na telefonu — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (dřív 1.18.0 — "
            "B5 29. 9. 2026, 1.19.0 — B6 30. 9. 2026, 1.20.0 — B7 30. 9. 2026, "
            "1.21.0 — B8 1. 10. 2026, 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "💉🩸 **Trvale odmítnutá dávka nebo glykémie** se neposílá dokola, "
            "⛔ nesmaže se a ukáže se ve varovné ikoně ⚠ (O48, O138 B); "
            "přechodně odmítnutá (čas z budoucnosti do 24 h) počká a odejde sama. "
            "❤️ Health Connect: selhané čtení = „nevím“, ⛔ ne „0 kroků“; "
            "napůl přečtený den se dočte (max. 3×). "
            "🌐 Texty v angličtině a slovenštině (natvrdo česky zbývá 72 míst — "
            "karta návrhu dávky a alarmy / notifikace vědomě česky); v češtině "
            "beze změny. "
            "🔄 Smazaná léčba hypa už nevisí ve frontě, sacharidy „nevím“ se "
            "odešlou, správné kategorie jídel, zásoby „Zkusit znovu“ bez "
            "dvojího odečtu, kontrola e-mailu LibreLinkUp. "
            "✅ **Se serverem 1.31.0 funguje** (zpětně kompatibilní) — jen bez "
            "odmítání po položkách: vadná položka tam dál vrátí 422 na celou "
            "dávku jako dřív a ⚠ „server nepřijal“ se neobjeví; vše ostatní "
            "(„nevím“ u sacharidů, klíč idempotence zásob) umí už 1.31.0. "
            "Odmítání po položkách vyžaduje backend **1.32.0** (⛔ bez migrace). "
            "⛔ Schéma Drift beze změny (v13). ⚠️ Build jen arm64."
        ),
    },
    "1.16.0": {
        # ⭐ 27. 9. 2026 — B2 (vlny V3–V6 auditu 2026-09-23, NASAZENI-B2.md §2.1).
        # 🔴 28. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.17.0 (brána G4c, NASAZENI-B3.md).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **S backendem 1.32.0 na ní nepojede nebo pojede hůř:** "
            "(1) 💉🩸 **trvale odmítnutou dávku nebo glykémii** (mimo rozsah, "
            "rozbitý záznam, čas daleko v budoucnosti) posílá při každém syncu "
            "znovu a ukazuje ji **jen jako čekající** — ⛔ neřekne, že ji server "
            "nepřijal ani proč (ostatní položky se už uloží, server je odmítá po "
            "položkách; na serveru 1 WARNING na položku a sync). "
            "(2) ❤️ Health Connect: když čtení kroků selže, pošle **0 kroků** "
            "(může přepsat kroky z Garminu); den, kde se přečetla jen část "
            "údajů, se už nedočte (M13 / M14). "
            "(3) 🌐 v angličtině / slovenštině zůstává **~330 míst česky** "
            "(senzory, pera, zásoby, jídla, historie, nastavení…). "
            "(4) 🔄 léčba hypa smazaná před odesláním **visí ve frontě navždy**; "
            "sacharidy „nevím“ u jídla v katalogu se na server **neodešlou** "
            "(zůstane staré číslo); kategorie jídel stažených ze serveru se "
            "můžou přehodit; odečet zásob u senzoru / výměny pera bez „Zkusit "
            "znovu“ se stejným klíčem (při ztracené odpovědi riziko dvojího "
            "odečtu); formulář LibreLinkUp nekontroluje e-mail. "
            "⭐ Glykémie, prahové hypo/hyper alarmy (s nastavenou prioritou) "
            "a výpočet dávky **fungují** (dávku počítá server; alarmová cesta "
            "se v 1.17.0 neměnila) — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (dřív 1.17.0 — "
            "B4 29. 9. 2026, 1.18.0 — B5 29. 9. 2026, 1.19.0 — B6 30. 9. 2026, "
            "1.20.0 — B7 30. 9. 2026, 1.21.0 — B8 1. 10. 2026, 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "🔕 **Notifikace dávky / náplně / jehly bez tlačítek** — nic se samo "
            "neuloží, klepnutí otevře zápis. "
            "📡 **Priorita senzoru offline platí i pro alarmy.** "
            "👥 Přepnutí účtu uklidí připomínky předchozího účtu. "
            "🔁 Fronta syncu nevzdává, ⚠ „nejde odeslat“ po 7 dnech. "
            "🩹 Léčba hypa a zásoby bez dvojího zápisu. "
            "❤️ Health Connect: kroky „nevíme“ místo 0, spánek celá noc. "
            "💍 Oura ranní predikce s datem. "
            "🚫 Most Juggluco pryč. "
            "💥 Hlášení pádů jen se souhlasem. "
            "🔆 Kontrast ≥ 4,5 : 1, otazníčky 48 dp. "
            "⚠️ Idempotence léčby hypa / zásob vyžaduje backend **1.31.0** "
            "(migrace 0091 + 0092) — se starším serverem funguje bez ní. "
            "⛔ Schéma Drift beze změny (v13). ⚠️ Build jen arm64."
        ),
    },
    "1.15.0": {
        # ⭐ 26. 9. 2026 — B1 (vlny V1 + V2a + V2b + V2c auditu 2026-09-23).
        # 🔴 27. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.16.0 (brána G4c, NASAZENI-B2.md §2.1).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **S backendem 1.31.0 na ní nepojede nebo pojede hůř:** "
            "(1) 🚨 **volba prioritního senzoru bez internetu se může přepsat** "
            "starší volbou ze serveru (otevření Nastavení → Senzory) ⇒ **alarm "
            "hlídá jiný senzor, než si pacient vybral** (M33). "
            "(2) 🔔 **připomínka dávky / náplně / jehly má tlačítka** a „Uložit "
            "dávku“ z notifikace dávku **sama uloží** (K3-4 / NEW19 — nová verze "
            "nic sama neukládá); po přepnutí účtu na stejném telefonu zůstanou "
            "připomínky a nastavení **předchozího účtu** (M07). "
            "(3) 🩹 **léčba hypa a odečet zásob bez ochrany proti dvojímu zápisu** "
            "— při ztracené odpovědi serveru se záznam může zdvojit (neposílá "
            "`idempotency_key` / `Idempotency-Key`; server funguje postaru). "
            "(4) 🔁 **fronta syncu po 3 výpadcích serveru položku vzdá** (M65) — "
            "záznam zůstane jen v telefonu; položka, která nejde odeslat, se "
            "nikde neukáže. "
            "(5) 💍 ranní predikce Oury neumí `date` ani `unknown_components` — "
            "predikce ze **včerejší noci vypadá jako dnešní**, chybějící složky "
            "nevypíše (server ji při > 1 chybějící složce nepošle vůbec). "
            "(6) ❤️ Health Connect: bez oprávnění ke krokům pošle **0 kroků** "
            "(může přepsat kroky z Garminu), spánek jen poslední úsek (~30 min "
            "místo celé noci). "
            "(7) 💥 hlášení pádů se řídí **přepínačem v Nastavení**, ne souhlasem "
            "„Hlášení chyb a pádů“ (Q19 B); most Juggluco v Nastavení je (server "
            "jeho glykémie odmítne po položkách, ostatní uloží). "
            "(8) 🔆 drobný šedý text s nízkým kontrastem (3,2–4,3 : 1), otazníčky "
            "ve Statistikách 18 px. "
            "⭐ Glykémie, prahové hypo/hyper alarmy (s nastavenou prioritou) "
            "a výpočet dávky **fungují** (dávku i pizza druhou dávku počítá "
            "server) — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (dřív 1.16.0 — "
            "B3 28. 9. 2026, 1.17.0 — B4 29. 9. 2026, 1.18.0 — B5 "
            "29. 9. 2026, 1.19.0 — B6 30. 9. 2026, 1.20.0 — B7 30. 9. 2026, "
            "1.21.0 — B8 1. 10. 2026, 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "🚨 **Alarmy podle prioritního senzoru** (bez nastavené priority "
            "z obou + výzva k volbě; tichá hláška „prioritní neměří“; varování "
            "na ztlumený kanál hypo alarmu). "
            "💉 **Oprava dávky i bez signálu** (trvalá fronta), prostřik mimo "
            "historii, přesná nula „0 U — další inzulin není potřeba“. "
            "🍽️ Historie jídla jen z vlastní dávky, úspěch jen při dostatku dat, "
            "předvýběr „Z historie“ až od 3 podání, úspěšnost „nevyhodnoceno“ "
            "místo 0 %. "
            "📐 Karta „Počítáno s ISF …“, dialog ruční × vypočtený ISF, týdenní "
            "změna ISF, **výrazný strop aktivního inzulinu** a „0 U — na stropu“. "
            "📈 U neznámého zdroje CGM se měření z prstu ani kalibrace neberou "
            "jako senzor (trend ani aktuální hodnota). "
            "👥 LibreLinkUp s výběrem člověka. "
            "⚠️ Vyžaduje backend **1.30.0** (migrace 0089 + 0090) — se starším "
            "serverem nespadne, jen neukáže nové věci a oprava dávky počká ve frontě. "
            "⛔ Schéma Drift beze změny."
        ),
    },
    "1.14.0": {
        # 🔴 26. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.15.0 (brána G4c, NASAZENI-B1.md §2.1). ⚠️ 1.14.0+22 bylo 24. 9.
        # POSTAVENO (EVIDENCE-BUILDU-APK.md, SHA 175442BD0525CE53), ale
        # ⛔ nevydáno — řádek zůstává pro případ, že by se přece jen objevila.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **S backendem 1.30.0 na ní nepojede nebo pojede hůř:** "
            "(1) 💉 **oprava dávky bez signálu se ztratí** — neumí trvalou frontu "
            "oprav (`update_existing` + `mutation_ack_version`); oprava projde "
            "jen online. "
            "(2) 🟧 **strop aktivního inzulinu je jen drobný šedý text** a při "
            "„0 U na stropu“ ukáže holé „0.0 U“ bez vysvětlení; totéž u přesné "
            "nuly (neumí `no_more_insulin_needed` / `reason`). "
            "(3) 📐 **neukáže, s jakým ISF počítá** („ISF x, computed“ jen při "
            "korekci ≠ 0), ani dialog ruční × vypočtený ISF, ani týdenní změnu — "
            "dávku server spočítá stejně jako pro novou APK. "
            "(4) 📊 úspěšnost jídla, které má jen „nelze posoudit“, ukáže "
            "**„0 %“** místo „nevyhodnoceno“; pod 3 podáními ukáže v záložce "
            "„Z historie“ 0 U a při shodě čísel **předvybere historii** místo "
            "„Z gramů“. "
            "(5) 👥 **LibreLinkUp účet, který sleduje víc lidí, nepřipojí** "
            "(server vrátí 409/422, tahle verze neumí výběr člověka). "
            "(6) 🚨 alarmy hlídají **všechny senzory** postaru (ne prioritní), "
            "bez tiché hlášky „prioritní neměří“, bez výzvy k volbě priority "
            "a bez varování na ztlumený kanál hypo alarmu. "
            "(7) 🍽️ úprava porce / času jídla i položky katalogu bez signálu se "
            "ztratí; sken čárového kódu při nálezu v telefonu neověří hodnotu "
            "na serveru. "
            "⭐ Glykémie, prahové hypo/hyper alarmy a výpočet dávky **fungují** "
            "(dávku počítá server) — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (dřív 1.15.0 — "
            "B2 27. 9. 2026, 1.16.0 — B3 28. 9. 2026, 1.17.0 — B4 29. 9. 2026, "
            "1.18.0 — B5 29. 9. 2026, 1.19.0 — B6 30. 9. 2026, 1.20.0 — B7 "
            "30. 9. 2026, 1.21.0 — B8 1. 10. 2026, 1.22.0 — noc audit 2. 10. 2026). "
            "─── Původně v téhle verzi přibylo: "
            "\U0001f4f7 **Fotky u polo\u017eek katalogu p\u0159e\u017eij\u00ed p\u0159einstalaci** \u2014 nahraj\u00ed se "
            "na server a po p\u0159ihl\u00e1\u0161en\u00ed se st\u00e1hnou zp\u011bt. \u2b50 Offline se ulo\u017e\u00ed do "
            "fronty; selh\u00e1n\u00ed fotky \u26d4 neshod\u00ed sync ani neztrat\u00ed j\u00eddlo. "
            "\U0001f30d **\u010cas se srovn\u00e1 i p\u0159i n\u00e1vratu do pop\u0159ed\u00ed** \u2014 po p\u0159eletu do jin\u00e9 "
            "z\u00f3ny u\u017e appka \u26d4 ne\u010dek\u00e1 na restart. \u2b50 Brzda: pos\u00edl\u00e1 se jen p\u0159i "
            "SKUTE\u010cN\u00c9 zm\u011bn\u011b z\u00f3ny, nejv\u00fd\u0161e jednou za 5 min. "
            "\U0001f50e P\u0159i potvrzen\u00ed sd\u00edlen\u00ed reportu se pos\u00edl\u00e1 i verze appky "
            "(doklad, kter\u00e9 zn\u011bn\u00ed \u010dlov\u011bk vid\u011bl). \u26a0\ufe0f Vy\u017eaduje backend **1.28.0** "
            "(migrace 0087 + 0088)."
        ),
    },
    "1.13.0": {
        # 🔴 24. 9. 2026 — řádek DOPLNĚN dodatečně: 1.13.0+21 je postavené
        # a NAINSTALOVANÉ (CHANGELOG-APK.md), ale v matici chyběl ⇒ dohled
        # u telefonu s 1.13.0 ukazoval ❔ „nevíme" a brána G4c brala jako
        # „předchozí verzi" 1.12.1. Výčet odvozen z bloku [1.14.0+22]
        # v CHANGELOG-APK.md (co 1.14.0 přináší = co tady chybí).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⚠️ **Nepojede na ní:** (1) 📷 **fotky u položek katalogu zmizí "
            "při přeinstalaci** — tahle verze je ⛔ neumí nahrát na server "
            "(fotky u *zapsaných* jídel se zálohují, u položek katalogu ⛔ ne). "
            "(2) 🌍 **po přeletu do jiné časové zóny appka jede na staré zóně, "
            "dokud ji člověk nerestartuje** ⇒ připomínky a „dnešek\" mohou "
            "sedět vedle. (3) 🔎 při potvrzení sdílení reportu ⛔ **neposílá "
            "verzi appky** ⇒ v dokladu o potvrzení zůstane na serveru ❔ "
            "„nevíme\", které znění věty člověk viděl. "
            "⭐ Alarmy, glykémie ani bolusová kalkulačka se ve 1.14.0 "
            "⛔ neměnily (mění jen fotky katalogu, čas po přeletu a doklad "
            "o sdílení) ⇒ **fungují dál normálně** — proto ⚠️, ⛔ ne 🔴. "
            "⭐ Doporučení: pošlete člověku APK **1.23.0** (vyžaduje backend "
            "**1.31.0**, migrace 0087–0094, po položkách 1.32.0; 1.14.0 "
            "postavená, ale nevydaná; 1.15.0 vydaná 26. 9., od B2 27. 9. "
            "starší; 1.16.0 od B3 28. 9. starší; doporučení 1.21.0 do B8 1. 10., 1.22.0 do 2. 10.). "
            "─── Původně v téhle verzi přibylo: "
            "📷 sken čárového kódu i hledání v databázi jídel **nabídnou "
            "dávku** (a když nelze, řeknou proč: offline / jídlo starší než "
            "hodinu / bez sacharidů). 🍦 Dřív smazané jídlo se ⛔ nesmaže "
            "potichu — appka se zeptá „Obnovit? / Nechat smazané\". "
            "📖 Zrušen strop **100 položek** katalogu (ořezával i odesílání "
            "na server). ⚖️ Souhlasy **4 → 5** (věta o lhůtě 10 dní; po "
            "instalaci si vyžádá potvrzení u všech šesti účelů). ❤️ Health "
            "Connect posílá řadu tepu i za minulé dny. 🩸 Trendové alarmy "
            "(klesá / stoupá / rychlý pokles / rychlý vzestup) jedou na "
            "sjednocené rychlosti „3 proti 3\" — starý výpočet mlčel "
            "v 59,7 % cyklů; ⏱️ cooldown 30 min **jen** na „📈 stoupá\". "
            "⛔ Prahové alarmy hypo/hyper ani bolusová matematika se "
            "⛔ NEZMĚNILY. 🧭 ICR ve wizardu: zaškrtnutí místo tiché nuly. "
            "🗄️ Karanténní databáze se po 30 dnech uklidí sama. 🍕 Změna "
            "porce nenechá viset staré číslo dávky."
        ),
    },
    "1.12.1": {
        # \ud83d\udd34 24. 9. 2026 \u2014 p\u0159eps\u00e1no z VERDICT_OK na VERDICT_OLDER_OK p\u0159i vyd\u00e1n\u00ed
        # 1.14.0. \u2b50 Br\u00e1na G4c v `mobile/build-apk.ps1` to vynutila: bez tohohle
        # z\u00e1pisu by dohled \u26d4 nikdy ne\u0159ekl, \u017ee m\u00e1 \u010dlov\u011bk starou APK.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "\u26a0\ufe0f **Nepojede na n\u00ed:** (1) \U0001f366 **j\u00eddlo, kter\u00e9 u\u017e "
            "jednou bylo smaz\u00e1no, se \u26d4 nejde ulo\u017eit znovu** \u2014 server vr\u00e1t\u00ed 409 "
            "a tahle verze ho \u010dte \u0161patn\u011b: tv\u00e1\u0159\u00ed se, \u017ee ulo\u017eila, a \u0159\u00e1dek si "
            "m\u00edsto toho **sama sma\u017ee z telefonu** (t\u00fdk\u00e1 se v\u0161ech APK od "
            "Sprintu 8). (2) \U0001f4d6 **katalog j\u00eddel se o\u0159\u00edzne na 100 polo\u017eek** "
            "\u2014 a to \u26d4 nejen p\u0159i v\u00fdpisu, ale i p\u0159i odes\u00edl\u00e1n\u00ed na server. "
            "(3) \U0001f4f7 fotky u polo\u017eek katalogu **zmiz\u00ed p\u0159i p\u0159einstalaci** "
            "(neum\u00ed je nahr\u00e1t na server). (4) \U0001f4f7 sken \u010d\u00e1rov\u00e9ho k\u00f3du ani "
            "hled\u00e1n\u00ed v datab\u00e1zi j\u00eddel \u26d4 **nenab\u00eddne d\u00e1vku inzulinu**. "
            "(5) \u2696\ufe0f nese zn\u011bn\u00ed souhlas\u016f **4.0**, server u\u017e m\u00e1 **5.0** "
            "(v\u011bta o lh\u016ft\u011b 10 dn\u016f) \u2014 potvrzen\u00ed nov\u00e9ho zn\u011bn\u00ed tu "
            "\u26d4 nejde dokon\u010dit. \u2b50 Alarmy, glyk\u00e9mie a bolusov\u00e1 kalkula\u010dka "
            "**funguj\u00ed d\u00e1l norm\u00e1ln\u011b** \u2014 proto \u26a0\ufe0f, \u26d4 ne \U0001f534. "
            "\u2b50 Doporu\u010den\u00ed: po\u0161lete \u010dlov\u011bku APK **1.14.0**. "
            "\u2500\u2500\u2500 P\u016fvodn\u011b v t\u00e9hle verzi p\u0159ibylo: "
            "\u2696\ufe0f **Dv\u011b pravdiv\u00e9 v\u011bty nav\u00edc.** (1) Z\u00e1sady ochrany "
            "\u00fadaj\u016f u\u017e ⛔ nejmenuj\u00ed Nightscout, InfluxDB ani Home Assistant \u2014 "
            "ty integrace byly **17. 9. smaz\u00e1ny**, ale text o nich mluvil d\u00e1l "
            "ve v\u0161ech t\u0159ech jazyc\u00edch. (2) P\u0159ep\u00edna\u010d souhlasu i re-consent "
            "uk\u00e1\u017eou **v\u011btu ze serveru** m\u00edsto obecn\u00e9ho \u201eZm\u011bnu se nepoda\u0159ilo "
            "ulo\u017eit\u201c \u2014 dokon\u010den\u00ed rozhodnut\u00ed majitele z 18. 9., bod 10. "
            "\U0001f517 **Vy\u017eaduje backend 1.25.0+** (`shown_locale`, migrace 0086): "
            "doklad o souhlasu te\u010f nese jazyk, kter\u00fd \u010dlov\u011bk OPRAVDU \u010detl. "
            "\u2b50 Od t\u00e9hle verze m\u00e1 dohled pr\u00e1vo hl\u00e1sit \u2754 "
            "`hc_permissions_unknown` \u2014 u star\u0161\u00edch APK ⛔ ne, tam je ticho "
            "**o\u010dek\u00e1van\u00e9**, ⛔ ne nev\u011bdomost."
        ),
    },
    "1.12.0": {
        # 🧹 U14 (18. 10. 2026, nekonzistence D2 z KONTROLA-U12): VERDICT_OK →
        # VERDICT_KNOWN_ISSUE — K-U11-1 (služba na pozadí neběží) platí i tady,
        # opraveno až v 1.32.0. Původní poznámka zůstala.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "\U0001f517 **\u0158et\u011bz o opr\u00e1vn\u011bn\u00ed k Health Connectu je uzav\u0159en\u00fd.** "
            "Appka kone\u010dn\u011b pos\u00edl\u00e1 `hc_permissions_granted` (backend ho "
            "p\u0159ij\u00edm\u00e1 od 1.24.0) \u21d2 dohled u\u017e **v\u00ed**, jestli m\u00e1 appka "
            "opr\u00e1vn\u011bn\u00ed \u2014 do te\u010f to poznal a\u017e podle toho, \u017ee p\u0159estala "
            "chodit data. \u2b50 T\u0159i stavy: \u2705 / \u26d4 / \u2754 **nev\u00edme**. "
            "\u26a0\ufe0f \u010c\u00e1ste\u010dn\u011b udělen\u00e1 opr\u00e1vn\u011bn\u00ed = `false`. "
            "\U0001f4ca **Statistiky u\u017e nelžou**: `StatisticsService` p\u0159estal "
            "polykat chyby \u2014 do 1.11.0 vracel p\u0159i 500 pr\u00e1zdno, tak\u017ee appka "
            "\u0159\u00edkala \u201cnem\u00e1te data\u201d i kdy\u017e se jen nena\u010detla. Te\u010f t\u0159i stavy: "
            "\u2705 ok / \u2754 nena\u010detlo se / \u2b55 pr\u00e1zdno."
        ),
    },
    "1.11.0": {
        # 🧹 U14 (18. 10. 2026, nekonzistence D2 z KONTROLA-U12): VERDICT_OK →
        # VERDICT_KNOWN_ISSUE — K-U11-1 (služba na pozadí neběží) platí i tady,
        # opraveno až v 1.32.0. Původní poznámka zůstala.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "Jako 1.10.0 + \U0001f4f1 **bal\u00ed\u010dek B2: tep a opr\u00e1vn\u011bn\u00ed \u0159\u00edkaj\u00ed pravdu**. "
            "\U0001f501 **Cache opr\u00e1vn\u011bn\u00ed se obnov\u00ed i p\u0159i n\u00e1vratu do appky**, "
            "\u26d4 ne jen p\u0159i startu \u2014 do 1.10.0 mohl dohled t\u00fddny vid\u011bt "
            "opr\u00e1vn\u011bn\u00ed, kter\u00e9 u\u017e u\u017eivatel odebral. "
            "\u23f1\ufe0f **Garmin karta uk\u00e1\u017ee st\u00e1\u0159\u00ed KA\u017dD\u00c9 metriky** zvl\u00e1\u0161\u0165 "
            "(blok `metrics` z `/latest`) \u2014 do 1.10.0 se star\u0161\u00ed hodnota "
            "tv\u00e1\u0159ila stejn\u011b \u010derstv\u011b jako hlavi\u010dka karty. "
            "\u23f0 **P\u0159esn\u00e9 bud\u00edky maj\u00ed \u0159\u00e1dek v Nastaven\u00ed** \u2014 \u2b50 uk\u00e1\u017ee se "
            "**jen kdy\u017e opr\u00e1vn\u011bn\u00ed prokazateln\u011b chyb\u00ed**; \u2754 \u201cnev\u00edme\u201d ml\u010d\u00ed. "
            "\U0001f4ca Statistiky (ISF, d\u00e1vkov\u00e1n\u00ed dle kategorie) u\u017e "
            "\u26d4 nemiz\u00ed beze slova. "
            "\U0001f9ed Pr\u016fvodce po\u0161le tep **hned po dokon\u010den\u00ed** \u2014 do 1.10.0 "
            "dohled nov\u00fd telefon nevid\u011bl a\u017e do dal\u0161\u00edho cyklu."
        ),
    },
    "1.10.0": {
        # 🧹 U14 (18. 10. 2026, nekonzistence D2 z KONTROLA-U12): VERDICT_OK →
        # VERDICT_KNOWN_ISSUE — K-U11-1 (služba na pozadí neběží) platí i tady,
        # opraveno až v 1.32.0. Původní poznámka zůstala.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "Jako 1.9.1 + \U0001f534 **tri opravy pravdomluvnosti** nalezene "
            "majitelem na telefonu. "
            "\u23f1\ufe0f **Platnost odkazu na zpravu uz appka NEPISE "
            "natvrdo.** Do 1.9.1 tam stalo *\u201ePlatnost 7 dni\u201c*, "
            "zatimco server zkratil TTL na **48 h** uz pri cervencovem auditu "
            "(AUD7-005) \u21d2 appka mesice tvrdila 7 dni u odkazu, ktery "
            "umrel za dva. Nove se bere `expires_at` ze serveru. "
            "\u23f1\ufe0f **LHUTA NA SOUHLAS: appka ji rekne predem i potom.** "
            "Do 1.9.2 appka o lhute \u26d4 NEVEDELA NIC \u2014 slovo "
            "*\u201elhuta\u201c* ani *\u201ezastavi\u201c* nebylo v dialogu "
            "\u26d4 ani jednou, a strop *\u201e3\u00d7 a dost\u201c* platil "
            "jen na dialog v appce \u21d2 kdo appku 10 dni neotevrel, dostal "
            "\u26d4 NULA upozorneni. Nove: karta s odpoctem (kolik zbyva, "
            "co se pozastavi, \u2b50 ze ALARMY BEZI DAL), **tri notifikace** "
            "(1. den / pulka / posledni den, pak \U0001f507 ticho), po lhute "
            "**dialog jednou** s proklikem a **trvaly pasek** na Prehledu. "
            "\u26d4 Pri vypnute variante C appka o zastaveni \u26d4 nerekne "
            "ANI SLOVO \u2014 *nesmime hrozit necim, co neudelame*. "
            "\U0001f517 **SEZNAM VYDANYCH ODKAZU** \u2014 nova obrazovka "
            "*Export \u2192 Vydane odkazy*. Slib *\u201ezneplatnit v "
            "seznamu vydanych odkazu\u201c* byl do 19. 9. \U0001f534 **lez**: "
            "ten seznam \u26d4 NEEXISTOVAL a `POST /export/tokens/{id}/revoke` "
            "mobil \u26d4 nikdy nevolal. Ted seznam je \u2014 obdobi zpravy, "
            "kolik zbyva, kolikrat ji nekdo otevrel, **Sdilet** a "
            "**Zneplatnit**. "
            "\u2699\ufe0f **Vyzaduje backend \u2265 1.22.0** "
            "(`GET /api/v1/export/tokens`); se starsim backendem obrazovka "
            "hlasi chybu \u2014 \u26d4 nic jineho se nerozbije. "
            "\U0001f512 URL drzi **telefon** (`flutter_secure_storage`), "
            "protoze server ji \u26d4 ukazat NEUMI (SHA-256 otisk). "
            "\u26a0\ufe0f Po preinstalovani appky URL \u26d4 nebude \u2014 "
            "\u2b50 appka to **rekne nahlas** a zneplatnit odkaz jde dal. "
            "\U0001f4f1 Dialog po vygenerovani uz se \u26d4 neorezava za "
            "systemovym menu (`isScrollControlled`). "
            "\u26d4\u26d4 Bolusova kalkulacka, IOB ani prahy alarmu se "
            "\u26d4 NEMENI."
        ),
    },
    "1.9.1": {
        # 🧹 U14 (18. 10. 2026, nekonzistence D2 z KONTROLA-U12): VERDICT_OK →
        # VERDICT_KNOWN_ISSUE — K-U11-1 (služba na pozadí neběží) platí i tady,
        # opraveno až v 1.32.0. Původní poznámka zůstala.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "Cílová kombinace s backendem ≥ 1.21.0 (schéma **0084**). "
            "⚖️ **Vydání odkazu na zprávu se potvrzuje POKAŽDÉ "
            "znovu.** Dřív to bylo za trvalým souhlasem `report_sharing`; ten "
            "účel byl odebrán a nahradilo ho potvrzení úkonu "
            "(`sharing_acknowledged`) + doklad na tokenu "
            "(`report_tokens.sharing_acknowledged_at`). Dialog před "
            "generováním nově říká, že vznikne **veřejný odkaz na 48 h**, "
            "který jde zneplatnit. "
            "\U0001f507 **Appka řekne, když server něco zastaví po lhůtě** "
            "(varianta C3): karta „Něco jsme pozastavili\" nahoře v "
            "Nastavení → Souhlasy, s důvodem doslova ze serveru. "
            "⭐ Karta výslovně říká, že **glykemické alarmy běží dál**. "
            "⏸️ Dokud je `RECONSENT_ZASTAVIT_PO_LHUTE` vypnuté, "
            "ta karta ⛔ nikdy nevznikne. "
            "\U0001f5e3️ Chyba při vytváření odkazu už ukáže **českou "
            "větu ze serveru**, ⛔ ne `DioException`. "
            "⛔⛔ Bolusová kalkulačka, IOB ani prahy glykemických "
            "alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.9.0": {
        # 🧹 U14 (18. 10. 2026, nekonzistence D2 z KONTROLA-U12): VERDICT_OK →
        # VERDICT_KNOWN_ISSUE — K-U11-1 (služba na pozadí neběží) platí i tady,
        # opraveno až v 1.32.0. Původní poznámka zůstala.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "Cílová kombinace s backendem \u2265 1.18.0 (schéma **0083**). "
            "\U0001f463 **Nula kroků je NAMĚŘENÁ hodnota.** Den, kdy pacient "
            "neušel ani krok, dorazí na server jako **0**, ⛔ ne jako „o tom dni "
            "nic nevíme\" — ale ⭐ jen když má Health Connect ten den vůbec "
            "nějaké záznamy (jinak ⛔ zůstává „nevíme\"). "
            "\u26a0\ufe0f **Čísla v sestavě pro lékařku se tím MĚNÍ** (korelace "
            "kroky × glykémie, TAR po pohybu, odznaky pokrytí, počet dnů "
            "s kroky) — ⛔ není to regrese, je to oprava. "
            "\U0001f4ca **Popisek rozmezí TIR na Statistikách už nelže:** stavěl "
            "se natvrdo jako „3.9–10.0\", zatímco backend 1.18.0 počítá TIR "
            "za **cílem pacienta**. Nově se bere z `tir_low`/`tir_high` "
            "z `/statistics/cgm-stats`; se starším serverem spadne na 3,9–10,0. "
            "⛔⛔ Bolusová kalkulačka, IOB ani prahy glykemických alarmů se "
            "⛔ NEMĚNÍ — kroky do nich ⛔ vůbec nevstupují (ověřeno grepem)."
        ),
    },
    "1.8.0": {
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "Cílová kombinace s backendem ≥ 1.17.0 (schéma **0083**). "
            "\U0001f4c9 **Rychlost změny glykémie: „3 proti 3\".** Predikční hypo "
            "varování (notifikace id 31) se počítá z **průměru 3 novějších bodů "
            "proti průměru 3 starších**, ⛔ ne ze dvou sousedních. "
            "\U0001f4ca Změřeno simulací na **140 589 skutečných bodech za 151 "
            "dní**: **19,4 → 12,5 planých poplachů denně**, přesnost "
            "**16,4 % → 25,6 %**. ⇒ Do teď bylo **5 ze 6 predikcí planých**. "
            "⚠️ **Cena, ⛔ nezamlčená:** 505 místo 522 zachycených epizod "
            "za 151 dní (~1 za 9 dní). ⭐ Ta epizoda ⛔ NEZMIZÍ z alarmů — "
            "ohlásí ji normální alarm na 3,9. **Platí se náskokem, ⛔ ne "
            "varováním.** "
            "\U0001f534 **Dexcomu se ⛔ NEMĚNÍ NIC** — simulace měřila jen Libre, "
            "takže se hustota měření zjišťuje z dat a průměruje se pouze "
            "u hustého zdroje (≤ 90 s mezi body). "
            "\U0001f5d1️ **Zmizela sekce „Nastavení → Integrace\"** (Home Assistant, "
            "InfluxDB, Nightscout) a krok „Integrace\" v průvodci. Ta pole se "
            "ukládala do trezoru a ⛔ **nikdo je nikdy nepřečetl**. "
            "⛔⛔ Matematika bolusu, IOB, COB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.7.0": {
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "Cílová kombinace s backendem ≥ 1.15.0 (schéma **0083**). "
            "⭐ **Dojednán audit Codexu — poslední tři nálezy.** "
            "\U0001f534 **AUD-03 (zbytek): vynucené odhlášení už není tiché.** "
            "Když serveru 2× selže obnova přihlášení, stojí sběr i alarmy — "
            "do teď se to člověk dozvěděl až za **45 minut** z pojistky mrtvého "
            "muže, a to hláškou, která ⛔ neřekla PROČ. Nově: notifikace "
            "**HNED** (vlastní kanál) + trvalý příznak + červená karta na "
            "přihlašovací obrazovce. Po přihlášení se monitoring vrátí sám. "
            "⛔ Žádný tichý pokus o přihlášení — rozhodnutí majitele. "
            "\U0001f7e1 **AUD-06:** pozdní odpověď účtu A už ⛔ nepřepíše záměry "
            "účtu B (zapisuje se jen při shodě účtu). ⛔ Alarmů se to netýkalo. "
            "⛔⛔ Matematika bolusu, IOB, COB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.6.1": {
        # 🔴 V5-D (V3-18, O98 → „zbytek dle doporučení", 26. 9. 2026):
        # VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE — vynucené odhlášení ⇒ alarmy stojí.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⛔ **Známá závada (opraveno až v APK 1.7.0):** vynucené "
            "odhlášení je TICHÉ (AUD-03, zbytek) — když 2× selže obnova "
            "přihlášení, stojí sběr dat i alarmy a člověk se to dozví až za "
            "~45 min z pojistky mrtvého muže, a to bez udání důvodu. "
            "Pošlete novou APK. "
            "C\u00edlov\u00e1 kombinace s backendem \u2265 1.14.0 (sch\u00e9ma **0083**). "
            "\U0001f525 **Nalezena p\u0159\u00ed\u010dina, pro\u010d se od 1.5.0 neuk\u00e1zal dialog "
            "p\u0159ed odvol\u00e1n\u00edm souhlasu s integracemi.** Router vyhazuje "
            "`HTTPException(detail={...})`, ale glob\u00e1ln\u00ed obslu\u017en\u00e1 rutina "
            "`backend/main.py:638` ka\u017edou chybu p\u0159ebaluje na "
            "`{\"error\": ..., \"status_code\": ...}` \u21d2 kl\u00ed\u010d `detail` po dr\u00e1tu "
            "\u26d4 **neexistuje** a appka odm\u00edtnut\u00ed nepoznala. "
            "\u2b50 Nov\u00fd rozbalova\u010d zkou\u0161\u00ed `error` \u2192 `detail` \u2192 hol\u00e9 t\u011blo a "
            "rozhoduje podle p\u0159\u00edtomnosti `code`, \u26d4 ne podle jm\u00e9na obalu. "
            "\U0001fa93 Testy to nechytily, proto\u017ee si tvar **vymyslely** na obou "
            "stran\u00e1ch; nov\u00fd spole\u010dn\u00fd test te\u010f \u010dte `main.py` i mobiln\u00ed soubor. "
            "\u26d4\u26d4 Matematika bolusu, IOB, COB ani prahy alarm\u016f se \u26d4 NEM\u011aN\u00cd."
        ),
    },
    "1.6.0": {
        # 🔴 V5-D (V3-18, O98 → „zbytek dle doporučení", 26. 9. 2026):
        # VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE — vynucené odhlášení ⇒ alarmy stojí.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⛔ **Známá závada (opraveno až v APK 1.7.0):** vynucené "
            "odhlášení je TICHÉ (AUD-03, zbytek) — když 2× selže obnova "
            "přihlášení, stojí sběr dat i alarmy a člověk se to dozví až za "
            "~45 min z pojistky mrtvého muže, a to bez udání důvodu. "
            "Pošlete novou APK. "
            "\u26a0\ufe0f **Nepojede na n\u00ed:** dialog p\u0159ed odvol\u00e1n\u00edm integrac\u00ed "
            "\u26d4 nefunguje \u2014 appka hled\u00e1 t\u011blo chyby v kl\u00ed\u010di `detail`, kter\u00fd "
            "server neposl\u00e1 (bal\u00ed do `error`). \u2b50 Um\u00ed ale zapsat PRO\u010c, a pr\u00e1v\u011b "
            "to p\u0159\u00ed\u010dinu odhalilo. Opraveno v 1.6.1. "
            "P\u016fvodn\u00ed pozn\u00e1mka: "
            "C\u00edlov\u00e1 kombinace s backendem \u2265 1.14.0 (sch\u00e9ma **0083**). "
            "\u2b50 **Odvol\u00e1n\u00ed souhlasu s integracemi kone\u010dn\u011b \u0159\u00edk\u00e1 PRAVDU "
            "a plat\u00ed VSUDE.** T\u0159i opravy:\n"
            "\u2b50 **Dialog byl jen na JEDN\u00c9 obrazovce.** `reconsent_page` "
            "(nov\u00e9 zn\u011bn\u00ed souhlas\u016f) odvol\u00e1vala \u26d4 \u00fapln\u011b bez varov\u00e1n\u00ed \u21d2 "
            "odtud si \u010dlov\u011bk mohl vypnout sb\u011br \u2014 a s n\u00edm no\u010dn\u00ed alarmy \u2014 "
            "**potichu**. Ob\u011b cesty te\u010f vedou p\u0159es jednu funkci.\n"
            "\u2b50 **Jm\u00e9na zdroj\u016f pos\u00edl\u00e1 server.** Appka si je p\u0159ekl\u00e1dala sama "
            "a m\u011bla `klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'` \u21d2 "
            "**Garmin by se u\u017eivateli uk\u00e1zal jako \u201eFreeStyle Libre\u201c**. "
            "Nezn\u00e1m\u00fd kl\u00ed\u010d se te\u010f \u0159ekne jako nezn\u00e1m\u00fd.\n"
            "\u26a0\ufe0f **\u010cern\u00e1 sk\u0159\u00ed\u0148ka.** 15. 9. se stalo, \u017ee server 409 poslal, "
            "t\u011blo bylo spr\u00e1vn\u00e9 \u2014 a dialog se p\u0159esto neuk\u00e1zal; m\u00edsto n\u011bj "
            "obecn\u00e9 \u201eZm\u011bnu se nepoda\u0159ilo ulo\u017eit\u201c. \u2753 **P\u0159\u00ed\u010dina se "
            "nena\u0161la** (reprodukce p\u0159es skute\u010dnou obrazovku proch\u00e1z\u00ed). "
            "Nov\u00fd k\u00f3d proto p\u0159i ka\u017ed\u00e9m takov\u00e9m selh\u00e1n\u00ed s\u00e1m zap\u00ed\u0161e PRO\u010c "
            "(`ConsentRevoke.dialogNeprobehl`). \u21d2 Dal\u0161\u00ed v\u00fdskyt u\u017e \u26d4 nebude "
            "n\u011bm\u00fd.\n"
            "\u26d4\u26d4 Matematika bolusu, IOB, COB ani prahy alarm\u016f se \u26d4 NEM\u011aN\u00cd."
        ),
    },
    "1.5.0": {
        # 🔴 V5-D (V3-18, O98 → „zbytek dle doporučení", 26. 9. 2026):
        # VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE — vynucené odhlášení ⇒ alarmy stojí.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⛔ **Známá závada (opraveno až v APK 1.7.0):** vynucené "
            "odhlášení je TICHÉ (AUD-03, zbytek) — když 2× selže obnova "
            "přihlášení, stojí sběr dat i alarmy a člověk se to dozví až za "
            "~45 min z pojistky mrtvého muže, a to bez udání důvodu. "
            "Pošlete novou APK. "
            "\u26a0\ufe0f **Nepojede na n\u00ed:** dialog p\u0159ed odvol\u00e1n\u00edm integrac\u00ed "
            "chyb\u00ed na obrazovce nov\u00e9ho zn\u011bn\u00ed souhlas\u016f (`reconsent`) \u21d2 "
            "odtud se sb\u011br vypne **potichu**. \u26a0\ufe0f A 15. 9. se na n\u00ed "
            "prok\u00e1zalo, \u017ee dialog neuk\u00e1zala ani v Nastaven\u00ed \u2014 m\u00edsto n\u011bj "
            "\u201eZm\u011bnu se nepoda\u0159ilo ulo\u017eit\u201c. \u2b50 Jinak pln\u011b funk\u010dn\u00ed. "
            "P\u016fvodn\u00ed pozn\u00e1mka: Cílová kombinace s backendem \u2265 1.13.0. \u2b50 **Jediná změna: "
            "odvolání souhlasu s integracemi VAROVÁ PŘEDEM.** Backend 1.13.0 "
            "při odvolání `third_party_integrations` opravdu zastaví sběr — "
            "a u člověka jen s Dexcomem tím končí i noční hypo alarmy. "
            "Appka proto ukáže dialog, který řekne KONKRÉTNĚ, co se vypne "
            "(\u201eZastaví se sběr dat z: Dexcom\u201c), včetně věty o alarmech. "
            "\u26a0\ufe0f **Starší APK to neumí** \u21d2 odvolání integrací z nich "
            "\u26d4 NEPROJDE (server vrátí 409). \u2b50 Je to záměrně bezpečnější "
            "než tiché vypnutí alarmů. "
            "\u26d4\u26d4 Matematika bolusu, IOB, COB ani prahy alarmů se \u26d4 NEMĚNÍ."
        ),
    },
    "1.4.0": {
        # 🔴 V5-D (V3-18, O98 → „zbytek dle doporučení", 26. 9. 2026):
        # VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE — vynucené odhlášení ⇒ alarmy stojí.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⛔ **Známá závada (opraveno až v APK 1.7.0):** vynucené "
            "odhlášení je TICHÉ (AUD-03, zbytek) — když 2× selže obnova "
            "přihlášení, stojí sběr dat i alarmy a člověk se to dozví až za "
            "~45 min z pojistky mrtvého muže, a to bez udání důvodu. "
            "Pošlete novou APK. "
            "\u26a0\ufe0f **Nepojede na ní:** odvolání souhlasu s integracemi "
            "(server 1.13.0+ vrátí 409 a appka neumí ukázat potvrzovací "
            "dialog). \u2b50 Jinak plně funkční. Původní poznámka: Cílová kombinace s backendem ≥ 1.12.0 (schéma 0082) — ⛔ žádná "
            "změna serverového rozhraní, ⛔ žádná migrace. ⚠️ Minor je to "
            "proto, že se **třikrát sáhlo na ALARMOVOU CESTU** "
            "(příručka 40, kap. 2.2):\n"
            "⭐ **AUD-03 — výpadek sítě už NEODHLAŠUJE.** Jedna `401` "
            "a dva neúspěšné pokusy o obnovu kvůli mizerné síti dřív "
            "skončily `forceLogout()`, který zastavil monitoring "
            "a **odzbrojil pojistku mrtvého muže**. ⇒ Do rána nikdo "
            "nevyhodnocoval hypo alarmy a nepřišlo ani varování. Nově se "
            "odhlašuje ⛔ JEN při prokázaném odmítnutí (401/403 na obnově).\n"
            "⭐ **AUD-04 — chyba čtení tokenu už NEVYPRAZDŇUJE trezor.** "
            "`deleteAll()` bral i šifrovací klíč databáze, přihlášení "
            "k Dexcomu/LLU, **prahy alarmů** a spárování senzoru Libre 3; "
            "databáze se pak fyzicky smazala i s nenasyncovanými záznamy. "
            "Nově se uklízí jmenovitě a nečitelná DB jde do karantény.\n"
            "⭐ **AUD-02 — přepnutí účtu už nedědí cizí prahy.** Účtu B "
            "zůstávaly viset `notif_low/high_threshold` účtu A i "
            "**naměřená glykémie a čas** předchozího člověka "
            "(`bgcgm_prev_alarm_value_*`), které mohly první měření "
            "zahodit a alarm UMLČET.\n"
            "⚠️ **ZMĚNA CHOVÁNÍ:** přepnutí účtu teď maže VŠECHNA osobní "
            "nastavení (prahy, průvodce, spárování senzoru, biometrii, "
            "integrace). Do stažení nastavení nového účtu platí **výchozí "
            "prahy 3,9 / 10,0** a appka to hlásí bannerem.\n"
            "⛔⛔ Matematika bolusu, IOB ani COB se ⛔ NEMĚNÍ."
        ),
    },
    "1.3.3": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE.
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + (
            "⛔ **Známá závada (opraveno až v APK 1.4.0):** výpadek sítě ji může odhlásit a tím "
            "zastavit vyhodnocování hypo alarmů **bez varování** (AUD-03); "
            "jedna chyba bezpečného úložiště jí smaže databázi "
            "i přihlášení k CGM (AUD-04); po přepnutí účtu alarmuje podle "
            "prahů předchozího člověka (AUD-02). ⭐ Jinak plně funkční. "
            "Původní poznámka k vydání: "
            "Cílová kombinace s backendem ≥ 1.12.0 (schéma 0082), stejně "
            "jako 1.3.2 — ⛔ žádná změna serverového rozhraní, ⛔ žádná "
            "migrace. Patch je ČISTĚ DIAGNOSTICKÝ: ⭐ **HTTP 409 z "
            "duplicitního pushe (`POST /api/v1/meals/`) se v chybové "
            "telemetrii hlásí jako vlastní druh `SyncDuplicate.409` "
            "s kódem `sync_duplicate`** místo obecného "
            "`DioException.badResponse.409`. Důvod: ~42 takových záznamů "
            "za 4 dny (napříč VŠEMI verzemi APK) zaplavilo chybový log "
            "a 10. 9. v nich zapadl skutečný `_TypeError` z poplachu. "
            "⛔⛔ **409 ze souhlasů (`/api/v1/consents*`, "
            "`text_hash_mismatch`) a z bolus kalkulačky zůstává PLNOU "
            "chybou** — rozhoduje endpoint, ⛔ ne stavový kód; co není "
            "jmenovitě povolené, je chyba (fail-safe). ⛔ Záznam se "
            "nezahazuje, jen mění kbelík. "
            "⚠️ **V dohledu se proto jednou objeví „nová chyba "
            "`SyncDuplicate.409`\" — je to očekávané, ⛔ ne porucha.** "
            "⛔⛔ Alarmy, CGM polling, IOB ani bolus se nemění. "
            "(Příručka 40, matice 3.2.)"
        ),
    },
    "1.3.2": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "Cílová kombinace s backendem ≥ 1.12.0 (schéma 0082), stejně "
            "jako 1.3.1 — ⛔ žádná změna serverového rozhraní, ⛔ žádná "
            "migrace. Patch je ČISTĚ ZOBRAZOVACÍ: ⭐ **glykémie starší než "
            "60 minut se na Přehledu ani na detailu čidla nekreslí jako "
            "číslo** — místo velkého čísla se šipkou trendu je prázdný stav "
            "„Nemáme aktuální glykémii\" s časem poslední hodnoty, zdrojem "
            "a výzvou zkontrolovat senzor/přihlášení. Důvod: 10. 9. 2026 "
            "vypadl Dexcom Share, appka podle preference zdroje spadla na "
            "Libre, který neměřil 14 dní, a na obrazovce svítilo velké "
            "zelené `4.7 →`; stáří i zdroj tam napsané byly, ⚠️ ale drobným "
            "písmem vedle. ⭐ Chybějící razítko se nově chová jako STARÉ "
            "(fail-safe), ⛔ nikdy jako čerstvé. "
            "⛔⛔ **Alarmy, IOB ani bolus kalkulačka se nemění** — prahové "
            "alarmy dál vyhodnocuje `checkGlucoseAlarm` per zdroj a "
            "zobrazovací práh se v alarmové cestě ani neimportuje (hlídá "
            "test). ⛔ Server o téhle změně neví. "
            "(Příručka 40, matice 3.2.)"
        ),
    },
    "1.3.1": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "Cílová kombinace s backendem ≥ 1.12.0 (schéma 0081), stejně "
            "jako 1.3.0 — ⛔ žádná změna serverového rozhraní. Patch: "
            "⭐ **rozdělaný onboarding si pamatuje `id` kroku, ⛔ ne pořadové "
            "číslo** — vložení kroku do průvodce už uživatele neposune "
            "dopředu přes povinný krok (cílové rozmezí → prahy alarmů). "
            "Staré uložené číslo (≤ 1.3.0) se při prvním otevření přeloží "
            "podle pořadí a přepíše na `id`; ⛔ nikdo nezačíná od začátku. "
            "Postup je jen v telefonu (secure storage), server o něm neví. "
            "⭐ Dále (M-03): hlášky o výpadku zdroje dat („data nepřicházejí\" / "
            "„data chybí\") chodí na tichý kanál `data_source_contradiction` "
            "(„Zdroje dat\", ⛔ bez zvuku/vibrace/DND) místo na kanál glykémie "
            "`cgm_foreground` — pacient si je může ztlumit zvlášť; při selhání "
            "založení kanálu jdou jako dosud (fail-open). (M-09): na stránce "
            "Notifikace přibyl odkaz „Zdroje dat\" do Zdraví & wearables — "
            "⛔ jen odkaz, ne přepínač. ⛔ Nic z toho nemění server. "
            "(Příručka 40, matice 3.2.)"
        ),
    },
    "1.3.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "Cílová kombinace s backendem ≥ 1.12.0 (schéma 0081), stejně "
            "jako 1.2.0. ⭐ Nově **tichá notifikace „{zdroj}: data chodí, ale "
            "máte je vypnuté\"** — když pacient zařízení označil „Nepoužívám\" / "
            "„Dočasně nehlídat\" a server přesto hlásí čerstvá data "
            "(`receiving_anyway`). Vlastní kanál `data_source_contradiction` "
            "s nízkou důležitostí (⛔ bez zvuku, vibrace i DND), nejvýš "
            "jednou za epizodu a 1× za 30 dní na zdroj, ⛔ nikdy 22–8 h. "
            "Vyhodnocuje se jen v popředí (otevření appky), ⛔ ne v alarmové "
            "smyčce. ⚠️ Se starším backendem (bez pole `receiving_anyway`) "
            "notifikace prostě nevznikne; ⭐ alarmy, sync i kalkulačka jedou "
            "beze změny. (Příručka 40, matice 3.2.)"
        ),
    },
    "1.2.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "Cílová kombinace s backendem ≥ 1.12.0 (schéma 0081). "
            "⭐⭐ **Pacient si sám řekne, která zařízení používá** — Menu → "
            "Zdraví & wearables → „Moje zdroje dat\" (Používám / Dočasně "
            "nehlídat / Nepoužívám) a volitelný krok ve wizardu. Zdroj "
            "označený „nepoužívám\" ⛔ neposílá upozornění, ⛔ nekreslí kartu "
            "a ⛔ není v reportu. ⚠️ „Nepoužívám\" ⛔ **NEMAŽE token ani "
            "data** — odpojení je jiná akce (appka se na to ptá zvlášť). "
            "⭐ Seznam zdrojů chodí ze serveru, takže nový wearable se ukáže "
            "⛔ bez nového APK. 🩺 Součástí je i vendorovaný fork balíčku "
            "`health` — nativní pád v Health Connectu už ⛔ nebere s sebou "
            "proces, ve kterém běží alarmy. "
            "⚠️ Se starším backendem (< 1.12.0) sekce „Moje zdroje dat\" "
            "hlásí chybu načtení; ⭐ zbytek appky včetně alarmů funguje "
            "normálně. (Příručka 40, matice 3.2.)"
        ),
    },
    "1.1.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "Cílová kombinace s backendem ≥ 1.9.2 (schéma 0079). ⭐ Oproti "
            "1.0.1: Health Connect se čte při každém probuzení appky a "
            "doplňuje mezery (7 dní zpět), zpráva predikční notifikace hypo "
            "už ⛔ neukazuje nemožná čísla a nedoporučuje sacharidy nad "
            "uživatelovým prahem, a z hlavní obrazovky ⛔ zmizely obě "
            "predikční plochy (karta „~X za 30 min“ i dlaždice ~10/~15 min) "
            "— ⭐ naměřená rychlost `Δ/min` zůstala. "
            "(Příručka 40, matice 3.2.)"
        ),
    },
    "1.0.1": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "⭐ Alarmy, synchronizace i bolusová kalkulačka fungují normálně. "
            "⚠️ Health Connect se dotahuje jen na pozadí (mezery v datech se "
            "nedoplňují) a na hlavní obrazovce jsou ještě predikční plochy, "
            "které ⛔ při prudkém pádu ukazovaly ořezané, ale uvěřitelné "
            "číslo. (Matice 3.2, řádek 1 — do 7. 9. 2026 cílová kombinace.)"
        ),
    },
    "1.0.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE (AUD-02/03/04,
        # opraveno až v 1.4.0 — viz řádek 1.3.3 a CHANGELOG-APK `## [1.4.0+9]`).
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): VERDICT_KNOWN_ISSUE → VERDICT_KNOWN_ISSUE —
        # služba na pozadí neběží (K-U11-1), opraveno v 1.32.0.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": _ZAVADA_APK_K_U11_1 + _DOPORUCENI_APK_U14 + _ZAVADA_APK_PRED_1_4_0 + (
            "Telefon NEPOSÍLÁ heartbeat — v dohledu proto chybí oprávnění, "
            "stav sledování i „tep telefonu“ a stránka Pacienti o něm ví jen "
            "to, co dorazí ze senzoru. ⭐ Alarmy, synchronizace i bolusová "
            "kalkulačka fungují normálně. (Matice 3.2, řádek 3.)"
        ),
    },
}

#: Totéž pro backend. ⚠️ Verze < 1.8.0 se sem nikdy nedostane — starší backend
#: svoji verzi vůbec neposílá a skončí jako ❔ (což je pravda: nevíme).
BACKEND_COMPATIBILITY: dict[str, dict[str, str]] = {
    "1.56.11": {
        # 🚆 7. 12. 2026 — Sestava 1.0.0 (VS-5): jen `RELEASE_TAG = "sestava-1.0.0"`.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.11]`. ⛔ Bez migrace (schéma 0109),
        # žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🚆 Server Sestavy 1.0.0 (první veřejná verze): nese značku vydání `sestava-1.0.0` — kontrola "
            "nové verze ji porovná s posledním vydáním na GitHubu. Obsahuje vše z 1.56.10 (report pro "
            "lékaře, nejnovější APK 1.52.0) i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. ⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.10": {
        # ⭐ 7. 12. 2026 — report pro lékaře (V7-5 / V7-8) + `LATEST_APP_VERSION` → 1.52.0.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.10]`. ⛔ Bez migrace (schéma 0109),
        # žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🖨️ Report pro lékaře: pruh odkazuje na tlačítko „Tisknout / Uložit PDF“, v PDF bez "
            "velkých prázdných míst, AGP přes šířku stránky. Hlásí telefonům nejnovější APK 1.52.0. "
            "Obsahuje vše z 1.56.9 i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.9": {
        # ⭐ 2. 12. 2026 — jen `LATEST_APP_VERSION` → 1.51.0 (vydání APK 1.51.0).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.9]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "📱 Hlásí telefonům nejnovější APK 1.51.0. Obsahuje vše z 1.56.8 "
            "(PDF reportu z telefonu s grafy) i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.8": {
        # ⭐ 2. 12. 2026 — oprava tisku reportu pro lékaře (Zkušebna RL-4).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.8]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🖨️ Report pro lékaře: PDF uložené z telefonu má grafy (dřív prázdná "
            "místa) a tlačítko „Tisknout / Uložit PDF“ je v telefonu vidět. "
            "Obsahuje vše z 1.56.7 (LATEST 1.50.0, nginx resolver) "
            "i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.7": {
        # ⭐ 1. 12. 2026 — vydání s APK 1.50.0 (KONTROLA-VYDANI-1.50.0 V5-1).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.7]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "📱 `LATEST_APP_VERSION` → **1.50.0** (vlastní přehrávač alarmu). "
            "🌐 nginx překládá adresu backendu průběžně (po výměně hesla DB "
            "nebo výpadku databáze už ne 502). ⚖️ Dokumenty k darování "
            "schválené (texty beze změny). Obsahuje vše z 1.56.6 "
            "i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.6": {
        # ⭐ 25. 11. 2026 — vydání s APK 1.49.0 (majitel: „udělej všecko i server“).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.6]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔓 Deaktivovaný účet se správným heslem hlásí „účet je deaktivovaný“ "
            "(dřív „špatné údaje“), skript pro správce na opětovné zpřístupnění. "
            "`LATEST_APP_VERSION` → **1.49.0**. Obsahuje vše z 1.56.5 "
            "(nginx 1.30.7) i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.5": {
        # ⭐ 24. 11. 2026 — dávka R před vydáním (majitel: „klidne to oprav“).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.5]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`; výpočty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🧹 Drobnosti před vydáním: písmo zprávy na Applu (CSS), "
            "anglický překlad řádku „Rychlý inzulin“, verze textů zprávy, "
            "denní okna podle klíče; skript nasazení hlídá obraz nginx. "
            "`LATEST_APP_VERSION` → **1.48.2**. Obsahuje vše z 1.56.4 "
            "(nginx 1.30.7) i data ciferníku z backendu 1.44.0 a 1.45.0. "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.4": {
        # ⭐ 20. 11. 2026 — bezpečnostní: nginx 1.30.7 (NGINX2Root), majitel schválil.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.4]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`, kód backendu beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Bezpečnostní: brána nginx **1.30.7** místo 1.25 (opravy "
            "NGINX2Root, mimo jiné HTTP/2), obraz připnutý digestem. Obsahuje "
            "vše z 1.56.3 i data ciferníku z backendu 1.44.0 a 1.45.0 "
            "(W-CIF, W-CIF 2). "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.3": {
        # ⭐ 20. 11. 2026 — Zpráva pro lékaře česky s diakritikou (majitel schválil).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.3]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`; obsahuje nenasazený 1.56.2.
        "verdict": VERDICT_OK,
        "note": (
            "🔤 Zpráva pro lékaře česky **s diakritikou** (dřív bez háčků a "
            "čárek) — jen texty, anglická zpráva beze změny smyslu. Obsahuje "
            "vše z 1.56.2 (nebyl nasazen) i data ciferníku z backendu 1.44.0 "
            "a 1.45.0 (W-CIF, W-CIF 2). "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**."
        ),
    },
    "1.56.2": {
        # ⭐ 19. 11. 2026 — G-2 / G-6 po KONTROLE generálky 1–3: jen testy.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.2]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`, produkční kód beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🧪 Jen testy: smíšené testy rozdělené na veřejnou a soukromou "
            "část (G-2), smyšlené e-maily v testech na example.com (G-6). "
            "📱 `LATEST_APP_VERSION` → **1.48.1**. Obsahuje vše z 1.56.1 i data "
            "ciferníku z backendu 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). "
            "⚖️ Výpočet dávky, IOB, alarmy a čísla v reportu **beze změny**. "
            "⛔ Bez migrace, schéma **0109**. ⭐ Nasadit spolu s dohledem "
            "**1.18.2**."
        ),
    },
    "1.56.1": {
        # ⭐ 19. 11. 2026 — opravy po KONTROLE vydání 1.56.0 a ověření ve VM.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.56.1]`. ⛔ Bez migrace
        # (schéma 0109), žádné nové klíče `.env`.
        "verdict": VERDICT_OK,
        "note": (
            "📜 Zásady ochrany dat **1.0.1** (šifrovaný je jen volný text "
            "technických záznamů — zprávy a výpisy chyb). 🧹 Úklid testů "
            "a lintu (ruff), docstring zásad. 📱 `LATEST_APP_VERSION` → "
            "**1.48.0**. Obsahuje vše z 1.56.0 i data ciferníku z backendu "
            "1.44.0 a 1.45.0 (W-CIF, W-CIF 2). ⚖️ Výpočet dávky a čísla "
            "v reportu **beze změny**. ⛔ Bez migrace, schéma **0109**. "
            "⭐ Nasadit spolu s dohledem **1.18.1**."
        ),
    },
    "1.56.0": {
        # ⭐ 17. 11. 2026 — dlouhý běh. Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.56.0]`. ⛔ Bez migrace (schéma 0109), žádné nové klíče `.env`.
        "verdict": VERDICT_OK,
        "note": (
            "📜 Nový veřejný `GET /api/v1/app/privacy` (zásady ochrany dat "
            "cs / en / sk pro APK ≥ 1.47.0). 🔐 Oura OAuth limity. 🗣️ Vykání, "
            "R-2 víkendový insight v p. b. 📱 `LATEST_APP_VERSION` → **1.47.0**. "
            "Obsahuje vše z 1.55.3 i data ciferníku z backendu 1.44.0 a 1.45.0 "
            "(W-CIF, W-CIF 2). ⚖️ Výpočet dávky **beze změny**. ⛔ Bez migrace, "
            "schéma **0109**. ⭐ Nasadit spolu s dohledem **1.18.0**."
        ),
    },
    "1.55.3": {
        # ⭐ 17. 11. 2026 — jen `LATEST_APP_VERSION` → 1.46.2. Přesný obsah
        # viz CHANGELOG-BACKEND `## [1.55.3]`. ⛔ Bez migrace (schéma 0109).
        "verdict": VERDICT_OK,
        "note": (
            "📱 `LATEST_APP_VERSION` → **1.46.2**. Obsahuje vše z 1.55.2 "
            "i data ciferníku z backendu 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). "
            "⚖️ Výpočet dávky **beze změny**. ⛔ Bez migrace, schéma "
            "**0109**. ⭐ Nasadit spolu s dohledem **1.17.19**."
        ),
    },
    "1.55.2": {
        # ⭐ 16. 11. 2026 — RUN10 + darování. Přesný obsah viz
        # CHANGELOG-BACKEND `## [1.55.2]`. ⛔ Bez migrace (schéma 0109),
        # žádné nové klíče `.env`.
        "verdict": VERDICT_OK,
        "note": (
            "🔬 Souhlas darování **bez „NÁVRH“** (`data_donation` v7, "
            "`data_donation_cycle` vlastní v6; ostatní účely beze změny) "
            "a Dokumenty k darování **0.3.0** bez „NÁVRH“ / „[doplní se]“. "
            "🔐 VR-7 obecná hláška strážce slabých tajemství (odkaz na "
            "veřejný SECURITY-ROTATE-SECRETS.md). 📱 `LATEST_APP_VERSION` → "
            "**1.46.1**. Obsahuje vše z 1.55.1 (darování fail-closed + fáze 2 "
            "klíč `hlavni`, obnova hesla správcem, P3 kontrola nové verze "
            "serveru) i data ciferníku z backendu 1.44.0 a 1.45.0 (W-CIF, "
            "W-CIF 2). ⚖️ Výpočet dávky **beze "
            "změny**, golden beze změny. ⛔ Bez migrace, schéma **0109**. "
            "⭐ Nasadit spolu s dohledem **1.17.18**."
        ),
    },
    "1.55.1": {
        # ⭐ 11. 11. 2026 — SYAI-HC: jen `LATEST_APP_VERSION` → 1.46.0.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.55.1]`. ⛔ Bez migrace
        # (schéma 0109), kód API beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "📱 `LATEST_APP_VERSION` → **1.46.0** (Syai přes Health Connect). "
            "Jinak beze změny. Obsahuje vše z 1.55.0 (darování fail-closed "
            "+ fáze 2 klíč `hlavni`, obnova hesla správcem, P3 kontrola nové "
            "verze serveru) i data ciferníku z backendu 1.44.0 a 1.45.0 "
            "(W-CIF, W-CIF 2). ⚖️ Výpočet dávky **beze změny**, golden beze "
            "změny. "
            "⛔ Bez migrace, schéma **0109**. ⭐ Nasadit spolu s dohledem "
            "**1.17.17**."
        ),
    },
    "1.55.0": {
        # ⭐ 10. 11. 2026 — RUN9 + RUN9b + RUN9c + RUN9d jedním vydáním.
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.55.0]`. ⛔ Bez migrace
        # (schéma 0109). ⚠️ Nové VOLITELNÉ klíče `.env` UPDATE_CHECK_ENABLED
        # (výchozí zapnuto) a UPDATE_CHECK_REPO; RELEASE_TAG prázdný.
        "verdict": VERDICT_OK,
        "note": (
            "🔬 **darování fail-closed**: bez platného veřejného klíče "
            "příjemce nic neodešle (409 `no_recipients` / "
            "`recipients_invalid`), fáze 2 veřejný klíč `hlavni` "
            "v `recipients.json`; `DONATION_ENABLED` výchozí dál vypnuto. "
            "🔑 P1 / R3 obnova hesla správcem bez SMTP "
            "(`reset_heslo.py`, kód 60 min). 📣 **P3** kontrola nové verze "
            "serveru nejvýš 1× za 24 h na veřejném seznamu vydání "
            "(`UPDATE_CHECK_ENABLED`, jde vypnout) + `GET "
            "/api/v1/app/server-update` pro všechny přihlášené. 🚚 P2 "
            "`glucobite.py backup` / `update`, VR-3, R9-2 umask. ⚖️ Výpočet "
            "dávky **beze změny**, golden beze změny. `LATEST_APP_VERSION` → "
            "**1.45.0**. ⛔ Bez migrace, schéma **0109**. Obsahuje vše "
            "z 1.54.2 (RUN8 + Den D) i data ciferníku z backendu 1.44.0 "
            "a 1.45.0 (W-CIF, W-CIF 2). ⭐ Nasadit spolu s dohledem **1.17.16**."
        ),
    },
    "1.54.2": {
        # ⭐ 5. 11. 2026 — Den D + RUN8 najednou (⏭️ 1.54.1 přeskočeno, R8-E2).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.54.2]`. ⚠️ Migrace 0109
        # (down_revision 0107; 0108 neexistuje). ⚠️ Strážce slabých tajemství:
        # se slabým DB_PASSWORD / POSTGRES_PASSWORD / klíčem dohledu backend
        # v produkci nenastartuje ⇒ před nasazením výměna klíčů.
        "verdict": VERDICT_OK,
        "note": (
            "🔐 **RUN7-ROT** strážce slabých tajemství hlídá i heslo databáze "
            "a klíč dohledu (`DB_PASSWORD`, `POSTGRES_PASSWORD`, "
            "`ADMIN_DASHBOARD_SERVICE_KEY` — slabé ⇒ v produkci nenastartuje; "
            "postup docs/PROVOZ-VYMENA-PRISTUPOVYCH-KLICU-2026-11-05.md). "
            "✉️ ověření e-mailu až tlačítkem (POST), limit znovu poslání i podle "
            "účtu. 🔬 darování: výchozí interval **1 den** (migrace **0109**), "
            "`DONATION_ENABLED` dál vypnuto. 📓 ruční glykémie PATCH / DELETE "
            "(měkké smazání, audit); 🩸 R1 smazaná ruční glykémie mimo skóre "
            "hypa, upozornění po jídle a párování IOB (jen filtr `is_deleted`). "
            "R8-D2 smazání účtu smaže i audit `glucose.manual_*`. 🇸🇰 `sk` ⇒ "
            "česky. ⚖️ Výpočet dávky **beze změny**, golden beze změny. "
            "`LATEST_APP_VERSION` → **1.44.0**. ⚠️ Migrace, schéma "
            "**0107 → 0109**. Obsahuje vše z 1.54.0 (run6). ⭐ Nasadit spolu "
            "s dohledem **1.17.15**."
            " ℹ️ Od 10. 11. (RUN9) je novější 1.55.0 (darování fail-closed, "
            "obnova hesla správcem, kontrola nové verze serveru) ⇒ APK 1.45.0 "
            "tu funguje, jen proužek nové verze serveru se neukáže."
        ),
    },
    "1.54.0": {
        # ⭐ 3. 11. 2026 — run6 (větev run6-2026-11). Přesný obsah viz
        # CHANGELOG-BACKEND `## [1.54.0]`. ⛔ Bez migrace (schéma 0107).
        # ⚠️ Nové VOLITELNÉ klíče `.env` (prázdné ⇒ „nenastaveno“, nic
        # nespadne): DONATION_CONTROLLER_NAME / _EMAIL, PERSONAL_EXPORT_USER_IDS.
        "verdict": VERDICT_OK,
        "note": (
            "⭐ **K-Z133-1 schválená změna vstupu dávky** (majitel *„1 -> "
            "jednoznacne A“*): průměr TDD jen ze **14 celých uzavřených dnů** "
            "v pásmu pacienta (dnešek a zbytek dne před 14 dny se už "
            "nepočítají); golden beze změny; alarmy beze změny. **K-U3-2** "
            "smazané ruční měření není „glykémií před jídlem“ protokolu. "
            "🩸 **K-F9D-1** Dexcom sync nejvýš 2 dotazy navíc na opožděnou "
            "hodnotu. ✉️ R3-9 znovu poslat ověřovací e-mail, N-7 věty prvního "
            "správce podle jazyka, R3-3 / R3-4 / R3-7 soukromí logů a pádů, "
            "R3-5 shadow bez uživatele = `misconfigured`, NAL-4 / R-2 report, "
            "Z-1, K-R5B-1, F0 A/B/D/E/F, B-7 `FORMAT_VERSION` 1.2.0. "
            "`LATEST_APP_VERSION` → **1.43.0**. ⛔ Bez migrace, schéma "
            "**0107**; ⚠️ nové volitelné klíče `.env` (DONATION_CONTROLLER_*, "
            "PERSONAL_EXPORT_USER_IDS). Obsahuje vše z 1.53.0 (run5), "
            "1.52.0 (run4), 1.51.0 (run3), 1.50.0 (run2b), 1.49.0, 1.48.0 "
            "(Syai), 1.47.x, 1.46.0 (F9, K9) i data ciferníku z 1.44.0 "
            "a 1.45.0 (W-CIF, W-CIF 2). ⭐ Nasadit spolu s dohledem "
            "**1.17.13**."
            " ℹ️ Od 5. 11. (RUN8) je novější 1.54.2 (migrace 0109, strážce "
            "slabých tajemství, úprava / smazání ruční glykémie) ⇒ APK 1.44.0 "
            "tu funguje, jen úprava / smazání ruční glykémie se na server "
            "nedostane."
        ),
    },
    "1.53.0": {
        # ⭐ 31. 10. 2026 — run5 (větev run5-open-2026-10). Přesný obsah viz
        # CHANGELOG-BACKEND `## [1.53.0]`. ⛔ Bez migrace (schéma 0107),
        # ⛔ bez nových klíčů `.env`.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky beze změny **KROMĚ schváleného vstupu TZ-N1 / "
            "TZ-N2** (dny průměru TDD a záložní úsek ISF v pásmu pacienta; "
            "majitel *„oprav i TZ-N1 T2-N2“*), golden beze změny; alarmy "
            "beze změny. 🔑 **R3-8** první správce jen s jednorázovým "
            "instalačním kódem z logu (server s účty ⇒ kód nevznikne). "
            "🌍 RUN4-TZ / TZ-N3 / TZ-N4 pásmo pacienta, 👤 N6 jméno v reportu, "
            "🔢 N10 čárka v textech `korekce.*` / `bolus.*`, N19 prázdný den "
            "Health Connect. `LATEST_APP_VERSION` → **1.42.0**. ⛔ Bez "
            "migrace, schéma **0107**; ⛔ žádné nové klíče `.env`. Obsahuje "
            "vše z 1.52.0 (run4), 1.51.0 (run3), 1.50.0 (run2b), 1.49.0, "
            "1.48.0 (Syai), 1.47.x, 1.46.0 (F9, K9) i data ciferníku "
            "z 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). ⭐ Nasadit spolu "
            "s dohledem **1.17.12**."
            " ℹ️ Od 3. 11. (run6) je novější 1.54.0 (K-Z133-1 TDD z uzavřených "
            "dnů, R3-9, N-7) ⇒ APK 1.43.0 tu funguje bez tlačítka „poslat "
            "ověřovací e-mail znovu“ (věta „starší server“) a s větami "
            "prvního správce jen česky."
        ),
    },
    "1.52.0": {
        # ⭐ 30. 10. 2026 — run4 (větev run4-ns1-kdst1-2026-10). Přesný obsah
        # viz CHANGELOG-BACKEND `## [1.52.0]`. ⛔ Bez migrace (schéma 0107),
        # ⛔ bez nových klíčů `.env`. Kód serveru beze změny kromě
        # `LATEST_APP_VERSION`; K-DST-1 = jen testová fixture.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny** "
            "(`bolus_calculator_service.py` nedotčen). `LATEST_APP_VERSION` "
            "→ **1.41.0** (APK run4, NS-1). 🧪 **K-DST-1**: oprava jen "
            "testové fixture `test_bolus_golden.py` (`now` v pražském čase "
            "+ regresní test přes změnu času), golden čísla beze změny. "
            "⛔ Bez migrace, schéma **0107**; ⛔ žádné nové klíče `.env`. "
            "Obsahuje vše z 1.51.0 (run3), 1.50.0 (run2b), 1.49.0 (run po "
            "vlně), 1.48.0 (Syai), 1.47.1, 1.47.0 (F9-S), 1.46.0 (F9, K9) "
            "i data ciferníku z 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). ⭐ Nasadit "
            "spolu s dohledem **1.17.11**."
            " ℹ️ Od 31. 10. (run5) je novější 1.53.0 (R3-8, pásmo pacienta "
            "TZ-N1/N2, N10) ⇒ APK 1.42.0 tu funguje bez pásma pacienta "
            "v průměru TDD a bez čárky v textech karty dávky."
        ),
    },
    "1.51.0": {
        # ⭐ 29. 10. 2026 — run3 (větev run3-sdileni-2026-10). Přesný obsah
        # viz CHANGELOG-BACKEND `## [1.51.0]`. ⛔ Bez migrace (schéma 0107).
        # ⚠️ VV-S3 / VV-S4 / R2-10: výchozí hodnoty majitele z kódu pryč ⇒
        # na serveru majitele PŘED nasazením doplnit `.env` (viz changelog).
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny** (štítek IOB šablony "
            "jen neutrální text, hodnoty beze změny). ✉️ **R2-2** ověření "
            "e-mailu pozvaných odkazem (7 dní, ⛔ nic neblokuje), **R2-3** "
            "`FIRST_ADMIN_EMAIL` + varování `seed.first_admin_unprotected`, "
            "R2-4 `invite_code` v access logu skrytý, R2-5 pozvánky po smazání "
            "účtu anonymizované, R2-6 hlášení pádu bez e-mailu do logu "
            "očištěné, R2-7 `email_sent` jen po odeslání, R2-8 SQL chyby bez "
            "parametrů, R2-11/12 report česky s čárkou (bolus, tooltip, denní "
            "karty), Z7-4 věta bez kódu. 🤝 Sdílení: R2-10 bez výchozího "
            "servisního účtu, **VV-S3** `STATUS_USER_ID` / "
            "`MODEL_SHADOW_USER_ID` jen z `.env`, **VV-S4** potvrzení soukromí "
            "výchozí 0. ⚠️ **Před nasazením doplnit `.env` na serveru** "
            "(jinak shadow Model A stojí a `/status/last-meal` vrací null). "
            "⛔ Bez migrace, schéma **0107**. `LATEST_APP_VERSION` → **1.40.0**. "
            "Obsahuje vše z 1.50.0 (run2b), 1.49.0 (run po vlně), 1.48.0 "
            "(Syai), 1.47.1, 1.47.0 (F9-S), 1.46.0 (F9, K9) i data ciferníku "
            "z 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). ⭐ Nasadit spolu "
            "s dohledem **1.17.10** (nový `dashboard.env`)."
            " ℹ️ Od 30. 10. (run4) je novější 1.52.0: jen "
            "`LATEST_APP_VERSION` 1.41.0 a oprava testové fixture (K-DST-1) "
            "⇒ APK 1.41.0 tu funguje celá; dávka, IOB a alarmy beze změny."
        ),
    },
    "1.50.0": {
        # ⭐ 29. 10. 2026 — run2b (větev run2b-registrace-domacnost-2026-10).
        # Přesný obsah viz CHANGELOG-BACKEND `## [1.50.0]`. ⚠️ Migrace 0107
        # (jen nová tabulka household_invites). B-3 = schválená změna VSTUPU
        # ISF (majitel 28. 10. „jednoznacne dodelat i na syai“). Dohled
        # 1.17.9 z migrace nic nepotřebuje (tabulku nečte).
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**. 🏠 **VV-R1 B**: "
            "první účet na prázdném serveru = správce, pozvánky členů "
            "domácnosti (`/api/v1/household/invites`, jednorázové, 7 dní, "
            "jen otisk kódu, strop 20); `version-info` → `modules` navíc "
            "**`household_invites`** a **`crash_report_email`**. 🔑 VV-S5: "
            "prázdné `ADMIN_PASSWORD` ⇒ seed správce se nezakládá, správcem "
            "je první registrovaný. 🧊 **B-3** (schválil majitel): guard "
            "zamrzlé řady i pro data z telefonu (Syai; kontext 90 min z DB, "
            "hypo nikdy) — označené body vypadnou z ISF z korekcí a hodnocení "
            "protokolu jídla jako u Dexcom / LibreLinkUp. ✉️ VV-S1 / VV-S2: "
            "bez výchozích e-mailů / SMTP / adresy majitele (prázdné = "
            "vypnuto s vysvětlením). 💍 Oura `state` jen ASCII (400), "
            "jednorázový podpis v DB, `state` v access logu skrytý (BE-2, "
            "BE-3). 📄 Report česky s desetinnou čárkou všude (jen formát). "
            "⚠️ Schéma **0106 → 0107** (migrace jen přidává tabulku "
            "`household_invites`; záloha před nasazením). `LATEST_APP_VERSION` "
            "→ **1.39.0**. Obsahuje vše z 1.49.0 (run po vlně), 1.48.0 "
            "(Syai), 1.47.1 (Model A pojistka), 1.47.0 (F9-S), 1.46.0 (F9, "
            "K9) i data ciferníku z 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). "
            "⭐ Nasadit **před instalací APK 1.39.0** (pozvánky) a spolu "
            "s dohledem **1.17.9**."
            " ℹ️ Od 29. 10. (run3) je novější 1.51.0: ověření e-mailu "
            "pozvaných, `FIRST_ADMIN_EMAIL`, soukromí logů, bez výchozích "
            "hodnot majitele (VV-S3 / VV-S4 / R2-10) ⇒ APK 1.40.0 tu funguje "
            "celá; dávka, IOB a alarmy beze změny."
        ),
    },
    "1.49.0": {
        # ⭐ 28. 10. 2026 — run po vlně (větev run-po-vlne-2026-10). Přesný
        # obsah viz CHANGELOG-BACKEND `## [1.49.0]`. ⛔ B-3 (kontrola zamrzlé
        # řady pro data z telefonu) NEimplementováno — vstup ISF, rozhodne
        # majitel.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**. 🖥️ "
            "`version-info` → `modules` navíc **`cgm_syai`** (B-2; APK 1.38.0 "
            "podle něj pozná, že push Syai má smysl). 🔐 Reset hesla loguje "
            "jen maskovaný e-mail (B-4), `httpx` / `httpcore` už nelogují "
            "adresy požadavků (K-F9S-2). 🩺 Karta Syai v dohledu bere i tep "
            "telefonu (B-8). 💍 Oura: podepsaný `state` místo paměti procesu; "
            "nenastavená Oura ⇒ 503 `oura_not_configured` (VV-S7). ⌚ "
            "`/garmin-ciq/history` volitelně `?metric=`. 📄 Report jen formát "
            "(čárka, nezlomitelná mezera, „Doplňková analýza“, kroky nad "
            "7 500). D11: kostra placených funkcí pryč, pojistka "
            "`safety_gates`. Schéma **0106** beze změny (žádná migrace). "
            "`LATEST_APP_VERSION` → **1.38.0**. Obsahuje vše z 1.48.0 (Syai), "
            "1.47.1 (Model A pojistka), 1.47.0 (F9-S), 1.46.0 (F9, K9) i data "
            "ciferníku z 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). "
            "⭐ Nasadit **před instalací APK 1.38.0** (push Syai) a spolu "
            "s dohledem **1.17.8**."
            " ℹ️ Od 29. 10. (run2b) je novější 1.50.0: pozvánky domácnosti "
            "(`household_invites`, migrace 0107), B-3 guard zamrzlé řady "
            "i pro Syai ⇒ APK 1.39.0 tu pozvánky skryje a registrace funguje "
            "jako dřív; dávka, IOB a alarmy beze změny."
        ),
    },
    "1.48.0": {
        # ⭐ 27. 10. 2026 — velká vlna „Syai + R1 + Tvůj server“ (větev
        # vlna-syai-r1-server-2026-10). Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.48.0]`. VV-S1 / VV-S2 (výchozí e-maily a PUBLIC_BASE_URL)
        # z vlny vypadly po kontrole K0 ⇒ výchozí hodnoty beze změny.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**; Syai jen nový zdroj; "
            "version-info aditivní. 🔌 Nový zdroj glykémie **`syai_app`** "
            "(Syai Tag přes telefon; životnost senzoru 14 dní, report „Syai "
            "Tag“, dohled bere Syai do skupiny CGM). ⚠️ Syai je v registru "
            "guardů; kontrola zamrzlé řady pro data z telefonu zatím neběží "
            "(rozhodne majitel, týká se vstupu ISF). 🔢 **Jedna konstanta** "
            "převodu mg/dL ↔ mmol/L = **18,0** všude (schválil majitel; "
            "vzorec dávky beze změny, rozdíl do ±0,05 mmol/L). 🔐 ZK-5: "
            "neúspěšné přihlášení loguje jen **maskovaný e-mail**. "
            "🖥️ `GET /api/v1/version-info` posílá navíc `api_contract_version` "
            "a `modules` (jen ano / ne, ⛔ adresy ani verze serveru). Schéma "
            "**0106** beze změny (žádná migrace). `LATEST_APP_VERSION` → "
            "**1.37.0**. Obsahuje vše z 1.47.1 (Model A pojistka), 1.47.0 "
            "(F9-S), 1.46.0 (F9, K9) i data ciferníku z 1.44.0 a 1.45.0 "
            "(W-CIF, W-CIF 2). ⭐ Nasadit **před instalací "
            "APK 1.37.0** (starší server hodnoty Syai odmítne) a spolu "
            "s dohledem **1.17.7**."
            " ℹ️ Od 28. 10. (run po vlně) je novější 1.49.0: `version-info` "
            "hlásí `cgm_syai` ⇒ APK 1.38.0 tu hodnoty Syai na server "
            "neodešle (počkají ve frontě v telefonu, ⛔ nesmažou se); dávka, "
            "IOB a alarmy beze změny."
        ),
    },
    "1.47.1": {
        # ⭐ 26. 10. 2026 — #17 oprava falešného rollbacku Model A shadow,
        # varianta (b′) (majitel; KONTROLA-MODEL-A-ROLLBACK.md). Větev
        # model-a-rollback-abstain-2026-10. Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.47.1]`. Bez řádku by dohled u 1.47.1 svítil ❔ (nový falešný
        # poplach).
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny** — jen provozní "
            "pojistka Model A shadow (⛔ appka ani dávka shadow nepoužívá). "
            "„Model si nebyl jistý“ (`prediction_interval_too_wide`) se "
            "v automatickém vypnutí shadow nepočítá jako selhání; příliš "
            "mnoho abstencí (> 50 % okna) shadow dál vypne (`model_abstain_rate`). "
            "⛔ Zmrazená metrika M4 beze změny. Schéma **0106** beze změny "
            "(žádná migrace). Obsahuje vše z 1.47.0 (F9-S), 1.46.0 (F9, K9) "
            "i data ciferníku z 1.44.0 a 1.45.0 (W-CIF, W-CIF 2). Nasadit spolu "
            "s dohledem **1.17.6**."
            " ℹ️ Od 27. 10. (vlna Syai + R1 + Tvůj server) je novější 1.48.0: "
            "zdroj Syai (`syai_app`), moduly ve `version-info`, jedna konstanta "
            "mg/dL 18,0 a maskovaný e-mail v logu (ZK-5) ⇒ APK 1.37.0 tu "
            "hodnoty Syai na server neodešle (odmítnuty po položkách); dávka, "
            "IOB a alarmy beze změny."
        ),
    },
    "1.47.0": {
        # ⭐ 25. 10. 2026 — F9-S přijímací schránka + K-F9-1 / K-F9-2 (větev
        # f9-schranka-2026-10). Přesný obsah viz CHANGELOG-BACKEND `## [1.47.0]`.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**. Schéma **0106** "
            "(aditivní `sent_at` / `send_error` u balíčků darování). 📮 Odeslání "
            "balíčků do přijímací schránky — automaticky úlohou "
            "`donation_export_monitor` po souhlasu + `POST /api/v1/donation/"
            "packages/{id}/send`, `/revocation/send`; **výchozí VYPNUTO** "
            "(`DONATION_ENABLED=false`, prázdná `DONATION_DROPBOX_URL` ⇒ nic se "
            "neodešle). 📄 `GET /api/v1/donation/documents` (NÁVRH). 🧍 F9-M: "
            "`subject.json` (věk / délka diabetu v pásmech, pohlaví), kategorie "
            "`body` a `cycle` (zvláštní souhlas `data_donation_cycle`), profil + "
            "`sex` / `pregnancy_status`. K-F9-1 "
            "výmaz účtu hlásí darování, K-F9-2 historie nastavení jen allowlist. "
            "Obsahuje vše z 1.46.0 (F9, K9) i data ciferníku z 1.44.0 a 1.45.0 "
            "(W-CIF, W-CIF 2). "
            "Nová API jen aditivní ⇒ starší APK nic nerozbije. "
            "`LATEST_APP_VERSION` → **1.36.0**. Nasadit spolu s dohledem "
            "**1.17.5**, ⭐ před instalací APK 1.36.0."
            " ℹ️ Od 26. 10. (#17) je novější 1.47.1: jen provozní pojistka "
            "Model A shadow (falešné vypnutí při abstenci modelu); dávka, IOB "
            "a alarmy beze změny."
        ),
    },
    "1.46.0": {
        # ⭐ 23. 10. 2026 — F9 „darování dat“ + K9 historie parametrů, backend
        # (větev f9-darovani-dat-2026-10). Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.46.0]`. 🔢 Přečíslováno 23. 10. 2026 z 1.44.0 → 1.45.0 kvůli
        # souběžnému W-CIF 1.44.0 a večer podruhé 1.45.0 → 1.46.0 kvůli
        # souběžnému W-CIF 2 1.45.0 (nasazen; majitel „ano precislovat
        # a spojit“); OBSAHUJE i W-CIF 1.44.0 + W-CIF 2 1.45.0 (merge main).
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny** (⛔ "
            "`bolus_calculator_service.py` nedotčen; F9 data jen čte). "
            "Schéma **0105** (migrace 0104 historie parametrů profilu K9 + "
            "0105 darování dat). 🧬 Darování dat `/api/v1/donation/*` "
            "**výchozí VYPNUTO** (`DONATION_ENABLED=false`, prázdní příjemci "
            "⇒ nic nevznikne, ⛔ nic se neodesílá); nový souhlas "
            "`data_donation`, nová úloha plánovače `donation_export_monitor`. "
            "⌚ Obsahuje i data ciferníku z 1.44.0 (`series` + `delta` "
            "v `/garmin-ciq/current`, vypínač `GARMIN_CIFERNIK_DATA`) "
            "a z 1.45.0 (`last_bolus_ago_s`, časovaný Dexcom sync). "
            "Nová API jen aditivní ⇒ starší APK i widget nic nerozbije. "
            "`LATEST_APP_VERSION` → **1.35.0**. Nasadit spolu s dohledem "
            "**1.17.4**, ⭐ před instalací APK 1.35.0."
            " ⚠️ Od 25. 10. (F9-S) už není nejnovější: 1.47.0 přidává "
            "přijímací schránku a dokumenty k darování ⇒ APK 1.36.0 tu "
            "tlačítka schránky neukáže — ⭐ doporučen backend **1.47.0**."
        ),
    },
    "1.45.0": {
        # ⭐ 23. 10. 2026 večer — W-CIF 2. Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.45.0]`.
        # ⭐ Od 23. 10. 2026 večer (F9 1.46.0) už není nejnovější; ✅ zůstává
        # (konvence matice backendu: starší funkční backend = ✅).
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**. ⌚ `/garmin-ciq/current` "
            "posílá navíc `last_bolus_ago_s` (stáří posledního rychlého inzulinu, "
            "⛔ priming) pro widget ≥ 1.30.0 a ciferník ≥ 0.2.0; ⏱️ Dexcom sync se "
            "časuje na příchod další hodnoty (5 min + 45 s, mešká ⇒ za 1 min, "
            "dlouho nic ⇒ 5 min). Nová pole jen aditivní. Nasadit spolu "
            "s dohledem **1.17.3**."
            " ⚠️ Od 23. 10. večer (F9) už není nejnovější: 1.46.0 přidává "
            "darování dat pro výzkum (`/api/v1/donation/*`, schéma 0105) a "
            "historii parametrů profilu K9 ⇒ APK 1.35.0 tu napíše „server "
            "darování zatím nezná“ (DK11) — ⭐ doporučen backend **1.46.0**."
        ),
    },
    "1.44.0": {
        # ⭐ 23. 10. 2026 — W-CIF (ciferník GlucoBite Face). Přesný obsah viz
        # CHANGELOG-BACKEND `## [1.44.0]`. ⭐ Od 23. 10. 2026 (F9) už není
        # nejnovější — vedle 1.45.0 / 1.46.0 jen starší vydání; ✅ zůstává (konvence
        # matice backendu: starší funkční backend = ✅, chybějící popsáno v textu).
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**. ⌚ `/garmin-ciq/current` "
            "posílá navíc `series` (3 h po 5 min, jen vybraný senzor, mezera = "
            "null) a `delta` pro ciferník GlucoBite Face (widget ≥ 1.29.0); "
            "vypínač `GARMIN_CIFERNIK_DATA` (výchozí zapnuto). Nová pole jen "
            "aditivní ⇒ starší widget i APK nic nerozbije. Nasadit spolu "
            "s dohledem **1.17.2**."
            " ⚠️ Od 23. 10. (F9) starší vydání: chybí darování dat pro výzkum "
            "(`/api/v1/donation/*`, schéma 0105) a historie parametrů profilu "
            "K9 ⇒ APK 1.35.0 napíše „server darování zatím nezná“ (DK11) — "
            "⭐ doporučen backend **1.46.0**."
            " ⚠️ Od 23. 10. večer (W-CIF 2) chybí i `last_bolus_ago_s` "
            "(čas od posledního bolusu pro widget 1.30.0 / ciferník 0.2.0 ⇒ "
            "„bolus --“) a časovaný Dexcom sync z 1.45.0."
        ),
    },
    "1.43.0": {
        # ⭐ 19. 10. 2026 — U15 „rizika a drobnosti“, backend (větev
        # u15-rizika-drobnosti-2026-10). Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.43.0]`.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny** (⛔ "
            "`bolus_calculator_service.py` nedotčen). U15: export dat přizná "
            "nečitelné soubory (`files_unverifiable`, DK11), hlášky serveru "
            "vykají (jen text — kódy, stavy a limity beze změny). Nová pole "
            "jen aditivní ⇒ starší APK nic nerozbije. `LATEST_APP_VERSION` → "
            "**1.34.0**. Nasadit spolu s dohledem **1.17.1**, ⭐ před "
            "instalací APK 1.34.0."
        ),
    },
    "1.42.0": {
        # ⭐ 18. 10. 2026 večer — U14, backend (souběžný agent; větev
        # u14-zbytky-zkusebny-2026-10). ❔ Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.42.0]` — tady jen to, co je v rozhodnutí U14 (BACKLOG „🧹 U14").
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky a IOB **beze změny** (B5 matematika zavřená). U14: "
            "zbytky ze zkušebny — adresa reportu z konfigurace (F4), PDF "
            "reportu pravdivě (F5), Chart.js v repu (F6), text „nemám gramy“ "
            "jen když gramy opravdu chybí (F7, jen výběr textu), omezovač "
            "hledání potravin (B3), kontakt z konfigurace serveru (E6 A), "
            "HbA1c z obou úložišť (E5 A). `LATEST_APP_VERSION` → **1.33.0**. "
            "Nasadit spolu s dohledem **1.17.0**, ⭐ před instalací APK 1.33.0."
        ),
    },
    "1.41.0": {
        # ⭐ 18. 10. 2026 — U12, backend (souběžný agent; větev
        # u12-opravy-zkusebna-2026-10). ❔ Přesný obsah viz CHANGELOG-BACKEND
        # `## [1.41.0]` — tady jen to, na čem stojí APK 1.32.0.
        "verdict": VERDICT_OK,
        "note": (
            "🔒 Výpočet dávky, IOB a alarmy **beze změny**. U12: nový "
            "`POST /api/v1/oura/sync-if-stale` (Oura jen když jsou data stará; "
            "APK 1.32.0 ho volá při otevření appky, starší APK ho nevolají) "
            "a aditivní klíč `source_unavailable` v hledání databáze potravin "
            "(Open Food Facts neodpovědělo — starší APK ho ignorují). "
            "`LATEST_APP_VERSION` → **1.32.0**. Nasadit spolu s dohledem "
            "**1.16.5**, ⭐ před instalací APK 1.32.0."
        ),
    },
    "1.40.1": {
        # ⭐ 16. 10. 2026 večer — U9-F1, posun platnosti při obnově
        # best-effort (K-U9-3; větev u9-f1-drobnosti-2026-10).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0103** (⛔ **bez migrace**). 🔒 Výpočet dávky, IOB, alarmy "
            "a sync **beze změny**. U9-F1 (K-U9-3): posun platnosti refresh "
            "tokenu při `/auth/refresh` je **best-effort** — chyba zápisu do "
            "databáze (plný disk, zámek) ⇒ rollback, varování "
            "`auth.refresh_platnost_neposunuta` (⛔ bez tokenu) a odpověď **200** "
            "s access tokenem a **starou** platností (dřív 500). Bez rotace, "
            "strop 365 dní, 401 pro neplatný token beze změny; tvar odpovědi "
            "beze změny ⇒ starší APK nic nerozbije. `LATEST_APP_VERSION` → "
            "**1.31.1**. Nasadit spolu s dohledem **1.16.3**, ⭐ před instalací "
            "APK 1.31.1."
        ),
    },
    "1.40.0": {
        # ⭐ 16. 10. 2026 — U9, klouzavá platnost přihlášení (větev
        # u9-prihlaseni-prodluzovani-2026-10).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0103** (⛔ **bez migrace**). 🔒 Výpočet dávky, IOB, alarmy "
            "a sync **beze změny**. U9 (incident 16. 10. — přihlášení vypršelo "
            "po 30 dnech potichu): úspěšný `/auth/refresh` **posune platnost "
            "téhož refresh tokenu** na teď + 30 dní (⛔ bez rotace hodnoty — "
            "popředí i pozadí telefonu obnovují současně), strop **365 dní** "
            "od přihlášení (`refresh_token_max_lifetime_days`); obnoví i cookie. "
            "Prošlý / revokovaný / neznámý token ⇒ 401 jako dřív. Odpověď "
            "`/auth/login` i `/auth/refresh` má navíc aditivní "
            "`refresh_expires_at` (ISO UTC) — starší APK ho ignorují "
            "a prodlužování platnosti mají taky. `LATEST_APP_VERSION` → "
            "**1.31.0**. APK 1.31.0 ✅ (žlutý pruh „vyprší za X dní“ jen s tímto "
            "backendem). Nasadit spolu s dohledem **1.16.2**, ⭐ před instalací "
            "APK 1.31.0."
        ),
    },
    "1.39.0": {
        # ⭐ 15. 10. 2026 — U7 provozní opravy (větev u7-provozni-opravy-2026-10).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0103** (migrace 0103 — jen 2 nullable sloupce shadow "
            "tabulky `model_a_shadow_predictions`: `interval_90_low`, "
            "`interval_90_high`; U7-9 — shadow Model A ukládá i 90% interval "
            "pro bránu M4, ⛔ bez backfillu, ⛔ nic se nezobrazuje). 🔒 Výpočet "
            "dávky, IOB, alarmy a sync **beze změny**. U7-1: vlastní omezovač Open Food Facts i pro "
            "sken EAN (12 čtení / min pod limitem OFF 15) — když je plný, "
            "`GET /api/v1/foods/barcode/{ean}` hned odpoví **503 "
            "`off_rate_limited`** (⛔ ne 404, ⛔ nepočítá se do „nenalezeno“). "
            "U7-2: `/auth/logout` zneplatní refresh token i s **prošlým** access "
            "tokenem (cizí token ⛔ nerevokuje, bez tokenu 200). U7-5: "
            "`kos_neoveren` v řádku `cleanup.erasure_leftovers`. U7-7: nová "
            "čtecí cesta dohledu `GET /api/internal/admin-dashboard/v1/foods/"
            "not-found` (service key + `is_admin`). Cache reportu `gb024-v25` "
            "beze změny. `LATEST_APP_VERSION` → **1.29.2**. APK 1.29.2 ✅ "
            "(věta o přetížení jen s tímto backendem), APK 1.29.1 a starší ⚠️ "
            "starší (fungují; při 503 ukážou „bez spojení“). Nasadit spolu "
            "s dohledem **1.16.0**, ⭐ před instalací APK 1.29.2."
        ),
    },
    "1.38.1": {
        # ⭐ 13. 10. 2026 — U6-6 (texty karty dávky; větev
        # u6-asistent-foto-texty-2026-10, commit b3a174ac).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny** "
            "(logika, čísla, klíče, podmínky i golden nedotčeny). U6-6: texty "
            "karty dávky v `locales/cs.py` (44 textů klíčů `bolus.*` "
            "a `korekce.*`) vykají a mají diakritiku, popis `/suggest` "
            "v OpenAPI s diakritikou; "
            "placeholdery beze změny, prefix upozornění na strop aktivního "
            "inzulinu („IOB + dávka by překročily“) pozná appka u starého "
            "i nového textu. Cache reportu `gb024-v25` beze změny (report "
            "klíče `bolus.*` ani `korekce.*` nečte). `LATEST_APP_VERSION` → **1.29.0**. "
            "APK 1.29.0 ✅, APK 1.28.0 a starší ⚠️ starší (fungují; texty "
            "karty ze serveru uvidí s vykáním i ony). Nasadit spolu "
            "s dohledem **1.15.22**, ⭐ před instalací APK 1.29.0."
        ),
    },
    "1.38.0": {
        # ⭐ 11. 10. 2026 — U5-1 (původ AI v katalogu jídel; větev
        # u5-ai-asistent-2026-10, commit 51ab7da3).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny** "
            "(`source` položky do výpočtu nevstupuje). U5-1: "
            "`POST /meals/import?source=ai` uloží nově založené položky se "
            "`source='ai'` (obálka formátu v1 beze změny, neznámá hodnota = "
            "422, doplnění duplicity původ nemění); `PUT /meals/{id}` se "
            "`source: 'manual'` = člověk vědomě potvrdil / upravil makroživiny "
            "položky od AI ⇒ `ai` → `manual` + audit `meal.ai_confirmed` (jen "
            "vlastní položka a jen z `ai`; jiná hodnota = 422). Cache reportu "
            "`gb024-v25` beze změny. `LATEST_APP_VERSION` → **1.28.0**. "
            "APK 1.28.0 ✅ (štítek a potvrzení AI jen s tímto backendem), "
            "APK 1.27.0 a starší ⚠️ starší (fungují, chybí AI asistent). "
            "Nasadit spolu s dohledem **1.15.21**, ⭐ před instalací APK 1.28.0."
        ),
    },
    "1.37.9": {
        # ⭐ 7. 10. 2026 — U2-F1 (F1-2 Zmrzlina 404, F1-4 čekací stránka vyká)
        # (docs/audit-overeni-2026-10-02/OPRAVY-U2-F1.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "F1-2: záznam jídla s odkazem na **vlastní smazanou** položku "
            "katalogu se přijme (snímek názvu, `meal_id` zůstane; cizí / "
            "neexistující dál 404, katalog se neoživí) — „Zmrzlina 404“. "
            "F1-4: čekací stránka generování reportu vyká (mimo cache reportu ⇒ "
            "cache `gb024-v25` beze změny). `LATEST_APP_VERSION` → **1.25.1**. "
            "APK 1.25.1 ✅, APK 1.25.0 ⚠️ starší (funguje, chybí opravy F1 — "
            "čitelnost v tmavém režimu, historie naskenovaných), 1.24.0 a 1.23.x "
            "⚠️ starší. ⚠️ Měření: po nasazení a ťuknutí „Zkusit odeslat znovu“ "
            "se jídlo 4. 10. zapíše do okna dotazů 8 / 10 — rozhodne majitel. "
            "Nasadit spolu s dohledem **1.15.18**, ⭐ před instalací APK 1.25.1."
        ),
    },
    "1.37.8": {
        # ⭐ 7. 10. 2026 — balík U2 (U2-1 C) + přílepek R2 (R2-a až R2-d)
        # (docs/audit-overeni-2026-10-02/OPRAVY-U2.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "U2-1: nové aditivní pole `historie_nabidka` v odpovědi "
            "`POST /bolus-calculator/suggest` (proč se „Z historie“ nenabízí — "
            "jen čtení protokolů, až po návrhu, při chybě `null`; ostatní pole "
            "beze změny). Report R2: srovnání s minulým reportem v p. b. (R2-a), "
            "„(14 nocí)“ (R2-b), „souvislost (r)“ místo „Pearsonův r“ (R2-c), "
            "český text vyká (R2-d, T-35); cache reportu `gb024-v25`. "
            "`LATEST_APP_VERSION` → **1.25.0**. APK 1.25.0 ✅ (důvod nenabídnutí "
            "jen s tímto backendem), APK 1.24.0 a 1.23.x ⚠️ starší (fungují, "
            "chybí opravy U2). Nasadit spolu s dohledem **1.15.17**, ⭐ před "
            "instalací APK 1.25.0."
        ),
    },
    "1.37.7": {
        # ⭐ 7. 10. 2026 — běh R-1 (texty reportu pro lékaře po „druhých
        # očích"; docs/audit-overeni-2026-10-02/OPRAVY-R-1.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report R-1: „z toho“ jen u dolní meze ≥ 3,9, šipka TIR stejným "
            "měřítkem (p. b. vs předchozí kalendářní měsíc), věty jen při nálezu, "
            "korelace s 95% intervalem, cíl pacienta místo „hyperglykémie“, "
            "interní žargon pryč, chybějící data popisem místo pokynů, CZ tisíce "
            "mezerou, počítadla jen uzavřených dnů (aditivní pole, vstupy analýz "
            "beze změny); cache reportu `gb024-v24`. API beze změny. "
            "`LATEST_APP_VERSION` zůstává **1.24.0**. APK 1.24.0 ✅, APK 1.23.x "
            "jako u 1.37.6 (starší, funguje). Nasadit spolu s dohledem **1.15.16**."
        ),
    },
    "1.37.6": {
        # ⭐ 6. 10. 2026 — balík D7 + D8 (barvy, věty a citace reportu pro
        # lékaře; docs/audit-overeni-2026-10-02/OPRAVY-D7-D8.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report: karty pravidel, hypo, jídla, heatmapy a interní skóre "
            "neutrálně (barva jen tam, kde je zdroj), cíl TIR jeden práh 70 %, "
            "citace tam, kde zdroj je (registr +11 klíčů vč. LX5-01–04), věty bez "
            "zdroje → popis dat, prahy zjištění se štítkem „pravidlo GlucoBite“, "
            "vrácené cíle HbA1c, po jídle, TK, BMI (WHO) a spánek (AASM) s citací, "
            "EN desetinná tečka; cache reportu `gb024-v23`. API beze změny. "
            "`LATEST_APP_VERSION` zůstává **1.24.0**. APK 1.24.0 ✅, APK 1.23.x "
            "jako u 1.37.5 (starší, funguje). Nasadit spolu s dohledem **1.15.15**."
        ),
    },
    "1.37.5": {
        # ⭐ 6. 10. 2026 — balík D6 (věty a některé barvy reportu pro lékaře;
        # docs/audit-overeni-2026-10-02/OPRAVY-D6.md, KONTROLA-D6.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report: banner hypa a hlavička „cíl ≥ 70 % splněn / nesplněn“, "
            "heatmapa rizika z tabulky semaforů, GMI × HbA1c podle L4-04, rady k "
            "dávce nahrazeny popisem dat, TDD/kg, bazál a nalačno podle ADA 2026, "
            "15-15 s citací, bez slovního verdiktu Wellness, smazaná doporučení "
            "bez zdroje; registr L1-18, L1-19; cache reportu `gb024-v22`. API beze "
            "změny. `LATEST_APP_VERSION` zůstává **1.24.0**. APK 1.24.0 ✅, APK "
            "1.23.x jako u 1.37.4 (starší, funguje). Nasadit spolu s dohledem **1.15.14**."
        ),
    },
    "1.37.4": {
        # ⭐ 5. 10. 2026 — denní balík D4 (report + pravidlo souběžných session;
        # docs/audit-overeni-2026-10-02/OPRAVY-D4.md, KONTROLA-D4.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report: ruční odkazy „Riddell 2017“ → číslovaná citace L4-27, "
            "sekce kroků „Nedostatek dat“ s popisem dat a citací, „Cíle pro "
            "dospělé (18–64 let)“ z konstant věkové skupiny, tvar „1 dávka / 2 "
            "dávky / 5 dávek“ u „málo dat“, úklid 18 nepoužívaných textů katalogu; "
            "cache reportu `gb024-v21`. API beze změny. `LATEST_APP_VERSION` "
            "zůstává **1.24.0**. APK 1.24.0 ✅, APK 1.23.x jako u 1.37.3 (starší, "
            "funguje). Nasadit spolu s dohledem **1.15.13**."
        ),
    },
    "1.37.3": {
        # ⭐ 5. 10. 2026 — denní balík D3 (report po nasazení D2;
        # docs/audit-overeni-2026-10-02/OPRAVY-D3.md, KONTROLA-D3.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report: přísnější cíl pod 3,9 od 65 let včetně (jedna funkce "
            "věkové skupiny), karta „Bazál a noční hypo“ podle tabulky cílů, věty "
            "o pohybu jako popis dat + citace Riddell 2017 (L4-27), „dávka na "
            "dávku“ při 0 známých dávkách „málo dat“, neutrální barvy u stackingu "
            "a boxu „0/N léčeb“; cache reportu `gb024-v20`. API beze změny. "
            "`LATEST_APP_VERSION` zůstává **1.24.0**. APK 1.24.0 ✅, APK 1.23.x "
            "jako u 1.37.2 (starší, funguje). Nasadit spolu s dohledem **1.15.12**."
        ),
    },
    "1.37.2": {
        # ⭐ 4. 10. 2026 — denní balík D2 (report po nasazení D1;
        # docs/audit-overeni-2026-10-02/OPRAVY-D2.md, KONTROLA-D2.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report: čas pod 3,9 všude podle jedné tabulky (od 65 let cíl "
            "< 1 %) bez oranžové, „dávka na dávku“ od 20 dávek se známým aktivním "
            "inzulinem (jinak „málo dat“, procento bez barvy, vždy „k z n“), doba "
            "zotavení z hypa bez barev a „Recovery“ → „Doba zotavení“, citace ke "
            "spánku L4-42, věty o inzulinové rezistenci jako popis dat; cache "
            "reportu `gb024-v19`. API beze změny. `LATEST_APP_VERSION` zůstává "
            "**1.24.0**. APK 1.24.0 ✅, APK 1.23.x jako u 1.37.1 (starší, funguje). "
            "Nasadit spolu s dohledem **1.15.11**."
        ),
    },
    "1.37.1": {
        # ⭐ 3. 10. 2026 — denní balík D1 (report po nasazení 1.37.0;
        # docs/audit-overeni-2026-10-02/OPRAVY-D1.md, KONTROLA-D1.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace**. 🔒 Výpočet dávky **beze změny**. "
            "Jen report: doba zotavení z hypa jednou definicí (od začátku epizody "
            "do potvrzeného konce) bez hodnocení, barvy procent pod 3,9 / 3,0 z "
            "jedné tabulky (B20.7), banner „Události pod 3,0 (≥ 15 min)“, věty o "
            "spánku a Wellness jako popis dat, „dávka na dávku“ jen ze známých "
            "dávek („k z n“), medián dávky na 10 g bez posuzovaného jídla; cache "
            "reportu `gb024-v18`. API: `/statistics/metric-trend` má u bodu "
            "`metodika` a v odpovědi `zlom_metodiky` (aditivně). "
            "`LATEST_APP_VERSION` zůstává **1.24.0**. APK 1.24.0 ✅, APK 1.23.x "
            "jako u 1.37.0 (starší, funguje). Nasadit spolu s dohledem **1.15.10**."
        ),
    },
    "1.37.0": {
        # ⭐ 3. 10. 2026 — noc 3. 10. 2026 + OPR-2 (R2–R8) + OPR-3
        # (docs/audit-medicinsky-2026-10/NOC-SOUHRN-2026-10-03.md,
        # docs/audit-overeni-2026-10-02/OPRAVY-OPR-2.md, OPRAVY-OPR-3.md).
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0102, ⛔ BEZ migrace** (záloha při nasazení dál povinná). "
            "🔒 **Mění číslo dávky (schválil majitel 2. 10.):** R2 — stránka "
            "Korekce dá 0 U, když aktivní inzulin korekci pokryje, i při rostoucím "
            "trendu (jen dolů); R3 — zbytek aktivního inzulinu pod 0,05 U už "
            "nespustí strop aktivního inzulinu (jen nahoru, vzácné). Dál R4 "
            "(upozornění u pizza dávky nad skutečně podaným maximem), R5 (vážení "
            "čtení u výpadku dat), R6, R8 (bez „z X U“ v řetězu stropů), "
            "dodělávky B7 a B10; report: noc 00:00–05:59 + pozdní večer, hyper "
            "epizody a souvislosti, zotavení, semafory, události pod 3,0, B24, "
            "B25, NOC-REP; trend mezi reporty podle metodiky (OPR-3); cache "
            "reportu `gb024-v17`. `LATEST_APP_VERSION` → **1.24.0**. Alarmová "
            "cesta beze změny. Starší APK 1.23.x / 1.22.0 fungují (R2 a R3 "
            "počítá server), ale ukazují vlastní věty s radou k dávce v banneru "
            "nemoci a nízké recovery ⇒ aktualizovat na **1.24.0**. ⚠️ Po "
            "nasazení skripty `prestavba_rozpadu_historie` a "
            "`prepocet_nabehu_inzulinu` **jen `--dry-run`** (výstup auditorovi). "
            "Nasadit spolu s dohledem **1.15.9**."
        ),
    },
    "1.36.0": {
        # ⭐ 2. 10. 2026 — noční medicínský audit 1.–2. 10. 2026 + OPR-1
        # (docs/audit-medicinsky-2026-10/NOC-SOUHRN-2026-10-02.md,
        # docs/audit-overeni-2026-10-02/OPRAVY-OPR-1.md) + P3 OFF diakritika.
        "verdict": VERDICT_OK,
        "note": (
            "⚠️ **Migrace 0096–0102** (schéma **0095 → 0102**, 7 migrací "
            "najednou) ⇒ nasazovat **se zálohou** (⛔ bez `-SkipBackup`). "
            "💉 Stropy dávky (B2: tvrdý strop 30 U, upozornění nad 40 % TDD, "
            "strop aktivního inzulinu jen při IOB > 0), upozornění při korekci "
            "(B9), pizza dávka (B8), karta „Na pero“ (B6), kalkulačka korekce "
            "bez jídla `POST /bolus-calculator/korekce` (B10), parametry "
            "aktivního inzulinu pro každého `GET/PUT /iob/nastaveni` (B7; "
            "stávajícím migrace zapíše dnešní hodnoty ⇒ IOB bit po bitu "
            "stejný); rozpad dávky + B+ (B3/B30.1) a doba náběhu (B30.2) jen "
            "**nanečisto**; report podle konsenzu (B18–B21, B20.1/.4, B31); "
            "opravy OPR-1; OFF diakritika v `OFF_CONTACT`. "
            "`LATEST_APP_VERSION` → **1.23.0**. Výpočet dávky u stávajících "
            "uživatelů beze změny kromě schválených stropů B2; alarmová cesta "
            "beze změny. APK 1.22.0 funguje (bez novinek, upozornění 40 % TDD "
            "s nadpisem „Dávku jsem upravil“); stránku Korekce a nastavení IOB "
            "má až APK **1.23.0**. ⚠️ Po nasazení skripty "
            "`prestavba_rozpadu_historie` a `prepocet_nabehu_inzulinu` **jen "
            "`--dry-run`** (výstup Claudovi, `--apply` až po kontrole). "
            "Nasadit spolu s dohledem **1.15.7**."
        ),
    },
    "1.35.0": {
        # ⭐ 1. 10. 2026 — B8 (opravy auditu B8-DIAG / B8-SOUBORY / B8-OURA,
        # potraviny POTRAVINY-OFF + POTRAVINY-BLS; docs/tester1/NASAZENI-B8.md).
        "verdict": VERDICT_OK,
        "note": (
            "⛔ **Bez migrace** (schéma zůstává **0095**). 🥗 Nový zdroj "
            "potravin **BLS 4.0** (obecná tabulka, 1 483 položek, "
            "`source = \"bls\"`) — ⚠️ do DB jen ručním importem "
            "`python -m scripts.import_bls --apply` po nasazení; hledání "
            "nově bez diakritiky, víceslovně a podle synonym. Open Food Facts: "
            "doplňkové celosvětové hledání, User-Agent z `OFF_CONTACT` "
            "(⚠️ nastavit v `.env`), měření nenalezených "
            "`GET /api/v1/foods/ops/not-found` (za `X-API-Key`). "
            "🔒 Opravy auditu: odjmenování diagnostiky i při selhání, výmaz "
            "souborů hlásí neověřený koš (`kos_neoveren`), Oura záloha při "
            "zámku. `LATEST_APP_VERSION` → **1.22.0**. Výpočet dávky, IOB "
            "i alarmy beze změny; APK 1.21.0 i 1.22.0 funguje (1.21.0 ukáže "
            "položky BLS jen se zdrojem „bls“). Nasadit spolu s dohledem "
            "**1.15.6**."
        ),
    },
    "1.34.1": {
        # ⭐ 30. 9. 2026 — B7 (Health Connect volitelný + `LATEST_APP_VERSION`).
        "verdict": VERDICT_OK,
        "note": (
            "⛔ **Bez migrace** (schéma zůstává **0095**). 🩺 Health Connect "
            "je volitelný: nález `hc_permissions_missing` (⚠️ „Vidět, neřešit "
            "hned“) i `hc_permissions_unknown` vzniká jen u pacienta, u kterého "
            "se HC očekává (záměr „používat“ nebo data z HC za posledních "
            "30 dní); jinak jen informace v kartě oprávnění. "
            "`LATEST_APP_VERSION` → **1.21.0**. API kontrakt, výpočet dávky, "
            "IOB i alarmy beze změny; APK 1.20.0 i 1.21.0 funguje. Nasadit "
            "spolu s dohledem **1.15.5** (oprava řádku „📦 Nejnovější vydané "
            "APK“ je v dohledu)."
        ),
    },
    "1.34.0": {
        # ⭐ 30. 9. 2026 — B6 (tester č. 1: T1-D + T2-B; docs/tester1/NASAZENI-B6.md).
        "verdict": VERDICT_OK,
        "note": (
            "⚠️ **S migrací 0095** (schéma 0094 → **0095**; jen nové nullable "
            "sloupce bez defaultu a bez dopočtu — makra jídel a snímek výživy "
            "při zápisu; záloha DB před migrací). Nové: denní souhrn výživy "
            "(`/statistics/nutrition/day`), import / export katalogu jídel "
            "(JSON, meze, rate limit), `dashboard_metrics` v "
            "`/garmin-ciq/latest` (chybějící = `null`, ⛔ ne 0), Libre "
            "u pacienta s Dexcomem „nečeká se“ místo ❔, potvrzení soukromí "
            "pro 2 pacienty (`/overview → privacy.review_limit` = 2). "
            "`LATEST_APP_VERSION` → **1.20.0**. Výpočet dávky, IOB i alarmy "
            "beze změny (makra do dávky ⛔ nevstupují). Stará APK 1.18.0 / "
            "1.19.0 funguje (pole jen přibyla). ⚠️ Nasadit **spolu s dohledem "
            "1.15.4** — starý dohled s tímhle backendem schová 🔴 pruh "
            "soukromí bez ✅ řádku s potvrzením."
        ),
    },
    "1.33.1": {
        # ⭐ 29. 9. 2026 — B5 (jen `LATEST_APP_VERSION` → 1.19.0; NASAZENI-B5.md).
        "verdict": VERDICT_OK,
        "note": (
            "⛔ **Bez migrace** (schéma zůstává 0094). Jako 1.33.0. ⛔ Jediná "
            "změna: `LATEST_APP_VERSION` → **1.19.0** (APK s automatickým "
            "prostřikem u pera), aby server telefonu s 1.18.0 řekl „je "
            "k dispozici novější verze“ (jen informativní řádek, nic "
            "neblokuje). API kontrakt, výpočet dávky, IOB i alarmy beze změny; "
            "stará APK 1.18.0 funguje (viz řádek APK 1.18.0)."
        ),
    },
    "1.33.0": {
        # ⭐ 29. 9. 2026 — B4 (noc 28.–29. 9.: N1–N4 + R-1; NASAZENI-B4.md).
        "verdict": VERDICT_OK,
        "note": (
            "⛔ **Bez migrace** (schéma zůstává 0094). Historie jídel a ISF se "
            "opraví hned (N1): pozdě naskenovaná dávka opraví jídla až 5 h po "
            "ní, dopsané jídlo přestaví sousedy ±4 h a přepočítá ISF, léčba "
            "hypa zapsaná později hned přepočítá ISF, souběžné přepočty se "
            "nezahazují, pokrytí CGM pro ISF ±2,5 min kolem bodu (⛔ vzorec "
            "dávky ani prahy beze změny — mění se jen vstupy). Garmin strop "
            "podle pokusů, Oura bez falešného zámku, hypo-risk při datech "
            "16–20 min bez slepování dvou senzorů (hodnota i notifikace id 11 "
            "z prioritního senzoru beze změny; N2). Report pro lékaře v11: "
            "„splňuje cíl“ jen z mezinárodního TIR, den s pokrytím < 70 % se "
            "ve wellness nehodnotí, cache `gb024-v11` ⇒ každý report se jednou "
            "přepočítá (N3). Deploy kód 2 = „NASAZENO, NEOVĚŘENO“, záloha "
            "rozliší je / není / nevím (N4). Pole aditivní (`cgm_age_min`, "
            "`attempts`); ⚠️ stará APK 1.17.0 nespadne (viz řádek APK 1.17.0 — "
            "co opravuje až APK 1.18.0). Po nasazení jednorázová přestavba "
            "historie + přepočet ISF (jen se souhlasem, `NASAZENI-B4.md`)."
        ),
    },
    "1.32.0": {
        # ⭐ 28. 9. 2026 — B3 (noc 27.–28. 9.: PA-P1, P3b, P4, P6; NASAZENI-B3.md).
        "verdict": VERDICT_OK,
        "note": (
            "⛔ **Bez migrace** (schéma zůstává 0094). Dávky inzulinu "
            "a glykémie se přijímají **po položkách** — vadná (mimo rozsah, čas "
            "z budoucnosti, rozbitý záznam) se odmítne v `rejected_items` "
            "(`code`, `permanent`), platné se uloží (O48, O138 B; meze beze "
            "změny). Report pro lékaře v10: místo rad popis dat + „probrat "
            "s lékařem“, ISF „blok, jinak den“ (O132 B), `estimated_rescue_g` "
            "pryč (O133), staré aliasy pryč, cache `gb024-v10` ⇒ každý report "
            "se jednou přepočítá. Anglický report přeložený celý (⚠️ bez odborné "
            "revize — aktivně nenabízet). Výzkumný export Modelu B / C jen "
            "s hlavičkou (O147, offline skripty). Pole aditivní; ⚠️ stará APK "
            "1.16.0 nespadne, jen trvale odmítnutou položku ukáže jako čekající "
            "(viz řádek APK 1.16.0). Výpočet dávky, IOB a alarmy beze změny."
        ),
    },
    "1.31.0": {
        # ⭐ 27. 9. 2026 — B2 (vlny V3–V6 auditu 2026-09-23, NASAZENI-B2.md §2.1).
        "verdict": VERDICT_OK,
        "note": (
            "Migrace **0091** (`rescue_events.idempotency_key`) + **0092** "
            "(`supply_operation_receipts`) + **0093** (záloha skóre Oury, "
            "`sensor_absent_since`) + **0094** (kotva shadow Modelu A), všechny "
            "jen přidávající. Report bez terapeutických rad, cache v9; pizza "
            "druhá dávka z vlastních dávek + obvyklý čas (O102 B / O103 B); Oura "
            "skóre spánku z `daily_sleep` (O111 C + skript), ranní predikce jen "
            "z dnešní / včerejší noci, > 1 chybějící složka ⇒ `available:false` "
            "(O110 C); Libre „senzor není“ jen dopředu (O112 B); neznámý zdroj "
            "glykémie odmítnut po položkách; deník odvolání, smazání účtu přes "
            "koš; výzkum offline beze vlivu na dávku. Pole aditivní; ⚠️ stará "
            "APK 1.15.0 ukáže u části věcí méně (viz řádek APK 1.15.0)."
        ),
    },
    "1.30.0": {
        # ⭐ 26. 9. 2026 — B1 (vlny V1 + V2a + V2b + V2c auditu 2026-09-23).
        "verdict": VERDICT_OK,
        "note": (
            "Migrace **0089** (`observed_dose`) + **0090** (`isf_korekce`), "
            "obě jen přidávající. Vypočtený ISF jen z čistých korekcí, výběr "
            "část dne → celodenní → ruční → 100/TDD, v noci nikdy větší dávka "
            "(podle znaménka korekce); strop aktivního inzulinu výrazně "
            "(„Dávku stáhl strop aktivního inzulinu“ místo „zkontroluj porci“); "
            "historie jídla podle K2-2 B / C03 / O50–O54 + týdenní přestavba; "
            "hypo-risk podle prioritního senzoru; vyhodnocení alarmů kontrakt v2 "
            "(❔ místo „planý“). Pole aditivní; ⚠️ stará APK 1.14.0 ukáže "
            "u části věcí méně (viz řádek APK 1.14.0)."
        ),
    },
    "1.29.0": {
        "verdict": VERDICT_OK,
        "note": (
            "🎯 **Server sčítá, kolik upozornění bylo trefných a kolik planých** "
            "(trefa / planý / ❔ nevíme — ❔ ⛔ není planý poplach) a posílá to "
            "dohledu (`/api/health/ops`, `/system` → smyčky) ⇒ panel "
            "„🎯 Úspěšnost upozornění“. Alarmová cesta netknutá, vypínač "
            "`TASK_OUTCOME_RECORDING_ENABLED`. "
            "⌚ **Co server z hodinek odmítl, je vidět** (`GB-CIQ-REJECTED`): "
            "kolik, proč, u neznámých metrik i jména — v paměti od startu "
            "backendu, ⛔ žádný poplach, ⛔ nemění stav řádku Garminu. "
            "📱 `/system` nese `latest_app_version` + `app_update_url_set` "
            "(totéž číslo jako `/api/v1/version-info`) ⇒ sloupec „Nová APK?“ "
            "a poplach do HA. ⭐ Pole aditivní. ⛔ Bez migrace (schéma 0088)."
        ),
    },
    "1.28.0": {
        "verdict": VERDICT_OK,
        "note": (
            "\U0001f4f7 **Fotky u polo\u017eek katalogu j\u00eddel se uklada\u00ed na server** "
            "(migrace **0087**) \u2014 do te\u010f \u017eily jen v telefonu a p\u0159i p\u0159einstalaci "
            "byly \u26d4 nen\u00e1vratn\u011b pry\u010d. \u2b50 Fail-safe: selh\u00e1n\u00ed fotky \u26d4 neshod\u00ed sync "
            "ani neztrat\u00ed polo\u017eku. \U0001f512 Kontrola typu podle OBSAHU, \u26d4 ne p\u0159\u00edpony. "
            "\U0001f50e **Kdo potvrdil sd\u00edlen\u00ed reportu** (migrace **0088**) \u2014 ukl\u00e1d\u00e1 se "
            "i verze appky; star\u0161\u00ed APK ji neposl\u00e1 \u21d2 `NULL` = \u2754 **nev\u00edme** "
            "(\u26d4 nikdy dosazen\u00e1 v\u00fdchoz\u00ed hodnota). "
            "\u231a **Denn\u00ed agregace Garminu v z\u00f3n\u011b pacienta** \u2014 \u2b50 fail-safe Praha "
            "\u21d2 bit-identick\u00e9 SQL s d\u0159\u00edvej\u0161kem. "
            "\U0001f4ca **Report: \u201eodraz po hypu\u201c po\u010d\u00edt\u00e1 jen HODNOTITELN\u00c9 p\u0159\u00edhody** "
            "\u2014 hypo bez CGM dat v okn\u011b u\u017e \u26d4 nekaz\u00ed jmenovatel. \U0001f534 To **m\u011bn\u00ed "
            "\u010d\u00edslo, kter\u00e9 vid\u00ed l\u00e9ka\u0159** \u2014 proto je v reportu vid\u011bt "
            "\u201e1 z 2 hodnotiteln\u00fdch p\u0159\u00edhod \u00b7 1 bez CGM dat\u201c."
        ),
    },
    "1.27.0": {
        "verdict": VERDICT_OK,
        "note": (
            "\U0001f551 **No\u010dn\u00ed okno dohledu v z\u00f3n\u011b PACIENTA** (rozhodnut\u00ed majitele "
            "23. 9. 2026) \u2014 kdy\u017e bude pacient v jin\u00e9 z\u00f3n\u011b, tlum\u00ed se hl\u00e1\u0161en\u00ed "
            "\u201en\u011bco nechod\u00ed\u201c v **jeho** noci. \u2b50 Fail-safe: nezn\u00e1m\u00e1 z\u00f3na \u21d2 Praha "
            "\u21d2 **bit-identick\u00e9** chov\u00e1n\u00ed s d\u0159\u00edvej\u0161kem. "
            "\U0001f4ca **Wellness sk\u00f3re: \u201ebez hypo\u201c jen ze ZM\u011a\u0158EN\u00ddCH dn\u016f** \u2014 den bez "
            "senzoru se u\u017e \u26d4 nepo\u010d\u00edt\u00e1 jako \u201eden bez hypoglyk\u00e9mie\u201c. "
            "\u2b50\u2b50 *Nam\u011b\u0159en\u00e1 0 je V\u00ddSLEDEK; chyb\u011bj\u00edc\u00ed \u00fadaj je NEZNALOST.* "
            "\u26d4 \u017d\u00e1dn\u00fd zm\u011b\u0159en\u00fd den \u21d2 \u2754 **nev\u00edme** (\u26d4 ne 0, \u26d4 ne 100 %) a slo\u017eka "
            "vypadne ze sk\u00f3re. V reportu je nov\u011b vid\u011bt, **z kolika dn\u016f** se po\u010d\u00edtalo. "
            "\u2696\ufe0f Texty souhlasu v5 u\u017e \u26d4 nejsou ozna\u010den\u00e9 jako DRAFT \u2014 jsou "
            "**v provozu** (rozhodnut\u00ed majitele 23. 9.); pr\u00e1vn\u00ed revize prob\u011bhne "
            "pozd\u011bji jako revize cel\u00e9 aplikace, \u26d4 nen\u00ed podm\u00ednkou nasazen\u00ed."
        ),
    },
    "1.26.0": {
        "verdict": VERDICT_OK,
        "note": (
            "\U0001f30d **\u010cas pacienta, \u26d4 ne serveru.** Den, hranice dne i denn\u00ed "
            "souhrny se po\u010d\u00edtaj\u00ed v **z\u00f3n\u011b pacienta** (14 m\u00edst, `user_profiles.timezone` "
            "z migrace 0048) \u2014 do te\u010f byl v okn\u011b 00:00\u201302:00 v\u011bk a \u201edny od odb\u011bru\u201c "
            "**o den vedle**. \u2b50 Fail-safe: chyb\u011bj\u00edc\u00ed z\u00f3na \u21d2 Praha \u21d2 \u010d\u00edsla "
            "**bit-identick\u00e1 s d\u0159\u00edvej\u0161kem**. \U0001f4ca Zm\u011b\u0159eno na 121 162 m\u011b\u0159en\u00edch: "
            "celkov\u00e9 TIR se ⛔ nem\u011bn\u00ed, m\u011bn\u00ed se **denn\u00ed rozpad**. "
            "\u2696\ufe0f **Sb\u011br bez dolo\u017een\u00e9ho souhlasu se u\u017e pozn\u00e1**: p\u0159\u00edznak pro "
            "`revoked`/`missing` + poplach `consent_collection` do dohledu "
            "(vy\u017eaduje dohled **1.13.0+**). \u26d4 Sb\u011br po\u0159\u00e1d b\u011b\u017e\u00ed d\u00e1l \u2014 to je "
            "z\u00e1m\u011br kv\u016fli no\u010dn\u00edm alarm\u016fm. "
            "\U0001f355 `GET /meals/{id}/delayed-absorption` um\u00ed voliteln\u00fd `portions` "
            "(bez n\u011bj **bitov\u011b stejn\u00e9** chov\u00e1n\u00ed). \u26d4 Bez migrace."
        ),
    },
    "1.25.1": {
        "verdict": VERDICT_OK,
        "note": (
            "\u2754 **Posledn\u00ed \u010dl\u00e1nek \u0159et\u011bzu o Health Connectu.** Backend te\u010f "
            "hl\u00e1s\u00ed `hc_permissions_unknown`, kdy\u017e appka opr\u00e1vn\u011bn\u00ed ⛔ neohl\u00e1s\u00ed \u2014 "
            "ale \u26d4 **jen u APK 1.12.0+**, kter\u00e1 to pole poslat UM\u00cd. "
            "\U0001fa64\U0001fa64 U star\u0161\u00edch appek je ticho **o\u010dek\u00e1van\u00e9**, ⛔ ne "
            "nev\u011bdomost \u2014 bez t\u00e9 podm\u00ednky by se cel\u00e1 kohorta star\u00fdch telefon\u016f "
            "p\u0159eklopila z \u201eok\u201c na \u201eunknown\u201c kv\u016fli poli, o kter\u00e9m jejich appka "
            "nikdy nesly\u0161ela. \u26d4 Stav z\u016fst\u00e1v\u00e1 `unknown`, ⛔ NIKDY `degraded`: "
            "Health Connect ⛔ nenese glyk\u00e9mii, hypo alarm to neohro\u017euje. "
            "\U0001f4f1 `LATEST_APP_VERSION` \u2192 **1.12.1**. \u26d4 Bez migrace."
        ),
    },
    "1.25.0": {
        "verdict": VERDICT_OK,
        "note": (
            "⚠️ **Schéma 0086 — S MIGRACÍ.** Nový sloupec "
            "`user_consents.shown_locale` (`VARCHAR(10)`, nullable, ⛔ bez "
            "defaultu a ⛔ bez backfillu). "
            "⚖️ **Doklad o souhlasu nově říká, v jakém jazyce ho člověk "
            "OPRAVDU četl.** Do 1.24.1 se ukládal jazyk, který si klient "
            "**přál** — a protože katalog má jen `cs`, vznikal v databázi "
            "řádek „souhlas v `sk`\" nad **českým** textem. "
            "❔ `NULL` = **nevíme** (řádek starší než 22. 9. 2026), "
            "⛔ ne „cs\" — staré řádky se ZÁMĚRNĚ nedoplňovaly domněnkou. "
            "⭐ `GET /consents` a odpovědi grant/revoke nesou pole "
            "`shown_locale` **navíc**; starší APK ho nezná a ⛔ nic se mu "
            "tím nemění. "
            "⛔⛔ Alarmy, CGM ani bolus se ⛔ NEMĚNÍ."
        ),
    },
    "1.24.1": {
        "verdict": VERDICT_OK,
        "note": (
            "Jako 1.24.0 (sch\u00e9ma **0085**, \u26d4 bez migrace). "
            "\u26d4 Jedin\u00e1 zm\u011bna: `LATEST_APP_VERSION` \u2192 **1.12.0**."
        ),
    },
    "1.24.0": {
        "verdict": VERDICT_OK,
        "note": (
            "\u26a0\ufe0f **Sch\u00e9ma 0085 \u2014 S MIGRAC\u00cd.** Nov\u00fd sloupec "
            "`device_monitor_heartbeats.hc_permissions_granted` "
            "(`bool`, nullable, **bez defaultu** \u2014 default by z \u2754 "
            "\u201cnev\u00edme\u201d ud\u011blal tvrzen\u00ed). "
            "\u2b50 Backend te\u010f um\u00ed p\u0159ijmout od telefonu informaci, jestli m\u00e1 "
            "appka opr\u00e1vn\u011bn\u00ed k **Health Connectu** \u2014 do 1.23.1 to dohled "
            "\u26d4 nev\u011bd\u011bl a odebran\u00e9 opr\u00e1vn\u011bn\u00ed poznal a\u017e podle toho, \u017ee "
            "p\u0159estala chodit data. "
            "\U0001f6ab Nov\u00fd n\u00e1lez `hc_permissions_missing` je **degraded**, "
            "\u26d4 ne critical \u2014 Health Connect nenese glyk\u00e9mii a hypo alarm "
            "neohro\u017euje. "
            "\U0001f507 A `dnd_unknown` se **kone\u010dn\u011b pos\u00edl\u00e1**: do 1.23.1 se "
            "\u0159e\u0161ilo jen `is False`, tak\u017ee \u2754 \u201cnev\u00edme, jestli Neru\u0161it "
            "um\u011b alarm\u201d bylo k nerozezn\u00e1n\u00ed od \u201cv\u0161e v po\u0159\u00e1dku\u201d."
        ),
    },
    "1.23.1": {
        "verdict": VERDICT_OK,
        "note": (
            "Jako 1.23.0. \u26d4 Jedin\u00e1 zm\u011bna: `LATEST_APP_VERSION` "
            "\u2192 **1.11.0** \u2014 \u010d\u00edslo, kter\u00e9 server \u0159\u00edk\u00e1 telefonu jako "
            "nejnov\u011bj\u0161\u00ed APK. \u2b50 Bez n\u011bj by appka 1.11.0 byla nov\u011bj\u0161\u00ed "
            "ne\u017e to, co server p\u0159izn\u00e1v\u00e1, a dohled by hl\u00e1sil zastaralou verzi."
        ),
    },
    "1.23.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0084, ⛔ BEZ migrace**. "
            "\U0001F4E7 **Crash report jde přes `aiSMTP` s ověřením**, ⛔ ne "
            "přes `smtplib.SMTP(\"localhost\", 25)` — ten na serveru "
            "⛔ neexistuje, takže hlášení pádů appky **tiše padala**. "
            "Bez `SMTP_USER`/`PASSWORD` se ⛔ neposílá a řekne se to do logu; "
            "selhání pošty ⛔ nikdy neshodí endpoint. "
            "\U0001F4BE **JSON export dat se streamuje na disk** místo "
            "držení všech řádků v paměti (naměřeno: 6 600 řádků "
            "12 MB \u2192 4,3 MB). \u2b50 Stejný protokol jako ZIP. "
            "\U0001FAA4 A **`conftest` podepisuje tokeny testovacím tajemstvím** "
            "natvrdo, ⛔ ne přes `setdefault` — jinak cizí `JWT_SECRET_KEY` "
            "v prostředí měnil výsledek testů."
        ),
    },
    "1.22.1": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0084, ⛔ BEZ migrace**. "
            "⏸️ **Přepínač C3 je konečně VIDĚT.** "
            "🔴 `RECONSENT_ZASTAVIT_PO_LHUTE` se do dneška "
            "⛔ neobjevoval v žádném výstupu ⇒ po přepnutí se "
            "⛔ nedalo poznat, jestli platí — a je to přepínač "
            "s **právním účinkem**. "
            "⭐ Blok `reconsent` má nové pole `zastavuje_po_lhute` "
            "(`bool`), a to ve **všech čtyřech** větvích včetně "
            "fail-open: *porucha databáze ⛔ nesmí změnit odpověď na "
            "otázku, co má server nastavené*. "
            "⭐⭐ *Nastavení ⛔ NENÍ důkaz o chování — až dokud "
            "ho někdo nepřečte.* (Táž třída jako `ALERTING_ENABLED` "
            "vs. `alerting: armed`.) "
            "⏸️ Nasazení chování ⛔ NEMĚNÍ. "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se "
            "⛔ NEMĚNÍ."
        ),
    },
    "1.22.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0084, ⛔ BEZ migrace**. "
            "⏱️ **`GET /consents` nově vrací blok `lhuta`** "
            "(kolik zbývá, co se po lhůtě zastaví a co se "
            "⛔ NIKDY nezastaví). \U0001f534 Do dneška appka "
            "o lhůtě ⛔ nevěděla nic ⇒ člověk "
            "mohl dostat tři výzvy a ⛔ ani jednou se nedozvědět, "
            "že mu něco běží. ⛔ Při vypnuté "
            "variantě C je blok **inertní** a kód se ⛔ ani "
            "nedotkne databáze — *nesmíme hrozit něčím, "
            "co neuděláme*. ⏸️ Nasazení chování "
            "⛔ NEMĚNÍ. "
            "\U0001f517 **Seznam vydaných odkazů — nový "
            "`GET /api/v1/export/tokens`.** ⚖️ Odvolání souhlasu "
            "⛔ samo nezneplatní odkazy, které už byly vydány — "
            "na to je samostatná akce, a ta ⛔ NEMĚLA UI: "
            "`POST /export/tokens/{id}/revoke` existoval od "
            "července, ⛔ ale mobil to `id` ⛔ neměl odkud vzít. "
            "✅ `generate` teď vrací `id`; nový endpoint vrací "
            "stav (`aktivni` · `vyprsel` · `zneplatnen`), počty "
            "otevření a časy — ⭐ **včetně mrtvých odkazů** "
            "(historie ≠ aktuální stav). "
            "\U0001f512 ⛔ Token ani URL v seznamu ⛔ NEJSOU a být "
            "⛔ nemohou: v DB je od migrace 0053 ⛔ jen SHA-256 "
            "otisk. ⇒ **server = stav, telefon = URL**. "
            "⚠️ **Zneplatnění přebíjí vypršení**, aby nezmizela "
            "stopa po vědomém zrušení. "
            "✅ Hláška 422 u `generate` smí zase slibovat "
            "zneplatnění — od téhle verze je to ⭐ pravda. "
            "⚠️ `LATEST_APP_VERSION` → **1.9.2** (APK `1.9.2+17` "
            "má obrazovku *Export → Vydané odkazy*). "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se "
            "⛔ NEMĚNÍ."
        ),
    },
    "1.21.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0084, ⛔ BEZ migrace** (tu přinesla 1.20.0). "
            "⚖️ **Varianta C3: zastavení po lhůtě teď opravdu "
            "zastavuje.** 1.20.0 vydala jmenný seznam zastavitelných "
            "účelů i vypínač, ⛔ ale ten vypínač ⛔ nikdo nečetl — "
            "varianta C byla dokumentace, ⛔ ne chování. "
            "⭐⭐ *Seznam, kterého se nikdo neptá, ⛔ není pravidlo.* "
            "⏸️ `RECONSENT_ZASTAVIT_PO_LHUTE` je dál **false** ⇒ "
            "nasazení téhle verze chování ⛔ NEMĚNÍ ani o jeden dotaz "
            "do DB. "
            "\U0001f534 Zastavit se smí ⛔ JEN `model_training`, "
            "`labs_docs_processing`, `crash_reports`, `analytics_diagnostics`. "
            "`care_analytics` a `third_party_integrations` ⛔ NIKDY — "
            "jejich zastavení by umlčelo noční hypo alarmy. "
            "\U0001f507 `GET /api/v1/consents` nově nese `zastavene_ucely` "
            "(účel · důvod česky · dnů po lhůtě) ⇒ appka to "
            "řekne nahlas. ⚠️ Starší APK pole ignoruje — nic se "
            "mu nerozbije. "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.20.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0084** (⚠️ migrace "
            "`report_tokens.sharing_acknowledged_at`, additivní a nullable). "
            "⚖️ **Vydání odkazu na zprávu už není souhlas, ale "
            "POTVRZENÍ ÚKONU.** Účel `report_sharing` byl odebrán "
            "z `ConsentPurpose`; místo něj `POST /export/generate` čte "
            "`sharing_acknowledged` z těla. `false` ⇒ **422 a token "
            "⛔ nevznikne**; `true` ⇒ čas na token; **chybí** ⇒ ❔ "
            "*nevíme*, token vznikne, ale s `NULL` — kvůli APK ≤ "
            "1.9.0+15, které to pole neumí poslat. "
            "⚖️ **Verze souhlasu je nově per účel** ⇒ oprava "
            "jednoho textu už nevyvolá re-consent všech. "
            "❔ Fallback jazyka se **přiznává** "
            "(`fallback_locale` v `/consents/texts`). "
            "⏱️ `RECONSENT_LHUTA_DNU` = **10 dní**. "
            "⚠️ Zastavovací mechanika ještě **nefunguje** — "
            "přepínač nikdo nečeť; doplnila to až 1.21.0. "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.19.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. \u2696\ufe0f **Souhlas bez znění se "
            "nenabízí a ⛔ NEJDE udělit.** "
            "\U0001f534 Do 18. 9. \u0161lo ulo\u017eit `granted` pro \u00fa\u010del, "
            "kter\u00fd \u26d4 nem\u011bl \u017e\u00e1dn\u00fd text (`report_sharing`) \u2014 "
            "ov\u011b\u0159en\u00ed `text_hash` se d\u011blalo **jen kdy\u017e existovala aktivn\u00ed "
            "verze**, a ta pro \u00fa\u010del bez textu nikdy nevznikla \u21d2 kontrola se "
            "p\u0159esko\u010dila cel\u00e1. \u2b50 Z\u00e1mek te\u010f stoj\u00ed **P\u0158ED** n\u00ed. "
            "\u21d2 `POST /consents` vrac\u00ed **409 `consent_text_missing`**. "
            "\u2b50 **Pozitivn\u00ed detekce:** zelen\u00fd je jen \u00fa\u010del s prokazateln\u00fdm "
            "textem; chyb\u011bj\u00edc\u00ed, pr\u00e1zdn\u00fd, z\u00e1stupn\u00fd (`TBD`) i \u2754 "
            "\u201ekatalog nejde p\u0159e\u010d\u00edst\u201c \u21d2 nenab\u00edzet. "
            "\u26d4 `revoke()` se na text **nept\u00e1** \u2014 kdo m\u00e1 souhlas z minula, "
            "mus\u00ed ho um\u011bt odvolat. "
            "\U0001f501 Stav obnoven\u00ed souhlas\u016f jde do dohledu; lh\u016fta "
            "`RECONSENT_LHUTA_DNU` je \u26d4 **nestanoven\u00e1** \u21d2 \u2754, \u26d4 ne 0. "
            "\u26d4\u26d4 Matematika bolusu, IOB ani prahy alarm\u016f se \u26d4 NEM\u011aN\u00cd."
        ),
    },
    "1.18.1": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. ⭐ Oproti 1.18.0 ⛔ **žádná změna "
            "chování** — jediné, co se změnilo, je `LATEST_APP_VERSION` na "
            "**1.9.0**, tedy číslo, které server hlásí telefonu jako nejnovější "
            "APK. 🪤 Kdyby se nezvedlo, řádek „je k dispozici novější verze\" "
            "by se ⛔ nemohl objevit nikdy — a protože je ta brána **fail-open**, "
            "⛔ nic by to neohlásilo. "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.18.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. \U0001f441\ufe0f **VLNA 2.** "
            "\u26a0\ufe0f\u26a0\ufe0f **Čísla v sestavě pro lékařku SE ZMĚNILA** "
            "(TIR, korelace kroky × glykémie, TAR po pohybu, odznaky pokrytí, "
            "počet dnů s kroky) — ⛔ není to regrese, je to oprava, a sestava to "
            "o sobě ⭐ sama napíše. "
            "\U0001f4ca **TIR se počítá za CÍLEM PACIENTA**, mezinárodní 3,9–10,0 "
            "zůstává jako vedlejší číslo. ⭐ **Wellness Score krmí DÁL mezinárodní** "
            "— jinak by skóre spadlo bez jakékoli změny zdraví pacienta. "
            "\U0001f463 **Nula kroků je naměřená hodnota**, ⛔ ne chybějící údaj — "
            "opraveno na **pěti** místech naráz (mobil, sloučení zdrojů, sestava, "
            "samostatný dotaz na pokrytí, práh aktivity). Doložená nula ze "
            "sousedního sloupce téhož řádku (stres / body battery) nově **vyhrává** "
            "nad vyšším číslem z jiného zdroje. ⛔ `calories` to NEDĚDÍ. "
            "\U0001f441\ufe0f **K-práh k≥5 SUNDÁN** z agregátů dohledu a nahrazen "
            "anonymizací (⛔ žádný identifikátor, jen distribuce; fail-closed síto "
            "na straně dohledu). ⭐ Dohled tím přestal schovávat kartu zdraví "
            "přítoku dat — kvůli které nešel ohlásit třídenní výpadek 1.–4. 9. "
            "\u26a0\ufe0f Při druhém pacientovi se to musí posoudit znovu — "
            "systém si o to ⭐ řekne sám (`privacy_review_state`). "
            "⛔⛔ Matematika bolusu, IOB ani prahy glykemických alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.17.1": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. ⭐ Oproti 1.17.0 ⛔ **žádná změna "
            "chování** — dvě opravy pravdivosti. "
            "\U0001f534 **Dokončená oprava „0 % TIR\":** 16. 9. se opravil "
            "**výpočet** skóre, ⛔ ale ⭐ **výpis složek** o 104 řádků níž "
            "zůstal falsy. ⇒ Pacient s TIR 0 % dostal správně 0 bodů, ⛔ ale "
            "v rozpisu se u něj ukázalo „— (nevíme)\" místo nuly, kterou jsme "
            "⭐ znali. "
            "⭐ *Naměřená `0` je VÝSLEDEK; chybějící údaj je NEZNALOST.* "
            "\U0001f4dd Opraven **nepravdivý docstring** `cleanup_tasks.py`: "
            "tvrdil, že cron spouští dva úklidy ze šesti — ⛔ od 26. 8. "
            "neplatí, běží **všech osm** (`cleanup_all()`). "
            "⚠️ Kvůli **týdenní** kadenci úklidu žije řádek "
            "s retencí „30 dní\" reálně až **37 dní** — ⚖️ do právního kola. "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.17.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. "
            "\U0001f5d1️ **Odchozí integrace do Home Assistantu a InfluxDB "
            "SMAZÁNY.** Po každém jídle šly ven 4 zápisy do HA a jeden do "
            "InfluxDB. Majitel je ⛔ nikdy nepoužil. "
            "⛔⛔ **Poplachy DOHLEDU do HA jsou JINÁ VĚC a běží dál** — "
            "jiný kód, jiný směr, jiná konfigurace. "
            "⚠️ **`/api/health` se změnil:** zmizely klíče `influxdb` "
            "a `homeassistant`. ⇒ **`degraded` nově znamená NAŠI vadu** "
            "(databáze nebo úložiště), ⛔ ne nedostupný cizí server. "
            "\U0001f4ca **0 % TIR = 0 bodů** v hodnocení reportu — dřív dostalo "
            "**stejných 15 z 30 bodů jako „nevíme\"**, protože podmínka `if tir` "
            "brala nulu jako prázdno. "
            "\U0001f512 **Kontrola odvolání tokenu hodinek je fail-closed** — "
            "s jednou výjimkou: **chybějící tabulka** (okno mezi nasazením kódu "
            "a doběhnutím migrace) pouští dál, aby se ⛔ neodstřihly hodinky. "
            "⏱️ Dolní mez Δt u výpočtu trendu (30 s) — ⛔ chránila dělení "
            "nesmyslně malým číslem. "
            "⛔⛔ Matematika bolusu, IOB ani prahy alarmů se ⛔ NEMĚNÍ."
        ),
    },
    "1.16.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. "
            "\U0001f489 **AUD-01: podlaha dávky (G6) ODSTRANĚNA.** "
            "Pojistka zvedala malou kladnou dávku na **0,5 U** s odůvodněním "
            "„minimální krok pera\". \U0001f534 Majitel 16. 9.: *pero umí podat "
            "minimálně **1 U***. ⇒ Appka doporučovala číslo, které se ⛔ **nedá "
            "podat** — a dělala to **až ZA** stropem G2 (IOB + dávka ≤ 40 % TDD), "
            "takže ho mohla překročit **až o 0,4 U**. "
            "\U0001fa93 Nemohlo se to provalit: appka typ pera zná, ⛔ ale **krok "
            "dávkování u něj neeviduje** — a kalkulačka typ pera stejně nečte. "
            "⭐ **Rozhodnutí majitele:** appka ukáže **vypočtené číslo** "
            "(0,3 U zůstane 0,3 U; 5,1 U beze změny), ⛔ nezaokrouhluje za "
            "člověka; kolik si píchne, rozhodne uživatel a appka to pak "
            "**zpětně přečte z pera přes NFC** (rozlišení 0,1 U). "
            "⛔ `IOB_AUTHORITY_MAX_UNSEEN_U` ani `CGM_REVALIDATION_TOLERANCE_MMOL` "
            "se **nezměnily** — sdílely jen nepravdivé odůvodnění v komentáři. "
            "\U0001f5c4️ Klíč `G6_min_floor` v `dose_limited` zůstává kvůli "
            "**historii**; ⭐ nově už ho ⛔ nikdo negeneruje. "
            "✅ 212/212 ověřeno v produkčním prostředí. "
            "⚠️ **Doktorka to zatím neviděla.** "
            "⛔⛔ Alarmy, CGM ani IOB se nemění."
        ),
    },
    "1.15.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Schéma **0083, ⛔ BEZ migrace**. "
            "\U0001f534 **AUD-05: `GET /bolus-calculator/predict-hypo` SMAZÁN.** "
            "⭐ Neměl v celém repu jediného volajícího (⛔ ani mobil, ⛔ ani "
            "widget), ale počítal klinická čísla, která byla rozbitá: "
            "30minutové okno ⛔ bez kontroly stáří nejnovějšího bodu, ⛔ bez "
            "filtru `is_deleted`, výsledek ⛔ bez ořezu (predikce mohla vyjít "
            "**záporně**) — a z toho se počítaly **gramy sacharidů** až 40 g. "
            "⭐⭐ Byla to **neopravená kopie chyby, která už jednou opravená "
            "byla** (mobil dostal podlahu 2,2 mmol/L po incidentu 7. 9.). "
            "🔴 OPRAVA 23. 9. 2026: tady původně stálo, že služba "
            "`hypo_prediction_service` ZŮSTÁVÁ, protože ji volá "
            "`tasks/risk_monitor.py`. ⛔ **To nebyla pravda** — risk monitor "
            "počítá jiné číslo a tu službu nikdy nevolal. ⇒ Služba ztratila "
            "smazáním routy posledního volajícího a **23. 9. 2026 byla na "
            "rozhodnutí majitele smazána celá**. "
            "\U0001f4f1 `LATEST_APP_VERSION` → `1.7.0`. "
            "⛔⛔ Alarmy, CGM, IOB ani bolus se nemění."
        ),
    },
    "1.14.1": {
        "verdict": VERDICT_OK,
        "note": (
            "Sch\u00e9ma **0083, \u26d4 BEZ migrace**. \u2b50 K\u00f3d backendu se \u26d4 NEM\u011aN\u00cd \u2014 "
            "p\u0159ibyl **test kontraktu chybov\u00e9ho t\u011bla** (dr\u017e\u00ed, \u017ee `main.py` bal\u00ed "
            "`detail` do kl\u00ed\u010de `error` a \u017ee to mobil \u010dte) a zvedlo se "
            "`LATEST_APP_VERSION` na `1.6.1`. "
            "\U0001fa93 Ten test vznik\u00e1 proto, \u017ee tohle p\u0159ebalen\u00ed \u26d4 nikdo nehl\u00eddal "
            "a od APK 1.5.0 kv\u016fli n\u011bmu \u26d4 nefungoval dialog p\u0159ed odvol\u00e1n\u00edm "
            "souhlasu s integracemi. "
            "\u26d4\u26d4 Alarmy, CGM, IOB ani bolus se nem\u011bn\u00ed."
        ),
    },
    "1.14.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Sch\u00e9ma **0083 \u2014 \u26a0\ufe0f S MIGRAC\u00cd** (`oura_tokens.is_active`). "
            "\u2696\ufe0f **Odvol\u00e1n\u00ed integrac\u00ed kone\u010dn\u011b odpoj\u00ed V\u0160ECHNY zdroje.** "
            "Do 1.13.0 se odpojoval jen **Dexcom a Libre**, za\u0165\u00edmco \u00fa\u010del "
            "`third_party_integrations` zamyk\u00e1 **\u010dty\u0159i** \u21d2 **Garmin "
            "a Oura sb\u00edraly d\u00e1l** a dialog o nich ml\u010del. "
            "\u2b50 Garmin se te\u010f deaktivuje stejn\u011b jako Dexcom; Oura dostala "
            "vyp\u00edna\u010d (migrace 0083) a branou je "
            "`oura_auth_service.get_valid_token`. "
            "\u2b50 Nov\u00fd OAuth u Oury vyp\u00edna\u010d **vrac\u00ed zp\u011bt** \u21d2 reconnect "
            "\u26d4 neskon\u010d\u00ed ti\u0161e nefunk\u010dn\u00ed. "
            "\u2b50 Odpov\u011b\u010f 409 nov\u011b nese **hotov\u00e1 jm\u00e9na zdroj\u016f** "
            "(`zastavi_se` / `nejiste`), a\u0165 si je klient nemus\u00ed h\u00e1dat. "
            "\u26a0\ufe0f Star\u0161\u00ed APK \u010dte `aktivni_integrace` jako dosud \u2014 "
            "\u26d4 \u017e\u00e1dn\u00e1 rozbit\u00e1 kompatibilita. "
            "\u26d4\u26d4 `CONSENT_ENFORCED` z\u016fst\u00e1v\u00e1 `False`. "
            "\u26d4\u26d4 Alarmy, CGM, IOB ani bolus se nem\u011bn\u00ed."
        ),
    },
    "1.13.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace**. ⚖️ **AUD-07 část 2** — "
            "osmnáct endpointů dostalo zámek souhlasu a odvolání "
            "`third_party_integrations` nově **opravdu odpojí** sběr "
            "(do teď byl REVOKE prázdné gesto: Dexcom sbíral dál). "
            "⚠️ **ZMĚNA CHOVÁNÍ:** odvolání vrací **409 "
            "`revoke_stops_data_collection`**, dokud klient nepotvrdí, že "
            "ví o dopadu na noční alarmy. ⭐ Stará APK ten příznak "
            "neposílá ⇒ odvolání integrací z appky zatím ⛔ NEPROJDE — "
            "je to záměrně bezpečnější než tiché vypnutí alarmů; dialog "
            "dorazí s příští verzí APK. ⭐ Nový účel `report_sharing` "
            "zamyká **vydání** odkazu na report (⛔ ne prohlížení — odkaz, "
            "který už má lékař, funguje dál). "
            "⛔⛔ `CONSENT_ENFORCED` zůstává `False`: zámky zatím "
            "**neblokují**, je to příprava. "
            "⛔⛔ Alarmy, CGM, IOB ani bolus se nemění."
        ),
    },
    "1.12.6": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace** — 1.12.5 plus **jediná změna "
            "chování**: `LATEST_APP_VERSION` je nově `1.4.0`, aby server "
            "uměl telefonu říct, že vyšlo novější APK. ⚠️ Se starším "
            "backendem by appka s 1.4.0 dostávala `1.3.3` a řádek „je "
            "k dispozici novější verze“ by se ⛔ neobjevil nikdy — a ta "
            "brána je **fail-open**, takže „funguje a nic není“ vypadá "
            "⛔ stejně jako „je rozbité a nic není“. Druhá část vydání je "
            "⛔ jen TEST (zámek souhlasů nově prohledává celý backend "
            "včetně `tasks/`) — ⭐ číslo se muselo zvednout kvůli bráně "
            "G4, která porovnává otisk celého `HEAD:backend`. "
            "⛔⛔ Alarmy, CGM, IOB ani bolus se nemění."
        ),
    },
    "1.12.5": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace** — 1.12.4 plus úklid **chybového "
            "logu**: do `error_kind` (grupovací klíč) už neteče volný text "
            "z odpovědí cizích knihoven a neškodná hláška `passlib × bcrypt` "
            "se jmenovitě nesbírá. ⭐ Chybový log je měřidlo — když do něj "
            "teče očekávaný provoz, přestane měřit (10. 9. v tom šumu zapadl "
            "jediný `_TypeError`). ⛔ Žádná změna rozhraní, chování ani dat; "
            "alarmů, CGM, bolusu ani IOB se to nedotklo. ⚠️ Dohled navíc "
            "ukazuje řádek „Jmenovitě nesbíráno“ (počítadlo filtru) — se "
            "starším backendem se ten řádek prostě nezobrazí."
        ),
    },
    "1.12.4": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace** — 1.12.3 plus **jediná změna: "
            "`LATEST_APP_VERSION` → `1.3.2`**, aby server telefonu neříkal "
            "„máš aktuální verzi\", když aktuální už je 1.3.2. ⛔ Žádná "
            "změna rozhraní, chování ani dat. ⚠️ Brána verzí je dál "
            "**fail-open** — nic neblokuje (`app_update_url` prázdné), je to "
            "jeden informativní řádek v Nastavení."
        ),
    },
    "1.12.3": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace** — 1.12.2 plus **jeden přesunutý "
            "řádek** v `main.py`: `meal_events_since_router` se registruje "
            "PŘED `meal_events_router`. Do té chvíle `GET /api/v1/meal-events/"
            "since` spadalo na `GET /meal-events/{event_id}` (FastAPI matchuje "
            "v pořadí registrace) a vracelo **422 `int_parsing`** — endpoint "
            "byl od začátku nedosažitelný. ⚠️ Dopad na appku **žádný**: "
            "`mobile/lib` ten endpoint ⛔ nevolá (0 výskytů), historii táhne "
            "přes stránkované `GET /meal-events/`. ⛔ Alarmy, sync, "
            "kalkulačka i dohled beze změny. Zbytek vydání je úklid "
            "`backend/tests/` (11 testů s pevným datem `2026-08-26`, které "
            "od 28. 8. padaly navždy)."
        ),
    },
    "1.12.2": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace** — 1.12.1 plus jediná změna: "
            "`GET /api/v1/data-sources` posílá vedle české věty `hint` "
            "**aditivní `hint_key`** (`oura_open_app` …), aby si appka radu "
            "„Co s tím?\" přeložila sama (cs / en / sk) — dřív ji anglický i "
            "slovenský uživatel viděl **česky**. ⭐ Starší APK (≤ 1.3.0+5) "
            "dostane v `hint` **byte-identicky totéž co dřív**; překlad "
            "přijde až s APK 1.3.1. ⛔ Alarmy, sync, kalkulačka i dohled "
            "beze změny — dohled tohle pole nečte."
        ),
    },
    "1.12.1": {
        "verdict": VERDICT_OK,
        "note": (
            "Schéma **0082, ⛔ BEZ migrace** — obsahově je to 1.12.0 plus "
            "jediná změna: `LATEST_APP_VERSION` 1.2.0 → **1.3.0**, tedy "
            "informativní řádek „máte starou verzi\" v Nastavení appky. "
            "⛔ Nic neblokuje (`app_update_url` je prázdné). "
            "🪤 **Proč vlastní číslo:** 1.12.0 už běžela na serveru, a "
            "přestavět **nasazenou** verzi s jiným obsahem je ta samá vada, "
            "kvůli které 9. 9. vznikly dvě různé binárky widgetu 1.25.0. "
            "⭐ Pravidlo: číslo verze je **identita obsahu**."
        ),
    },
    "1.12.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Aktuální backend (schéma **0082**, ⚠️ **DVĚ migrace** — "
            "`user_data_sources` a `report_tokens.excluded_sources`). "
            "⭐⭐ **Pacient si sám řekne, která "
            "zařízení používá** (`intent`: používám / dočasně nehlídat / "
            "nepoužívám) a od téhle verze to server **opravdu respektuje**: "
            "zdroj označený „nepoužívám\" zmizí z `coverage`, ze "
            "`source-freshness` i z reportu — ⛔ žádné „Připojeno, ale bez "
            "dat\" a ⛔ žádná rada, jak spravit něco, co pacient nemá. "
            "⚠️ Do 1.11.0 se to jen **hádalo z faktu** (existuje token?), "
            "takže Health Connect nešel poznat vůbec a „mám hodinky, ale "
            "týden jsou v servisu\" se nedalo říct. "
            "⭐ **Bez řádku v `user_data_sources` se chová PŘESNĚ jako "
            "1.11.0** — nasazení samo o sobě nikomu nic nemění. "
            "⭐ Nové `GET/PUT /api/v1/data-sources`; odpověď nese i "
            "`last_data_at` (⛔ ⚠️ **není totéž co `since`** — `since` je "
            "„od kdy zdroj mám\", `last_data_at` „kdy naposledy něco "
            "poslal\"). ⭐ Před vytvořením zprávy pro lékařku se appka umí "
            "zeptat, jestli zahrnout data ze zařízení, které pacient "
            "označil jako nepoužívané; ⚠️ vynechání se do zprávy "
            "**napíše** — ⛔ nic se nezamlčí."
        ),
    },
    "1.11.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Aktuální backend (schéma **0080**, ⛔ bez migrace). "
            "⭐⭐ **Report i upozornění říkají jen to, co pacient doopravdy "
            "má.** Do 1.10.1 se za chybějící Ouru dosazovala náhradní čísla "
            "(50/50/0,6) a lékařka je viděla jako **naměřené sloupce** — "
            "⛔ 26,5 bodu ze 100 z prstenu, který pacient nemusí vlastnit. "
            "⭐ Nově se komponenta bez zdroje **vynechá** a u skóre je vždy "
            "napsáno, z jaké sestavy se počítalo. ⭐ Přibylo samostatné "
            "hodnocení **kvality dat** s individuálním 100 % (= nejlepší den "
            "pacienta), takže sundané hodinky se projeví v úplnosti dat, "
            "⛔ ne ve zdravotním skóre. ⚠️ Zdroj, který pacient nemá, "
            "se v `coverage` ani `source-freshness` **vůbec neobjeví** ⇒ "
            "mobilní upozornění „📡 data chybí\" mu přestane chodit "
            "⭐ **bez nového APK**."
        ),
    },
    "1.10.1": {
        "verdict": VERDICT_OK,
        "note": (
            "Aktuální backend (schéma **0080**, ⛔ bez migrace). ⭐ Oproti "
            "1.10.0 tři opravy „ochran, které nechránily“: odvolaný token už "
            "neprojde přes fail-open, pokažený trénink už neshodí zápis "
            "vzorků (savepoint) a server konečně hlásí telefonu **skutečnou** "
            "nejnovější verzi APK (do 1.10.0 tvrdil `1.0.0`)."
        ),
    },
    "1.10.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Aktuální backend (schéma **0080**, ⚠️ migrace). ⭐ Oproti 1.9.2 "
            "ukládá verzi Garmin widgetu, kterou hodinky posílají v "
            "`/garmin-ciq/batch` — bez něj je řádek „⌚ Garmin widget“ na "
            "Pacientech vždy ❔ (a je to pravda, ne porucha)."
        ),
    },
    "1.9.2": {
        "verdict": VERDICT_OK,
        "note": (
            "Aktuální backend (schéma 0079, ⛔ bez migrace). ⭐ Oproti 1.9.1 "
            "znovu LOGUJE: `migrations/env.py` volal `fileConfig()` s výchozím "
            "`disable_existing_loggers=True` a upgrade při startu tím na úrovni "
            "INFO umlčel celý proces — mizely všechny `*_sync.started`, "
            "`wearables.batch_start/complete` i chyby Oury. ⇒ ⛔ Do té doby se "
            "o třídenním výpadku Oury nikdo nedozvěděl. Dál: čerstvost Oury se "
            "měří z časů DAT (ne `created_at`) s prahem 48 h, mrtvý token hlásí "
            "`needs_reconnect`, Health Connect už negeneruje výzvu k akci "
            "z toho, jak často někdo potáhne obrazovku, a starší než 2–3 dny "
            "stará data nekrmí bannery. ⛔ Bolus, IOB ani alarmy se nedotklo."
        ),
    },
    "1.9.1": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "U HbA1c a váhy mimo rozsah vrací 422 místo 500 a sonda schématu "
            "neshodí zbytek stránky Systém. ⚠️ Ale ještě má tichý log: alembic "
            "při startu zahodí všechno pod WARNING ⇒ ⛔ selhání synchronizace "
            "wearables se v logu NEOBJEVÍ (opraveno v 1.9.2) a hlášky "
            "o čerstvosti Oury/Health Connectu měří náš zápis, ne stav zdroje. "
            "⭐ Klinicky nic nechybí."
        ),
    },
    "1.9.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "Druhá dávka u pizza efektu se normalizuje na porci stejně jako "
            "první. ⚠️ Nesmyslná HbA1c/váha ale ještě padá na 500 (opraveno "
            "v 1.9.1) a sonda `alembic_version` umí shodit zbytek stránky "
            "Systém na „nevíme“. ⭐ Klinicky nic nechybí."
        ),
    },
    "1.8.0": {
        "verdict": VERDICT_OK,
        "note": (
            "Backend hlásí svoji verzi (pole `system.backend.version`) a čte "
            "hlavičku `X-App-Version` u chyb. Dohled 1.6.0 s ním počítá."
        ),
    },
}

#: ⌚ ⭐ ZAPNUTO 2026-09-07. Widget od **1.17.0** posílá svoji verzi v těle
#: ``POST /api/v1/garmin-ciq/batch`` (pole ``widget_version``) a server ji
#: od **migrace 0080** ukládá do ``device_tokens``.
#:
#: ⚠️ ⛔ Nepřepínej tohle zpátky ani sem, ani tam bez druhé strany. Do 7. 9.
#: 2026 tu bylo ``False`` a bylo to **pravdivé**: verze žila jen na hodinkách.
#: Kdyby tu bylo ``True`` bez backendu, obrazovka by lhala opačným směrem —
#: tvrdila by „nevíme kvůli chybě" nad něčím, co prostě nikdo neposílá.
WIDGET_REPORTS_VERSION = True

#: ⭐ Nejnovější widget, který **opravdu existuje a jde nahrát**.
#: ⛔ Nikdy sem nepsat číslo z budoucnosti.
#:
#: 🪤 PAST, KTERÁ SE TU OTEVŘELA (10. 9. 2026)
#: ------------------------------------------
#: Tahle konstanta stála na ``1.19.0`` **dva dny poté**, co se na hodinkách
#: rozběhla ``1.26.0``. ⇒ Na `/patients` svítilo u živého, správně hlásícího
#: widgetu ❔ *„matice tuhle verzi nezná"* — a to je přesně ten **trénink
#: ignorovat ❔**, kvůli kterému se z dohledu vyhazovaly zbytečné otazníky.
#:
#: ⛔ **Proč to nikdo nezachytil:** dohled má proti rozjezdu dva testy
#: (``test_dashboard_version_matches_its_changelog`` a
#: ``test_expected_backend_version_matches_backend_changelog``) a APK má
#: ``test_newest_released_apk_has_a_matrix_row`` — ⛔ **widget neměl žádný**.
#: Sedm vydání (1.20.0–1.26.0) prošlo bez jediného červeného testu.
#:
#: ⭐ Zalepeno testem ``test_widget_version_matches_its_changelog``.
#: ⚠️ ⛔ Nadpisy v ``CHANGELOG-WIDGET.md`` mají **jednu** mřížku (``# [x.y.z]``),
#: ⛔ ne dvě jako ostatní changelogy — test na to má vlastní vzor.
#: ⚠️ 30. 9. 2026 (W128): 1.28.0 je v repu, ⏳ ještě NEPŘELOŽENÁ — dohled
#: s touhle hodnotou nasazovat až s widgetem (jinak 1.27.0 na hodinkách
#: svítí ⛔ „známá závada" dřív, než je náhrada k dispozici).
#: ⭐ 30. 9. 2026 (B6): → **1.28.1**. 1.28.0 se 30. 9. přeložila, ale pozadí
#: vyšlo 32 333 B (riziko Out Of Memory) ⇒ ⛔ nikdy nenasazena, nahrazena
#: 1.28.1. ⚠️ Dohled 1.15.4 nasazovat s vědomím, že 1.27.0 na hodinkách
#: svítí ⛔ „známá závada" do nahrání 1.28.1 (je to pravda — OOM fronty).
#: ⭐ 23. 10. 2026 (W-CIF, převzato do F9 / dohledu 1.17.3, majitel varianta
#: „a"): → **1.29.1**. 1.29.0 (W52, complication „GB DATA" pro ciferník)
#: přeložena a nahrána na hodinky majitele 23. 10.; 1.29.1 (W53) = táž
#: funkce + pojistky complication podle statických testů, přeložena 23. 10.
#: 19:26 (`EVIDENCE-BUILDU-WIDGET.md`, 6/6).
#: ⭐ 23. 10. 2026 večer (W-CIF 2, převzato do F9 / dohledu 1.17.4): →
#: **1.30.0** (W54, čas od posledního bolusu). Přeložena 23. 10. 20:46
#: (`EVIDENCE-BUILDU-WIDGET.md`, 6/6) a nahrána na hodinky majitele
#: (CHANGELOG-WIDGET.md, evidence nasazení: „oboje nasazeno“); 1.29.1 se na
#: hodinky ⛔ nenahrávala (přeskočena). ⚠️ Na ``main`` (nasazený dohled
#: 1.17.3) tu zůstalo 1.28.1 a řádek 1.30.0 chyběl ⇒ hodinky by svítily ❔.
#: ⭐ 26. 10. 2026 (#17, dohled 1.17.6): → **1.30.1** (W55, jen nový produkt
#: vívoactive 6 v manifestu, kód beze změny). Nahráno na nové hodinky majitele
#: 26. 10. (CHANGELOG-WIDGET.md, evidence nasazení). Dohled 1.17.5 ji neznal ⇒ ❔.
#: ⭐ 27. 10. 2026 (vlna Syai + R1 + Tvůj server, dohled 1.17.7): → **1.31.0**
#: (W56: adresa serveru z ``glucobite.config.json`` při buildu, glance #18 na
#: vívoactive 6). ⚠️ V repu, ⏳ ještě NEPŘELOŽENÁ (build spouští majitel) —
#: stejně jako u 1.28.0 (W128): 1.30.1 zůstává ✅, takže dohled 1.17.7 nasazený
#: před nahráním 1.31.0 ⛔ nic nerozsvítí.
CURRENT_WIDGET_VERSION = "1.31.0"

#: ⚠️ Stáří hlášení, po kterém přestává být verze tvrzením o přítomnosti.
#: Hodinky se ozývají à 5 min a ``widget_version_at`` se obnovuje nejvýš
#: jednou za 24 h ⇒ 48 h je dvojnásobek toho intervalu, ⛔ ne odhad.
#: ⭐⭐ Pravidlo je stejné jako u IOB na displeji hodinek: **hodnota bez stáří
#: vypadá sebevědoměji než hodnota, o jejímž stáří víme.**
WIDGET_VERSION_STALE_AFTER_HOURS = 48.0

WIDGET_UNKNOWN_NOTE = (
    "Hodinky se serveru o verzi zatím neozvaly. ⭐ Buď na nich běží widget "
    "**starší než 1.17.0** (ty verzi neposílaly vůbec), nebo od nasazení "
    "0080 ještě neproběhl cyklus. ⚠️ Verze jde **jen s dávkou dat na pozadí** "
    "(à 5 min) — ⛔ **ruční otevření widgetu ji nepošle**, to volá `/current`, "
    "a v něm pole `widget_version` ⛔ není. ⛔ Do té doby ji zjistíte JEN na "
    "zápěstí: stránka 16/19 „Zarizeni“, řádek „Verze“."
)

#: ⚠️ Poznámka pro **`/system`**, kde ⛔ ŽÁDNÁ pacientská data nejsou.
#:
#: 🪤 CHYBA, KTEROU TENHLE TEXT OPRAVUJE (2026-09-08): na `/system` se
#: vykresloval :data:`WIDGET_UNKNOWN_NOTE`, tedy věta *„hodinky se serveru
#: o verzi zatím neozvaly"*. ⛔ To je **tvrzení, které tahle obrazovka nemůže
#: udělat** — verze widgetu je **per pacient** a `/system` pacienty ⛔ nevidí.
#: ⇒ Řádek by zůstal ❔ **navždy**, i kdyby hodinky hlásily každých 5 minut.
#:
#: ⛔⛔ A trvale ❔ nad něčím, co je v pořádku, je **trénink ignorovat ❔** —
#: přesně to pravidlo, kvůli kterému se z dohledu odstranil čtvrtý mount.
WIDGET_SYSTEM_NOTE = (
    "⭐ Verze widgetu je **per pacient** — tahle obrazovka ji ⛔ nezná ani "
    "znát nemůže. ⇒ Najdete ji na stránce **Pacienti**, řádek „⌚ Garmin "
    "widget“, i s verdiktem a stářím hlášení. "
    "⚠️ Hodinky ji posílají **jen s dávkou dat na pozadí** (à 5 min); "
    "⛔ ruční otevření widgetu ji nepošle."
)

#: Klíč = semver widgetu. ⭐ ``note`` musí říct, **co konkrétně nepojede**,
#: ⛔ ne „možná problém".
WIDGET_COMPATIBILITY: dict[str, dict[str, str]] = {
    "1.31.0": {
        # ⭐ 27. 10. 2026 — W56 (vlna Syai + R1 + Tvůj server, Q6 + #18);
        # CHANGELOG-WIDGET.md `# [1.31.0]`, garmin-widget/docs/CHANGELOG-GARMIN.md
        # W56. ⏳ Nepřeloženo (build-widget.ps1 spouští majitel). 1.30.1
        # zůstává ✅ (adresa natvrdo = dnešní server majitele, nic nechybí).
        "verdict": VERDICT_OK,
        "note": (
            "Cílová verze (27. 10. 2026). Proti 1.30.1 tři změny: "
            "(1) 🖥️ adresa serveru ze souboru `glucobite.config.json` při "
            "sestavení (brána G1b, šablona `GlucoBiteServer.mc.sablona`), "
            "⛔ už ne natvrdo v kódu. (2) #18: glance na vysokých kartách "
            "(vívoactive 6) má svislý okraj ⇒ spodní řádek „mmol/L … min“ už "
            "není useknutý. (3) #15: **69 modelů** hodinek; na kulatém "
            "displeji má glance pravý okraj, takže „IOB … j“ už neusekne "
            "oblouk (když se IOB nevejde, zkusí se původní okraj ⇒ ⛔ IOB "
            "nezmizí); patička hlavní strany na Venu X1 už není useknutá "
            "rohem. Venu Sq 2 kreslí jako dřív; ověřeno jen simulátorem. "
            "Pozadí podle G6 beze změny proti 1.30.1. "
            "⭐ Čas bolusu dál až s backendem **≥ 1.45.0**. Co přesně: "
            "`CHANGELOG-WIDGET.md` `# [1.31.0]`. Kontrakt v2.4."
        ),
    },
    "1.30.1": {
        # ⭐ 25. 10. 2026 — W55: nový produkt vívoactive 6 (kód widgetu beze
        # změny proti 1.30.0); CHANGELOG-WIDGET.md `# [1.30.1]`. Nahráno na
        # nové hodinky majitele 26. 10. Převzato do dohledu 1.17.6 (#17).
        # 1.30.0 zůstává ✅ (funkčně totéž, jen bez vívoactive 6).
        "verdict": VERDICT_OK,
        "note": (
            "Cílová verze (26. 10. 2026). ⌚ Funkčně **totéž co 1.30.0** "
            "(čas od posledního bolusu, „GB DATA“ pro ciferník GlucoBite "
            "Face) — navíc se staví i pro **vívoactive 6** (390×390, kulatý "
            "AMOLED). ⛔ Kód widgetu, pozadí ani „GB DATA“ beze změny. "
            "⭐ Čas bolusu až s backendem **≥ 1.45.0**. Co přesně: "
            "`CHANGELOG-WIDGET.md` `# [1.30.1]`. Kontrakt v2.4."
            " ℹ️ Od 27. 10. je novější 1.31.0 (adresa serveru z konfigurace "
            "sestavení, glance na vívoactive 6 bez useknutého spodního řádku); "
            "1.30.1 funguje dál beze změny."
        ),
    },
    "1.30.0": {
        # ⭐ 23. 10. 2026 večer — W54 (W-CIF 2): čas od posledního bolusu;
        # CHANGELOG-WIDGET.md `# [1.30.0]`, garmin-widget/docs/CHANGELOG-GARMIN.md
        # W54. Nahráno na hodinky majitele 23. 10. večer. Převzato do dohledu
        # 1.17.4 (F9, majitel varianta „a"; dohled 1.17.3 na main řádek neměl).
        "verdict": VERDICT_OK,
        "note": (
            "Cílová verze (23. 10. 2026 večer). 💉 **Čas od posledního bolusu** "
            "(jen rychlý inzulin) na stránce 1/19 pod IOB („bolus pred 2 h "
            "15 min“; staré ⇒ oranžově, data > 60 min ⇒ „bolus ?“, server "
            "nezná ⇒ „bolus --“; jen popředí, ⛔ pozadí ani glance) a jako "
            "14. pole „GB DATA“ pro ciferník GlucoBite Face (0.2.0 ho ukazuje, "
            "0.1.0 ignoruje). Rozpárování maže i `cg_delta` a `cg_bolat`. "
            "⭐ Čas bolusu až s backendem **≥ 1.45.0** (`last_bolus_ago_s`; "
            "starší ⇒ „bolus --“). Pozadí 29 816 B (limit 30 500 B). Co "
            "přesně: `CHANGELOG-WIDGET.md` `# [1.30.0]`. Kontrakt v2.4 "
            "(+ volitelná pole `delta`, `series`, `last_bolus_ago_s`)."
        ),
    },
    "1.29.1": {
        # ⭐ 23. 10. 2026 — W53 (W-CIF): pojistky complication podle testů
        # `test_widget_oom_fronta` (funkčně = 1.29.0); CHANGELOG-WIDGET.md
        # `# [1.29.1]`. Převzato do dohledu 1.17.3 (F9, majitel varianta „a").
        # 🟡 23. 10. 2026 večer (W54 / F9 dohled 1.17.4): VERDICT_OK →
        # VERDICT_OLDER_OK při vydání 1.30.0 (⛔ ne známá závada). Na hodinky
        # se 1.29.1 ⛔ nenahrávala (přeskočena, CHANGELOG-WIDGET.md evidence).
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⚠️ Starší vydání (od 23. 10. 2026 večer je aktuální **1.30.0**): "
            "⛔ chybí čas od posledního bolusu na stránce 1/19 i 14. pole "
            "„GB DATA“ ⇒ ciferník 0.2.0 čas bolusu neukáže; rozpárování "
            "nemaže `cg_delta`. Jinak funguje celé. ⭐ Doporučeno nahrát "
            "**1.30.0**. ─── Původně: "
            "cílová verze (23. 10. 2026, funkčně = 1.29.0). Complication "
            "„GB IOB“ a private complication **„GB DATA“** pro ciferník "
            "**GlucoBite Face** (glykémie, trend, IOB, meze, `delta` a řada "
            "grafu; neznámá hodnota = prázdné, ⛔ ne 0). Proti 1.29.0 jen "
            "pojistky: `_data()` uvnitř `try` celého `publish()`, „GB DATA“ "
            "posílá vlastní `_sendData`, `_x10` bez literálu `10.0`. Pozadí "
            "29 638 B (limit 30 500 B). Co přesně: `CHANGELOG-WIDGET.md` "
            "`# [1.29.1]`. Kontrakt v2.4 (+ volitelná pole `delta`, `series`)."
        ),
    },
    "1.29.0": {
        # ⭐ 23. 10. 2026 — W52 (W-CIF): complication „GB DATA" pro ciferník.
        # Nahráno na hodinky majitele 23. 10. (CHANGELOG-WIDGET.md, evidence).
        # 🟡 23. 10. 2026 (W53 / F9 dohled 1.17.3): VERDICT_OK → VERDICT_OLDER_OK
        # při vydání 1.29.1 (⛔ ne známá závada — na hodinkách nic nehrozí).
        # 🟡 23. 10. 2026 večer (W54 / F9 dohled 1.17.4): text doplněn o 1.30.0.
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⚠️ Starší vydání (od 23. 10. 2026 večer je aktuální **1.30.0**). "
            "Funguje: complication „GB IOB“ i „GB DATA“ pro ciferník GlucoBite "
            "Face, pole `delta`; formát „GB DATA“ je stejný ⇒ ciferník 0.1.0 "
            "jede. ⛔ Chybí čas od posledního bolusu (1.30.0: stránka 1/19 "
            "a 14. pole „GB DATA“ ⇒ ciferník 0.2.0 ho neukáže), rozpárování "
            "nemaže `cg_delta` a chybí pojistky complication z 1.29.1 (W53): "
            "`_data()` se volá mimo `try` celého `publish()` (má vlastní "
            "`try`, takže na hodinkách nic nehrozí) a `_x10` počítá s "
            "literálem `10.0`. ⭐ Doporučeno nahrát **1.30.0**. Kontrakt v2.4."
        ),
    },
    "1.28.1": {
        # ⭐ 30. 9. 2026 — B6: náhrada nevydané 1.28.0 (obsah W128 / W50 +
        # zmenšené pozadí; podrobnosti CHANGELOG-WIDGET.md `# [1.28.1]`).
        # 🟡 23. 10. 2026 (W-CIF → F9 dohled 1.17.3): VERDICT_OK →
        # VERDICT_OLDER_OK při vydání 1.29.x (chybí jen „GB DATA" pro
        # ciferník). Text „Nahrajte 1.28.1" u 1.26.0 / 1.27.0 zůstává pravdivý
        # (oprava OOM je v 1.28.1 i novějších) — hlídá test_b6_matice.
        # 🟡 23. 10. 2026 večer (W54 / F9 dohled 1.17.4): text → 1.30.0.
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⚠️ Starší vydání (od 23. 10. 2026 večer je aktuální **1.30.0**): sběr, "
            "odesílání, glance i complication „GB IOB“ fungují. ⛔ Chybí private "
            "complication **„GB DATA“** (1.29.0) ⇒ ciferník **GlucoBite Face** "
            "od widgetu nedostane data, a čas od posledního bolusu (1.30.0). "
            "⭐ Pro ciferník nahrajte **1.30.0**. "
            "─── Původně: nahrazuje nevydanou 1.28.0. Pozadí se po delším "
            "výpadku spojení s telefonem už nezasekne na `Out Of Memory` "
            "(pojistka `bg_stage`, strop fronty podle volné paměti; na 5/19 "
            "řádek `Pady`). Complication „GB IOB“ pro ciferníky (`1,5 14:05`). "
            "Co přesně se proti 1.28.0 změnilo: `CHANGELOG-WIDGET.md` "
            "`# [1.28.1]`. Kontrakt v2.4."
        ),
    },
    "1.28.0": {
        # ⭐ 30. 9. 2026 — W128 (W50): OOM smyčka fronty + complication „GB IOB".
        # 🔴 30. 9. 2026 (B6): VERDICT_OK → VERDICT_KNOWN_ISSUE. Přeloženo 30. 9.
        # 10:16 (EVIDENCE-BUILDU-WIDGET.md), ale pozadí vyšlo 32 333 B ⇒ riziko
        # OOM ⇒ ⛔ nikdy nenahráno na hodinky, nahrazeno 1.28.1.
        # ⭐ Proč řádek zůstává (a ne smazat): verze je v CHANGELOG-WIDGET.md
        # (`# [1.28.0]`) a binárka existuje ⇒ test
        # `test_widget_matrix_has_no_holes_since_the_oldest_known_release` chce
        # řádek; ❔ je vyhrazené jen pro 1.25.0 (dvě binárky pod jedním číslem).
        # ⇒ Kdyby ji někdo přece nahrál, dohled má říct pravdu: ⛔ známá závada.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⛔ **Známá závada — přeloženo 30. 9. 2026, ⛔ nikdy nenasazeno:** "
            "pozadí po překladu vyšlo **32 333 B** ⇒ riziko, že pozadí padá na "
            "`Out Of Memory` a data z hodinek přestanou chodit. Nahrazeno "
            "**1.28.1**. ⭐ Kdyby ji hodinky hlásily: nahrajte 1.28.1. "
            "─── Obsah (převzala 1.28.1): oprava OOM smyčky fronty (pojistka "
            "`bg_stage`, strop fronty 150 a podle volné paměti, 5/19 `Pady`), "
            "complication „GB IOB“ (`1,5 14:05`). Kontrakt v2.4."
        ),
    },
    "1.27.0": {
        # ⭐ 27. 9. 2026 — B2 (W49, audit V4-I + O116 B, NASAZENI-B2.md §2.1).
        # 🔴 30. 9. 2026 (W128): VERDICT_OK → VERDICT_KNOWN_ISSUE — OOM smyčka
        # fronty doložená `CIQ_LOG.YML` z Venu Sq 2 (WIDGET-POZADI-ROZBOR kap. 9).
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⛔ **Známá závada:** po delším výpadku spojení s telefonem může "
            "pozadí trvale padat na `Out Of Memory` (fronta) ⇒ data z hodinek "
            "přestanou chodit (glykémie na glance se obnoví jen při pohledu); "
            "oprava 1.28.1 (1.28.0 nevydána). ⭐ Nahrajte 1.28.1. "
            "─── Původně: statistiky 2/19 a 3/19 po výpadku > 15 min „nejsou "
            "aktualni“, IOB nula na glance jen čerstvá, po 204 „Server nema data "
            "ze senzoru.“ Kontrakt v2.4."
        ),
    },
    "1.26.0": {
        # 🔴 27. 9. 2026 — přepsáno z VERDICT_OK na VERDICT_OLDER_OK při vydání
        # 1.27.0 (NASAZENI-B2.md §2.1).
        # 🔴 30. 9. 2026 (W128): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE — stejná
        # fronta se stropem 500 jako 1.27.0 (OOM smyčka po výpadku BLE).
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⛔ **Známá závada:** po delším výpadku spojení s telefonem může "
            "pozadí trvale padat na `Out Of Memory` (fronta) ⇒ data z hodinek "
            "přestanou chodit; oprava 1.28.1 (1.28.0 nevydána). ⭐ Nahrajte 1.28.1. "
            "⚠️ Po výpadku telefonu ukazuje **staré statistiky jako aktuální** "
            "(v cíli X % za 24 h) a schová i 30 min starou nulu IOB — pošlete "
            "1.27.0. "
            "─── Původně v téhle verzi přibylo: ⭐ Sonda metrik na stránkách **10/19–12/19** umí "
            "**třetí stav** ⚪ `nemeri se` — odliší *„čidlo tuhle veličinu "
            "neměří“* od oranžového `neodeslano` (*„naměřeno, ale nedorazilo“*). "
            "⛔ Do 1.25.0 vypadalo obojí stejně, takže se hledala závada tam, "
            "kde žádná nebyla. ⚠️ Obsahově je to **totéž co druhá 1.25.0** — "
            "vydalo se pod novým číslem, aby šlo poznat, co na hodinkách běží "
            "(viz řádek 1.25.0). (Kontrakt v2.4.)"
        ),
    },
    "1.25.0": {
        # ⛔⛔ ZÁMĚRNĚ ❔, ⛔ NE ✅ ANI ⚠️ — a je to jediný takový řádek v celém
        # tomhle souboru. Důvod není opatrnost, ale FAKT: pod číslem 1.25.0
        # vznikly 9. 9. 2026 DVĚ RŮZNÉ BINÁRKY (evidence buildu:
        # 07:14 fenix847mm 263 kB SHA `79D538A9ABD1` × 11:35 fenix847mm
        # 264 kB SHA `3D6429DE5FB1`). Brána G3a se ptala „existuje záznam
        # v changelogu?", ⛔ ne „je to číslo ještě volné?".
        # ⇒ Když hodinky hlásí 1.25.0, ⛔ NEVÍME, kterou z těch dvou to je.
        # ⭐ A to je přesně definice ❔: ⛔ chybějící údaj nesmí vypadat jako
        # „v pořádku". Poznámka proto musí říct, JAK to poznat na zápěstí.
        "verdict": VERDICT_UNKNOWN,
        "note": (
            "🪤 **Tohle číslo existuje ve dvou různých binárkách** (9. 9. 2026, "
            "SHA-256 `79D538A9ABD1` × `3D6429DE5FB1`) — build se tehdy pustil "
            "dvakrát pod týmž číslem. ⇒ ⛔ Z čísla **nejde poznat, co na "
            "hodinkách běží**. ⭐ Pozná se to na zápěstí, stránka **10/19**: "
            "novější binárka píše u SpO2 šedě `nemeri se`, starší oranžově "
            "`neodeslano`. ⭐ **Řešení je jediné a snadné: nahrát 1.26.0** "
            "(obsahově táž, jen s poctivým číslem) a nejasnost zmizí. "
            "⚠️ Funkčně jsou obě v pořádku — ⛔ tohle ❔ je o identitě, "
            "⛔ ne o závadě."
            " ⚠️ **Navíc (W128, 30. 9. 2026):** po delším výpadku spojení s "
            "telefonem může pozadí trvale padat na `Out Of Memory` (fronta, strop "
            "500) ⇒ data z hodinek přestanou chodit; oprava 1.28.1 (1.28.0 nevydána)."
        ),
    },
    "1.24.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⭐ Sběr i odesílání jedou. **Rezerva pozadí 1,4 kB → ~8,4 kB** "
            "(kód jen pro otevřený widget se odstěhoval mimo kritické rozsahy) "
            "⇒ ⛔ konec `Out Of Memory`. ⚠️ Chybí tři opravy z 1.25.0: ořez při "
            "čtení historie je pořád **nenávratná ztráta** (co zbude pod "
            "`MAX_PER_METRIC`, kurzor přeskočí a ⛔ už se to nepřečte), chyba "
            "`-101` se hlásí jako „moc velká dávka“ a **aktivity neukrajují ze "
            "společného rozpočtu**. ⛔ Nemá ⚪ `nemeri se` — mlčící čidlo "
            "vypadá jako neodeslaná data. (Kontrakt v2.4.)"
            " ⚠️ **Navíc (W128, 30. 9. 2026):** po delším výpadku spojení s "
            "telefonem může pozadí trvale padat na `Out Of Memory` (fronta, strop "
            "500) ⇒ data z hodinek přestanou chodit; oprava 1.28.1 (1.28.0 nevydána)."
        ),
    },
    "1.23.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⭐ Čtecí a formátovací půlka `GlucoBiteCurrent` se odstěhovala "
            "z background scope ⇒ pozadí přestalo padat. ⚠️ Ale rezerva je "
            "**~1,4 kB pod stropem 32 kB** — ⛔ jakákoli budoucí drobnost "
            "v pozadí ji vyčerpá a `Out Of Memory` se vrátí. ⚠️ Plus všechno, "
            "co chybí 1.24.0 (ořez = ztráta, `-101`, aktivity mimo rozpočet, "
            "⛔ bez ⚪ `nemeri se`). (Kontrakt v2.4.)"
            " ⚠️ **Navíc (W128, 30. 9. 2026):** po delším výpadku spojení s "
            "telefonem může pozadí trvale padat na `Out Of Memory` (fronta, strop "
            "500) ⇒ data z hodinek přestanou chodit; oprava 1.28.1 (1.28.0 nevydána)."
        ),
    },
    "1.22.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⭐⭐ Verze, která **našla skutečnou příčinu** `Out Of Memory`: "
            "iterátor historie se otevíral **bez `:period`** a nabíral "
            "dostupnou historii (dny vzorků) do 32 kB pozadí. 🪤 Rozdíl, který "
            "widget v1 zabil: `:period` jako **Number = POČET vzorků**, jako "
            "`Time.Duration` = **časové okno**. ⚠️ Rezerva pozadí je ale pořád "
            "na hraně (spraví ji až 1.23.0/1.24.0) a chybí opravy z 1.25.0. "
            "⛔ Bez ⚪ `nemeri se`. (Kontrakt v2.4.)"
            " ⚠️ **Navíc (W128, 30. 9. 2026):** po delším výpadku spojení s "
            "telefonem může pozadí trvale padat na `Out Of Memory` (fronta, strop "
            "500) ⇒ data z hodinek přestanou chodit; oprava 1.28.1 (1.28.0 nevydána)."
        ),
    },
    "1.21.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # pozadí padá na Out Of Memory ⇒ sběr a odesílání stojí.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⛔⛔ **Pozadí padá na `Out Of Memory`** — doloženo `CIQ_LOG.YML` "
            "po nasazení. ⇒ ⛔ **Data se přestanou sbírat a posílat**, a na "
            "hodinkách to nemá jak poznat: stránka 5/19 tvrdí, že služba běží. "
            "⭐ Tahle verze jen ubrala 148 řádků diagnostiky (⚠️ většinou "
            "komentářů) ⇒ footprint zhruba jako 1.19.0 — ⛔ a ta padala taky. "
            "⭐⭐ **Nahrajte 1.26.0**; příčinu opravila až 1.22.0. (Kontrakt v2.4.)"
        ),
    },
    "1.20.2": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # pozadí padá na Out Of Memory ⇒ sběr a odesílání stojí.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⭐⭐ Opravila past, kvůli které **sběr dat stál za párovací "
            "bránou** — stačilo, aby uvízl jeden z pěti párovacích příznaků, "
            "a `collect()` se od té chvíle ⛔ nezavolal už nikdy, ⛔ beze stopy. "
            "⛔⛔ Ale pozadí pořád padá na `Out Of Memory` (příčina až 1.22.0) "
            "⇒ ⛔ data se ztrácejí. ⭐⭐ **Nahrajte 1.26.0.** (Kontrakt v2.4.)"
        ),
    },
    "1.20.1": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # pozadí padá na Out Of Memory ⇒ sběr a odesílání stojí.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⚠️ Jen **diagnostika o diagnostice** — 5/19 umí odlišit „sběr "
            "proběhl a nic nenašel“ od „sběr vůbec neproběhl“ a je vidět, "
            "**odkud** widget čte. ⛔⛔ Vlastní závady zůstávají obě: sběr stojí "
            "za párovací bránou (oprava 1.20.2) a pozadí padá na `Out Of "
            "Memory` (oprava 1.22.0) ⇒ ⛔ **data nechodí**. ⭐⭐ **Nahrajte "
            "1.26.0.** (Kontrakt v2.4.)"
        ),
    },
    "1.20.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # pozadí padá na Out Of Memory ⇒ sběr a odesílání stojí.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⭐ Znemožňuje **kurzor z budoucnosti** (jedno razítko dopředu "
            "umělo zastavit sběr navždy) a jde napravit bez odpárování. "
            "⛔⛔ Ale sběr stejně stojí za párovací bránou (oprava 1.20.2) "
            "a pozadí padá na `Out Of Memory` (oprava 1.22.0) ⇒ ⛔ **data "
            "nechodí a 4/19 přitom může tvrdit „čekám na spojení“, i když "
            "server odpovídá 200 OK**. ⭐⭐ **Nahrajte 1.26.0.** (Kontrakt v2.4.)"
        ),
    },
    "1.19.0": {
        # 🔴 UX01 (26. 9. 2026): VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE —
        # pozadí padá na Out Of Memory ⇒ sběr a odesílání stojí.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⛔⛔ **Pozadí padá na `Out Of Memory`** (příčina — iterátor bez "
            "`:period` — se našla až v 1.22.0) ⇒ ⛔ **sběr a odesílání se "
            "zastaví** a na hodinkách to nemá jak poznat. "
            "⭐ Oproti 1.18.0: **ventil proti zaseknutému "
            "uploadu** — do 1.18.0 uměl blok aktivit zablokovat celou dávku "
            "⛔ bez možnosti zotavení a po 2–3 hodinách se začaly ⛔ nenávratně "
            "ztrácet vzorky. ⭐ A hodinky konečně **čtou `rejected`** "
            "z odpovědi: do 1.18.0 mazaly z fronty i to, co server nepřijal, "
            "a přitom tvrdily „nic se neztratilo“. (Kontrakt v2.4.)"
        ),
    },
    "1.18.0": {
        # 🔴 V5-D (V3-18, O97 → „zbytek dle doporučení", 26. 9. 2026):
        # VERDICT_OLDER_OK → VERDICT_KNOWN_ISSUE — tichá ztráta vzorků.
        "verdict": VERDICT_KNOWN_ISSUE,
        "note": (
            "⛔ **Známá závada:** velký blok aktivit umí zablokovat celou "
            "dávku a po 2–3 h se začnou ⛔ tiše a nenávratně ztrácet vzorky "
            "(ventil až od 1.19.0). ⭐⭐ **Nahrajte 1.26.0.** Původní poznámka: "
            "⭐ IOB na **glance kartě** se kreslí (do 1.17.0 ho kód zahazoval). "
            "⚠️ Ale: velký blok aktivit umí zablokovat celou dávku ⛔ **bez "
            "možnosti zotavení** — `shrink()` na aktivity nedosáhne, takže "
            "příští cyklus narazí na totéž a po **2–3 hodinách** se začnou "
            "⛔ nenávratně ztrácet vzorky. ⚠️ A odmítnuté vzorky ze serveru "
            "(`rejected`) hodinky ⛔ nečtou — mažou z fronty i to, co server "
            "nepřijal, a přitom tvrdí „nic se neztratilo“. (Kontrakt v2.4.)"
        ),
    },
    "1.17.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⭐ Hlásí se serveru, IOB na displeji umí zastarat (nad 60 min se "
            "číslo ⛔ neukáže vůbec) a odmítnutý token už neposílá dávku 288× "
            "denně. ⚠️ Ale na **glance kartě** IOB ⛔ nevidíte vůbec — kód ho "
            "spočítá a pak zahodí, protože se nevejde do napevno zvoleného "
            "fontu. ⭐ Na stránce 1/19 v otevřeném widgetu je normálně. "
            "(Kontrakt v2.4.)"
            " ⚠️ **Navíc (W128, 30. 9. 2026):** po delším výpadku spojení s "
            "telefonem může pozadí trvale padat na `Out Of Memory` (fronta, strop "
            "500) ⇒ data z hodinek přestanou chodit; oprava 1.28.1 (1.28.0 nevydána)."
        ),
    },
    "1.16.0": {
        "verdict": VERDICT_OLDER_OK,
        "note": (
            "⭐ Sběr dat i odesílání fungují normálně. ⚠️ Ale: **IOB se kreslí "
            "bez stáří** — stará nula se čte jako „nemáš v sobě inzulín“; "
            "chybějící stáří měření se tváří jako čerstvé (zeleně, se šipkou); "
            "legenda na stránkách 10–12/19 je uříznutá; a po odmítnutí tokenu "
            "se dávka zkouší každých 5 minut. ⛔ Verzi nehlásí — na `/patients` "
            "u ní bude ❔."
            " ⚠️ **Navíc (W128, 30. 9. 2026):** po delším výpadku spojení s "
            "telefonem může pozadí trvale padat na `Out Of Memory` (fronta, strop "
            "500) ⇒ data z hodinek přestanou chodit; oprava 1.28.1 (1.28.0 nevydána)."
        ),
    },
}


# ═══════════════════════════════════════════════════════════════════════════
# 4) VYHODNOCENÍ — čisté funkce, ⛔ nikdy nevyhazují
# ═══════════════════════════════════════════════════════════════════════════

#: ``1.0.1+2``, ``1.0.1+2-dev``, ``1.0.1`` → ``1.0.1``
_SEMVER_CORE = re.compile(r"^(\d{1,4}(?:\.\d{1,4}){0,2})(?:[+\-].*)?$")


def semver_core(raw: Any) -> Optional[str]:
    """Jádro semveru bez ``+build`` a ``-suffix``; ``None``, když to nedává smysl.

    ⛔ Nikdy nevyhazuje — na téhle funkci visí vykreslení stránky, ne
    rozhodnutí. Neznámý tvar se má **přiznat**, ne shodit render.
    """
    try:
        if not isinstance(raw, str):
            return None
        match = _SEMVER_CORE.match(raw.strip())
        return match.group(1) if match else None
    except Exception:  # pragma: no cover — viz výše
        return None


def _verdict(kind: str, verdict: str, note: str, *, reported: Optional[str]) -> dict:
    icon, label, css = _VERDICT_STYLE[verdict]
    return {
        "kind": kind,
        "verdict": verdict,
        "icon": icon,
        "label": label,
        "css": css,
        "note": note,
        # Co přesně dorazilo. ``None`` = nedorazilo nic; šablona z toho ⛔ nesmí
        # udělat „—“, protože pomlčka se čte jako změřená nepřítomnost.
        "reported": reported,
    }


def app_version_verdict(raw: Any) -> dict:
    """Verze APK (``1.0.1+2``) → verdikt kompatibility ve **třech** stavech.

    ⛔ Nikdy nevrací ✅ nad údajem, který nemáme. Pořadí větví je schválně
    takové, aby „nevíme" bylo **výchozí** a ✅ výjimka, kterou je nutné doložit.
    """
    reported = raw if isinstance(raw, str) and raw.strip() else None
    if reported is None:
        return _verdict(
            "app", VERDICT_UNKNOWN,
            "Telefon zatím serveru neposlal ani jedno hlášení, takže o verzi "
            "appky nevíme nic. ⛔ Není to „stará verze“ ani „v pořádku“ — "
            "starší APK, nová instalace, zabitá služba i telefon bez sítě "
            "vypadají odsud stejně.",
            reported=None,
        )

    core = semver_core(reported)
    if core is None:
        return _verdict(
            "app", VERDICT_UNKNOWN,
            "Telefon poslal něco, co nevypadá jako číslo verze. Nic z toho "
            "nevyvozujeme — ⛔ nečitelné číslo není důvod tvrdit ani „v "
            "pořádku“, ani „problém“.",
            reported=reported,
        )

    entry = APP_COMPATIBILITY.get(core)
    if entry is None:
        return _verdict(
            "app", VERDICT_UNKNOWN,
            f"Matice kompatibility verzi {core} nezná. ⭐ Nejspíš vyšlo nové "
            "APK a chybí k němu řádek — doplňte ho do "
            "`admin-dashboard/app/versions.py` (APP_COMPATIBILITY) a do "
            "`docs/prirucka/40-VERZE-A-KOMPATIBILITA.md`, kap. 3.2. "
            "⛔ Dokud tam není, dohled netvrdí nic.",
            reported=reported,
        )
    return _verdict("app", entry["verdict"], entry["note"], reported=reported)


# ═══════════════════════════════════════════════════════════════════════════
# 4b) „POTŘEBUJE NOVOU APK?" — ⭐ srovnání s nejnovějším VYDANÝM APK (2026-09-24)
# ═══════════════════════════════════════════════════════════════════════════
#
# 🗣️ Majitel 24. 9. 2026: *„tady by se mi líbilo spíš HA upozornění, že
# NĚKDO z pacientů používá starší APK než je nové — i s informací, zda je APK
# kompletně kompatibilní, nebo to chce poslat novou verzi danému uživateli,
# protože distribuce je teď jedině takhle."*
#
# Matice výš (:data:`APP_COMPATIBILITY`) odpovídá na otázku *„funguje mu to?"*.
# Tenhle blok odpovídá na jinou: *„má to nejnovější, co existuje — a když ne,
# musím mu něco POSLAT?"*. ⛔ Nesmí se to slít do jednoho verdiktu: verze
# může být starší a přitom úplně v pořádku (⚠️), a to ⛔ není důvod někoho
# budit.
#
# ⭐ ČTYŘI STAVY, ⛔ NE TŘI (a ❔ ⛔ nikdy zelené):
#     ✅ má aktuální          — jádro verze ≥ nejnovější vydané APK
#     ⚠️ starší, ale stačí    — starší, matice říká VERDICT_OK ⇒ jen údaj
#                               na obrazovce, ⛔ žádný poplach
#     🔴 starší, potřebuje    — starší, matice říká VERDICT_OLDER_OK („něco
#        novou                  nepojede") nebo VERDICT_KNOWN_ISSUE (UX01,
#                               26. 9. 2026) ⇒ ⭐ poplach do HA, jednou
#     ❔ nevíme               — verzi neposlal / nečitelná / matice ji nezná /
#                               ⛔ backend neřekl, co je nejnovější
#
# 🪤 ODKUD SE BERE „NEJNOVĚJŠÍ": z ``/system`` → ``data.backend.latest_app_version``
# (backend ≥ 1.28.x; ``build_info.LATEST_APP_VERSION``, ``.env`` přebije).
# ⛔ ZÁMĚRNĚ NE z :data:`CURRENT_APP_VERSION` tohohle souboru: je to STEJNÉ
# číslo, jaké server říká telefonu v ``/api/v1/version-info`` — takže dohled
# a appka nemůžou tvrdit každý něco jiného. Když backend číslo neposlal
# (starší build, nenasazeno), je to ❔ — ⛔ ne „má aktuální".

VERDICT_CURRENT = "current"
VERDICT_OLDER_FINE = "older_fine"
VERDICT_NEEDS_UPDATE = "needs_update"

#: verdikt „potřebuje novou APK?" → (ikona, popisek, CSS třída ``flag-*``).
#: ⛔ Zase ``patient-flag``, ⛔ ne ``status-badge`` — viz docstring modulu.
_UPDATE_STYLE = {
    VERDICT_CURRENT: ("✅", "má aktuální", "flag-ok"),
    VERDICT_OLDER_FINE: ("⚠️", "starší, ale stačí", "flag-warn"),
    VERDICT_NEEDS_UPDATE: ("🔴", "starší, potřebuje novou", "flag-outdated"),
    VERDICT_UNKNOWN: ("❔", "nevíme", "flag-unknown"),
}


def _semver_tuple(core: str) -> tuple[int, ...]:
    """``1.12.0`` → ``(1, 12, 0)`` (doplněno na tři čísla). Jen nad ``semver_core``."""
    parts = [int(p) for p in core.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _update_verdict(verdict: str, note: str, *, reported: Optional[str], latest: Optional[str]) -> dict:
    icon, label, css = _UPDATE_STYLE[verdict]
    return {
        "kind": "app_update",
        "verdict": verdict,
        "icon": icon,
        "label": label,
        "css": css,
        "note": note,
        "reported": reported,
        "latest": latest,
        # ⭐ Jediný stav, který smí vyhlásit poplach. Volající (alerting) se
        # ptá na TOHLE, ⛔ ne na ikonu — aby se rozhodnutí nedalo rozjet.
        "needs_update": verdict == VERDICT_NEEDS_UPDATE,
    }


def app_update_verdict(raw: Any, latest_raw: Any) -> dict:
    """Verze APK pacienta × nejnovější vydané APK → ✅ / ⚠️ / 🔴 / ❔.

    ``raw`` = ``p.app.version`` (``1.12.0+20``), ``latest_raw`` =
    ``system.data.backend.latest_app_version`` (``1.14.0``).

    ⛔ Nikdy nevyhazuje — visí na tom render ``/patients`` i cyklus hlídače.
    ⛔ Nikdy nevrací ✅ nad údajem, který nemáme: pořadí větví je schválně
    takové, aby ❔ bylo výchozí a ✅ se muselo doložit z OBOU čísel.
    """
    reported = raw if isinstance(raw, str) and raw.strip() else None
    latest_core = semver_core(latest_raw)
    latest_str = latest_raw.strip() if isinstance(latest_raw, str) and latest_raw.strip() else None

    if latest_core is None:
        return _update_verdict(
            VERDICT_UNKNOWN,
            "Backend neposlal, jaké APK je nejnovější (pole "
            "`system.backend.latest_app_version`, backend 1.28.x+). Bez toho "
            "nejde říct ani „má aktuální“, ani „potřebuje novou“ — ⛔ nevědomost "
            "není v pořádku. ⭐ Ověřte, že je nasazený aktuální backend.",
            reported=reported, latest=latest_str,
        )
    if reported is None:
        return _update_verdict(
            VERDICT_UNKNOWN,
            "Telefon zatím verzi appky neposlal, takže nevíme, co má "
            "nainstalované. ⛔ Není to „stará verze“ ani „v pořádku“.",
            reported=None, latest=latest_core,
        )
    core = semver_core(reported)
    if core is None:
        return _update_verdict(
            VERDICT_UNKNOWN,
            "Telefon poslal něco, co nevypadá jako číslo verze — nic z toho "
            "nevyvozujeme.",
            reported=reported, latest=latest_core,
        )
    try:
        is_older = _semver_tuple(core) < _semver_tuple(latest_core)
    except ValueError:  # pragma: no cover — semver_core už tvar ohlídal
        is_older = False
    if not is_older:
        return _update_verdict(
            VERDICT_CURRENT,
            f"Má {core}, nejnovější vydané APK je {latest_core}. Není co posílat.",
            reported=reported, latest=latest_core,
        )

    entry = APP_COMPATIBILITY.get(core)
    if entry is None:
        return _update_verdict(
            VERDICT_UNKNOWN,
            f"Má {core} (nejnovější je {latest_core}), ale matice kompatibility "
            f"verzi {core} nezná — nevíme, jestli mu něco chybí. ⭐ Doplňte "
            "řádek do `admin-dashboard/app/versions.py` (APP_COMPATIBILITY). "
            "⛔ Dokud tam není, dohled netvrdí ani „stačí“, ani „potřebuje novou“.",
            reported=reported, latest=latest_core,
        )
    if entry["verdict"] == VERDICT_OK:
        return _update_verdict(
            VERDICT_OLDER_FINE,
            f"Má {core}, nejnovější je {latest_core} — ale {core} je podle matice "
            "plně kompatibilní, nic mu nechybí. ⭐ Novou verzi mu pošlete, až "
            "bude příležitost; ⛔ nespěchá to a poplach na to nechodí.",
            reported=reported, latest=latest_core,
        )
    return _update_verdict(
        VERDICT_NEEDS_UPDATE,
        f"Má {core}, nejnovější je {latest_core} — a {core} podle matice "
        "funguje jen s omezeními (viz kompatibilita vedle). ⭐ Distribuce je "
        "ruční: pošlete mu nové APK.",
        reported=reported, latest=latest_core,
    )


def latest_app_version_from_system(system_envelope: Any) -> Optional[str]:
    """Z obálky ``/system`` vytáhni ``data.backend.latest_app_version``.

    ``None`` = backend to neposlal / obálka nečitelná ⇒ volající musí
    skončit u ❔. ⛔ Nikdy nevyhazuje.

    🪤🪤 B7 (30. 9. 2026) — TADY BYLA PŘÍČINA „📦 Nejnovější vydané APK —
    nedorazilo nic ❔ nevíme" na ``/patients`` u obou pacientů (backend
    1.34.0 pole posílal). Funkce zahazovala celé číslo, když obálka
    ``/system`` měla ``state`` ``stale`` / ``unknown``. ⛔ Jenže ``state``
    obálky ``/system`` ⛔ NENÍ čerstvost údaje — je to **nejhorší stav
    platformy** (``get_system``: DB, migrace, úlohy, úložiště a ⭐ tok dat
    ze zdrojů). Stačí, aby jeden zdroj (Oura, Garmin, Libre…) byl za prahem,
    a obálka je ``stale`` — přitom ``latest_app_version`` je konstanta
    nasazeného backendu (``build_info.LATEST_APP_VERSION``) a platí dál.
    (Stránka ``/system`` čte ``data.backend.version`` přímo, proto tam
    verze svítila a tady ne.) Postiženy byly OBĚ cesty: řádek na
    ``/patients`` i poplach „starší APK" do HA (``alerting``).
    ⇒ Rozhoduje jen to, jestli obálka **dorazila** (``error_code`` =
    výpadek / odmítnutí / neplatná odpověď ⇒ ``data`` stejně ``None``)
    a jestli v ní pole je. ❔ zůstává ❔: chybějící / prázdné pole ⇒ ``None``.
    """
    try:
        if not isinstance(system_envelope, dict):
            return None
        if system_envelope.get("error_code"):
            return None
        data = system_envelope.get("data")
        backend = data.get("backend") if isinstance(data, dict) else None
        latest = backend.get("latest_app_version") if isinstance(backend, dict) else None
        return latest if isinstance(latest, str) and latest.strip() else None
    except Exception:  # pragma: no cover — nepřátelská obálka
        return None


def app_update_url_set_from_system(system_envelope: Any) -> Optional[bool]:
    """``data.backend.app_update_url_set`` → ``True``/``False``; ``None`` = nevíme."""
    try:
        if not isinstance(system_envelope, dict):
            return None
        data = system_envelope.get("data")
        backend = data.get("backend") if isinstance(data, dict) else None
        flag = backend.get("app_update_url_set") if isinstance(backend, dict) else None
        return flag if isinstance(flag, bool) else None
    except Exception:  # pragma: no cover
        return None


def backend_version_verdict(raw: Any) -> dict:
    """Verze backendu z ``/system`` → verdikt. Chybějící pole = ❔, ⛔ ne ✅.

    ⭐ Vedlejší, ale možná nejužitečnější vlastnost: ❔ tady zároveň odpovídá na
    otázku *„proběhl vůbec ten deploy?"*. Backend starší než 1.8.0 svoji verzi
    neposílá — takže „nevíme“ je i **měřitelný příznak nenasazeného buildu**.
    """
    reported = raw if isinstance(raw, str) and raw.strip() else None
    if reported is None:
        return _verdict(
            "backend", VERDICT_UNKNOWN,
            "Backend svoji verzi neposlal. Buď na serveru běží build starší "
            f"než {BACKEND_VERSION_EXPECTED} (ty verzi hlásit neumějí), nebo "
            "se poslední deploy neprovedl. ⭐ Ověříte to na serveru: "
            "`curl -s -H \"X-API-Key: $STATUS_API_KEY\" "
            "http://127.0.0.1:8765/api/health/ops` → pole `backend_version`.",
            reported=None,
        )

    core = semver_core(reported)
    entry = BACKEND_COMPATIBILITY.get(core) if core else None
    if entry is None:
        return _verdict(
            "backend", VERDICT_UNKNOWN,
            f"Matice kompatibility verzi backendu {reported} nezná. ⭐ Nejspíš "
            "se nasadil novější backend a chybí k němu řádek — doplňte ho do "
            "`admin-dashboard/app/versions.py` (BACKEND_COMPATIBILITY). "
            "⛔ Dohled radši nic netvrdí, než aby tvrdil ✅ nad neznámem.",
            reported=reported,
        )
    return _verdict("backend", entry["verdict"], entry["note"], reported=reported)


def widget_version_verdict(raw: object = None, seen_at: object = None) -> dict:
    """⌚ Verdikt nad verzí widgetu, kterou nahlásily hodinky.

    ``raw`` = ``p.app.widget_version``, ``seen_at`` = ISO řetězec
    ``p.app.widget_version_at`` (obojí z per-pacientského řezu; ⛔ nic z toho
    není zdravotní údaj).

    ⭐ TŘI STAVY, ⛔ ŽÁDNÁ FALEŠNÁ ZELENÁ:

    * ❔ **nevíme** — hodinky se neozvaly, nebo mají widget < 1.17.0
      (ty verzi neposílaly vůbec), nebo je poslední hlášení starší než
      :data:`WIDGET_VERSION_STALE_AFTER_HOURS`.
    * ⚠️ **starší vydání — viz omezení** / ⛔ **známá závada** (UX01,
      26. 9. 2026) / ❔ neznámá verze — podle :data:`WIDGET_COMPATIBILITY`.
    * ✅ jen pro verzi, která je v matici jako ``VERDICT_OK``.

    🪤 **Nejdůležitější řádek téhle funkce je ten o stáří.** Bez něj by
    „1.17.0" znamenalo totéž, ať se hodinky ozvaly před pěti minutami nebo
    v červnu — a to je přesně ta chyba, kterou widget 1.17.0 opravoval sám
    u sebe (IOB kreslené bez stáří). ⛔ Nesmíme ji zopakovat o patro výš.

    ⛔ **Nikdy nevyhazuje.** Verze widgetu je inventář; ⛔ nesmí shodit
    stránku, na které se hlídají alarmy.
    """
    if not WIDGET_REPORTS_VERSION:
        return _verdict("widget", VERDICT_UNKNOWN, WIDGET_UNKNOWN_NOTE, reported=None)

    core = semver_core(raw)
    if not core:
        return _verdict("widget", VERDICT_UNKNOWN, WIDGET_UNKNOWN_NOTE, reported=None)

    age_h = _hours_since(seen_at)
    if age_h is not None and age_h > WIDGET_VERSION_STALE_AFTER_HOURS:
        return _verdict(
            "widget", VERDICT_UNKNOWN,
            f"Poslední hlášení je staré **{age_h:.0f} h** — hodinky se ozývají "
            "à 5 minut, takže tohle už není tvrzení o tom, co na nich běží "
            "TEĎ, ale o tom, co na nich běželo naposledy. ⭐ Nejspíš je "
            "nemá na ruce, nebo se rozpárovaly. ⛔ Ověřte na zápěstí (16/19).",
            reported=raw if isinstance(raw, str) else None,
        )

    entry = WIDGET_COMPATIBILITY.get(core)
    if entry is None:
        return _verdict(
            "widget", VERDICT_UNKNOWN,
            f"Matice kompatibility verzi widgetu {core} nezná. ⭐ Nejspíš se "
            "nahrál novější widget a chybí k němu řádek — doplňte ho do "
            "`admin-dashboard/app/versions.py` (WIDGET_COMPATIBILITY) a do "
            "`docs/prirucka/40-VERZE-A-KOMPATIBILITA.md`. "
            "⛔ Dohled radši nic netvrdí, než aby tvrdil ✅ nad neznámem.",
            reported=raw if isinstance(raw, str) else None,
        )
    return _verdict(
        "widget", entry["verdict"], entry["note"],
        reported=raw if isinstance(raw, str) else None,
    )


def _hours_since(seen_at: object) -> Optional[float]:
    """ISO řetězec → stáří v hodinách. ⛔ Nikdy nevyhazuje; ⭐ nečitelné = ``None``.

    ⚠️ ``None`` tady znamená **„nevíme, jak je to staré"**, ⛔ ne „je to
    čerstvé". Volající to musí umět rozlišit — proto se ``None`` nikdy
    neporovnává s prahem.
    """
    if not isinstance(seen_at, str) or not seen_at.strip():
        return None
    try:
        stamp = datetime.fromisoformat(seen_at.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - stamp).total_seconds() / 3600.0


def dashboard_version_verdict() -> dict:
    """🔍 Dohled o sobě. ⭐ Tohle je jediná verze, kterou dohled ví **jistě** —
    je to konstanta zakompilovaná v procesu, který právě renderuje stránku.
    ⛔ Nemá cenu ji porovnávat s ničím: kdyby se lišila, nebyl by to tenhle kód.
    """
    return _verdict(
        "dashboard", VERDICT_OK,
        "Konstanta zakompilovaná v běžícím dohledu "
        "(`admin-dashboard/app/versions.py`). Hlídá ji test proti "
        "`docs/changelog/CHANGELOG-DASHBOARD.md`, takže se nemůže tiše rozejít.",
        reported=DASHBOARD_VERSION,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 5) VYKRESLENÍ POZNÁMEK — ⭐ escapuj VŠECHNO, teprve pak zvýrazni
# ═══════════════════════════════════════════════════════════════════════════
#
# 🪤 CHYBA, KTEROU TENHLE BLOK OPRAVUJE (10. 9. 2026, doloženo snímkem
#    z provozu): poznámky výš jsou psané markdownem (``**tučně**``,
#    ``` `kód` ```), ale šablona je vykreslovala jako **holý text** ⇒ na
#    ``/patients`` v sekci „🔢 Co má nainstalované" se doslova vypisovalo
#    ``⭐⭐ **Pacient si sám řekne, která zařízení používá** — …``.
#    ⇒ Zvýraznění, které mělo pomoct rychle najít podstatné, naopak větu
#    zaneřádilo hvězdičkami. ⛔ A „nikdo je nerenderuje" je ten nejhorší
#    ze tří možných stavů: text tvrdí, že je formátovaný, a není.
#
# ⛔ PROČ NE ``|safe``. Dohled nikde nevkládá HTML z dat (``textContent``
#    v ``dashboard.js``, k-anonymita, jen LAN) a ⛔ tohle nesmí být první
#    výjimka. Dnes si poznámky píšeme sami — ale ``|safe`` je souhlas
#    napořád a nikdo ho v šabloně nepřečte jako riziko. ⇒ Místo důvěry
#    v autora tu je **konstrukce, která nemá jak pustit HTML ven**:
#
#    1. ⭐ ``escape()`` na CELÝ vstup jako PRVNÍ krok. Od té chvíle
#       v řetězci ⛔ neexistuje žádné ``<``, ``>``, ``&``, ``"`` ani ``'``
#       — jen jejich entity. Cokoli, co by mohlo být značka, už značka
#       není.
#    2. ⭐ Teprve nad tím **inertním** textem se nahradí právě dva vzory
#       (``**x**`` → ``<strong>``, `` `x` `` → ``<code>``). Ty jediné
#       tagy vzniknou tady, z literálů v tomhle souboru — ⛔ nikdy ze
#       vstupu. Vstup může přispět jen obsahem *mezi* nimi, a ten je
#       z kroku 1 už escapovaný.
#
#    ⇒ Auditovatelné na deset řádků: bezpečnost neplyne z toho, *co* text
#    obsahuje, ale z **pořadí kroků**. Test to tvrdí nad ``<script>``,
#    ``<img onerror=…>`` i uvozovkou.
#
# ⚠️ ``**`` bez páru zůstane doslova — a to je ⭐ záměr: chyba v poznámce má
#    být vidět (a shodí ji test ``test_poznamky_verzi_2026_09_10.py``),
#    ⛔ ne se tiše spolknout.

#: ⚠️ ``DOTALL`` schválně: poznámky jsou v ``versions.py`` skládané po
#: řádcích a zvýrazněná fráze klidně přeteče na další řádek.
_NOTE_BOLD = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
#: ⛔ ``[^`]+`` (⛔ ne ``.+?``) — vnitřek kódu ⛔ nesmí přeskočit backtick.
_NOTE_CODE = re.compile(r"`([^`]+)`")


def _note_str(note: Any) -> str:
    """Cokoli → ``str``. ⛔ Nikdy nevyhazuje — visí na tom render stránky."""
    if isinstance(note, str):
        return note
    if note is None:
        return ""
    try:
        return str(note)
    except Exception:  # pragma: no cover — hostile ``__str__``
        return ""


def note_html(note: Any) -> Markup:
    """Poznámka z matice → **bezpečné** HTML se dvěma značkami.

    ⭐ Pořadí kroků je celá bezpečnostní úvaha (viz blok výš): nejdřív
    ``escape`` nad vším, teprve pak zvýraznění. ⛔ Obráceně by to byla díra.

    ⛔ Nikdy nevyhazuje: kosmetika poznámky ⛔ nesmí být důvod, proč se
    nezobrazí stránka Pacienti.
    """
    try:
        safe = str(escape(_note_str(note)))
        # ⚠️ Kód PRVNÍ: ``**`x`**`` má vyjít jako <strong><code>, ⛔ ne naopak.
        safe = _NOTE_CODE.sub(r'<code class="note-code">\1</code>', safe)
        safe = _NOTE_BOLD.sub(r"<strong>\1</strong>", safe)
        return Markup(safe)
    except Exception:  # pragma: no cover — viz výše
        return Markup(escape(_note_str(note)))


def note_plain(note: Any) -> str:
    """Táž poznámka **bez značek** — pro ``title=`` a jiné atributy.

    🪤 V atributu se HTML ⛔ nevykreslí, vypsalo by se doslova ⇒ tam ⛔ nesmí
    jít ``note_html``. A holá ``note`` by tam zase ukázala ``**`` — přesně
    to, co tenhle balík odstraňuje. ⇒ Značky se **zahodí**, text zůstane.

    ⭐ Vrací obyčejný ``str``: escapování v atributu si udělá Jinja sama
    (``autoescape``), ⛔ nic tu není označené jako bezpečné.
    """
    try:
        text = _NOTE_CODE.sub(r"\1", _note_str(note))
        return _NOTE_BOLD.sub(r"\1", text)
    except Exception:  # pragma: no cover — viz výše
        return _note_str(note)


def version_context() -> dict:
    """Kontext pro šablony ``/system`` a ``/patients``. ⛔ Bez pacientských dat."""
    return {
        "dashboard_version": DASHBOARD_VERSION,
        "dashboard": dashboard_version_verdict(),
        "backend_version_expected": BACKEND_VERSION_EXPECTED,
        "current_app_version": CURRENT_APP_VERSION,
        "current_widget_version": CURRENT_WIDGET_VERSION,
        # ⚠️ `/system` ⛔ NEMÁ pacientská data, takže o verzi widgetu ⛔ nemůže
        # tvrdit nic — ani „hodinky se neozvaly". ⭐ Řekne, KDE se to zjistí.
        # ⛔ Nevolá se tu `widget_version_verdict()`: ta je pro `/patients`,
        # kde je co vyhodnocovat.
        "widget": _verdict("widget", VERDICT_UNKNOWN, WIDGET_SYSTEM_NOTE, reported=None),
    }


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
