"""INCIDENT-PORTION #5 (2026-07-31): česká, akční hláška pro KAŽDOU validační chybu.

PROČ TAHLE VRSTVA VŮBEC EXISTUJE
--------------------------------
Chyby, které vzniknou na ``Field(...)`` v Pydantic modelu (``ge``, ``le``,
``min_length``, špatný typ, chybějící pole), vzniknou JEŠTĚ PŘED vstupem do
handleru. Nedostanou se tedy k žádné z pečlivě napsaných českých hlášek uvnitř
routeru a FastAPI je vrátí jako anglickou technickou větu
(„Input should be less than or equal to 100"). Mobil z toho udělá
„Chyba serveru (422). Zkuste to znovu." a uživatel nemá ŽÁDNOU informaci o tom,
co má opravit — přesně tohle se stalo u položky „Chocolate" (300 g, jednotka g).

Modul proto překládá surové Pydantic chyby (``exc.errors()``) na větu, která
říká:
  1. CO je špatně (které pole a jaký druh problému),
  2. JAKÁ HODNOTA přišla,
  3. JAKÁ JE MEZ,
  4. CO MÁ UŽIVATEL UDĚLAT,
  5. a stručně PROČ se to vůbec hlídá (edukace — přání majitele).

Zároveň vrací STROJOVĚ ČITELNÉ položky (``field``, ``constraint``, ``limit``),
aby si klient mohl zachovat vlastní chování a nemusel parsovat text.

Vlastní validátory (``field_validator``) mají přednost: jejich text už je česky
a ví o doméně víc než tenhle obecný překladač. Poznají se podle toho, že jejich
``type`` není žádný ze zabudovaných Pydantic kódů (``PydanticCustomError``),
nebo je to ``value_error``.

Modul je ZÁMĚRNĚ bez závislostí na FastAPI/Pydantic — je čistě funkční a jde
testovat bez importu ``main`` (ten v starším interpretu spadne na
``routers/report_html.py``).
"""
from __future__ import annotations

import math
from typing import Any

# Delší hodnotu do hlášky necpeme — vstup může být megabajtový řetězec.
MAX_VALUE_CHARS = 80

# Společný edukační dovětek. Majitel klade důraz na to, aby uživatel chápal
# PRINCIP, ne jen viděl chybu.
WHY_SUFFIX = (
    "Proč se to hlídá: z těchhle čísel se počítá dávka inzulinu, takže překlep "
    "v zadání se rovnou promítne do dávky."
)

# Lidský název pole. Klíč = poslední prvek `loc` (jméno pole v těle requestu).
FIELD_LABELS: dict[str, str] = {
    "portions": "Množství porce",
    "portion_unit": "Jednotka porce",
    "meal_id": "ID jídla",
    "carbs_grams": "Sacharidy",
    "current_cgm": "Aktuální glykémie",
    "current_cgm_timestamp": "Čas měření glykémie",
    "cgm_fresh": "Příznak čerstvosti CGM",
    "current_iob": "Aktivní inzulin (IOB)",
    "current_trend": "Trend glykémie",
    "current_trend_rate": "Rychlost trendu",
    "client_unsynced_iob": "Nesynchronizovaný inzulin z mobilu",
    "client_dose_count_5h": "Počet dávek za 5 h",
    "client_max_dose_ts": "Čas poslední dávky",
    "suggestion_id": "ID doporučení",
    "actual_dose": "Podaná dávka",
    "meal_event_id": "ID záznamu jídla",
}

# Co má uživatel udělat + proč to tak je (edukace k danému poli).
FIELD_ACTIONS: dict[str, str] = {
    "portions": (
        "Zkontrolujte u jídla v katalogu jednotku a velikost běžné porce. "
        "Množství se zadává v jednotce toho jídla: u „g\"/„ml\" je to ABSOLUTNÍ "
        "množství (300 g čokolády = 300), u „ks\"/„porce\" POČET kusů (2 rohlíky = 2). "
        "Kalkulačka z toho počítá POMĚR k vaší běžné porci — ne počet porcí —, "
        "takže „100 g\" nikdy neznamená 100 porcí."
    ),
    "carbs_grams": (
        "Zkontrolujte u jídla gramáž sacharidů a zadanou porci. Z gramů sacharidů "
        "se přes ICR (kolik gramů sacharidů pokryje 1 jednotka inzulinu) počítá "
        "jídelní dávka."
    ),
    "current_cgm": (
        "Zadejte aktuální glykémii v mmol/L. Hodnota mimo rozsah 1–30 mmol/L není "
        "klinický údaj, ale porucha senzoru nebo překlep."
    ),
    "current_iob": (
        "IOB je inzulin, který vám z předchozích dávek ještě působí. Nikdy není "
        "záporný — odečítá se od doporučené dávky, takže záporná hodnota by dávku "
        "naopak ZVÝŠILA."
    ),
    "current_cgm_timestamp": (
        "Pošlete čas měření včetně časové zóny (ISO 8601, např. "
        "2026-07-31T08:35:00+02:00). Bez zóny nelze určit stáří čtení a kalkulačka "
        "nemůže poznat, jestli glykémie ještě platí."
    ),
    "meal_id": (
        "Vyberte jídlo z katalogu znovu. ID 0 znamená položku bez serverového "
        "záznamu (čárový kód), záporné ID neexistuje."
    ),
    "actual_dose": (
        "Zadejte skutečně podanou dávku v jednotkách inzulinu (U)."
    ),
}

