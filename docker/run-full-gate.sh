#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# 🔴 BRÁNA NA CELOU BACKENDOVOU SADU  (2 300+ testů, ⛔ ne výběr)
#
# Použití (na serveru):
#   bash ${GB_HOME}/docker/run-full-gate.sh            # normálně
#   (${GB_HOME} = složka repa na serveru, kde běží docker compose)
#   bash …/run-full-gate.sh --znovu        # i když je potvrzenka na týž commit
#   bash …/run-full-gate.sh --jen-sber     # jen SBĚR testů (~1 min, viz níž)
#
# Návratový kód:  0 = ZELENÁ · 1 = ČERVENÁ SADA · 2 = brána se nepřipravila
#                 4 = 🔒 sada už běží jinde (zámek, U7-6) — nic nespuštěno
#                 ⭐ Deploy (`scripts/deploy-backend.ps1`) se zastaví na všem ≠ 0.
#
# ═══════════════════════════════════════════════════════════════════════════
# ⭐⭐ PROČ TAHLE BRÁNA VZNIKLA (21.–22. 9. 2026) — ⛔ tohle si přečti první
# ═══════════════════════════════════════════════════════════════════════════
# Backendová sada měla 2 365 testovacích funkcí ve 168 souborech a **nikde se
# celá nepouštěla**:
#   * `docker/run-k2-gate.sh` pouští **10 vybraných souborů** (201 testů) —
#     izolace, registrace, souhlasy. ⛔ Ne `tests/` celé.
#   * `scripts/deploy-backend.ps1` sadu ⛔ **nepouštěl vůbec**.
#   * `.github/workflows/ci.yml` ji pouští celou — ale **17. 9. se zjistilo,
#     že je CI červené už dlouho a nikdo se tam nedívá**. Brána, na kterou se
#     nikdo nekouká, ⛔ není brána.
#   * Na majitelově PC `python -m pytest` ⛔ NEJDE: Python **3.14** × SQLAlchemy
#     (`AssertionError: SQLCoreOperations directly inherits TypingOnly`).
#     ⇒ Pravidlo „pusť sadu před nasazením" bylo **nesplnitelné**.
#
# 🔴 DŮSLEDEK: sada byla ČERVENÁ od 19. do 21. 9. 2026 (3× rollup „zamrzlé
# dnes" + chybějící `id` v `/export/generate`) a **nikdo o tom nevěděl.**
# ⭐⭐ *Červená sada, o které nikdo neví, je horší než žádná sada.*
#
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ CO TAHLE BRÁNA STOJÍ ČASU — a proč se to nepřeskakuje
# ═══════════════════════════════════════════════════════════════════════════
# Odhad (⛔ neměřeno, první běh si to změří sám a zapíše do potvrzenky):
#   instalace balíků ~2 min  +  sada ~8–15 min  ⇒ **10–20 min**.
# `tests/test_migrations.py` sám projede 83 migrací nahoru i dolů (minuty).
#
# ⭐⭐ *Detektor, který otravuje, se za měsíc vypne — a s ním i ta pravá
# kontrola.* Proto brána ⛔ NEŠETŘÍ vynecháváním testů (to je falešná zelená),
# ale **neběží zbytečně dvakrát**:
#
#   🎫 POTVRZENKA `data/test_gate_status.json` — nese COMMIT, na kterém sada
#      běžela, a výsledek. Když je potvrzenka ZELENÁ a je na **týž commit**,
#      co je teď v `HEAD`, brána se ⛔ nepouští znovu a rovnou projde.
#      ⇒ Doporučený postup: `git push` → pustit bránu (a jít si pro kávu) →
#        `deploy-backend.ps1` už sadu **nepouští**, jen si přečte potvrzenku.
#      ⇒ Jeden plný běh na jeden commit. Ať deployuješ jednou, nebo pětkrát.
#   ⛔ Potvrzenka **⛔ nemůže** projít na jiný commit ani po změně kódu —
#      commit je otisk obsahu. Tohle ⛔ není zeslabení brány, je to jen zákaz
#      počítat totéž dvakrát. (Táž logika jako otisk u brány G4 v deployi.)
#
#   ⚡ `--jen-sber` je **rychlá předehra** (~1 min), ⛔ NE náhrada:
#      `pytest --collect-only` chytí celou třídu chyb, která tenhle projekt
#      stála nejvíc času (17 chyb sběru → 10 → 165 chyb běhu, 17. 9.) —
#      chybějící balík nebo adresář, kvůli kterému se sada ⛔ ani nesesbírá.
#      Pouští se automaticky i uvnitř plného běhu, aby se na tohle přišlo
#      za minutu, ⛔ ne za dvanáct.
#      ⛔ Zelený sběr ⛔ NEPÍŠE potvrzenku — nic netvrdí o výsledcích testů.
#
# ⛔ CO SE TU ZÁMĚRNĚ NEDĚLÁ: paralelní běh (`pytest-xdist`). Rozbor je
#    v `docs/BACKLOG.md`: sada sdílí JEDNU test databázi (`glucobite_test`)
#    a `conftest.py` na ní dělá `drop_all`/`create_all` — dva pracovníci by si
#    ji navzájem shodili pod rukama; `test_migrations.py` má navíc vlastní DB
#    s pevným jménem. Zavést paralelizaci ve stejné vlně jako bránu by
#    znamenalo, že u první červené ⛔ nikdo neví, jestli je vadný kód, nebo
#    rozdělení. ⭐ Nejdřív ať brána změří, KOLIK to opravdu trvá.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

