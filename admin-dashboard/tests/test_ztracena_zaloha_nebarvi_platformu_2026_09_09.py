"""⚠️ ZTRACENÁ ZÁLOHA CGM ⛔ NESMÍ BARVIT PLATFORMU (2026-09-09).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
9. 9. 2026 večer se majitel podíval na `/system` a nahoře svítilo::

    ⚠️ Platforma vyžaduje pozornost

⭐ Přitom bylo všechno v pořádku. Jediné, co „nesedělo", byl řádek::

    🚰 Libre     naposledy před 811,8 h     ⏳ Zastaralo

— tedy **záložní CGM senzor, který majitel od 7/2026 ⛔ ani nepoužívá**,
zatímco Dexcom tekl 3 minuty zpátky.

🪤 A TEĎ TA IRONIE. V `policy.ingest_group_summary` i v `system.html` stálo
černé na bílém, že se tohle stát ⛔ nesmí::

    ⛔ VRACÍ SE `state: None` SCHVÁLNĚ: `dashboard.js` počítá stav celé
    platformy z odznaků `status-badge` … a ⚠️ „tichá poznámka" (jeden ze
    dvou CGM mlčí) by navíc barvila platformu, přestože se o ní ⛔ schválně
    nebudí.

⇒ Ošetřil se **SOUHRN**, ⛔ ale ne **ŘÁDEK ZDROJE**. A `dashboard.js` sbírá
`status-badge` ze VŠECH řádků. ⭐ Půlka pravidla je horší než žádné: vypadá
to jako hotová věc a přitom díra zůstala otevřená.

⭐⭐ PRAVIDLO, KTERÉ TENHLE SOUBOR HLÍDÁ
--------------------------------------
Když `classify_ingest` řekne **„tohle je tichá poznámka"** (zdroj je
v `cgm_backup_lost`, tedy glykémie prokazatelně teče odjinud), ⛔ **nesmí
z toho být odznak** — v CELÉ obrazovce, ⛔ ne jen v souhrnu.

⚠️ A druhá půlka, stejně důležitá: ⭐ **řádek ⛔ NEMIZÍ** a pořád říká, že
záloha mlčí. Kdyby zmizel, ztratila by se informace o ztracené redundanci —
a to je porušení pravidla POZITIVNÍ DETEKCE, jen z druhé strany.

📌 Souvislost: `docs/CLAUDE-KNOWLEDGE-GOTCHAS.md` → *„PRAVIDLO: varování nad
stavem, který NEMŮŽE nastat, není neškodné — je to trénink ignorovat
varování"* a `tests/test_cgm_jako_skupina_2026_09_07.py` (skupinový verdikt).

    cd admin-dashboard && python3 -m pytest \\
        tests/test_ztracena_zaloha_nebarvi_platformu_2026_09_09.py -q
"""
from __future__ import annotations

import re

from tests.conftest import envelope


# ── Pomocníci ───────────────────────────────────────────────────────────────

def _row(key, state, age_seconds, kind="realtime"):
    return {
        "key": key,
        "kind": kind,
        "state": state,
        "age_seconds": age_seconds,
        "freshness": "stale" if state == "stale" else "fresh",
        "last_ingest_at": "2026-08-06T05:00:00Z",
    }


def _set_flow(fake_api, rows):
    fake_api.responses["/system"] = envelope(
        state="ok", freshness="fresh", data={"ingest": rows}
    )


#: Provozní stav majitele 9. 9. 2026: Dexcom teče, Libre mlčí 811,8 h.
_DEXCOM_TECE_LIBRE_MLCI = [
    _row("dexcom", "ok", 180.0),
    _row("libre", "stale", 2922480.0),
]

#: ⛔ Skutečný výpadek: ⛔ ŽÁDNÝ CGM zdroj nemá čerstvá data.
_OBA_CGM_MLCI = [
    _row("dexcom", "stale", 7200.0),
    _row("libre", "stale", 2922480.0),
]


#: Otevírací značka řádku metriky (`macros.html` → `metric_row`).
#:
#: 🪤 ⛔ NESMÍ to být prostý prefix `<div class="metric-row` — ten matchuje
#: i VNITŘNÍ `<div class="metric-row-name">`. První verze pomocníka na to
#: doplatila: řez začal uvnitř řádku, minul jeho konec a natáhl se přes celý
#: následující panel. ⇒ Vzor musí končit buď uvozovkou, nebo mezerou před
#: `state-` — tedy přesně to, co umí vyrobit `metric_row`.
_ROW_RE = re.compile(r'<div class="metric-row(?:"| state-)')


