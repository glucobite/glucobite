"""🔬 Čtení potvrzenky nočního běhu CELÉ backendové sady (2026-09-23).

Soubor: ``data/test_gate_status.json`` — píše ho ``docker/run-full-gate.sh``
(při nasazení i z cronu 3:30 přes ``scripts/nightly-full-gate.sh``).
Deník selhání: ``data/test_gate_failures.json`` — píše ho jen noční obal,
když se brána ⛔ vůbec nedostala k výsledku (docker neběží, sběr spadl…).

⭐⭐ PROČ TAHLE KARTA EXISTUJE
Sada byla 19.–21. 9. 2026 **červená a nikdo to nevěděl** — běžela jen při
nasazení. *Červená sada, o které nikdo neví, je horší než žádná sada.*
A potvrzenku od 22. 9. sice psal skript, ale ⛔ nikdo ji nečetl.
⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*

TŘI STAVY — ⛔ NE DVA
  ✅ ``ok``       zelená **prokazatelně**: potvrzenka čerstvá (≤ 26 h),
                 ``rezim: plna``, ``zelena: true`` **a** ``proslo ≥ 100``.
  🔴 ``error``    potvrzenka čerstvá a ``zelena: false`` (sada je červená) —
                 nebo deník říká, že noční běh ⛔ selhal N× po sobě
                 (⭐ V5-D/UX04: i nad čerstvou potvrzenkou, když je selhání
                 NOVĚJŠÍ než ona).
  ❔ ``unknown``  všechno ostatní: soubor chybí / prázdný / rozbitý / starší
                 než 26 h / ``proslo`` pod dolní mezí / jiný režim než plný.

🪤 PAST Z 22. 9. 2026 — dolní mez počtů
Brána hlásila *„✅ sesbíráno 0 testů, 0 chyb sběru"* a byla zelená. Týž
výstup by přišel, kdyby se sada vůbec nesesbírala. ⇒ ``zelena: true`` bez
``proslo ≥ TEST_GATE_MIN_PASSED`` je ❔, ⛔ ne ✅.
⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*

⚠️ Tenhle modul je ZÁMĚRNĚ mimo ``backup_status.snapshot`` a mimo
``_apply_backup_files`` v ``alerting.py``: **karta ano, webhook ne**. Jestli
má červená sada budit majitele v noci, je rozhodnutí majitele — ⛔ ne
vedlejší účinek přidání dlaždice. Pořadí i množina pěti potvrzenek zůstávají
(hlídá ``test_kazda_z_PETI_potvrzenek_ma_SVUJ_stavitel_textu``).

⛔ NIKDY nevyhazuje — vrací slovník pro šablonu.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from app.backup_status import precti_denik, selhani_po_potvrzence
from app.policy import (
    TEST_GATE_LOG_PATH,
    TEST_GATE_MIN_PASSED,
    TEST_GATE_STALE_AFTER_HOURS,
)

STATE_OK = "ok"
STATE_ERROR = "error"
STATE_UNKNOWN = "unknown"

_FUTURE_TOLERANCE_HOURS = 1.0

#: Věty ke každému důvodu. ⭐ Každá říká, CO víme a KAM se podívat.
#: ⛔ Žádná nesmí tvrdit „sada neběžela" tam, kde víme jen „nemáme potvrzenku".
REASON_LABELS: dict[str, str] = {
    "fresh": (
        "✅ Celá backendová sada je ZELENÁ: {proslo} prošlo, {preskoceno} přeskočeno, "
        "commit {commit}, běh trval {trvalo} min, potvrzenka je {age:.1f} h stará."
    ),
    "red": (
        "🔴 Celá backendová sada je ČERVENÁ: {padlo} padlo, {chyb} chyb, {proslo} prošlo "
        "(commit {commit}, potvrzenka {age:.1f} h stará). Jména červených jsou v potvrzence "
        "i v {log}. ⛔ Nenasazovat; ⛔ neopravovat přeskočením testu."
    ),
    "failing": (
        "🔴 Noční běh sady SELHAL {pocet}× po sobě — brána se ⛔ nedostala k výsledku "
        "(⛔ tohle NENÍ \u201esada je červená\u201c, je to \u201enevíme, a víme proč\u201c). Poslední chyba: "
        "{chyba} ⇒ celý průběh je v {log}."
    ),
    # ⭐ V5-D (UX04): selhání NOVĚJŠÍ než (ještě čerstvá) potvrzenka.
    "failing_po_behu": (
        "🔴 POSLEDNÍ noční běh sady SELHAL ({pocet}× po sobě) — brána se ⛔ nedostala "
        "k výsledku. Poslední chyba: {chyba}. Poslední DOKONČENÝ běh je {age:.1f} h "
        "starý: {posledni}. ⛔ Ten už ⛔ neříká nic o dnešku. Celý průběh je v {log}."
    ),
    "stale": (
        "❔ NEVÍME: poslední potvrzenka je {age:.1f} h stará (práh {prah:g} h). Sada od té "
        "doby ⛔ prokazatelně neběžela — nebo běžela a nedopsala potvrzenku. Včerejší "
        "zelená ⛔ nic neříká o dnešku. Zkontrolujte cron 3:30 a {log}."
    ),
    "too_few": (
        "❔ NEVÍME: potvrzenka tvrdí zelenou, ale jen {proslo} prošlých testů (dolní mez "
        "{mez}). Sada má přes tři tisíce — buď se nesesbírala, nebo se rozpadlo čtení "
        "počtu. 🪤 Přesně tahle \u201ezelená s nulou\u201c už se 22. 9. 2026 stala. Viz {log}."
    ),
    "not_full": (
        "❔ NEVÍME: potvrzenka není z PLNÉHO běhu (rezim \u201e{rezim}\u201c). Jen plný běh celé "
        "sady smí tvrdit zelenou."
    ),
    "not_mounted": (
        "❔ NEVÍME: potvrzenka {path} v kontejneru dohledu není. Buď sada ještě nikdy "
        "neběžela (cron 3:30 není zapnutý), nebo soubor nedoletěl mountem "
        "(admin-dashboard/deploy/redeploy.sh)."
    ),
    "empty": (
        "❔ NEVÍME: potvrzenka {path} existuje, ale je prázdná — soubor je založený, "
        "sada do něj ještě nikdy nezapsala. Zapněte cron 3:30 (docs/CRON-NOCNI-SADA.md)."
    ),
    "unreadable": "❔ NEVÍME: potvrzenku {path} nejde přečíst (práva? rozbitý mount?).",
    "unparseable": (
        "❔ NEVÍME: potvrzenka {path} není platný JSON s polem `kdy` — někdo do ní "
        "zapsal něco jiného než docker/run-full-gate.sh."
    ),
    "clock_skew": (
        "❔ NEVÍME: potvrzenka je z budoucnosti ({age:.1f} h) — hodiny serveru a dohledu "
        "se rozešly. Stáří se nedá spočítat."
    ),
}


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _int_or_none(value: object) -> int | None:
    # ⚠️ bool je podtřída int — `True` by se počítalo jako 1 test.
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _labelled(result: dict[str, object]) -> dict[str, object]:
    klic = str(result.get("reason"))
    if klic == "failing" and result.get("failing_po_behu"):
        klic = "failing_po_behu"  # ⭐ V5-D (UX04)
    sablona = REASON_LABELS.get(klic, "❔ Stav sady se nepodařilo vyhodnotit.")
    if result.get("zelena") is True:
        posledni = f"zelený, {result.get('proslo', '?')} prošlo"
    elif result.get("zelena") is False:
        posledni = f"červený, {result.get('padlo', '?')} padlo"
    else:
        posledni = "bez čitelného výsledku"
    hodnoty = {
        "proslo": result.get("proslo") if result.get("proslo") is not None else "?",
        "padlo": result.get("padlo") if result.get("padlo") is not None else "?",
        "chyb": result.get("chyb") if result.get("chyb") is not None else "?",
        "preskoceno": result.get("preskoceno") if result.get("preskoceno") is not None else "?",
        "commit": (str(result.get("commit") or "?"))[:8],
        "trvalo": round((result.get("trvalo_s") or 0) / 60),  # type: ignore[operator]
        "age": result.get("age_hours") if result.get("age_hours") is not None else 0.0,
        "prah": result.get("stale_after_hours"),
        "mez": TEST_GATE_MIN_PASSED,
        "rezim": result.get("rezim") or "?",
        "path": result.get("path"),
        "log": TEST_GATE_LOG_PATH,
        "pocet": result.get("failures_count") if result.get("failures_count") is not None else "?",
        "chyba": result.get("last_error") or "(deník chybu neuvádí)",
        "posledni": posledni,
    }
    try:
        result["reason_label"] = sablona.format(**hodnoty)
    except (KeyError, ValueError, TypeError):
        result["reason_label"] = sablona
    return result


def read_test_gate_status(
    path: str | Path,
    *,
    failures_path: str | Path | None = None,
    now: datetime | None = None,
    stale_after_hours: float = TEST_GATE_STALE_AFTER_HOURS,
    min_passed: int = TEST_GATE_MIN_PASSED,
) -> dict[str, object]:
    """Přečti potvrzenku brány a vrať tři stavy. ⛔ NIKDY nevyhazuje."""
    moment = now or datetime.now(timezone.utc)
    result: dict[str, object] = {
        "state": STATE_UNKNOWN,
        "reason": "not_mounted",
        "path": str(path),
        "stale_after_hours": stale_after_hours,
        "min_passed": min_passed,
        "log_path": TEST_GATE_LOG_PATH,
        "finished_at": None,
        "age_hours": None,
        "commit": None,
        "rezim": None,
        "zelena": None,
        "proslo": None,
        "padlo": None,
        "chyb": None,
        "preskoceno": None,
        "sesbirano": None,
        "trvalo_s": None,
        "cervene": [],
        "failures_count": None,
        "last_error": None,
        "failed_at": None,
    }

    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return _s_denikem(result, failures_path)
    except (OSError, UnicodeDecodeError):
        result["reason"] = "unreadable"
        return _s_denikem(result, failures_path)

    if not raw.strip():
        # ⭐ redeploy.sh zakládá potvrzenky PRÁZDNÉ, aby se daly mountnout.
        # Prázdný soubor = „ještě nikdy nezapsáno", ⛔ ne „rozbitý JSON".
        result["reason"] = "empty"
        return _s_denikem(result, failures_path)

    try:
        data = json.loads(raw)
    except ValueError:
        result["reason"] = "unparseable"
        return _s_denikem(result, failures_path)
    if not isinstance(data, dict):
        result["reason"] = "unparseable"
        return _s_denikem(result, failures_path)

    finished = _parse_iso(data.get("kdy"))
    if finished is None:
        result["reason"] = "unparseable"
        return _s_denikem(result, failures_path)

    cervene = data.get("cervene")
    result.update(
        {
            "finished_at": data.get("kdy"),
            "commit": data.get("commit") if isinstance(data.get("commit"), str) else None,
            "rezim": data.get("rezim") if isinstance(data.get("rezim"), str) else None,
            "zelena": data.get("zelena") if isinstance(data.get("zelena"), bool) else None,
            "proslo": _int_or_none(data.get("proslo")),
            "padlo": _int_or_none(data.get("padlo")),
            "chyb": _int_or_none(data.get("chyb")),
            "preskoceno": _int_or_none(data.get("preskoceno")),
            "sesbirano": _int_or_none(data.get("sesbirano")),
            "trvalo_s": _int_or_none(data.get("trvalo_s")),
            "cervene": [c for c in cervene if isinstance(c, str)] if isinstance(cervene, list) else [],
        }
    )

    age_hours = (moment - finished).total_seconds() / 3600.0
    if age_hours < -_FUTURE_TOLERANCE_HOURS:
        result["age_hours"] = round(age_hours, 2)
        result["reason"] = "clock_skew"
        return _labelled(result)
    result["age_hours"] = round(age_hours, 2)

    # ⭐ V5-D (UX04, 26. 9. 2026): deník se čte ⭐ I NAD ČERSTVOU potvrzenkou.
    # Do té doby: úspěch před 24,5 h + timeout dnes v 5:00 ⇒ ✅ „fresh" až do
    # odpoledne (práh 26 h) — přestože noční obal VĚDĚL, že brána nedoběhla.
    # ⭐ Selhání NOVĚJŠÍ než potvrzenka je poslední fakt ⇒ 🔴, a karta řekne
    # obojí (poslední pokus selhal + jak dopadl poslední dokončený běh).
    if age_hours <= stale_after_hours and failures_path is not None:
        denik = precti_denik(failures_path)
        if selhani_po_potvrzence(denik, finished):
            result["state"] = STATE_ERROR
            result["reason"] = "failing"
            result["failing_po_behu"] = True
            result["failures_count"] = denik.get("consecutive")
            result["last_error"] = denik.get("last_error")
            result["failed_at"] = denik.get("failed_at")
            return _labelled(result)

    # ⏳ STÁŘÍ SE TESTUJE PRVNÍ. Včerejší zelená ⛔ není dnešní zelená —
    # a včerejší červená se dnes mohla opravit. Obojí je ❔ (nebo 🔴 z deníku).
    if age_hours > stale_after_hours:
        result["reason"] = "stale"
        return _s_denikem(result, failures_path)

    if result["rezim"] != "plna":
        result["reason"] = "not_full"
        return _labelled(result)

    if result["zelena"] is False:
        result["state"] = STATE_ERROR
        result["reason"] = "red"
        return _labelled(result)

    if result["zelena"] is not True:
        result["reason"] = "unparseable"
        return _labelled(result)

    # 🪤 Dolní mez: zelená bez prokazatelného počtu je ❔.
    proslo = result["proslo"]
    if proslo is None or proslo < min_passed:  # type: ignore[operator]
        result["reason"] = "too_few"
        return _labelled(result)

    result["state"] = STATE_OK
    result["reason"] = "fresh"
    return _labelled(result)


def _s_denikem(result: dict[str, object], failures_path: str | Path | None) -> dict[str, object]:
    """❔ „nevíme" se smí povýšit na 🔴 „noční běh selhal N×", když to deník DOKLÁDÁ.

    ⚠️ ``consecutive >= 1`` je důkaz; ``None`` i ``0`` nechávají ❔.
    ⭐ Stejná úvaha jako u kopie na NAS (21. 9. 2026).
    """
    denik = precti_denik(failures_path)
    pocet = denik.get("consecutive")
    if isinstance(pocet, int) and pocet >= 1:
        result["state"] = STATE_ERROR
        result["reason"] = "failing"
        result["failures_count"] = pocet
        result["last_error"] = denik.get("last_error")
        result["failed_at"] = denik.get("failed_at")
    return _labelled(result)