GENERIC_ACTION = "Zkontrolujte zadanou hodnotu a zkuste to znovu."

# Zabudované Pydantic v2 kódy chyb, které umíme přeložit. Cokoli mimo tenhle
# seznam považujeme za VLASTNÍ chybu z `field_validator` / `PydanticCustomError`
# (ta už je česky) a její text použijeme rovnou.
_LIMIT_KEYS = (
    "ge", "gt", "le", "lt", "min_length", "max_length",
    "multiple_of", "max_digits", "decimal_places",
)


def field_label(field: str) -> str:
    return FIELD_LABELS.get(field, f"Pole „{field}\"" if field else "Vstup")


def field_action(field: str) -> str:
    return FIELD_ACTIONS.get(field, GENERIC_ACTION)


def _fmt_number(value: Any) -> str:
    """Číslo bez zbytečné desetinné nuly (5000.0 → „5000")."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(number) or math.isinf(number):
        return str(value)
    if number == int(number) and abs(number) < 1e15:
        return str(int(number))
    return f"{number:g}"


def _znaky(count: Any) -> str:
    """Česká shoda podstatného jména s číslovkou (1 znak / 3 znaky / 5 znaků)."""
    try:
        number = int(count)
    except (TypeError, ValueError):
        return "znaků"
    if number == 1:
        return "znak"
    if 2 <= number <= 4:
        return "znaky"
    return "znaků"


def format_value(value: Any) -> str:
    """Bezpečná, krátká reprezentace toho, CO uživatel poslal."""
    if value is None:
        return "nic (chybí)"
    if isinstance(value, bool):
        return "ano" if value else "ne"
    if isinstance(value, (int, float)):
        return _fmt_number(value)
    text = str(value)
    if len(text) > MAX_VALUE_CHARS:
        text = text[:MAX_VALUE_CHARS] + "…"
    return f"„{text}\"" if text else "prázdná hodnota"


def jsonable(value: Any) -> Any:
    """JSON-bezpečná varianta hodnoty (NaN/inf i objekty → text)."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    return str(value)


def error_field(err: dict) -> str:
    """Jméno pole z `loc`; „body"/„query" prefixy se přeskakují."""
    loc = err.get("loc") or ()
    parts = [str(p) for p in loc if str(p) not in {"body", "query", "path", "header"}]
    return ".".join(parts) if parts else ""


def error_limit(err: dict) -> Any:
    """Mez, o kterou vstup zavadil (z `ctx`), nebo None."""
    ctx = err.get("ctx")
    if not isinstance(ctx, dict):
        return None
    for key in _LIMIT_KEYS:
        if key in ctx:
            return ctx[key]
    if "limit" in ctx:
        return ctx["limit"]
    return None


