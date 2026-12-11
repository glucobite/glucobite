"""M18 — „SKUTEČNĚ PODÁNO“ (`bolus_suggestions.observed_dose`, migrace 0089).

ROZHODNUTÍ MAJITELE (Q9 B, `docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md`)
---------------------------------------------------------------------------------
    „přidat sloupec reálně podáno“ — k návrhu druhé pole `observed_dose`
    (z pera / ruční dávky); přijatý plán (`actual_dose`) se ⛔ NEPŘEPISUJE
    (AUD7-008 platí). Report „přijato 6 U, podáno 8 U (+2 U)“.

CO BYLO ŠPATNĚ (dnešní kód před opravou)
----------------------------------------
Mobil po přijetí návrhu (karta → `confirm` s revalidací) uloží
`pending_bolus_suggestion_id` a po skenu pera / ruční dávce pošle DRUHÝ
`confirm` se skutečnou sumou — ⛔ bez revalidačních polí
(`pen_scan_helper.dart` / `insulin_entry_page.dart` `_confirmPendingSuggestion`).
Server ho v idempotentní větvi AUD7-008 odpověděl „confirmed“ a číslo
ZAHODIL ⇒ „přijato 6, podáno 8“ se nikde nedalo dohledat.

KONTRAKT (viz záznam balíku V2a-A2)
-----------------------------------
* Druhý a další `confirm` k UŽ přijatému návrhu, který ⛔ nenese žádné
  z revalidačních polí (`current_cgm`, `current_cgm_timestamp`,
  `current_iob`) = POZOROVÁNÍ skutečné dávky ⇒ `observed_dose = actual_dose`
  z requestu, pokud je `observed_dose` ještě NULL.
* Platí první zápis: opakované pozorování (retry) nic nemění; jiné číslo
  se ⛔ nepřepíše (zaloguje se) — stejně jako AUD7-008 u `actual_dose`.
* Replay S revalidačními poli = opakované PŘIJETÍ ⇒ čistý no-op jako dnes.
* `actual_dose` ani `override_amount` se ⛔ nikdy nemění.

JAK SPOUŠTĚT (sandbox, skutečná PostgreSQL)
-------------------------------------------
    GB_PGDATA=/tmp/pg_x bash scripts/dev-sandbox-postgres.sh tests/test_skutecne_podano_2026_09_25.py
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select

from models.bolus_suggestion import BolusSuggestion
from services import bolus_calculator_service as bcs


async def _prijaty_navrh(db, user, *, navrh=6.0, prijato=6.0):
    """Návrh 6 U, přijatý přes kartu (první confirm S revalidací)."""
    s = BolusSuggestion(
        user_id=user.id, meal_id=None, current_cgm=6.0, current_iob=0.0,
        current_trend="stable", midi_avg=0.0, midi_count=0,
        correction_dose=0.0, iob_adjustment=0.0, trend_adjustment=0.0,
        suggested_dose=navrh, confidence="medium", guardrails_triggered=[],
    )
    db.add(s)
    await db.flush()
    r = await bcs.confirm_suggestion(
        db=db, user_id=user.id, suggestion_id=s.id, actual_dose=prijato,
        current_cgm=6.0, current_cgm_timestamp=datetime.now(timezone.utc),
        current_iob=0.0,
    )
    assert r["status"] == "confirmed" and not r.get("idempotent_replay"), r
    return s


async def _radek(db, sid):
    return (await db.execute(
        select(BolusSuggestion).where(BolusSuggestion.id == sid)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def test_prijato_6_podano_8_obe_cisla_zustanou(db, test_user):
    """⭐ confirm(6) → pozorování(8) ⇒ actual_dose 6, observed_dose 8."""
    s = await _prijaty_navrh(db, test_user)
    r = await bcs.confirm_suggestion(
        db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=8.0,
    )
    assert r["status"] == "confirmed"
    assert r["idempotent_replay"] is True
    row = await _radek(db, s.id)
    assert row.actual_dose == 6.0          # AUD7-008: plán se nepřepisuje
    assert row.override_amount == 0.0      # přijato − navrženo, beze změny
    assert row.observed_dose == 8.0        # ⭐ skutečně podáno
    assert r["observed_dose"] == 8.0
    assert r["observed_recorded"] is True


async def test_opakovane_pozorovani_8_je_jeden_zapis(db, test_user):
    """Retry téhož pozorování nic nemění a hlásí, že nezapsal."""
    s = await _prijaty_navrh(db, test_user)
    await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=8.0)
    r2 = await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=8.0)
    assert r2["observed_recorded"] is False
    assert r2["observed_dose"] == 8.0
    row = await _radek(db, s.id)
    assert (row.actual_dose, row.observed_dose) == (6.0, 8.0)


async def test_jine_pozdejsi_pozorovani_neprepise_prvni(db, test_user):
    """Platí první zápis (jako AUD7-008 u actual_dose)."""
    s = await _prijaty_navrh(db, test_user)
    await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=8.0)
    r = await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=9.0)
    assert r["observed_recorded"] is False
    row = await _radek(db, s.id)
    assert (row.actual_dose, row.observed_dose) == (6.0, 8.0)


async def test_podano_presne_podle_planu_se_taky_zapise(db, test_user):
    """Přijato 6, pero 6 ⇒ observed 6 (doklad „podáno podle plánu“ ≠ NULL „nevíme“)."""
    s = await _prijaty_navrh(db, test_user)
    await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=6.0)
    row = await _radek(db, s.id)
    assert (row.actual_dose, row.observed_dose) == (6.0, 6.0)


async def test_opakovane_prijeti_s_revalidaci_zustava_ciste_no_op(db, test_user):
    """Replay S revalidačními poli = opakované PŘIJETÍ, ne pozorování."""
    s = await _prijaty_navrh(db, test_user)
    r = await bcs.confirm_suggestion(
        db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=7.0,
        current_cgm=6.0, current_cgm_timestamp=datetime.now(timezone.utc),
        current_iob=0.0,
    )
    assert r["idempotent_replay"] is True
    row = await _radek(db, s.id)
    assert (row.actual_dose, row.observed_dose) == (6.0, None)


async def test_pozorovani_bez_prijeti_se_nezapise(db, test_user):
    """Návrh nepřijatý (actual_dose NULL) + confirm bez revalidace ⇒ 409-stav
    jako dnes a ⛔ žádné observed_dose (neměníme první, terapeutický krok)."""
    s = BolusSuggestion(
        user_id=test_user.id, current_cgm=6.0, current_iob=0.0,
        suggested_dose=6.0, confidence="medium", guardrails_triggered=[],
    )
    db.add(s)
    await db.flush()
    r = await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=8.0)
    assert r["status"] == "revalidation_required"
    row = await _radek(db, s.id)
    assert (row.actual_dose, row.observed_dose) == (None, None)


async def test_cizi_navrh_nejde_pozorovat(db, test_user):
    s = await _prijaty_navrh(db, test_user)
    r = await bcs.confirm_suggestion(db=db, user_id=test_user.id + 999, suggestion_id=s.id, actual_dose=8.0)
    assert r["status"] == "not_found"
    assert (await _radek(db, s.id)).observed_dose is None


async def test_endpoint_prijme_pozorovani_jak_ho_dnes_posila_mobil(client, auth_headers, db, test_user):
    """Celá cesta router → service → DB, tělo PŘESNĚ jako `pen_scan_helper.dart`
    (`suggestion_id` + `actual_dose`, nic víc) ⇒ bez změny mobilu."""
    s = await _prijaty_navrh(db, test_user)
    resp = await client.post(
        "/api/v1/bolus-calculator/confirm",
        json={"suggestion_id": s.id, "actual_dose": 8.0},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["observed_dose"] == 8.0
    row = await _radek(db, s.id)
    assert (row.actual_dose, row.observed_dose) == (6.0, 8.0)


# ── report: „přijato 6 U, podáno 8 U (+2 U)“ ────────────────────────────────

def _bs(suggested, actual, observed, created=None):
    from types import SimpleNamespace
    return SimpleNamespace(
        suggested_dose=suggested, actual_dose=actual, observed_dose=observed,
        created_at=created or datetime(2026, 9, 25, 12, 0, tzinfo=timezone.utc),
    )


def test_report_prijato_6_podano_8_plus_2():
    from routers.export_report import _bolus_observed_summary
    out = _bolus_observed_summary([_bs(6.0, 6.0, 8.0)], locale="cs")
    assert out["observed_count"] == 1
    assert out["observed_differs_count"] == 1
    assert out["avg_observed_delta"] == 2.0
    assert out["observed_items"][0]["text"] == "přijato 6 U, podáno 8 U (+2 U)"
    assert out["observed_items"][0]["delta"] == 2.0


def test_report_nevime_neni_nula():
    """observed NULL = NEVÍME ⇒ nepočítá se do průměru ani do seznamu."""
    from routers.export_report import _bolus_observed_summary
    out = _bolus_observed_summary(
        [_bs(6.0, 6.0, None), _bs(4.0, 4.5, 4.0), _bs(3.0, None, None)],
        locale="cs",
    )
    assert out["observed_count"] == 1
    assert out["observed_missing_count"] == 1
    assert out["avg_observed_delta"] == -0.5
    assert out["observed_items"][0]["text"] == "přijato 4,5 U, podáno 4 U (−0,5 U)"


def test_report_en():
    from routers.export_report import _bolus_observed_summary
    out = _bolus_observed_summary([_bs(6.0, 6.0, 6.0)], locale="en")
    assert out["observed_items"][0]["text"] == "accepted 6 U, given 6 U (±0 U)"
    assert out["observed_differs_count"] == 0


# ── migrace 0089: jen přidávající, upgrade/downgrade na skutečné PG ─────────

def _migrace():
    import importlib.util
    import pathlib
    p = (pathlib.Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0089_bolus_suggestion_observed_dose.py")
    spec = importlib.util.spec_from_file_location("mig0089", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migrace_navazuje_na_0088():
    m = _migrace()
    assert (m.revision, m.down_revision) == ("0089", "0088")


async def test_migrace_upgrade_downgrade_additivni_idempotentni(db, test_user):
    """Na skutečné PostgreSQL, uvnitř transakce testu (DDL je v PG transakční
    a na konci se vše vrátí). Schéma testu vzniká z modelu (sloupec už je) ⇒
    downgrade → upgrade → upgrade → downgrade → downgrade."""
    m = _migrace()
    s = await _prijaty_navrh(db, test_user)
    await bcs.confirm_suggestion(db=db, user_id=test_user.id, suggestion_id=s.id, actual_dose=8.0)
    conn = await db.connection()

    def _sloupce(sync_conn):
        return {c["name"]: c for c in sa.inspect(sync_conn).get_columns("bolus_suggestions")}

    def _beh(sync_conn, kroky):
        ctx = MigrationContext.configure(sync_conn)
        with Operations.context(ctx):
            for k in kroky:
                getattr(m, k)()

    await conn.run_sync(_beh, ["downgrade"])
    cols = await conn.run_sync(_sloupce)
    assert "observed_dose" not in cols
    # existující řádek nedotčen
    r = (await conn.execute(sa.text(
        "SELECT actual_dose, suggested_dose FROM bolus_suggestions WHERE id=:i"), {"i": s.id})).one()
    assert tuple(r) == (6.0, 6.0)

    await conn.run_sync(_beh, ["downgrade"])   # idempotentní
    await conn.run_sync(_beh, ["upgrade"])
    await conn.run_sync(_beh, ["upgrade"])     # idempotentní
    cols = await conn.run_sync(_sloupce)
    c = cols["observed_dose"]
    assert c["nullable"] is True
    assert c["default"] is None                # ⛔ žádný default, který by psal historii
    assert isinstance(c["type"], (sa.Float, sa.Numeric))
    r = (await conn.execute(sa.text(
        "SELECT actual_dose, observed_dose FROM bolus_suggestions WHERE id=:i"), {"i": s.id})).one()
    assert tuple(r) == (6.0, None)             # historie = NEVÍME, ne nula
