"""🚧 Parametrická routa nesmí stínit pojmenovanou podcestu.

CO SE STALO (2026-09-10)
------------------------
``/api/v1/meal-events/since`` vracelo **422 ``int_parsing``**, i když endpoint
existoval a byl v pořádku. Důvod: dva různé routery se **stejným prefixem**
``/meal-events``.

* ``routers/meal_events.py`` má ``GET /{event_id}`` (``event_id: int``),
* ``routers/meal_events_since.py`` má ``GET /since``,

a ``main.py`` registrovalo ten první dřív. FastAPI (Starlette) prochází routy
v **pořadí registrace** a bere PRVNÍ, jejíž regulární výraz sedí —
``/{event_id}`` sedí i na ``/since``. Request tedy vůbec nedošel k té správné
funkci; Pydantic jen zkusil udělat ``int("since")`` a vrátil 422.

⚠️ PROČ TENHLE TEST, A NE JEN OPRAVA POŘADÍ
-------------------------------------------
Ta oprava je jediný přesunutý řádek v ``main.py``. Přesně takový řádek
příštímu člověku „uklidí" automatické seřazení importů, přeskládání sekce nebo
merge — a rozbije se **tiše**: aplikace naběhne, ``/docs`` obě routy poctivě
ukáže, a jediné, co se stane, je, že jeden endpoint začne vracet 422.
⛔ Tohle se nedá uhlídat očima. Proto se to kontroluje strojově, a **obecně** —
ne na jméno ``since``, ale na celou třídu chyby napříč všemi 200+ routami.

CO TEST TVRDÍ
-------------
Pro každou dvojici rout se SPOLEČNOU metodou platí: pokud regulární výraz
parametrické routy sedí i na doslovné cestě jiné routy, musí být ta doslovná
zaregistrovaná **dřív**. Jinak je zastíněná a nikdy se nezavolá.
"""
from __future__ import annotations

from fastapi.routing import APIRoute

from main import app


def _api_routes() -> list[APIRoute]:
    """Routy v POŘADÍ REGISTRACE — na tom pořadí celý test stojí."""
    return [r for r in app.routes if isinstance(r, APIRoute)]


def _shadowed() -> list[str]:
    """Vrátí popis každé routy, kterou nějaká dřívější parametrická spolkne."""
    routes = _api_routes()
    problems: list[str] = []

    for i, dynamic in enumerate(routes):
        if "{" not in dynamic.path:
            continue  # bez parametru nemůže nic stínit
        for j, literal in enumerate(routes[i + 1:], start=i + 1):
            if literal.path == dynamic.path:
                continue
            # Bez sdílené HTTP metody se nestíní (GET /{id} nesahá na POST).
            if not (set(literal.methods) & set(dynamic.methods)):
                continue
            # ⭐ Jádro: sedí regulární výraz parametrické routy na cestu té
            #    pozdější? Pak se pozdější nikdy nezavolá.
            if dynamic.path_regex.fullmatch(literal.path):
                problems.append(
                    f"{sorted(literal.methods)} {literal.path} (#{j}) je zastíněná "
                    f"routou {sorted(dynamic.methods)} {dynamic.path} (#{i}) — "
                    f"zaregistruj ji PŘED ni"
                )
    return problems


def test_no_route_is_shadowed_by_an_earlier_path_parameter() -> None:
    """⭐ Žádná routa se nesmí stát nedosažitelnou kvůli pořadí registrace."""
    problems = _shadowed()
    assert not problems, "Zastíněné routy:\n  " + "\n  ".join(problems)


def test_meal_events_since_is_not_shadowed_by_event_id() -> None:
    """Konkrétní regrese, ze které obecné pravidlo výš vzniklo.

    ⭐ Schválně se tu hledá routa podle cesty, ⛔ ne podle importovaného
    routeru: kdyby ``main.py`` ``meal_events_since_router`` přestalo
    registrovat úplně, tenhle test to musí odchytit taky.
    """
    routes = _api_routes()
    paths = [r.path for r in routes]
    assert "/api/v1/meal-events/since" in paths, (
        "endpoint /meal-events/since se vůbec nezaregistroval"
    )
    since_at = paths.index("/api/v1/meal-events/since")
    by_id_at = paths.index("/api/v1/meal-events/{event_id}")
    assert since_at < by_id_at, (
        "/meal-events/since je registrované AŽ ZA /meal-events/{event_id} → "
        "FastAPI ho spolkne a endpoint vrací 422 int_parsing"
    )


async def test_meal_events_since_really_answers(client, auth_headers) -> None:
    """⭐ Pozitivní detekce: statická kontrola pořadí je hezká, ale rozhoduje,
    co endpoint doopravdy vrátí. 422 = zase se stíní."""
    response = await client.get(
        "/api/v1/meal-events/since",
        params={"timestamp": "2020-01-01T00:00:00+00:00"},
        headers=auth_headers,
    )
    assert response.status_code != 422, (
        f"/meal-events/since vrátilo 422 — routa je zastíněná: {response.text}"
    )
    assert response.status_code == 200
