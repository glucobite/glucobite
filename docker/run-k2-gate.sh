#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# K2 IZOLAČNÍ BRÁNA — multi-user izolace + registrace (severka, kapitola K2)
#
# Spustí ÚTOČNÉ testy, které DOKAZUJÍ, že se dva uživatelé navzájem nevidí
# (a že nikdo nepodstrčí cizí data), + registrační a consentové testy. Vše
# proti DOČASNÉ test databázi `glucobite_test` — reálná data (glucobite) se
# NEDOTKNOU.
#
# Použití (na serveru):   bash ${GB_HOME}/docker/run-k2-gate.sh
#   (${GB_HOME} = složka repa na serveru, kde běží docker compose)
#
# Bezpečné: test DB je oddělená, schéma se staví z ORM a testy běží v SAVEPOINTu
# (rollback). Instalace pytestu do kontejneru je dočasná (zmizí při rebuildu).
#
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️⚠️ TOHLE JE VÝBĚR 10 SOUBORŮ, ⛔ NE CELÁ SADA — a je to ZÁMĚR
# ═══════════════════════════════════════════════════════════════════════════
# K2 brána odpovídá na JEDNU otázku: *„nevidí jeden uživatel na data druhého?"*
# Je proto krátká (~201 testů) a dá se pustit kdykoli, i několikrát za den.
#
# 🔴 Co ⛔ NEDĚLÁ: neřekne ti, jestli je v pořádku **zbytek backendu**. Přesně
# tenhle omyl stál 19.–21. 9. 2026 tři dny červené sady, o které nikdo nevěděl
# (K2 svítila zeleně — a měřila něco jiného).
# ⇒ ⭐ **Celou sadu pouští `docker/run-full-gate.sh`** a pouští ji i deploy.
#    ⛔ Do TOHOTO skriptu se další soubory ⛔ nedopisují — od toho je ta druhá
#    brána. Výběr níž se mění jen tehdy, když přibude test NA IZOLACI.
#
# ⭐⭐ Příprava (test DB, balíky, kopie repa, pozitivní detekce, pojistka proti
# odchozí poště) je v `docker/_brana-spolecne.sh` — SPOLEČNÁ s plnou bránou.
# Tam jsou i všechny komentáře „proč" (ruční seznamy balíků, tvar kopie,
# `git archive`, 4 záplaty za jedno dopoledne 17. 9. 2026).
# ⛔ Nekopíruj tu přípravu sem zpátky: *dva seznamy téhož se vždycky rozejdou.*
#
# ⚠️ Brána neprokazuje bezpečnost kódu, který v kontejneru BĚŽÍ — prokazuje ji
#    pro kód v repu. Po zelené bráně musí přijít deploy, jinak to nic neznamená.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

_BRANA_KROKU=7
# shellcheck source=_brana-spolecne.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_brana-spolecne.sh"

brana_zaloz_testdb
brana_doinstaluj_balicky
brana_zkopiruj_repo
brana_over_cerstvost
brana_doinstaluj_bezove_zavislosti   # K-G5-1: chybejici behove zavislosti docasne do kopie
brana_over_postovni_pojistku

krok "Spouštím izolační + registrační bránu…"
echo
# ⚠️ `cd $SRCB` + `python -m pytest` je NOSNÉ: `-m` vloží pracovní adresář na
# začátek `sys.path`, takže `import routers…` vezme kopii z repa, ne `/app`.
docker exec "$APP" sh -c \
  "cd $SRCB && $(brana_env) \
   python -m pytest \
     tests/test_multiuser_isolation.py \
     tests/test_registration.py \
     tests/test_d11_safety_gates_2026_10_28.py \
     tests/test_consent_acceptance.py \
     tests/test_deid_dataset.py \
     tests/test_study_mode.py \
     tests/test_study_summary.py \
     tests/test_patient_ops_2026_08.py \
     tests/test_sync_change_feed_v2_2026_08.py \
     tests/test_account_delete_stepup_2026_07.py \
     -v -p no:cacheprovider"

echo
echo "✅ Pokud výše svítí jen PASSED (0 failed) → K2 izolační brána je ZELENÁ."
echo "   Jakýkoli FAILED = reálný únik mezi účty → NEZAPÍNAT registraci, nahlásit."
echo
echo "⚠️  A ⛔ neplést si to s tím, že je v pořádku backend: tohle je 10 souborů."
echo "   Celá sada:  bash ${REPO}/docker/run-full-gate.sh"
echo
echo "ℹ️  Úklid: kopie zůstává v ${SRC} uvnitř kontejneru (nic v /app se nezměnilo)."
echo "   Smazat ji lze:  docker exec -u root ${APP} rm -rf ${SRC}"
