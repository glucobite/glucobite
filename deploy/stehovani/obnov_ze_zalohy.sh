#!/usr/bin/env bash
# =============================================================================
# deploy/stehovani/obnov_ze_zalohy.sh - OBNOVA GlucoBite z DENNI ZALOHY na novem
# (nebo znovu nainstalovanem) serveru: databaze .dump + slozka data/ + .env ze zalohy
# klicu (RUN9-OBNOVA, 9. 11. 2026). Pro scenar "server umrel, mam jen zalohu".
#
# ⛔ Tohle NENI scripts/restore.sh (ten se nepouziva). Samostatny nastroj.
#
# Predpoklady (navod docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md):
#   * repo na novem serveru (stejna nebo novejsi verze), deploy/docker-compose.yml a
#     deploy/nginx.conf podle deploy/README.md kroky 2-4, GlucoBite POSTAVENY (build),
#     ⛔ ale jeste NESPUSTENY (zadne up, zadna registrace)
#   * .env v koreni repa = TVOJE OFFLINE ZALOHA .env (⛔ ne novy z glucobite.py install -
#     novy .env ma jine sifrovaci klice a zasifrovana data by neslo precist)
#
# Spoustej z korene repa:
#     bash deploy/stehovani/obnov_ze_zalohy.sh <glucobite-DATUM.dump> <glucobite-data-DATUM.tar.gz>
#
# Prepinace:
#   --prepsat-db         databaze noveho serveru UZ NENI prazdna => smaz ji a nahrad zalohou
#                        (pred smazanim se ulozi pojistka do $GB_STAV_DIR)
#   --bez-startu         jen obnovit, backend nespoustet
#   --prihlaseni SOUBOR  predat over.sh (2 radky: e-mail, heslo) - jen automaticke zkousky
#
# Postup:
#   1 kontrola zalohy (dump jde precist, archiv data/ jde precist) a klicu v .env
#   2 databaze noveho serveru: zna kod schema zalohy? je prazdna? (jinak STOP)
#   3 pg_restore + pocty radku hlavnich tabulek
#   4 /app/data z archivu (oba tvary: obsah slozky "./..." i slozka "data/...")
#   5 epocha transakci (jen kdyz je potreba - bez ni telefony tise nevidi data)
#   6 alembic upgrade head, start, over.sh --bez-manifestu (zdravi, schema,
#     rozsifrovani, alarmove cesty, prihlaseni)
# Navratove kody: 0 hotovo, 1 (a jine) chyba, 2 obnoveno, ale prihlaseni neovereno,
# 10 odmitnuto (nic se nezmenilo: neprazdna DB / kod nezna schema zalohy).
# =============================================================================
. "$(dirname "${BASH_SOURCE[0]}")/spolecne.sh"

DUMP=""; DATA_ARCHIV=""
PREPSAT_DB=ne; BEZ_STARTU=ne; PRIHLASENI=""
while [ $# -gt 0 ]; do
    case "$1" in
        --prepsat-db) PREPSAT_DB=ano ;;
        --bez-startu) BEZ_STARTU=ano ;;
        --prihlaseni) shift; PRIHLASENI="${1:?--prihlaseni chce soubor}" ;;
        -h|--help) sed -n '2,36p' "$0"; exit 0 ;;
        -*) stop "neznamy prepinac '$1' (zkus --help)" ;;
        *) if [ -z "$DUMP" ]; then DUMP="$1"; elif [ -z "$DATA_ARCHIV" ]; then DATA_ARCHIV="$1"; else stop "prilis mnoho souboru '$1'"; fi ;;
    esac
    shift
done
[ -n "$DUMP" ] && [ -n "$DATA_ARCHIV" ] || stop "pouziti: bash deploy/stehovani/obnov_ze_zalohy.sh <zaloha.dump> <zaloha-data.tar.gz>"
[ -s "$DUMP" ] || stop "zaloha databaze $DUMP neexistuje nebo je prazdna."
[ -s "$DATA_ARCHIV" ] || stop "zaloha slozky data/ $DATA_ARCHIV neexistuje nebo je prazdna."
[ -f "$GB_COMPOSE_FILE" ] || stop "neni compose soubor $GB_COMPOSE_FILE (zkopiruj deploy/docker-compose.example.yml, deploy/README.md krok 2)."
[ -f "$GB_ENV_FILE" ] || stop "neni $GB_ENV_FILE - nahraj sem .env ze sve OFFLINE zalohy klicu (⛔ ne novy)."
potrebuji docker tar
TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$GB_STAV_DIR"; chmod 700 "$GB_STAV_DIR"
priprav_work
trap 'uklid_work' EXIT

