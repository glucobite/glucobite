"""⭐ O147 (P6, 27. 9. 2026) — hlavička ručního osobního výzkumného exportu.

🗣️ Majitel 27. 9. 2026 (dotazník, O147): *„Ano, kontrolovat"*.

PROČ: výzkumné skripty Modelu B / C (M0, L2, F1–F3, M1, makro-prior, M0 Modelu C)
čtou složku CSV ``data/model-b-m0-export/``, kterou vyrábí člověk ručně podle
``docs/MODEL-B-M0-DATA-EXPORT-RUNBOOK.md`` (``psql COPY … TO STDOUT``). Skripty
samy DB nečtou ⇒ brána souhlasů (``services.consent_data_gate``) ani deník
odvolání (``services.training_suppression``, V5-B) se jich netýká. Modelově:
tester odvolá souhlas „trénink modelu", z de-id datasetu na serveru se jeho data
smažou — ale stará ruční složka CSV by je dál nesla a skript by to nepoznal.

CO SE KONTROLUJE (fail-closed — cokoli chybí nebo nejde ověřit ⇒ STOP, DK11):
vedle CSV musí ležet ``export_manifest.json`` s

* ``manifest_version`` = :data:`MANIFEST_VERSION`,
* ``export_schema_version`` = verze exportu, kterou adaptér čte,
* ``created_at`` — kdy export vznikl (ISO 8601 s časovou zónou), ⛔ ne v
  budoucnosti a ⛔ ne starší než :data:`MAX_EXPORT_AGE` (starý export nemůže
  znát pozdější odvolání souhlasu),
* ``subjects`` — pro KAŽDÝ účet v exportu: ``consent_purpose`` =
  ``model_training``, ``consent_status`` = ``granted`` (poslední řádek
  ``user_consents`` — stejná sémantika jako ``consent_data_gate``),
  ``consent_checked_at`` (≤ :data:`CONSENT_CHECK_WINDOW` od ``created_at``) a
  ``training_suppressed`` = ``false`` (``null`` = „nevím" ⇒ STOP),
* ``files`` — SHA-256 KAŽDÉHO ``*.csv`` ve složce (hlavička se nedá přenést
  k jiným / pozměněným / přidaným CSV).

⛔ Modul nic nezapisuje, nečte DB a neposílá nic ven. Přesný formát a postup
výroby: záznam ``docs/audit-realizace-2026-09-25/vlny/zaznamy/PA-P6.md`` a
runbook exportu (sekce „Hlavička exportu").
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from services.model_b_personal_data import PERSONAL_EXPORT_SCHEMA_VERSION

MANIFEST_FILENAME = "export_manifest.json"
MANIFEST_VERSION = "glucobite-research-export-manifest-v1"
REQUIRED_CONSENT_PURPOSE = "model_training"
REQUIRED_CONSENT_STATUS = "granted"
#: ⚖️ Výchozí (majitel může vetovat): export starší než 30 dní se nečte —
#: nemohl vidět odvolání souhlasu, které přišlo po něm. Řešení = nový export.
MAX_EXPORT_AGE = timedelta(days=30)
#: Tolerance hodin mezi strojem, kde export vznikl, a strojem, kde běží výzkum.
CLOCK_SKEW = timedelta(minutes=10)
#: Kontrola souhlasu musí proběhnout zhruba zároveň s exportem (tentýž postup).
CONSENT_CHECK_WINDOW = timedelta(hours=24)
#: Hlavička musí popisovat PRÁVĚ účty, jejichž data export nese — souhlas
#: ověřený u jiného účtu nic nedokládá o datech, která ve složce skutečně leží.
#: ⭐ F0 skupina D — majitel 3. 11. 2026 „ano": které účty to jsou, ⛔ není
#: natvrdo v kódu (dřív pevně „uživatel 1"), ale v proměnné prostředí
#: ``PERSONAL_EXPORT_USER_IDS`` (čísla účtů oddělená čárkou, např. ``1`` nebo
#: ``1,7``). Výchozí = NIKDO ⇒ export se nečte a hláška řekne proč (DK11).
#: ⚠️ Čte se z prostředí (``os.environ``), ⛔ ne přes ``config.Settings``:
#: výzkumné skripty běží i mimo server (runbook: z kořene repa na PC) a
#: ``Settings`` by bez JWT_SECRET_KEY / DATABASE_URL vůbec nenaběhl.
#: Majitel ji nastaví PŘED nasazením / během výzkumu (vzor VV-S3) — `.env.example`.
PERSONAL_EXPORT_USER_IDS_ENV = "PERSONAL_EXPORT_USER_IDS"


def personal_export_user_ids(environ: Mapping[str, str] | None = None) -> frozenset[int]:
    """Účty, jejichž data osobní export nese (z ``PERSONAL_EXPORT_USER_IDS``).

    Prázdné / nenastavené = ``frozenset()`` (nikdo). Neplatná položka ⇒
    :class:`ValueError` (⛔ tiše ji vynechat — chybějící ≠ 0, DK11).
    """
    raw = (os.environ if environ is None else environ).get(PERSONAL_EXPORT_USER_IDS_ENV, "")
    ids: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit() or int(part) <= 0:
            raise ValueError(
                f"{PERSONAL_EXPORT_USER_IDS_ENV} obsahuje neplatné číslo účtu {part!r} "
                "(čekám kladná celá čísla oddělená čárkou, např. 1 nebo 1,7)"
            )
        ids.add(int(part))
    return frozenset(ids)

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_RUNBOOK = "docs/MODEL-B-M0-DATA-EXPORT-RUNBOOK.md (sekce „Hlavička exportu“)"


class ResearchExportManifestError(ValueError):
    """Osobní výzkumný export nemá platnou hlavičku ⇒ data se nesmí číst."""


def _fail(export_dir: Path, reason: str) -> ResearchExportManifestError:
    return ResearchExportManifestError(
        f"⛔ O147: osobní výzkumný export „{export_dir}“ se NEČTE — {reason}. "
        f"Bez platné hlavičky {MANIFEST_FILENAME} (datum vytvoření + potvrzený "
        f"souhlas {REQUIRED_CONSENT_PURPOSE} + žádný potlačený účet) se výzkum "
        f"zastaví. Vyrob export znovu podle {_RUNBOOK}."
    )


def export_dir_has_data(export_dir: Path) -> bool:
    """Leží ve složce aspoň jeden ``*.csv``? (M0 umí běžet i bez osobního exportu.)"""
    return export_dir.is_dir() and any(export_dir.glob("*.csv"))


def _parse_aware(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _check_subject(export_dir: Path, index: int, subject: Any, created_at: datetime) -> int:
    label = f"subjects[{index}]"
    if not isinstance(subject, Mapping):
        raise _fail(export_dir, f"{label} není objekt")
    user_id = subject.get("user_id")
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise _fail(export_dir, f"{label}.user_id chybí nebo není kladné celé číslo")
    label = f"účet user_id={user_id}"
    purpose = subject.get("consent_purpose")
    if purpose != REQUIRED_CONSENT_PURPOSE:
        raise _fail(
            export_dir,
            f"{label}: consent_purpose je {purpose!r}, musí být "
            f"{REQUIRED_CONSENT_PURPOSE!r}",
        )
    status = subject.get("consent_status")
    if status != REQUIRED_CONSENT_STATUS:
        raise _fail(
            export_dir,
            f"{label}: souhlas {REQUIRED_CONSENT_PURPOSE} není udělen "
            f"(consent_status={status!r}; odvolaný / neudělený / neznámý ⇒ jeho "
            "data do výzkumu nesmí)",
        )
    checked_at = _parse_aware(subject.get("consent_checked_at"))
    if checked_at is None:
        raise _fail(
            export_dir,
            f"{label}: chybí consent_checked_at (kdy se souhlas ověřil, ISO 8601 "
            "s časovou zónou)",
        )
    if abs(checked_at - created_at) > CONSENT_CHECK_WINDOW:
        raise _fail(
            export_dir,
            f"{label}: souhlas se ověřil {checked_at.isoformat()}, ale export "
            f"vznikl {created_at.isoformat()} — kontrola souhlasu musí proběhnout "
            "spolu s exportem",
        )
    suppressed = subject.get("training_suppressed")
    if suppressed is None:
        raise _fail(
            export_dir,
            f"{label}: training_suppressed je neznámé (null) — nejde doložit, že "
            "účet není v deníku odvolání (training_suppressions); neznámo ≠ ne",
        )
    if suppressed is not False:
        raise _fail(
            export_dir,
            f"{label}: účet je potlačený pro trénink (training_suppressed="
            f"{suppressed!r}) ⇒ jeho data do výzkumu nesmí",
        )
    return user_id


def require_personal_export_manifest(
    export_dir: Path,
    *,
    expected_schema_version: str = PERSONAL_EXPORT_SCHEMA_VERSION,
    now: datetime | None = None,
    max_age: timedelta = MAX_EXPORT_AGE,
    expected_user_ids: frozenset[int] | None = None,
) -> dict:
    """Ověř hlavičku osobního exportu; jinak :class:`ResearchExportManifestError`.

    Volá se v ``main()`` každého výzkumného skriptu, který čte osobní export,
    ⭐ PŘED jakýmkoli čtením CSV. Vrací krátký souhrn (bez osobních údajů)
    pro případné zapsání do reportu.
    """
    export_dir = Path(export_dir)
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if expected_user_ids is None:
        try:
            expected_user_ids = personal_export_user_ids()
        except ValueError as exc:
            raise _fail(export_dir, str(exc)) from exc
    if not expected_user_ids:
        raise _fail(
            export_dir,
            f"není nastavené {PERSONAL_EXPORT_USER_IDS_ENV} (čísla účtů, jejichž "
            "data export nese) ⇒ nevím, čí data ve složce leží",
        )
    if not export_dir.is_dir():
        raise _fail(export_dir, "složka exportu neexistuje")
    manifest_path = export_dir / MANIFEST_FILENAME
    if not manifest_path.is_file():
        raise _fail(export_dir, f"chybí hlavička {MANIFEST_FILENAME}")
    raw = manifest_path.read_bytes()
    try:
        manifest = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _fail(export_dir, f"{MANIFEST_FILENAME} není platný JSON ({exc})") from exc
    if not isinstance(manifest, Mapping):
        raise _fail(export_dir, f"{MANIFEST_FILENAME} musí být JSON objekt")

    version = manifest.get("manifest_version")
    if version != MANIFEST_VERSION:
        raise _fail(
            export_dir,
            f"manifest_version je {version!r}, čekám {MANIFEST_VERSION!r}",
        )
    schema = manifest.get("export_schema_version")
    if schema != expected_schema_version:
        raise _fail(
            export_dir,
            f"export_schema_version je {schema!r}, čekám {expected_schema_version!r}",
        )

    created_at = _parse_aware(manifest.get("created_at"))
    if created_at is None:
        raise _fail(
            export_dir,
            "chybí datum vytvoření created_at (ISO 8601 s časovou zónou, např. "
            "2026-10-01T08:00:00Z)",
        )
    if created_at > now_utc + CLOCK_SKEW:
        raise _fail(export_dir, f"created_at {created_at.isoformat()} je v budoucnosti")
    age = now_utc - created_at
    if age > max_age:
        raise _fail(
            export_dir,
            f"export je starý {age.days} dní (limit {max_age.days}) — nemohl "
            "vidět pozdější odvolání souhlasu",
        )

    subjects = manifest.get("subjects")
    if not isinstance(subjects, list) or not subjects:
        raise _fail(export_dir, "chybí seznam subjects (komu data patří a jaký má souhlas)")
    user_ids = [
        _check_subject(export_dir, index, subject, created_at)
        for index, subject in enumerate(subjects)
    ]
    if len(set(user_ids)) != len(user_ids):
        raise _fail(export_dir, "subjects obsahuje stejný účet víckrát")
    if set(user_ids) != set(expected_user_ids):
        raise _fail(
            export_dir,
            f"subjects popisuje účty {sorted(user_ids)}, ale export obsahuje data "
            f"účtů {sorted(expected_user_ids)} — souhlas musí být ověřený u "
            "účtu, jehož data ve složce leží",
        )

    files = manifest.get("files")
    if not isinstance(files, Mapping) or not files:
        raise _fail(export_dir, "chybí files (SHA-256 každého CSV v exportu)")
    present = sorted(path.name for path in export_dir.glob("*.csv"))
    unlisted = sorted(set(present) - set(files))
    if unlisted:
        raise _fail(
            export_dir,
            "ve složce jsou CSV, která hlavička nezná: " + ", ".join(unlisted),
        )
    for name in sorted(files):
        expected = files[name]
        if not isinstance(name, str) or "/" in name or "\\" in name or not name.endswith(".csv"):
            raise _fail(export_dir, f"files obsahuje neplatné jméno {name!r}")
        if not isinstance(expected, str) or not _SHA256_RE.match(expected):
            raise _fail(export_dir, f"files[{name!r}] není ve tvaru sha256:<64 hex>")
        path = export_dir / name
        if not path.is_file():
            raise _fail(export_dir, f"hlavička uvádí {name}, ale soubor chybí")
        if _file_sha256(path) != expected:
            raise _fail(
                export_dir,
                f"{name} neodpovídá otisku v hlavičce (soubor byl po exportu změněn "
                "nebo patří k jinému exportu)",
            )

    return {
        "manifest_version": MANIFEST_VERSION,
        "manifest_sha256": f"sha256:{sha256(raw).hexdigest()}",
        "export_created_at": created_at.isoformat().replace("+00:00", "Z"),
        "export_age_days": age.days,
        "subject_count": len(user_ids),
        "file_count": len(files),
        "consent_purpose": REQUIRED_CONSENT_PURPOSE,
    }
