#!/usr/bin/env bash
# =============================================================================
# deploy/stehovani/spolecne.sh - spolecne funkce nastroje na STEHOVANI serveru
# GlucoBite (RUN7-HOST, 4. 11. 2026). Nacitaji ho zabal.sh, rozbal.sh, over.sh.
#
# Zasady (plati pro vsechny tri skripty):
#   * ⛔ zadne tajemstvi se nevypisuje (ani heslo baliku, ani hodnoty z .env);
#     o klicich se rika jen "je / neni".
#   * ⛔ heslo baliku nikdy na prikazove radce: cte se z terminalu (bez echa),
#     nebo - jen pro automaticke zkousky - ze souboru GB_HESLO_SOUBOR.
#   * ⛔ sifrovaci klice (CREDENTIALS_/GARMIN_/DATA_ENCRYPTION_KEY) se
#     NIKDY nerotuji - stehuji se v sifrovanem baliku beze zmeny.
#   * ⛔ produkcni scripts/restore.sh se nepouziva ani nemeni.
#   * s Dockerem se mluvi jen pres "docker compose" (exec / run / stop / up).
#
# Nastaveni (promenne prostredi, vsechny maji rozumny vychozi stav pro
# deploy/docker-compose.yml z deploy/README.md):
#   GB_ROOT            koren repa na serveru (vychozi: o dve slozky vys)
#   GB_ENV_FILE        .env backendu                  (vychozi: $GB_ROOT/.env)
#   GB_COMPOSE_FILE    compose soubor (vychozi: $GB_ROOT/deploy/docker-compose.yml)
#   GB_COMPOSE_ENV     --env-file pro compose (vychozi: $GB_ENV_FILE;
#                      "-" = nepredavat, compose si vezme svuj .env)
#   GB_PROJECT         nazev compose projektu (-p), vychozi: z compose souboru
#   GB_SVC_BACKEND     jmeno sluzby backendu          (vychozi: glucobite)
#   GB_SVC_DB          jmeno sluzby databaze          (vychozi: glucobite_db)
#   GB_DASHBOARD_DIR   secrety dohledu (vychozi: existujici z GB_DOHLED_SECRETS,
#                      $HOME/.config/glucobite-dashboard, deploy/dohled-secrets)
#   GB_STAV_DIR        kam se uklada manifest a pojistky
#                      (vychozi: $HOME/.local/state/glucobite-stehovani)
#   GB_WORK_DIR        pracovni adresar (vychozi: mktemp v $TMPDIR, chmod 700)
#   GB_HESLO_SOUBOR    jen pro automaticke zkousky: soubor s heslem baliku
# =============================================================================

set -euo pipefail
umask 077

# Git Bash na Windows (jen Zkusebna) by jinak prepisoval /app/data na C:/...
export MSYS_NO_PATHCONV=1
export MSYS2_ARG_CONV_EXCL='*'

GB_STEHOVANI_FORMAT="glucobite-stehovani/1"
_ST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

