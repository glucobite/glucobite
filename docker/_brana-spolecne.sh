#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# SPOLEČNÁ PŘÍPRAVA TESTOVACÍCH BRAN  (⛔ nespouští se sama — sourcuje se)
#
# Používají ji:
#   docker/run-k2-gate.sh    — K2 izolační brána (10 vybraných souborů)
#   docker/run-full-gate.sh  — CELÁ backendová sada (brána před nasazením)
#
# ⭐⭐ PROČ TENHLE SOUBOR VZNIKL (22. 9. 2026)
# ---------------------------------------------------------------------------
# Příprava obou bran je TÁŽ VĚC: test databáze → balíky z `requirements-dev.txt`
# → `git archive HEAD` do `/tmp/k2src` → pozitivní detekce, že to dosedlo.
# Kdyby si ji každá brána držela vlastní, platí ⭐⭐ železné pravidlo projektu:
#     *Dva seznamy téhož se vždycky rozejdou — a ten, do kterého se sahá míň,
#      prohraje.* (17. 9. 2026: ruční výčet balíků se opravoval 4× za dopoledne.)
# Jedna oprava v K2 bráně by tedy druhou bránu ⛔ NEOPRAVILA — a poznalo by se
# to až u prvního červeného běhu, kdy nikdo neví, jestli je vadný kód, nebo kopie.
#
# ⚠️ Všechny komentáře „proč" u jednotlivých kroků jsou ZÁMĚRNĚ tady a ⛔ ne
#    v bránách: patří ke KÓDU, který je nese. V bránách zůstalo jen to, čím se
#    od sebe liší (co pouštějí a co z toho vyvozují).
# ─────────────────────────────────────────────────────────────────────────────

# ⛔ Tenhle soubor se nespouští — bez toho by `set -e` volajícího neplatilo
#    a půlka kontrol by tiše prošla.
if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
  echo "⛔ _brana-spolecne.sh se ⛔ nespouští, sourcuje se:"
  echo "     source \"\$(dirname \"\$0\")/_brana-spolecne.sh\""
  exit 2
fi

APP=glucobite       # app kontejner
DBC=glucobite_db    # databázový kontejner
TESTDB=glucobite_test
SRC=/tmp/k2src      # kam se kopíruje repo uvnitř kontejneru (⛔ NIKDY /app)
SRCB="$SRC/backend"

# `${BASH_SOURCE[0]}` = tenhle soubor (docker/…), ⛔ ne skript, který ho sourcuje.
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Číslování kroků si nastaví každá brána sama (`_BRANA_KROKU=6`).
_BRANA_KROK=0
_BRANA_KROKU="${_BRANA_KROKU:-5}"
krok() {
  _BRANA_KROK=$((_BRANA_KROK + 1))
  echo "▶ ${_BRANA_KROK}/${_BRANA_KROKU}  $1"
}

# ═══════════════════════════════════════════════════════════════════════════
brana_zaloz_testdb() {
# ═══════════════════════════════════════════════════════════════════════════
  krok "Zakládám prázdnou test databázi '${TESTDB}' (když existuje, nechám být)…"
  docker exec "$DBC" psql -U glucobite -tc \
    "SELECT 1 FROM pg_database WHERE datname='${TESTDB}'" | grep -q 1 \
    || docker exec "$DBC" psql -U glucobite -c "CREATE DATABASE ${TESTDB}"
}