# Příprava (test DB, balíky, kopie repa, pozitivní detekce, pojistka na poštu)
# je SPOLEČNÁ s K2 bránou — ⛔ záměrně jen na jednom místě.
_BRANA_KROKU=8
# shellcheck source=_brana-spolecne.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_brana-spolecne.sh"

REZIM=plna
ZNOVU=0
for arg in "$@"; do
  case "$arg" in
    --jen-sber) REZIM=sber ;;
    --znovu)    ZNOVU=1 ;;
    *) echo "⛔ Neznámý přepínač: $arg"; exit 2 ;;
  esac
done

# ═══════════════════════════════════════════════════════════════════════════
# 🔒 ZÁMEK PROTI SOUBĚHU  (U7-6, 15. 10. 2026)
# ═══════════════════════════════════════════════════════════════════════════
# 🪤 12. 10. 2026: brána v deployi zámek nočního běhu ⛔ nebrala ⇒ dvě sady
#    se popraly o JEDNU test DB `glucobite_test` (1. běh G5 před 1.38.0
#    červený, nic nenasazeno — docs/audit-overeni-2026-10-02/
#    DIAGNOZA-G5-1.38.0-2026-10-12.md, docs/CRON-NOCNI-SADA.md).
# ⇒ Teď bere brána STEJNÝ zámek jako `scripts/nightly-full-gate.sh`
#    (stejný soubor, stejná volba místa — ⛔ ne /tmp bez UID, viz
#    scripts/tests/test-zamky.sh):
#    * zámek drží jiný běh (noční sada, druhý deploy, ruční běh) ⇒ brána
#      ⛔ NIC nespustí a HNED skončí kódem 4 se srozumitelnou hláškou
#      (⛔ nečeká; deploy se zastaví dřív, než cokoli změní);
#    * brána běží POD nočním obalem ⇒ obal zámek už drží a předá ho na fd 9
#      (tentýž otevřený soubor) ⇒ `flock -n 9` projde, nic se nečeká;
#    * `flock` chybí nebo zámek nejde založit ⇒ běží bez něj a řekne to.
GB_LOCK_DIR="${GB_LOCK_DIR:-/run/glucobite}"
mkdir -p "$GB_LOCK_DIR" 2>/dev/null || true
if ( : > "$GB_LOCK_DIR/full-gate.lock" ) 2>/dev/null; then
  GATE_LOCK="$GB_LOCK_DIR/full-gate.lock"
else
  GATE_LOCK="${TMPDIR:-/tmp}/glucobite-full-gate.$(id -u).lock"
