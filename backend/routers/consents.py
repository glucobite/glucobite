"""Consent management (D-01) — per-user souhlasy se zpracováním dat.

GET  /api/v1/consents                    → stav souhlasu per účel (current_user)
POST /api/v1/consents                    → udělí souhlas {purpose, version, locale}
POST /api/v1/consents/{purpose}/revoke   → odvolá souhlas

Multi-user od začátku: vše přes Depends(get_current_user), scoping na
current_user.id. Účely se validují proti ConsentPurpose (neznámý → 422).
Tento router jen SPRAVUJE záznamy; skutečné gating (require_consent) je zatím
vypnuté (config.consent_enforced=False).
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.consent_purpose import ConsentPurpose
from models.user_consent import UserConsent
from routers.auth import get_current_user
from services.consent_katalog import (
    ma_text,
    nacti_katalog,
    ucely_bez_textu,
    verze_ucelu,
)
# ⭐ Jedno místo, které rozhoduje „jaký jazyk člověk doopravdy uvidí".
# ⚠️ Přejmenované při importu: `pouzity_locale` je tu jméno lokální proměnné
# už od 18. 9. a ⛔ dvě věci téhož jména v jednom souboru je past.
from services.consent_katalog import pouzity_locale as vybrany_locale
# ⚖️ Varianta C3 — co se člověku zastavilo po lhůtě (⏸️ default: nic).
from services.reconsent_stav import lhuta_prehled, zastavene_ucely
from services.consent_service import (
    ConsentService,
    ConsentVerificationError,
    OdvolaniVyzadujePotvrzeni,
    SouhlasBezTextu,
)
from services.integrations_disconnect import popis_dopadu

router = APIRouter(prefix="/consents", tags=["consents"])


# --------------------------------------------------------------------------- IO
class ConsentGrantRequest(BaseModel):
    purpose: ConsentPurpose
    # Verze consent textu, na kterou uživatel odsouhlasil (consent_versions.version).
    version: Optional[int] = Field(default=None, ge=1)
    locale: Optional[str] = Field(default="cs", max_length=10)
    # Volitelné — odkud přišel zápis ('mobile' | 'web'). Default 'api'.
    source: Optional[str] = Field(default=None, max_length=20)
    # Otisk textu, na který uživatel odsouhlasil — server ho ověří proti aktivní
    # consent_versions (test 7). Nepovinné; při neshodě → 409.
    text_hash: Optional[str] = Field(default=None, max_length=64)


class ConsentItem(BaseModel):
    purpose: str
    status: str
    version: Optional[int] = None
    #: ⚖️ Jazyk, o který klient **požádal** — ⛔ ne nutně ten, který viděl.
    locale: Optional[str] = None
    #: ⚖️🔴 Jazyk, ve kterém se text souhlasu člověku **skutečně zobrazil**
    #: (22. 9. 2026, migrace 0086). ⭐⭐ *Doklad o souhlasu musí říct, CO
    #: ČLOVĚK VIDĚL, ⛔ ne co si přál vidět.*
    #: ❔ ``None`` = **nevíme** (řádek je starší než 22. 9. 2026), ⛔ ne „cs".
    #: ⭐ Aditivní pole — starší klient ho nezná a ⛔ nic se mu tím nemění.
    shown_locale: Optional[str] = None
    granted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    # Test 8: True, když je aktivní verze textu novější než udělená (mobil má
    # vyžádat nový souhlas). Grant/revoke odpovědi ho nechávají False (default).
    needs_reconsent: bool = False
    # ⚖️ 18. 9. 2026: ⭐ POZITIVNÍ DETEKCE — ``True`` ⛔ jen když pro účel
    # **prokazatelně existuje text** (``services/consent_katalog``).
    # ⇒ Klient, který tu vidí ``false``, ten účel ⛔ **nesmí nabídnout**:
    # server by grant stejně odmítl (409 ``consent_text_missing``).
    # ⚠️ Default ``True`` ⛔ NENÍ: na grant/revoke odpovědích se dopočítává
    # (viz ``_row_to_item``), aby starý klient nedostal ❔ optimistickou lež.
    text_available: bool = False


class ZastavenyUcel(BaseModel):
    """⛔ Účel, který se přestal zpracovávat, protože uplynula lhůta.

    ⚠️ ⛔ NENÍ to totéž co `status: revoked` — uživatel souhlas ⛔ neodvolal,
    ⭐ jen se **nepotvrdil na nové znění** a uplynula lhůta. Rozdíl je
    podstatný pro text, který appka ukáže: *„potvrďte nové znění"*,
    ⛔ ne *„zapněte si souhlas"*.

    🪤 ⛔ Tuhle třídu ⛔ NEPŘESOUVAT pod `ConsentStatusResponse` — Pydantic
    by při startu neuměl rozluštit dopřednou referenci a endpoint by padal
    až za běhu, ⛔ ne při importu.
    """

    purpose: str
    #: Lidsky, česky — ⭐ appka to smí zobrazit doslova.
    duvod: str
    #: O kolik dní je člověk po lhůtě. ❔ `None` = nepočítalo se.
    dnu_po_lhute: int | None = None


class LhutaInfo(BaseModel):
    """⏱️ Co appka smí říct o lhůtě — ⭐ a **jen když je to pravda**.

    🔴🔴 Dokud je varianta C vypnutá, je tenhle blok ⭐ **inertní**
    (`zapnuto=false`, prázdno). ⛔ Appka pak ⛔ NESMÍ mluvit o zastavení —
    ⭐⭐ *nesmíme hrozit něčím, co neuděláme.* Je to táž třída lži jako
    slib, který kód neumí splnit, jen obráceným směrem.

    ⭐ Naopak když se zapne, appka dostane **lhůtu i jmenný seznam ze
    serveru** ⇒ ⛔ nemá (a ⛔ nesmí mít) žádné z těch čísel natvrdo.
    *Číslo, které někde žije podruhé, se dřív nebo později rozejde.*
    """

    zapnuto: bool = False
    #: ❔ `None` = lhůta není stanovená. ⛔ Ne 0.
    lhuta_dnu: int | None = None
    #: Účely, které se po lhůtě **zastaví** — ⭐ appka je smí vyjmenovat.
    zastavitelne: list[str] = []
    #: Účely, které se ⛔ **NIKDY** nezastaví (alarmová cesta).
    #: ⭐ Appka to má říct **nahlas** — jinak si člověk myslí, že přijde
    #: i o alarmy, a začne appce nedůvěřovat v tom jediném, na čem záleží.
    nikdy_nezastavime: list[str] = []
    #: Účel → kolik dní **zbývá**. ⭐ `0` = dnes je poslední den.
    zbyva_dnu: dict[str, int] = {}


class ConsentStatusResponse(BaseModel):
    consents: list[ConsentItem]

    # ⚖️ 19. 9. 2026 — ⭐ aby se zastavení ⛔ nestalo nikomu NÁHODOU.
    # 🔴 Do dneška appka o lhůtě ⛔ nevěděla vůbec nic: `reconsent_page.dart`
    # neobsahoval slovo „lhůta", „dní" ani „zastaví" ⛔ ani jednou.
    # ⇒ Člověk mohl dostat 3 dialogy *„potvrďte nové znění"*, ⛔ ani jednou
    # se nedozvědět, že na to má lhůtu, a pak mu něco přestalo fungovat.
    lhuta: LhutaInfo = LhutaInfo()

    # ⚖️ 18. 9. 2026 — VARIANTA C3: ⭐ appka se MUSÍ dozvědět, že se něco
    # zastavilo. 🔴 Bez tohohle by se zpracování zastavilo **potichu** a
    # uživatel by viděl jen to, že mu něco přestalo fungovat.
    # ⭐⭐ *Kus obrazovky, který nikdo nevidí, se ⛔ neučí z chyb* — a
    # zastavení, o kterém se člověk nedozví, je totéž.
    # ⛔ Prázdný seznam = ⭐ nic se nezastavuje (⛔ ne „nevíme").
    # ⭐ Default `[]` ⇒ starší APK, které pole nezná, se chová jako dosud.
    zastavene_ucely: list[ZastavenyUcel] = []


def _service(db: AsyncSession = Depends(get_db)) -> ConsentService:
    return ConsentService(db)


def _row_to_item(row: UserConsent) -> ConsentItem:
    return ConsentItem(
        purpose=row.purpose,
        status=row.status,
        version=row.consent_version,
        locale=row.locale,
        shown_locale=row.shown_locale,
        granted_at=row.granted_at,
        revoked_at=row.revoked_at,
        # ⚖️ I na odpovědi po grant/revoke: klient nemá mít dvě různá
        # tvrzení o témž účelu podle toho, kterým endpointem se zeptal.
        # ⭐ 22. 9. 2026: ptáme se na jazyk, který člověk **viděl**; ❔ když
        # ho neznáme (řádek starší než 0086), padáme na požadovaný jako dosud.
        text_available=ma_text(row.purpose, row.shown_locale or row.locale or "cs"),
    )


# ------------------------------------------------------------------- endpoints
@router.get("", response_model=ConsentStatusResponse)
async def get_consents(
    current_user=Depends(get_current_user),
    service: ConsentService = Depends(_service),
) -> ConsentStatusResponse:
    """GET /api/v1/consents — stav souhlasu per účel pro current_usera.

    ⚖️ **18. 9. 2026 — VARIANTA C3.** K seznamu přibylo `zastavene_ucely`:
    účely, u kterých uplynula lhůta na potvrzení nového znění a zpracování
    se proto **zastavilo**. 🔴 Bez toho by se zastavilo **potichu** a člověk
    by viděl jen to, že mu něco přestalo fungovat.
    ⏸️ Dokud je `RECONSENT_ZASTAVIT_PO_LHUTE` vypnuté, je ten seznam
    ⭐ **vždycky prázdný**.
    ⭐ Alarmové účely se v něm ⛔ objevit **nemohou** — nejsou v
    `ZASTAVITELNE_PO_LHUTE` a hlídá to samostatná pojistka.
    """
    status_map = await service.get_status(current_user.id)
    zastavene = await zastavene_ucely(service.db, current_user.id)
    # ⏱️ Odpočet do zastavení. ⭐ Fail-open uvnitř — při vypnuté variantě C
    # se vrátí inertní přehled a appka o lhůtě ⛔ nepromluví ani slovo.
    lh = await lhuta_prehled(service.db, current_user.id)
    items = [
        ConsentItem(
            purpose=purpose,
            status=data["status"],
            version=data["version"],
            locale=data["locale"],
            shown_locale=data["shown_locale"],
            granted_at=data["granted_at"],
            revoked_at=data["revoked_at"],
            needs_reconsent=data["needs_reconsent"],
            text_available=data["text_available"],
        )
        for purpose, data in status_map.items()
    ]
    return ConsentStatusResponse(
        consents=items,
        zastavene_ucely=[
            ZastavenyUcel(
                purpose=purpose,
                duvod=stav.duvod or "Uplynula lhůta na potvrzení nového znění.",
                dnu_po_lhute=stav.dnu_po_lhute,
            )
            # ⭐ Setříděné — ⛔ aby se pořadí nemíchalo mezi voláními a
            # appka nepřekreslovala seznam bez důvodu.
            for purpose, stav in sorted(zastavene.items())
        ],
        lhuta=LhutaInfo(
            zapnuto=lh.zapnuto,
            lhuta_dnu=lh.lhuta_dnu,
            zastavitelne=list(lh.zastavitelne),
            nikdy_nezastavime=list(lh.nikdy),
            zbyva_dnu=dict(sorted((lh.zbyva_dnu or {}).items())),
        ),
    )


@router.get("/texts", summary="Veřejné texty souhlasů (D-01) — pro registraci/wizard")
async def get_consent_texts(locale: str = Query("cs", max_length=10)):
    """Aktuální texty souhlasů pro daný jazyk + verze + hash každého textu.

    **Veřejné** (texty nejsou citlivé) — jdou zobrazit i před registrací. Zdroj =
    ``backend/data/consent_texts.json`` (K0 severka: swappable, NE hardcoded v appce).
    Klient si uloží ``version`` + ``text_hash``, na které kýval, a pošle je do
    ``POST /consents``. ⚖️ Texty jsou **v provozu od 23. 9. 2026** rozhodnutím
    majitele (do té doby tu stálo „DRAFT k právní verifikaci"); právní revize
    proběhne později jako revize celé aplikace, ⛔ ne jako podmínka nasazení.

    ⚖️ **18. 9. 2026 — ⭐ POZITIVNÍ DETEKCE + ❔ HLASITÝ STAV.**
    🔴 Nález 17. 9.: účel ``report_sharing`` existuje ve výčtu, ⛔ ale text
    pro něj ⛔ **nikdo nenapsal**. Dřív o tom tenhle endpoint **mlčel** —
    prostě ten klíč v ``purposes`` nebyl a nikdo se nedozvěděl proč.

    ⇒ Nově:
    * ⭐ ``purposes`` obsahuje ⛔ **jen účely s prokazatelným textem**
      (⛔ ne „co je náhodou v JSON") — zástupné „TBD" ⛔ neprojde;
    * ❔ ``ucely_bez_textu`` říká **nahlas**, co chybí a proč;
    * ⭐ ``uplny`` je ta zelená, na kterou se dá spolehnout.

    ⛔ **Nevymýšlí se tu žádné znění.** Chybějící text může doplnit ⛔ jen
    člověk do ``backend/consent_texts.json`` (+ ``seed_consent_versions.py``).
    """
    import hashlib

    data = nacti_katalog()
    if data is None:
        # ❔ Katalog nejde přečíst ⇒ ⛔ nevydáváme NIC. ⛔ Ne prázdno tvářící
        # se jako „souhlasy nejsou potřeba".
        return {
            "version": None,
            "locale": locale,
            "purposes": {},
            "available": False,
            "uplny": False,
            "ucely_bez_textu": ucely_bez_textu(locale),
        }

    locales = data.get("locales", {})
    chosen = locales.get(locale) or locales.get("cs") or {}
    # ⚖️ 22. 9. 2026: ⭐ fallback jazyka počítá **JEDNO místo**
    # (`services/consent_katalog.pouzity_locale`), protože podle téže
    # hodnoty se od dneška ukládá `user_consents.shown_locale` — ⭐ doklad
    # o tom, co člověk viděl. 🪤 Kdyby to tady a v `grant()` počítaly dva
    # různé kusy kódu, dřív nebo později by řekly každý něco jiného
    # a **doklad by lhal**, aniž by to cokoli ohlásilo.
    pouzity = vybrany_locale(locale, data)
    out = {}
    for purpose, entry in chosen.items():
        # ⭐ ZELENÁ MNOŽINA: projde jen to, co `consent_katalog` uzná.
        # 🪤 Do 18. 9. se tu vydávalo všechno, co v JSON leželo — tedy
        # i prázdný nebo zástupný text, kdyby ho tam někdo dal.
        if not ma_text(purpose, pouzity):
            continue
        title = entry.get("title", "")
        body = entry.get("body", "")
        digest = hashlib.sha256(f"{title}\n\n{body}".strip().encode("utf-8")).hexdigest()
        out[purpose] = {
            "title": title,
            "body": body,
            "text_hash": digest,
            # ⚖️ 18. 9. 2026 — VERZE PER ÚČEL (rozhodnutí majitele, otázka 4).
            # ⭐ PŘIDÁNO, ⛔ nic se nebere: globální `version` níž zůstává,
            # protože ji čte **dnes nasazené APK 1.9.0+15**. Kdyby zmizela,
            # appka by při udělení souhlasu poslala `null` a server by ji
            # odmítl ⇒ ⛔ souhlasy by v telefonu přestaly jít uložit.
            # ⇒ Novější appka si vezme tuhle; starší dál globální.
            "version": verze_ucelu(purpose, pouzity),
        }

    chybi = ucely_bez_textu(pouzity)
    return {
        "version": data.get("version"),
        "locale": pouzity,
        # ⚖️ 18. 9. 2026 — ❔ FALLBACK JAZYKA SE ⭐ PŘIZNÁVÁ (rozhodnutí 7).
        # 🔴 NÁLEZ: appka umí tři jazyky, server má jen `cs` — a mlčky na něj
        # padal. ⇒ Slovák nebo Angličan dostal **český právní text** a ⛔ nikde
        # se to neukázalo. ⭐⭐ *Souhlas v jazyce, kterému člověk nerozumí,
        # není informovaný souhlas.*
        # ⭐ `pozadovany_locale` je to, co klient CHTĚL; `locale` to, co DOSTAL.
        # ⛔ Server ⛔ nic neblokuje — jen přestává mlčet; rozhodnutí, jestli
        # to uživateli říct, je na appce (⇒ APK 1.9.1+16).
        "pozadovany_locale": locale,
        "fallback_locale": pouzity != locale,
        "purposes": out,
        # ⚖️ 23. 9. 2026: texty jsou v provozu rozhodnutím majitele ⇒ `False`.
        # Do 23. 9. tu bylo `True` („DRAFT — před ostrým během verifikovat
        # právníkem"); pozdější právní revize je revize celé appky, ⛔ ne
        # podmínka nasazení. Pole ⛔ nikdo nečte (grep mobil/dohled/testy = 0).
        "draft": False,
        "available": bool(out),
        # ⭐ `True` ⛔ jen když má text KAŽDÝ účel z `ConsentPurpose`.
        "uplny": not chybi,
        # ❔ Hlasitý stav — ⛔ žádné mlčení. Jména účelů, ⛔ ne lidí.
        "ucely_bez_textu": chybi,
    }


@router.post("", response_model=ConsentItem)
async def grant_consent(
    body: ConsentGrantRequest,
    current_user=Depends(get_current_user),
    service: ConsentService = Depends(_service),
) -> ConsentItem:
    """POST /api/v1/consents — udělí souhlas current_usera pro daný účel."""
    try:
        row = await service.grant(
            user_id=current_user.id,
            purpose=body.purpose.value,
            version=body.version,
            locale=body.locale,
            source=body.source or "api",
            text_hash=body.text_hash,
        )
    except SouhlasBezTextu as e:
        # ⚖️🔴 18. 9. 2026 — ⛔ SOUHLAS BEZ TEXTU SE ⛔ NEUKLÁDÁ.
        # ⭐⭐ *Souhlas se zástupným textem je právně HORŠÍ než žádný souhlas.*
        # 🪤 Do dneška tudy prošel: pro účel bez textu neexistuje řádek
        # v `consent_versions`, takže ověření `version`/`text_hash` se
        # **přeskočilo** a v DB vznikl doklad „uživatel souhlasil" o textu,
        # který ⛔ nikdy neviděl.
        raise HTTPException(
            status_code=409,
            detail={
                "code": "consent_text_missing",
                "purpose": e.purpose,
                "duvod": e.duvod,
                "zprava": (
                    "Pro tenhle účel zatím není znění souhlasu. Dokud ho "
                    "nemáme, aplikace ho nesmí nabízet ani uložit — souhlas "
                    "s textem, který jste neviděl(a), by nebyl platný."
                ),
            },
        )
    except ConsentVerificationError as e:
        # Test 7: podvržená/zastaralá verze nebo nesouhlasící text_hash.
        raise HTTPException(status_code=409, detail=f"consent_version_invalid:{e}")
    return _row_to_item(row)


class RevokeBody(BaseModel):
    """Volitelné tělo odvolání.

    🔴 AUD-07/2: ``potvrzuji_vypnuti_sberu`` je jediný způsob, jak odvolat
    ``third_party_integrations``, když má člověk aktivní integraci.
    ⭐ Stará appka tenhle příznak **neposílá** ⇒ dostane 409 s vysvětlením,
    ⛔ místo aby jí potichu zmizely noční alarmy.
    """

    potvrzuji_vypnuti_sberu: bool = False


@router.post("/{purpose}/revoke", response_model=ConsentItem)
async def revoke_consent(
    purpose: ConsentPurpose,
    body: RevokeBody | None = None,
    current_user=Depends(get_current_user),
    service: ConsentService = Depends(_service),
) -> ConsentItem:
    """POST /api/v1/consents/{purpose}/revoke — odvolá souhlas pro daný účel.

    🔴 U ``third_party_integrations`` s aktivní integrací vrací **409**
    ``revoke_stops_data_collection`` i se seznamem toho, co se vypne.
    Klient musí poslat ``{"potvrzuji_vypnuti_sberu": true}``.

    ⚠️ ⛔ Tenhle endpoint sám ⛔ NEMÁ ``require_consent`` — *cestu VEN
    nikdy nezamykej.* Odvolat souhlas musí jít vždycky.
    """
    try:
        row = await service.revoke(
            user_id=current_user.id,
            purpose=purpose.value,
            source="api",
            potvrzen_dopad_na_alarmy=bool(
                body and body.potvrzuji_vypnuti_sberu
            ),
        )
    except OdvolaniVyzadujePotvrzeni as e:
        # ⭐ 15. 9. 2026: větu si appka ⛔ NESKLÁDÁ sama z klíčů. Server, který
        # jako jediný ví, co se opravdu vypne, posílá **hotové jmenné
        # seznamy**. 🪤 Do 15. 9. si mobil mapoval klíč → jméno sám a měl tam
        # `klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'` ⇒ Garmin by se
        # uživateli ukázal jako „FreeStyle Libre".
        # ⚠️ `aktivni_integrace` zůstává kvůli starším klientům.
        dopad = popis_dopadu(e.aktivni_integrace)
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revoke_stops_data_collection",
                "aktivni_integrace": e.aktivni_integrace,
                # ✅ víme, že se zastaví
                "zastavi_se": dopad["zastavi_se"],
                # ❔ NEVÍME (nešlo zjistit) — appka to řekne jako nejistotu,
                # ⛔ ne jako „nic se neděje".
                "nejiste": dopad["nejiste"],
                # ⭐ Věta je tu schválně celá: klient, který o téhle
                # situaci ještě neví, ji umí aspoň zobrazit tak, jak je.
                "zprava": (
                    "Odvoláním souhlasu se zastaví sběr dat z připojených "
                    "zdrojů. Pokud je to váš jediný zdroj glykémie, "
                    "přestanou se vyhodnocovat i noční alarmy. "
                    "Potvrďte opakováním požadavku s "
                    "{\"potvrzuji_vypnuti_sberu\": true}."
                ),
            },
        )
    return _row_to_item(row)