# ═══════════════════════════════════════════════════════════════════════════
brana_doinstaluj_balicky() {
# ═══════════════════════════════════════════════════════════════════════════
  krok "Doinstaluji testovací knihovny do kontejneru (dočasně, jako root)…"
  # Kontejner běží jako ne-root uživatel bez domovské složky → instaluj jako root
  # a bez cache (jinak Errno 13 na /nonexistent/.cache). Balíky jdou do systémového
  # site-packages → viditelné i pro běžného uživatele, který pak testy spustí.
  #
  # ⭐ Doinstalovat se tu MŮŽE: je to dočasné (zmizí při rebuildu) a týká se jen
  #    testovacího běhu, ⛔ ne běžící aplikace. Produkční obraz staví `Dockerfile`
  #    výhradně z `requirements.txt` — testovací balíky se tam ⛔ NEDOSTANOU.
  #
  # 🪤🪤 PROČ SE TU BALÍKY UŽ NEVYPISUJÍ RUČNĚ (17. 9. 2026)
  # Tenhle řádek byl léta ruční výčet: `pytest` + `pytest-asyncio`. A protože
  # brána pouštěla jen VÝBĚR testů, stačil. 17. 9. se poprvé pustila CELÁ sada
  # a ten výčet se musel záplatovat **čtyřikrát za jedno dopoledne**:
  #   17 chyb sběru  → chybí `scripts/` v kopii + `scikit-learn`
  #   10 chyb sběru  → chybí `pandas`, `pyarrow`
  #  165 chyb běhu   → chybí `aiosqlite`, `psycopg2`  ⭐ STOP
  # ⭐⭐ `aiosqlite` přitom **byl v `requirements-dev.txt` celou dobu**. Nechyběl
  # v projektu — chyběl v ručním opisu. ⇒ Opravovat opis je nekonečná práce.
  # ⭐⭐ PRAVIDLO: *Když existuje soubor se seznamem, ⛔ nikdy nedrž druhý seznam
  # ručně. Dva seznamy téhož se vždycky rozejdou — a ten ručně psaný prohraje.*
  #
  # ⚠️ Cena: instalace trvá ~2 min (pyarrow a scikit-learn jsou velké balíky).
  docker cp "$REPO/backend/requirements-dev.txt" "$APP:/tmp/requirements-dev.txt"
  docker exec -u root "$APP" pip install --break-system-packages --no-cache-dir -q \
    -r /tmp/requirements-dev.txt

  # 🛡️ Pozitivní detekce — ⛔ neptáme se „spadl pip?“, ale „je to tam?“.
  # 🪤 `pip install -q` umí selhat na jednom balíku a vrátit 0; bez téhle
  #    kontroly by se to projevilo až o 4 minuty později jako 165 chyb.
  # ⭐ `pytest_timeout` je tu od 22. 9. 2026: celá sada bez časového stropu
  #    umí viset 10+ minut na zámku v `test_migrations.py` a ⛔ není poznat,
  #    jestli běží, nebo visí.
  # ⭐ `jsonschema` je tu od 28. 10. 2026 (brána (a)): testy darování dat
  #    (test_f9_balicek_*) ho berou přes `pytest.importorskip` ⇒ bez něj by
  #    se ⛔ TIŠE přeskočily (zelená brána bez ověřeného schématu exportu).
  #    V `requirements-dev.txt` je (F9, 23. 10.) — tady se jen ověří, že je.
  docker exec "$APP" python -c \
    "import pytest, pytest_timeout, aiosqlite, psycopg2, sklearn, pandas, pyarrow, jsonschema" || {
      echo "⛔ Testovací balíky se nenainstalovaly kompletně → KONČÍM."; exit 2; }
}

