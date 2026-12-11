"""Small dependency-free server-side i18n layer (P-05).

Locale preference is deliberately centralised and deterministic:

1. an explicit locale supplied by a trusted caller,
2. a future ``profile.locale``/``preferred_locale`` field,
3. the request ``Accept-Language`` header,
4. Czech (the compatibility default).

Only Czech and English are supported in this pre-beta increment. Unsupported
or malformed values safely fall back to Czech.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from locales import cs, en

DEFAULT_LOCALE = "cs"
SUPPORTED_LOCALES = frozenset({"cs", "en"})

_CATALOGS = {"cs": cs.MESSAGES, "en": en.MESSAGES}
_REPORT_CATALOGS = {"cs": cs.REPORT_TEXTS, "en": en.REPORT_TEXTS}


def normalize_locale(value: str | None, default: str = DEFAULT_LOCALE) -> str:
    """Return a supported base language from a locale or Accept-Language value."""
    if not value:
        return default
    candidates: list[tuple[float, int, str]] = []
    for index, raw_item in enumerate(str(value).split(",")):
        parts = [part.strip() for part in raw_item.split(";")]
        tag = parts[0].replace("_", "-").lower()
        if not tag or tag == "*":
            continue
        quality = 1.0
        for parameter in parts[1:]:
            if parameter.lower().startswith("q="):
                try:
                    quality = float(parameter[2:])
                except ValueError:
                    quality = 0.0
        base = tag.split("-", 1)[0]
        # R8-B4 (KONTROLA-RUN8): prezdivka sk => cs i v Accept-Language (drive "sk,en;q=0.8" => en)
        base = _JAZYK_PROFILU_ALIASY.get(base, base)
        if quality > 0 and base in SUPPORTED_LOCALES:
            candidates.append((quality, -index, base))
    if not candidates:
        return default
    return max(candidates)[2]


#: ⭐ RUN8 B1 (5. 11. 2026, majitel „B1 a“): server slovensky neumí ⇒ pro
#: texty ze serveru slovenština ⇒ čeština. ⛔ ``SUPPORTED_LOCALES`` se nemění.
_JAZYK_PROFILU_ALIASY = {"sk": "cs"}


def jazyk_profilu(value: str | None) -> str | None:
    """Hodnota ``user_profiles.locale`` z jazyka klienta: cs / en, „sk“ ⇒ „cs“.

    Jiný / prázdný jazyk ⇒ None (server pak řeší Accept-Language, nakonec cs)."""
    if value is None:
        return None
    base = str(value).strip().lower().replace("_", "-").split("-", 1)[0]
    base = _JAZYK_PROFILU_ALIASY.get(base, base)
    return base if base in SUPPORTED_LOCALES else None


def resolve_locale(*, profile: Any = None, request: Any = None,
                   explicit: str | None = None) -> str:
    """Resolve locale without depending on FastAPI or ORM model definitions."""
    if explicit:
        return normalize_locale(explicit)
    if profile is not None:
        for attribute in ("locale", "preferred_locale", "language"):
            value = getattr(profile, attribute, None)
            if value:
                return normalize_locale(value)
    headers = getattr(request, "headers", None)
    if headers is not None:
        return normalize_locale(headers.get("accept-language"))
    return DEFAULT_LOCALE


@dataclass(frozen=True)
class Translator:
    locale: str = DEFAULT_LOCALE

    def __post_init__(self) -> None:
        object.__setattr__(self, "locale", normalize_locale(self.locale))

    def __call__(self, key: str, **values: Any) -> str:
        template = _CATALOGS[self.locale].get(key, _CATALOGS[DEFAULT_LOCALE].get(key))
        if template is None:
            raise KeyError(f"Unknown translation key: {key}")
        if self.locale == "cs" and key.startswith(DESETINNA_CARKA_PREFIXY):
            values = {k: _CeskeCislo(v) if _je_desetinne(v) else v
                      for k, v in values.items()}
        return template.format(**values)


#: ⭐ N10 (run5, 31. 10. 2026; majitel *„oprav VSECHNO“*): české texty korekce
#: (``korekce.*``, nález ``cs.py:227``) píšou desetinnou ČÁRKU („6,2 … 7,0"),
#: ⛔ ne tečku („6.2"). Mění se JEN zápis čísla v textu — hodnota,
#: zaokrouhlení i formát (``:.1f`` …) zůstávají. Angličtina beze změny.
#: ⭐ N10 dotažení (31. 10. 2026): i ``bolus.*`` (karta dávky, „4,0 U“) —
#: majitel na otázku „Desetinná čárka i na kartě dávky (4,0 U místo 4.0 U) —
#: v golden testech by se změnil jen zápis textu, čísla ne“: *„ano oboje ano“*.
#: Golden testy změněny JEN v očekávaném českém textu (tečka ⇒ čárka);
#: strojová čísla (JSON, ``limits``, ``breakdown``, logy) beze změny.
#: ⭐ RUN5-NAL-4 (3. 11. 2026, koordinátor run6 z nálezu mobilního agenta):
#: i ``report.*`` (26 klíčů s ``:.1f`` / ``:.2f`` — vzorce heatmapy
#: „{avg:.1f} mmol/L“, souvislosti „r={r:.2f}“, malé korekce „{average:.1f} U“).
#: Jen ZOBRAZENÍ textu reportu; ⛔ do výpočtu dávky ani IOB nic z toho nejde.
DESETINNA_CARKA_PREFIXY: tuple[str, ...] = ("korekce.", "bolus.", "report.")


def _je_desetinne(value: Any) -> bool:
    """Číslo (float / int, ⛔ bool / text) — ``{x:.1f}`` z int dá taky „2.0"."""
    return isinstance(value, (float, int)) and not isinstance(value, bool)


