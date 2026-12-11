"""G5 běží uvnitř produkčního kontejneru se skutečným `.env` (12. 11. 2026).

Majitel 11. 11. 2026 zapnul darování na serveru ⇒ `DONATION_*` v prostředí
kontejneru. `conftest.py` je musí odstřihnout, jinak testy výchozího stavu
padají a testy darování by mohly sahat na skutečnou schránku.
"""
import os

from config import settings


def test_zadne_donation_promenne_v_prostredi_testu_2026_11_12():
    zbyle = [k for k in os.environ if k.upper().startswith("DONATION_")]
    assert zbyle == [], f"conftest nechal v prostředí: {zbyle}"


def test_darovani_v_testech_ma_vychozi_hodnoty_2026_11_12():
    assert settings.donation_enabled is False
    assert settings.donation_dropbox_url == ""
    assert settings.donation_recipients == ""