GB_ROOT="${GB_ROOT:-$(cd "$_ST_DIR/../.." && pwd)}"
GB_ENV_FILE="${GB_ENV_FILE:-$GB_ROOT/.env}"
GB_COMPOSE_FILE="${GB_COMPOSE_FILE:-$GB_ROOT/deploy/docker-compose.yml}"
GB_COMPOSE_ENV="${GB_COMPOSE_ENV:-$GB_ENV_FILE}"
GB_PROJECT="${GB_PROJECT:-}"
GB_SVC_BACKEND="${GB_SVC_BACKEND:-glucobite}"
GB_SVC_DB="${GB_SVC_DB:-glucobite_db}"
# K7-20 (Den D, 5. 11. 2026): secrety dohledu lezi podle zpusobu nasazeni na dvou mistech -
# samostatny `docker run` (redeploy.sh): ~/.config/glucobite-dashboard; vzor compose
# (deploy/docker-compose.example.yml, README-dohled.md): deploy/dohled-secrets. Neni-li
# GB_DASHBOARD_DIR zadana, vezme se ta, ktera existuje (obe => ta prvni + POZOR v zabal.sh).
GB_DASHBOARD_DIR_VYCHOZI_1="$HOME/.config/glucobite-dashboard"
GB_DASHBOARD_DIR_VYCHOZI_2="$GB_ROOT/deploy/dohled-secrets"
# K7-38 (RUN8, 5. 11. 2026): TRETI misto = GB_DOHLED_SECRETS (vzor compose mountuje
# ${GB_DOHLED_SECRETS:-./dohled-secrets}). Z prostredi, jinak z .env, ktery cte compose
# (GB_COMPOSE_ENV; "-" => .env vedle compose souboru). Relativni cesta = od slozky compose.
# Je-li nastavena a existuje, ma prednost (presne tu slozku compose do dohledu mountuje).
# GB_DASHBOARD_DIR_POCET = kolik ruznych mist existuje (>1 => POZOR v zabal.sh).
_gb_compose_dir="$(dirname "${GB_COMPOSE_FILE:-$GB_ROOT/deploy/docker-compose.yml}")"
_gb_ds="${GB_DOHLED_SECRETS:-}"
_gb_ds_env="${GB_COMPOSE_ENV:-${GB_ENV_FILE:-}}"
[ "$_gb_ds_env" = "-" ] && _gb_ds_env="$_gb_compose_dir/.env"
if [ -z "$_gb_ds" ] && [ -n "$_gb_ds_env" ] && [ -f "$_gb_ds_env" ]; then
    _gb_ds="$(sed -n 's/^[[:space:]]*GB_DOHLED_SECRETS[[:space:]]*=[[:space:]]*//p' "$_gb_ds_env" | tail -n 1 \
        | tr -d '\r' | sed -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'\$/\1/")"
