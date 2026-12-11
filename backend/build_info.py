"""⭐ JEDINÝ ZDROJ PRAVDY o verzi backendu.

Do 2. 9. 2026 backend **žádné číslo verze neměl**. Jediné, co existovalo, byl
``FastAPI(version="1.0.0")`` v ``main.py`` — mrtvá metadata pro Swagger, která
se od prvního dne nikdy nezvedla (viz ``docs/prirucka/40-VERZE-A-KOMPATIBILITA.md``,
kapitola 1.3). Na otázku „jakou verzi má server?" se dalo odpovědět jen přes
SSH (``git log``) nebo nepřímo přes Alembic head — a ⚠️ **head není verze kódu**:
většina deployů žádnou migraci nenese, takže „head sedí" ⛔ neznamená „server má
nový kód".

JAK SE TO UDRŽUJE (⭐ a proč zrovna takhle)
------------------------------------------
Mobil má stejný problém vyřešený konstantou ``AppBuildInfo`` + testem proti
``pubspec.yaml``. Backend nemá ``pubspec.yaml``, ale má **changelog**, a ten se
při vydání píše tak jako tak. Zdroj pravdy je tedy dvojice:

    1. ⭐ **TATO konstanta** — to, co o sobě říká běžící proces;
    2. ``docs/changelog/CHANGELOG-BACKEND.md`` — nejvyšší nadpis ``## [x.y.z]``.

🔒 Že se ty dvě věci nerozejdou, hlídá test
``backend/tests/test_backend_version_2026_09_02.py``. ⇒ Zapomenout na bump
**nejde potichu** — spadne test, ne tester.

⛔ **Nezavádět druhé zrcadlo.** Přesně tímhle vznikl v mobilu rozpor
„``1.0.1`` × ``1.0.1+2``" (příručka 40, kapitola 1.1). Když někde potřebuješ
verzi backendu, importuj **odsud**.

CO SE STUPNĚM (major/minor/patch)
---------------------------------
⭐ Stupeň se u backendu určuje **výhradně podle toho, co to udělá APK, které je
právě v kapse testera** — ⛔ ne podle velikosti změny na serveru. Tabulka je
v příručce 40, kapitole 2.2.

⚠️ **KDE SE VERZE ZÁMĚRNĚ NEUKAZUJE:** v ``/api/health`` a ``/api/health/live``.
Ty jsou **neautentizované a veřejně dostupné** (``nginx/nginx.conf`` proxuje
celé ``/api/`` na ``glucobite.example``), a projekt už jednou vědomě odstranil
pole ``environment`` z ``/api/health`` právě kvůli info-disclosure
(``main.py``, poznámka u ``readiness()``). Přesná verze serveru je informace
téhož druhu. ⇒ Verze jde ven jen tam, kam se člověk musí prokázat:

  * ``GET /api/health/ops`` → ``backend_version`` (za ``X-API-Key``),
  * dohledové centrum ``/system`` (za service key + admin identitou).
"""
from __future__ import annotations