def _builtin_problem(err: dict, value_text: str) -> str | None:
    """Česká věta „co je špatně" pro ZABUDOVANÉ Pydantic chyby.

    ``None`` = tenhle kód neznáme → jde nejspíš o naši vlastní (už českou)
    hlášku, kterou nemá smysl přepisovat.
    """
    etype = err.get("type")
    ctx = err.get("ctx") if isinstance(err.get("ctx"), dict) else {}

    def limit(key: str) -> str:
        return _fmt_number(ctx.get(key))

    if etype == "missing":
        return "údaj v požadavku úplně chybí."
    if etype == "greater_than":
        return f"hodnota {value_text} musí být větší než {limit('gt')}."
    if etype == "greater_than_equal":
        return (
            f"hodnota {value_text} je pod povoleným minimem {limit('ge')}."
        )
    if etype == "less_than":
        return f"hodnota {value_text} musí být menší než {limit('lt')}."
    if etype == "less_than_equal":
        return (
            f"hodnota {value_text} překračuje povolené maximum {limit('le')}."
        )
    if etype == "multiple_of":
        return f"hodnota {value_text} musí být násobkem {limit('multiple_of')}."
    if etype == "finite_number":
        return f"hodnota {value_text} musí být konečné číslo."
    if etype in {
        "float_parsing", "float_type", "int_parsing", "int_type",
        "decimal_parsing", "decimal_type",
    }:
        return f"hodnota {value_text} není platné číslo."
    if etype in {"int_from_float", "int_parsing_size"}:
        return f"hodnota {value_text} musí být celé číslo."
    if etype in {"bool_parsing", "bool_type"}:
        return f"hodnota {value_text} musí být ano/ne (true/false)."
    if etype in {"string_type", "string_pattern_mismatch"}:
        return f"hodnota {value_text} nemá povolený formát textu."
    if etype == "string_too_short":
        return (
            f"zadaný text ({value_text}) je kratší než povolené minimum "
            f"{limit('min_length')} {_znaky(ctx.get('min_length'))}."
        )
    if etype == "string_too_long":
        return (
            f"zadaný text ({value_text}) je delší než povolené maximum "
            f"{limit('max_length')} {_znaky(ctx.get('max_length'))}."
        )
    if etype in {
        "datetime_parsing", "datetime_type", "datetime_from_date_parsing",
        "date_parsing", "date_type", "time_parsing", "time_type",
    }:
        return (
            f"čas {value_text} není platné datum a čas "
            "(očekává se formát ISO 8601)."
        )
    if etype == "timezone_aware":
        return f"čas {value_text} nemá časovou zónu."
    if etype == "timezone_naive":
        return f"čas {value_text} nesmí mít časovou zónu."
    if etype in {"literal_error", "enum"}:
        expected = ctx.get("expected")
        return (
            f"hodnota {value_text} není z povolených možností"
            + (f" ({expected})." if expected else ".")
        )
    if etype == "extra_forbidden":
        return "tohle pole se sem posílat nemá."
    if etype in {
        "model_attributes_type", "dict_type", "list_type", "json_invalid",
        "json_type", "model_type",
    }:
        return "tělo požadavku nemá očekávaný tvar."
    if etype in {"value_error", "assertion_error"}:
        return None  # vlastní (česká) hláška — neprepisovat
    return None


def _own_message(err: dict) -> str:
    """Text vlastního validátoru; Pydantic před něj přidává „Value error, "."""
    msg = err.get("msg")
    if not isinstance(msg, str):
        return "Vstupní data nejsou validní."
    return msg.removeprefix("Value error, ").removeprefix("Assertion failed, ").strip()


# U těchhle chyb je ``input`` CELÉ tělo requestu (chybějící pole / špatný tvar).
# Vracet ho zpátky klientovi nemá smysl a zbytečně by se zdravotní data
# přeposílala v chybové odpovědi.
_WHOLE_BODY_INPUT_TYPES = frozenset({
    "missing", "model_attributes_type", "model_type", "dict_type",
    "json_invalid", "json_type", "list_type",
})


def describe_error(err: dict) -> dict:
    """Jedna Pydantic chyba → česká věta + strojově čitelné položky."""
    field = error_field(err)
    value = None if err.get("type") in _WHOLE_BODY_INPUT_TYPES else err.get("input")
    value_text = format_value(value)
    problem = _builtin_problem(err, value_text)

    if problem is None:
        # Vlastní validátor (`field_validator` / `PydanticCustomError`) — text
        # už je česky a přesnější, než co bychom vyrobili tady.
        message = _own_message(err)
    else:
        message = f"{field_label(field)}: {problem} {field_action(field)} {WHY_SUFFIX}"

    return {
        "message": " ".join(message.split()),
        "field": field or None,
        "constraint": err.get("type"),
        "value": jsonable(value),
        "limit": jsonable(error_limit(err)),
    }


def describe_validation_errors(errors: list[dict] | None) -> dict:
    """Celý `RequestValidationError` → jedna srozumitelná odpověď.

    Přednost má chyba z VLASTNÍHO validátoru (doménová hláška napsaná pro
    konkrétní klinický případ), teprve pak první chyba v pořadí. Když je chyb
    víc, na konec se přidá jejich počet — ať uživatel neopravuje jednu po druhé
    a netipuje, proč to pořád nejde.
    """
    if not errors:
        return {
            "message": "Vstupní data nejsou validní. " + GENERIC_ACTION,
            "field": None, "constraint": None, "value": None, "limit": None,
        }
    own = [
        e for e in errors
        if _builtin_problem(e, "") is None and isinstance(e.get("msg"), str)
    ]
    primary = own[0] if own else errors[0]
    described = describe_error(primary)
    if len(errors) > 1:
        described["message"] += (
            f" (Ve vstupu jsou i další chyby — celkem {len(errors)}; "
            "najdeš je v poli detail.)"
        )
    return described
