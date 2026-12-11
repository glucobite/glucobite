#!/usr/bin/env bash
# =============================================================================
# deploy/stehovani/zaloha.sh - DENNI ZALOHA GlucoBite: databaze + slozka data/
# s kontrolou, ze obe zalohy jdou precist (RUN9-ZALOHA-DATA, 9. 11. 2026).
#
# Spoustej z korene repa na serveru (rucne nebo z cron / Planovace uloh):
#     bash deploy/stehovani/zaloha.sh
#     bash deploy/stehovani/zaloha.sh --cil /mnt/zaloha-usb/glucobite --pripojeno /mnt/zaloha-usb
#
# Prepinace:
#   --cil SLOZKA        kam zalohy ukladat (vychozi: <koren repa>/zalohy)
#   --dny N             kolik dni zaloh nechat (vychozi 14; starsi smaze)
#   --pripojeno CESTA   jen kdyz je CESTA pripojeny disk (flashka) - jinak STOP a nic nezapise
#
# Vznikne (D = dnesni datum):
#   glucobite-D.dump          databaze (pg_dump -Fc); kontrola: pg_restore -l > 0 polozek
#   glucobite-data-D.tar.gz   obsah /app/data (fotky jidel, dokumenty, modely, denik odvolani)
#                             zabaleny UVNITR kontejneru backendu (soubory patri jemu - tar
#                             z hostitele by skoncil "Permission denied"); kontrola: archiv jde
#                             cely precist (tar -tzf) a ma > 0 polozek
# Hotova zaloha se prejmenuje z .tmp az PO kontrole => nikdy nezustane "OK" s vadnym souborem.
# ⛔ .env (sifrovaci klice) sem NEPATRI - zalohuj ho jednou offline zvlast.
# ⛔ Neni to scripts/restore.sh ani nic z vyvojarova serveru. Obnova: obnov_ze_zalohy.sh.
# Navratovy kod: 0 OK, 1 chyba (posledni radek vystupu rika proc).
# =============================================================================
. "$(dirname "${BASH_SOURCE[0]}")/spolecne.sh"

CIL="$GB_ROOT/zalohy"
DNY=14
PRIPOJENO=""
while [ $# -gt 0 ]; do
    case "$1" in
        --cil) shift; CIL="${1:?--cil chce slozku}" ;;
        --dny) shift; DNY="${1:?--dny chce cislo}" ;;
        --pripojeno) shift; PRIPOJENO="${1:?--pripojeno chce cestu}" ;;
        -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
        *) stop "neznamy prepinac '$1' (zkus --help)" ;;
    esac
    shift
done
case "$DNY" in ''|*[!0-9]*) stop "--dny chce cele cislo." ;; esac
cas() { date '+%F %T'; }
# VR-4: pri chybe smaze JEN svoje dva rozpracovane soubory (na sdilene slozce NAS muzou byt cizi .tmp)
DB=""; DATA=""
konec_chybou() {
    printf '%s STOP: %s\n' "$(cas)" "$1"
    [ -n "$DB" ] && rm -f "$DB.tmp" 2>/dev/null
    [ -n "$DATA" ] && rm -f "$DATA.tmp" 2>/dev/null
    exit 1
}

if [ -n "$PRIPOJENO" ]; then
    mountpoint -q "$PRIPOJENO" 2>/dev/null || konec_chybou "disk neni pripojeny v $PRIPOJENO (nic jsem nezapsal)"
fi
[ -f "$GB_COMPOSE_FILE" ] || konec_chybou "neni compose soubor $GB_COMPOSE_FILE"
mkdir -p "$CIL" || konec_chybou "nejde vytvorit slozku $CIL"
D="$(date +%F)"
DB="$CIL/glucobite-$D.dump"
DATA="$CIL/glucobite-data-$D.tar.gz"

# 1) databaze
db_sh 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$DB.tmp" || konec_chybou "pg_dump selhal (bezi databaze?)"
[ -s "$DB.tmp" ] || konec_chybou "zaloha databaze je prazdna (0 B)"
db_sh 'pg_restore -l' < "$DB.tmp" >/dev/null 2>&1 || konec_chybou "zaloha databaze nejde precist (pg_restore -l)"
N_DB="$(db_sh 'pg_restore -l' < "$DB.tmp" | grep -vc '^;' || true)"
[ "${N_DB:-0}" -gt 0 ] || konec_chybou "zaloha databaze je prazdna nebo necitelna"
mv -f "$DB.tmp" "$DB"

# 2) slozka data/ (pres kontejner backendu)
dc exec -T "$GB_SVC_BACKEND" tar -czf - -C /app/data . > "$DATA.tmp" || konec_chybou "zaloha slozky data/ selhala (bezi backend?)"
tar -tzf - < "$DATA.tmp" >/dev/null 2>&1 || konec_chybou "zaloha slozky data/ nejde precist (poskozeny archiv)"
N_DATA="$(tar -tzf - < "$DATA.tmp" | grep -vc '^\./$' || true)"
[ "${N_DATA:-0}" -gt 0 ] || konec_chybou "zaloha slozky data/ je prazdna"
mv -f "$DATA.tmp" "$DATA"

# 3) stare zalohy pryc (jen nase dva druhy souboru)
find "$CIL" -maxdepth 1 -name 'glucobite-*.dump' -mtime +"$DNY" -delete 2>/dev/null || true
find "$CIL" -maxdepth 1 -name 'glucobite-data-*.tar.gz' -mtime +"$DNY" -delete 2>/dev/null || true
sync 2>/dev/null || true
VOLNO="$(df -h "$CIL" 2>/dev/null | awk 'NR==2 {print $4}')"
printf '%s OK: %s (%s polozek), %s (%s polozek), volno %s\n' \
    "$(cas)" "$(basename "$DB")" "$N_DB" "$(basename "$DATA")" "$N_DATA" "${VOLNO:-?}"