fi
if command -v flock >/dev/null 2>&1 && ( : > "$GATE_LOCK" ) 2>/dev/null; then
  # fd 9 zděděný od nočního obalu a ukazuje na TENTÝŽ soubor ⇒ nepřeotvírat
  # (nový otevřený soubor by se zablokoval o zámek vlastního rodiče).
  if ! { [ -e /proc/self/fd/9 ] && [ /proc/self/fd/9 -ef "$GATE_LOCK" ]; }; then
    exec 9<"$GATE_LOCK"
  fi
  if ! flock -n 9; then
    echo "════════════════════════════════════════════════════════════════════"
    echo "⛔ ZÁMEK: celá backendová sada UŽ BĚŽÍ v jiném procesu"
    echo "   (noční běh 3:30, jiné nasazení nebo ruční běh) — zámek $GATE_LOCK."
    echo "   Dvě sady naráz by si shodily sdílenou test DB '${TESTDB:-glucobite_test}'."
    echo "   ⇒ Brána ⛔ NIC nespustila. Počkej, až ten běh doběhne, a pusť to znovu."
    echo "════════════════════════════════════════════════════════════════════"
    # ⚠️ Značka pro `scripts/deploy-backend.ps1` — ASCII bez diakritiky.
    echo "@@SADA@@ZAMEK (bezi jiny beh sady)"
    exit 4
  fi
else
  echo "⚠️ Zámek $GATE_LOCK nejde použít (flock chybí nebo nejde zapsat) — běžím bez něj."
fi

POTVRZENKA="$REPO/data/test_gate_status.json"
COMMIT="$(git -C "$REPO" rev-parse HEAD)"
COMMIT_KRATKY="$(git -C "$REPO" rev-parse --short HEAD)"

echo "════════════════════════════════════════════════════════════════════"
echo "🔬 BRÁNA: CELÁ BACKENDOVÁ SADA   commit ${COMMIT_KRATKY}   režim: ${REZIM}"
echo "════════════════════════════════════════════════════════════════════"

# ═══════════════════════════════════════════════════════════════════════════
# 0 · POTVRZENKA — běžel už tenhle commit celý a zeleně?
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ Čte se JEN ZELENÁ potvrzenka na TÝŽ commit. Červená potvrzenka se
# ⛔ nepoužívá k ničemu (kdo opraví kód, změní commit; kdo ho neopraví, má
# nárok na to, aby mu brána spadla znovu — ⛔ ne aby ji přeskočil).
if [ "$REZIM" = "plna" ] && [ "$ZNOVU" = "0" ] && [ -f "$POTVRZENKA" ]; then
  if grep -q "\"commit\": \"${COMMIT}\"" "$POTVRZENKA" \
     && grep -q '"zelena": true' "$POTVRZENKA" \
     && grep -q '"rezim": "plna"' "$POTVRZENKA"; then
    echo
    echo "🎫 Potvrzenka pro commit ${COMMIT_KRATKY} už existuje a je ZELENÁ:"
    sed 's/^/     /' "$POTVRZENKA"
    echo
    echo "✅ Celá sada na TOMHLE commitu už proběhla → bránu ⛔ nepouštím znovu."
    echo "   (Chceš ji přesto? Přepínač --znovu)"
    # ⚠️ Značka pro `scripts/deploy-backend.ps1` — ⭐ ZÁMĚRNĚ v ASCII bez
    # diakritiky: PowerShell 5.1 čte `.ps1` v CP1250 a „ZELENÁ" by se
    # v porovnání rozešlo. Deploy podle ní pozná, co zapsat do evidence.
    echo "@@SADA@@ZELENA (z potvrzenky, commit ${COMMIT_KRATKY})"
    exit 0
  fi
fi

# ═══════════════════════════════════════════════════════════════════════════
# 1–6 · PŘÍPRAVA (společná s K2 bránou)
# ═══════════════════════════════════════════════════════════════════════════
brana_zaloz_testdb
brana_doinstaluj_balicky
brana_zkopiruj_repo
brana_over_cerstvost
brana_doinstaluj_bezove_zavislosti   # K-G5-1: chybejici behove zavislosti docasne do kopie
brana_over_postovni_pojistku

ENVP="$(brana_env)"