# ═══════════════════════════════════════════════════════════════════════════
brana_zkopiruj_repo() {
# ═══════════════════════════════════════════════════════════════════════════
  krok "Kopíruji AKTUÁLNÍ repo (HEAD) do ${SRC} (⛔ NE do /app)…"
  docker exec -u root "$APP" rm -rf "$SRC"
  docker exec -u root "$APP" mkdir -p "$SRC"

  # ⭐⭐ CELÉ REPO JEDNÍM PŘÍKAZEM (17. 9. 2026) — ⛔ konec ručních seznamů
  # 🪤 Tady stály DVA ruční výčty adresářů — a za jediné dopoledne se musely
  # doplňovat čtyřikrát, protože testy postupně sahaly na:
  #     scripts/ → docs/ → garmin-widget/ → nginx/ → mobile/lib/ → docker/
  # Pokaždé to vypadalo jako **vada kódu** (červené testy), a pokaždé to byla
  # jen **chybějící složka v kopii**.
  #
  # ✅ `git archive HEAD` dá PŘESNĚ to, co je v gitu — a to je přesně to, co
  #    testy smějí vidět. Tři výhody proti `docker cp` složek:
  #   1. ⛔ **žádný seznam k údržbě** — nové adresáře se objeví samy,
  #   2. ⛔ **žádné artefakty buildu** (`mobile/build`, `.dart_tool`, `venv`),
  #   3. 🔒 **⛔ NEMŮŽE tam propadnout `.env` ani klíče** — nejsou v gitu.
  #      ⭐ To je bezpečnostní zlepšení, ⛔ ne vedlejší efekt.
  #
  # ⚠️ Kopíruje se **HEAD**, ⛔ ne pracovní strom. Na serveru je to totéž
  #    (jen `git pull`). Kdo by tu editoval bez commitu, dozví se to od
  #    `brana_over_cerstvost` níž — ⭐ a to je správně: brána má měřit git.
  # ⚠️ `docker cp -` čte tar ze standardního vstupu ⇒ ⛔ nepotřebujeme `tar`
  #    uvnitř kontejneru.
  #
  # 🔴 TVAR KOPIE (17. 9. 2026) — `$SRC` je MINI-REPO, ⛔ ne obsah `backend/`.
  # 13 testů si počítá kořen repa jako `Path(__file__).parents[2]`; kdyby
  # v `$SRC` ležel rovnou obsah `backend/`, vyšlo by z toho `/tmp` a testy
  # shody verzí by **falešně padaly** (17. 9.: 5 zbytečně červených).
  # ⭐⭐ *Test, který čte soubory podle polohy vůči kořeni repa, měří i TVAR
  # prostředí. Když kopie ten tvar nemá, hlásí vadu kódu tam, kde je vada kopie.*
  git -C "$REPO" archive --format=tar HEAD | docker cp - "$APP:$SRC"

  # 🛡️ Pozitivní detekce: rozbalilo se to vůbec?
  docker exec "$APP" test -f "$SRCB/main.py" || {
      echo "⛔ Rozbalení repa do ${SRC} selhalo (chybí backend/main.py) → KONČÍM."
      exit 2; }

  # docker cp jede jako root → ne-root uživatel kontejneru by jinak na kopii
  # nedosáhl. `a+rX` = čtení všem, průchod jen do adresářů.
  docker exec -u root "$APP" chmod -R a+rX "$SRC"
  # ⛔ Zbytky bajtkódu z hostitele by přebily čerstvé .py (jiná verze Pythonu →
  # ImportError, nebo hůř: TICHÉ spuštění starého kódu).
  docker exec -u root "$APP" sh -c \
    "find $SRC -name __pycache__ -type d -prune -exec rm -rf {} + || true"
}

