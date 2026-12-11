#!/usr/bin/env bash
# =============================================================================
# deploy/stehovani/over.sh - KONTROLA serveru po prestehovani (RUN7-HOST,
# 4. 11. 2026). Spousti ho rozbal.sh sam; jde pustit i kdykoli pozdeji:
#     bash deploy/stehovani/over.sh ~/.local/state/glucobite-stehovani/posledni-MANIFEST.txt
#     bash deploy/stehovani/over.sh <manifest> --prihlaseni SOUBOR   (jen zkousky)
#     bash deploy/stehovani/over.sh --bez-manifestu   (po obnove z denni zalohy - K3 se preskoci,
#                                                     obnov_ze_zalohy.sh porovna pocty sam)
#
# Co overi (kazdy bod OK / CHYBA):
#   K1 backend odpovida (/api/health/live a /api/health)
#   K2 schema = head noveho kodu (alembic_version)
#   K3 klicove tabulky: pocet radku >= manifest (= nic neubylo; pribyt muze,
#      kdyz po startu dorazila nova mereni z Dexcom/Libre)
#   K4 sifrovana pole a soubory jdou rozsifrovat (stejne klice jako na starem serveru)
#   K5 alarmove cesty odpovidaji: bez prihlaseni 401 (zive, chranene)
#   K6 prihlaseni funguje + s tokenem: CGM, /alerts/proactive, /notifications/log = 200
#      (e-mail a heslo zadas v terminalu; Enter = preskocit)
# ⛔ Nic tajneho se nevypisuje (heslo jde do curl pres stdin, token jen v pameti).
# Navratovy kod: 0 vse OK, 1 aspon jedna CHYBA, 2 bez chyb, ale K6 preskoceno (neovereno vse).
# =============================================================================
. "$(dirname "${BASH_SOURCE[0]}")/spolecne.sh"

MANIFEST="${GB_STAV_DIR}/posledni-MANIFEST.txt"
PRIHLASENI=""
BEZ_MANIFESTU=ne
while [ $# -gt 0 ]; do
    case "$1" in
        --bez-manifestu) BEZ_MANIFESTU=ano ;;
        --prihlaseni) shift; PRIHLASENI="${1:?--prihlaseni chce soubor}" ;;
        -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
        *) MANIFEST="$1" ;;
    esac
    shift
done
[ "$BEZ_MANIFESTU" = ano ] || [ -f "$MANIFEST" ] || stop "neni manifest $MANIFEST (po obnove z denni zalohy: --bez-manifestu)."

CHYB=0
chyba() { printf '[stehovani] CHYBA  %s\n' "$*" >&2; CHYB=$((CHYB + 1)); }
API="http://localhost:8765"
curl_in() { dc exec -T "$GB_SVC_BACKEND" curl -s "$@"; }

info "== K1 backend odpovida =="
for cesta in /api/health/live /api/health; do
    kod="$(curl_in -o /dev/null -w '%{http_code}' "$API$cesta" | tr -d '\r')"
    if [ "$kod" = 200 ]; then ok "$cesta -> 200"; else chyba "$cesta -> $kod"; fi
done

info "== K2 schema =="
DB_REV="$(echo 'SELECT version_num FROM alembic_version;' | db_sql | tr -d '\r' | head -1)"
HEADS="$(backend_exec_py "$(cat "$_ST_DIR/pomocnik.py")" revize "$DB_REV" | tr -d '\r' | grep '^heads=' | cut -d= -f2)"
if [ -n "$DB_REV" ] && [ "$DB_REV" = "$HEADS" ]; then
    if [ "$BEZ_MANIFESTU" = ano ]; then ok "alembic $DB_REV = head kodu"
    else ok "alembic $DB_REV = head kodu (v baliku bylo $(manifest_hodnota "$MANIFEST" zdroj_alembic))"; fi
else
    chyba "alembic v DB '$DB_REV', head kodu '$HEADS'"
fi

info "== K3 klicove tabulky (nic nesmi ubyt) =="
if [ "$BEZ_MANIFESTU" = ano ]; then
    info "   K3 preskoceno (bez manifestu; po obnove z denni zalohy porovnava pocty obnov_ze_zalohy.sh)"
else
# K7-28 (Den D, 5. 11. 2026): docasny soubor pres mktemp + trap (uklidi se i pri preruseni / chybe)
POCTY="$(mktemp "${TMPDIR:-/tmp}/gb-over-pocty.XXXXXX")" || stop "nejde vytvorit docasny soubor."
trap 'rm -f "$POCTY"' EXIT
echo "$SQL_POCTY" | db_sql | tr -d '\r' > "$POCTY"
for t in $GB_KLICOVE_TABULKY; do
    n="$(manifest_hodnota "$MANIFEST" "pocet.$t")"
    [ -n "$n" ] || continue
    m="$(awk -F'\t' -v t="$t" '$1==t {print $2}' "$POCTY")"
    if [ -z "$m" ]; then chyba "$t: tabulka chybi"
    elif [ "$m" -eq "$n" ]; then ok "$t: $m = $n"
    elif [ "$m" -gt "$n" ]; then ok "$t: $m (v baliku $n, +$((m - n)) novych po startu)"
    else chyba "$t: $m < $n v baliku (data UBYLA)"
    fi
