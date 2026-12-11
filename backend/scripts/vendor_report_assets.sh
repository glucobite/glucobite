#!/usr/bin/env bash
# #192: self-host Chart.js pro HTML report (supply-chain — medicínský report nesmí
# záviset na jsdelivr CDN bez integrity). Stáhne PŘESNĚ pinnuté verze do
# backend/static/vendor/, odkud je report_html.py servíruje same-origin z
# /report/_assets/. Spusť NA SERVERU (má internet) po `git pull`, PŘED `docker
# compose build glucobite` (aby se soubory dostaly do image; Docker COPY je vezme
# i když jsou v .gitignore). Idempotentní. Bez těchto souborů report tiše spadne
# zpět na CDN → ŽÁDNÁ regrese, jen bez self-hostu.
#
# ⭐ U14 / F6 (18. 10. 2026): soubory jsou teď V GITU (čistý build z gitu má
# grafy, žádné `report.vendor_assets_missing`). Skript proto nejdřív ověří
# SHA-256 souboru z repa; sedí ⇒ NIC nestahuje a nepřepisuje (strom zůstane
# čistý). Chybí / nesedí ⇒ stáhne pinnutou verzi a ověří STEJNÝ hash —
# jiný obsah z CDN ⇒ ABORT (supply-chain). Hashe MUSÍ ladit s
# tests/test_u14_backend_zbytky_2026_10_18.py.
#
# Použití:  bash backend/scripts/vendor_report_assets.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEST="$REPO/backend/static/vendor"
mkdir -p "$DEST"

# name -> URL (verze MUSÍ ladit s _CHART_LIBS v routers/report_html.py)
names=(
  "chart.umd.js|https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.js"
  "chartjs-plugin-annotation.min.js|https://cdn.jsdelivr.net/npm/chartjs-plugin-annotation@3.0.1/dist/chartjs-plugin-annotation.min.js"
)

# name -> pinnutý SHA-256 (ověřeno 18. 10. 2026: velikost i sha384 sedí
# s deploy logem 1.12.2 z 10. 9. 2026 a chart.umd.js i se SRI v dohledu)
pinned_sha256() {
  case "$1" in
    chart.umd.js) echo "321e3a3fa98da4aaa957d10be57cbb514de0989eed8f9d726b5d05902cd01904" ;;
    chartjs-plugin-annotation.min.js) echo "f010c3c42842c98381f34ffa5613a99abeea2391080f20cfcf1b1678f3c555fa" ;;
    *) echo "" ;;
  esac
}

for entry in "${names[@]}"; do
  name="${entry%%|*}"
  url="${entry##*|}"
  want="$(pinned_sha256 "$name")"
  if [ -s "$DEST/${name}" ] && [ -n "$want" ] && \
     [ "$(sha256sum "$DEST/${name}" | cut -d' ' -f1)" = "$want" ]; then
    echo "  ✔ ${name} z repa, SHA-256 sedí — nestahuji"
    continue
  fi
  echo "▶ stahuji ${name} ← ${url}"
  curl -fsSL "$url" -o "$DEST/${name}.tmp"
  if [ ! -s "$DEST/${name}.tmp" ]; then
    echo "  ✖ PRÁZDNÝ soubor ${name} — ABORT"; rm -f "$DEST/${name}.tmp"; exit 1
  fi
  if head -c 200 "$DEST/${name}.tmp" | grep -qi "<!doctype html"; then
    echo "  ✖ ${name} = HTML (chyba CDN, ne JS) — ABORT"; rm -f "$DEST/${name}.tmp"; exit 1
  fi
  got="$(sha256sum "$DEST/${name}.tmp" | cut -d' ' -f1)"
  if [ -n "$want" ] && [ "$got" != "$want" ]; then
    echo "  ✖ ${name}: SHA-256 ${got} ≠ pinnutý ${want} — ABORT"; rm -f "$DEST/${name}.tmp"; exit 1
  fi
  mv "$DEST/${name}.tmp" "$DEST/${name}"
  sri="$(openssl dgst -sha384 -binary "$DEST/${name}" | openssl base64 -A 2>/dev/null || echo '?')"
  echo "  ✔ ${name} ($(wc -c < "$DEST/${name}") B)  integrity: sha384-${sri}"
done

echo "✅ Hotovo → report servíruje Chart.js same-origin z /report/_assets/ (bez CDN)."
echo "   Dál: docker compose --env-file ../.env build glucobite && ... up -d glucobite"
