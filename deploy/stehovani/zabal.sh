#!/usr/bin/env bash
# =============================================================================
# deploy/stehovani/zabal.sh - ZABALI GlucoBite server do jednoho SIFROVANEHO
# baliku pro prestehovani na jiny server (RUN7-HOST, 4. 11. 2026).
#
# Spoustej NA STAREM serveru, z korene repa:
#     bash deploy/stehovani/zabal.sh
#     bash deploy/stehovani/zabal.sh --nechat-zastaveny   (pri ostrem prechodu)
#     bash deploy/stehovani/zabal.sh --vystup /mnt/usb
#
# Co do baliku patri:
#   db.dump      pg_dump -Fc (vlastni format, overeny pg_restore --list)
#   data.tar     cela /app/data backendu (uploads, model-registry, denik odvolani...)
#   env/root.env .env backendu - VCETNE sifrovacich klicu (⛔ nikdy nerotovat)
#   env/compose.env  jen kdyz compose cte jiny .env (GB_COMPOSE_ENV)
#   dohled.tar   secrety dohledu ($GB_DASHBOARD_DIR, vc. dashboard.env), kdyz jsou
#   MANIFEST.txt verze backendu, alembic, pocty radku vsech tabulek (bez tajemstvi)
#   SHA256SUMS   kontrolni soucty vseho vyse
# Cely balik = tar | gpg --symmetric (AES-256, heslo zadas ty, 2x, bez echa).
#
# Konzistence: backend se na dobu dumpu ZASTAVI (zadne zapisy, pollery stoji),
# databaze bezi dal. Po zabaleni se backend zase pusti - krome --nechat-zastaveny
# (to pouzij pri ostrem prechodu, aby na starem serveru nevznikla data, ktera
# uz se do baliku nedostanou).
#
# Navratove kody: 0 hotovo, 1 chyba (nic se nezmenilo krome docasne zastaveneho
# backendu, ktery se vrati).
# =============================================================================
. "$(dirname "${BASH_SOURCE[0]}")/spolecne.sh"

VYSTUP_DIR="${HOME}"
NECHAT_ZASTAVENY=ne
while [ $# -gt 0 ]; do
    case "$1" in
        --nechat-zastaveny) NECHAT_ZASTAVENY=ano ;;
        --vystup) shift; VYSTUP_DIR="${1:?--vystup chce slozku}" ;;
        -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
        *) stop "neznamy prepinac '$1' (zkus --help)" ;;
    esac
    shift
done

potrebuji docker gpg tar sha256sum
[ -f "$GB_COMPOSE_FILE" ] || stop "neni compose soubor $GB_COMPOSE_FILE (nastav GB_COMPOSE_FILE)."
[ -f "$GB_ENV_FILE" ] || stop "neni .env backendu $GB_ENV_FILE (nastav GB_ENV_FILE)."
[ -d "$VYSTUP_DIR" ] || stop "vystupni slozka $VYSTUP_DIR neexistuje."

info "== 1/8 kontrola =="
dc config --services >/dev/null || stop "docker compose neumi precist $GB_COMPOSE_FILE."
dc config --services | grep -qx "$GB_SVC_BACKEND" || stop "v compose neni sluzba backendu '$GB_SVC_BACKEND' (GB_SVC_BACKEND)."
dc config --services | grep -qx "$GB_SVC_DB" || stop "v compose neni sluzba databaze '$GB_SVC_DB' (GB_SVC_DB)."
db_sh 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' || stop "databaze nebezi (spust: docker compose up -d $GB_SVC_DB)."

POCET_KLICU=0
for k in $GB_SIFROVACI_KLICE; do
    s="$(env_ma_klic "$GB_ENV_FILE" "$k")"
    info "   v .env je $k: $s"
    [ "$s" = ano ] && POCET_KLICU=$((POCET_KLICU + 1))
done
[ "$POCET_KLICU" -gt 0 ] || varuj "v .env neni zadny sifrovaci klic - sifrovana pole (Dexcom/Libre/Garmin) na novem serveru nepujdou precist."

