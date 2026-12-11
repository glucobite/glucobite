#!/usr/bin/env bash
# =============================================================================
# deploy/stehovani/rozbal.sh - OBNOVI GlucoBite ze sifrovaneho baliku
# (zabal.sh) na NOVEM serveru (RUN7-HOST, 4. 11. 2026).
#
# ⛔ Tohle NENI scripts/restore.sh (ten se nepouziva). Samostatny nastroj.
#
# Spoustej NA NOVEM serveru, z korene repa (git klon stejne nebo novejsi verze):
#     bash deploy/stehovani/rozbal.sh ~/glucobite-stehovani-XXXX.gbmove
#
# Prepinace:
#   --prepsat-db   novy server UZ MA uzivatele / data => smaz je a nahrad balikem
#                  (pred smazanim se ulozi pojistka do $GB_STAV_DIR)
#   --bez-startu   jen obnovit, backend nespoustet (a nespoustet over.sh)
#   --prihlaseni SOUBOR  predat over.sh (2 radky: e-mail, heslo) - jen zkousky
#
# Postup:
#   1 rozsifrovat (heslo z terminalu) + overit SHA256SUMS a format
#   2 .env z baliku na misto (stary .env -> .env.pred-stehovanim-<cas>)
#   3 verze: novy kod >= verze v baliku a zna jeho alembic revizi, jinak STOP
#   4 databaze: prazdna? (users = 0), jinak STOP bez --prepsat-db
#   5 pg_restore + pocty radku VSECH tabulek = manifest (jinak STOP)
#   6 heslo DB role = heslo z DATABASE_URL baliku (nic se nerotuje)
#   7 /app/data z baliku, secrety dohledu
#   8 epocha transakci (jen kdyz je potreba), alembic upgrade head, start, over.sh
# Navratove kody: 0 hotovo, 1 (a jine) chyba, 10 odmitnuto (verze / neprazdna DB).
# =============================================================================
. "$(dirname "${BASH_SOURCE[0]}")/spolecne.sh"

BALIK_SOUBOR=""
PREPSAT_DB=ne
BEZ_STARTU=ne
PRIHLASENI=""
while [ $# -gt 0 ]; do
    case "$1" in
        --prepsat-db) PREPSAT_DB=ano ;;
        --bez-startu) BEZ_STARTU=ano ;;
        --prihlaseni) shift; PRIHLASENI="${1:?--prihlaseni chce soubor}" ;;
        -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
        -*) stop "neznamy prepinac '$1' (zkus --help)" ;;
        *) BALIK_SOUBOR="$1" ;;
    esac
    shift
done
[ -n "$BALIK_SOUBOR" ] || stop "chybi cesta k baliku (bash deploy/stehovani/rozbal.sh <balik.gbmove>)."
[ -f "$BALIK_SOUBOR" ] || stop "balik $BALIK_SOUBOR neexistuje."
[ -f "$GB_COMPOSE_FILE" ] || stop "neni compose soubor $GB_COMPOSE_FILE (zkopiruj deploy/docker-compose.example.yml, viz navod)."
potrebuji docker gpg tar sha256sum
dc config --services >/dev/null 2>&1 || true

TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$GB_STAV_DIR"; chmod 700 "$GB_STAV_DIR"
priprav_work
ENV_ZALOHA=""
ENV_NAINSTALOVAN=ne
vrat_env() {
    # Odmitnuti pred zasahem do DB => vratit puvodni .env (nic nezmenit).
    if [ "$ENV_NAINSTALOVAN" = ano ]; then
        if [ -n "$ENV_ZALOHA" ] && [ -f "$ENV_ZALOHA" ]; then
            mv -f "$ENV_ZALOHA" "$GB_ENV_FILE"; info "puvodni .env vracen."
        else
            rm -f "$GB_ENV_FILE"; info ".env z baliku odstranen (puvodni nebyl)."
        fi
        ENV_NAINSTALOVAN=ne
    fi
}
DB_ZASAH=ne
na_konci() {
    local rc="$1"
    if [ "$rc" != 0 ] && [ "$DB_ZASAH" = ne ]; then vrat_env; fi
    GB_HESLO=""
    uklid_work
}
trap 'na_konci $?' EXIT

