"""⚖️ Co se smí zastavit, když se člověk 10 dní nepotvrdil — ⭐ JMENNÝ SEZNAM.

═══════════════════════════════════════════════════════════════════════════
🔴 NÁLEZ, KVŮLI KTERÉMU TENHLE SOUBOR VZNIKL (18. 9. 2026)
═══════════════════════════════════════════════════════════════════════════

Majitel schválil **variantu C**: po lhůtě (10 dní) se zastaví zpracování pro
ten účel — *„kdo nechce, ať appku nepoužívá; jsme doplňková aplikace"* — ⭐ ale
**s výjimkou pro alarmy**, protože trestat se má **odmítnutí**, ⛔ ne mlčení
(dovolená, rozbitý telefon, přehlédnutý dialog).

⚠️⚠️ Při stavbě se ukázalo, že „výjimka pro alarmy" ⛔ **nestačí napsat** —
je potřeba vědět, **kudy alarm doopravdy teče**. A teče přes dva účely, které
by variantu C jinak umlčely:

* ``care_analytics`` zamyká ``POST /glucose/readings/`` ⇒ zastavit ho
  znamená ⛔ **přestat přijímat glykémie**.
* ``third_party_integrations`` zamyká připojení a čtení CGM ⇒ zastavit ho
  znamená ⛔ **odpojit senzor**.

⇒ U uživatele s jediným zdrojem by v obou případech po 10 dnech mlčení
⛔ **přestaly chodit noční hypo alarmy**. ⭐⭐ *Rozhoduj FAKTEM, ⛔ ne vůlí —
u všeho, co může umlčet poplach.*

⚖️ A je to i právně vratké: souhlas podmíněný ztrátou **bezpečnostní**
funkce nemusí být „svobodně udělený" (GDPR čl. 7 odst. 4) ⇒ ⚠️ mohl by být
**neplatný** — tedy horší než žádný.

═══════════════════════════════════════════════════════════════════════════
⭐ PROTO POZITIVNÍ VÝČET, ⛔ NE SEZNAM VÝJIMEK
═══════════════════════════════════════════════════════════════════════════

🪤 Kdyby se psalo *„zastav všechno kromě alarmových účelů"*, tak **nový účel,
na který si nikdo nevzpomene, by se začal zastavovat sám** — a kdyby náhodou
ležel na cestě dat, umlčel by poplach. ⇒ Obráceně: zastavit se smí ⛔ **jen
to, co je tady jmenovitě napsané**, a ke každému je napsáno **proč je to
bezpečné**. Nový účel je tedy ⭐ automaticky **nezastavitelný**, dokud ho
někdo vědomě nepřidá.

⚠️ Celé je to navíc ⛔ **vypnuté**, dokud ``settings.reconsent_zastavit_po_lhute``
není ``True`` (default ``False``). ⇒ Nasazení tohohle souboru samo o sobě
⛔ **nemění chování ani o písmeno**.
"""
from __future__ import annotations

from models.consent_purpose import CONSENT_PURPOSE_SET