# ═══════════════════════════════════════════════════════════════════════════
# 7–8 · BĚH
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ `cd $SRCB` + `python -m pytest` je NOSNÉ: `-m` vloží pracovní adresář na
# začátek `sys.path`, takže `import routers…` vezme kopii z repa, ⛔ ne `/app`.
#
# ⛔ `--noconftest`, `--ignore=`, `-k` ani `-m "not …"` se tu ⛔ NEPOUŽÍVAJÍ.
# ⭐⭐ *Bránu ⛔ nikdy neopravuj tím, že test vypneš.* A `--noconftest` by navíc
# vyřadil vrstvu 1 pojistky proti odchozí poště (conftest maže `SMTP_*`).
#
# `--timeout=300 --timeout-method=thread` — ⛔ NE výchozí `signal`: ta neumí
# přerušit čekání uvnitř céčkového ovladače databáze, a přesně tam se to
# 17. 9. zaseklo (zámek při DROP TABLE, 10+ minut ticha).
# ⭐⭐ *„Nevím, jestli to běží, nebo visí" je nepřijatelný stav.*
_pytest() {
  docker exec "$APP" sh -c "cd $SRCB && $ENVP python -m pytest $*"
}

krok "Spouštím SBĚR testů (~1 min) — chybějící balík/adresář se pozná hned…"
SBER_LOG="$(mktemp)"
set +e
_pytest "tests -q --collect-only -p no:cacheprovider" >"$SBER_LOG" 2>&1
SBER_KOD=$?
set -e
# 🔴🔴 22. 9. 2026 — TENHLE ŘÁDEK TU BYL ŠPATNĚ A ZA ŘÁDKU NIŽ BYLA ✅.
#
# Původně: `grep -cE '^tests/.*::' "$SBER_LOG"`. Jenže `backend/pytest.ini:23`
# má `addopts = -v --tb=short`, takže `--collect-only` vypíše **strom**
# (`<Module …>` / `<Function …>`), ⛔ ne řádky `tests/x.py::test_y`.
# ⇒ Počet byl **vždycky 0** — a skript to hlásil jako *„✅ sesbíráno 0 testů"*.
# 🪤 Totéž číslo by vyšlo, kdyby se sada ⛔ vůbec nesesbírala.
#
# ⭐⭐ *Brána, která měří, jestli se sada sesbírala, a sáma říká „sesbíráno 0"
#    se ✅, je přesně ten falešně zelený detektor, kvůli kterému vznikla.*
# 🪤 A druhá půlka: *„0 chyb sběru"* byl **natvrdo napsáný text** —
#    skript chyby sběru ⛔ nikdy nepočítal. Tvrdil nepřítomnost, aniž se
#    podíval. ⭐⭐ *Každé tvrzení o NEPŘÍTOMNOSTI potřebuje napřed důkaz,
#    že se dívalo na něco neprázdného.*
#
# ✅ Teď se čte **souhrn od pytestu samého** (formát `collected N items`
#    / `N tests collected`), který na `-v`/`-q` ⛔ nezávisí, chyby sběru se
#    **počítají**, a nula je **tvrdý STOP**, ⛔ ne ✅.
# 🪤 I TENHLE PARSER SE NAPOPRVÉ SPLETL (22. 9. 2026, týž den).
# První verze měla `s/^([0-9]+) tests collected/` — jenže pytest ten souhrn
# obálí rovnítky: `==== 3030 tests collected in 4.20s ====` ⇒ kotva `^`
# ⛔ nesedla a počet byl **zase 0**. Odhalilo to až prohnání čtyřmi
# skutečnými tvary výpisu. ⭐⭐ *Parser, který jsem nevyzkoušel na tvaru,
# jaký opravdu přijde, je domněnka — ⛔ ne měřidlo.*
# ✅ Ověřeno na: `collected N items` · `==== N tests collected in … ====` ·
#    `collected N items / 2 errors` · `Interrupted: 3 errors during collection`.
POCET_SEBRANYCH="$(sed -nE 's/.*[^0-9]([0-9]+) items?( |$).*/\1/p; s/.*[^0-9]([0-9]+) tests? collected.*/\1/p; s/^([0-9]+) tests? collected.*/\1/p' "$SBER_LOG" | tail -n 1)"
POCET_SEBRANYCH="${POCET_SEBRANYCH:-0}"
CHYB_SBERU="$(sed -nE 's/.*[^0-9]([0-9]+) errors?([^0-9].*)?$/\1/p; s/^([0-9]+) errors?([^0-9].*)?$/\1/p' "$SBER_LOG" | tail -n 1)"
CHYB_SBERU="${CHYB_SBERU:-0}"
if [ "$SBER_KOD" -ne 0 ]; then
  echo "⛔ SBĚR TESTŮ SELHAL (exit ${SBER_KOD}) — sada se ⛔ ani nesesbírala."
  echo "   ⭐ Tohle skoro nikdy není vada kódu: bývá to chybějící balík"
  echo "     (→ backend/requirements-dev.txt) nebo adresář, který testy"
  echo "     importují. Poslední řádky:"
  tail -30 "$SBER_LOG" | sed 's/^/     /'
  rm -f "$SBER_LOG"
  exit 2
