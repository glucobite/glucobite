"""F9 (23. 10. 2026) — exportér bez DB: model → soubory → ZIP → age.

⭐ Dnes spadne (exportér neexistuje) → po implementaci projde.
* všechny soubory validní proti ``backend/contracts/donation/v1/*.schema.json``,
  rozbitý balíček validací NEPROJDE;
* manifest: SHA-256 a velikosti souborů sedí, ``preview_sha256`` sedí;
* ``preview.txt`` = prvních 5 dokumentů doslova (z hotových bajtů);
* DK11: ISF NULL ⇒ ``sens: []`` + důvod; chybějící sacharidy ⇒ bez ``carbs``
  + důvod; ⛔ nikde 0 místo null; H-2: 37,4 g ⇒ 37,4;
* ⛔ úniky: poznámka „Jan Novák, Brno“ a sériové číslo nejsou v žádném bajtu;
* ZIP deterministický; age: testovací klíč vygenerovaný V TESTU (⛔ v repu).
* varianta C (majitel 23. 10.): název jídla je v ``gb_food_name`` i v náhledu.
"""
from __future__ import annotations

import hashlib
import io
import json
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")
import pyrage  # noqa: E402

from services.donation import cteni  # noqa: E402
from services.donation import model as M  # noqa: E402
from services.donation.balicek import sestav_balicek, zip_deterministicky  # noqa: E402
from services.donation.identita import Tajemstvi  # noqa: E402
from services.donation.kategorie import KATEGORIE  # noqa: E402
from services.donation.konfigurace import Prijemce, otisk  # noqa: E402
from services.donation.manifest import schema_sha256  # noqa: E402
from services.donation.sluzba import sestav_soubory  # noqa: E402

KONTRAKTY = Path(__file__).resolve().parents[1] / "contracts" / "donation" / "v1"
T0 = datetime(2026, 3, 28, 22, 0, tzinfo=timezone.utc)  # přes přechod na letní čas
TAJ = Tajemstvi(b"\x01" * 32, -7 * 100, "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567")
VSE = {k: True for k in KATEGORIE}
UNIK_POZNAMKA = "Jan Novák, Brno"
UNIK_SERIAL = "SN-ABC123XYZ"