# ===========================================================================
brana_doinstaluj_bezove_zavislosti() {
# ===========================================================================
# K-G5-1 (24. 10. 2026): BRANA TESTUJE NOVY KOD VE STAREM PROSTREDI.
# Testy bezi v BEZICIM kontejneru (stary image), novy image se stavi az po
# brane. Backend 1.46.0 pridal `pyrage==1.4.0` do requirements.txt =>
# kontejner 1.45.0 ho nemel => 1 test ModuleNotFoundError a 14 skipu
# (importorskip). Kdyby mel skip i ten jeden, byla by brana ZELENA a
# sifrovani balicku F9 netestovane.
#
# => Helper `docker/brana_zavislosti.py` (z KOPIE repa, stdlib, bez site)
#    vrati radky requirements.txt, ktere kontejner NESPLNUJE. Jen ty se
#    doinstaluji do DOCASNE slozky v kopii repa ($SRC/.brana-zavislosti):
#    * jako root jen do $SRC (`--target`), NIKDY do systemovych
#      site-packages a NIKDY `--break-system-packages` pro behove balicky
#      => bezici aplikace (/app, jeji site-packages) nic nevidi;
#    * slozku dava `brana_env` do PYTHONPATH ZA kopii backendu;
#    * zmizi s pristim `brana_zkopiruj_repo` (rm -rf $SRC).
# POZITIVNI DETEKCE: helper se pusti ZNOVU ve stejnem prostredi jako testy
# (brana_env) a MUSI vratit prazdno - jinak STOP (exit 2). Neptame se
# "spadl pip?", ale "je to tam?".
#
# !! `--no-deps` (zamerne): bez nej by pip k chybejicimu pinu stahl i
#    NOVE verze jeho zavislosti a ty by na PYTHONPATH prebily balicky
#    kontejneru (`cryptography`, `pydantic` ...) => brana by merila jiny mix
#    nez server. Cena: chybejici TRANZITIVNI zavislost noveho balicku tahle
#    detekce nepozna (kontroluje jen radky requirements.txt) - projevi se
#    to ale HLASITE (ImportError => cervena), ne tichym skipem.
#    `pyrage` (1.4.0) zadne zavislosti nema. Cisty stav (G5 v novem image)
#    = varianta A v BACKLOG, po 31. 10.
#
# Run6 (3. 11. 2026, KONTROLA-G5-OPRAVA): helper cte i requirements-serving.txt
# (Dockerfile ho instaluje taky: lightgbm, numpy, scipy) => novy pin v nem uz
# brana vidi. Chybi-li serving soubor v kopii => STOP (Dockerfile by bez nej
# stejne nepostavil image; DK11: chybejici != OK).
  krok "Porovnavam backend/requirements.txt + requirements-serving.txt s kontejnerem (chybejici -> docasne do kopie)..."
  local zav="$SRC/.brana-zavislosti"
  local helper="$SRC/docker/brana_zavislosti.py"
  local req="$SRCB/requirements.txt $SRCB/requirements-serving.txt"
  local seznam zbyva
  docker exec "$APP" test -f "$helper" || {
      echo "STOP: v kopii chybi docker/brana_zavislosti.py -> KONCIM."; exit 2; }
  docker exec "$APP" test -f "$SRCB/requirements-serving.txt" || {
      echo "STOP: v kopii chybi backend/requirements-serving.txt -> KONCIM."; exit 2; }
  seznam="$(docker exec "$APP" sh -c "cd $SRCB && $(brana_env) python $helper $req")"
  if [ -z "$seznam" ]; then
    echo "   OK: vsechny behove zavislosti z requirements.txt i requirements-serving.txt kontejner splnuje."
    return 0
  fi
  printf '%s\n' "$seznam" | docker exec -i -u root "$APP" sh -c "cat > $SRC/.brana-zavislosti.txt"
  docker exec -u root "$APP" pip install --no-cache-dir --no-deps -q \
    --target "$zav" -r "$SRC/.brana-zavislosti.txt"
  docker exec -u root "$APP" chmod -R a+rX "$zav"
  docker exec -u root "$APP" sh -c \
    "find $zav -name __pycache__ -type d -prune -exec rm -rf {} + || true"

  # Pozitivni detekce - stejne prostredi jako testy (brana_env).
  zbyva="$(docker exec "$APP" sh -c "cd $SRCB && $(brana_env) python $helper $req")"
  if [ -n "$zbyva" ]; then
    echo "STOP: chybi zavislosti: $(printf '%s' "$zbyva" | tr '\n' ' ')"
    echo "   Ani po docasne instalaci do ${zav} nejsou splnene -> KONCIM."
    exit 2
  fi
  echo "   Brana docasne doinstalovala: $(printf '%s' "$seznam" | tr '\n' ' ')"
  echo "   (jen do ${zav}; systemove site-packages beze zmeny)"
}

# ═══════════════════════════════════════════════════════════════════════════
# Hash počítá PYTHON, ⛔ ne `md5sum` — `python` v tom image být MUSÍ (běží na
# něm aplikace), kdežto coreutils v odlehčeném image chybět můžou.
_HASH_PY='import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())'

_assert_fresh() {
  local rel="$1"
  local host_sum cont_sum
  host_sum="$(python3 -c "$_HASH_PY" "$REPO/backend/$rel" 2>/dev/null \
              || python -c "$_HASH_PY" "$REPO/backend/$rel")"
  cont_sum="$(docker exec "$APP" python -c "$_HASH_PY" "$SRCB/$rel")"
  if [ "$host_sum" != "$cont_sum" ]; then
    echo "⛔ ${rel} se do kontejneru NEPROPSAL (repo ${host_sum} vs kontejner ${cont_sum})."
    echo "   Brána by testovala jiný kód, než jaký je v repu → KONČÍM."
    exit 2
  fi
}