done
rm -f "$POCTY"
fi

info "== K4 sifrovana data jdou precist =="
if backend_exec_py "$(cat "$_ST_DIR/over_sifrovani.py")" | tr -d '\r' | sed 's/^/[stehovani]    /'; then
    ok "vse sifrovane se rozsifrovalo"
else
    chyba "neco sifrovaneho NEJDE rozsifrovat - spatny/chybejici klic v .env (⛔ nic nerotuj, vezmi klic z baliku / ze zalohy klicu)"
fi

info "== K5 alarmove cesty bez prihlaseni =="
for cesta in /api/v1/glucose/readings/ /api/v1/alerts/proactive /api/v1/notifications/log; do
    kod="$(curl_in -o /dev/null -w '%{http_code}' "$API$cesta" | tr -d '\r')"
    if [ "$kod" = 401 ] || [ "$kod" = 403 ]; then ok "$cesta -> $kod (zive, chranene)"; else chyba "$cesta -> $kod"; fi
done

info "== K6 prihlaseni a alarmove cesty s tokenem =="
EMAIL=""; HESLO=""; K6_PRESKOCENO=ne
if [ -n "$PRIHLASENI" ]; then
    { IFS= read -r EMAIL; IFS= read -r HESLO; } < "$PRIHLASENI" || true
elif ma_terminal; then  # RUN8 A8: bez terminalu (docker exec bez -t, cron) K6 preskocit, ne spadnout
    printf 'E-mail uctu pro zkousku prihlaseni (Enter = preskocit): ' > /dev/tty
    IFS= read -r EMAIL < /dev/tty || true
    if [ -n "$EMAIL" ]; then
        printf 'Heslo (neukazuje se): ' > /dev/tty; IFS= read -rs HESLO < /dev/tty || true; printf '\n' > /dev/tty
    fi
fi
if [ -z "$EMAIL" ]; then
    varuj "K6 preskoceno (bez e-mailu). Prihlas se pak v appce."
    K6_PRESKOCENO=ano
else
    json_esc() { local s="${1//\\/\\\\}"; s="${s//\"/\\\"}"; printf '%s' "$s"; }
    ODPOVED="$(printf '{"email":"%s","password":"%s"}' "$(json_esc "$EMAIL")" "$(json_esc "$HESLO")" \
        | curl_in -H 'Content-Type: application/json' --data-binary @- -w '\n%{http_code}' "$API/api/v1/auth/login" | tr -d '\r')"
    HESLO=""
    KOD="$(printf '%s\n' "$ODPOVED" | tail -1)"
    TOKEN="$(printf '%s\n' "$ODPOVED" | head -n -1 | sed -n 's/.*"access_token" *: *"\([^"]*\)".*/\1/p')"
    if [ "$KOD" = 200 ] && [ -n "$TOKEN" ]; then
        ok "prihlaseni -> 200 (token se nevypisuje)"
        for cesta in "/api/v1/glucose/readings/?limit=5" /api/v1/alerts/proactive /api/v1/notifications/log; do
            kod="$(printf 'Authorization: Bearer %s\n' "$TOKEN" | curl_in -H @- -o /dev/null -w '%{http_code}' "$API$cesta" | tr -d '\r')"
            if [ "$kod" = 200 ]; then ok "$cesta -> 200"; else chyba "$cesta -> $kod"; fi
        done
    else
        chyba "prihlaseni -> $KOD (spatne heslo? nebo klic JWT / data)"
    fi
    TOKEN=""
fi

echo
if [ "$CHYB" = 0 ] && [ "$K6_PRESKOCENO" = ano ]; then
    # K7-28: bez K6 (prihlaseni + alarmove cesty s tokenem) neni overeno vse => ne "VSE V PORADKU"
    varuj "K1-K5 OK, ale K6 (prihlaseni a alarmove cesty s tokenem) PRESKOCENO - neni overeno vse."
    varuj "Pust znovu a zadej e-mail, nebo se prihlas v appce a over alarmy."
    exit 2
fi
if [ "$CHYB" = 0 ]; then
    ok "VSE V PORADKU - server je prestehovany."
    exit 0
fi
printf '[stehovani] CHYB: %s - server NEPOUZIVEJ, dokud je neopravis (stary server nech zatim byt).\n' "$CHYB" >&2
exit 1