def _model(kategorie=None) -> M.ExportniModel:
    m = M.ExportniModel(kategorie=dict(kategorie or VSE), zony=[(None, "Europe/Prague")])
    # Řádky jdou PŘES funkce čtení (jako z DB), vč. zakázaných sloupců navíc.
    for i in range(8):
        cteni.radek_sekvencni("glucose_readings", {
            "id": i + 1, "value": 5.0 + i / 10, "timestamp": T0 + timedelta(minutes=5 * i),
            "source": "libre_llu", "quality_flag": None, "is_calibration": False,
            "is_deleted": False, "sensor_serial": UNIK_SERIAL}, m)
    cteni.radek_sekvencni("glucose_readings", {
        "id": 99, "value": 4.0, "timestamp": T0, "source": "mock", "is_deleted": False}, m)
    cteni.radek_sekvencni("glucose_readings", {
        "id": 98, "value": 4.0, "timestamp": T0, "is_deleted": True}, m)
    cteni.radek_sekvencni("meal_events", {
        "id": 7, "timestamp": T0, "nutrition_carbs_g": 37.4, "nutrition_source": "catalog",
        "category_snapshot": "Snídaně", "meal_name_snapshot": "Rohlík s máslem",
        "note": UNIK_POZNAMKA, "deleted_at": None, "nutrition_fat_g": None,
        "nutrition_protein_g": 3.0, "nutrition_fiber_g": None, "nutrition_kcal": 210}, m)
    cteni.radek_sekvencni("meal_events", {
        "id": 8, "timestamp": T0 + timedelta(hours=5), "nutrition_carbs_g": None,
        "category_snapshot": "U Jany", "meal_name_snapshot": "Oběd", "deleted_at": None}, m)
    cteni.radek_sekvencni("insulin_doses", {
        "id": 3, "amount": 4.5, "insulin_type": "rapid", "insulin_subtype": "fiasp",
        "source": "nfc_pen", "timestamp": T0, "meal_event_id": 7, "bolus_suggestion_id": 11,
        "pizza_label": None, "is_prime": False, "is_deleted": False, "note": UNIK_POZNAMKA,
        "pen_serial": UNIK_SERIAL, "created_at": T0, "updated_at": T0}, m)
    cteni.radek_sekvencni("insulin_doses", {
        "id": 4, "amount": 0.5, "insulin_type": "rapid", "timestamp": T0, "is_prime": True}, m)
    cteni.radek_sekvencni("insulin_doses", {
        "id": 5, "amount": 12, "insulin_type": "long", "insulin_subtype": None,
        "source": "manual", "timestamp": T0 + timedelta(hours=1), "is_prime": False,
        "is_deleted": False, "created_at": T0, "updated_at": T0 + timedelta(hours=2)}, m)
    cteni.radek_sekvencni("rescue_events", {
        "id": 2, "timestamp": T0, "carbs_grams": 15, "carbs_source": "declared",
        "carb_type": "glucose", "unit_type": "tablet", "amount": 3, "is_deleted": False}, m)
    cteni.radek_okenkovy("sensor_sessions", {
        "id": 1, "started_at": T0 - timedelta(days=3), "ended_at": T0, "sensor_type": "libre3",
        "expected_duration_days": 14, "is_deleted": False, "updated_at": T0,
        "sensor_serial": UNIK_SERIAL}, m)
    cteni.radek_okenkovy("bolus_suggestions", {
        "id": 11, "created_at": T0, "suggested_dose": 4.5, "actual_dose": 4.5,
        "observed_dose": None, "override_amount": None, "correction_dose": 0.5,
        "iob_adjustment": -0.2, "trend_adjustment": None, "current_cgm": 7.1,
        "current_iob": 0.3, "current_trend": "flat", "isf_used": 2.5, "target_used": 6.0,
        "confidence": "high", "guardrails_triggered": [], "druh": "jidlo",
        "delayed_absorption": False, "kontext_aktivity": {"poznamka": UNIK_POZNAMKA}}, m)
    cteni.radek_okenkovy("iob_timeline", {"id": 1, "timestamp": T0, "iob_value": None,
                                          "calculation_basis": "doses"}, m)
    cteni.radek_okenkovy("notification_log", {
        "id": 1, "type": "hypo", "fired_at": T0, "cgm_value": 3.4, "threshold": 3.9,
        "outcome": "hit", "title": UNIK_POZNAMKA, "body": UNIK_POZNAMKA}, m)
    cteni.radek_okenkovy("missed_bolus_events", {
        "id": 1, "meal_event_id": 7, "timestamp": T0, "cgm_rise_mmol": 3.0,
        "severity": "high", "confirmed": None}, m)
    cteni.radek_okenkovy("garmin_daily_data", {
        "id": 1, "date": date(2026, 3, 28), "steps": 1000, "source": "garmin",
        "updated_at": T0, "avg_spo2": None}, m)
    cteni.radek_okenkovy("garmin_activities", {
        "id": 1, "started_at": T0, "ended_at": T0 + timedelta(hours=1), "duration_s": 3600,
        "sport": 1, "sub_sport": 0, "distance_m": 5000, "device_id": UNIK_SERIAL,
        "updated_at": T0}, m)
    cteni.radek_okenkovy("oura_daily_sleep", {
        "id": 1, "date": date(2026, 3, 28), "score": 80, "bedtime_start": T0,
        "bedtime_end": T0 + timedelta(hours=8), "oura_id": UNIK_SERIAL,
        "raw_json": {"x": UNIK_POZNAMKA}, "created_at": T0}, m)
    cteni.radek_okenkovy("oura_daily_readiness", {"id": 1, "date": date(2026, 3, 28),
                                                  "score": 70, "created_at": T0}, m)
    cteni.radek_okenkovy("oura_heartrate", {"id": 1, "timestamp": T0, "bpm": 60}, m)
    cteni.radek_okenkovy("health_connect_daily", {
        "id": 1, "date": date(2026, 3, 28), "steps": 10, "data_sources": UNIK_POZNAMKA,
        "updated_at": T0}, m)
    cteni.radek_okenkovy("health_connect_hr_readings", {"id": 1, "timestamp": T0,
                                                        "heart_rate": 70}, m)
    from services.profile_history import IntervalParametru

    m.profily = cteni.intervaly_profilu(
        [IntervalParametru(start=None, hodnoty={"icr": 10.0, "isf_manual": None,
                                                 "target_low": 3.9, "target_high": 10.0,
                                                 "timezone": "Europe/Prague"},
                           known_valid_since=T0 - timedelta(days=30),
                           reason="historie_pred_0104_nezaznamenana"),
         IntervalParametru(start=T0, hodnoty={"icr": 12.0, "isf_manual": 2.5,
                                              "target_low": 4.0, "target_high": 9.0})],
        [{"insulin_subtype": "fiasp", "dia_min": 240, "peak_min": 55, "source": "migrace",
          "created_at": T0 - timedelta(days=60), "revoked_at": None}])
    return m


