"""T1-29 / O14 A (majitel 29. 9. 2026): banner „druhý skutečný pacient" nejde potvrdit.

🗣️ Majitel (dialog 29. 9. 2026 večer, `docs/tester1/PLAN-VLN.md` — Rozhodnutí
majitele, O14 A): *„ted neresim -> tester vyslovne i na schuzce rekl ze s tim
nema problem"* ⇒ zapsat potvrzení s datem 29. 9. 2026 do kódu, banner znovu
až u 3. skutečného pacienta.

CO SE ZAMYKÁ
------------
1. 2 skuteční pacienti + potvrzení pro 2 ⇒ ⛔ ne `required` (dnes `required`).
2. 3 skuteční pacienti ⇒ `required` (pojistka dál žije — jen o krok dál).
3. Bez potvrzení (``confirmed_for=None``) platí původní hranice 1 pacient.
4. Potvrzení nese datum a odkaz na zápis rozhodnutí a jde ven v `/overview`
   (aditivní klíče), ať dohled může ukázat, CO a KDY bylo potvrzeno.
5. ❔ Neznámý počet zůstává `unknown`.

    GB_PGDATA=/tmp/pg_t1d bash scripts/dev-sandbox-postgres.sh tests/test_t1d_soukromi_potvrzeno_2026_09_29.py
"""
import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

from services import admin_dashboard_service as ads  # noqa: E402


def test_potvrzeni_majitele_je_v_kodu_s_datem_a_odkazem():
    """⭐ VV-S4 (29. 10. 2026, GlucoBite Open): potvrzení majitele ⛔ už NENÍ
    výchozí hodnota v kódu (cizí server by ho zdědil) — výchozí = bez potvrzení;
    majitel má 2 / 2026-09-29 / odkaz O14 A v `.env` (PRIVACY_REVIEW_CONFIRMED_*)."""
    assert ads.PRIVACY_REVIEW_CONFIRMED_FOR == 0
    assert ads.PRIVACY_REVIEW_CONFIRMED_ON == ""
    assert ads.PRIVACY_REVIEW_CONFIRMED_REF == ""


def test_dva_pacienti_s_potvrzenim_nejsou_required():
    """⭐ T1-29: dnes `required` ⇒ po opravě `not_required` (s potvrzením pro 2)."""
    assert ads.privacy_review_state(2, confirmed_for=2) == "not_required"


def test_treti_pacient_banner_vrati():
    assert ads.privacy_review_state(3) == "required"
    assert ads.privacy_review_state(3, confirmed_for=2) == "required"
    assert ads.privacy_review_state(17) == "required"


def test_bez_potvrzeni_plati_puvodni_hranice_jeden_pacient():
    assert ads.privacy_review_state(1, confirmed_for=None) == "not_required"
    assert ads.privacy_review_state(2, confirmed_for=None) == "required"


def test_potvrzeni_nemuze_hranici_snizit():
    """Potvrzení pro méně pacientů, než kryje původní rozhodnutí, ⛔ nic nezpřísní
    ani neuvolní pod základní hranici (1)."""
    assert ads.privacy_review_state(1, confirmed_for=0) == "not_required"
    assert ads.privacy_review_state(2, confirmed_for=0) == "required"


def test_neznamy_pocet_zustava_unknown():
    assert ads.privacy_review_state(None) == "unknown"


def test_overview_pole_jsou_aditivni_a_nesou_potvrzeni(monkeypatch):
    # ⭐ VV-S4 (29. 10. 2026): potvrzení majitele jde z `.env` (výchozí v kódu = 0)
    from config import settings

    monkeypatch.setattr(settings, "privacy_review_confirmed_for", 2)
    monkeypatch.setattr(settings, "privacy_review_confirmed_on", "2026-09-29")
    monkeypatch.setattr(settings, "privacy_review_confirmed_ref",
                        "docs/tester1/PLAN-VLN.md — Rozhodnutí majitele 29. 9. 2026, O14 A")
    fields = ads.privacy_review_fields(2)
    assert fields["review"] == "not_required"
    assert fields["real_patients"] == 2
    # ⭐ `review_limit` = kolik pacientů rozhodnutí kryje (2), ⛔ ne zastaralá 1
    assert fields["review_limit"] == 2
    assert fields["review_confirmed_for"] == 2
    assert fields["review_confirmed_on"] == "2026-09-29"
    assert "O14" in fields["review_confirmed_ref"]
    # ⛔ žádný identifikátor (síto agregátů dohledu)
    for key in fields:
        assert key not in {"user_id", "email", "label", "name", "users"}

    third = ads.privacy_review_fields(3)
    assert third["review"] == "required" and third["real_patients"] == 3

    unknown = ads.privacy_review_fields(None)
    assert unknown["review"] == "unknown" and unknown["real_patients"] is None


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
