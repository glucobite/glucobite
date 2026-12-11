"""F9 (23. 10. 2026) — výchozí VYPNUTO (H-5, DK11), příjemci, plánovač, limity (bez DB).

⭐ Dnes spadne (darování neexistuje) → po implementaci projde.
* ``DONATION_ENABLED=false`` ⇒ ``server_disabled``; tik plánovače ⛔ nesáhne na DB;
* prázdní / neplatní / přepsaní příjemci ⇒ správný ``reason_code`` (fail-closed);
* každý ``reason_code`` je ze seznamu (mobil k němu má text);
* časový strop stavby ⇒ ``timeout`` (⛔ výjimka ven).
"""
from __future__ import annotations

import asyncio
import json

import pytest

from config import settings
from services.donation import konfigurace as K
from tasks import task_registry as reg


class _ZakazanaDB:
    """Session factory, která SPADNE při jakémkoli použití."""

    def __call__(self):
        raise AssertionError("⛔ H-5: při vypnutém darování žádný DB dotaz")


def test_vychozi_konfigurace_je_vypnuta_2026_10_23():
    assert settings.donation_enabled is False
    data = json.loads(K.VYCHOZI_SOUBOR_PRIJEMCU.read_text(encoding="utf-8"))
    # RUN9b (10. 11. 2026): majitel dodal veřejný klíč ⇒ v repu je přesně jeden
    # aktivní příjemce `hlavni` (fáze 2). Výchozí flag je dál VYPNUTO.
    assert data["format_version"] == 1
    assert [(r["label"], r["status"]) for r in data["recipients"]] == [("hlavni", "active")]
    for r in data["recipients"]:
        assert r["recipient"].startswith("age1")
        assert r["fingerprint"] == K.otisk(r["recipient"])
    import re

    # ⛔ Soukromý klíč (AGE-SECRET-KEY-1 + 58 znaků) v repu nikdy.
    assert not re.search(r"AGE-SECRET-KEY-1[0-9A-Z]{20,}",
                         K.VYCHOZI_SOUBOR_PRIJEMCU.read_text(encoding="utf-8"))
    d = K.dostupnost_serveru()
    assert (d.available, d.reason_code) == (False, K.R_SERVER_DISABLED)


@pytest.mark.asyncio
async def test_tik_planovace_pri_vypnuti_nesaha_na_db_2026_10_23(monkeypatch):
    from tasks import donation_export_monitor as mon

    monkeypatch.setattr(settings, "donation_enabled", False)
    reg.reset_for_tests()
    assert await mon.jeden_tik(session_factory=_ZakazanaDB()) == 0
    rec = reg._tasks[mon.TASK_NAME]
    assert rec["success_count"] == 1 and rec["error_count"] == 0


def test_planovac_je_registrovany_a_ma_zamek_2026_10_23():
    from utils.db_locks import SCHEDULER_LOCK_IDS

    assert reg.TASK_DONATION_EXPORT in reg.EXPECTED_TASKS
    assert SCHEDULER_LOCK_IDS["donation_export_monitor"] == 13
    assert len(set(SCHEDULER_LOCK_IDS.values())) == len(SCHEDULER_LOCK_IDS)
    main = (K.VYCHOZI_SOUBOR_PRIJEMCU.parents[2] / "main.py").read_text(encoding="utf-8")
    assert "schedule_donation_export_monitor()" in main
    assert "donation_router" in main


def _zapni(monkeypatch, *, env="", soubor=""):
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_recipients", env)
    monkeypatch.setattr(settings, "donation_recipients_file", soubor)


def test_bez_prijemcu_no_recipients_2026_10_23(monkeypatch, tmp_path):
    # RUN9b: výchozí soubor už klíč má ⇒ pojistka „bez klíče nic“ přes podvržený prázdný soubor.
    prazdny = tmp_path / "prazdny.json"
    prazdny.write_text(json.dumps({"format_version": 1, "recipients": [], "revoked": []}),
                       encoding="utf-8")
    _zapni(monkeypatch, soubor=str(prazdny))
    assert K.dostupnost_serveru().reason_code == K.R_NO_RECIPIENTS


def test_vychozi_soubor_s_klicem_majitele_server_prijme_2026_11_10(monkeypatch):
    """RUN9b fáze 2: klíč `hlavni` v repu ⇒ server ho přijme (ne `recipients_invalid`)."""
    pytest.importorskip("pyrage")
    _zapni(monkeypatch)
    prijemci, kod, env = K.nacti_prijemce()
    assert (kod, env) == (K.R_OK, False)
    assert [p.label for p in prijemci] == ["hlavni"]
    d = K.dostupnost_serveru()
    assert (d.available, d.reason_code) == (True, K.R_OK)


def test_neplatny_prijemce_shodi_celou_sadu_2026_10_23(monkeypatch, tmp_path):
    import pyrage
    dobry = str(pyrage.x25519.Identity.generate().to_public())
    soubor = tmp_path / "r.json"
    soubor.write_text(json.dumps({"format_version": 1, "recipients": [
        {"label": "a", "recipient": dobry, "status": "active"},
        {"label": "b", "recipient": "age1neplatny", "status": "active"}], "revoked": []}),
        encoding="utf-8")
    _zapni(monkeypatch, soubor=str(soubor))
    assert K.dostupnost_serveru().reason_code == K.R_RECIPIENTS_INVALID


