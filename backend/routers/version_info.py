"""Force-update: veřejná info o minimální podporované verzi mobilní appky.

Appka volá GET /api/v1/version-info a porovná svou verzi s `min_supported_version`.
Když je pod ní, zobrazí blokující výzvu k aktualizaci. Řízeno z .env
(MIN_SUPPORTED_APP_VERSION, LATEST_APP_VERSION, APP_UPDATE_URL,
APP_UPDATE_MESSAGE) → vynutit update lze BEZ redeploye kódu (jen změna .env +
restart). Bez auth (musí jít zavolat i z odhlášené/staré appky).

⭐ VV-B10 (vlna Syai + R1 + Tvůj server, 27. 10. 2026, runbook §3.6) — ADITIVNĚ:
  * ``api_contract_version`` (int) — verze kontraktu API pro appku. Zvedá se
    jen při NEZPĚTNĚ kompatibilní změně (appka pak řekne proč, DK11).
  * ``modules`` — co má TENHLE server zapnuté (jen ``bool``). Appka podle toho
    např. skryje „Registrovat" (VV-B11) a pole „Server" si tím ověří, že na
    adrese běží GlucoBite (VV-B1).
  Stará pole beze změny (starší appky je čtou dál). Server bez ``modules``
  (starší backend) ⇒ appka se chová jako dřív.

⛔ Co sem NEPATŘÍ (endpoint je veřejný, nginx proxuje celé ``/api/``):
  * adresy, e-maily, klíče, počty uživatelů — jen ``bool`` z ``settings``;
  * ⛔ přesná verze backendu (``server_version`` z návrhu runbooku §3.6 se
    ZÁMĚRNĚ neposílá): ``build_info.py`` drží pravidlo „verze serveru jde ven
    jen tam, kam se člověk musí prokázat" (info-disclosure, stejně jako
    ``/api/health``). Appce pro ověření adresy stačí ``min_supported_version``
    + ``api_contract_version``.
  * ⛔ dotaz do DB (registr pokrytí ``test_multiuser_isolation``: „jen konstanty").

Seznam modulů = JEN existující přepínače / nastavení (⛔ nové flagy):
  registration            ``enable_registration`` NEBO ``study_mode`` — tj. jde
                          ``POST /auth/register`` vůbec zavolat (study = se
                          zvacím kódem, `routers/auth.py` register)
  registration_invite_only ``study_mode`` a ⛔ ``enable_registration`` (registrace
                          jen se zvacím kódem)
  oura                    ``oura_client_id`` + ``oura_client_secret`` vyplněné
                          (bez nich OAuth Oury nejde)
  garmin_ciq              router widgetu je vždy zapojený (``main.py``) ⇒ ``True``
  garmin_cifernik_data    ``garmin_cifernik_data``
  donation                ``donation_enabled``
  password_reset_email    SMTP pro reset hesla nastavené (``SMTP_USER`` +
                          ``SMTP_PASSWORD`` — ``routers/password_reset.py`` je čte
                          z prostředí; bez nich e-mail neodejde)
  dexcom_server_poll      ``cred_encryption_key`` (bez něj je úloha fail-closed,
                          ``tasks/dexcom_sync.py``)
  libre_server_poll       ``cred_encryption_key`` (totéž, ``tasks/libre_sync.py``)
  export                  ``enable_export``
  photo_upload            ``enable_photo_upload``
  cgm_syai                ⭐ B-2 (28. 10. 2026): server zná zdroj ``syai_app``
                          (od 1.48.0, ``schemas/glucose.py``) ⇒ vždy ``True``.
                          Appka podle toho pozná, že push Syai má smysl
                          (starší server bez klíče ⇒ ``unknown_source``).
  crash_report_email      ⭐ VV-S1 (28. 10. 2026): ``SMTP_HOST`` + ``SMTP_USER``
                          + ``SMTP_PASSWORD`` + ``CRASH_REPORT_EMAIL_TO``
                          (⛔ bez výchozí adresy majitele; ``False`` ⇒ hlášení
                          pádu se jen zaloguje)
  household_invites       ⭐ VV-R1 B (28. 10. 2026): server umí pozvánky „člen
                          domácnosti" (``/api/v1/household/invites``) a první
                          účet na prázdném serveru = správce ⇒ vždy ``True``.
"""
from fastapi import APIRouter

from config import settings
from utils.logging import get_logger

router = APIRouter(tags=["version"])

logger = get_logger(__name__)

#: ⭐ Verze kontraktu API pro appku (VV-B10). 1 = stav 1.48.0.
API_CONTRACT_VERSION = 1


def _smtp_reset_nastaveno() -> bool:
    """Odejde e-mail s resetem hesla? (jen ano / ne, ⛔ hodnoty)."""
    from routers import password_reset as _pr

    # ⭐ VV-S1 (28. 10. 2026): i SMTP_HOST (už bez výchozího serveru majitele).
    return _pr.smtp_nastaveno()


def _crash_email_nastaveno() -> bool:
    """⭐ VV-S1: odejde hlášení pádu e-mailem? (jen ano / ne, ⛔ hodnoty)."""
    from routers import crash_report as _cr

    return _cr.email_nastaven()


def server_modules() -> dict[str, bool]:
    """Zapnuté moduly serveru — jen ``bool`` (⛔ adresy, e-maily, klíče)."""
    return {
        "registration": bool(settings.enable_registration or settings.study_mode),
        "registration_invite_only": bool(
            settings.study_mode and not settings.enable_registration
        ),
        "oura": bool(settings.oura_client_id and settings.oura_client_secret),
        "garmin_ciq": True,
        "garmin_cifernik_data": bool(settings.garmin_cifernik_data),
        "donation": bool(settings.donation_enabled),
        "password_reset_email": _smtp_reset_nastaveno(),
        "dexcom_server_poll": bool(settings.cred_encryption_key),
        "libre_server_poll": bool(settings.cred_encryption_key),
        "export": bool(settings.enable_export),
        "photo_upload": bool(settings.enable_photo_upload),
        "cgm_syai": True,
        "crash_report_email": _crash_email_nastaveno(),
        "household_invites": True,
    }


@router.get("/version-info")
async def version_info() -> dict:
    body = {
        "min_supported_version": settings.min_supported_app_version,
        "latest_version": settings.latest_app_version,
        "update_url": settings.app_update_url,
        "message": settings.app_update_message,
        "api_contract_version": API_CONTRACT_VERSION,
    }
    # ⛔ Force-update (stará pole) NESMÍ spadnout kvůli modulům: selhání ⇒
    # ``modules`` se nepošle a appka se chová jako u staršího serveru (DK11:
    # chybějící ≠ vypnuto — appka to tak čte).
    try:
        body["modules"] = server_modules()
    except Exception as exc:  # noqa: BLE001
        logger.warning("version_info.modules_failed", error=type(exc).__name__)
    return body
