"""Hlavička ``X-App-Version`` — konečně ji někdo čte (2026-09-02).

CO TO ŘEŠÍ
----------
Mobilní appka posílá ``X-App-Version`` na **každý** request
(``mobile/lib/data/remote/interceptors/auth_interceptor.dart:42-46``), ale
v celém ``backend/`` bylo do dneška **0 výskytů** toho řetězce — hlavička
cestovala po síti a v serveru se zahodila (příručka 40, kapitola 1.5, „pět
mrtvých kanálů", nález #1).

Praktický dopad: když tester napíše „nefunguje mi to" a v logu je 500,
⛔ **nešlo zjistit, z jakého APK ta chyba přišla**. Verze APK sice je v dohledu
(heartbeat), ale ta říká, co má telefon **teď** — ne co měl ve chvíli chyby,
a heartbeat chodí nejvýš 1× za 30 min.

⭐ NEJMENŠÍ UŽITEČNÁ VARIANTA — a co se ⛔ VĚDOMĚ NEDĚLÁ
-------------------------------------------------------
* ⛔ **Žádný nový middleware.** Hlavička se čte **jen v chybových handlerech**
  (``main.py``), tedy na cestě, která se prochází ⛔ jen když už se něco
  pokazilo. Horká cesta (CGM tik, alarmy, bolusová kalkulačka) o tomhle
  modulu neví.
* ⛔ **Žádný zápis do DB per request.** Verze jde do **log line** (a odtud
  structlog processorem do kontextu ``app_error_log`` — jednoho řádku
  na *druh* chyby, ne na request).
* ⛔ **Žádné rozhodování podle verze.** Tenhle modul nic nepovoluje ani
  neodmítá. Závazné rozhodnutí majitele zní **VAROVAT, NIKDY NEBLOKOVAT**
  (příručka 40, kapitola 0.1): *alarm nesmí zmlknout kvůli číslu verze.*
  ⛔ Kdo sem někdy přidá `if version < X: raise HTTPException`, poruší ho.

⭐ FAIL-OPEN (celá podstata modulu)
-----------------------------------
Funkce ⛔ **nikdy nevyhazují výjimku** a ⛔ nikdy nevrací nic jiného než
``str`` nebo ``None``:

* hlavička chybí → ``None``;
* hlavička je prázdná / delší než strop / nesmyslná → ``None``;
* ``request`` je ``None`` nebo nemá ``.headers`` → ``None``.

⇒ Chybějící nebo podvržená hodnota **nemůže odmítnout jediný request**. Zavolat
se to dá i uvnitř ``except`` bloku, aniž by to ten blok shodilo.

⚠️ HODNOTA JE OD KLIENTA, TEDY NEDŮVĚRYHODNÁ
--------------------------------------------
Kdokoli může poslat ``X-App-Version: cokoliv``. Proto:

* projde **allowlist regexem** (jen číslice, tečky, ``+``, krátký ``-suffix``);
  cokoli mimo tvar semveru se zahodí celé, ⛔ neořezává se „na to hezké";
* je tvrdý strop délky **před** regexem, aby dlouhý vstup nestál čas;
* výsledek je čistě **diagnostický údaj**, ⛔ nikdy autorizační.

Tvar odpovídá tomu, co appka reálně posílá: ``1.0.1``, ``1.0.1+2``
a v debug buildu ``1.0.1+2-dev`` (``AppBuildInfo.display``).
"""
from __future__ import annotations

import re
from typing import Any, Optional

#: Jméno hlavičky. HTTP hlavičky jsou case-insensitive; Starlette/FastAPI
#: hledá v ``request.headers`` bez ohledu na velikost písmen.
HEADER_NAME = "x-app-version"

#: Strop na SYROVÝ vstup. Nejdelší legitimní hodnota (``9999.9999.9999+9999999
#: -abcdefghijkl``) se vejde pohodlně; cokoli delší je nesmysl nebo pokus.
MAX_RAW_LENGTH = 40

#: ⛔ ALLOWLIST, ne denylist. ``1`` · ``1.0`` · ``1.0.1`` · ``1.0.1+2`` ·
#: ``1.0.1+2-dev``. Nic jiného neprojde — ani mezera, ani uvozovka.
_SEMVER_LIKE = re.compile(
    r"^\d{1,4}(?:\.\d{1,4}){0,2}(?:\+\d{1,7})?(?:-[A-Za-z0-9]{1,12})?$"
)


def parse_app_version(raw: Any) -> Optional[str]:
    """Syrová hodnota hlavičky → bezpečný řetězec, nebo ``None``.

    ⛔ Nikdy nevyhazuje. ⛔ Nikdy nevrací prázdný řetězec (nullable pole mají
    zůstat prázdná, ne obsahovat ``""``).
    """
    try:
        if not isinstance(raw, str):
            return None
        value = raw.strip()
        if not value or len(value) > MAX_RAW_LENGTH:
            return None
        return value if _SEMVER_LIKE.match(value) else None
    except Exception:  # pragma: no cover — diagnostika nesmí být důvod pádu
        return None


def app_version_from_request(request: Any) -> Optional[str]:
    """``X-App-Version`` z requestu, fail-open.

    ⭐ Snese i ``request=None`` — chybové handlery se volají i ve stavech, kdy
    request objekt nemusí být kompletní, a diagnostický údaj ⛔ nesmí být důvod,
    proč se chybová hláška ztratí.
    """
    try:
        headers = getattr(request, "headers", None)
        if headers is None:
            return None
        return parse_app_version(headers.get(HEADER_NAME))
    except Exception:  # pragma: no cover — viz výše
        return None


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