#: ⭐ ÚČELY, KTERÉ SE PO LHŮTĚ SMĚJÍ ZASTAVIT — a **proč to neumlčí poplach**.
#:
#: ⛔ Sem ⛔ NEPATŘÍ nic, co leží na cestě glykémie do telefonu. Přidání
#: řádku je **rozhodnutí o bezpečnosti**, ⛔ ne úklid — a pojistka
#: `tests/test_reconsent_varianta_c_neumlci_alarm_2026_09_18.py` ho odmítne,
#: pokud se dotkne alarmové cesty.
ZASTAVITELNE_PO_LHUTE: dict[str, str] = {
    "model_training": (
        "Trénink modelů běží mimo appku a mimo alarmovou cestu. Zastavení "
        "uživatel v telefonu NEPOZNÁ — nepřijde o žádnou funkci."
    ),
    "labs_docs_processing": (
        "Zpracování nahraných laboratorních dokumentů. Ruční, jednorázové, "
        "BEZ vazby na glykémii i na alarmy."
    ),
    "crash_reports": (
        "RUČNÍ hlášení pádu, které uživatel sám odesílá. Zastavení mu vezme "
        "možnost poslat hlášení, NE data ani upozornění."
    ),
    "analytics_diagnostics": (
        "Automatická telemetrie technických chyb. Je opt-in a default "
        "VYPNUTÁ; zastavení je návrat do výchozího stavu."
    ),
    # ⭐ F9 (23. 10. 2026): darování dat — spec §4 krok 3.
    "data_donation": (
        "Darování běží mimo appku i mimo alarmovou cestu; zastavení = žádný "
        "další balíček, uživatel nepřijde o žádnou funkci."
    ),
    # ⭐ F9-M (25. 10. 2026): zvláštní souhlas „cyklus“ (podmnožina darování).
    "data_donation_cycle": (
        "Jen údaje o cyklu a těhotenství v balíčku darování; zastavení = balíček "
        "je dál bez nich, mimo alarmovou cestu, uživatel nepřijde o žádnou funkci."
    ),
}

#: 🔴 ÚČELY, KTERÉ SE ⛔ NIKDY ZASTAVIT ⛔ NESMÍ — a **kudy jimi teče alarm**.
#: ⭐ Napsané jmenovitě, ⛔ ne odvozené: *seznam bez důvodů se za rok čte
#: jako svévole a někdo ho „uklidí".*
NIKDY_NEZASTAVOVAT: dict[str, str] = {
    "care_analytics": (
        "Zamyka POST /glucose/readings/ — prijem glykemii. Zastavit ho "
        "znamena prestat prijimat merení => alarm nema z ceho vzniknout."
    ),
    "third_party_integrations": (
        "Zamyka pripojeni a cteni CGM (Dexcom, Libre) i hodinek. Zastavit "
        "ho znamena odpojit senzor => u uzivatele s jedinym zdrojem "
        "skonci nocni hypo alarmy."
    ),
}


def smi_se_zastavit(purpose: str) -> bool:
    """⭐ Smí se pro tenhle účel po lhůtě zastavit zpracování?

    ⛔ Neznámý účel ⇒ ``False``. ⭐ *Co není jmenovitě povolené, je zakázané* —
    u věci, která může umlčet poplach, je to jediné bezpečné výchozí chování.
    """
    return purpose in ZASTAVITELNE_PO_LHUTE


def duvod(purpose: str) -> str | None:
    """Proč se účel smí (nebo ⛔ nesmí) zastavit — ⭐ pro dohled a pro logy."""
    if purpose in ZASTAVITELNE_PO_LHUTE:
        return ZASTAVITELNE_PO_LHUTE[purpose]
    if purpose in NIKDY_NEZASTAVOVAT:
        return NIKDY_NEZASTAVOVAT[purpose]
    return None


def prehled() -> dict[str, dict[str, str | bool]]:
    """Tabulka pro dohled: účel → smí/nesmí + důvod. ⛔ Žádná osobní data.

    ⭐ Prochází se kanonický výčet ``ConsentPurpose`` ⇒ **nový účel se tu
    objeví sám** a rovnou jako *nezastavitelný* — ⛔ nikdo si na něj
    nemusí vzpomenout.
    """
    out: dict[str, dict[str, str | bool]] = {}
    for u in sorted(CONSENT_PURPOSE_SET):
        out[u] = {
            "smi_se_zastavit": smi_se_zastavit(u),
            # ❔ Účel, který ⛔ není ani v jednom seznamu, ⛔ nemá důvod —
            # a to je ⭐ samo o sobě informace: nikdo o něm nerozhodl.
            "duvod": duvod(u) or "⛔ nikdo o tomhle účelu nerozhodl",
        }
    return out


# EOF buffer for OneDrive integrity.
# ..............................................
