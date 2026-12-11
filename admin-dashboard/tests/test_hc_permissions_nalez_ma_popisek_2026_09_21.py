"""🩺 `hc_permissions_missing` / `hc_permissions_unknown` — nález o oprávnění
k Health Connectu musí dojít na obrazovku I do notifikace česky (2026-09-21,
dávka C4).

Backend (souběžně, BACKLOG B2-a) přidává do tepu telefonu pole
`hc_permissions_granted` (bool | None). Z něj vzniknou dva důvody:

* `hc_permissions_missing` — appka oprávnění PROKAZATELNĚ nemá ⇒ 🔴 data
  z Health Connectu nechodí a nebudou;
* `hc_permissions_unknown` — ❔ nevíme ⇒ žádný poplach, jen se to řekne.

Stejný vzor jako `dnd_unknown` (viz `test_dnd_unknown_je_v_nalezech_2026_09_21`):
popisky jsou v dohledu PŘEDEM, aby se v den, kdy backend důvod začne posílat,
nevypsal syrový klíč — ani na `/patients`, ani ve zprávě.

⭐ Doktrína: „Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST."
`_missing` je výsledek (mluví jistě), `_unknown` je neznalost (říká „nevíme").
Popisky se nesmí prohodit ani slít.

Co se hlídá:
1. oba důvody mají český popisek pro zprávu (ne syrový klíč) a jmenují
   Health Connect;
2. `_unknown` říká „nevíme"; `_missing` NEříká „nevíme" (víme to);
3. ⛔ ani jeden netvrdí příčinu, kterou neznáme (žádné „(…?)" hádání);
4. na `/patients` se oba vykreslí jako nález s textem;
5. text dojde i do notifikace (`patient_definitions`);
6. oba klíče jsou v inline mapě šablony (parita se `policy.py`);
7. karta „Oprávnění" kreslí `permissions.hc_permissions_granted` ve TŘECH
   stavech (✅ / ⛔ / ❔) — a starší backend bez klíče dá ❔, ne mlčení.
"""
from app.alerting import patient_definitions
from app.policy import PATIENT_ALERT_PREFIX, PATIENT_REASON_LABELS, patient_reason_text
from tests.conftest import envelope, patient, patient_ops_data
from tests.test_dnd_unknown_je_v_nalezech_2026_09_21 import _template_reason_keys

MISSING = "hc_permissions_missing"
UNKNOWN = "hc_permissions_unknown"


# ── 1) popisek pro zprávu ────────────────────────────────────────────────────

def test_hc_permissions_missing_ma_cesky_popisek_pro_zpravu():
    text = patient_reason_text(MISSING)
    assert text != MISSING, "syrový klíč v notifikaci = nález, který nikdo nepřečte"
    assert "Health Connect" in text
    assert "oprávnění" in text
    # 🔴 je to VÝSLEDEK: data nechodí a nebudou — zpráva to musí říct.
    assert "nechodí" in text and "nebudou" in text


def test_hc_permissions_unknown_ma_cesky_popisek_pro_zpravu():
    text = patient_reason_text(UNKNOWN)
    assert text != UNKNOWN
    assert "Health Connect" in text
    assert "oprávnění" in text


# ── 2) „nevíme" jen tam, kde opravdu nevíme ─────────────────────────────────

def test_unknown_rika_nevime_a_missing_ne():
    assert "nevíme" in patient_reason_text(UNKNOWN)
    assert "nevíme" not in patient_reason_text(MISSING), \
        "chybějící oprávnění je fakt, ne neznalost — „nevíme“ by ho rozmělnilo"


def test_unknown_netvrdi_ze_opravneni_chybi():
    """❔ musí zůstat ❔: popisek `_unknown` nesmí znít jako `_missing`."""
    text = patient_reason_text(UNKNOWN)
    assert "nemá" not in text
    assert "nechodí" not in text and "nebudou" not in text


# ── 3) ⛔ žádné hádání příčiny ──────────────────────────────────────────────

def test_popisky_hc_nehadaji_pricinu():
    """Odsud nepoznáme, jestli oprávnění odebral uživatel, jestli je to nová
    instalace nebo chyba mostu — popisek to nesmí tvrdit (past `heartbeat_never`
    a jeho „(starší verze appky?)")."""
    for key in (MISSING, UNKNOWN):
        text = patient_reason_text(key).lower()
        assert "?" not in text, key
        for guess in ("odebral", "odebráno", "starší", "apk", "nová instalace"):
            assert guess not in text, (key, guess)