info "== 1/8 rozsifrovani a kontrola baliku =="
if [ -f "$BALIK_SOUBOR.sha256" ]; then
    ( cd "$(dirname "$BALIK_SOUBOR")" && sha256sum -c "$(basename "$BALIK_SOUBOR").sha256" >/dev/null ) \
        || stop "SHA-256 baliku nesedi s $BALIK_SOUBOR.sha256 - balik je poskozeny (prenes ho znovu)."
    ok "SHA-256 baliku sedi"
fi
nacti_heslo
gpg_rozsifruj < "$BALIK_SOUBOR" | tar -xf - -C "$WORK" \
    || stop "rozsifrovani selhalo (spatne heslo nebo poskozeny balik)."
B="$WORK/balik"
[ -f "$B/MANIFEST.txt" ] && [ -f "$B/SHA256SUMS" ] || stop "v baliku chybi MANIFEST.txt / SHA256SUMS."
( cd "$B" && sha256sum -c --quiet SHA256SUMS ) || stop "kontrolni soucty uvnitr baliku nesedi."
M="$B/MANIFEST.txt"
[ "$(manifest_hodnota "$M" format)" = "$GB_STEHOVANI_FORMAT" ] || stop "neznamy format baliku."
ZDROJ_VERZE="$(manifest_hodnota "$M" zdroj_backend_verze)"
ZDROJ_ALEMBIC="$(manifest_hodnota "$M" zdroj_alembic)"
ok "balik z $(manifest_hodnota "$M" vytvoreno): backend $ZDROJ_VERZE, alembic $ZDROJ_ALEMBIC"
dohled_dir_z_mista "$(manifest_hodnota "$M" dohled_misto)"  # DD-14

info "== 2/8 .env z baliku =="
if [ -f "$GB_ENV_FILE" ]; then
    if cmp -s "$GB_ENV_FILE" "$B/env/root.env"; then
        ok ".env uz je shodny s balikem"
    else
        ENV_ZALOHA="$GB_ENV_FILE.pred-stehovanim-$TS"
        cp -p "$GB_ENV_FILE" "$ENV_ZALOHA"
        info "   puvodni .env ulozen jako $(basename "$ENV_ZALOHA")"
        cp "$B/env/root.env" "$GB_ENV_FILE"; ENV_NAINSTALOVAN=ano
    fi
else
    cp "$B/env/root.env" "$GB_ENV_FILE"; ENV_NAINSTALOVAN=ano
fi
chmod 600 "$GB_ENV_FILE" 2>/dev/null || true
for k in $GB_SIFROVACI_KLICE; do
    [ "$(env_ma_klic "$GB_ENV_FILE" "$k")" = "$(manifest_hodnota "$M" "klic.$k")" ] \
        || stop "sifrovaci klic $k v .env neodpovida baliku."
done
ok "sifrovaci klice z baliku jsou v .env (beze zmeny, nic se nerotuje)"

info "== 3/8 verze noveho kodu =="
CIL_VERZE="$(backend_py "$PY_VERZE_BACKENDU" | tr -d '\r' | tail -1)"
[ -n "$CIL_VERZE" ] || stop "nepodarilo se zjistit verzi noveho backendu (postavil se image?)."
if ! semver_ge "$CIL_VERZE" "$ZDROJ_VERZE"; then
    stop "novy server ma STARSI kod ($CIL_VERZE) nez balik ($ZDROJ_VERZE). Aktualizuj repo (git pull) a spust znovu. Nic jsem nezmenil." 10
fi
REV_VYSTUP="$(backend_py "$(cat "$_ST_DIR/pomocnik.py")" revize "$ZDROJ_ALEMBIC" | tr -d '\r')"
CIL_HEADS="$(printf '%s\n' "$REV_VYSTUP" | grep '^heads=' | cut -d= -f2)"
printf '%s\n' "$REV_VYSTUP" | grep -qx zna \
    || stop "novy kod nezna schema baliku ($ZDROJ_ALEMBIC) - je starsi nebo z jine vetve. Nic jsem nezmenil." 10