fi
# ⭐ POZITIVNÍ DETEKCE: zelená jen tehdy, když se prokazatelně něco sesbíralo.
# ⛔ Nula ⛔ NENÍ „žádný problém" — je to „nevíme, jestli tu nějaká sada je".
# 📏 Práh je záměrně nízký (100): má chytit „kolaps na nulu / hrstku",
#    ⛔ ne přirůstání sady. Skutečnost 22. 9. 2026 = 3 030.
if [ "$POCET_SEBRANYCH" -lt 100 ]; then
  echo "⛔ SBĚR TVRDÍ, ŽE JE JEN ${POCET_SEBRANYCH} TESTŮ — to je ❔ NEVÍME,"
  echo "   ⛔ ne ✅. Sada má přes tři tisíce. Buď se opravdu nesesbírala,"
  echo "   ⭐ nebo se změnil výpis pytestu a rozpadlo se čtení počtu."
  echo "   🪤 Tohle už se stalo: `addopts = -v` v backend/pytest.ini."
  echo "   Poslední řádky sběru:"
  tail -20 "$SBER_LOG" | sed 's/^/     /'
  rm -f "$SBER_LOG"
  exit 2
fi
if [ "$CHYB_SBERU" -ne 0 ]; then
  echo "⛔ SBĚR MÁ ${CHYB_SBERU} CHYB — přesně ta třída, která nás 17. 9. stála"
  echo "   nejvíc času (17 chyb sběru → 165 chyb běhu). Poslední řádky:"
  tail -30 "$SBER_LOG" | sed 's/^/     /'
  rm -f "$SBER_LOG"
  exit 2
fi
echo "   ✅ sesbíráno ${POCET_SEBRANYCH} testů, ${CHYB_SBERU} chyb sběru."
rm -f "$SBER_LOG"

if [ "$REZIM" = "sber" ]; then
  echo
  echo "ℹ️  Režim --jen-sber: testy se ⛔ NEPOUŠTĚLY, potvrzenka se ⛔ NEPÍŠE."
  echo "   ⭐ Zelený sběr říká jen to, že se sada dá spustit — ⛔ nic o výsledcích."
  exit 0
fi

echo
krok "Spouštím CELOU sadu (tests/ — ⛔ žádný výběr souborů)…"
echo "  Odhad 8–15 min. ⚠️ MLČÍ jen zdánlivě — tečky"
echo "  a procenta chodí průběžně. ⛔ Neukončuj to Ctrl+C:"
echo "  přerušení v teardownu umí nechat test DB bez schématu a příští běh"
echo "  pak vysype stovky chyb, které ⛔ NEJSOU nález (past ze 17. 9. 2026)."
echo

ZACATEK=$(date +%s)
BEH_LOG="$(mktemp)"
set +e
_pytest "tests -q -p no:cacheprovider --timeout=300 --timeout-method=thread \
         --durations=15 -rf --tb=line" 2>&1 | tee "$BEH_LOG"
KOD=${PIPESTATUS[0]}
set -e
TRVALO=$(( $(date +%s) - ZACATEK ))

# ═══════════════════════════════════════════════════════════════════════════
# VÝSLEDEK — ⭐ počet A JMÉNA, ⛔ ne jen návratový kód
# ═══════════════════════════════════════════════════════════════════════════
# 🪤 Souhrnný řádek pytestu se parsuje JEN kvůli číslům do potvrzenky.
# ⛔ O tom, jestli je brána zelená, rozhoduje **výhradně návratový kód** —
# text se dá rozbít změnou verze pytestu, návratový kód ⛔ ne.
SOUHRN="$(grep -E '^(=+ )?[0-9]+ (passed|failed|error)' "$BEH_LOG" | tail -1 || true)"
_cislo() { echo "$SOUHRN" | grep -oE "[0-9]+ $1" | head -1 | grep -oE '^[0-9]+' || echo 0; }
PROSLO="$(_cislo passed)"; PADLO="$(_cislo failed)"
CHYB="$(_cislo error)";    PRESKOCENO="$(_cislo skipped)"
CERVENE="$(grep -E '^(FAILED|ERROR) ' "$BEH_LOG" | sed 's/ - .*//' | sort -u || true)"

