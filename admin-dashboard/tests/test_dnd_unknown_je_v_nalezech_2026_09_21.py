"""❔ `dnd_unknown` — „nevíme" o Nerušit musí dojít až do NÁLEZŮ (2026-09-21).

Proč tenhle soubor existuje (BACKLOG ~ř. 2746, balíček B4 „dohled"):

Karta pacienta už dávno umí říct ❔ „nevíme, jestli přebíjí Nerušit"
(`patients.html`, macro `flag` nad `permissions.dnd_bypass_active`). Jenže
SEZNAM NÁLEZŮ — to, co člověk čte jako první a co jde do notifikace — o tom
mlčel: backend důvod `dnd_unknown` neměl a dashboard pro něj neměl popisek.
Protějšek `monitoring_unknown` (backend `patient_ops_service.py:473`) existuje
od 31. 8., ale i ten v `policy.PATIENT_REASON_LABELS` CHYBĚL — v notifikaci by
se vypsal syrový klíč.

⭐ Doktrína: „Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje."
Popisky jsou tu předem (backendová část je v `backend/`, mimo tenhle balíček),
aby řetěz došel na obrazovku i do zprávy hned, jak backend důvod začne posílat.

Co se hlídá:
1. oba důvody „nevíme" mají český popisek pro zprávu i pro obrazovku;
2. na `/patients` se `dnd_unknown` vykreslí jako nález s textem, ne jako
   syrový klíč;
3. ⛔ dvě mapy popisků (šablona × `policy.py`) se nesmí rozejít v KLÍČÍCH —
   přesně tak vzniklo chybějící `monitoring_unknown`;
4. 🪤 popisky jsou holý text — žádné `**` ani backticky (past z `system.html`);
5. ⛔ popisek `heartbeat_never` v notifikaci netvrdí příčinu, kterou neznáme
   (obrazovka to už dávno neříká — poplach nesmí říkat něco jiného).
"""
import re
from pathlib import Path

from app.policy import PATIENT_REASON_LABELS, patient_reason_text
from tests.conftest import envelope, patient, patient_ops_data

_TEMPLATE = Path(__file__).resolve().parents[1] / "app" / "templates" / "patients.html"


def _template_reason_keys() -> set[str]:
    """Klíče z inline mapy `{ 'reason': 'text', … }.get(reason, reason)` v šabloně.

    Bere se JEN blok mezi `{% for reason in p.reasons %}` a `.get(reason, reason)`,
    aby se nechytly jiné slovníky v šabloně (odznaky stavů, `source_labels`…).
    """
    source = _TEMPLATE.read_text(encoding="utf-8")
    start = source.index("{% for reason in p.reasons %}")
    end = source.index(".get(reason, reason)", start)
    block = source[start:end]
    keys = set(re.findall(r"^\s*'([a-z_]+)':\s*'", block, flags=re.MULTILINE))
    assert keys, "inline mapa důvodů v patients.html nenalezena — změnila se šablona?"
    return keys


# ── 1) oba důvody „nevíme" mají popisek ─────────────────────────────────────

def test_dnd_unknown_ma_cesky_popisek_pro_zpravu():
    text = patient_reason_text("dnd_unknown")
    assert text != "dnd_unknown", "syrový klíč v notifikaci = nález, který nikdo nepřečte"
    assert "Nerušit" in text
    assert "nevíme" in text


def test_monitoring_unknown_ma_cesky_popisek_pro_zpravu():
    """Backend tenhle důvod posílá od 31. 8. — a zpráva by ho vypsala syrově."""
    text = patient_reason_text("monitoring_unknown")
    assert text != "monitoring_unknown"
    assert "nevíme" in text


# ── 2) obrazovka: nález se vykreslí s textem ────────────────────────────────

def test_dnd_unknown_je_na_strance_pacienta_jako_nalez(admin_client, fake_api):
    """Heartbeat dorazil, ale o Nerušit neřekl nic (`dnd_bypass_active = null`).
    Karta říká ❔, a nově to musí říct i seznam nálezů — ne syrový klíč."""
    row = patient(state="unknown", reasons=["dnd_unknown"])
    row["permissions"]["dnd_bypass_active"] = None
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="unknown"))
    text = admin_client.get("/patients").text
    assert "telefon neřekl, jestli hypo alarm přebíjí režim Nerušit" in text
    # Karta oprávnění zůstává ❔ — nález a karta si neodporují.
    assert "nevíme, jestli přebíjí Nerušit" in text
    # ⛔ Žádné tvrzení ani jedním směrem.
    assert "Nerušit může hypo alarm umlčet" not in text
    assert "hypo alarm přebíjí Nerušit</span>" not in text


# ── 3) ⛔ dvě mapy popisků se nesmí rozejít v klíčích ────────────────────────

def test_sablona_a_policy_znaji_stejne_duvody():
    """Přesně takhle vzniklo chybějící `monitoring_unknown`: šablona ho dostala
    31. 8., `policy.py` ne. Nový důvod = dva řádky, nebo tenhle test zčervená."""
    template_keys = _template_reason_keys()
    policy_keys = set(PATIENT_REASON_LABELS)
    assert template_keys - policy_keys == set(), "šablona zná důvod, který zpráva vypíše syrově"
    assert policy_keys - template_keys == set(), "zpráva zná důvod, který obrazovka vypíše syrově"
    assert "dnd_unknown" in template_keys
    assert "monitoring_unknown" in template_keys


# ── 4) 🪤 holý text ──────────────────────────────────────────────────────────

def test_popisky_duvodu_jsou_holy_text_bez_markdownu():
    """Popisek se vykresluje bez markdown filtru — `**tučně**` by se vypsalo
    doslova, v notifikaci i na obrazovce."""
    for key, label in PATIENT_REASON_LABELS.items():
        assert "*" not in label and "`" not in label, key
    source = _TEMPLATE.read_text(encoding="utf-8")
    start = source.index("{% for reason in p.reasons %}")
    end = source.index(".get(reason, reason)", start)
    for key, label in re.findall(r"^\s*'([a-z_]+)':\s*'([^']*)'", source[start:end], flags=re.MULTILINE):
        assert "*" not in label and "`" not in label, key


# ── 5) ⛔ poplach netvrdí příčinu, kterou neznáme ────────────────────────────

def test_heartbeat_never_ve_zprave_nehada_pricinu():
    """`test_patients_ops_2026_08_31` to hlídá pro OBRAZOVKU („nehlásí (starší
    APK)" zakázáno). Zpráva říkala „(starší verze appky?)" dál — nová instalace,
    zabitá služba i telefon bez sítě vypadají odsud stejně."""
    text = patient_reason_text("heartbeat_never")
    assert "starší" not in text.lower()
    assert "apk" not in text.lower()
    assert "nevíme" in text
