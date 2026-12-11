"""RUN9b N (10. 11. 2026): report pro lekare podle varianty pripojeni + podklady webu pro varianty C, D, E.

Modelova situace: web slibi, ze lekar otevre odkaz vzdy (u Tailscale ne), nebo ze aplikace vyrobi PDF (nevyrobi -
/report/<token>/pdf je jen navod na tisk), nebo do podkladu pronikne zakazane slovo / cizi e-mail.
Test hlida 4 nove podklady (pravidla verejnych textu, kde se pracuje, snimky, odkazy na soubory), hlavni tabulku
varianta x odkaz pro lekare a kapitolu 09 navodu aplikace.
"""
from __future__ import annotations

import re
from pathlib import Path


_REPO = Path(__file__).resolve().parents[2]
# G-2 (19. 11. 2026): testy nad podklady webu (PODKLAD-PRO-WEB.md) -> test_run9b_n_report_lekar_a_varianty_soukrome_2026_11_19.py
# (interní podklady, veřejný export je nenese). Tady zůstala veřejná kapitola 09.
_ZAKAZANA = ("zdravotnický prostředek", "nebezpečí", "certifikac")
_INTERNI = ("gb.ps1", "deploy-backend.ps1", "deploy-dashboard.ps1", "/opt/docker", "PROVOZ-", "RUNBOOK-",
            "SECURITY-ROTATE", "restore.sh")
_KAPITOLA = _REPO / "docs/navody/aplikace/kapitoly/09-statistiky-a-report.md"


def _pravidla(text: str) -> None:
    nizko = text.lower()
    assert not [s for s in _ZAKAZANA if s in nizko]
    assert {m.rstrip(".") for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)} <= {"lukas@glucobite.app"}
    assert not re.search(r"[a-z]:[\\/]users[\\/](?![%<])|/users/(?![%<])", nizko)
    assert not [s for s in _INTERNI if s in text]


def test_kapitola_09_ma_tabulku_a_pdf_pres_prohlizec_2026_11_10():
    text = _KAPITOLA.read_text(encoding="utf-8")
    _pravidla(text)
    assert "Otevře lékař odkaz?" in text
    assert "Lékař se k odkazu nejspíš nedostane" in text
    # 13. 11. 2026: štítek „🆕 od verze 1.45.0“ (aa6d02044) místo „Od APK 1.45.0“.
    assert "Uložit jako PDF" in text and "verze 1.45.0" in text
    for varianta in ("**A**", "**B**", "**C**", "**D**", "**E**"):
        assert varianta in text
