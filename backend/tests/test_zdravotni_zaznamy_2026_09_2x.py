"""V4-G (audit 2026-09-23) — zdravotní záznamy: tlak, laboratoř, zásoby, fotky.

Nálezy (backend část):
  * HR01 — stažení dokumentu s českým / čínským názvem padalo na 500
    (Starlette kóduje hlavičky latin-1). Nově RFC 6266/5987 ``filename*``.
  * HR04 — PATCH tlaku kontroluje výsledný pár (dia < sys) jako create.
  * HR06 — nulová zásoba = „dochází" i bez dat o spotřebě (naměřená 0 je
    výsledek, ne neznalost; neznámá SPOTŘEBA dál is_low nenastaví).
  * HR07 — consume/restock s volitelnou hlavičkou ``Idempotency-Key``
    (migrace 0092) ⇒ ztracená odpověď nezpůsobí dvojí odečet.
  * HR08 — mazání dokumentu: nejdřív soubor, pak řádek; chyba souboru ⇒ 503
    a řádek zůstane (retry projde).
  * FOOD03 — upload fotky jídla: 415 jen pro neplatný obrázek; chyba
    šifrování / disku ⇒ 503 (mobil to zkusí znovu, fotku nezahodí).
  * V2a-11 — DELETE už smazaného meal eventu = 404 (mobil to bere jako hotovo).

Spuštění (sandbox):
    GB_PGDATA=/tmp/pg_v4g bash scripts/dev-sandbox-postgres.sh \
        backend/tests/test_zdravotni_zaznamy_2026_09_2x.py
"""
import importlib.util
import io
import os
import pathlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from config import settings
from models.medical_document import MedicalDocument
from models.user_supplies import UserSupply
from routers import labs as labs_router
from routers.supplies import (
    SupplyOperationReceipt,
    _InsulinAverages,
    _to_response,
)
from services import storage_service


def _past_iso(minutes: int = 15) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


@pytest.fixture(autouse=True)
def _upload_dir(tmp_path, monkeypatch):
    """Soubory do dočasného adresáře (⛔ ne /app/data/uploads) + fotky zapnuté."""
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"), raising=False)
    monkeypatch.setattr(settings, "enable_photo_upload", True, raising=False)
    return tmp_path / "uploads"