brana_over_cerstvost() {
# ═══════════════════════════════════════════════════════════════════════════
  krok "Ověřuji, že v kontejneru je OPRAVDU kód z repa (pozitivní detekce)…"
  # Reprezentativní vzorek: testy, conftest, nastavení sady a routery, na které
  # útočí izolační vlna 3.
  _assert_fresh tests/test_multiuser_isolation.py
  # ⭐ 2026-09-03: `conftest.py` MUSÍ být čerstvý. Žije v něm vypnutí rate limitu,
  # `ENVIRONMENT=test` a od 21. 9. i odstřižení pošty — se starou kopií se vrátí
  # 12× ERROR „429 Too many requests“ a bude to zase vypadat jako závada backendu.
  _assert_fresh tests/conftest.py
  _assert_fresh pytest.ini
  # 🔴 17. 9. 2026: `scripts/` musí v kopii BÝT — 15 testů z něj importuje.
  _assert_fresh scripts/m0_data_audit.py
  _assert_fresh routers/garmin_ciq.py
  _assert_fresh routers/admin_dashboard.py
  _assert_fresh routers/data_subject.py
  _assert_fresh routers/sync.py
  _assert_fresh services/auth_service.py

  # Druhá pojistka, tentokrát obsahová: v kopii MUSÍ být vlnu 3 poznat. Kdyby
  # někdo omylem kopíroval starý strom, checksumy by sice seděly mezi sebou,
  # ale tenhle marker by chyběl.
  docker exec "$APP" grep -q "test_every_router_is_classified" \
    "$SRCB/tests/test_multiuser_isolation.py" || {
      echo "⛔ V kopii chybí registr pokrytí (vlna 3) → KONČÍM."; exit 2; }

  # 🛡️ 17. 9. 2026: pozitivní detekce TVARU kopie (mini-repo, viz výš).
  docker exec "$APP" test -f "$SRC/garmin-widget/GlucoBiteWidget/manifest.xml" || {
      echo "⛔ V kopii chybí garmin-widget/ → testy shody verzí by falešně padaly."
      echo "   (Do 17. 9. 2026 to tak bylo — 5 zbytečně červených testů.) KONČÍM."
      exit 2; }
  docker exec "$APP" test -d "$SRC/docs/changelog" || {
      echo "⛔ V kopii chybí docs/ → KONČÍM."; exit 2; }
  docker exec "$APP" test -f "$SRC/nginx/nginx.conf" || {
      echo "⛔ V kopii chybí nginx/ → 7 testů o redakci URL by falešně padalo."
      exit 2; }
  docker exec "$APP" test -d "$SRC/mobile/lib" || {
      echo "⛔ V kopii chybí mobile/lib → testy shody server×mobil by padaly."
      exit 2; }
}

# ═══════════════════════════════════════════════════════════════════════════
brana_over_postovni_pojistku() {
# ═══════════════════════════════════════════════════════════════════════════
# 🔴🔴 TOHLE UŽ JEDNOU VYBUCHLO — 21. 9. 2026 ve 13:12.
#
# Brána běží UVNITŘ produkčního kontejneru, kde je skutečné `.env`. Testy
# zavolaly `/api/v1/crash-report`, odesílač (backend 1.23.0, `aiosmtplib`) si
# vzal skutečné `SMTP_*` z prostředí a majiteli přišly **4 skutečné e-maily**
# s textem „Error: boom“.
#
# ⭐⭐ Starý kód (`smtplib.SMTP("localhost", 25)`) tiše selhával, takže to
# ⛔ nikdo nepoznal. **Oprava odesílání tím zároveň otevřela cestu, po které
# teď chodí i to, co chodit nemělo.**
#
# Pojistka má TŘI vrstvy a tahle funkce ověřuje, že první dvě v kopii OPRAVDU
# JSOU (třetí přidává sama brána v prostředí `docker exec`, viz `brana_env`):
#   1. `tests/conftest.py` maže `SMTP_*` z prostředí NATVRDO (⛔ ne setdefault),
#   2. `routers/crash_report.py::bezi_testy()` odmítne odeslat pod pytestem,
#   3. brána sama pošle do `docker exec` prázdné `SMTP_*`.
#
# ⛔ TOHLE JE TVRDÝ STOP, ⛔ ne varování. Cena za zbytečnou opatrnost je nula;
# cena za omyl je e-mail, který ⛔ nejde vzít zpět. A čím víc testů brána pouští
# (celá sada = 2 300+ místo 201), tím víc cest k odchozí poště otevírá.
# ⭐ *Zelená brána, která umí poslat poštu, je horší než žádná.*
  krok "Ověřuji POJISTKU ODCHOZÍ POŠTY v kopii (⛔ bez ní se sada nepustí)…"

  docker exec "$APP" grep -q 'os.environ\[_promenna\] = ""' "$SRCB/tests/conftest.py" || {
      echo "⛔ V kopii chybí mazání SMTP_* v tests/conftest.py (vrstva 1)."
      echo "   Sada by z produkčního kontejneru MOHLA poslat skutečnou poštu → KONČÍM."
      exit 2; }

  for _p in SMTP_USER SMTP_PASSWORD SMTP_HOST CRASH_REPORT_EMAIL_TO; do
    docker exec "$APP" grep -q "$_p" "$SRCB/tests/conftest.py" || {
        echo "⛔ tests/conftest.py v kopii nemaže ${_p} → KONČÍM."; exit 2; }
  done

  docker exec "$APP" grep -q "def bezi_testy" "$SRCB/routers/crash_report.py" || {
      echo "⛔ V kopii chybí bezi_testy() v routers/crash_report.py (vrstva 2)."
      echo "   To je druhá vrstva pojistky proti e-mailům z testů → KONČÍM."
      exit 2; }

  echo "   ✅ vrstva 1 (conftest maže SMTP_*) i vrstva 2 (bezi_testy) jsou v kopii."

# 🔴 SECOPS08 (2026-09-25): testy „smaž účet" dělají `rmtree(<upload_dir>/<id>)`
# nad uživatelem z PRÁZDNÉ testovací DB (id 1, 2…). Výchozí `upload_dir` je
# `/app/data/uploads` = OSTRÉ fotky a lékařské dokumenty v TOMHLE kontejneru.
# ⇒ Kopie conftestu MUSÍ přesměrovat `UPLOAD_DIR` do dočasného adresáře
# (vrstva 1); vrstva 2 je `UPLOAD_DIR` v `brana_env`. ⛔ Tvrdý stop jako u pošty.
  krok "Ověřuji IZOLACI ÚLOŽIŠTĚ v kopii (⛔ bez ní se sada nepustí)…"
  docker exec "$APP" grep -q 'os.environ\["UPLOAD_DIR"\] = TEST_UPLOAD_DIR' "$SRCB/tests/conftest.py" || {
      echo "⛔ tests/conftest.py v kopii nepřesměrovává UPLOAD_DIR do dočasného adresáře."
      echo "   Testy mazání účtu by mohly smazat OSTRÉ fotky/dokumenty → KONČÍM."
      exit 2; }
  echo "   ✅ conftest v kopii přesměrovává UPLOAD_DIR mimo /app/data."
}