ok "novy backend $CIL_VERZE >= $ZDROJ_VERZE, schema $ZDROJ_ALEMBIC zna (head $CIL_HEADS)"

# compose cte ${DB_PASSWORD} - kdyz v .env z baliku neni (stary server ho mel
# v jinem souboru), doplni se z DATABASE_URL (hodnota se nevypisuje).
if [ "$GB_COMPOSE_ENV" = "$GB_ENV_FILE" ] && [ "$(env_ma_klic "$GB_ENV_FILE" DB_PASSWORD)" = ne ]; then
    backend_py "$(cat "$_ST_DIR/pomocnik.py")" doplnit-db-password < "$GB_ENV_FILE" > "$WORK/env.nove" \
        || stop "nepodarilo se doplnit DB_PASSWORD."
    cp "$WORK/env.nove" "$GB_ENV_FILE"
    info "   do .env doplnen DB_PASSWORD (z DATABASE_URL)"
fi

info "== 4/8 databaze noveho serveru =="
dc up -d --no-deps "$GB_SVC_DB" >/dev/null
for i in $(seq 1 60); do
    if db_sh 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' 2>/dev/null; then break; fi
    [ "$i" = 60 ] && stop "databaze nenabehla do 120 s."
    sleep 2
done
IDENT="$(backend_py "$(cat "$_ST_DIR/pomocnik.py")" identita < "$GB_ENV_FILE" | tr -d '\r' | tail -1)"
URL_USER="$(printf '%s' "$IDENT" | cut -f1)"; URL_DB="$(printf '%s' "$IDENT" | cut -f4)"
PG_USER="$(db_sh 'printf %s "$POSTGRES_USER"')"; PG_DB="$(db_sh 'printf %s "$POSTGRES_DB"')"
[ "$URL_USER" = "$PG_USER" ] && [ "$URL_DB" = "$PG_DB" ] \
    || stop "DATABASE_URL v .env baliku chce uzivatele '$URL_USER' a DB '$URL_DB', databaze noveho serveru ma '$PG_USER' / '$PG_DB'. Sjednot to (navod NAVOD-STEHOVANI-SERVERU.md, Pasti)."
# K7-19 (Den D, 5. 11. 2026): "neprazdna" = JAKAKOLI tabulka schematu public s radky
# (drive jen users > 0 => chybejici / prazdna users a data jinde = DROP bez pojistky).
# Presny pocet radku kazde tabulky (query_to_xml); alembic_version se nepocita.
TABULEK="$(echo "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';" | db_sql | tr -d '\r')" \
    || stop "nejde se zeptat databaze noveho serveru."