@pytest.fixture(scope="module")
def klic():
    return pyrage.x25519.Identity.generate()  # ⭐ vzniká v testu, ⛔ v repu


@pytest.fixture(scope="module")
def balik(klic):
    rec = str(klic.to_public())
    prijemci = [Prijemce("test", rec, otisk(rec))]
    soubory, souhrn = sestav_soubory(_model(), TAJ, donation_id=str(uuid.uuid4()),
                                     donor_id=str(uuid.uuid4()), package_seq=1,
                                     recipients=prijemci)
    return soubory, souhrn, rec


def _schema(nazev: str) -> dict:
    return json.loads((KONTRAKTY / f"{nazev}.schema.json").read_text(encoding="utf-8"))


def _validuj(nazev: str, obj) -> None:
    schema = _schema(nazev)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(obj)


def test_vsechny_soubory_projdou_schematem_2026_10_23(balik):
    soubory, _s, _r = balik
    assert {"manifest.json", "meta.json", "preview.txt", "entries.json", "treatments.json",
            "profile.json", "devicestatus.json", "gb_alerts.json", "garmin.json", "oura.json",
            "health_connect.json", "body.json", "deleted.json"} == set(soubory)
    for n, b in soubory.items():
        if n.endswith(".json"):
            _validuj(n.removesuffix(".json"), json.loads(b))


def test_rozbity_balicek_schematem_neprojde_2026_10_23(balik):
    soubory, _s, _r = balik
    entries = json.loads(soubory["entries.json"])
    entries[0]["sgv"] = "x"
    with pytest.raises(jsonschema.ValidationError):
        _validuj("entries", entries)
    tr = json.loads(soubory["treatments.json"])
    tr[0]["note"] = "volný text"  # ⛔ pole mimo allowlist
    with pytest.raises(jsonschema.ValidationError):
        _validuj("treatments", tr)
    man = json.loads(soubory["manifest.json"])
    del man["withdrawal_proof"]
    with pytest.raises(jsonschema.ValidationError):
        _validuj("manifest", man)


def test_revocation_schema_2026_10_23():
    _validuj("revocation", {"format": "glucobite-donation", "format_version": "1.0.0",
                            "kind": "revocation", "donor_id": str(uuid.uuid4()),
                            "revocation_code": TAJ.revocation_code, "scope": "all"})


def test_manifest_otisky_sedi_2026_10_23(balik):
    soubory, souhrn, rec = balik
    man = json.loads(soubory["manifest.json"])
    popis = {f["path"]: f for f in man["files"]}
    assert set(popis) == set(soubory) - {"manifest.json"}
    for n, f in popis.items():
        assert f["sha256"] == hashlib.sha256(soubory[n]).hexdigest()
        assert f["bytes"] == len(soubory[n])
    assert man["preview_sha256"] == hashlib.sha256(soubory["preview.txt"]).hexdigest()
    assert man["schema_sha256"] == schema_sha256()
    assert man["recipients"] == [{"label": "test", "fingerprint": otisk(rec)}]
    assert man["withdrawal_proof"] == "sha256:" + hashlib.sha256(
        ("gb-revoke-v1:" + TAJ.revocation_code).encode()).hexdigest()
    assert man["gb_meal_names"] is True
    assert json.loads(soubory["meta.json"])["gb_meal_names"] is True
    assert souhrn["manifest_sha256"] == hashlib.sha256(soubory["manifest.json"]).hexdigest()


def test_nahled_obsahuje_prvnich_5_dokumentu_doslova_2026_10_23(balik):
    soubory, _s, _r = balik
    nahled = soubory["preview.txt"].decode("utf-8")
    entries = json.loads(soubory["entries.json"])
    for d in entries[:5]:
        assert json.dumps(d, ensure_ascii=False, sort_keys=True, indent=2) in nahled
    assert json.dumps(entries[5], ensure_ascii=False, sort_keys=True, indent=2) not in nahled
    assert "letního" in nahled  # věta R1
    assert "Rohlík s máslem" in nahled  # ⭐ varianta C: název jídla je vidět