def _libre_radek(html):
    """Vytáhne PŘESNĚ jeden `metric-row`, na kterém je Libre.

    ⚠️ Hledá se přes `system.ingest[libre]` — to je klíč, který šablona
    vykresluje jako `metric-code`. ⛔ Nehledat podle slova „Libre": to je
    v nápovědách a v textu skupiny taky.

    🪤 DVA POKUSY, DVĚ RŮZNÉ CHYBY — a obě vypadaly jako vada OPRAVY:
      1. „od značky k dalšímu `metric-code`" — Libre je v téhle sestavě
         **poslední zdroj**, takže se řez natáhl přes konec tabulky.
      2. „od začátku řádku k začátku dalšího řádku" — jenže mezi řádkem Libre
         a dalším `metric-row` leží **celý panel „📡 Čerstvost ingestů"**
         s odznakem `status-badge state-suppressed` (k-anonymita).
    ⇒ Obojí našlo odznak, který s Libre ⛔ nemá nic společného.

    ⭐ ŘEŠENÍ: řádek se ukrojí tam, kde **opravdu končí to podstatné**.
    `metric_row` kreslí v pevném pořadí:
        `metric-row-name` → `metric-row-value` → *odznak (jen když je stav)*
        → `help_bubble` (`<details class="metric-help">`)
    ⇒ Odznak, pokud existuje, leží **mezi hodnotou a nápovědou**. Řez do
    `<details class="metric-help"` tedy pokrývá přesně to, na co se ptáme,
    a ⛔ nemůže zabloudit do jiného panelu.
    """
    assert "system.ingest[libre]" in html, "řádek Libre se vůbec nevykreslil"
    idx = html.index("system.ingest[libre]")
    zacatky = [m.start() for m in _ROW_RE.finditer(html)]
    pred = [p for p in zacatky if p < idx]
    assert pred, "před řádkem Libre není žádný metric-row — změnila se šablona?"
    zacatek = pred[-1]
    konec = html.find('<details class="metric-help"', idx)
    assert konec != -1, "za řádkem Libre není nápověda — změnila se šablona?"
    return html[zacatek:konec]


# ── 🔴 Jádro: ztracená záloha ⛔ nebarví platformu ───────────────────────────

def test_ztracena_zaloha_nedostane_odznak(admin_client, fake_api):
    """🔴 TOHLE JE TEN TEST. Libre mlčí, Dexcom teče ⇒ ⛔ žádný `status-badge`.

    ⭐ Tvrdí se PŘESNÁ nepřítomnost odznaku na TOM řádku — ⛔ ne „stránka
    neobsahuje slovo Zastaralo" (to by prošlo i kdyby odznak nesl jiný text).
    """
    _set_flow(fake_api, _DEXCOM_TECE_LIBRE_MLCI)
    html = admin_client.get("/system").text
    radek = _libre_radek(html)
    assert "status-badge" not in radek, (
        "řádek ztracené zálohy má odznak ⇒ dashboard.js z něj obarví "
        "celou platformu — přesně ta vada, kvůli které tenhle test vznikl"
    )


def test_ztracena_zaloha_je_porad_videt_a_rekne_proc(admin_client, fake_api):
    """⭐ Druhá půlka pravidla: ⛔ ticho ⛔ NENÍ řešení — řádek musí zůstat.

    Kdyby se řádek schoval, ztratila by se informace o ztracené redundanci.
    """
    _set_flow(fake_api, _DEXCOM_TECE_LIBRE_MLCI)
    html = admin_client.get("/system").text
    radek = _libre_radek(html)
    assert "záloha mlčí" in radek           # ⭐ řekne CO
    assert "glykémie teče" in radek         # ⭐ a řekne PROČ to není poplach
    assert "system.ingest[libre]" in radek  # ⛔ řádek nezmizel


# ── ⛔ Opačný směr: skutečný výpadek odznak DOSTAT MUSÍ ──────────────────────

def test_kdyz_mlci_OBA_CGM_zdroje_odznak_zustava(admin_client, fake_api):
    """🔴 Pojistka proti přeučení: ⛔ tohle už je skutečný výpadek.

    ⚠️ Bez tohohle testu by šlo „opravit" barvení platformy tak, že by se
    odznak přestal kreslit VŽDYCKY — a dohled by mlčel i ve chvíli, kdy
    ⛔ nikdo neví, kolik má pacient cukru.

    ⭐ `cgm_backup_lost` je v téhle situaci PRÁZDNÉ (glykémie ⛔ neteče
    odnikud), takže se větev „tichá poznámka" ⛔ nespustí.
    """
    _set_flow(fake_api, _OBA_CGM_MLCI)
    html = admin_client.get("/system").text
    radek = _libre_radek(html)
    assert "status-badge" in radek, (
        "když mlčí OBA CGM zdroje, řádek MUSÍ nést odznak — jinak by "
        "dohled zamlčel skutečný výpadek"
    )
    assert "záloha mlčí" not in radek       # ⛔ tohle není ztráta zálohy


def test_zdravy_zdroj_se_chova_jako_dosud(admin_client, fake_api):
    """⭐ Regrese: na tekoucím zdroji se ⛔ nic nezměnilo."""
    _set_flow(fake_api, _DEXCOM_TECE_LIBRE_MLCI)
    html = admin_client.get("/system").text
    assert "system.ingest[dexcom]" in html
    assert "naposledy před 3 min" in html   # ⛔ formát času beze změny