NEPRAZDNYCH="$(echo "SELECT count(*) FROM (SELECT (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text::bigint AS n FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name <> 'alembic_version') s WHERE n > 0;" | db_sql | tr -d '\r')" \
    || stop "nejde spocitat radky tabulek noveho serveru."
# Jmeno UZIVATELU zustava kvuli kroku 7/8 (!= 0 = neprazdna DB => pojistka /app/data).
UZIVATELU="${NEPRAZDNYCH:-0}"
if [ "${NEPRAZDNYCH:-0}" != 0 ] && [ "$PREPSAT_DB" = ne ]; then
    stop "databaze noveho serveru NENI prazdna (tabulek s radky: $NEPRAZDNYCH). Nic jsem neprepsal. Kdyz ji opravdu chces nahradit balikem, spust znovu s --prepsat-db." 10
fi
# K7-19: pojistny dump pred KAZDYM DROP SCHEMA, kdyz je v public aspon jedna tabulka.
if [ "${TABULEK:-0}" != 0 ]; then
    POJISTKA="$GB_STAV_DIR/pred-stehovanim-$TS.dump"
    db_sh 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$POJISTKA" || stop "pojistny dump selhal - nic jsem nesmazal."
    chmod 600 "$POJISTKA" 2>/dev/null || true
    # DD-13 (5. 11. 2026): navratovy kod nestaci - dump musi byt neprazdny a citelny pro pg_restore
    [ -s "$POJISTKA" ] || stop "pojistny dump je prazdny - nic jsem nesmazal."
    db_sh 'pg_restore -l' < "$POJISTKA" > /dev/null 2>&1 \
        || stop "pojistny dump nejde precist (pg_restore -l) - nic jsem nesmazal."
    ok "pojistka puvodni DB: $POJISTKA (tabulek $TABULEK, s radky $NEPRAZDNYCH)"
fi

info "== 5/8 obnova databaze =="
# Teprve ted (po vsech kontrolach) zastavit backend - pri odmitnuti bezi dal.
dc stop "$GB_SVC_BACKEND" >/dev/null 2>&1 || true
DB_ZASAH=ano
printf 'DROP SCHEMA IF EXISTS public CASCADE;\nCREATE SCHEMA public;\n' | db_sql >/dev/null || stop "vycisteni schematu selhalo."
db_sh 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges --exit-on-error' < "$B/db.dump" \
    || stop "pg_restore selhal (databaze je ted neuplna - spust rozbal.sh znovu s --prepsat-db)."
echo "$SQL_POCTY" | db_sql | tr -d '\r' > "$WORK/pocty.cil"
NESEDI=0
while IFS= read -r radek; do
    t="${radek#pocet.}"; t="${t%%=*}"; n="${radek#*=}"
    m="$(awk -F'\t' -v t="$t" '$1==t {print $2}' "$WORK/pocty.cil")"
    if [ "$m" != "$n" ]; then varuj "tabulka $t: v baliku $n, po obnove ${m:-chybi}"; NESEDI=$((NESEDI + 1)); fi
done < <(grep '^pocet\.' "$M")
[ "$NESEDI" = 0 ] || stop "$NESEDI tabulek po obnove nesedi s manifestem."
ok "pocty radku vsech $(grep -c '^pocet\.' "$M") tabulek sedi s manifestem"

info "== 6/8 heslo databazove role =="
backend_py "$(cat "$_ST_DIR/pomocnik.py")" heslo-sql < "$GB_ENV_FILE" | db_sql >/dev/null \
    || stop "nastaveni hesla role selhalo."
ok "role $PG_USER ma heslo z DATABASE_URL baliku (nevypisuji)"

info "== 7/8 soubory =="
if [ "$PREPSAT_DB" = ano ] && [ "${UZIVATELU:-0}" != 0 ]; then
    dc run --rm --no-deps -T --entrypoint tar "$GB_SVC_BACKEND" -cf - -C /app/data . > "$GB_STAV_DIR/pred-stehovanim-data-$TS.tar" \
        || stop "pojistka /app/data selhala."
    dc run --rm --no-deps -T --user 0 --entrypoint sh "$GB_SVC_BACKEND" -c 'find /app/data -mindepth 1 -delete' \
        || stop "vycisteni /app/data selhalo."
fi
dc run --rm --no-deps -T --user 0 --entrypoint sh "$GB_SVC_BACKEND" \
    -c 'tar -xf - -C /app/data && chown -R glucobite:glucobite /app/data' < "$B/data.tar" \
    || stop "obnova /app/data selhala."
ok "/app/data obnoveno ($(tar -tf "$B/data.tar" | wc -l | tr -d ' ') polozek)"
if [ -f "$B/env/compose.env" ] && [ "$GB_COMPOSE_ENV" != "$GB_ENV_FILE" ] && [ "$GB_COMPOSE_ENV" != "-" ]; then
    [ -f "$GB_COMPOSE_ENV" ] && cp -p "$GB_COMPOSE_ENV" "$GB_COMPOSE_ENV.pred-stehovanim-$TS"
    cp "$B/env/compose.env" "$GB_COMPOSE_ENV"; chmod 600 "$GB_COMPOSE_ENV" 2>/dev/null || true
    ok "compose.env obnoven"
fi
if [ -f "$B/dohled.tar" ]; then
    if [ -d "$GB_DASHBOARD_DIR" ]; then
        mv "$GB_DASHBOARD_DIR" "$GB_DASHBOARD_DIR.pred-stehovanim-$TS"
    fi
    mkdir -p "$GB_DASHBOARD_DIR"
    tar -xf "$B/dohled.tar" -C "$GB_DASHBOARD_DIR"
    # K7-35 (RUN8): kontejner dohledu bezi jako UID 10001 - slozka 700 / soubory 600 hostitele by
    # neprecetl (/ready = not_ready). Slozka 755 (az PO tar - umask 077 by ji jinak zuzil),
    # soubory 10001:<tvoje skupina> s pravy 640 (precte kontejner i ty). Bez sudo: pres kontejner
    # backendu jako root (stejne jako obnova /app/data).
    chmod 755 "$GB_DASHBOARD_DIR"
    _gid="${SUDO_GID:-$(id -g)}"
    if dc run --rm --no-deps -T --user 0 -v "$GB_DASHBOARD_DIR:/gb-dohled" --entrypoint sh "$GB_SVC_BACKEND" \
        -c "find /gb-dohled -type f -exec chown 10001:$_gid {} + -exec chmod 640 {} +" >/dev/null 2>&1; then
        ok "secrety dohledu obnoveny do $GB_DASHBOARD_DIR (vlastnik 10001 = kontejner dohledu, prava 640; dohled spust podle jeho navodu)"
    else
        varuj "secrety dohledu obnoveny do $GB_DASHBOARD_DIR, ale prava pro kontejner dohledu (UID 10001) se nastavit nepodarilo => dohled by byl slepy. Oprav: sudo chown 10001:\$(id -g) $GB_DASHBOARD_DIR/* && sudo chmod 640 $GB_DASHBOARD_DIR/*"
    fi
fi
grep -v '^klic\.' "$M" > "$GB_STAV_DIR/posledni-MANIFEST.txt"
cp "$GB_STAV_DIR/posledni-MANIFEST.txt" "$GB_STAV_DIR/MANIFEST-$TS.txt"

info "== 8/8 epocha transakci, schema na head a start =="
# RUN9-OBNOVA (9. 11. 2026): nova databaze = novy citac transakci => bez posunu epochy by
# telefony po prestehovani tise nevidely stara ani nove zaznamy (spolecne.sh, posun_epochu_transakci).
posun_epochu_transakci
dc run --rm --no-deps -T --entrypoint alembic "$GB_SVC_BACKEND" upgrade head \
    || stop "alembic upgrade head selhal (data jsou obnovena, schema ne)."
ok "alembic upgrade head"
# K7-21 (Den D, 5. 11. 2026): NESIFROVANE pojistky (stary .env s klici, dumpy DB, data, secrety
# dohledu) zustavaji na disku => vypsat, at je clovek po overeni smaze (navod: Uklid, krok 3).
POJISTKY="$(ls -1d "$GB_ENV_FILE".pred-stehovanim-* "$GB_STAV_DIR"/pred-stehovanim-* \
    "$GB_COMPOSE_ENV".pred-stehovanim-* "$GB_DASHBOARD_DIR".pred-stehovanim-* 2>/dev/null || true)"
if [ -n "$POJISTKY" ]; then
    varuj "NESIFROVANE pojistky (klice / zdravotni data) - az novy server par dni bezi, smaz je (NAVOD-STEHOVANI-SERVERU, Uklid):"
    printf '%s\n' "$POJISTKY" | sed 's/^/           /' >&2
fi
GB_HESLO=""
if [ "$BEZ_STARTU" = ano ]; then
    ok "HOTOVO (bez startu). Spust: docker compose ... up -d  a pak  bash deploy/stehovani/over.sh"
    exit 0
fi
dc up -d >/dev/null
for i in $(seq 1 90); do
    if dc exec -T "$GB_SVC_BACKEND" curl -fsS -o /dev/null http://localhost:8765/api/health/live 2>/dev/null; then break; fi
    [ "$i" = 90 ] && stop "backend neodpovida ani po 180 s (docker compose logs $GB_SVC_BACKEND)."
    sleep 2
done
ok "backend bezi"
echo
info "== kontrola over.sh =="
OVER_ARGS=("$GB_STAV_DIR/posledni-MANIFEST.txt")
[ -n "$PRIHLASENI" ] && OVER_ARGS+=(--prihlaseni "$PRIHLASENI")
bash "$_ST_DIR/over.sh" "${OVER_ARGS[@]}"