class _CeskeCislo:
    """Obal čísla pro ``str.format``: formát beze změny, ``.`` ⇒ ``,``."""

    __slots__ = ("_v",)

    def __init__(self, value: float) -> None:
        self._v = value

    def __format__(self, spec: str) -> str:
        return format(self._v, spec).replace(".", ",")

    def __str__(self) -> str:
        return format(self, "")


def translator(locale: str | None = None) -> Translator:
    return Translator(normalize_locale(locale))


def medical_text_version(locale: str | None = None) -> str:
    return en.MEDICAL_TEXT_VERSION if normalize_locale(locale) == "en" else cs.MEDICAL_TEXT_VERSION


_DIGIT_Z_DIGIT = re.compile(r"(\d(?:</[a-z]+>)?) z (?=(?:<[a-z]+[^<>]*>)?\d)")
#: ⭐ R-2 / R1-a (3. 11. 2026): „{n} dny z {m}“ ⇒ po překladu „3 days z 14“
#: (mezi číslicí a „z“ je přeložené slovo, ⛔ číslice). Mimo češtinu je holé
#: „␣z␣číslice“ za slovem / „×“ / „—“ / tagem vždy tahle předložka (strážce
#: `_czech_hits` ji teď hlídá: „1× z 1 assessable activities“, „— z 0 events“).
#: ⛔ „z-score“, „Hz“ apod. se nedotkne (mezera před i za „z“).
_WORD_Z_DIGIT = re.compile(r"(?<=\S) z (?=(?:<[a-z]+[^<>]*>)?\d)")
#: … a „z“ na začátku prvku (podtitulek karty: ``>z {n} udalosti s gramazi``).
_TAG_Z_DIGIT = re.compile(r"(?<=>)z (?=(?:<[a-z]+[^<>]*>)?\d)")


def _is_word_char(ch: str) -> bool:
    """Totéž co ``\\w`` v ``re`` pro ``str`` (Unicode alnum + podtržítko)."""
    return ch.isalnum() or ch == "_"