# ── 4) obrazovka: nález se vykreslí s textem ────────────────────────────────

def test_hc_permissions_missing_je_na_strance_pacienta_jako_nalez(admin_client, fake_api):
    row = patient(state="degraded", reasons=[MISSING])
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="degraded"))
    text = admin_client.get("/patients").text
    assert "appka nemá oprávnění k Health Connectu" in text
    assert "nechodí a nebudou" in text


def test_hc_permissions_unknown_je_na_strance_pacienta_jako_nalez(admin_client, fake_api):
    row = patient(state="unknown", reasons=[UNKNOWN])
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="unknown"))
    text = admin_client.get("/patients").text
    assert "telefon neřekl, jestli má appka oprávnění k Health Connectu" in text
    # ⛔ Obrazovka nesmí u „nevíme" tvrdit, že oprávnění chybí.
    assert "appka nemá oprávnění k Health Connectu" not in text


# ── 5) notifikace: řetěz dojde až do zprávy ─────────────────────────────────

def _sources(rows):
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "patients": envelope(data=patient_ops_data(rows)),
    }


def test_hc_permissions_missing_dojde_do_notifikace_cesky():
    definitions = patient_definitions(_sources([patient(label="P-hc", state="degraded", reasons=[MISSING])]))
    message = definitions[PATIENT_ALERT_PREFIX + "P-hc"].message
    assert "appka nemá oprávnění k Health Connectu" in message
    assert MISSING not in message, "syrový klíč ve zprávě"


def test_hc_permissions_unknown_dojde_do_notifikace_cesky():
    definitions = patient_definitions(_sources([patient(label="P-hc", state="unknown", reasons=[UNKNOWN])]))
    message = definitions[PATIENT_ALERT_PREFIX + "P-hc"].message
    assert "telefon neřekl, jestli má appka oprávnění k Health Connectu" in message
    assert UNKNOWN not in message


# ── 6) parita šablona × policy ──────────────────────────────────────────────

def test_hc_klice_jsou_v_obou_mapach():
    """Obecnou paritu hlídá `test_sablona_a_policy_znaji_stejne_duvody`; tady
    se jmenovitě ověřuje, že tyhle dva klíče znají OBĚ strany."""
    template_keys = _template_reason_keys()
    for key in (MISSING, UNKNOWN):
        assert key in PATIENT_REASON_LABELS, key
        assert key in template_keys, key


# ── 7) karta oprávnění: tři stavy, ne dva ───────────────────────────────────

_CARD_OK = "✅ appka má oprávnění k Health Connectu"
_CARD_BAD = "⛔ appka nemá oprávnění k Health Connectu"
_CARD_UNKNOWN = "❔ nevíme, jestli má appka oprávnění k Health Connectu"


def _page_with_hc(admin_client, fake_api, value, *, omit=False):
    row = patient()
    if omit:
        row["permissions"].pop("hc_permissions_granted", None)
    else:
        row["permissions"]["hc_permissions_granted"] = value
    fake_api.patient_ops = envelope(data=patient_ops_data([row]))
    return admin_client.get("/patients").text


def test_karta_opravneni_hc_true(admin_client, fake_api):
    text = _page_with_hc(admin_client, fake_api, True)
    assert _CARD_OK in text
    assert _CARD_BAD not in text and _CARD_UNKNOWN not in text


def test_karta_opravneni_hc_false(admin_client, fake_api):
    text = _page_with_hc(admin_client, fake_api, False)
    assert _CARD_BAD in text
    assert _CARD_OK not in text and _CARD_UNKNOWN not in text


def test_karta_opravneni_hc_none_je_nevime(admin_client, fake_api):
    """⛔ `None` NENÍ `False`: nevíme se nesmí vykreslit jako ⛔ ani jako ✅."""
    text = _page_with_hc(admin_client, fake_api, None)
    assert _CARD_UNKNOWN in text
    assert _CARD_OK not in text and _CARD_BAD not in text


def test_karta_opravneni_hc_chybejici_klic_je_nevime(admin_client, fake_api):
    """Starší backend klíč vůbec neposílá — karta řekne ❔, ⛔ ne mlčení."""
    text = _page_with_hc(admin_client, fake_api, None, omit=True)
    assert _CARD_UNKNOWN in text