#: ⭐ Verze backendu (semver ``major.minor.patch``).
#: ⛔ Při bumpu se mění TOHLE a nadpis v ``docs/changelog/CHANGELOG-BACKEND.md``.
#: 🔢 23. 10. 2026: F9 (darování dat + K9) přečíslována z 1.44.0 na 1.45.0 —
#: 1.44.0 je souběžný W-CIF (ciferník) na ``main``; majitel „ano precislovat
#: a spojit“. 🔢 23. 10. 2026 večer podruhé: 1.45.0 mezitím vydal a nasadil
#: W-CIF 2 (``last_bolus_ago_s``, časovaný Dexcom sync) ⇒ F9 = **1.46.0**
#: (obsahuje W-CIF 1.44.0 + W-CIF 2 1.45.0 + F9).
#: 📮 25. 10. 2026: F9-S přijímací schránka + K-F9-1 / K-F9-2 ⇒ **1.47.0**
#: (rezervováno v kontraktu F9-S-SCHRANKA-KONTRAKT-2026-10-25).
#: 🩹 26. 10. 2026: #17 oprava falešného rollbacku Model A shadow (b′) ⇒ **1.47.1**.
#: 🌊 27. 10. 2026: velká vlna Syai + R1 + Tvůj server (zdroj `syai_app`,
#: `version-info` + `api_contract_version` + `modules`; bez migrace) ⇒ **1.48.0**
#: (rezervováno v BACKLOG „🔢 CO JE V REPU“ 25. 10.).
#: 🧹 28. 10. 2026: run po vlně (`version-info` modul `cgm_syai`, maskovaný
#: e-mail v logu resetu hesla, Oura podepsaný `state`, report jen formát;
#: bez migrace) ⇒ **1.49.0** (rezervováno v BACKLOG „🔢 CO JE V REPU“ 27. 10.).
#: 🏠 29. 10. 2026: run2b (VV-R1 B registrace + pozvánky domácnosti, migrace
#: **0107** `household_invites`; VV-S5 prázdné `ADMIN_PASSWORD` = první
#: správce; B-3 guard zamrzlé řady i pro data z telefonu; VV-S1 / VV-S2 bez
#: výchozích údajů majitele; report česky s desetinnou čárkou) ⇒ **1.50.0**
#: (rezervováno v BACKLOG „🔢 CO JE V REPU“ 29. 10.).
#: 🤝 29. 10. 2026: run3 (R2-2 ověření e-mailu pozvaných, R2-3
#: `FIRST_ADMIN_EMAIL`, R2-4…R2-8 soukromí logů, R2-11/12 report s čárkou;
#: sdílení — R2-10, VV-S3, VV-S4 bez výchozích hodnot majitele, štítek IOB
#: neutrální; bez migrace, schéma 0107) ⇒ **1.51.0** (rezervováno v BACKLOG
#: „🔢 CO JE V REPU“ 29. 10.).
#: ⚙️ 30. 10. 2026: run4 (jen `LATEST_APP_VERSION` → 1.41.0 a K-DST-1 oprava
#: testové fixture v `test_bolus_golden.py`; kalkulačka beze změny; bez
#: migrace, schéma 0107) ⇒ **1.52.0** (rezervováno v BACKLOG „🔢 CO JE
#: V REPU“ 30. 10.).
#: ⚙️ 31. 10. 2026: run5 (R3-8 instalační kód prvního správce, RUN4-TZ
#: a TZ-N1..N4 pásmo pacienta, N6, N10, N19; výpočet dávky beze změny KROMĚ
#: schváleného vstupu TZ-N1 / TZ-N2, golden beze změny; bez migrace, schéma
#: 0107) ⇒ **1.53.0** (rezervováno v BACKLOG „🔢 CO JE V REPU“ 31. 10.).
#: 🚀 3. 11. 2026: run6 (⭐ K-Z133-1 TDD jen ze 14 uzavřených dnů — schválená
#: změna vstupu dávky, majitel *„1 -> jednoznacne A“*; K-U3-2 smazaná měření
#: mimo protokol jídla; K-F9D-1 Dexcom sync ≤ 2 dotazy navíc; R3-3/4/5/7/9,
#: N-7, NAL-4, R-2, Z-1, K-R5B-1, F0 A/B/D/E/F, B-7 FORMAT_VERSION 1.2.0;
#: golden beze změny; bez migrace, schéma 0107) ⇒ **1.54.0** (rezervováno
#: v BACKLOG „🔢 CO JE V REPU“ 3. 11.).
#: 🔐 5. 11. 2026: Den D + RUN8 najednou (⏭️ 1.54.1 přeskočeno — R8-E2;
#: RUN7-ROT strážce slabých tajemství i pro heslo DB a klíč dohledu, ověření
#: e-mailu tlačítkem POST, darování výchozí interval 1 den — ⚠️ migrace
#: **0109** (down_revision 0107; 0108 neexistuje), ruční glykémie PATCH /
#: DELETE, R1 smazaná ruční glykémie mimo skóre hypa / párování (jen filtr
#: ``is_deleted``), R8-D2 audit `glucose.manual_*` se smazáním účtu; výpočet
#: dávky beze změny, golden beze změny) ⇒ **1.54.2** (rezervováno v BACKLOG
#: „🔢 CO JE V REPU“ 5. 11.).
#: 🔬 10. 11. 2026: RUN9 + RUN9b + RUN9c + RUN9d jedním vydáním (darování
#: fail-closed bez veřejného klíče + fáze 2 klíč ``hlavni`` v
#: ``recipients.json``, P1 / R3 reset hesla správcem (kód 60 min), P3 kontrola
#: nové verze serveru 1× za 24 h + ``GET /api/v1/app/server-update``, VR-3,
#: P2 ``glucobite.py backup`` / ``update``, R9-2 umask; výpočet dávky beze
#: změny, golden beze změny; bez migrace, schéma **0109**) ⇒ **1.55.0**
#: (rezervováno v BACKLOG „🔢 CO JE V REPU“ 9. 11.).
#: 🔌 11. 11. 2026: SYAI-HC — jen ``LATEST_APP_VERSION`` → 1.46.0 ⇒ **1.55.1**
#: (patch; rezervováno v BACKLOG „🔢 CO JE V REPU“ 11. 11.).
#: 🔬 16. 11. 2026: RUN10 + darování — souhlas darování bez „NÁVRH“
#: (``data_donation`` v7, ``data_donation_cycle`` v6), dokumenty k darování
#: 0.3.0 bez „NÁVRH“ / „[doplní se]“, VR-7 obecná hláška strážce slabých
#: tajemství, ZK-4 docstring, ``LATEST_APP_VERSION`` → 1.46.1; výpočet dávky
#: beze změny, golden beze změny; bez migrace, schéma **0109** ⇒ **1.55.2**
#: (patch).
#: 📱 17. 11. 2026: jen ``LATEST_APP_VERSION`` → 1.46.2 (oprava karty darování)
#: ⇒ **1.55.3** (patch; bez migrace, schéma **0109**).
#: 📜 17. 11. 2026 (dlouhý běh): nový veřejný ``GET /api/v1/app/privacy``
#: (zásady ochrany dat ze serveru cs / en / sk), Oura OAuth limity, vykání,
#: R-2 víkendový insight v p. b., smazán mrtvý ``middleware/cors.py``,
#: ``LATEST_APP_VERSION`` → 1.47.0; výpočet dávky beze změny; bez migrace,
#: schéma **0109** ⇒ **1.56.0** (minor, nový endpoint).
#: 🧹 19. 11. 2026: opravy po KONTROLE vydání 1.56.0 a ověření ve VM — V-5
#: zásady 1.0.1 (šifrovaný jen volný text technických záznamů), V-3a
#: komentář APK, V-2 testovací hodnoty se stopwordem, V-6 docstring, ruff
#: čistý, ``LATEST_APP_VERSION`` → 1.48.0; výpočet dávky, IOB a alarmy beze
#: změny, report beze změny čísel; bez migrace, schéma **0109** ⇒ **1.56.1**
#: (patch).
#: 🧪 19. 11. 2026 (G-2 / G-6 po KONTROLE generálky 1–3): jen testy — smíšené
#: testy rozdělené na veřejnou a soukromou část (veřejný export pustí víc
#: testů, žádná kontrola neoslabena), smyšlené e-maily v testech na
#: ``example.com``, ``LATEST_APP_VERSION`` → 1.48.1; produkční kód, výpočet
#: dávky, IOB a alarmy beze změny; bez migrace, schéma **0109** ⇒ **1.56.2**
#: (patch).
#: 🔤 20. 11. 2026: Zpráva pro lékaře česky s diakritikou (šablona
#: ``routers/report_html.py``, ``routers/export_report.py``, katalog
#: ``locales/cs.py``, popisky bloků ``services/denni_okna.py``; cache zprávy
#: v26) — jen texty, čísla, výpočet dávky, IOB a alarmy beze změny; obsahuje
#: nenasazený 1.56.2; bez migrace, schéma **0109** ⇒ **1.56.3** (patch).
#: 🔒 20. 11. 2026: bezpečnostní — obraz nginx v ``docker/docker-compose.yml``
#: (součást otisku vydání backendu) 1.25 → **1.30.7** připnutý digestem
#: (NGINX2Root, CVE-2026-123007 HTTP/2 RCE); kód backendu, výpočet dávky, IOB
#: a alarmy beze změny; bez migrace, schéma **0109** ⇒ **1.56.4** (patch).
#: 🔔 1. 12. 2026 (vychází s APK 1.50.0+70; KONTROLA-VYDANI-1.50.0 V5-1): jen
#: ``LATEST_APP_VERSION`` → 1.50.0, nginx ``resolver`` (K-6, ``nginx/``),
#: komentář Z-2 v ``auth_service.py``, pomocník ``deploy/`` (mimo obraz),
#: dokumenty k darování ``status`` → ``approved`` (texty beze změny);
#: výpočet dávky, IOB a alarmy beze změny; bez migrace, schéma **0109** ⇒
#: **1.56.7** (patch).
#: 🖨️ 2. 12. 2026 (Zkušebna RL-4, majitel „musíme to opravit“): report pro
#: lékaře — PDF z telefonu bez grafů (canvas ⇒ obrázek před tiskem) a tlačítko
#: tisku mimo obrazovku (`.pg` přetéká uvnitř, ne celá stránka). Jen HTML / JS
#: reportu; čísla, výpočty a alarmy beze změny; bez migrace ⇒ **1.56.8** (patch).
#: 📱 2. 12. 2026 (vydání APK 1.51.0): jen `LATEST_APP_VERSION` → 1.51.0; bez migrace,
#: výpočty beze změny ⇒ **1.56.9** (patch).
#: 🖨️ 7. 12. 2026 (před Sestavou 1.0.0, majitel „V7-5 / V7-8 udelat“): report pro lékaře —
#: pruh bez „Ctrl+P“, PDF bez velkých prázdných míst, AGP přes šířku stránky; `LATEST_APP_VERSION`
#: → 1.52.0. Jen HTML / JS / CSS reportu; čísla a výpočty beze změny; bez migrace ⇒ **1.56.10** (patch).
#: 🚆 7. 12. 2026 (Sestava 1.0.0, VS-5): jen `RELEASE_TAG = "sestava-1.0.0"`; bez migrace, výpočty beze
#: změny ⇒ **1.56.11** (patch).
BACKEND_VERSION = "1.56.11"

