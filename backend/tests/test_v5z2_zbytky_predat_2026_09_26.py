"""V5-Z2 — zbytky z PREDAT pro backend (audit 2026-09-23, vlna V5).

* **V5-B Předat 2** — týdenní úklid ``cleanup_all`` dočistí koš po smazaných
  účtech (``uklid_kose``) a zopakuje nedokončený výmaz de-id artefaktů
  (``opakuj_nedokonceny_vymaz``) **s commitem**.
* **V5-B Předat 3** — odpověď ``DELETE /account`` nese ``files_cleanup_pending``.
* **V5-B Předat 4** — nové klíče logu jsou na allowlistu (⛔ kromě ``trash_path``,
  která nese user_id).
* **V5-B Předat 5** — podklad pro právníka odkazuje na EXISTUJÍCÍ testy.
* **V5-B Předat 6** — ``garmin_service.sync_all_users`` přeskočí deaktivovaný účet.
* **V2b-4 / O60** — ``/foods/search``: deduplikace OFF podle barcode, jinak jména
  (výrobek B stejného jména jako A v cache se už neskryje).
* **V2b-7 / O67** — ``PUT /meals/{id}`` s explicitním ``carbs_grams: null`` =
  „nevím" (⛔ ne „beze změny"); vynechané pole dál „beze změny".

⭐ Každý test dnes spadne, kromě výslovně označených regresních pojistek.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select

from config import settings
from models.user import User
from utils.security import hash_password

REPO = Path(__file__).resolve().parents[2]


class _SessionShim:
    def __init__(self, db):
        self._db = db

    async def __aenter__(self):
        return self._db

    async def __aexit__(self, *exc):
        return False


async def _user(db, jmeno: str, *, aktivni: bool = True) -> User:
    u = User(
        email=f"{jmeno}@glucobite.local", username=jmeno,
        hashed_password=hash_password("ZbytkyPredat123!"), is_active=aktivni,
    )
    db.add(u)
    await db.flush()
    return u


# ═════════════════════════════════════════════════════════════════════════════
# V5-B Předat 2 — týdenní úklid
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_cleanup_all_docisti_kos_a_nedokonceny_vymaz(db, monkeypatch, tmp_path):
    """Modelová situace: pacient si v úterý smazal účet, jedna fotka nešla
    smazat (zůstala v koši) a jeden de-id artefakt odvolaného subjektu taky
    ne. Nedělní úklid obojí dočistí — bez dalšího odvolání."""
    import cleanup_tasks
    from services import training_suppression as ts

    # koš po smazaném účtu
    kos = Path(settings.upload_dir) / ".trash" / "999999-20260922T030000000000"
    kos.mkdir(parents=True, exist_ok=True)
    (kos / "foto.webp").write_bytes(b"data")

    # nedokončený výmaz artefaktu potlačeného subjektu
    sid = "gb-v5z2-uklid"
    soubor = tmp_path / "deid_uklid.json"
    soubor.write_text("{}", encoding="utf-8")
    art = await ts.register_artifact(db, "art-v5z2-uklid", str(soubor), [sid], 1)
    await ts.suppress_subject(db, sid)
    await db.flush()

    # ostatní úklidy vypnout (netýkají se tohohle testu), session = testovací
    for jmeno in (
        "cleanup_deleted_events", "cleanup_expired_tokens", "cleanup_app_event_log",
        "cleanup_app_error_log", "cleanup_notification_log",
        "cleanup_garmin_realtime_readings", "cleanup_garmin_ciq_samples",
        "audit_glucose_readings_growth",
    ):
        async def _nic(*a, **k):
            return None
        monkeypatch.setattr(cleanup_tasks, jmeno, _nic)
    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: _SessionShim(db))
    commity = []
    puvodni_commit = db.commit

    async def _commit():
        commity.append(1)
        await puvodni_commit()

    monkeypatch.setattr(db, "commit", _commit)

    try:
        await cleanup_tasks.cleanup_all()
    finally:
        shutil.rmtree(Path(settings.upload_dir) / ".trash", ignore_errors=True)

    assert not (kos / "foto.webp").exists(), "koš po smazaném účtu zůstal"
    await db.refresh(art)
    assert art.deleted_at is not None, "nedokončený výmaz artefaktu se nezopakoval"
    assert not soubor.exists()
    assert commity, "výmaz artefaktu se necommitnul (deleted_at by po úklidu zmizel)"


@pytest.mark.asyncio
async def test_uklid_zbytku_selhani_neshodi_ostatni_uklid(monkeypatch):
    """Regresní pojistka tvaru: chyba dočištění ⇒ logger.exception, zbytek
    úklidu doběhne (stejně jako audit růstu glykémií)."""
    import cleanup_tasks

    volano = []
    for jmeno in (
        "cleanup_deleted_events", "cleanup_expired_tokens", "cleanup_app_event_log",
        "cleanup_app_error_log", "cleanup_notification_log",
        "cleanup_garmin_realtime_readings", "cleanup_garmin_ciq_samples",
        "audit_glucose_readings_growth",
    ):
        async def _spion(*a, _j=jmeno, **k):
            volano.append(_j)
        monkeypatch.setattr(cleanup_tasks, jmeno, _spion)

    def _spadne():
        raise OSError("disk")

    from services import data_subject_service
    monkeypatch.setattr(data_subject_service, "uklid_kose", _spadne)

    class _Rozbita:
        async def __aenter__(self):
            raise RuntimeError("db pryč")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: _Rozbita())
    await cleanup_tasks.cleanup_all()
    assert "audit_glucose_readings_growth" in volano
    assert "cleanup_garmin_ciq_samples" in volano


# ═════════════════════════════════════════════════════════════════════════════
# V5-B Předat 3 — files_cleanup_pending v odpovědi smazání účtu
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_smazani_uctu_vraci_files_cleanup_pending(client, auth_headers, monkeypatch):
    from services.data_subject_service import DataSubjectService

    async def _reauth(self, *a, **k):
        return None

    async def _hard_delete(self, *a, **k):
        return {
            "deleted": {"glucose_readings": 3},
            "files_deleted": 1,
            "files_cleanup_pending": 2,
            "training_suppressed": True,
            "artifacts_purged": 0,
        }

    monkeypatch.setattr(DataSubjectService, "require_password_reauth", _reauth)
    monkeypatch.setattr(DataSubjectService, "hard_delete", _hard_delete)
    r = await client.request(
        "DELETE", "/api/v1/account", headers=auth_headers,
        json={"confirm": True, "password": "cokoli"},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["files_deleted"] == 1  # mobil čte tohle — beze změny
    assert data["files_cleanup_pending"] == 2


# ═════════════════════════════════════════════════════════════════════════════
# V5-B Předat 4 — allowlist logu
# ═════════════════════════════════════════════════════════════════════════════

def test_allowlist_nese_nove_klice_v5b_bez_cesty_kose():
    from utils.log_redaction import LOG_CONTEXT_ALLOWLIST, redact_log_context

    for klic in ("files_pending", "artifacts_failed", "potlaceno", "zablokovano", "vadne_radky"):
        assert klic in LOG_CONTEXT_ALLOWLIST, klic
    # ⛔ cesta v koši nese user_id (`.trash/<uid>-<čas>`)
    assert "trash_path" not in LOG_CONTEXT_ALLOWLIST
    ctx, dropped = redact_log_context({"files_pending": 2, "trash_path": "/app/uploads/.trash/42-x"})
    assert ctx == "files_pending=2"
    assert dropped == 1


# ═════════════════════════════════════════════════════════════════════════════
# V5-B Předat 5 — podklad pro právníka neodkazuje na neexistující test
# ═════════════════════════════════════════════════════════════════════════════

# G-2 (19. 11. 2026): test_podklad_pro_pravnika_odkazuje_na_existujici_testy -> test_v5z2_zbytky_predat_soukrome_2026_11_19.py
# (čte soukromý docs/pravni, veřejný export ho nenese).


# ═════════════════════════════════════════════════════════════════════════════
# V5-B Předat 6 — Garmin sync_all_users bez deaktivovaných účtů
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_garmin_sync_all_users_preskoci_deaktivovany_ucet(db, monkeypatch):
    from cryptography.fernet import Fernet

    from models.garmin_connection import GarminConnection
    from services.garmin_service import GarminService

    aktivni = await _user(db, "v5z2_garmin_ano")
    vypnuty = await _user(db, "v5z2_garmin_ne", aktivni=False)
    for u in (aktivni, vypnuty):
        db.add(GarminConnection(
            user_id=u.id, garmin_email=f"{u.username}@example.com",
            garmin_token_json="{}", is_active=True,
        ))
    await db.flush()

    svc = GarminService(db, Fernet.generate_key().decode())
    volano: list[int] = []

    async def _spion(user_id, *a, **k):
        volano.append(user_id)

    monkeypatch.setattr(svc, "fetch_today", _spion)
    await svc.sync_all_users()
    assert vypnuty.id not in volano
    assert aktivni.id in volano


# ═════════════════════════════════════════════════════════════════════════════
# V2b-4 / O60 — hledání potravin: výrobek B se neskryje za A stejného jména
# ═════════════════════════════════════════════════════════════════════════════

class _OffOdpoved:
    status_code = 200

    def __init__(self, produkty):
        self._p = produkty

    def json(self):
        return {"products": self._p}


class _OffKlient:
    produkty: list = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, *a, **k):
        return _OffOdpoved(self.produkty)


def _off(kod: str, jmeno: str, sach: float) -> dict:
    return {"code": kod, "product_name": jmeno, "nutriments": {"carbohydrates_100g": sach}}


@pytest.mark.asyncio
async def test_hledani_ukaze_oba_vyrobky_stejneho_jmena(db, monkeypatch):
    """Modelová situace: v cache je „Jogurt bílý" značky A (EAN 8590000000011,
    5 g/100 g). OFF vrátí A znovu a navíc „Jogurt bílý" značky B (EAN
    8590000000028, 12 g/100 g). Dnes B zmizí (dedup podle jména) a člověk
    vybere A s jinými sacharidy. Po opravě: A jednou, B vidět."""
    from models.public_food import PublicFood
    from services import food_lookup_service as fls

    db.add(PublicFood(
        name="Jogurt bílý v5z2", barcode="8590000000011", source="off",
        source_id="8590000000011", carbs_per_100g=5.0, confidence="B",
    ))
    await db.flush()
    _OffKlient.produkty = [
        _off("8590000000011", "Jogurt bílý v5z2", 5.0),
        _off("8590000000028", "Jogurt bílý v5z2", 12.0),
    ]
    monkeypatch.setattr(fls.httpx, "AsyncClient", _OffKlient)
    monkeypatch.setattr(fls, "_can_search_off", lambda: True)

    out = await fls.search_foods(db, "Jogurt bílý v5z2", limit=20)
    kody = [r.get("barcode") for r in out["results"]]
    assert kody.count("8590000000011") == 1, kody
    assert "8590000000028" in kody, f"výrobek B se skryl za A: {kody}"


@pytest.mark.asyncio
async def test_hledani_bez_barcode_dal_dedup_podle_jmena(db, monkeypatch):
    """Regresní pojistka: bez barcode platí jméno (jako mobil `klicPotraviny`)."""
    from models.public_food import PublicFood
    from services import food_lookup_service as fls

    db.add(PublicFood(name="Rohlík v5z2", source="off", carbs_per_100g=55.0, confidence="C"))
    await db.flush()
    _OffKlient.produkty = [{"code": None, "product_name": "Rohlík v5z2",
                            "nutriments": {"carbohydrates_100g": 56.0}}]
    monkeypatch.setattr(fls.httpx, "AsyncClient", _OffKlient)
    monkeypatch.setattr(fls, "_can_search_off", lambda: True)
    out = await fls.search_foods(db, "Rohlík v5z2", limit=20)
    assert [r["name"] for r in out["results"]].count("Rohlík v5z2") == 1


# ═════════════════════════════════════════════════════════════════════════════
# V2b-7 / O67 — sacharidy „nevím" jdou odeslat
# ═════════════════════════════════════════════════════════════════════════════

async def _jidlo(client, auth_headers, test_category, carbs=20.0) -> int:
    import uuid

    r = await client.post("/api/v1/meals/", headers=auth_headers, json={
        "key": f"palacinky_v5z2_{uuid.uuid4().hex[:8]}",
        "name": "Palačinky v5z2", "category_id": test_category.id,
        "default_portion_unit": "ks", "default_portion_value": 2,
        "carbs_grams": carbs,
    })
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


@pytest.mark.asyncio
async def test_put_meal_explicitni_null_je_nevim(client, auth_headers, test_category, db):
    """Modelová situace: palačinky měly 20 g, člověk zjistil, že to číslo
    nesedí, a přepnul na „nevím". Dnes server 20 g ponechá a po syncu se
    v telefonu zase objeví 20 g (DK11: „nevím" je platná hodnota)."""
    from models.meal import Meal

    mid = await _jidlo(client, auth_headers, test_category)
    r = await client.put(f"/api/v1/meals/{mid}", headers=auth_headers, json={"carbs_grams": None})
    assert r.status_code == 200, r.text
    assert r.json()["carbs_grams"] is None
    radek = (await db.execute(select(Meal).where(Meal.id == mid))).scalar_one()
    await db.refresh(radek)
    assert radek.carbs_grams is None


@pytest.mark.asyncio
async def test_put_meal_bez_pole_carbs_je_beze_zmeny(client, auth_headers, test_category):
    """Regresní pojistka: stará APK pole vynechá ⇒ sacharidy zůstanou."""
    mid = await _jidlo(client, auth_headers, test_category)
    r = await client.put(f"/api/v1/meals/{mid}", headers=auth_headers, json={"is_favorite": True})
    assert r.status_code == 200, r.text
    assert r.json()["carbs_grams"] == 20.0
    r2 = await client.put(f"/api/v1/meals/{mid}", headers=auth_headers, json={"carbs_grams": 35})
    assert r2.json()["carbs_grams"] == 35.0


def test_dohled_uklid_je_v_cleanup_all():
    """Tvarová pojistka: dočištění je zapojené v JEDINÉ funkci, kterou volá cron."""
    import inspect

    import cleanup_tasks

    src = inspect.getsource(cleanup_tasks.cleanup_all)
    assert "cleanup_erasure_leftovers()" in src
    assert os.path.basename(cleanup_tasks.__file__) == "cleanup_tasks.py"