fi
case "$_gb_ds" in
    "") GB_DASHBOARD_DIR_VYCHOZI_3="" ;;
    /*|[A-Za-z]:/*) GB_DASHBOARD_DIR_VYCHOZI_3="${_gb_ds%/}" ;;
    "~/"*) GB_DASHBOARD_DIR_VYCHOZI_3="$HOME/${_gb_ds#\~/}" ;;
    *) _gb_ds="${_gb_ds#./}"; GB_DASHBOARD_DIR_VYCHOZI_3="$_gb_compose_dir/${_gb_ds%/}" ;;
esac
case "$GB_DASHBOARD_DIR_VYCHOZI_3" in
    "$GB_DASHBOARD_DIR_VYCHOZI_1"|"$GB_DASHBOARD_DIR_VYCHOZI_2") GB_DASHBOARD_DIR_VYCHOZI_3="" ;;
esac
if [ -z "${GB_DASHBOARD_DIR:-}" ]; then
    GB_DASHBOARD_DIR_POCET=0
    for _gb_d in "$GB_DASHBOARD_DIR_VYCHOZI_3" "$GB_DASHBOARD_DIR_VYCHOZI_1" "$GB_DASHBOARD_DIR_VYCHOZI_2"; do
        if [ -n "$_gb_d" ] && [ -d "$_gb_d" ]; then
            GB_DASHBOARD_DIR_POCET=$((GB_DASHBOARD_DIR_POCET + 1))
            [ -n "${GB_DASHBOARD_DIR:-}" ] || GB_DASHBOARD_DIR="$_gb_d"
        fi
    done
    [ -n "${GB_DASHBOARD_DIR:-}" ] || GB_DASHBOARD_DIR="$GB_DASHBOARD_DIR_VYCHOZI_1"
    GB_DASHBOARD_DIR_ZADANA=ne
else
    GB_DASHBOARD_DIR_ZADANA=ano
fi
GB_STAV_DIR="${GB_STAV_DIR:-$HOME/.local/state/glucobite-stehovani}"

# DD-14 (5. 11. 2026): odkud secrety dohledu jsou, jde do manifestu (dohled_misto) a rozbal.sh
# je vybali na odpovidajici misto noveho serveru (ne vzdy do ~/.config).
dohled_misto_z_cesty() {  # $1 = slozka secretu => konfigurace | deploy | vlastni
    if [ "$1" = "$GB_DASHBOARD_DIR_VYCHOZI_1" ]; then echo konfigurace
    elif [ "$1" = "$GB_DASHBOARD_DIR_VYCHOZI_2" ]; then echo deploy
    else echo vlastni; fi
}
dohled_dir_z_mista() {  # $1 = dohled_misto z manifestu; zadana GB_DASHBOARD_DIR ma vzdy prednost
    [ "${GB_DASHBOARD_DIR_ZADANA:-ne}" = ano ] && return 0
    case "${1:-}" in
        konfigurace) GB_DASHBOARD_DIR="$GB_DASHBOARD_DIR_VYCHOZI_1" ;;
        deploy) GB_DASHBOARD_DIR="$GB_DASHBOARD_DIR_VYCHOZI_2" ;;
        vlastni) varuj "secrety dohledu byly na starem serveru ve vlastni slozce - vybalim je do $GB_DASHBOARD_DIR (jinam: GB_DASHBOARD_DIR=...)" ;;
    esac
    return 0
}

# Klicove tabulky pro over.sh (pocty musi po stehovani sedet / nesmi klesnout).
GB_KLICOVE_TABULKY="users user_profiles glucose_readings insulin_doses meal_events meals notification_log dexcom_connections libre_connections garmin_connections oura_tokens medical_documents lab_results user_consents"

# Sifrovaci klice: jen se kontroluje, ze v .env JSOU (nikdy jejich hodnota).
GB_SIFROVACI_KLICE="CREDENTIALS_ENCRYPTION_KEY GARMIN_ENCRYPTION_KEY DATA_ENCRYPTION_KEY"

info()  { printf '[stehovani] %s\n' "$*"; }
ok()    { printf '[stehovani] OK  %s\n' "$*"; }
varuj() { printf '[stehovani] POZOR  %s\n' "$*" >&2; }
stop()  { printf '[stehovani] STOP  %s\n' "$1" >&2; exit "${2:-1}"; }

# docker compose s nastavenim vyse
dc() {
    local a=(compose)
    if [ "$GB_COMPOSE_ENV" != "-" ] && [ -n "$GB_COMPOSE_ENV" ]; then
        a+=(--env-file "$GB_COMPOSE_ENV")
    fi
    a+=(-f "$GB_COMPOSE_FILE")
    if [ -n "$GB_PROJECT" ]; then a+=(-p "$GB_PROJECT"); fi
    docker "${a[@]}" "$@"
}

# Prikaz uvnitr DB kontejneru (psql/pg_dump bezi jako POSTGRES_USER pres
# lokalni socket kontejneru => heslo DB se nikam nepredava).
db_sh() { dc exec -T "$GB_SVC_DB" sh -c "$1"; }

# SQL ze stdin -> psql v DB kontejneru, vystup bez hlavicek (-At).
db_sql() {
    dc exec -T "$GB_SVC_DB" sh -c 'psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
}

# Python v NOVEM jednorazovem kontejneru backendu (stejny image a env_file),
# bez zavislosti a bez portu. Skript jde jako argument (neni tajny), data stdin.
backend_py() {
    local skript="$1"; shift
    dc run --rm --no-deps -T --entrypoint python "$GB_SVC_BACKEND" -c "$skript" "$@"
}

# Python v BEZICIM kontejneru backendu (over.sh).
backend_exec_py() {
    local skript="$1"; shift
    dc exec -T "$GB_SVC_BACKEND" python -c "$skript" "$@"
}

potrebuji() {
    local t
    for t in "$@"; do
        command -v "$t" >/dev/null 2>&1 || stop "chybi nastroj '$t' (nainstaluj ho a spust znovu)."
    done
}

# Pracovni adresar jen pro tento beh; pri konci (i pri chybe) se smaze.
priprav_work() {
    if [ -n "${GB_WORK_DIR:-}" ]; then
        mkdir -p "$GB_WORK_DIR"
        WORK="$(mktemp -d "$GB_WORK_DIR/gb-stehovani.XXXXXX")"
    else
        WORK="$(mktemp -d "${TMPDIR:-/tmp}/gb-stehovani.XXXXXX")"
    fi
    chmod 700 "$WORK"
    mkdir -p "$WORK/gnupg"
    chmod 700 "$WORK/gnupg"
    export GNUPGHOME="$WORK/gnupg"
}

uklid_work() {
    if [ -n "${WORK:-}" ] && [ -d "$WORK" ]; then
        gpgconf --kill gpg-agent >/dev/null 2>&1 || true
        rm -rf "$WORK" 2>/dev/null || true
    fi
}

# RUN8 A8 (5. 11. 2026): je terminal? Test prav souboru /dev/tty (-r) je pravda i bez nej (docker exec bez -t,
# cron, ssh bez -t) a pak "> /dev/tty" spadne (No such device or address). Zkusit ho otevrit.
ma_terminal() {
    ( : < /dev/tty ) 2>/dev/null
}

# --- heslo baliku -------------------------------------------------------------
# Heslo zije jen v promenne GB_HESLO tohoto procesu a do gpg jde pres
# souborovy deskriptor (printf je vestavny prikaz => neni v seznamu procesu).
nacti_heslo() {
    local dvakrat="${1:-ne}" h2
    if [ -n "${GB_HESLO_SOUBOR:-}" ]; then
        [ -r "$GB_HESLO_SOUBOR" ] || stop "GB_HESLO_SOUBOR nejde precist."
        IFS= read -r GB_HESLO < "$GB_HESLO_SOUBOR" || true
    else
        ma_terminal || stop "neni terminal pro zadani hesla (spust skript v terminalu, pres ssh s -t)."
        printf 'Heslo baliku (neukazuje se): ' > /dev/tty
        IFS= read -rs GB_HESLO < /dev/tty; printf '\n' > /dev/tty
        if [ "$dvakrat" = "dvakrat" ]; then
            printf 'Heslo jeste jednou: ' > /dev/tty
            IFS= read -rs h2 < /dev/tty; printf '\n' > /dev/tty
            [ "$GB_HESLO" = "$h2" ] || stop "hesla se neshoduji."
            h2=""
        fi
    fi
    if [ "${#GB_HESLO}" -lt 12 ]; then
        stop "heslo je kratsi nez 12 znaku. Pouzij dlouhe heslo (napr. 5 nahodnych slov) a zapis si ho na papir / do spravce hesel."
    fi
}

_gpg_spolecne() {
    local a=(--batch --yes --quiet --no-tty --pinentry-mode loopback --passphrase-fd 3)
    if gpg --dump-options 2>/dev/null | grep -qx -- '--no-symkey-cache'; then
        a+=(--no-symkey-cache)
    fi
    printf '%s\n' "${a[@]}"
}

gpg_zasifruj() {   # stdin -> stdout
    local opts=()
    mapfile -t opts < <(_gpg_spolecne)
    gpg "${opts[@]}" --symmetric --cipher-algo AES256 --digest-algo SHA512 \
        --compress-algo none --s2k-mode 3 --s2k-digest-algo SHA512 \
        --s2k-count 65011712 3< <(printf '%s' "$GB_HESLO")
}

gpg_rozsifruj() {  # stdin -> stdout
    local opts=()
    mapfile -t opts < <(_gpg_spolecne)
    gpg "${opts[@]}" --decrypt 3< <(printf '%s' "$GB_HESLO")
}

# --- verze ---------------------------------------------------------------------
# semver_ge A B  => 0, kdyz A >= B (jen cisla major.minor.patch)
semver_ge() {
    local a1 a2 a3 b1 b2 b3
    IFS=. read -r a1 a2 a3 <<<"${1%%[-+]*}"
    IFS=. read -r b1 b2 b3 <<<"${2%%[-+]*}"
    a1=${a1:-0}; a2=${a2:-0}; a3=${a3:-0}; b1=${b1:-0}; b2=${b2:-0}; b3=${b3:-0}
    if [ "$a1" -ne "$b1" ]; then [ "$a1" -gt "$b1" ]; return; fi
    if [ "$a2" -ne "$b2" ]; then [ "$a2" -gt "$b2" ]; return; fi
    [ "$a3" -ge "$b3" ]
}

PY_VERZE_BACKENDU='import build_info; print(build_info.BACKEND_VERSION)'

# Pocty radku VSECH tabulek schematu public: "tabulka<TAB>pocet", serazene.
SQL_POCTY="SELECT table_name || chr(9) || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM public.%I', table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name;"

# --- epocha transakci (RUN9-OBNOVA, 9. 11. 2026) --------------------------------
# Synchronizace s telefony (change-feed) radi zaznamy podle cisla transakce, ve ktere
# vznikly (sloupec change_txid = pg_current_xact_id()), a telefon si pamatuje, kam az
# docetl. pg_restore do NOVE databaze (novy server, novy svazek) zachova stara cisla,
# ale citac noveho PostgreSQL zacina skoro od nuly => obnovene radky jsou "v budoucnosti"
# (feed je nevyda ani nove nainstalovanemu telefonu) a nove zapisy dostanou NIZSI cislo,
# nez si telefon pamatuje (telefon je nikdy nestahne). Oprava: posunout epochu citace
# (hornich 32 bitu) nad vsechno obnovene - pg_resetwal -e (dokumentace PostgreSQL:
# databazi samotne je epocha jedno). ⛔ jine prepinace pg_resetwal nikdy.
# Overeno ve Zkusebne (izolovane servery v Dockeru, vymyslena data), 9. 11. 2026.
SQL_MAX_CHANGE_TXID="SELECT 'SELECT coalesce(max(m), 0) FROM (' || string_agg(format('SELECT max(change_txid) AS m FROM %I.%I', table_schema, table_name), ' UNION ALL ') || ') t' FROM information_schema.columns WHERE column_name = 'change_txid' AND table_schema = 'public' \\gexec"
SQL_TED_TXID="SELECT pg_current_xact_id()::text::bigint;"

# epocha_cisla => vypise "<nejvyssi obnovene change_txid> <aktualni cislo transakce>"
epocha_cisla() {
    local max ted
    max="$(printf '%s\n' "$SQL_MAX_CHANGE_TXID" | db_sql | tr -d '\r' | tail -1)"
    ted="$(printf '%s\n' "$SQL_TED_TXID" | db_sql | tr -d '\r' | tail -1)"
    printf '%s %s\n' "${max:-0}" "${ted:-0}"
}

cekej_db() {
    local i
    for i in $(seq 1 60); do
        if db_sh 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' 2>/dev/null; then return 0; fi
        sleep 2
    done
    return 1
}

# posun_epochu_transakci: po pg_restore do NOVE databaze, PRED startem backendu.
# Kdyz je aktualni cislo transakce uz vetsi nez vsechno obnovene (obnova do stareho
# clusteru), nic nedela. Backend i databazi na chvili zastavi; databazi zase pusti
# (backend ne - to udela volajici).
posun_epochu_transakci() {
    local cisla max ted nova po
    cisla="$(epocha_cisla)" || stop "nejde zjistit cisla transakci."
    max="${cisla%% *}"; ted="${cisla##* }"
    case "$max$ted" in *[!0-9]*|"") stop "cisla transakci nejsou cisla ('$cisla')." ;; esac
    if [ "$max" -lt "$ted" ]; then
        ok "epocha transakci: neni potreba (nejvyssi obnovene $max < aktualni $ted)"
        return 0
    fi
    nova=$(( (max >> 32) + 1 ))
    info "   obnovena data maji cisla transakci az $max, nova databaze je teprve na $ted => posouvam epochu na $nova"
    dc stop "$GB_SVC_BACKEND" >/dev/null 2>&1 || true
    dc stop "$GB_SVC_DB" >/dev/null || stop "zastaveni databaze selhalo."
    dc run --rm --no-deps -T --user postgres --entrypoint pg_resetwal "$GB_SVC_DB" -e "$nova" /var/lib/postgresql/data >/dev/null \
        || { dc up -d --no-deps "$GB_SVC_DB" >/dev/null 2>&1 || true; stop "pg_resetwal -e $nova selhal (databaze je beze zmeny, znovu spustena)."; }
    dc up -d --no-deps "$GB_SVC_DB" >/dev/null || stop "databaze po posunu epochy nenabehla."
    cekej_db || stop "databaze po posunu epochy neodpovida do 120 s."
    po="$(printf '%s\n' "$SQL_TED_TXID" | db_sql | tr -d '\r' | tail -1)"
    case "$po" in *[!0-9]*|"") stop "po posunu epochy nejde precist cislo transakce." ;; esac
    [ "$po" -gt "$max" ] || stop "po posunu epochy je cislo transakce $po porad <= $max."
    ok "epocha transakci posunuta: nove zapisy $po > obnovena data $max (telefony uvidi stara i nova data)"
}

# Hodnota z manifestu (klic=hodnota)
manifest_hodnota() { grep -m1 "^$2=" "$1" | cut -d= -f2- || true; }

# Je v .env neprazdny klic? (vraci ano/ne, NIKDY hodnotu)
env_ma_klic() {
    if grep -Eq "^[[:space:]]*(export[[:space:]]+)?$2[[:space:]]*=[[:space:]]*[^[:space:]#]" "$1" 2>/dev/null; then
        echo ano
    else
        echo ne
    fi
}
