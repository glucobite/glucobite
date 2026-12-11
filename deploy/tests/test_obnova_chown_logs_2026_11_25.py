"""Web (dotaz 5, 25. 11. 2026): obnova ze zalohy srovna vlastnika i u logs/ (jako nainstaluj / README krok 5).

Bez toho backend nemohl psat trvaly log (/app/logs/glucobite.log) - nic se nerozbilo (handler je fail-safe,
loguje jen na stdout), ale trvaly log by po obnove chybel.
"""
from pathlib import Path

_SH = Path(__file__).resolve().parents[1] / "stehovani" / "obnov_ze_zalohy.sh"


def test_obnova_chownuje_data_i_logs():
    t = _SH.read_text(encoding="utf-8")
    assert "chown -R glucobite:glucobite /app/data /app/logs" in t
    assert "mkdir -p /app/logs" in t
