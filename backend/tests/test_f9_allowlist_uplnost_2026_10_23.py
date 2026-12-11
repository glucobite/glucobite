"""F9 (23. 10. 2026) — úplnost allowlistu + hlídače hranic (bez DB).

⭐ Dnes spadne (``services/donation`` neexistuje) → po implementaci projde.
* každá tabulka z ``OWNED_TABLES`` je v ``kategorie.ROZHODNUTO`` (kategorie,
  nebo ``NIKDY_NEEXPORTOVAT`` s důvodem) ⇒ nová tabulka bez rozhodnutí SPADNE;
* povolené sloupce existují v modelech a ⛔ nejsou mezi zakázanými (H-7);
* H-4: ``services/donation/**`` neimportuje HTTP / SMTP klienty (AST);
* jádro je povinné (majitel 23. 10. 2026) a názvy jídel jdou (varianta C);
* K9: ``user_profile_history`` je append-only (⛔ ``update()``/``delete()`` v kódu).
"""
from __future__ import annotations

import ast
import importlib
import pkgutil
import re
from pathlib import Path

import pytest

import models
from models.base import Base
from services.data_subject_service import OWNED_TABLES
from services.donation import kategorie as K

BACKEND = Path(__file__).resolve().parents[1]

#: H-7 — tyhle sloupce ⛔ nikdy (volný text, identifikátory, tajemství).
ZAKAZANE_SLOUPCE = {
    "note", "photo_path", "insulin_name", "sensor_serial", "pen_serial", "idempotency_key",
    "device_id", "oura_id", "raw_json", "data_sources", "title", "body", "extra",
    "first_name", "last_name", "address", "birth_date", "client_session_id",
    "kontext_aktivity", "linked_insulin_event_ids", "hashed_password", "email",
}


def _vsechny_modely():
    for mod in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"models.{mod.name}")


def test_kazda_vlastnena_tabulka_ma_rozhodnuti_2026_10_23():
    chybi = sorted(t.key for t in OWNED_TABLES if t.key not in K.ROZHODNUTO)
    assert not chybi, (
        f"⛔ Tabulky bez rozhodnutí pro darování: {chybi}. Zařaď je do kategorie "
        "v services/donation/kategorie.py, nebo do NIKDY_NEEXPORTOVAT s důvodem.")
    assert all(d.strip() for d in K.NIKDY_NEEXPORTOVAT.values())


def test_povolene_sloupce_existuji_a_nejsou_zakazane_2026_10_23():
    _vsechny_modely()
    for kat in K.KATEGORIE.values():
        for tabulka, sloupce in kat.sloupce.items():
            assert tabulka in Base.metadata.tables, tabulka
            cols = Base.metadata.tables[tabulka].c
            for s in sloupce:
                assert s in cols, f"{tabulka}.{s} neexistuje"
                assert s not in ZAKAZANE_SLOUPCE, f"⛔ {tabulka}.{s} je zakázaný sloupec"


def test_tabulka_neni_zaroven_v_kategorii_i_v_nikdy_2026_10_23():
    v_kat = {t for k in K.KATEGORIE.values() for t in k.sloupce}
    assert not v_kat & set(K.NIKDY_NEEXPORTOVAT)


def test_jadro_povinne_a_volitelne_vychozi_vypnute_2026_10_23():
    assert set(K.JADRO) == {"glucose", "insulin", "carbs", "rescue", "profile", "sensors"}
    for k, v in K.KATEGORIE.items():
        assert v.vychozi is (k in K.JADRO), k  # ⛔ předzaškrtnuté volitelné
    with pytest.raises(K.JadroNelzeVypnout):
        K.normalizuj_kategorie({"glucose": False})
    assert K.normalizuj_kategorie({"glucose": False}, prisne=False)["glucose"] is True
    with pytest.raises(ValueError):
        K.normalizuj_kategorie({"neexistuje": True})


def test_nazvy_jidel_jdou_poznamky_ne_2026_10_23():
    """⭐ Majitel 23. 10. 2026 (varianta C): názvy jídel vždy; ⛔ poznámky."""
    assert "meal_name_snapshot" in K.KATEGORIE["carbs"].sloupce["meal_events"]
    assert K.NAZVY_JIDEL_OBSAZENY is True
    for k in K.KATEGORIE.values():
        assert "note" not in k.sloupce.get("meal_events", ())


def test_kategorie_jidel_jen_vychozi_jinak_other_2026_10_23():
    assert K.kod_kategorie_jidla("Snídaně") == "breakfast"
    assert K.kod_kategorie_jidla("  oběd ") == "lunch"
    assert K.kod_kategorie_jidla("Rychlé CU") == "quick_carbs"
    assert K.kod_kategorie_jidla("Oběd u Jany") == "other"
    assert K.kod_kategorie_jidla(None) == "other"


ZAKAZANE_IMPORTY = {"httpx", "requests", "smtplib", "aiohttp", "urllib.request",
                    "aiosmtplib", "http.client", "socket", "ftplib"}


def test_h4_exporter_nic_neodesila_2026_10_23():
    nalezy = []
    for p in sorted((BACKEND / "services" / "donation").rglob("*.py")):
        strom = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(strom):
            jmena = []
            if isinstance(n, ast.Import):
                jmena = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module:
                jmena = [n.module] + [f"{n.module}.{a.name}" for a in n.names]
            for j in jmena:
                if any(j == z or j.startswith(z + ".") for z in ZAKAZANE_IMPORTY):
                    nalezy.append(f"{p.name}: {j}")
    assert not nalezy, f"⛔ H-4: exportér nesmí nic odesílat: {nalezy}"


def test_h3_h1_exporter_neimportuje_davku_ani_alarmy_2026_10_23():
    zakazane = ("bolus_calculator_service", "iob_service", "post_meal_monitor",
                "proactive_alerts", "risk_monitor", "notification_service")
    for p in sorted((BACKEND / "services" / "donation").rglob("*.py")):
        zdroj = p.read_text(encoding="utf-8")
        for z in zakazane:
            assert not re.search(rf"^\s*(from|import)\s+[\w.]*{z}", zdroj, re.M), (p.name, z)


def test_k9_historie_je_append_only_2026_10_23():
    vzor = re.compile(r"(update|delete)\(\s*(UserProfileHistory|[\"']?user_profile_history)")
    sql = re.compile(r"(UPDATE|DELETE\s+FROM)\s+user_profile_history", re.I)
    nalezy = []
    for p in BACKEND.rglob("*.py"):
        rel = p.relative_to(BACKEND).as_posix()
        if rel.startswith(("tests/", ".venv", "migrations/")) or "/." in "/" + rel:
            continue
        zdroj = p.read_text(encoding="utf-8", errors="ignore")
        if vzor.search(zdroj) or sql.search(zdroj):
            nalezy.append(rel)
    assert not nalezy, f"⛔ user_profile_history je append-only: {nalezy}"
