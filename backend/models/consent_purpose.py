"""Consent purposes (účely zpracování) — JEDINÝ zdroj pravdy (D-01).

Codex nález D-01: runtime consent model. Tyto účely definují, k čemu uživatel
uděluje / odvolává souhlas. Drž je na JEDNOM místě — modely, service, router
i require_consent() z toho čerpají, aby se hodnoty nikde nerozešly.

Účely:
  - care_analytics            — zpracování dat pro personalizovanou péči a
                                analytiku v appce (statistiky, vzorce, alerty).
  - model_training            — použití (pseudonymizovaných) dat pro trénink
                                vlastního DM1 modelu (severka: model + multi-user).
  - labs_docs_processing      — zpracování nahraných lab výsledků / dokumentů.
  - third_party_integrations  — propojení a čtení dat z 3rd-party zdrojů
                                (Garmin, Oura, Dexcom, Health Connect).
  - crash_reports             — RUČNÍ hlášení pádu (uživatel odešle report,
                                server ho pošle e-mailem; routers/crash_report).
  - analytics_diagnostics     — AUTOMATICKÁ diagnostická telemetrie technických
                                chyb appky (``app_error_log``, migrace 0065).
                                Opt-in, default VYPNUTO, fail-closed gate
                                ``utils/diagnostics_consent`` NEZÁVISLÝ na
                                ``consent_enforced``. Odvolání = mazání dat
                                (``services/diagnostics_purge``).
  - data_donation             — F9 (23. 10. 2026): DAROVÁNÍ pseudonymizovaných
                                dat pro výzkum (balíčky do odchozí složky,
                                ⛔ server je nikam neposílá). Fail-closed brána
                                ``services/donation/souhlas`` NEZÁVISLÁ na
                                ``consent_enforced``. Text v ``consent_texts.json``
                                je ⚖️ PRACOVNÍ (zapnutí až po advokátovi).
  - data_donation_cycle       — F9-M (25. 10. 2026): ZVLÁŠTNÍ výslovný souhlas
                                s darováním údajů o cyklu a těhotenství
                                (kategorie ``cycle``). Fail-closed brána
                                ``services/donation/souhlas.ma_souhlas_cyklu``.
🔴🔴 ``report_sharing`` TU ⛔ UŽ NENÍ — a to je ROZHODNUTÍ, ⛔ ne opomenutí
════════════════════════════════════════════════════════════════════════════

Účel ``report_sharing`` tu žil od 14. 9. 2026 (AUD-07 část 2) do 18. 9. 2026.
⛔ Nezmizel proto, že by přestalo platit, co ho vyrobilo — to platí pořád:

⭐⭐ PRAVIDLO (⭐ NEZRUŠENÉ): *Souhlas se zpracováním ⛔ NENÍ souhlas se
sdílením.* Text souhlasu ``care_analytics`` sliboval *„Data zůstávají na
serveru GlucoBite a nesdílíme je s třetími stranami."* ⛔ Jenže
``/report/{token}`` je **veřejná cesta ven bez přihlášení** — přesně proto
existuje, aby si lékař report otevřel. ⇒ Kdo chce statistiky v appce, tím
⛔ neřekl, že smí vzniknout odkaz, který data ukáže komukoli, kdo ho dostane.

⭐ ZMĚNIL SE ⛔ JEN PRÁVNÍ NÁSTROJ, ⛔ ne to, co se hlídá.

Majitel 18. 9. 2026 rozhodl (``docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md``,
otázka 5): vydání odkazu se potvrzuje **pokaždé znovu**, ⛔ ne jednou trvalým
přepínačem v Nastavení. ⇒ A to ⛔ **není souhlas** ve smyslu GDPR čl. 6/7 —
je to **potvrzení jednorázového úkonu**, jako když člověk odesílá přílohu
e-mailem. Souhlas je stav, který trvá a dá se odvolat; tohle trvá ⛔ jen
tu jednu zprávu a „odvolává" se tím, že ten odkaz zneplatníte.

🪤 PAST, KTERÉ SE TÍM PŘEDCHÁZÍ: účel ve výčtu **bez textu** znamenal, že
šlo do DB uložit *„uživatel souhlasil"* s něčím, co ⛔ nikdy neviděl (nález
17. 9., ``test_e_every_purpose_has_a_text``). ⇒ Držet tu účel a čekat na
právní znění, které ⛔ podle rozhodnutí ⛔ **nikdy nevznikne**, by byl
⭐ trvale červený test bez adresáta.

⚠️ CO SE TÍM ⛔ NEUVOLNILO — vydání odkazu je pořád za branou:
``POST /export/generate`` vyžaduje ``sharing_acknowledged`` v těle a stopu
zapisuje na token (``report_tokens.sharing_acknowledged_at``, migrace 0084).
Pojistka: ``tests/test_sdileni_ven_je_za_potvrzenim_2026_09_18.py``.

⚠️ Brána je ZÁMĚRNĚ jen na **VYDÁNÍ**, ⛔ **ne na prohlížení** — jinak by
přestal fungovat odkaz, který už lékař má v ruce. Rozdané odkazy se ruší
jmenovitě přes ``POST /export/tokens/{id}/revoke``.

⛔ HODNOTU ``"report_sharing"`` ⛔ NEPOUŽÍVAT ZNOVU pro jiný význam. V DB
mohou být historické řádky (k 18. 9. 2026 jich bylo v produkci **0** —
ověřeno SELECTem) a ``revoke()`` na ně ⛔ záměrně nemá zámek.

``crash_reports`` vs ``analytics_diagnostics`` — ZÁMĚRNĚ dva účely:
první je jednorázová akce uživatele („pošli vývojáři, co se stalo"), druhý je
trvale běžící sběr na pozadí. Sloučit je do jednoho by znamenalo, že kdo chce
jednou nahlásit pád, zapne tím i nepřetržitou telemetrii — a naopak.
"""
from enum import Enum


