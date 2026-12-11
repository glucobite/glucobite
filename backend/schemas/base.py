"""Společný základ VSTUPNÍCH schémat — zákaz NaN / Infinity (2026-08-28).

PROČ
----
Pydantic v2 má ve výchozím stavu ``allow_inf_nan=True``. Python ``json.loads``
(a tedy i FastAPI) navíc přijímá nestandardní JSON literály ``Infinity``,
``-Infinity`` a ``NaN``. Kombinace znamenala, že šlo poslat::

    POST /api/v1/weight/  {"value": Infinity, ...}

Hodnota prošla validací, uložila se do sloupce ``double precision`` — a od té
chvíle KAŽDÉ následující ``GET /api/v1/sync/pull/v2`` skončilo chybou 500,
protože se ``Infinity`` nedá serializovat do JSON odpovědi. Uživatel si tím
NENÁVRATNĚ (z appky) rozbil synchronizaci a neměl jak to opravit — jediná
oprava je zásah do databáze.

Stejný jed umí projít i do klinických cest: ``NaN`` v jakémkoli čísle se šíří
dál (``NaN`` v součtu = ``NaN`` v celku) a všechna porovnání s ním jsou False,
takže ho žádná mez typu ``ge/le`` nezachytí.

JAK TO POUŽÍT
-------------
Každé schéma, které přijímá ČÍSLO OD KLIENTA, dědí z :class:`FiniteFloatModel`
místo z ``pydantic.BaseModel``. Nefinitní hodnota pak skončí jako 422, ne jako
zapsaný jed.

    class ReadingCreate(FiniteFloatModel):
        value: float

⚠️ ZÁMĚRNĚ JEN VSTUPY. Výstupní / „Read" modely necháváme na ``BaseModel``:
kdyby serveru vyšla ve statistice ``NaN`` (dělení nulou u prázdného okna),
``allow_inf_nan=False`` na výstupu by z toho udělalo 500 místo toho, aby
odpověď prošla. Vstup je místo, kde se jed zastavuje.

⚠️ ``model_config`` se v Pydantic v2 s rodičem MERGUJE, takže potomek smí mít
vlastní ``model_config = {"from_attributes": True}`` a ``allow_inf_nan=False``
mu zůstane.

Úplnost hlídá ``tests/test_finite_floats_2026_08.py`` — projde všechna schémata
načtená s aplikací a ověří, že vstupní modely s ``float`` polem jed odmítnou.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class FiniteFloatModel(BaseModel):
    """Vstupní schéma, které NEPŘIJME ``NaN`` / ``Infinity`` v žádném čísle."""

    model_config = ConfigDict(allow_inf_nan=False)