#: 📱 Nejnovější VYDANÉ APK — jádro semveru bez ``+build``.
#:
#: PROČ TO JE TADY A NE JEN V ``.env``
#: -----------------------------------
#: 🪤 ``config.latest_app_version`` měl default ``"1.0.0"`` a nikdo ho nikdy
#: nepřepsal. ⇒ Server od 1. 9. 2026 tvrdil telefonu *„nejnovější je 1.0.0"*,
#: zatímco skutečné APK bylo ``1.0.1+2`` a pak ``1.1.0+3``. Řádek „je
#: k dispozici novější verze" se tedy ⛔ **nemohl objevit nikdy** —
#: a ⛔ **nic to neohlásilo**, protože brána je fail-open a mlčení vypadá
#: úplně stejně jako „máš aktuální verzi".
#:
#: ⭐ Default se proto bere odsud a hlídá ho test proti
#: ``docs/changelog/CHANGELOG-APK.md`` — stejný vzor jako u ostatních verzí
#: v projektu. ⇒ Kdo vydá APK a zapomene na tohle, **shodí test, ne testera**.
#: ⭐ ``.env`` (``LATEST_APP_VERSION``) to pořád přebije — vynutit jde dál bez
#: redeploye kódu.
#:
#: ⚠️ POCTIVĚ: pořadí nasazení je backend → dohled → APK. Mezi nasazením
#: backendu a postavením APK tedy server chvíli hlásí verzi, kterou ⛔ ještě
#: nikdo nemá. ⭐ Nevadí to: ``app_update_url`` je prázdné, appka nic
#: neblokuje a je to **jeden informativní řádek** v Nastavení. ⛔ Kdyby se
#: sem někdy dostalo blokování, tohle pořadí se musí otočit.
#: 🌊 27. 10. 2026 (vlna Syai + R1 + Tvůj server): → **1.37.0** spolu se
#: zápisem `## [1.37.0+51]` (⏳ nepostaveno).
#: 🧹 28. 10. 2026 (run po vlně: Syai pojistky, drobnosti z KONTROLA-VLNA):
#: → **1.38.0** spolu se zápisem `## [1.38.0+52]` (⏳ nepostaveno).
#: 🏠 29. 10. 2026 (run2b: pozvánky domácnosti, R-1 hystereze, MD-1…MD-6):
#: → **1.39.0** spolu se zápisem `## [1.39.0+53]` (⏳ nepostaveno).
#: 🤝 29. 10. 2026 (run3: K-RUN-1 rozpoznání stejné dávky z pera, NS-1,
#: R2-13…R2-17, VV-S7 Oura nenastavená): → **1.40.0** spolu se zápisem
#: `## [1.40.0+54]` (⏳ nepostaveno).
#: ⚙️ 30. 10. 2026 (run4: NS-1 znovu — Nastavení bez obří mezery dole
#: a bez přeskakování): → **1.41.0** spolu se zápisem `## [1.41.0+55]`
#: (⏳ nepostaveno).
#: ⚙️ 31. 10. 2026 (run5: ZXing skener, upozornění na změnu pásma,
#: RUN5-NAL N2–N21, N4, N10, K-R5-3/-4/-5): → **1.42.0** spolu se zápisem
#: `## [1.42.0+56]` (⏳ nepostaveno).
#: 🚀 3. 11. 2026 (run6: K9 Zpět nad kartou, poslední bolus pod IOB, R1-C
#: Dexcom přímo v telefonu, N-4, R3-9, N-3, NAL-3/4, R3-10/11/12): → **1.43.0**
#: spolu se zápisem `## [1.43.0+57]` (⏳ nepostaveno).
#: 🌗 5. 11. 2026 (RUN8: světlý režim, ruční glykémie upravit / smazat,
#: darování výchozí interval 1 den, QR kód serveru, po smazání účtu co zbylo
#: v telefonu): → **1.44.0** spolu se zápisem `## [1.44.0+58]`
#: (✅ postaveno 6. 11. 2026 07:23, nainstalováno 6. 11. 08:11).
#: 🔑 10. 11. 2026 (RUN9 – RUN9d: „Mám kód“, Nahlásit problém, proužek nové
#: verze serveru, upozornění u reportu pro lékaře, zkouška alarmu nízké
#: glykémie, světlý režim zbytek + kontrast, ID aplikace z podpisového klíče):
#: → **1.45.0** spolu se zápisem `## [1.45.0+59]` (postaveno 11. 11. 2026,
#: ⏭️ nenainstalováno — přeskočeno na 1.46.0).
#: 🔌 11. 11. 2026 (SYAI-HC: Syai přes Health Connect): → **1.46.0** spolu se
#: zápisem `## [1.46.0+60]` (✅ postaveno 11. 11. 2026 22:46, nainstalováno
#: u majitele 12. 11. 2026).
#: 🔬 16. 11. 2026 (RUN10 + darování: darování v Menu, bez plovoucího +,
#: karta „Chcete pomoci výzkumu diabetu?“, odeslaný balíček bez Náhledu,
#: cesty „Menu →“, Syai HC šetrné čtení S-2 / S-3 / S-4): → **1.46.1** spolu
#: se zápisem `## [1.46.1+61]` (⏳ nepostaveno).
#: 🐞 17. 11. 2026 (karta darování mimo kartu glykémie, lidské názvy účelů
#: darování): → **1.46.2** spolu se zápisem `## [1.46.2+62]` (⏳ nepostaveno).
#: 📜 17. 11. 2026 (zásady ochrany dat ze serveru, překlady en / sk, kontrast
#: pera, Z7-5): → **1.47.0** spolu se zápisem `## [1.47.0+63]` (✅ postaveno
#: 17. 11. 2026 v noci, nainstalováno u majitele 19. 11. 2026).
#: 🧾 19. 11. 2026 (vychází spolu s backendem 1.56.1): → **1.48.0** spolu se
#: zápisem `## [1.48.0+64]`. Stav sestavení / instalace (postaveno,
#: nainstalováno) se tady už nepíše — změnil by otisk nasazeného backendu
#: (V-3a) ⇒ platí `docs/changelog/CHANGELOG-APK.md`.
#: 🧪 19. 11. 2026 (vychází spolu s backendem 1.56.2): → **1.48.1** spolu se
#: zápisem `## [1.48.1+65]` (jen testy, kód appky beze změny).
#: 🌐 24. 11. 2026 (vychází spolu s backendem 1.56.5): → **1.48.2** spolu se
#: zápisem `## [1.48.2+66]` (FIND-3395 texty IOB bez cizích systémů).
#: 🔔 25. 11. 2026 (vychází spolu s backendem 1.56.6): → **1.49.0** spolu se
#: zápisem `## [1.49.0+68]` (alarm dokola, panel synchronizace, texty značek).
#: 🔔 1. 12. 2026 (vychází spolu s backendem 1.56.7): → **1.50.0** spolu se
#: zápisem `## [1.50.0+70]` (vlastní přehrávač alarmu „hraje dokola“).
#: 🔔 2. 12. 2026 (minor — mez alarmu i bez „dokola“): → **1.51.0** spolu se zápisem `## [1.51.0+71]`.
#: 🔔 7. 12. 2026 (minor — opakování alarmu nízké glykémie za 15 min, N-4): → **1.52.0** spolu se zápisem `## [1.52.0+72]`.
LATEST_APP_VERSION = "1.52.0"

#: 🏷️ Tag veřejného vydání sestavy (``sestava-X.Y.Z``, např.
#: ``sestava-1.0.0``; příručka 70), ze kterého tenhle kód pochází — porovnává
#: s ním kontrola nové verze (P3, ``services/update_check_service.py``).
#: Sestava se porovnává jen se sestavou (semver po číslech): novější ⇒ proužek,
#: stejná / starší ⇒ nic, nečitelná ⇒ „nelze porovnat". 🚆 VS-5 (7. 12. 2026, Sestava 1.0.0 — první
#: veřejné vydání): ``sestava-1.0.0`` — vyplněno spolu se záznamem v ``releases.json``.
#: Prázdné ⇒ kontrola porovná jen tag ve tvaru semveru backendu (``v1.55.0``)
#: s :data:`BACKEND_VERSION`; tag sestavy nebo „vlaku" (``v2027.01.1``) pak
#: hlásí „nelze porovnat" (⛔ falešné „vyšla nová verze", ⛔ sestava ×
#: ``BACKEND_VERSION``).
RELEASE_TAG = "sestava-1.0.0"


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