class ConsentPurpose(str, Enum):
    """Povolené účely souhlasu. `str` mixin → člen je zároveň svoje string hodnota
    (Pydantic validace v routeru, přímé srovnání s DB stringem)."""

    CARE_ANALYTICS = "care_analytics"
    MODEL_TRAINING = "model_training"
    LABS_DOCS_PROCESSING = "labs_docs_processing"
    THIRD_PARTY_INTEGRATIONS = "third_party_integrations"
    CRASH_REPORTS = "crash_reports"
    # POZOR: hodnota je KONTRAKT s ``utils/diagnostics_consent`` a s mobilem
    # (``ErrorTelemetry.consentPurpose``). Přejmenování = sběr diagnostiky se
    # musí ZASTAVIT (gate je fail-closed), ne tiše přepnout na jiný účel.
    ANALYTICS_DIAGNOSTICS = "analytics_diagnostics"
    # ⭐ F9 (23. 10. 2026, K7): nový účel JEN se současně napsaným textem
    # (``consent_texts.json`` → ``locales.cs.data_donation``) — podmínka níž
    # splněna. Hodnota je KONTRAKT s mobilem (průvodce darováním).
    DATA_DONATION = "data_donation"
    # ⭐ F9-M (25. 10. 2026): zvláštní souhlas „cyklus“ — se současně napsaným
    # textem (``locales.cs.data_donation_cycle``). Hodnota = kontrakt s mobilem
    # (``kDonationCycleConsentPurpose``).
    DATA_DONATION_CYCLE = "data_donation_cycle"
    # 🔴 18. 9. 2026: ⛔ ŽÁDNÝ DALŠÍ ČLEN. `REPORT_SHARING` tu byl 14.–18. 9.
    # a byl odebrán ROZHODNUTÍM (viz docstring nahoře) — sdílení ven je teď
    # POTVRZENÍ ÚKONU v `POST /export/generate`, ⛔ ne trvalý souhlas.
    # ⛔ Nový člen sem smí přibýt JEN se současně napsaným textem v
    # `consent_texts.json` — jinak vznikne souhlas, který nikdo neviděl.


# Kanonická n-tice string hodnot (pořadí = pořadí v GET /consents).
CONSENT_PURPOSES: tuple[str, ...] = tuple(p.value for p in ConsentPurpose)

# Rychlá množina pro validaci.
CONSENT_PURPOSE_SET: frozenset[str] = frozenset(CONSENT_PURPOSES)


def is_valid_purpose(purpose: str) -> bool:
    """True, pokud `purpose` patří mezi povolené účely (ConsentPurpose)."""
    return purpose in CONSENT_PURPOSE_SET