def test_dk11_chybejici_neni_nula_a_vstupy_beze_zmeny_2026_10_23(balik):
    soubory, _s, _r = balik
    tr = json.loads(soubory["treatments.json"])
    jidla = [d for d in tr if d.get("gb_kind") == "meal"]
    s_carbs = next(d for d in jidla if "carbs" in d)
    bez = next(d for d in jidla if "carbs" not in d)
    assert s_carbs["carbs"] == 37.4  # H-2: uložená hodnota beze změny
    assert s_carbs["gb_food_name"] == "Rohlík s máslem"
    assert s_carbs["gb_category"] == "breakfast"
    assert bez["gb_category"] == "other"  # vlastní název kategorie ⛔
    assert bez["gb_missing"]["carbs"] == "sacharidy_neuvedeny"
    assert "fat" not in s_carbs and s_carbs["gb_missing"]["fat"] == "neuvedeno"
    profily = json.loads(soubory["profile.json"])
    prvni = profily[0]
    assert prvni["startDate"] is None
    assert prvni["gb_valid_from_unknown_reason"] == "historie_pred_0104_nezaznamenana"
    assert prvni["store"]["gb"]["sens"] == []
    assert prvni["gb_missing"]["sens"] == "isf_neni_rucne_nastaveno"
    assert prvni["store"]["gb"]["basal"] == []
    ds = json.loads(soubory["devicestatus.json"])[0]
    assert "iob" not in ds["iob"] and ds["gb_missing"]["iob"] == "neulozeno"


def test_filtry_a_nahrobky_2026_10_23(balik):
    soubory, souhrn, _r = balik
    assert souhrn["dropped"] == {"mock": 1, "prime_pera": 1}
    deleted = json.loads(soubory["deleted.json"])
    assert [d["gb_table"] for d in deleted] == ["glucose_readings"]
    assert len(json.loads(soubory["entries.json"])) == 8


def test_zadny_unik_volneho_textu_ani_serioveho_cisla_2026_10_23(balik):
    soubory, _s, _r = balik
    z = zip_deterministicky(soubory)
    for b in [z, *soubory.values()]:
        assert UNIK_POZNAMKA.encode("utf-8") not in b
        assert UNIK_SERIAL.encode("utf-8") not in b
        assert b"Europe/Prague" not in b  # ⛔ IANA zóna
    with zipfile.ZipFile(io.BytesIO(z)) as zf:
        for n in zf.namelist():
            assert UNIK_POZNAMKA.encode() not in zf.read(n)


def test_zip_je_deterministicky_a_plochy_2026_10_23(balik):
    soubory, _s, _r = balik
    assert zip_deterministicky(soubory) == zip_deterministicky(dict(reversed(soubory.items())))
    with zipfile.ZipFile(io.BytesIO(zip_deterministicky(soubory))) as zf:
        assert zf.namelist() == sorted(soubory)
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in zf.infolist())
    with pytest.raises(ValueError):
        zip_deterministicky({"../x.json": b"{}"})


def test_age_sifrovani_jen_pro_prijemce_2026_10_23(balik, klic):
    soubory, _s, rec = balik
    data = sestav_balicek(soubory, [rec])
    assert data.startswith(b"age-encryption.org/v1\n")
    assert UNIK_POZNAMKA.encode() not in data and b"entries.json" not in data
    zip_bytes = pyrage.decrypt(data, [klic])
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        assert zf.read("manifest.json") == soubory["manifest.json"]
    cizi = pyrage.x25519.Identity.generate()
    with pytest.raises(Exception):
        pyrage.decrypt(data, [cizi])


def test_event_uid_stejny_ve_dvou_balicich_2026_10_23(klic):
    rec = str(klic.to_public())
    p = [Prijemce("test", rec, otisk(rec))]
    a, _ = sestav_soubory(_model(), TAJ, donation_id=str(uuid.uuid4()),
                          donor_id=str(uuid.uuid4()), package_seq=1, recipients=p)
    b, _ = sestav_soubory(_model(), TAJ, donation_id=str(uuid.uuid4()),
                          donor_id=str(uuid.uuid4()), package_seq=2, recipients=p)
    ua = [d["identifier"] for d in json.loads(a["entries.json"])]
    ub = [d["identifier"] for d in json.loads(b["entries.json"])]
    assert ua == ub and len(set(ua)) == len(ua)


def test_vypnute_kategorie_nemaji_soubor_2026_10_23(klic):
    rec = str(klic.to_public())
    kat = {k: v.vychozi for k, v in KATEGORIE.items()}
    soubory, _ = sestav_soubory(_model(kat), TAJ, donation_id=str(uuid.uuid4()),
                                donor_id=str(uuid.uuid4()), package_seq=1,
                                recipients=[Prijemce("t", rec, otisk(rec))])
    for n in ("garmin.json", "oura.json", "health_connect.json", "gb_alerts.json",
              "devicestatus.json"):
        assert n not in soubory
    tr = json.loads(soubory["treatments.json"])
    assert not any(d["eventType"] == "Bolus Wizard" for d in tr)
    assert all("protein" not in d for d in tr)  # makra vypnutá
    man = json.loads(soubory["manifest.json"])
    assert "garmin" in man["categories_off"] and "glucose" in man["categories_on"]