def _replace_fragment(text: str, old: str, new: str, *,
                      guard_start: bool, guard_end: bool,
                      letters_only: bool = False) -> str:
    """Nahradí ``old`` → ``new`` zleva doprava, bez překryvů.

    P3b (28. 9. 2026): pro jednoslovné fragmenty přesně stejná sémantika jako
    dřívější ``re.sub(r"(?<!\\w)" + re.escape(old) + r"(?!\\w)", new, text)``
    (hranice slova jen tam, kde fragment začíná/končí písmenem či číslicí),
    ale přes ``str.find`` — regex s lookbehindem na začátku nepoužije rychlé
    hledání literálu a s katalogem ~2 000 fragmentů trval anglický report ~4 s
    (teď ~0,4 s).
    ``new`` se vkládá doslova (re.sub by v něm interpretoval ``\\``; katalog
    žádné zpětné lomítko nemá — hlídá test).
    ``letters_only``: hranici tvoří jen písmeno (číslice/podtržítko ne).
    """
    blocks = str.isalpha if letters_only else _is_word_char
    if not guard_start and not guard_end:
        return text.replace(old, new)
    out: list[str] = []
    pos = 0
    start = text.find(old)
    n = len(old)
    while start != -1:
        end = start + n
        ok = True
        if guard_start and start > 0 and blocks(text[start - 1]):
            ok = False
        if ok and guard_end and end < len(text) and blocks(text[end]):
            ok = False
        if ok:
            out.append(text[pos:start])
            out.append(new)
            pos = end
            start = text.find(old, end)
        else:
            start = text.find(old, start + 1)
    if not out:
        return text
    out.append(text[pos:])
    return "".join(out)


def localize_report_html(markup: str, locale: str | None) -> str:
    """Translate legacy report markup while keeping Czech byte-for-byte stable.

    The report predates the i18n layer and is a very large, clinically reviewed
    template.  P-05 therefore treats the original Czech fragments as the source
    catalog and applies message-key replacements only for non-Czech output.  The
    explicit fast path is important: Czech is returned untouched, not rebuilt.
    """
    selected = normalize_locale(locale)
    if selected == DEFAULT_LOCALE:
        return markup
    source = _REPORT_CATALOGS[DEFAULT_LOCALE]
    target = _REPORT_CATALOGS[selected]
    translated = markup
    pairs = sorted(
        ((source[key], target[key]) for key in source.keys() & target.keys()),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )
    for old, new in pairs:
        # P3b (28. 9. 2026): katalog má ~1 500 fragmentů ⇒ levná předkontrola
        # podřetězcem. Sémantika beze změny: když ``old`` v textu není, regex
        # by stejně nic nenahradil (a identické páry nic nemění).
        if old == new or old not in translated:
            continue
        # Short legacy labels (e.g. ``dni``) must not rewrite substrings inside
        # longer words (``poslednich``). Longer punctuation-rich fragments keep
        # exact replacement semantics.
        # P3b: víceslovný fragment je statický kus šablony, který v renderu
        # často přímo navazuje na dosazené ČÍSLO (``{n}x pod 3,0``,
        # ``Report v{verze}``) ⇒ u něj hranici tvoří jen PÍSMENO (aby
        # „bez hypo“ nepřepsalo začátek „bez hypoglykemie“). Jednoslovné
        # fragmenty drží původní přísnou hranici ``\w``.
        single_word = not any(ch.isspace() for ch in old)
        translated = _replace_fragment(
            translated, old, new,
            guard_start=bool(old) and old[0].isalnum(),
            guard_end=bool(old) and old[-1].isalnum(),
            letters_only=not single_word,
        )
    # P3b: „{n} z {m}“ (4 z 20 příhod, 30 z 30 dnů) vzniká v šabloně z čísel
    # dosazených kolem předložky — pevný fragment to pokrýt nemůže. Mimo
    # češtinu je „číslice␣z␣číslice“ vždy tahle konstrukce (JS/CSS ji nemají).
    translated = _DIGIT_Z_DIGIT.sub(r"\1 of ", translated)
    translated = _WORD_Z_DIGIT.sub(" of ", translated)
    translated = _TAG_Z_DIGIT.sub("of ", translated)
    version_meta = (
        f'<meta name="glucobite-medical-text-version" '
        f'content="{medical_text_version(selected)}">'
    )
    return translated.replace("<head>", "<head>" + version_meta, 1)
