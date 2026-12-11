"""HR02 (audit 2026-09-23, vlna V3-E) — kopie HbA1c/váhy v profilu po smazání.

NÁLEZ
-----
``routers/health_readings.py::_refresh_profile_cache`` po smazání POSLEDNÍHO
záznamu historie skončil na ``if newest is None: return`` ⇒ v
``user_profiles.lab_hba1c`` / ``lab_hba1c_date`` / ``weight_kg`` dál „strašila"
smazaná hodnota a report pro lékaře z ní počítal (GMI vs. lab, TDD/kg).

ROZHODNUTÍ (ROZHODNUTI-FINAL.md, sekce 5, HR02 — „nic nezmizí potichu")
------------------------------------------------------------------------
Kopii v profilu smazat JEN při shodě se smazaným záznamem:
  * HbA1c: hodnota + datum,
  * váha: hodnota.
Ručně zadaná JINÁ hodnota v profilu zůstane. Bez migrace.

Modelová situace z otázky: v červnu zapsané HbA1c 7,1 % byl překlep, záznam
smažu a nový nezapíšu ⇒ profil nesmí dál tvrdit „7,1 % (červen)".
"""
from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import select

from models.user_profile import UserProfile

pytestmark = pytest.mark.asyncio


async def _profile(db, user_id) -> UserProfile | None:
    db.expire_all()
    return (
        await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    ).scalar_one_or_none()