echo
echo "════════════════════════════════════════════════════════════════════"
if [ "$KOD" -eq 0 ]; then
  echo "✅ CELÁ SADA JE ZELENÁ  ·  ${PROSLO} prošlo, ${PRESKOCENO} přeskočeno"
  echo "   commit ${COMMIT_KRATKY}  ·  trvalo $((TRVALO / 60)) min $((TRVALO % 60)) s"
  # ⚠️ Značka pro deploy — ⭐ ZÁMĚRNĚ ASCII, viz komentář u potvrzenky výš.
  echo "@@SADA@@ZELENA proslo=${PROSLO} preskoceno=${PRESKOCENO} trvalo_s=${TRVALO}"
  ZELENA=true
else
  echo "🔴 SADA JE ČERVENÁ  ·  ${PADLO} padlo, ${CHYB} chyb, ${PROSLO} prošlo"
  echo "   commit ${COMMIT_KRATKY}  ·  trvalo $((TRVALO / 60)) min $((TRVALO % 60)) s"
  echo "@@SADA@@CERVENA padlo=${PADLO} chyb=${CHYB} trvalo_s=${TRVALO}"
  echo
  echo "   JMENOVITĚ:"
  echo "$CERVENE" | sed 's/^/     /'
  echo
  # ══════════════════════════════════════════════════════════════════════
  # 🔴 23. 9. 2026 — DŮVOD, ⛔ NE JEN JMÉNO
  # ══════════════════════════════════════════════════════════════════════
  # Brána do dneška vypsala jen JMÉNA padlých testů. Ta zastavila deploy
  # správně — jenže „proč" zůstalo v logu na serveru a člověk u PC
  # ⛔ neměl z čeho opravovat. Výsledek: půl hodiny hádání se zdrojovým
  # kódem místo přečtení jedné řádky.
  #
  # ⭐⭐ Brána, která řekne ŽE je něco špatně, ale ⛔ ne CO, posílá člověka
  #     hádat. A hádání je přesně to, co tenhle projekt lovil jinde.
  #
  # ⭐ Vypisuje se sekce FAILURES z pytest výstupu, ořezaná na rozumnou
  #   délku — celý log zůstává na serveru (cesta je vypsaná níž).
  echo "   PROČ (sekce FAILURES, zkráceně):"
  echo "   ──────────────────────────────────────────────────────────────"
  # `-a` = nevynechávat řádky, `/=== FAILURES/,/=== short test summary/`
  # je přesně ta část, kde pytest píše assert + hodnoty.
  sed -n '/=\+ FAILURES \+=\+/,/=\+ \(short test summary\|warnings summary\) \+=\+/p' "$BEH_LOG" \
    | grep -vE '^\s*$' \
    | head -n 120 \
    | sed 's/^/     /' \
    || echo "     ❔ NEVÍME — sekce FAILURES se v logu nenašla."
  echo "   ──────────────────────────────────────────────────────────────"
  echo "   ⭐ Celý výstup: $BEH_LOG  (na serveru)"
  echo
  echo "   ⛔ NASAZOVAT SE TO NEMÁ. A ⛔ neopravuj to přeskočením testu —"
  echo "   ⭐ červená sada je informace, ⛔ ne překážka."
  ZELENA=false
fi
echo "════════════════════════════════════════════════════════════════════"
echo
echo "⏱️  Patnáct nejpomalejších (pro rozhodnutí o paralelizaci — ⭐ podle"
echo "    naměřeného, ⛔ ne podle odhadu):"
grep -A 16 'slowest .* durations' "$BEH_LOG" | tail -16 | sed 's/^/    /' || true