# ═════════════════════════════════════════════════════════════════════════════
# HR04 — PATCH tlaku kontroluje výsledný pár
# ═════════════════════════════════════════════════════════════════════════════
async def _bp(client, headers, sys_: int = 130, dia: int = 80) -> int:
    r = await client.post("/api/v1/blood-pressure/", headers=headers, json={
        "timestamp": _past_iso(), "systolic": sys_, "diastolic": dia,
        "idempotency_key": str(uuid.uuid4()),
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _bp_row(client, headers, bp_id: int) -> dict:
    r = await client.get("/api/v1/blood-pressure/", headers=headers)
    assert r.status_code == 200, r.text
    return next(x for x in r.json() if x["id"] == bp_id)


async def test_hr04_patch_diastolicky_nad_systolicky_422_radek_beze_zmeny(
    client, auth_headers,
):
    """⭐ Dnes spadne: 130/80 + diastolic=135 ⇒ dnes 200 a uloží 130/135."""
    bp_id = await _bp(client, auth_headers)
    r = await client.patch(f"/api/v1/blood-pressure/{bp_id}", headers=auth_headers,
                           json={"diastolic": 135})
    assert r.status_code == 422, r.text
    row = await _bp_row(client, auth_headers, bp_id)
    assert (row["systolic"], row["diastolic"]) == (130, 80), "řádek se nesmí změnit"


async def test_hr04_patch_systolicky_pod_diastolicky_422(client, auth_headers):
    bp_id = await _bp(client, auth_headers)
    r = await client.patch(f"/api/v1/blood-pressure/{bp_id}", headers=auth_headers,
                           json={"systolic": 80})
    assert r.status_code == 422, r.text
    r = await client.patch(f"/api/v1/blood-pressure/{bp_id}", headers=auth_headers,
                           json={"systolic": 120, "diastolic": 125})
    assert r.status_code == 422, r.text
    row = await _bp_row(client, auth_headers, bp_id)
    assert (row["systolic"], row["diastolic"]) == (130, 80)


async def test_hr04_platna_uprava_projde(client, auth_headers):
    """Regrese: platný pár (i jen jedna složka) se dál uloží."""
    bp_id = await _bp(client, auth_headers)
    r = await client.patch(f"/api/v1/blood-pressure/{bp_id}", headers=auth_headers,
                           json={"diastolic": 85})
    assert r.status_code == 200, r.text
    assert (r.json()["systolic"], r.json()["diastolic"]) == (130, 85)
    r = await client.patch(f"/api/v1/blood-pressure/{bp_id}", headers=auth_headers,
                           json={"note": "po kávě"})
    assert r.status_code == 200, r.text


# ═════════════════════════════════════════════════════════════════════════════
# HR06 — nulová zásoba = dochází
# ═════════════════════════════════════════════════════════════════════════════
def _supply(**kw) -> UserSupply:
    base = dict(id=1, kind="insulin", label=None, quantity=0.0, units_per_item=None,
                days_per_item=None, insulin_type="long", low_threshold=14.0,
                auto_track=True, updated_at=None)
    base.update(kw)
    return UserSupply(**base)


_NEZNAMO = _InsulinAverages(rapid=None, long=None, total=None)


def test_hr06_inzulin_nula_bez_historie_je_low():
    """⭐ Dnes spadne: quantity 0, spotřeba neznámá ⇒ dnes is_low False."""
    r = _to_response(_supply(quantity=0.0), _NEZNAMO)
    assert r.is_low is True
    assert r.days_left is None, "dny do dojití bez spotřeby dál neznáme"


def test_hr06_kladna_zasoba_bez_historie_neni_low():
    """Záměr komentáře zůstává: neznámá spotřeba ⇒ žádný falešný „dochází"."""
    r = _to_response(_supply(quantity=3.0), _NEZNAMO)
    assert r.is_low is False
    assert r.days_left is None


def test_hr06_nula_bez_avgs_vubec_je_low():
    r = _to_response(_supply(quantity=0.0, insulin_type=None), None)
    assert r.is_low is True


def test_hr06_senzor_nula_je_low_i_s_prahem_nula():
    r = _to_response(_supply(kind="sensor", quantity=0.0, low_threshold=0.0,
                             insulin_type=None), None)
    assert r.is_low is True


# ═════════════════════════════════════════════════════════════════════════════
# HR07 — Idempotency-Key u consume / restock
# ═════════════════════════════════════════════════════════════════════════════
async def _zasoba(client, headers, quantity: float = 3) -> int:
    r = await client.post("/api/v1/supplies", headers=headers,
                          json={"kind": "sensor", "quantity": quantity})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _pocet_uctenek(db, supply_id: int) -> int:
    return (await db.execute(
        select(func.count()).select_from(SupplyOperationReceipt)
        .where(SupplyOperationReceipt.supply_id == supply_id)
    )).scalar()


async def test_hr07_consume_stejny_klic_dvakrat_odecte_jednou(client, auth_headers, db):
    """⭐ Dnes spadne: dnes hlavičku ignoruje ⇒ 3 → 2 → 1."""
    sid = await _zasoba(client, auth_headers, 3)
    h = {**auth_headers, "Idempotency-Key": "sensor-supply:abc-123"}
    r1 = await client.post(f"/api/v1/supplies/{sid}/consume", headers=h)
    r2 = await client.post(f"/api/v1/supplies/{sid}/consume", headers=h)
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    assert r1.json()["quantity"] == 2
    assert r2.json()["quantity"] == 2, "opakování se stejným klíčem nesmí odečíst znovu"
    assert r1.json()["idempotent_replay"] is False
    assert r2.json()["idempotent_replay"] is True
    assert await _pocet_uctenek(db, sid) == 1


async def test_hr07_restock_jiny_amount_stejny_klic_409(client, auth_headers):
    sid = await _zasoba(client, auth_headers, 1)
    h = {**auth_headers, "Idempotency-Key": "restock-1"}
    r1 = await client.post(f"/api/v1/supplies/{sid}/restock", headers=h, json={"amount": 5})
    assert r1.status_code == 200 and r1.json()["quantity"] == 6
    r2 = await client.post(f"/api/v1/supplies/{sid}/restock", headers=h, json={"amount": 5})
    assert r2.status_code == 200 and r2.json()["quantity"] == 6
    assert r2.json()["idempotent_replay"] is True
    r3 = await client.post(f"/api/v1/supplies/{sid}/restock", headers=h, json={"amount": 2})
    assert r3.status_code == 409, r3.text
    r4 = await client.post(f"/api/v1/supplies/{sid}/consume", headers=h)
    assert r4.status_code == 409, "stejný klíč pro jinou operaci = konflikt"
    lst = await client.get("/api/v1/supplies", headers=auth_headers)
    assert next(x for x in lst.json() if x["id"] == sid)["quantity"] == 6


async def test_hr07_bez_klice_jako_drive(client, auth_headers, db):
    """Stará APK 1.15.0: bez hlavičky každý požadavek = odečet, žádná účtenka."""
    sid = await _zasoba(client, auth_headers, 3)
    for _ in range(2):
        r = await client.post(f"/api/v1/supplies/{sid}/consume", headers=auth_headers)
        assert r.status_code == 200
        assert r.json()["idempotent_replay"] is False
    assert r.json()["quantity"] == 1
    r = await client.post(f"/api/v1/supplies/{sid}/restock", headers=auth_headers)
    assert r.status_code == 200 and r.json()["quantity"] == 2
    assert await _pocet_uctenek(db, sid) == 0


async def test_hr07_prazdny_nebo_dlouhy_klic_se_ignoruje(client, auth_headers):
    sid = await _zasoba(client, auth_headers, 3)
    for k in ("   ", "x" * 101):
        r = await client.post(f"/api/v1/supplies/{sid}/consume",
                              headers={**auth_headers, "Idempotency-Key": k})
        assert r.status_code == 200
    assert r.json()["quantity"] == 1


async def test_hr07_klic_plati_jen_pro_svou_zasobu(client, auth_headers):
    a = await _zasoba(client, auth_headers, 3)
    b = await _zasoba(client, auth_headers, 3)
    h = {**auth_headers, "Idempotency-Key": "k-1"}
    assert (await client.post(f"/api/v1/supplies/{a}/consume", headers=h)).json()["quantity"] == 2
    assert (await client.post(f"/api/v1/supplies/{b}/consume", headers=h)).json()["quantity"] == 2


async def test_hr07_cizi_zasoba_404_i_s_klicem(client, auth_headers, db):
    from models.user import User
    from utils.security import hash_password

    cizi = User(email="cizi_v4g@glucobite.local", username="cizi_v4g",
                hashed_password=hash_password("Cizi12345!"), is_active=True)
    db.add(cizi)
    await db.flush()
    s = UserSupply(user_id=cizi.id, kind="sensor", quantity=3, low_threshold=2,
                   auto_track=True)
    db.add(s)
    await db.flush()
    r = await client.post(f"/api/v1/supplies/{s.id}/consume",
                          headers={**auth_headers, "Idempotency-Key": "k"})
    assert r.status_code == 404


async def test_hr07_smazani_zasoby_uklidi_uctenky(client, auth_headers, db):
    sid = await _zasoba(client, auth_headers, 3)
    await client.post(f"/api/v1/supplies/{sid}/consume",
                      headers={**auth_headers, "Idempotency-Key": "k-del"})
    assert await _pocet_uctenek(db, sid) == 1
    r = await client.delete(f"/api/v1/supplies/{sid}", headers=auth_headers)
    assert r.status_code == 204
    db.expunge_all()
    assert await _pocet_uctenek(db, sid) == 0


# ─── migrace 0092: navazuje na 0091 (V4-F1), jen přidává, idempotentní ──────
def _migrace_0092():
    p = (pathlib.Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0092_supplies_idempotency_receipt.py")
    spec = importlib.util.spec_from_file_location("mig0092", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migrace_0092_navazuje_na_0091():
    m = _migrace_0092()
    assert (m.revision, m.down_revision) == ("0092", "0091")


async def test_migrace_0092_upgrade_downgrade_idempotentni(db, test_user):
    """Skutečná PostgreSQL uvnitř transakce testu (DDL se na konci vrátí).
    Tabulka existuje z modelu ⇒ downgrade ×2 → upgrade ×2; zásoba přežije."""
    import sqlalchemy as sa
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    m = _migrace_0092()
    s = UserSupply(user_id=test_user.id, kind="sensor", quantity=4, low_threshold=2,
                   auto_track=True)
    db.add(s)
    await db.flush()
    conn = await db.connection()

    def _beh(sync_conn, kroky):
        ctx = MigrationContext.configure(sync_conn)
        with Operations.context(ctx):
            for k in kroky:
                getattr(m, k)()

    def _stav(sync_conn):
        insp = sa.inspect(sync_conn)
        if not insp.has_table(m.TABLE):
            return None
        return (
            {c["name"] for c in insp.get_columns(m.TABLE)},
            {u["name"]: u["column_names"] for u in insp.get_unique_constraints(m.TABLE)},
        )

    await conn.run_sync(_beh, ["downgrade", "downgrade"])
    assert await conn.run_sync(_stav) is None
    await conn.run_sync(_beh, ["upgrade", "upgrade"])
    sloupce, unik = await conn.run_sync(_stav)
    assert {"supply_id", "idempotency_key", "operation", "amount"} <= sloupce
    assert unik[m.UNIQUE] == ["supply_id", "idempotency_key"]
    zbylo = (await db.execute(sa.text(
        "SELECT quantity FROM user_supplies WHERE id = :i"), {"i": s.id})).scalar()
    assert float(zbylo) == 4.0


# ═════════════════════════════════════════════════════════════════════════════
# HR01 + HR08 — dokumenty v kartě pacienta
# ═════════════════════════════════════════════════════════════════════════════
_PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


async def _nahrat(client, headers, name: str) -> int:
    r = await client.post("/api/v1/labs/documents", headers=headers,
                          files={"file": (name, _PDF, "application/pdf")},
                          data={"kind": "other"})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


@pytest.mark.parametrize("nazev, ascii_ocekavany", [
    ("lékařská_zpráva.pdf", "lekarska_zprava.pdf"),
    ("文档.pdf", "document.pdf"),
])
async def test_hr01_stazeni_s_unicode_nazvem(client, auth_headers, nazev, ascii_ocekavany):
    """⭐ Dnes spadne: UnicodeEncodeError (latin-1 hlavička) ⇒ 500 / výjimka."""
    doc_id = await _nahrat(client, auth_headers, nazev)
    r = await client.get(f"/api/v1/labs/documents/{doc_id}/download", headers=auth_headers)
    assert r.status_code == 200, r.text
    cd = r.headers["content-disposition"]
    assert f'filename="{ascii_ocekavany}"' in cd
    from urllib.parse import quote
    assert f"filename*=UTF-8''{quote(nazev, safe='')}" in cd
    assert r.content == _PDF
    assert r.headers["x-content-type-options"] == "nosniff"


def test_hr01_hlavicka_bez_crlf_a_uvozovek():
    cd = labs_router._content_disposition_attachment('zl\r\nX-Evil: 1"a;b.pdf')
    assert "\r" not in cd and "\n" not in cd
    cd.encode("latin-1")  # nesmí vyhodit
    assert cd.startswith('attachment; filename="')
    ascii_cast = cd.split('filename="', 1)[1].split('"', 1)[0]
    assert '"' not in ascii_cast and ";" not in ascii_cast
    assert labs_router._content_disposition_attachment(None).startswith(
        'attachment; filename="document"')


async def test_hr08_chyba_mazani_souboru_503_radek_zustane(
    client, auth_headers, db, monkeypatch,
):
    """⭐ Dnes spadne: dnes se nejdřív commitne smazání řádku a PermissionError
    probublá (500 / výjimka) ⇒ řádek je pryč, blob zůstal osiřelý."""
    doc_id = await _nahrat(client, auth_headers, "zprava.pdf")
    row = (await db.execute(select(MedicalDocument).where(MedicalDocument.id == doc_id))
           ).scalar_one()
    user_id, file_ref = row.user_id, row.file_ref
    abs_path = storage_service._doc_abs_path_from_ref(user_id, file_ref)
    assert os.path.exists(abs_path)

    puvodni = storage_service.delete_medical_document

    def _hodi(*_a, **_k):
        raise PermissionError("EACCES")

    monkeypatch.setattr(storage_service, "delete_medical_document", _hodi)
    try:
        r = await client.delete(f"/api/v1/labs/documents/{doc_id}", headers=auth_headers)
        status_code = r.status_code
    except PermissionError:
        status_code = "vyjimka"
    assert status_code == 503
    db.expunge_all()
    assert (await db.execute(select(MedicalDocument).where(MedicalDocument.id == doc_id))
            ).scalar_one_or_none() is not None, "řádek musí zůstat — mazání jde zopakovat"
    assert os.path.exists(abs_path)

    # retry po odstranění závady ⇒ 204, řádek i soubor pryč
    monkeypatch.setattr(storage_service, "delete_medical_document", puvodni)
    r = await client.delete(f"/api/v1/labs/documents/{doc_id}", headers=auth_headers)
    assert r.status_code == 204, r.text
    db.expunge_all()
    assert (await db.execute(select(MedicalDocument).where(MedicalDocument.id == doc_id))
            ).scalar_one_or_none() is None
    assert not os.path.exists(abs_path)


async def test_hr08_chybejici_soubor_nevadi(client, auth_headers, db):
    """Retry po částečném úspěchu: soubor už neexistuje ⇒ smazání řádku projde."""
    doc_id = await _nahrat(client, auth_headers, "zprava2.pdf")
    row = (await db.execute(select(MedicalDocument).where(MedicalDocument.id == doc_id))
           ).scalar_one()
    os.remove(storage_service._doc_abs_path_from_ref(row.user_id, row.file_ref))
    r = await client.delete(f"/api/v1/labs/documents/{doc_id}", headers=auth_headers)
    assert r.status_code == 204, r.text


# ═════════════════════════════════════════════════════════════════════════════
# FOOD03 — upload fotky: 415 jen pro neplatný obrázek, jinak 503
# ═════════════════════════════════════════════════════════════════════════════
def _png() -> bytes:
    from PIL import Image

    img = Image.new("RGB", (32, 32), color=(10, 200, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _udalost(client, headers) -> int:
    r = await client.post("/api/v1/meal-events/", headers=headers, json={
        "meal_name_override": "Rohlík", "portion_value": 1.0, "portion_unit": "porce",
        "timestamp": _past_iso(10), "idempotency_key": str(uuid.uuid4()),
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _nahrat_fotku(client, headers, event_id: int, data: bytes):
    return await client.post(f"/api/v1/meal-events/{event_id}/photo", headers=headers,
                             files={"file": ("jidlo.png", data, "image/png")})


async def test_food03_chyba_sifrovani_je_503_ne_415(client, auth_headers, monkeypatch):
    """⭐ Dnes spadne: každá výjimka ⇒ 415 ⇒ mobil fotku z fronty zahodí."""
    ev = await _udalost(client, auth_headers)

    def _bez_klice(_b):
        raise RuntimeError("FIELD_ENCRYPTION_KEY missing")

    monkeypatch.setattr(storage_service, "encrypt_bytes", _bez_klice)
    r = await _nahrat_fotku(client, auth_headers, ev, _png())
    assert r.status_code == 503, r.text


async def test_food03_chyba_disku_je_503(client, auth_headers, monkeypatch, tmp_path):
    """⭐ Dnes spadne: OSError při zápisu ⇒ dnes 415."""
    ev = await _udalost(client, auth_headers)
    soubor_misto_adresare = tmp_path / "neni_adresar"
    soubor_misto_adresare.write_bytes(b"x")
    monkeypatch.setattr(settings, "upload_dir", str(soubor_misto_adresare), raising=False)
    r = await _nahrat_fotku(client, auth_headers, ev, _png())
    assert r.status_code == 503, r.text


async def test_food03_neplatny_obrazek_dal_415(client, auth_headers):
    ev = await _udalost(client, auth_headers)
    r = await _nahrat_fotku(client, auth_headers, ev, b"tohle neni obrazek")
    assert r.status_code == 415, r.text


async def test_food03_platna_fotka_projde(client, auth_headers):
    ev = await _udalost(client, auth_headers)
    r = await _nahrat_fotku(client, auth_headers, ev, _png())
    assert r.status_code == 200, r.text
    assert r.json()["photo_path"]


def test_food03_invalid_photo_error_jen_pro_dekodovani():
    with pytest.raises(storage_service.InvalidPhotoError):
        storage_service._encode_photo_webp_encrypted(b"\x89PNG\r\n\x1a\nrozbite")


# ═════════════════════════════════════════════════════════════════════════════
# V2a-11 — DELETE už smazaného meal eventu
# ═════════════════════════════════════════════════════════════════════════════
async def test_v2a11_opakovany_delete_meal_eventu_je_404(client, auth_headers):
    """Tvar ověřen (ne oprava): mobil čeká 204 nebo 404 ⇒ tombstone se uklidí."""
    ev = await _udalost(client, auth_headers)
    r1 = await client.delete(f"/api/v1/meal-events/{ev}", headers=auth_headers)
    r2 = await client.delete(f"/api/v1/meal-events/{ev}", headers=auth_headers)
    assert r1.status_code == 204, r1.text
    assert r2.status_code == 404, r2.text