info "== 1/6 kontrola zalohy a klicu =="
for k in CREDENTIALS_ENCRYPTION_KEY DATA_ENCRYPTION_KEY; do
    [ "$(env_ma_klic "$GB_ENV_FILE" "$k")" = ano ] \
        || stop "v .env chybi $k. Pouzij .env ze sve offline zalohy (⛔ nevyrabej nove klice - zasifrovana data by neslo precist)."
done
[ "$(env_ma_klic "$GB_ENV_FILE" DB_PASSWORD)" = ano ] || stop "v .env chybi DB_PASSWORD (deploy/README.md krok 1)."
ok "sifrovaci klice v .env jsou (hodnoty nevypisuji; ⛔ nic se nerotuje)"
tar -tzf - < "$DATA_ARCHIV" > "$WORK/data.seznam" 2>/dev/null || stop "archiv $DATA_ARCHIV nejde precist (poskozeny?)."
DATA_POLOZEK="$(grep -vc -e '^\./$' -e '^data/$' "$WORK/data.seznam" || true)"
if grep -q -e '^data/' "$WORK/data.seznam" && ! grep -q -e '^\./' "$WORK/data.seznam"; then
    DATA_TVAR=slozka   # archiv obsahuje slozku data/ (napr. starsi zaloha na flashku: tar ... -C /app data)
else
    DATA_TVAR=obsah    # archiv obsahuje obsah slozky (tar ... -C /app/data .)
fi
[ "${DATA_POLOZEK:-0}" -gt 0 ] || stop "archiv $DATA_ARCHIV je prazdny."
ok "archiv data/ jde precist: $DATA_POLOZEK polozek (tvar: $DATA_TVAR)"

info "== 2/6 databaze noveho serveru =="
dc up -d --no-deps "$GB_SVC_DB" >/dev/null
cekej_db || stop "databaze nenabehla do 120 s."
db_sh 'pg_restore -l' < "$DUMP" > "$WORK/dump.seznam" 2>/dev/null || stop "zaloha $DUMP nejde precist (pg_restore -l)."
ok "zaloha databaze jde precist: $(grep -vc '^;' "$WORK/dump.seznam" || true) polozek"
ZALOHA_ALEMBIC="$(db_sh 'pg_restore -a -t alembic_version -f -' < "$DUMP" 2>/dev/null \
    | awk '/^COPY .*alembic_version/ {c=1; next} c && /^\\\.$/ {exit} c {print $1}' | tr -d '\r' | head -1 || true)"
[ -n "$ZALOHA_ALEMBIC" ] || stop "v zaloze neni verze schematu (alembic_version) - je to zaloha GlucoBite?"
REV_VYSTUP="$(backend_py "$(cat "$_ST_DIR/pomocnik.py")" revize "$ZALOHA_ALEMBIC" | tr -d '\r')" \
    || stop "nepodarilo se spustit backend (postavil se image? docker compose ... build)."
printf '%s\n' "$REV_VYSTUP" | grep -qx zna \
    || stop "kod na novem serveru nezna schema zalohy ($ZALOHA_ALEMBIC) - je starsi. Aktualizuj repo (git pull), postav znovu a spust znovu. Nic jsem nezmenil." 10
ok "kod zna schema zalohy ($ZALOHA_ALEMBIC)"
TABULEK="$(echo "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';" | db_sql | tr -d '\r')" \
    || stop "nejde se zeptat databaze noveho serveru."