priprav_work
trap 'uklid_work' EXIT
BALIK="$WORK/balik"
mkdir -p "$BALIK/env"

nacti_heslo dvakrat

info "== 2/8 verze kodu =="
VERZE="$(backend_py "$PY_VERZE_BACKENDU" | tr -d '\r' | tail -1)"
[ -n "$VERZE" ] || stop "nepodarilo se zjistit verzi backendu."
ok "backend $VERZE"

info "== 3/8 zastavuji backend (konzistentni snimek) =="
BACKEND_ZASTAVEN=ne
vrat_backend() {
    # Pri chybe (rc != 0) se backend vraci VZDY, i s --nechat-zastaveny.
    local rc="${1:-0}"
    if [ "$BACKEND_ZASTAVEN" = ano ] && { [ "$NECHAT_ZASTAVENY" = ne ] || [ "$rc" != 0 ]; }; then
        info "poustim backend zpatky..."
        dc start "$GB_SVC_BACKEND" >/dev/null 2>&1 || varuj "backend se nepodarilo pustit - spust: docker compose start $GB_SVC_BACKEND"
    fi
}
trap 'rc=$?; vrat_backend "$rc"; uklid_work' EXIT
dc stop "$GB_SVC_BACKEND" >/dev/null
BACKEND_ZASTAVEN=ano
ok "backend stoji (databaze bezi)"

info "== 4/8 schema a pocty radku =="
ALEMBIC="$(echo 'SELECT version_num FROM alembic_version;' | db_sql | tr -d '\r' | head -1)"
[ -n "$ALEMBIC" ] || stop "v databazi neni alembic_version - je to opravdu GlucoBite?"
echo "$SQL_POCTY" | db_sql | tr -d '\r' > "$WORK/pocty.tsv"
[ -s "$WORK/pocty.tsv" ] || stop "nepodarilo se spocitat radky tabulek."
ok "alembic $ALEMBIC, tabulek $(wc -l < "$WORK/pocty.tsv" | tr -d ' ')"

info "== 5/8 databaze (pg_dump -Fc) =="
db_sh 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-privileges' > "$BALIK/db.dump" \
    || stop "pg_dump selhal."
db_sh 'pg_restore --list' < "$BALIK/db.dump" > "$WORK/dump.list" 2>/dev/null \
    || stop "dump nejde precist (pg_restore --list) - je poskozeny."
grep -q 'TABLE DATA public alembic_version' "$WORK/dump.list" || stop "v dumpu chybi data tabulky alembic_version."
ok "db.dump $(du -h "$BALIK/db.dump" | cut -f1)"

info "== 6/8 soubory (/app/data, .env, dohled) =="
dc run --rm --no-deps -T --entrypoint tar "$GB_SVC_BACKEND" -cf - -C /app/data . > "$BALIK/data.tar" \
    || stop "zabaleni /app/data selhalo."
tar -tf "$BALIK/data.tar" > "$WORK/data.list" || stop "data.tar nejde precist."
ok "data.tar $(du -h "$BALIK/data.tar" | cut -f1), polozek $(wc -l < "$WORK/data.list" | tr -d ' ')"

cp "$GB_ENV_FILE" "$BALIK/env/root.env"
MA_COMPOSE_ENV=ne
if [ "$GB_COMPOSE_ENV" != "-" ] && [ -n "$GB_COMPOSE_ENV" ] && [ -f "$GB_COMPOSE_ENV" ] \
   && ! cmp -s "$GB_COMPOSE_ENV" "$GB_ENV_FILE"; then
    cp "$GB_COMPOSE_ENV" "$BALIK/env/compose.env"
    MA_COMPOSE_ENV=ano
fi
MA_DOHLED=ne
if [ -d "$GB_DASHBOARD_DIR" ]; then
    tar -cf "$BALIK/dohled.tar" -C "$GB_DASHBOARD_DIR" .
    MA_DOHLED=ano
    if [ "${GB_DASHBOARD_DIR_ZADANA:-ne}" = ne ] && [ "${GB_DASHBOARD_DIR_POCET:-0}" -gt 1 ]; then
        varuj "secrety dohledu jsou na DVOU mistech (nebo vic) - pribalil jsem $GB_DASHBOARD_DIR. Je-li spravna jina, spust znovu s GB_DASHBOARD_DIR=..."
    fi