# ═══════════════════════════════════════════════════════════════════════════
brana_env() {
# ═══════════════════════════════════════════════════════════════════════════
# Prostředí pro `docker exec … sh -c`. ⛔ Vrací TEXT, který se vkládá do
# příkazu — proto ty zdvojené zpětné lomítka: `\${DATABASE_URL%/*}` se má
# vyhodnotit AŽ V KONTEJNERU, ⛔ ne tady.
#
# Test-URL se odvozuje z app-ové `DATABASE_URL` (má správně zakódované creds) —
# jen se přepíše jméno DB na testovací. `${DATABASE_URL%/*}` uřízne poslední
# `/dbname` bez dotýkání se hesla → speciální znaky nevadí.
#
# `HOME=/tmp` + `PYTHONDONTWRITEBYTECODE=1` → žádné zápisy do read-only `/app`
# pod ne-root uživatelem.
#
# 🔴 VRSTVA 3 POJISTKY PROTI POŠTĚ (22. 9. 2026): prázdné `SMTP_*` rovnou
# v prostředí procesu. Vrstvy 1 a 2 jsou v kódu a ověřuje je
# `brana_over_postovni_pojistku`; tahle je nezávislá na tom, co je v repu —
# ⭐ a obrana do hloubky se u odchozí pošty vyplácí (cena omylu ⛔ nejde vrátit).
#
# 🔴 SECOPS08 (2026-09-25): `UPLOAD_DIR` mimo `/app/data` — vrstva 2 izolace
# úložiště (vrstva 1 = conftest, který ho stejně natvrdo přepíše na mkdtemp).
#
# K-G5-1 (24. 10. 2026): `$SRC/.brana-zavislosti` = docasne doinstalovane
# behove zavislosti (brana_doinstaluj_bezove_zavislosti). ZA kopii backendu,
# ale PRED site-packages kontejneru (PYTHONPATH je vzdy pred nimi).
# Kdyz slozka neexistuje (nic nechybelo), Python ji tise preskoci.
  echo "HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$SRCB:$SRC/.brana-zavislosti \
SMTP_USER= SMTP_PASSWORD= SMTP_HOST= SMTP_FROM= CRASH_REPORT_EMAIL_TO= \
UPLOAD_DIR=/tmp/gb-brana-uploads \
TEST_DATABASE_URL=\"\${DATABASE_URL%/*}/${TESTDB}\""
}