# ═══════════════════════════════════════════════════════════════════════════
# POTVRZENKA — ⭐ aby se o výsledku dalo dozvědět i bez čtení obrazovky
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ Zapisuje se i ČERVENÁ. *Pojistka, která zná svou chybu a mlčí o ní,
# vypadá jako „zatím nic".* (Táž chyba jako u záloh na NAS, 21. 9. 2026.)
_json_seznam() {
  # ⚠️ Ručně, ⛔ bez `jq`: ten v základní instalaci NUCu být nemusí a brána
  # ⛔ nesmí padnout na nástroji, který s testy nesouvisí.
  if [ -z "$CERVENE" ]; then echo "[]"; return; fi
  local radek prvni=1
  echo "["
  while IFS= read -r radek; do
    [ -z "$radek" ] && continue
    if [ "$prvni" = "1" ]; then prvni=0; else echo ","; fi
    printf '    "%s"' "$radek"
  done <<< "$CERVENE"
  echo
  echo "  ]"
}
NOVA="$(cat <<JSON
{
  "kdo": "docker/run-full-gate.sh",
  "kdy": "$(date --iso-8601=seconds)",
  "commit": "${COMMIT}",
  "rezim": "plna",
  "zelena": ${ZELENA},
  "navratovy_kod": ${KOD},
  "proslo": ${PROSLO},
  "padlo": ${PADLO},
  "chyb": ${CHYB},
  "preskoceno": ${PRESKOCENO},
  "sesbirano": ${POCET_SEBRANYCH},
  "trvalo_s": ${TRVALO},
  "cervene": $(_json_seznam)
}
JSON
)"

if [ -w "$POTVRZENKA" ] || { [ ! -e "$POTVRZENKA" ] && [ -w "$(dirname "$POTVRZENKA")" ]; }; then
  printf '%s\n' "$NOVA" > "$POTVRZENKA"
  echo "🎫 Potvrzenka zapsána: ${POTVRZENKA}"
else
  # ⚠️ ⛔ ZÁMĚRNĚ se kvůli tomu nezastavuje: verdikt brány je NÁVRATOVÝ KÓD,
  # potvrzenka je pohodlí navíc. Ale musí být SLYŠET, že chybí — jinak by se
  # brána tvářila, že si výsledek pamatuje, a ⛔ nepamatovala by si nic.
  echo "⚠️  Potvrzenku ⛔ NEJDE zapsat: ${POTVRZENKA}"
  echo "    (adresář data/ vlastní kontejner 100:101 — skript si tam soubor"
  echo "     sám založit nemůže; táž past jako u ostatních potvrzenek)"
  echo "    Jednorázově v PuTTY:"
  echo "      cd ${REPO} && sudo touch data/test_gate_status.json \\"
  # F0 D (majitel 3. 11. 2026): uzivatel z prostredi, ne jmeno natvrdo.
  # Vlastnik repa = provozni uzivatel serveru (u majitele stejny jako drive);
  # bez `stat` (jiny system) zbyva uzivatel, pod kterym brana bezi.
  _GB_VLASTNIK="$(stat -c '%U:%G' "${REPO}" 2>/dev/null || echo "$(id -un):$(id -gn)")"
  echo "        && sudo chown ${_GB_VLASTNIK} data/test_gate_status.json \\"
  echo "        && sudo chmod 644 data/test_gate_status.json"
  echo "    Bez ní brána poběží při každém nasazení znovu (⛔ nic se neztratí,"
  echo "    jen to trvá)."
fi

# 🔴 2026-09-26 (V5-A / OPS08): tady bylo bezpodmínečné `rm -f "$BEH_LOG"` —
# červená sada vypsala „⭐ Celý výstup: /tmp/tmp.XXXX (na serveru)" a o dva
# řádky níž ten soubor SMAZALA. Kdo šel podle hlášky, našel prázdno.
# ⇒ Zelená: log pryč (nic v něm nechybí). Červená: log ZŮSTÁVÁ (jen pro
#    vlastníka, chmod 600) a cesta se vypíše znovu. ⚠️ /tmp ⛔ není archiv —
#    přežije do restartu serveru / úklidu /tmp; kdo ho chce trvale, zkopíruje si ho.
if [ "$KOD" -eq 0 ]; then
  rm -f "$BEH_LOG"
else
  chmod 600 "$BEH_LOG" 2>/dev/null || true
  echo "📄 Log červeného běhu PONECHÁN: $BEH_LOG  (na serveru; /tmp přežije jen do restartu)"
fi
echo
echo "ℹ️  Úklid: kopie zůstává v ${SRC} uvnitř kontejneru (v /app se ⛔ nic nezměnilo)."
echo "   Smazat:  docker exec -u root ${APP} rm -rf ${SRC}"
exit "$KOD"
