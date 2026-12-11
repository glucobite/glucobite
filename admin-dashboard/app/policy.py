"""Jediný zdroj pravdy pro vizuální i aktivní alerting dashboardu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Container, Iterable


# ⚠️ `critical` je tu od 2026-08-31 kvůli per-pacientskému dohledu: odznak
# „⛔ Alarmy NEFUNGUJÍ" nese třídu `state-critical` a `dashboard.js` čte stav
# platformy PRÁVĚ z těchhle tříd. Než tu `critical` bylo, mapovala se ta
# třída v šabloně natvrdo na `state-unknown` — pacient s prokazatelně
# nefunkčními alarmy tedy platformu zbarvil jen žlutě, stejně jako obyčejné
# „nevíme". Nejhorší možný nález nesmí mít slabší barvu než nejistota.
# ⭐ R3-5 (3. 11. 2026, DK11): `misconfigured` = Model A shadow ZAPNUTÝ bez
# `MODEL_SHADOW_USER_ID` ⇒ nic neběží (dřív backend hlásil `dormant` = „spí").
CRITICAL_STATES = frozenset({"error", "down", "failed", "conflict", "rolled_back", "critical",
                             "misconfigured"})
# ⛔ `not_started` tu ZÁMĚRNĚ NENÍ. „Ještě nezačal" je u čerstvě pozvaného
# účastníka OČEKÁVANÝ stav, ne porucha — kdyby zbarvoval platformu, svítilo by
# to od prvního dne studie a do třetího dne by se to naučilo ignorovat. Vidět
# je pořád (vlastní odznak + počet v přehledu), jen to nekřičí na celou
# platformu. Servisní účty se navíc do seznamu vůbec nedostanou — filtruje je
# backend (`patient_ops_service.split_service_accounts`).
WARNING_STATES = frozenset({"stale", "degraded", "unknown", "not_instrumented"})
PAIRED_WINDOW_CRITICAL_MAX = 0
SHADOW_STALL_CYCLES = 2

# ── Shadow párování: prahy poměru (2026-08-26) ──────────────────────────────
# Detektor „shadow přestal párovat" byl derivace kumulativního 7denního čítače
# vzorkovaná po 5 minutách → blikal i ve zdravém stavu (backendový shadow tik
# a alertovací cyklus jsou dva nezávislé pětiminutové schedulery, stačí jitter).
# 25. 8. 2026 kvůli tomu přišlo šest zpráv „přestal / zase páruje" za odpoledne.
# Poplach, kterému se přestane věřit, je horší než žádný.
#
# Nově se měří STAV: podíl spárovaných z pokusů, které už měly mít label.
#
# ⚠️ HYSTEREZE je tu schválně: rozsvítí se pod MIN, zhasne až nad CLEAR. Jediný
# práh by u hodnoty kmitající kolem něj vyrobil přesně to blikání, které se
# tímhle odstraňuje.
#
# Kalibrace podle reálných dat z 24.–25. 8.: se dvěma CGM zdroji odpadne kolem
# 20 % pokusů na `concurrent_sensor_conflict` (kontrakt abstainuje, když se
# senzory liší o víc než 1,0 mmol/L), takže zdravý provoz je ~70–80 %, ne 100 %.
# Práh 0,35 tedy NEcinkne na běžný rozptyl dvou senzorů, ale zachytí skutečný
# výpadek — ten naměřený byl 0,00 nepřetržitě 23 hodin.
SHADOW_PAIRED_RATIO_MIN = 0.35  # pod tímhle = porucha
SHADOW_PAIRED_RATIO_CLEAR = 0.55  # nad tímhle = zase zdravé
# Pod tímhle počtem způsobilých pokusů se NEROZHODUJE (čerstvá instalace,
# restart) — poměr z hrstky řádků skáče a budil by bez důvodu.
SHADOW_MIN_ELIGIBLE = 30
AUTO_REFRESH_MS = 60_000

# ── AUD8-M6-001: mrtvá cesta u DB/migračních alertů ──────────────────────────
# Alerting vyhodnocoval `database` a `migrations` jako `state in CRITICAL_STATES`.
# Jenže backend pro ně takové stavy VŮBEC NEEMITUJE:
#   * database   → jen `ok` / `unknown`
#   * migrations → jen `ok` / `degraded` / `unknown`
# Výsledek: výpadek DB na úrovni dotazu (HTTP 200 + state `unknown`) ani rozjetá
# migrace (`degraded`) se NIKDY neposlaly — definice v ALERTS existovaly, ale
# nešlo je vyvolat žádnou reálnou odpovědí backendu.
#
# Oprava = obrátit polaritu na POZITIVNÍ DETEKCI (pravidlo projektu, viz
# docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md): pojistka hlídá STAV
# („funguje to?"), ne výčet příznaků selhání. Zdravé je jen to, co se
# prokazatelně ohlásilo jako zdravé; všechno ostatní (včetně „nevím") je
# porucha. Nový stav v backendu tak nemůže znovu propadnout do ticha.
HEALTHY_STATES = frozenset({"ok", "active", "running", "clear"})

# Komponenty vyhodnocované pozitivně (viz výše). Zbytek (`model_a_*`,
# `shadow_pairing`, `ingest_pipeline`) má vlastní logiku a nechává se beze změny.
POSITIVE_HEALTH_COMPONENTS = frozenset({"database", "migrations", "scheduler", "storage"})


# ── TOK DAT ZE ZDROJŮ: kdy je ticho ještě normální a kdy už porucha (2026-09-07)
#
# ⛔⛔ NÁLEZ: poplach `ingest_pipeline` střílel JEN na `unknown` a četl JEN
# k-anonymizovanou kartu `/system/ingest-health`. Při méně než pěti připojených
# účtech byl tam každý zdroj `suppressed` ⇒ poplach ⛔ NEMOHL vzniknout NIKDY.
# Tři dny bez Oury (1.–4. 9. 2026) tedy neměly kudy vyjít ven.
#
# ⭐ Oprava čte i sondu bez k-anonymity (`/system` → `data.ingest`), která
# tehdy měla pravdu, a reaguje i na `stale`.
#
# ⭐⭐ 2026-09-18 — DRUHÁ POLOVINA TÉŽE OPRAVY: majitel rozhodl práh k≥5 SUNDAT
# (backend `admin_dashboard_service.K_THRESHOLD`) ⇒ ta karta už neschovává
# a poplach z ní vzniknout MŮŽE. ⛔ Právě proto jí `evaluate_sources` předává
# TYTÉŽ brzdy (`watched=` níž) — jinak by ožila rovnou jako smršť na Libre,
# které majitel od 7/2026 nepoužívá. ⇒ ⛔ Jedno pravidlo pro obě cesty.
#
# ⚠️ ZAHLCENÍ je tu hlavní riziko (poplach, který chodí pořád, se přestane
# číst — tvrdé poučení projektu ze shadow párování 25. 8.). Proto:
#   * `degraded` (= „aging", data stárnou) ⛔ NEALARMUJE — to je ranní pohled,
#     ne noční buzení. Ven jde až `stale` (Oura/HC > 72 h, CGM > 30 min,
#     Garmin > 180 min) a `unknown` (sonda spadla).
#   * `not_instrumented` (zdroj sem nikdy nic nedodal) ⛔ NEALARMUJE NIKDY.
#   * ⭐ ALARMUJÍ SE JEN „OČEKÁVANÉ" ZDROJE — tedy ty, ze kterých v poslední
#     době opravdu něco přiteklo. Majitel je od 7/2026 na Dexcomu, takže Libre
#     je měsíce zastaralé; bez tohohle filtru by poplach zvonil nepřetržitě
#     a naučil by se ignorovat (a s ním i ten o Ouře).
#
# ⭐ 2026-09-07 (týž den odpoledne) PŘIBYLA PÁTÁ BRZDA, ⭐ a je ze všech
# nejdůležitější: **CGM se hlídá JAKO SKUPINA** (`CGM_INGEST_SOURCES`,
# `classify_ingest` níž). Ta „očekávanost" výš totiž sama nestačila — Libre
# přestalo téct teprve před 10,6 dne, takže do okna 30 dní pohodlně spadlo
# a ráno kvůli němu zvonil poplach, přestože Dexcom tekl 2 minuty zpátky.
INGEST_EXPECTED_WITHIN_DAYS = 30.0
INGEST_EXPECTED_WITHIN_SECONDS = INGEST_EXPECTED_WITHIN_DAYS * 86_400.0

#: Stavy sondy toku dat, které jdou ven jako poplach.
INGEST_FLOW_ALERT_STATES = frozenset({"stale", "unknown"})

# ── ⚪ ČTVRTÝ STAV ŘÁDKU ZDROJE: `not_configured` = „NIKDO HO NEMÁ" (2026-09-09)
#
# ⭐ PROČ ČTVRTÝ STAV, A NE „ŘÁDEK PROSTĚ NEZOBRAZIT":
#   * Tabulka „🚰 Tok dat ze zdrojů" je REGISTR — vždy stejných pět řádků.
#     Kdyby řádek zmizel, nešlo by rozeznat „nikdo Ouru nemá" od „sonda Oury
#     se rozbila / backend ji přestal posílat". ⛔ Tichá nepřítomnost je přesně
#     ta vada, kterou tenhle projekt celý týden opravuje (pozitivní detekce).
#   * ⛔ Ale NENÍ to `❔ unknown` ani `⏳ stale`: trvalé ❔ nad něčím, co je
#     v pořádku, je trénink ignorovat ❔. Řádek se kreslí ŠEDĚ, ⛔ BEZ ODZNAKU
#     (jako `not_instrumented`) ⇒ `dashboard.js` ho nevidí ⇒ ⛔ nebarví platformu.
#   * ⛔ Nikdy nejde ven: není v `INGEST_FLOW_ALERT_STATES`, není ve
#     `WARNING_STATES` ani `CRITICAL_STATES` — test to hlídá.
#
# ⚠️ Rozdíl proti `not_instrumented` („nikdy sem nic nedodal"): zdroj může mít
# v DB roky starých dat (test, bývalý účet, odpojený prsten — odpojení data
# NEMAŽE) a přesto ho dnes nikdo nemá. Backend to pozná z tokenů
# (`wearable_source_registry`), ⛔ ne z `max(timestamp)`.
#
# ⚠️ Na KARTĚ PACIENTA (`patients.html`) se naopak řádek „⌚ Garmin widget"
# u člověka bez hodinek ⛔ NEKRESLÍ VŮBEC: tam nejde o registr, ale o inventář
# jednoho člověka, a „nemá hodinky" ⛔ není věc, kterou by měl někdo řešit.
INGEST_NOT_CONFIGURED = "not_configured"

#: Kolik zdrojů se ve zprávě vyjmenuje, než se zbytek shrne jako „+N dalších".
INGEST_SOURCES_IN_MESSAGE = 3

#: Strojový klíč zdroje → česky (jeden zdroj pravdy pro zprávu i obrazovku).
INGEST_SOURCE_LABELS = {
    "dexcom": "Dexcom",
    "libre": "Libre",
    "syai": "Syai",
    "garmin": "Garmin",
    "oura": "Oura",
    "health_connect": "Health Connect",
}


def ingest_source_text(key: str) -> str:
    return INGEST_SOURCE_LABELS.get(key, key)


def ingest_source_list(keys: Iterable[str]) -> str:
    """Klíče zdrojů → česky, oddělené čárkou (jeden formát pro zprávu i obrazovku)."""
    return ", ".join(ingest_source_text(key) for key in keys)


# ── ⭐⭐ CGM SE HLÍDÁ JAKO SKUPINA, ⛔ NE PO JEDNOM (2026-09-07) ──────────────
#
# ⛔⛔ CO SE STALO: 7. 9. 2026 ráno poslal poplach `ingest_flow` ven
#   „7:35  NEPŘITÉKAJÍ DATA — Libre, Health Connect"
#   „10:36 data pořád nepřitékají (Libre, Health Connect, déle než 3 h)"
# a panel „🚰 Tok dat ze zdrojů" ukazoval:
#   Dexcom před 2 min ✅ · Libre před 255 h ⏳ · Garmin před 2 min ✅ ·
#   Oura před 33,1 h ✅ · Health Connect před 149,8 h ⏳
# ⇒ ⭐ Poplach NELHAL. ⛔ Ale byl k ničemu: majitel je od 7/2026 na Dexcomu
#   a Libre ⛔ nepoužívá ⇒ zvonilo by to napořád.
# ⚠️ 📌 A projekt má tvrdé poučení (shadow párování 25. 8.): **poplach, který
#   chodí pořád, se přestane číst — a s ním i ten, na kterém záleží.**
#
# ⭐ SPRÁVNÁ OTÁZKA NENÍ „teče Libre?", ale ⭐⭐ „VÍM, KOLIK MÁM CUKRU?".
# Proto dvě úrovně, ⛔ ne jedna:
#
#   🔴 POPLACH ven (HA + healthchecks) … ⛔ ŽÁDNÝ CGM zdroj nemá čerstvá data
#   ⚠️ TICHÁ POZNÁMKA jen na obrazovce … jeden ze dvou mlčí ⇒ ⭐ pacient je
#                                        v bezpečí, ⛔ ale přišel o zálohu
#
# ⭐ Proč vůbec ta druhá úroveň: kdybychom mlčeli úplně, ztratí se redundance
# a ⛔ nikdo se to nedozví — a to je přesně vada, kterou tenhle projekt celý
# týden opravuje (pravidlo POZITIVNÍ DETEKCE). ⛔ Ale budit kvůli tomu člověka
# v noci je nesmysl, ⭐ **protože glykémie teče.**
#
#: ⭐ Zdroje, kterými teče GLYKÉMIE. ⛔ `garmin`, `oura` ani `health_connect`
#: CGM NEJSOU — každý z nich zůstává sám za sebe (jeden zdroj = jeden verdikt).
#: ⚠️ Backend má vlastní seznam `_CGM_DEXCOM_SOURCES` / `_CGM_LIBRE_SOURCES`
#: (`services/admin_dashboard_service.py`), ⛔ ale ten je o něčem jiném: jsou to
#: hodnoty sloupce `glucose_readings.source` (`dexcom_share`, `libre3`, …),
#: které se do TĚCHHLE dvou klíčů teprve slévají. ⇒ ⛔ Není to duplicita, je to
#: jiná úroveň — a dohled je pozorovatel, takže si seznam klíčů drží sám a
#: nespadne, když backend přidá šestý zdroj.
#: ⭐ SYAI-1 (27. 10. 2026, runbook vlny §3.4): + ``syai`` (Syai Tag přes
#: telefon). Bez něj by pacient jen se Syai byl „nepřitékají data" (falešný
#: poplach) a Syai by se nepočítal do „glykémie teče". Zdroj, který zatím nikdo
#: nemá, posílá backend jako ``not_instrumented`` / ``not_configured`` ⇒
#: skupinu ⛔ nedrží v poruše (viz `classify_ingest`).
CGM_INGEST_SOURCES = frozenset({"dexcom", "libre", "syai"})

# ── 🩺 HEALTH CONNECT: DOČASNĚ VEN Z HLÍDÁNÍ ČERSTVOSTI (2026-09-07) ─────────
#
# ⛔ PROČ: data z HC dnes odesílá **jen ruční stažení jedné obrazovky prstem**
# ⇒ zestárnou VŽDYCKY, ať appka funguje jakkoli. Takový zdroj se na čerstvost
# ⛔ hlídat nedá — poplach by neměřil zdraví systému, ale to, jestli si někdo
# vzpomněl otevřít obrazovku.
#
# ⚠️ ⛔ „Dočasně" bez podmínky je navždy. Proto tady ⛔ NENÍ jen klíč, ale
# i VĚTA, PODLE ČEHO se pozná, že vyřazení skončilo. ⭐ Vrácení do hlídání =
# **smazat jeden řádek v tomhle slovníku** (⛔ nikde jinde se nic měnit nemusí)
# a přidat testu `test_health_connect_je_docasne_mimo_hlidani` opačný protějšek.
#
# ⛔ NA OBRAZOVCE SE NIC NESKRÝVÁ: řádek „🚰 Health Connect — naposledy před
# 149,8 h" je vidět dál i s odznakem. ⭐ Jen ⛔ nealarmuje.
INGEST_FRESHNESS_EXEMPT = {
    "health_connect": (
        "⭐ VRÁTIT DO HLÍDÁNÍ, AŽ bude NASAZENÉ APK, které Health Connect čte "
        "při KAŽDÉM probuzení aplikace do popředí. ⚠️ Kód v `mobile/` je "
        "hotový už od 2026-09-07 (brzda 20 min + doplnění zameškaných dnů) — "
        "⛔ ale čeká na build APK, takže do telefonu se ještě nedostal. "
        "⭐ Pozná se to takhle: v „🚰 Tok dat ze zdrojů“ bude Health Connect "
        "čerstvý i ve dnech, kdy tu obrazovku nikdo ručně neotevřel. "
        "⛔ Do té doby by poplach neměřil zdraví systému, ale to, jestli si "
        "někdo vzpomněl otevřít obrazovku."
    ),
}


@dataclass(frozen=True)
class IngestVerdict:
    """Rozřazení zdrojů, ⭐ které se používá **současně** pro poplach i obrazovku.

    ⛔ Jedna funkce pro obojí je záměr: kdyby to byly dvě cesty, mohl by panel
    tvrdit „glykémie teče" a hlídač zároveň posílat „NEPŘITÉKAJÍ DATA".
    """

    #: 🔴 Zdroje, kvůli kterým poplach JDE VEN.
    alerting: tuple[str, ...]
    #: ⚠️ CGM zdroje, které mlčí, ⭐ ale glykémie teče odjinud ⇒ ⛔ ven se nejde.
    #: Ztracená ZÁLOHA — patří na obrazovku, ⛔ ne do notifikace.
    cgm_backup_lost: tuple[str, ...]
    #: ✅ CGM zdroje, ze kterých data tečou (i „stárnoucí" = pořád tečou).
    cgm_flowing: tuple[str, ...]
    #: 🩺 Zdroje, které mlčí, ale jsou vyňaté (viz ``INGEST_FRESHNESS_EXEMPT``).
    exempt_silent: tuple[str, ...]
    #: ⭐⭐ „Vím, kolik mám cukru?" — ⛔ ``None`` = žádný CGM zdroj sem zatím nic
    #: nedodal, takže o glykémii ⛔ netvrdíme vůbec nic (⛔ ne „ne").
    glucose_flowing: bool | None
    #: ⚪ Zdroje, které NIKDO nemá (``INGEST_NOT_CONFIGURED``). ⛔ Nikdy ven,
    #: ⛔ nikdy odznak — jen aby obrazovka uměla říct PROČ řádek mlčí.
    not_configured: tuple[str, ...] = ()


def classify_ingest(
    states: Iterable[tuple[object, object]],
    *,
    watched: Container[str] | None = None,
) -> IngestVerdict:
    """Rozřaď zdroje na „poplach ven" / „tichá poznámka" / „vyňato".

    :param states: dvojice ``(klíč zdroje, stav)``. Klíč smí být i ``None``
        (k-anonymizovaná karta ho u části řádků neposílá) — takový řádek se
        ⛔ nikdy nepovažuje za CGM, takže se chová jako dřív, tedy sám za sebe.
    :param watched: zdroje, u kterých ⭐ MÁME DŮVOD ČEKAT DATA (západka
        ``HAAlertWatcher._ingest_expected``). ``None`` = neomezovat; tak to
        používá OBRAZOVKA, která má ukazovat pravdu o všem.

    ⚠️ ``degraded`` (data stárnou) tu ⛔ není porucha — ⭐ ani pro skupinový
    verdikt: glykémie stará 20 minut pořád **teče**, jen ne ideálně. Ven jde
    až ``stale``/``unknown`` (viz ``INGEST_FLOW_ALERT_STATES``).
    """
    rows = [
        (key if isinstance(key, str) and key else "",
         state if isinstance(state, str) else None)
        for key, state in states
    ]

    # 1) ⭐ Nejdřív skupinový fakt: teče glykémie aspoň JEDNÍM CGM zdrojem?
    #    ⛔ Počítá se přes VŠECHNY CGM řádky, ⛔ ne jen přes „očekávané" —
    #    zdroj, ze kterého data právě tečou, je očekávaný z definice.
    flowing: list[str] = []
    cgm_known = False
    for key, state in rows:
        if key not in CGM_INGEST_SOURCES:
            continue
        if state is None or state == "not_instrumented" or state == INGEST_NOT_CONFIGURED:
            # ⛔ „Nikdy sem nic nedodal" ani ⚪ „nikdo nemá" NENÍ výpadek — druhý
            # (nepoužívaný) CGM by jinak držel skupinu trvale v červené.
            # (Backend dnes CGM `not_configured` neposílá; kdyby začal, chová
            # se to stejně jako `not_instrumented` — ⛔ ne jako porucha.)
            continue
        cgm_known = True
        if state not in INGEST_FLOW_ALERT_STATES:
            flowing.append(key)
    glucose_flowing = bool(flowing) if cgm_known else None

    # 2) ⭐ Až teď jednotlivé zdroje — s vědomím toho skupinového faktu.
    alerting: list[str] = []
    backup_lost: list[str] = []
    exempt_silent: list[str] = []
    not_configured: list[str] = []
    for key, state in rows:
        if state == INGEST_NOT_CONFIGURED:
            # ⚪ Nikdo ho nemá ⇒ ⭐ mlčet. ⛔ Není to poplach, není to ani
            # „tichá poznámka" — jen důvod pro obrazovku, proč řádek nesvítí.
            not_configured.append(key)
            continue
        if state not in INGEST_FLOW_ALERT_STATES:
            continue
        if watched is not None and key not in watched:
            continue
        if key in INGEST_FRESHNESS_EXEMPT:
            exempt_silent.append(key)
            continue
        if key in CGM_INGEST_SOURCES and glucose_flowing:
            # ⭐ Druhý CGM mlčí, ⛔ ale cukr známe ⇒ ⚠️ tichá poznámka.
            backup_lost.append(key)
            continue
        alerting.append(key)

    return IngestVerdict(
        alerting=tuple(alerting),
        cgm_backup_lost=tuple(backup_lost),
        cgm_flowing=tuple(flowing),
        exempt_silent=tuple(exempt_silent),
        glucose_flowing=glucose_flowing,
        not_configured=tuple(not_configured),
    )


def ingest_group_summary(flow: object) -> dict[str, object]:
    """⭐ Skupinový verdikt pro obrazovku „🚰 Tok dat ze zdrojů".

    ⭐ Aby se z panelu dalo přečíst *„glykémie teče (Dexcom), ⚠️ záloha Libre
    mlčí"*, ⛔ ne jen pět nezávislých řádků.

    ⛔ ŽÁDNÁ PACIENTSKÁ DATA: pracuje se výhradně s klíči zdrojů a jejich stavy
    — ⛔ žádné jméno, pseudonym ani naměřená hodnota (stejně jako celý panel).

    ⛔ VRACÍ SE `state: None` SCHVÁLNĚ: `dashboard.js` počítá stav celé platformy
    z odznaků `status-badge` a jednotlivé řádky zdrojů svůj odznak už mají.
    ⇒ Kdyby ho měl i souhrn, byla by JEDNA porucha započítaná DVAKRÁT — a ⚠️
    „tichá poznámka" (jeden ze dvou CGM mlčí) by navíc barvila platformu,
    přestože se o ní ⛔ schválně nebudí.
    """
    rows = flow if isinstance(flow, list) else []
    verdict = classify_ingest(
        (item.get("key"), item.get("state"))
        for item in rows
        if isinstance(item, dict)
    )
    lost = ingest_source_list(verdict.cgm_backup_lost)
    tece = ingest_source_list(verdict.cgm_flowing)

    if verdict.glucose_flowing is None:
        text = "➖ Žádný CGM zdroj sem zatím nic nedodal — o glykémii tenhle panel nic netvrdí"
    elif not verdict.glucose_flowing:
        text = "⛔ NEVÍME, KOLIK JE CUKRU — žádný CGM zdroj nemá čerstvá data (poplach JDE ven)"
    elif lost:
        text = f"✅ Glykémie teče ({tece}) · ⚠️ ZÁLOHA MLČÍ: {lost} — poplach ⛔ NEJDE ven"
    else:
        text = f"✅ Glykémie teče ({tece})"

    return {
        "text": text,
        "state": None,
        "glucose_flowing": verdict.glucose_flowing,
        "backup_lost": verdict.cgm_backup_lost,
        "backup_lost_label": lost,
        "flowing_label": tece,
        "exempt": [
            {"key": key, "label": ingest_source_text(key),
             "reason": INGEST_FRESHNESS_EXEMPT[key]}
            for key in verdict.exempt_silent
        ],
        # ⚪ Zdroje, které nikdo z aktivních účtů nemá — pro obrazovku, ⛔ ne
        # pro poplach (viz `INGEST_NOT_CONFIGURED`).
        "not_configured": list(verdict.not_configured),
        "not_configured_label": ingest_source_list(verdict.not_configured),
    }


# ── STÁŘÍ ZÁLOH: kdy je ticho ještě normální a kdy už porucha (2026-09-02) ──
#
# Obě čísla jsou prahy pro `app/backup_status.py` (čte status soubory, které
# skripty píšou AŽ PO prokázaném úspěchu). ⭐ Prahy jsou tady, a ne v tom
# modulu, protože `policy.py` je v tomhle dohledu jediný zdroj pravdy pro
# všechno, co rozhoduje o poplachu.
#
# ⭐ HLAVNÍ ZÁLOHA — 36 h. Převzato beze změny z `backend/main.py` (`/api/
# health/ops`), aby se práh změnou cesty čtení NEPOSUNUL. Cron jede 3:00,
# takže 36 h = jeden cyklus (24 h) + 12 h rezerva. ⛔ Netoleruje ani jedno
# vynechání — a to je správně: hlavní záloha je JEDINÁ kopie dat a každá
# vynechaná noc je skutečná díra v ochraně.
BACKUP_STALE_AFTER_HOURS = 36.0
#
# ⭐ KOPIE NA NAS — 52 h. Cron jede 4:20, takže:
#   * ~24 h  = normální rozestup dvou běhů
#   * ~48 h  = nejvyšší stáří, jakého se dosáhne po JEDNOM vynechání
#              (poslední úspěch v pondělí 4:20, úterý spadlo, ve středu 4:20
#              se to spraví → těsně před tím během je stáří 48 h)
#   * +4 h   = rezerva na protažený běh, restart stroje a posun hodin
# ⇒ 52 h ZÁMĚRNĚ **přežije jedno vynechání** a rozsvítí se až při druhém
#   (kolem 52. hodiny, tj. druhý den dopoledne) — ⛔ tedy dávno před třemi dny
#   ticha, které už katastrofa je.
#
# ⚠️ Proč smí být kopie shovívavější než hlavní záloha: je to DRUHÁ kopie.
# Jedna vynechaná noc znamená, že na NASu je včerejší kopie a na NUC je dnešní
# záloha — pořád dvě. Vynechaná HLAVNÍ záloha znamená, že za ten den není nic.
# ⛔ Nepřehazovat prahy „pro konzistenci"; ta asymetrie je ten smysl.
NAS_COPY_STALE_AFTER_HOURS = 52.0
#
# ⭐⭐ 2026-09-10 — KDE LEŽÍ PRAVDA O KOPII NA NAS.
#
# ⛔ Potvrzenka (`nas_copy_status.json`) je jen **ZÁZNAM O PRÁCI**, ⛔ ne práce
# sama. `scripts/backup-to-nas.sh` je při jejím zápisu **fail-OPEN**: když do
# souboru nemůže zapsat, ⭐ zkopíruje dál a jen si postěžuje do logu.
# ⇒ ⛔ „Potvrzenka je stará" ⛔ NENÍ důkaz, že kopie neproběhla — je to důkaz,
#    že o ní ❔ NEVÍME. Jediné místo, kde je vidět, co se tu noc opravdu stalo,
#    je tenhle log.
#
# 🪤 Doloženo 10. 9. 2026: `chown -R 100:101 data` v deploy skriptu přepsal
# potvrzence vlastníka, skript (běží jako provozní uživatel) ji od 9. 9. nemohl přepsat —
# a dohled poslal 2× „KOPIE ZÁLOH NA NAS NEPROBĚHLA" nad kopiemi, které
# proběhly KAŽDOU NOC (7.–10. 9., všechny tři soubory „zkopírován a ověřen").
# ⭐ Majitel pak hledal poruchu, která byla vyvrácená na prvním řádku logu.
# ⇒ ⭐ Proto ta cesta patří DO TEXTU POPLACHU, ⛔ ne jen do runbooku.
#
# ⚠️ Drží se tady, a ⛔ ne v `alerting.py` ani v šabloně, ⭐ aby karta na
# `/system` i notifikace v telefonu posílaly člověka na TOTÉŽ místo.
NAS_COPY_LOG_PATH = "/var/log/glucobite-nas-copy.log"
#
# ⭐⭐ 2026-09-10 (⭐ TÁŽ ÚVAHA, ⭐ ZBYLÉ DVĚ POTVRZENKY).
#
# ⛔ Past z 10. 9. ⛔ NENÍ vlastnost kopie na NAS — je to vlastnost **všech tří
# záložních skriptů**. Všechny tři zapisují potvrzenku týmž vzorem:
#
#     if [ -w "$STATUS_FILE" ]; then …zapiš… ; else log "status přeskočen"; fi
#
#   `scripts/backup.sh:143`            → `backup_status.json`
#   `scripts/backup-to-nas.sh`         → `nas_copy_status.json`   (10. 9. shořelo)
#   `scripts/server/backup-server.sh:913` → `server_backup_status.json`
#
# ⇒ ⭐ **Fail-open je u všech tří**: záloha proběhne, potvrzenka se nepřepíše,
#   dohled o tom neví. ⛔ Rozdíl je jen v tom, že u kopie na NAS to už jednou
#   vybouchlo — ⛔ ne v tom, že by ty dvě byly imunní.
#
# ⭐ Proto i ony musí umět poslat člověka do SVÉHO logu, ⛔ ne do runbooku.
# ⚠️ Cesty jsou z hlaviček skriptů (`LOG=` na `scripts/backup.sh:17`
# a `scripts/server/backup-server.sh:158`), ⛔ ne odhad.
BACKUP_LOG_PATH = "/var/log/glucobite-backup.log"
SERVER_BACKUP_LOG_PATH = "/var/log/backup-server.log"
#
# ⭐ ZÁLOHA CELÉHO SERVERU — 52 h. (`scripts/server/backup-server.sh`, cron 4:45.)
#
# Stejné počty jako u kopie na NAS: cyklus 24 h + jedno tolerované vynechání
# (48 h) + 4 h rezerva na protažený běh (archiv se šifruje a celý se ověřuje
# rozšifrováním, což ⭐ ZÁMĚRNĚ trvá) a na posun hodin.
#
# ⚠️ Proč NE 36 h jako u hlavní zálohy, když je to taky „jediná kopie"?
# Protože je to jediná kopie **konfigurace stroje**, ⛔ ne dat pacienta.
# Konfigurace se mění řádově jednou za týden, takže vynechaná noc znamená, že
# na NASu leží včerejší archiv s prakticky týmž obsahem — ⛔ žádná díra
# v ochraně dat. Dvě vynechání po sobě už ale znamenají, že se rozbil
# MECHANISMUS, a to se ozvat musí.
#
# ⛔⛔ A hlavně kontext, kvůli kterému tenhle práh vůbec vznikl: předchůdce
# (`/opt/scripts/backup_all.sh`) padal na `tar` **každou noc měsíce** a jediný
# hlásič (mail) byl rozbitý taky. Cokoli, co promluví do 52 h, je proti tomuhle
# stavu nesrovnatelné zlepšení; ⛔ ladit to na hodinu níž je zbytečná přesnost.
SERVER_BACKUP_STALE_AFTER_HOURS = 52.0

# ── ⚖️ Q24 A+B (V5-D, SECOPS17, 26. 9. 2026) — KDY „SELHALO" DO TELEFONU ────
# 🗣️ Majitel: *„kombinace A + B"* ⇒
#   A) na OBRAZOVCE „poslední pokus SELHAL" ⭐ HNED (deník `*_failures.json`
#      má selhání NOVĚJŠÍ než poslední potvrzenka) — ⛔ ne ✅ ani ❔;
#   B) do TELEFONU až po ⭐ 2 selháních ZA SEBOU, nebo když je poslední DOBRÁ
#      kopie starší než 52 h (to je zároveň práh zestárnutí potvrzenky výš —
#      tam poplach chodil i dřív a ⛔ dál chodí).
# ⭐ Proč ne hned: jedno noční selhání (NAS se restartoval) se typicky samo
#   spraví další noc; buzení kvůli němu by naučilo poplachy ignorovat.
# ⛔ Platí jen pro zálohy s deníkem (kopie na NAS, záloha serveru).
BACKUP_FAIL_PHONE_AFTER_CONSECUTIVE = 2
BACKUP_FAIL_PHONE_AFTER_HOURS = 52.0

#: 🔐 Jak stará smí být potvrzenka o certifikátu, než ji přestaneme brát vážně.
#: ⭐ Cron běží 1× denně (5:35) ⇒ 48 h = jedno tolerované vynechání.
#: ⚠️ Stará potvrzenka ⛔ NEZNAMENÁ „certifikát propadl" — znamená „přestali
#: jsme se dívat". Proto je to `unknown`, ⛔ ne poplach.
CERT_STATUS_STALE_AFTER_HOURS = 48.0

#: 🔐 Kolik dní před expirací se má křičet.
#:
#: ⭐ PROČ 21, A NE 14 NEBO 7
#: Certbot obnovuje při **30** zbývajících dnech. ⇒ Když je zbývajících dnů
#: méně než 21, znamená to, že obnova měla proběhnout už před ~9 dny a ⛔ NEBĚŽELA.
#: Práh se tedy neptá „blíží se konec?", ale ⭐ **„selhala automatika?"** —
#: a na to zbývají tři týdny na reakci.
#: ⛔ Nižší práh (7, 14) by hlásil až ve chvíli, kdy už je to spěch.
#: ⛔ Vyšší (25) by střílel při každé normální obnově.
CERT_EXPIRY_WARN_DAYS = 21

#: 🔐 Vydavatel, který jediný Garminu stačí.
#: 🪤 Sám počet dní NESTAČÍ: kdyby nginx spadl na self-signed certifikát
#: (10 let platnosti), `days_left` by vypadalo **výborně** — ⛔ a hodinky by
#: přesto přestaly komunikovat, protože Garmin Connect Mobile vyžaduje
#: veřejnou CA. ⇒ Kontroluje se i to, kdo certifikát vydal.
CERT_EXPECTED_ISSUER_CONTAINS = "Let's Encrypt"

#: 🧹 Jak stará smí být potvrzenka o ÚKLIDU dat (`scripts/cleanup.sh`).
#:
#: ⭐⭐ POZOR — TAHLE ÚLOHA BĚŽÍ TÝDNĚ, ⛔ NE DENNĚ.
#: Cron je `0 4 * * 0` (neděle 4:00) ⇒ mezi dvěma běhy je **168 h**.
#: ⛔ Kdyby se sem dosadil práh jako u záloh (36–52 h), karta by svítila
#: oranžově **šest dní v týdnu** — a trvale oranžový dohled je ⛔ slepý dohled:
#: naučí člověka barvu přehlížet přesně v tu chvíli, kdy začne něco znamenat.
#:
#: ⭐ PROČ 180, A NE 168
#: 168 h je přesný interval ⇒ jakékoli zpoždění (protažený běh, restart NUC,
#: posun hodin) by střílelo plané poplachy. 180 h = 168 + **12 h odklad**:
#: nedělní běh, který se nekonal, se ohlásí ještě **tutéž neděli večer**.
#: ⛔ Vyšší práh (200+) by odsunul zjištění na pondělí a přidal celý další den
#: k době, po kterou by data pacienta ležela nad slíbenou lhůtou.
#:
#: ⚠️ A ⛔ NIKDY z toho nesmí být tvrzení „úklid NEPROBĚHL". `cleanup.sh:70-83`
#: zapisuje potvrzenku **fail-open** (když soubor nejde zapsat, jen si to
#: poznamená do logu a běží dál) ⇒ chybějící potvrzenka pokrývá i stav
#: „uklidilo se a jen o tom nevíme". ⭐ Smí se říct nejvýš ❔ „NEVÍME".
#: 📌 Táž úvaha jako `PROVEN_FAILURE_REASONS` v `alerting.py`.
CLEANUP_STALE_AFTER_HOURS = 180.0

#: 🧹 Log úklidu — patří do textu poplachu, ⛔ ne do runbooku.
#: ⭐ Potvrzenka je jen ZÁZNAM o práci; ⛔ jediné místo, kde je vidět, co se
#: opravdu stalo (kolik řádků padlo, na čem to případně spadlo), je log.
#: ⚠️ 10. 9. 2026 majitel hledal poruchu, která byla vyvrácená na prvním řádku
#: logu — proto cesta cestuje se zprávou.
CLEANUP_LOG_PATH = "/var/log/glucobite-cleanup.log"

#: 🔬 2026-09-23 — NOČNÍ BĚH CELÉ BACKENDOVÉ SADY (`scripts/nightly-full-gate.sh`,
#: cron **3:30**, potvrzenka `data/test_gate_status.json`).
#: ⭐⭐ PROČ: sada byla 19.–21. 9. 2026 ČERVENÁ a nikdo o tom nevěděl — běžela
#: jen při nasazení. *Červená sada, o které nikdo neví, je horší než žádná.*
#: Práh **26 h** = jeden denní cyklus + 2 h rezerva na protažený běh (sada
#: trvá 10–20 min). ⛔ Potvrzenka starší než práh = ❔ „nevíme", ⛔ ne zelená:
#: včerejší zelená ⛔ nic neříká o dnešním kódu ani o dnešním datu (rollupy
#: „zamrzlé dnes" 19. 9. padly právě na čase, ⛔ ne na změně kódu).
TEST_GATE_STALE_AFTER_HOURS = 26.0

#: 🪤 DOLNÍ MEZ POČTU PROŠLÝCH TESTŮ. 22. 9. 2026 brána hlásila „✅ sesbíráno
#: 0 testů, 0 chyb sběru" a dávala tomu zelenou — týž výstup by přišel, kdyby se
#: sada vůbec nesesbírala. ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je
#: NEZNALOST.* ⇒ `zelena: true` s `proslo < 100` je ❔ „nevíme", ⛔ ne ✅.
#: Práh je záměrně nízký (sada má ~3 000 testů): chytá kolaps na nulu/hrstku,
#: ⛔ ne přirůstání sady. Stejná hodnota jako v `docker/run-full-gate.sh`.
TEST_GATE_MIN_PASSED = 100

#: Log nočního běhu — cestuje s textem karty, ⛔ ne do runbooku (táž úvaha
#: jako `CLEANUP_LOG_PATH`).
TEST_GATE_LOG_PATH = "/var/log/glucobite-full-gate.log"
#
# ⚠️ ⛔ ČTVRTÝ PRÁH `NAS_PULL_STALE_AFTER_HOURS` (52 h) tu byl 3.–4. 9. 2026
# (dohled 1.9.0 → 1.9.2) pro variantu „NAS si zálohy sám odveze přes SSH".
# ⛔ Ta byla **zamítnuta** ještě 3. 9. a ⛔ nikdy neběžela ⇒ práh nikdy neměl
# co měřit a je odstraněný. ⭐ **Druhá kopie dál vzniká pushem**
# (`scripts/backup-to-nas.sh`) a platí pro ni `NAS_COPY_STALE_AFTER_HOURS`.
# 📌 `docs/prirucka/54-ARCHITEKTURA-ZALOH.md`.


def is_unhealthy(state: object) -> bool:
    """Pozitivní detekce: zdravé = prokazatelně zdravé. `None` (stav se nepodařilo
    zjistit) NENÍ porucha — takovou komponentu evaluator vůbec nezařadí, aby se
    nealarmovalo na chybějící pole v odpovědi."""
    return isinstance(state, str) and state not in HEALTHY_STATES


# ── Telemetrie chyb → notifikace (2026-08) ──────────────────────────────────
# „Ať pokud bude nějaká chyba, dostanu notifikaci." — jenže bez brzd by to byl
# spam: jedna zacyklená chyba = notifikace každých pět minut. Prahy níž jsou ta
# brzda; všechny drží pohromadě JEDNU zásadu — raději jedna souhrnná zpráva
# později než dvacet hned.
#
# ERROR_BASELINE_CYCLES: kolik prvních cyklů se JEN učí (žádná notifikace).
#   Bez toho by každý restart dashboardu (nebo deploy) vyhlásil všech N
#   existujících typů chyb za „nové" a poslal storm.
ERROR_BASELINE_CYCLES = 1
# Kolik výskytů musí mít NOVÝ typ chyby, aby stál za notifikaci. 1 = ohlas hned
# (nový druh chyby je sám o sobě zpráva), ale dá se zvednout přes env.
ERROR_NEW_MIN_EVENTS = 1
# NÁRAZ ČETNOSTI u už známého typu: musí splnit OBOJÍ — absolutní přírůstek
# i násobek. Jen násobek by hlásil 1→3, jen absolutní přírůstek by hlásil
# běžný provoz u časté chyby.
ERROR_SPIKE_MIN_DELTA = 25
ERROR_SPIKE_FACTOR = 3.0
# Kolik hodin se TÝŽ klíč znovu nehlásí (dedup napříč cykly).
ERROR_KEY_COOLDOWN_HOURS = 6.0
# Minimální rozestup mezi DVĚMA notifikacemi o chybách (globální brzda). Co
# vznikne mezitím, se nezahodí — počká a odejde v příští souhrnné zprávě.
ERROR_NOTICE_COOLDOWN_MINUTES = 30.0
# Kolik typů chyb se vypíše jmenovitě; zbytek se shrne jako „+N dalších".
ERROR_NAMES_IN_MESSAGE = 3


# ── PER-PACIENTSKÝ DOHLED (2026-08-31) ──────────────────────────────────────
#
# ⭐ Proč to vůbec je: u vlastní aplikace si výpadku všimne majitel sám.
# U cizího pacienta si ho nevšimne nikdo — a jde o noční hypo alarmy.
#
# Prahy (30 min / 3 h v noci / 6 h ve dne) žijí na SERVERU
# (`backend/config.py`, `services/patient_ops_service`), aby existovala jen
# jedna definice a nedaly se rozejít. Dashboard sem jen překládá výsledek na
# poplach a na český text.
#
# ⛔ POPLACH = JEDEN NA PACIENTA, ne jeden na nález. Kdyby se posílala zpráva
# za každý důvod, jedna noc s odepřenými notifikacemi + mrtvým tepem + dírou
# v datech by vyrobila tři zprávy naráz. Takhle přijde jedna, se seznamem.
PATIENT_ALERT_PREFIX = "patient:"

#: Kolik důvodů se vypíše jmenovitě, než se zbytek shrne jako „+N dalších".
PATIENT_REASONS_IN_MESSAGE = 3

#: Který stav pacienta znamená „vzbudit majitele". `degraded` se ZÁMĚRNĚ
#: nehlásí — je to „vidět ráno", ne „řešit teď" (viz docstring
#: backend/services/patient_ops_service, sekce ŽIVÝ POPLACH vs RANNÍ POHLED).
PATIENT_PAGING_STATES = frozenset({"critical"})

#: Strojový důvod → česky. Jeden zdroj pravdy pro notifikaci i pro obrazovku.
#: Neznámý důvod se NEZAHAZUJE (zobrazí se syrový) — mlčení o novém nálezu by
#: bylo horší než ošklivý text.
PATIENT_REASON_LABELS = {
    "never_reported": "zatím se nikdy neozval (nezačal používat appku?)",
    "cgm_never_arrived": "ze senzoru nikdy nedorazila žádná data",
    "cgm_gap_now": "nechodí data ze senzoru",
    "cgm_gap_night_now": "V NOCI NECHODÍ DATA ZE SENZORU (alarmy se nevyhodnocují)",
    "cgm_gap_short": "krátce nechodí data ze senzoru",
    "cgm_gap_last_night": "dnes v noci byla dlouhá díra v datech",
    # ⛔ 2026-09-21: dřív „(starší verze appky?)" — TVRZENÍ o příčině, kterou
    # neznáme (nová instalace, zabitá služba i telefon bez sítě vypadají odsud
    # stejně). Obrazovka to už neříká; poplach nesmí říkat něco jiného.
    "heartbeat_never": "telefon nikdy nehlásil svůj stav (nevíme, jestli mu sledování běží)",
    "heartbeat_late": "telefon se dlouho neozval",
    "heartbeat_stale": "TELEFON MLČÍ (sledování na pozadí nejspíš neběží)",
    "monitoring_disabled": "MÁ VYPNUTÉ SLEDOVÁNÍ NA POZADÍ",
    # ❔ 2026-09-21: dva důvody „nevíme". Backend `monitoring_unknown` posílá
    # od 31. 8., ale tady chyběl — v notifikaci by se vypsal syrový klíč.
    # `dnd_unknown` je protějšek pro Nerušit (heartbeat říká `dnd_bypass_active
    # = null`): karta ho ukazuje jako ❔, v nálezech dosud nebyl. Backend ho
    # zatím neposílá (BACKLOG ~ř. 2746); popisek je tu předem, aby řetěz došel
    # na obrazovku i do zprávy hned, jak ho začne posílat. ⛔ Bez hvězdiček
    # a backticků — text se kreslí jako holý.
    "monitoring_unknown": "telefon neřekl, jestli má sledování zapnuté (nevíme)",
    "dnd_unknown": "telefon neřekl, jestli hypo alarm přebíjí režim Nerušit (nevíme)",
    # 🩺 2026-09-21 (dávka C4): backend přidává do tepu `hc_permissions_granted`
    # (bool | None). Stejný vzor jako `dnd_unknown` — popisek je tu PŘEDEM,
    # aby nález nedošel do zprávy jako syrový klíč. `_missing` = oprávnění
    # PROKAZATELNĚ chybí (data z Health Connectu nechodí a nebudou);
    # `_unknown` = ❔ nevíme, jen se to řekne. ⛔ Ani jeden netvrdí PROČ
    # (odebral uživatel? nová instalace? — odsud to nepoznáme).
    "hc_permissions_missing": "appka nemá oprávnění k Health Connectu (data z Health Connectu nechodí a nebudou)",
    "hc_permissions_unknown": "telefon neřekl, jestli má appka oprávnění k Health Connectu (nevíme)",
    "notifications_denied": "ZAKÁZANÉ NOTIFIKACE (alarm nemá jak zazvonit)",
    "low_alarm_off": "MÁ VYPNUTÝ ALARM NÍZKÉ GLYKÉMIE",
    "backend_token_fault": "appka nemá platné přihlášení (alarmy se nevyhodnocují)",
    "exact_alarms_denied": "zakázané přesné budíky (pojistka se nenasadí)",
    "battery_optimized": "aplikaci škrtí optimalizace baterie",
    "dnd_may_silence": "režim Nerušit může hypo alarm umlčet",
    "fgs_not_running": "neběží služba na popředí",
    "watchdog_fired_recently": "vystřelila pojistka mrtvého muže",
    "watchdog_not_armed": "není nasazená pojistka mrtvého muže",
}


def patient_reason_text(reason: str) -> str:
    return PATIENT_REASON_LABELS.get(reason, reason)


# ── ⌚ GARMIN: ČERSTVOST PER METRIKA (2026-09-23, backlog `GB-CIQ-FRESH`) ────
#
# ⛔⛔ CO SE DĚLO: backend měřil Garmin jako `MAX(garmin_realtime_readings.
# timestamp)`. Widget v2 razítkuje KROKY časem `now`, tep/stres/Body Battery
# časem měření (v minulosti) ⇒ nejnovější řádek byl VŽDYCKY z kroků ⇒ dokud
# chodily kroky, řádek „🚰 Garmin" svítil ✅ — i s tepem mrtvým tři dny
# (stalo se 27. 8. 2026, dohled mlčel).
# ⭐⭐ *Zelená, která měří něco jiného, než co tvrdí, je horší než červená.*
#
# ⭐ Backend (`services/garmin_metric_freshness`) posílá v řádku `garmin`
# aditivní `metrics[]` — každá metrika svůj stav. Stav ŘÁDKU = nejhorší ze
# ZNÁMÝCH metrik. ❔ `unknown_metric` = **nikdo ji zatím neposlal**:
# ⛔ není ✅ (nic jsme nezměřili), ⛔ není 🔴 (nevíme o poruše), do stavu
# řádku ⛔ nevstupuje — ⭐ ale na obrazovce MUSÍ být vidět.
# ⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje* ⇒
# nový stav backendu má tady popisek dřív, než ho někdo uvidí syrový.
GARMIN_METRIC_UNKNOWN = "unknown_metric"

#: Strojový klíč metriky → česky (jeden zdroj pravdy pro zprávu i obrazovku).
GARMIN_METRIC_LABELS = {
    "heart_rate": "tep",
    "stress": "stres",
    "body_battery": "Body Battery",
    "steps": "kroky",
    "calories": "kalorie",
    "distance": "vzdálenost",
    "floors": "patra",
    "active_minutes": "aktivní minuty",
    "respiration": "dech",
    "resting_heart_rate": "klidový tep",
    "spo2": "SpO₂",
}

#: Stav metriky → (ikona, krátký popisek, vysvětlení). ⭐ Tři stavy + „stárne".
GARMIN_METRIC_STATE_LABELS = {
    "ok": ("✅", "teče", "Metrika dorazila v rámci prahu čerstvosti."),
    "degraded": ("⚠️", "stárne", "Metrika chodí, ale poslední hodnota je za prahem „stárne“ (Garmin 90 min, SpO₂ 36 h). Ranní pohled, ⛔ nebudí."),
    "stale": ("⏳", "NECHODÍ", "Metrika přestala chodit (Garmin > 180 min, SpO₂ > 72 h). ⭐ Tohle je přesně stav, který dřív schovaly kroky."),
    GARMIN_METRIC_UNKNOWN: ("❔", "nikdo zatím neposlal", "Tuhle metriku sem zatím ⛔ nikdo nikdy neposlal — hodinky ji třeba neumějí, nebo je (SpO₂) vypnutá. ⛔ Není to porucha a ⛔ není to „v pořádku“ — je to NEVÍME."),
}


def garmin_metric_text(key: str) -> str:
    return GARMIN_METRIC_LABELS.get(key, key)


def garmin_metric_summary(item: object) -> dict[str, object]:
    """Souhrn per-metrik z řádku `garmin` platformní sondy (`/system → data.ingest`).

    Vrací ``{"present": bool, "stale": [...], "unknown": [...], "rows": [...],
    "stale_label": str, "unknown_label": str}``. ``present=False`` = starší
    backend pole `metrics` neposlal ⇒ ⛔ o metrikách netvrdíme nic.
    ⭐ Používá se PRO OBOJÍ — obrazovku i text poplachu — aby si nemohly
    protiřečit (táž úvaha jako `classify_ingest`).
    """
    metrics = item.get("metrics") if isinstance(item, dict) else None
    if not isinstance(metrics, list):
        return {"present": False, "stale": [], "unknown": [], "rows": [],
                "stale_label": "", "unknown_label": ""}
    rows: list[dict[str, object]] = []
    stale: list[str] = []
    unknown: list[str] = []
    for m in metrics:
        if not isinstance(m, dict) or not isinstance(m.get("key"), str):
            continue
        key = m["key"]
        state = m.get("state") if isinstance(m.get("state"), str) else "unknown"
        icon, short, _help = GARMIN_METRIC_STATE_LABELS.get(
            state, ("❔", state, "Stav bez známého překladu; ověřte kódový stav."),
        )
        if state == "stale":
            stale.append(key)
        elif state == GARMIN_METRIC_UNKNOWN:
            unknown.append(key)
        rows.append({
            "key": key,
            "label": garmin_metric_text(key),
            "state": state,
            "icon": icon,
            "short": short,
            "age_seconds": m.get("age_seconds"),
        })
    return {
        "present": True,
        "stale": stale,
        "unknown": unknown,
        "rows": rows,
        "stale_label": ", ".join(garmin_metric_text(k) for k in stale),
        "unknown_label": ", ".join(garmin_metric_text(k) for k in unknown),
    }


# ── ⌚ GARMIN: CO SERVER Z HODINEK ODMÍTL (2026-09-24, backlog `GB-CIQ-REJECTED`) ──
#
# ⛔⛔ CO SE DĚLO: `POST /garmin-ciq/batch` vzorek, kterému nerozumí (neznámá
# metrika, vadný tvar, mimo rozsah, čas z budoucnosti…), TIŠE zahodí. Rozpad
# `rejected` šel jen zpátky do hodinek (ignorují ho) a do logu jako součet.
# ⇒ Novější widget mohl posílat metriku, kterou server nezná, a nikdo by se
# to nedozvěděl — data by prostě nebyla.
# ⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*
#
# ⭐ Backend (`services/garmin_ciq_reject_stats`) posílá v řádku `garmin`
# aditivní `rejected` — počítadlo v PAMĚTI PROCESU od startu backendu
# (`since`), ⛔ ne z databáze. Tři stavy:
#   ✅ `ok`        — přišla aspoň jedna dávka a nic se neodmítlo,
#   🔴 `rejecting` — něco se odmítlo; `by_reason` říká KOLIK a ČEHO,
#                    `unknown_metrics` JMÉNA metrik, které server nezná,
#   ❔ `unknown`   — od startu procesu ⛔ žádná dávka ⇒ NEVÍME (⛔ ne ✅).
# ⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.* ⇒ JEN na obrazovce
# `/system`; ⛔ nevstupuje do stavu řádku, ⛔ nevstupuje do poplachu
# (`alerting` to pole nečte) a ⛔ nikam nepípá.
GARMIN_REJECT_UNKNOWN = "unknown"

#: Stav počítadla → (ikona, krátký popisek, vysvětlení).
GARMIN_REJECT_STATE_LABELS = {
    "ok": ("✅", "nic se neodmítá", "Od startu backendu přišla aspoň jedna dávka z hodinek a server z ní nic nezahodil."),
    "rejecting": ("🔴", "server odmítá", "Server část vzorků z hodinek ZAHODIL (rozpad níž). ⛔ Nic nepípá — je to informace pro ranní pohled: buď hodinky posílají metriku, kterou backend nezná (nasadit backend, nebo ji do `BATCH_METRICS` přidat), nebo posílají vadná data."),
    GARMIN_REJECT_UNKNOWN: ("❔", "nevíme", "Od startu backendu zatím ⛔ nepřišla žádná dávka z hodinek, takže o odmítání NIC nevíme. ⛔ Není to „v pořádku“ — nic jsme neviděli."),
}

#: Strojový důvod zahození (`routers/garmin_ciq.py`) → česky. Nový důvod bez
#: popisku by se vypsal syrově — hlídá test `test_garmin_odmitnute_vzorky_
#: dohled_2026_09_24`.
GARMIN_REJECT_REASON_LABELS = {
    "unknown_metric": "neznámá metrika",
    "malformed": "vadný tvar vzorku",
    "stale_sample": "starší než 48 h",
    "future_sample": "čas z budoucnosti",
    "out_of_range": "hodnota mimo rozsah",
    "activity_malformed": "vadný tvar aktivity",
    "activity_stale": "aktivita starší než limit",
    "activity_future": "aktivita z budoucnosti",
    "activity_bad_duration": "aktivita s nesmyslnou délkou",
    "activity_distance_dropped": "u aktivity zahozena vzdálenost (aktivita zůstala)",
    "activity_dup_in_batch": "táž aktivita dvakrát v dávce (dedup, ⛔ ne ztráta)",
    "activity_write_failed": "zápis aktivit selhal",
}


def garmin_reject_reason_text(reason: str) -> str:
    return GARMIN_REJECT_REASON_LABELS.get(reason, reason)


def garmin_reject_summary(item: object) -> dict[str, object]:
    """Souhrn pole `rejected` z řádku `garmin` platformní sondy (`/system`).

    Vrací ``{"present": bool, "state": str, "icon": str, "short": str,
    "help": str, "total": int, "batches": int, "since": str|None,
    "last_rejected_at": str|None, "reasons": [{"key","label","count"}],
    "unknown_metrics": [{"key","count"}], "unknown_label": str}``.
    ``present=False`` = starší backend pole neposlal (nebo poslal `null`,
    když počítadlo selhalo) ⇒ stav ❔ a ⛔ o odmítání netvrdíme nic.
    """
    rej = item.get("rejected") if isinstance(item, dict) else None
    if not isinstance(rej, dict):
        icon, short, help_text = GARMIN_REJECT_STATE_LABELS[GARMIN_REJECT_UNKNOWN]
        return {"present": False, "state": GARMIN_REJECT_UNKNOWN, "icon": icon,
                "short": short, "help": help_text, "total": 0, "batches": 0,
                "since": None, "last_rejected_at": None, "reasons": [],
                "unknown_metrics": [], "unknown_label": ""}
    state = rej.get("state") if isinstance(rej.get("state"), str) else GARMIN_REJECT_UNKNOWN
    if state not in GARMIN_REJECT_STATE_LABELS:
        state = GARMIN_REJECT_UNKNOWN
    icon, short, help_text = GARMIN_REJECT_STATE_LABELS[state]
    reasons: list[dict[str, object]] = []
    by_reason = rej.get("by_reason")
    if isinstance(by_reason, dict):
        for key, n in by_reason.items():
            if not isinstance(key, str) or not isinstance(n, int) or isinstance(n, bool):
                continue
            reasons.append({"key": key, "label": garmin_reject_reason_text(key), "count": n})
    unknown: list[dict[str, object]] = []
    um = rej.get("unknown_metrics")
    if isinstance(um, dict):
        for key, n in um.items():
            if not isinstance(key, str) or not isinstance(n, int) or isinstance(n, bool):
                continue
            unknown.append({"key": key, "count": n})
    def _cele(v: object) -> int:
        # 🪤 `bool` je podtyp `int` — `True` by se vypsalo jako 1 vzorek.
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    total = _cele(rej.get("total"))
    batches = _cele(rej.get("batches"))
    return {
        "present": True,
        "state": state,
        "icon": icon,
        "short": short,
        "help": help_text,
        "total": total,
        "batches": batches,
        "since": rej.get("since") if isinstance(rej.get("since"), str) else None,
        "last_rejected_at": rej.get("last_rejected_at") if isinstance(rej.get("last_rejected_at"), str) else None,
        "reasons": reasons,
        "unknown_metrics": unknown,
        "unknown_label": ", ".join(f"{u['key']} ({u['count']}×)" for u in unknown),
    }

# ── 👁️ PER-PACIENTSKÉ „OČEKÁVANÉ ZDROJE" NA `/patients` (2026-09-23) ────────
#
# Backend (`services/patient_sources_service`) posílá u pacienta blok
# `sources` — pro každý zdroj (Oura / Garmin / Dexcom / Libre / Health
# Connect) TŘI stavy + kotvu na DATUM DAT (⛔ ne `created_at`):
#   ✅ `ok`        — čeká se a data jsou v prahu,
#   🔴 `stale`     — čeká se a data NEJSOU (nebo nikdy nedorazila: `no_data`),
#   ❔ `unknown`   — NEVÍME, jestli se čeká (Health Connect bez detekce, selhaná
#                    sonda) — ⛔ nikdy se z toho nedělá zelená,
#   ⚪ `not_expected` — pacient zdroj nemá / řekl „nepoužívám" ⇒ mlčet.
# ⚖️ `consent` ≠ `granted` ⇒ backend data ⛔ NEPOSÍLÁ (řádky prázdné) a
# obrazovka řekne PROČ. ⛔ Nevstupuje do stavu pacienta ani do poplachu —
# je to inventář, ne provoz (alarmová cesta se tím ⛔ nemění).
PATIENT_SOURCE_LABELS = {
    "oura": "💍 Oura",
    "garmin": "⌚ Garmin",
    "dexcom": "🩸 Dexcom",
    "libre": "🩸 Libre",
    "syai": "🩸 Syai",
    "health_connect": "📱 Health Connect",
}

PATIENT_SOURCE_STATE_LABELS = {
    "ok": ("✅", "teče", "Zdroj se u pacienta čeká a poslední data jsou v prahu čerstvosti."),
    "stale": ("🔴", "NECHODÍ", "Zdroj se u pacienta čeká, ale poslední data jsou za prahem — ⭐ víme o problému."),
    "no_data": ("🔴", "nikdy nedorazilo", "Zdroj je připojený / očekávaný, ale server od něj u tohohle pacienta ⛔ nikdy nic nedostal."),
    "unknown": ("❔", "nevíme", "Nevíme, jestli se zdroj u pacienta čeká (bez pozitivní detekce), nebo sonda selhala. ⛔ Není to ani „v pořádku“, ani „porucha“."),
    "not_expected": ("⚪", "nečeká se", "Pacient zdroj nemá (žádný token / spárování), řekl, že ho nepoužívá, nebo používá jiné CGM (Libre u Dexcom pacienta a naopak, T1-28; totéž se Syai). ⛔ Není to porucha."),
}

#: Kotva času dat → česky. ⭐ `inserted` je přiznaná náhrada (starý řádek bez
#: času měření), ⛔ ne to, co chceme — obrazovka to říká nahlas.
PATIENT_SOURCE_ANCHOR_LABELS = {
    "data": "čas měření",
    "date": "den dat",
    "inserted": "⚠️ čas vložení (náhrada — čas měření chybí)",
}


def patient_source_text(key: str) -> str:
    return PATIENT_SOURCE_LABELS.get(key, key)


# ── 🧾 POPISKY SERVEROVÝCH UDÁLOSTÍ (329b, 28. 10. 2026) ─────────────────────
#
# Diagnostika chyb (`/errors`) ukazuje u serverových řádků „typ chyby“ =
# slug události z logu backendu (`error_kind` / `error_code`). Bez popisku
# správce vidí jen `account.trash_unverifiable` a neví, co s tím. ⭐ Slovník
# dává k vybraným slugům česky: co to znamená a co dělat. ⛔ Neznámý slug se
# ukáže syrový (nic nezmizí, DK11) — popisek je jen doplněk.
# Zdroj událostí: `backend/services/diagnostics_purge.py`,
# `backend/routers/app_errors.py` (`diagnostics.purge_failed`),
# `backend/services/data_subject_service.py` (`account.*_unverifiable`).
SERVER_EVENT_LABELS: dict[str, tuple[str, str]] = {
    "diagnostics.purge_failed": (
        "🧹 Smazání diagnostiky uživatele se nepovedlo celé",
        "Uživatel chtěl smazat svou diagnostiku (nebo běžel výmaz účtu) a jeden "
        "krok selhal (pole step říká který, např. unlink_route = odjmenování "
        "serverových řádků). Ostatní kroky doběhly, nic nespadlo na 500. Co "
        "dělat: podívat se do logu backendu na step a error; když se to "
        "opakuje, mohou u uživatele zůstat řádky diagnostiky — dořešit ručně "
        "přes podporu, ne potichu.",
    ),
    "account.files_path_unverifiable": (
        "📁 Server nemohl ověřit soubory účtu",
        "Při výmazu účtu nebo kontrole koše se nepodařilo zjistit, jestli "
        "soubory uživatele na disku existují (chyba přístupu, ne „není tam“). "
        "Výsledek je proto „nevím“, ⛔ ne „smazáno“. Co dělat: zkontrolovat "
        "oprávnění a připojení složky s nahranými soubory na serveru a výmaz "
        "zopakovat; uživateli netvrdit, že soubory jsou pryč.",
    ),
    "account.trash_unverifiable": (
        "🗑️ Koš smazaných účtů nejde přečíst",
        "Úklid koše nemohl složku koše přečíst, takže neví, co v ní je a co "
        "už má dávno zmizet (kos_neoveren). ⛔ Neznamená to „koš je prázdný“. "
        "Co dělat: zkontrolovat na serveru složku koše (existuje, oprávnění, "
        "připojený disk); dokud to trvá, staré smazané soubory se nemusí "
        "dostat pryč.",
    ),
}


def server_event_label(key: object) -> tuple[str, str] | None:
    """Popisek slugu serverové události, nebo ``None`` (⛔ nikdy nevyhazuje)."""
    if not isinstance(key, str):
        return None
    return SERVER_EVENT_LABELS.get(key.strip())


# ── ⚖️🔴 SBĚR BEZ DOLOŽENÉHO SOUHLASU (2026-09-22) ──────────────────────────
#
# 🔴 Proč to vzniklo: úlohy v `backend/tasks/` se od 15. 9. na souhlas PTAJÍ,
# ⛔ ale záměrně se ⛔ nezastavují (fail-open — u člověka jen s Dexcomem by
# zastavení znamenalo noc bez našich doplňkových alarmů). Jediná stopa byl
# `consent.task_missing_consent` v logu serveru — a ⭐ ten řetězec měl
# v celém `admin-dashboard/` ⛔ **nula výskytů**.
# ⭐⭐ *Potvrzenka bez čtenáře není potvrzenka.* (Táž věta, jakou 17. 9.
# dostal úklid dat.)
#
# ⛔ TOHLE ⛔ NENÍ ZÁMEK. Poplach ⛔ nic nevypíná; sběr běží dál. Je to
# ⭐ **informace o stavu**, který umí napravit ⛔ jen člověk (obnovit souhlas).
CONSENT_COLLECTION_COMPONENT = "consent_collection"

#: ⭐⭐ POPLACHY, KTERÉ ⛔ NEPŘIPOMÍNAJÍ (⛔ jen jednou + zotavení).
#:
#: ⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.*
#:
#: ⚠️ U zálohy dává připomínka à 3 h smysl: ⭐ je to věc, kterou majitel
#: **sám a hned** spraví, a každá hodina prodlevy je další den bez zálohy.
#: ⛔ Tady ⛔ ne. Sběr bez souhlasu napraví ⛔ **někdo jiný** — uživatel, až
#: si otevře appku a souhlas obnoví. ⇒ Připomínka à 3 h by majiteli osm
#: měsíců opakovala něco, s čím ⛔ nemůže hnout, a ⭐ naučila by ho poplachy
#: odklikávat bez čtení. ⚠️ A to je ta nejdražší škoda, jakou poplach umí
#: nadělat — ⛔ potřetí se odklikne bez čtení i ten, který zvoní právem.
#:
#: ⭐ Stav ⛔ nezmizí: je **trvale vidět** na `/accounts-consents` jako
#: dlaždice. ⇒ Táž dělba jako všude jinde v tomhle souboru: ⭐ **detail na
#: obrazovku, ⛔ buzení do telefonu jen když se něco ZMĚNÍ.**
BEZ_PRIPOMINKY = frozenset({CONSENT_COLLECTION_COMPONENT})

# ── 🔐 HLÍDAČ PŘIŠEL O OPRÁVNĚNÍ (SECOPS18, 2026-09-25) ─────────────────────
#
# Změněný servisní klíč / heslo hlídače nebo odebraný admin ⇒ backend vrací
# 401/403 a dohled ⛔ nevidí nic. ⛔ NENÍ to „backend nedostupný" (každá
# expirace access tokenu by jinak vyrobila falešný kritický poplach +
# zotavení — proverka F). ⇒ Vlastní komponenta, a to až po
# `WATCHER_AUTH_CYCLES` cyklech PO SOBĚ (jeden 401 cyklus = expirace tokenu,
# hlídač se v dalším cyklu přihlásí znovu).
WATCHER_AUTH_COMPONENT = "watcher_auth"
WATCHER_AUTH_CYCLES = 2

# ── 📱 STARŠÍ APK, KTERÉ POTŘEBUJE NOVOU VERZI (2026-09-24) ─────────────────
#
# 🗣️ Majitel 24. 9. 2026: *„HA upozornění, že NĚKDO z pacientů používá starší
# APK než je nové — i s informací, zda je APK kompletně kompatibilní, nebo to
# chce poslat novou verzi danému uživateli, protože distribuce je teď jedině
# takhle."*
#
# Jedna komponenta NA PACIENTA (`apk_outdated:P-xxxx`), ⭐ stejně jako
# `patient:` — takže druhý pacient se starou APK dostane vlastní zprávu,
# ⛔ nezmizí v „už zvoní". Verdikt počítá `versions.app_update_verdict`:
# poplach chodí ⛔ **jen u 🔴** (starší A matice říká „funguje s omezeními").
# ⚠️ „starší, ale stačí" je jen údaj na `/patients`. ❔ ⛔ neposílá nic —
# ani poplach, ani zotavení (klíč se do `observed` ⛔ nevkládá).
#
# ⛔ Připomínky ⛔ nechodí (viz `bez_pripominky`): ⭐ *Připomínka je tlak.
# Oznámení o stavu je informace.* Poslat APK je jednorázová věc, kterou
# majitel udělá, až se k tomu dostane — a stav je trvale vidět na obrazovce.
# Zotavení přijde samo, až heartbeat přinese novou verzi.
APK_OUTDATED_PREFIX = "apk_outdated:"


def bez_pripominky(component: str) -> bool:
    """⭐ Má se komponentě ⛔ NEPŘIPOMÍNAT? Statický seznam + dynamické prefixy."""
    return component in BEZ_PRIPOMINKY or component.startswith(APK_OUTDATED_PREFIX)


# ── 🎯 ÚSPĚŠNOST UPOZORNĚNÍ (hit / miss / ❔ nevíme) NA `/system` (2026-09-24) ─
#
# 🗣️ Majitel 24. 9. 2026: měřit, JAK DOPADLA upozornění — *„prosím dopracovat
# komplet teď hned."* Backend od dneška sčítá per smyčka
# (`tasks/task_registry.record_outcome`) a posílá to v `/system` →
# `schedulers.items[].outcome` (aditivní pole; starší backend ho nemá).
#
# ⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*
# ⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.*
#
# ⛔⛔ TOHLE ⛔ NENÍ POPLACH. Je to ÚDAJ na obrazovce: ⛔ nevstupuje do stavu
# karty „Plánované úlohy", ⛔ není `status-badge` (dashboard.js z něj ⛔ nepočítá
# stav platformy), ⛔ hlídač ho nečte a ⛔ nikam nepípá. Úspěšnost alarmů je
# věc na ranní pohled a na rozhodnutí člověka (prahy, model) — ⛔ ne na buzení.
#
# ⭐ TŘI STAVY, ⛔ NE DVA — a ❔ ⛔ NENÍ 0 %:
#   🎯 `measured` — smyčka měří a MÁ výsledky (hit/miss/❔ + úspěšnost),
#   ❔ `unknown`  — měří, ale od startu backendu ZATÍM nic nevyhodnotila
#                  (nebo běží starší backend bez pole) ⇒ NEVÍME, ⛔ ne 0 %,
#   ⚪ `not_measured` — tahle smyčka výsledek ⛔ neměří (nic nepředpovídá,
#                  nebo je alarmová cesta) ⇒ mlčet, ⛔ ne ❔.
# ⭐ Úspěšnost = hit / (hit + miss), ⛔ **bez** ❔ unknown — nevyhodnotitelný
# případ (výpadek CGM) ⛔ není planý poplach a ⛔ nesmí úspěšnost ředit.
# 🪤 Součty jsou OD STARTU BACKENDU (procesní paměť) — po deployi začínají
# od nuly; to je záměr (čerstvý start je sám o sobě vidět).
OUTCOME_MEASURED = "measured"
OUTCOME_UNKNOWN = "unknown"
OUTCOME_NOT_MEASURED = "not_measured"

#: Stav → (ikona, krátký popisek, vysvětlení). ❔ ⛔ neříká „v pořádku".
OUTCOME_STATE_LABELS = {
    OUTCOME_MEASURED: ("🎯", "měří se", "Smyčka od startu backendu vyhodnotila aspoň jedno upozornění proti realitě. Trefa = upozornění se naplnilo, planý = nenaplnilo, ❔ = nešlo vyhodnotit (chyběla data / nezařaditelný typ). ⛔ Nic nepípá — je to informace pro ranní pohled."),
    OUTCOME_UNKNOWN: ("❔", "zatím nevíme", "Smyčka výsledek měří, ale od startu backendu zatím ⛔ žádné upozornění nevyhodnotila (vyhodnocuje se ~90 min po alarmu), nebo běží starší backend, který součty neposílá. ⛔ Není to „v pořádku“ ani „0 %“ — nevíme, nic jsme neviděli."),
    OUTCOME_NOT_MEASURED: ("⚪", "neměří se", "Tahle smyčka ⛔ nic nepředpovídá (ingest, výsledek jídla, návrh dávky) nebo JE alarmová cesta — úspěšnost se u ní ⛔ neměří záměrně. Rozhodnutí per smyčka: backend `tasks/task_registry.OUTCOME_TASKS`."),
}

#: Strojový název smyčky (`task_registry.TASK_*`) → česky. Smyčka bez popisku
#: se vypíše syrově (⛔ nespadne) — hlídá test.
OUTCOME_TASK_LABELS = {
    "notification_outcome_monitor": "🔔 Upozornění (hypo / high / po jídle / proaktivní)",
}


def outcome_task_text(name: str) -> str:
    return OUTCOME_TASK_LABELS.get(name, name)


def outcome_summary(items: object) -> dict[str, object]:
    """Souhrn úspěšnosti upozornění z `/system` → `schedulers.items`.

    Vrací ``{"present": bool, "rows": [...]}``. ``present=False`` = backend
    u ŽÁDNÉ smyčky pole `outcome` neposlal (starší backend / registr selhal)
    ⇒ obrazovka řekne „nevíme", ⛔ ne nic a ⛔ ne zeleně. Řádek vzniká
    JEN pro smyčky, které měří (``measured``) nebo mají nenulový součet —
    ⚪ ostatní se ⛔ nevypisují (dvanáct řádků „neměří se" by údaj utopilo),
    ⭐ jejich stav je ale k dispozici v ``rows`` jako ``not_measured``, kdyby
    součet přišel u smyčky, která měřit nemá (to je nález, ⛔ ne ticho).
    Každý řádek: ``name``, ``label``, ``state``, ``icon``, ``short``,
    ``help``, ``hit``, ``miss``, ``unknown``, ``total``, ``hit_rate_pct``
    (``None`` = nevíme, ⛔ ne 0). ⛔ Nikdy nevyhazuje.
    """
    rows: list[dict[str, object]] = []
    present = False
    if not isinstance(items, list):
        return {"present": False, "rows": rows}

    def _cele(v: object) -> int:
        # 🪤 `bool` je podtyp `int` — `True` by se vypsalo jako 1 upozornění.
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    for item in items:
        if not isinstance(item, dict):
            continue
        outcome = item.get("outcome")
        if not isinstance(outcome, dict):
            continue
        present = True
        name = item.get("name") if isinstance(item.get("name"), str) else "?"
        measured = outcome.get("measured") is True
        hit = _cele(outcome.get("hit"))
        miss = _cele(outcome.get("miss"))
        unknown = _cele(outcome.get("unknown"))
        total = hit + miss + unknown
        if not measured and total == 0:
            continue  # ⚪ neměří a nic nemá ⇒ ticho (⛔ ne ❔)
        if not measured:
            state = OUTCOME_NOT_MEASURED  # součet u smyčky, která měřit nemá — nález
        elif total == 0:
            state = OUTCOME_UNKNOWN
        else:
            state = OUTCOME_MEASURED
        rozhodnuto = hit + miss
        # ⭐ Procento se počítá TADY ze součtů (⛔ ne opsané z backendu), aby
        # čísla vedle sebe nikdy nelhala; ❔ do jmenovatele ⛔ nevstupuje.
        rate = round(100.0 * hit / rozhodnuto, 1) if rozhodnuto else None
        icon, short, help_text = OUTCOME_STATE_LABELS[state]
        rows.append({
            "name": name,
            "label": outcome_task_text(name),
            "state": state,
            "icon": icon,
            "short": short,
            "help": help_text,
            "hit": hit,
            "miss": miss,
            "unknown": unknown,
            "total": total,
            "hit_rate_pct": rate,
        })
    rows.sort(key=lambda r: str(r["name"]))
    return {"present": present, "rows": rows}


def browser_policy() -> dict[str, object]:
    """Bezpečná veřejná část policy pro browser; neobsahuje secrets ani data."""
    return {
        "criticalStates": sorted(CRITICAL_STATES),
        "warningStates": sorted(WARNING_STATES),
        "healthyStates": sorted(HEALTHY_STATES),
        "pairedWindowCriticalMax": PAIRED_WINDOW_CRITICAL_MAX,
        "shadowStallCycles": SHADOW_STALL_CYCLES,
        "autoRefreshMs": AUTO_REFRESH_MS,
    }


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