async def _post(client, headers, kind, measured_at, value) -> int:
    r = await client.post(
        f"/api/v1/{kind}/",
        json={
            "measured_at": measured_at,
            "value": value,
            "idempotency_key": str(uuid.uuid4()),
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _delete(client, headers, kind, reading_id) -> None:
    r = await client.delete(f"/api/v1/{kind}/{reading_id}", headers=headers)
    assert r.status_code == 204, r.text


async def _put_profile(client, headers, **fields) -> None:
    r = await client.put("/api/v1/profile", json=fields, headers=headers)
    assert r.status_code == 200, r.text


# ── HbA1c ────────────────────────────────────────────────────────────────────

async def test_smazani_posledniho_hba1c_se_shodou_vycisti_profil(
    client, auth_headers, test_user, db
):
    """⭐ dnes spadne: po smazání jediného HbA1c 7,1 zůstane 7,1 v profilu."""
    rid = await _post(client, auth_headers, "hba1c", "2026-06-10T09:00:00+02:00", 7.1)
    p = await _profile(db, test_user.id)
    assert p.lab_hba1c == pytest.approx(7.1)
    assert p.lab_hba1c_date == date(2026, 6, 10)

    await _delete(client, auth_headers, "hba1c", rid)

    p = await _profile(db, test_user.id)
    assert p.lab_hba1c is None, "smazané HbA1c 7,1 dál straší v profilu"
    assert p.lab_hba1c_date is None


async def test_smazani_hba1c_tesne_po_pulnoci_mistniho_casu_se_stale_shoduje(
    client, auth_headers, test_user, db
):
    """Pojistka časové zóny: při zápisu se datum bere z klientova offsetu
    (00:30 +02:00 ⇒ 10. 6.), při mazání přijde čas z DB v UTC (9. 6. 22:30).
    Shoda se nesmí rozbít jen kvůli zóně."""
    rid = await _post(client, auth_headers, "hba1c", "2026-06-10T00:30:00+02:00", 7.1)
    p = await _profile(db, test_user.id)
    assert p.lab_hba1c_date == date(2026, 6, 10)

    await _delete(client, auth_headers, "hba1c", rid)

    p = await _profile(db, test_user.id)
    assert p.lab_hba1c is None
    assert p.lab_hba1c_date is None


async def test_rucne_jina_hodnota_hba1c_v_profilu_zustane(
    client, auth_headers, test_user, db
):
    rid = await _post(client, auth_headers, "hba1c", "2026-06-10T09:00:00+02:00", 7.1)
    await _put_profile(client, auth_headers, lab_hba1c=6.5, lab_hba1c_date="2026-07-01")

    await _delete(client, auth_headers, "hba1c", rid)

    p = await _profile(db, test_user.id)
    assert p.lab_hba1c == pytest.approx(6.5)
    assert p.lab_hba1c_date == date(2026, 7, 1)


async def test_stejna_hodnota_hba1c_ale_jine_datum_zustane(
    client, auth_headers, test_user, db
):
    """HbA1c se porovnává hodnotou I datem — 7,1 z května není červnové 7,1."""
    rid = await _post(client, auth_headers, "hba1c", "2026-06-10T09:00:00+02:00", 7.1)
    await _put_profile(client, auth_headers, lab_hba1c=7.1, lab_hba1c_date="2026-05-01")

    await _delete(client, auth_headers, "hba1c", rid)

    p = await _profile(db, test_user.id)
    assert p.lab_hba1c == pytest.approx(7.1)
    assert p.lab_hba1c_date == date(2026, 5, 1)


async def test_smazani_nejnovejsiho_ze_dvou_hba1c_vrati_starsi(
    client, auth_headers, test_user, db
):
    """Regrese: dokud historie něco má, profil = nejnovější zbývající záznam."""
    await _post(client, auth_headers, "hba1c", "2026-03-10T09:00:00+01:00", 6.8)
    rid = await _post(client, auth_headers, "hba1c", "2026-06-10T09:00:00+02:00", 7.1)

    await _delete(client, auth_headers, "hba1c", rid)

    p = await _profile(db, test_user.id)
    assert p.lab_hba1c == pytest.approx(6.8)
    assert p.lab_hba1c_date == date(2026, 3, 10)


async def test_opakovane_smazani_uz_smazaneho_nesmaze_rucni_hodnotu(
    client, auth_headers, test_user, db
):
    """Opakovaný DELETE (retry z fronty mobilu) už nic nemaže — ani když
    uživatel mezitím ručně zadal stejné číslo."""
    rid = await _post(client, auth_headers, "hba1c", "2026-06-10T09:00:00+02:00", 7.1)
    await _delete(client, auth_headers, "hba1c", rid)
    await _put_profile(client, auth_headers, lab_hba1c=7.1, lab_hba1c_date="2026-06-10")

    await _delete(client, auth_headers, "hba1c", rid)

    p = await _profile(db, test_user.id)
    assert p.lab_hba1c == pytest.approx(7.1)
    assert p.lab_hba1c_date == date(2026, 6, 10)


# ── Váha ─────────────────────────────────────────────────────────────────────

async def test_smazani_posledni_vahy_se_shodou_vycisti_profil(
    client, auth_headers, test_user, db
):
    """⭐ dnes spadne: po smazání jediné váhy 82,4 zůstane 82,4 v profilu."""
    rid = await _post(client, auth_headers, "weight", "2026-06-10T07:00:00+02:00", 82.4)
    p = await _profile(db, test_user.id)
    assert p.weight_kg == pytest.approx(82.4)

    await _delete(client, auth_headers, "weight", rid)

    p = await _profile(db, test_user.id)
    assert p.weight_kg is None, "smazaná váha 82,4 dál straší v profilu"


async def test_rucne_jina_vaha_v_profilu_zustane(client, auth_headers, test_user, db):
    rid = await _post(client, auth_headers, "weight", "2026-06-10T07:00:00+02:00", 82.4)
    await _put_profile(client, auth_headers, weight_kg=80.0)

    await _delete(client, auth_headers, "weight", rid)

    p = await _profile(db, test_user.id)
    assert p.weight_kg == pytest.approx(80.0)


async def test_smazani_nejnovejsi_ze_dvou_vah_vrati_starsi(
    client, auth_headers, test_user, db
):
    await _post(client, auth_headers, "weight", "2026-05-10T07:00:00+02:00", 83.0)
    rid = await _post(client, auth_headers, "weight", "2026-06-10T07:00:00+02:00", 82.4)

    await _delete(client, auth_headers, "weight", rid)

    p = await _profile(db, test_user.id)
    assert p.weight_kg == pytest.approx(83.0)
