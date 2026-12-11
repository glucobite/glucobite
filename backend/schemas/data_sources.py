"""Kontrakt ``/api/v1/data-sources`` — ZÁMĚR uživatele u wearable zdrojů.

⭐ Tenhle soubor je jen TVAR dat. Pravidla (které klíče existují, které
záměry jsou platné, kdo smí co zapsat) bydlí v
``services/wearable_source_registry.py`` a vymáhá je router — ⛔ tady se
žádný seznam zdrojů ani záměrů neopisuje (pravidlo rozšiřitelnosti registru:
nový wearable = jeden záznam v registru, ⛔ ne hledání dalších míst).

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA. Odpověď nese jen stavy zdrojů („funguje / neteče /
nepoužívám"), ⛔ žádnou hodnotu tepu, spánku, glykémie. Stejně jako
``schemas/monitor_heartbeat.py``: v tomhle modulu není jediné ``float`` pole
a ať to tak zůstane — je to strukturální pojistka, ne kázeň recenzenta.

⭐ Vstup má ``extra="forbid"`` (projektová konvence pro kontrakty z mobilu):
neznámé pole = 422, ⛔ ne tiché zahození. Kdyby novější APK poslalo pole,
které server nezná, chceme to vědět hned, ne po měsíci z logů.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, List, Optional

from pydantic import BaseModel, ConfigDict, Field

#: Strop na jeden PUT. Registr má dnes 3 zdroje; 32 je bezpečná rezerva pro
#: budoucí wearables a zároveň brzda proti nesmyslně velkému tělu.
MAX_SOURCES_PER_REQUEST = 32

#: ``source_key`` je v DB ``VARCHAR(32)`` (``models/user_data_source.py``);
#: delší řetězec by stejně nemohl být platný klíč registru.
_KeyStr = Annotated[str, Field(min_length=1, max_length=32)]
#: ``intent`` / ``set_by`` jsou v DB ``VARCHAR(16)``.
_ShortStr = Annotated[str, Field(min_length=1, max_length=16)]


# ─────────────────────────────────────────────────────────────────── vstup ──
class DataSourceIntentIn(BaseModel):
    """Jeden záměr: „u zdroje ``key`` chci ``intent``".

    * ``key``    — klíč z registru (``oura`` / ``garmin`` / ``health_connect`` …).
                   Validuje router přes ``is_valid_source_key()`` → 422 se
                   seznamem povolených klíčů.
    * ``intent`` — ``use`` / ``dont_use`` / ``pause``. Validuje router přes
                   ``VALID_INTENTS`` → 422.
    * ``set_by`` — volitelné; ``None`` = server dosadí ``user``. Klient smí
                   poslat jen ``user`` / ``wizard``. ⛔ ``system`` z klienta =
                   422 — to je stav, který si smí nastavit jen backend sám
                   (odvozený záměr musí být viditelně označený jako odhad, a
                   to nemůže tvrdit klient).
    """

    model_config = ConfigDict(extra="forbid")

    key: _KeyStr
    intent: _ShortStr
    set_by: Optional[_ShortStr] = None


class DataSourcesPut(BaseModel):
    """Tělo ``PUT /data-sources``.

    ⭐ ČÁSTEČNÝ zápis: zapíší se JEN poslané klíče. Chybějící klíč ⛔ NEZNAMENÁ
    „smaž záměr" (viz komentář v routeru — 🪤 M3-003). Prázdný seznam je
    validní no-op (vrátí aktuální stav).
    """

    model_config = ConfigDict(extra="forbid")

    sources: List[DataSourceIntentIn] = Field(
        default_factory=list, max_length=MAX_SOURCES_PER_REQUEST
    )


# ─────────────────────────────────────────────────────────────────── výstup ──
class DataSourceOut(BaseModel):
    """Jeden zdroj tak, jak ho vidí mobil — registr + záměr + fakt + stav.

    ``intent`` / ``set_by`` / ``updated_at`` jsou ``None``, když se uživatel
    k tomuhle zdroji nikdy nevyjádřil (řádek v ``user_data_sources`` neexistuje).
    ⛔ Server nedoplňuje ``use`` — „nic neřekl" a „řekl používám" jsou dva
    různé stavy a pro studii/model má ten rozdíl význam.

    ``state`` ∈ ok · stale · never_arrived · pending · not_connected ·
    not_used · paused · unknown (rozhodovací strom v routeru).

    ``hint`` = rada z registru (``reconnect_hint``) — ⭐ JEN když je co řešit
    (``stale`` / ``never_arrived``), jinak ``None``. Rada u zdroje, který
    funguje, je šum a vycvičí uživatele rady ignorovat.

    🌐 ``hint_key`` — JAZYK RADY (2026-09-10, aditivní pole)
    ────────────────────────────────────────────────────────
    ``hint`` je věta natvrdo **česky** (registr ji nepřekládá — serverová
    i18n vrstva umí jen cs/en a slovenštinu mobil do profilu posílá jako
    ``en``). Anglicky/slovensky mluvící uživatel tedy v „Co s tím?" viděl
    češtinu. Řešení = **server posílá KLÍČ, mobil překládá**:

    * ``hint_key`` = stabilní klíč téže rady z registru
      (``WearableSourceSpec.reconnect_hint_key``, např. ``oura_open_app``).
      Mobil má text v ``mobile/lib/l10n/app_{cs,en,sk}.arb`` pod
      ``dataSourceHint<CamelCase(hint_key)>`` a ⭐ **preferuje klíč**.
    * ⭐ Kontrakt: ``hint_key`` je vyplněné **přesně tehdy**, když je vyplněné
      ``hint`` (tytéž stavy ``stale`` / ``never_arrived``); jinak obě ``None``.
      ⛔ Nikdy prázdný řetězec — „nepřišlo" a „přišlo prázdné" nesmí být
      dva stavy (registr ``hint_key_for`` to zaručuje).
    * ⛔ ``hint`` se NEMĚNÍ a NEPŘEKLÁDÁ: starší APK (≤ 1.3.0+5) ho ukazuje
      doslova a dostane byte-identicky totéž co před touhle změnou. Novější
      APK ho použije jako fallback, když ``hint_key`` nezná (wearable přidaný
      do registru dřív, než ho appka umí přeložit) nebo když nepřišel
      (starší server).
    * ⛔ Server podle jazyka NIC nerozhoduje — ``Accept-Language`` mobil
      neposílá a profil slovenštinu neumí; jediné místo, které jazyk
      uživatele opravdu zná, je mobil.

    🪤 DVA ČASY, KTERÉ SE PLETOU — ``since`` ⛔ NENÍ ``last_data_at`` (W-4, 2026-09-09):

    * ``since``        = **„od kdy to MÁM"** — kdy uživatel zdroj PŘIPOJIL
                         (vznik tokenu / spárování). Roste jen při novém
                         připojení. Správný pro ``pending`` („připojeno před
                         2 dny, čeká na první data") a ``never_arrived``.
    * ``last_data_at`` = **„kdy to naposledy něco POSLALO"** — kdy naposledy
                         DORAZILA data z toho zdroje (kotva čerstvosti z
                         registru: HR vzorek / konec spánku / minutový vzorek
                         Garminu). Správný pro „data chodí (před 3 min)" u
                         ``ok`` / ``stale``.

    Přesně tahle záměna se stala: mobil ukazoval ``since`` jako „data chodí
    (před X)" a uživatel s 200 dní starým tokenem a čerstvými daty viděl
    „před 200 dny". Server kotvu celou dobu znal a zahazoval ji.

    ``last_data_at`` je ``None``, když kotva není k dispozici: zdroj čerstvost
    neměří (Health Connect), kotva selhala, nikdy nic nedorazilo, nebo se
    pro tenhle stav nevykresluje (``not_connected``; u ``not_used`` /
    ``paused`` viz ``receiving_anyway`` níž). ⛔ NIKDY se nedopočítává
    z ničeho jiného — ``null`` je pravdivější než odhad.

    ⭐ ``receiving_anyway`` — ROZPOR „řekl nepoužívám, ale data CHODÍ" (G1, 2026-09-09)
    ────────────────────────────────────────────────────────────────────────────
    Zadání majitele doslova: *„chodí data z Garminu, ale máte vypnuté jejich
    používání"*. Je to rozpor mezi tím, co uživatel ŘEKL (``intent``), a tím,
    co se DĚJE (kotva čerstvosti). Pravidlo pozitivní detekce: pojistka hlídá
    STAV („odpovídá si to?"), ⛔ ne příznak selhání — a mlčet o rozporu by byla
    táž chyba jako dřív falešné poplachy, jen z druhé strany.

    Přesná definice (router ``derive_receiving_anyway``)::

        receiving_anyway = intent ∈ ('dont_use', 'pause')
                           AND last_data_at is not None
                           AND last_data_at > updated_at      # 🪤 klíčová podmínka
                           AND data jsou ČERSTVÁ (⛔ ne stale podle registru)

    ⭐ Na co se mobil může spolehnout:

    * ``receiving_anyway`` je ``False`` u KAŽDÉHO zdroje se ``state`` ∉
      {``not_used``, ``paused``} — u používaného zdroje rozpor nedává smysl.
    * ``state`` je i při rozporu pořád PŘESNĚ ``not_used`` / ``paused``.
      ⛔ Žádný nový stav — je to doplňková informace k témuž stavu, ⛔ ne stav
      sám (jinak kombinatorický výbuch a rozbitá doktrína tří stavů).
    * ``last_data_at`` u ``not_used`` / ``paused``:
        - ``receiving_anyway=True``  ⇒ VYPLNĚNO (mobil píše „naposledy před X"),
        - ``receiving_anyway=False`` ⇒ ``null`` (mobil ho tam nekreslí a nemá
          se čemu divit — v DB klidně leží data z doby PŘED volbou).
    * Rozlišení textu ``pause`` („hodinky jsou zpátky, obnovit hlídání?") vs
      ``dont_use`` je NA MOBILU — server jen říká fakt.
    * ⛔ Rozpor NEVRACÍ zdroj do coverage / source-freshness / reportu a
      ``watch`` se NEMĚNÍ. Je to informace pro uživatele v appce, ⛔ ne důvod
      začít zase hlídat.
    * FAIL-SAFE: selhání výpočtu ⇒ ``False`` (falešné ticho < pád endpointu).
    """

    key: str
    label: str
    intent: Optional[str] = None
    set_by: Optional[str] = None
    updated_at: Optional[datetime] = None
    #: FAKT „je tu token / je spárováno". ``None`` = neumíme zjistit (Health Connect).
    connected: Optional[bool] = None
    state: str
    #: Kdy uživatel zdroj PŘIPOJIL (jen když to zdroj umí říct). 🪤 Ne „kdy
    #: naposledy přišla data" — na to je ``last_data_at``.
    since: Optional[datetime] = None
    #: ⭐ Kdy naposledy DORAZILA data z tohohle zdroje (kotva čerstvosti).
    #: ``None`` = kotva není k dispozici (viz docstring). Aditivní pole —
    #: starší APK ho ignoruje.
    last_data_at: Optional[datetime] = None
    #: ⭐ ROZPOR: uživatel řekl ``dont_use``/``pause``, ale data OD TÉ DOBY
    #: čerstvě chodí (definice v docstringu). Aditivní pole, default ``False``
    #: — starší APK ho ignoruje, novější ukáže „chodí data, ale máte vypnuté
    #: jejich používání". ⛔ Nikdy ``None`` — buď rozpor JE, nebo NENÍ.
    receiving_anyway: bool = False
    hint: Optional[str] = None
    #: 🌐 Stabilní klíč rady pro překlad na mobilu (viz docstring). Aditivní
    #: pole — vyplněné ⟺ ``hint`` je vyplněné; starší APK ho ignoruje.
    hint_key: Optional[str] = None


class DataSourcesResponse(BaseModel):
    """Odpověď GET i PUT (stejný tvar — mobil nemusí dělat druhý dotaz).

    ⭐ Pořadí ``sources`` = pořadí registru (``all_sources()``). Mobil ⛔ NEMÁ
    vlastní seznam zdrojů — tohle JE jeho registr.
    """

    sources: List[DataSourceOut]


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