else
    # K7-20 / K7-38: chybejici secrety = ztraceny webhook / klic dohledu => nahlas, ne potichu "dohled: ne"
    varuj "secrety dohledu jsem nenasel (GB_DOHLED_SECRETS=${GB_DASHBOARD_DIR_VYCHOZI_3:-nenastaveno}, $GB_DASHBOARD_DIR_VYCHOZI_1 ani $GB_DASHBOARD_DIR_VYCHOZI_2) - dohled se NEstehuje. Lezi-li jinde: GB_DASHBOARD_DIR=..."
fi
ok ".env pribalen (hodnoty se nevypisuji); compose.env: $MA_COMPOSE_ENV; dohled: $MA_DOHLED"

info "== 7/8 manifest a kontrolni soucty =="
{
    echo "format=$GB_STEHOVANI_FORMAT"
    echo "vytvoreno=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "zdroj_backend_verze=$VERZE"
    echo "zdroj_alembic=$ALEMBIC"
    echo "ma_compose_env=$MA_COMPOSE_ENV"
    echo "ma_dohled=$MA_DOHLED"
    [ "$MA_DOHLED" = ano ] && echo "dohled_misto=$(dohled_misto_z_cesty "$GB_DASHBOARD_DIR")"
    for k in $GB_SIFROVACI_KLICE; do echo "klic.$k=$(env_ma_klic "$GB_ENV_FILE" "$k")"; done
    while IFS="$(printf '\t')" read -r t n; do
        [ -n "$t" ] && echo "pocet.$t=$n"
    done < "$WORK/pocty.tsv"
} > "$BALIK/MANIFEST.txt"
( cd "$BALIK" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | sed 's|^\./||' | xargs sha256sum > SHA256SUMS )
ok "manifest: $(grep -c '^pocet\.' "$BALIK/MANIFEST.txt") tabulek, $(wc -l < "$BALIK/SHA256SUMS" | tr -d ' ') souboru"

info "== 8/8 sifrovani (gpg AES-256) =="
JMENO="glucobite-stehovani-$(date +%Y%m%d-%H%M%S).gbmove"
CIL="$VYSTUP_DIR/$JMENO"
tar -cf - -C "$WORK" balik | gpg_zasifruj > "$CIL.part" || { rm -f "$CIL.part"; stop "sifrovani selhalo."; }
# Zkouska: rozsifrovat a precist cely balik (heslo sedi, integrita gpg i tar).
gpg_rozsifruj < "$CIL.part" | tar -tf - > "$WORK/kontrola.list" \
    || { rm -f "$CIL.part"; stop "zkusebni rozsifrovani selhalo - balik NEPOUZIVEJ."; }
grep -q 'balik/MANIFEST.txt' "$WORK/kontrola.list" || { rm -f "$CIL.part"; stop "v zasifrovanem baliku chybi manifest."; }
mv "$CIL.part" "$CIL"
SOUCET="$(sha256sum "$CIL" | cut -d' ' -f1)"
printf '%s  %s\n' "$SOUCET" "$JMENO" > "$CIL.sha256"
GB_HESLO=""

vrat_backend
BACKEND_ZASTAVEN=ne
echo
ok "HOTOVO: $CIL ($(du -h "$CIL" | cut -f1))"
info "   SHA-256 baliku: $SOUCET  (i v $CIL.sha256)"
info "   backend $VERZE, alembic $ALEMBIC"
if [ "$NECHAT_ZASTAVENY" = ano ]; then
    varuj "backend na STAREM serveru zustal ZASTAVENY (--nechat-zastaveny). Nove hodnoty uz jdou jen na novy server."
fi
info "   Dal: prenes balik na novy server a spust tam: bash deploy/stehovani/rozbal.sh <balik>"
info "   ⛔ Balik obsahuje sifrovaci klice - neposilej ho e-mailem ani do chatu; po prestehovani ho smaz."