NEPRAZDNYCH="$(echo "SELECT count(*) FROM (SELECT (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text::bigint AS n FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name <> 'alembic_version') s WHERE n > 0;" | db_sql | tr -d '\r')" \
    || stop "nejde spocitat radky tabulek noveho serveru."
if [ "${NEPRAZDNYCH:-0}" != 0 ] && [ "$PREPSAT_DB" = ne ]; then
    stop "databaze noveho serveru NENI prazdna (tabulek s radky: $NEPRAZDNYCH). Nic jsem neprepsal. Kdyz ji opravdu chces nahradit zalohou, spust znovu s --prepsat-db." 10
fi
if [ "${TABULEK:-0}" != 0 ]; then
    POJISTKA="$GB_STAV_DIR/pred-obnovou-$TS.dump"
    db_sh 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$POJISTKA" || stop "pojistny dump selhal - nic jsem nesmazal."
    [ -s "$POJISTKA" ] && db_sh 'pg_restore -l' < "$POJISTKA" >/dev/null 2>&1 || stop "pojistny dump nejde precist - nic jsem nesmazal."
    ok "pojistka puvodni DB: $POJISTKA"
fi

info "== 3/6 obnova databaze =="
dc stop "$GB_SVC_BACKEND" >/dev/null 2>&1 || true
printf 'DROP SCHEMA IF EXISTS public CASCADE;\nCREATE SCHEMA public;\n' | db_sql >/dev/null || stop "vycisteni schematu selhalo."
db_sh 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges --exit-on-error' < "$DUMP" \
    || stop "pg_restore selhal (databaze je ted neuplna - spust znovu s --prepsat-db)."
POCTY="$(echo "SELECT 'uzivatelu=' || (SELECT count(*) FROM users) || ' glykemii=' || (SELECT count(*) FROM glucose_readings) || ' jidel=' || (SELECT count(*) FROM meal_events) || ' davek=' || (SELECT count(*) FROM insulin_doses);" | db_sql | tr -d '\r')" \
    || stop "po obnove chybi zakladni tabulky."
ok "databaze obnovena: $POCTY"

info "== 4/6 slozka data/ =="
if [ "$PREPSAT_DB" = ano ]; then
    dc run --rm --no-deps -T --entrypoint tar "$GB_SVC_BACKEND" -cf - -C /app/data . > "$GB_STAV_DIR/pred-obnovou-data-$TS.tar" \
        || stop "pojistka /app/data selhala."
    dc run --rm --no-deps -T --user 0 --entrypoint sh "$GB_SVC_BACKEND" -c 'find /app/data -mindepth 1 -delete' \
        || stop "vycisteni /app/data selhalo."
fi
if [ "$DATA_TVAR" = slozka ]; then ROZBAL='tar -xzf - -C /app data'; else ROZBAL='tar -xzf - -C /app/data'; fi
dc run --rm --no-deps -T --user 0 --entrypoint sh "$GB_SVC_BACKEND" \
    -c "$ROZBAL && mkdir -p /app/logs && chown -R glucobite:glucobite /app/data /app/logs" < "$DATA_ARCHIV" \
    || stop "obnova /app/data selhala."
NA_DISKU="$(dc run --rm --no-deps -T --entrypoint sh "$GB_SVC_BACKEND" -c 'find /app/data -mindepth 1 | wc -l' | tr -d '\r ' | tail -1)"
ok "/app/data obnoveno: na disku $NA_DISKU polozek (v archivu $DATA_POLOZEK)"

info "== 5/6 epocha transakci =="
posun_epochu_transakci

info "== 6/6 schema na head a start =="
dc run --rm --no-deps -T --entrypoint alembic "$GB_SVC_BACKEND" upgrade head \
    || stop "alembic upgrade head selhal (data jsou obnovena, schema ne)."
ok "alembic upgrade head"
if ls -1d "$GB_STAV_DIR"/pred-obnovou-* >/dev/null 2>&1; then
    varuj "NESIFROVANE pojistky (zdravotni data) v $GB_STAV_DIR/pred-obnovou-* - az server par dni bezi, smaz je."
fi
if [ "$BEZ_STARTU" = ano ]; then
    ok "HOTOVO (bez startu). Spust: docker compose ... up -d  a pak  bash deploy/stehovani/over.sh --bez-manifestu"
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
OVER_ARGS=(--bez-manifestu)
[ -n "$PRIHLASENI" ] && OVER_ARGS+=(--prihlaseni "$PRIHLASENI")
bash "$_ST_DIR/over.sh" "${OVER_ARGS[@]}"