def test_platny_prijemce_a_spatny_otisk_2026_10_23(monkeypatch, tmp_path):
    import pyrage
    dobry = str(pyrage.x25519.Identity.generate().to_public())
    soubor = tmp_path / "r.json"
    soubor.write_text(json.dumps({"format_version": 1, "recipients": [
        {"label": "hlavni", "recipient": dobry, "fingerprint": K.otisk(dobry)}],
        "revoked": []}), encoding="utf-8")
    _zapni(monkeypatch, soubor=str(soubor))
    d = K.dostupnost_serveru()
    assert d.available and d.reason_code == K.R_OK and d.recipients[0].label == "hlavni"
    assert len(K.otisk_kratky(d.recipients[0].fingerprint).replace(" ", "")) == 16
    soubor.write_text(json.dumps({"format_version": 1, "recipients": [
        {"label": "hlavni", "recipient": dobry, "fingerprint": "sha256:" + "0" * 64}],
        "revoked": []}), encoding="utf-8")
    assert K.dostupnost_serveru().reason_code == K.R_RECIPIENTS_INVALID


def test_odvolany_otisk_se_nepouzije_2026_10_23(monkeypatch, tmp_path):
    import pyrage
    dobry = str(pyrage.x25519.Identity.generate().to_public())
    soubor = tmp_path / "r.json"
    soubor.write_text(json.dumps({"format_version": 1, "recipients": [
        {"label": "stary", "recipient": dobry}],
        "revoked": [{"fingerprint": K.otisk(dobry), "revoked": "2026-10-23"}]}),
        encoding="utf-8")
    _zapni(monkeypatch, soubor=str(soubor))
    assert K.dostupnost_serveru().reason_code == K.R_NO_RECIPIENTS


def test_prijemce_z_env_se_prizna_2026_10_23(monkeypatch):
    import pyrage
    dobry = str(pyrage.x25519.Identity.generate().to_public())
    _zapni(monkeypatch, env=f"muj={dobry}")
    d = K.dostupnost_serveru()
    assert d.available and d.recipients_overridden_by_env is True


def test_seznam_duvodu_je_uplny_2026_10_23():
    assert len(set(K.REASON_CODES)) == len(K.REASON_CODES)
    for kod in ("ok", "server_disabled", "no_recipients", "recipients_invalid",
                "encryption_unavailable", "consent_missing", "user_disabled", "revoked",
                "identity_secret_unreadable", "disk_low", "outbox_unwritable", "building",
                "timeout", "too_large", "rotace", "nevime"):
        assert kod in K.REASON_CODES


@pytest.mark.asyncio
async def test_casovy_strop_stavby_vrati_timeout_2026_10_23(monkeypatch):
    from services.donation import sluzba

    async def _pomale(*_a, **_k):
        await asyncio.sleep(5)

    monkeypatch.setattr(sluzba, "_postav", _pomale)
    monkeypatch.setattr(settings, "donation_build_timeout_s", 0.05)
    oznaceno = []

    async def _oznac(_sf, pid, status, reason, uid):
        oznaceno.append((pid, status, reason))

    monkeypatch.setattr(sluzba, "_oznac", _oznac)
    kod = await sluzba.postav_balicek(1, "manual", package_id=77, session_factory=_ZakazanaDB())
    assert kod == K.R_TIMEOUT
    assert oznaceno == [(77, "failed", "timeout")]


@pytest.mark.asyncio
async def test_neocekavana_chyba_stavby_nevyleti_2026_10_23(monkeypatch):
    from services.donation import sluzba

    async def _rozbite(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(sluzba, "_postav", _rozbite)
    oznaceno = []

    async def _oznac(_sf, pid, status, reason, uid):
        oznaceno.append(reason)

    monkeypatch.setattr(sluzba, "_oznac", _oznac)
    assert await sluzba.postav_balicek(1, "manual", package_id=5,
                                       session_factory=_ZakazanaDB()) == K.R_NEVIME
    assert oznaceno == ["nevime"]


def test_odchozi_slozka_neni_pod_upload_dir_2026_10_23():
    import os

    from services.donation import odchozi

    koren = os.path.abspath(odchozi.koren())
    upload = os.path.abspath(settings.upload_dir)
    assert not (koren + os.sep).startswith(upload + os.sep)
    assert os.path.dirname(koren) == os.path.dirname(upload)


def test_zapis_atomicky_a_maly_disk_2026_10_23(monkeypatch, tmp_path):
    from services.donation import odchozi

    monkeypatch.setattr(settings, "donation_outbox_dir", str(tmp_path / "out"))
    monkeypatch.setattr(settings, "donation_min_free_disk_bytes", 0)
    cesta = odchozi.zapis_atomicky(3, "a.gbdonation", b"xyz")
    assert open(cesta, "rb").read() == b"xyz"
    assert not [n for n in __import__("os").listdir(tmp_path / "out" / "3") if n.endswith(".tmp")]
    monkeypatch.setattr(settings, "donation_min_free_disk_bytes", 10 ** 18)
    with pytest.raises(odchozi.MaloMista):
        odchozi.zapis_atomicky(3, "b.gbdonation", b"x")
    with pytest.raises(ValueError):
        odchozi.cesta_souboru(3, "../etc")
