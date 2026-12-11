import hashlib
import logging
from functools import lru_cache
from typing import Optional
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# ⚠️ `build_info` je ZÁMĚRNĚ bez závislostí (jen konstanty), takže tenhle
# import nemůže vyrobit cyklus. Bere se z něj default `latest_app_version` —
# viz komentář u té konstanty.
from build_info import LATEST_APP_VERSION as _LATEST_APP_VERSION

logger = logging.getLogger("glucobite.config")

# ---------------------------------------------------------------------------
# AUDIT-FIX 2026-07 (uloha 6.1): fail-fast pojistka proti slabym sekretum.
# V ENVIRONMENT=production backend ODMITNE nastartovat, pokud je kriticky
# sekret prazdny, obsahuje testovaci vzor nebo je to znamy default.
# Mimo production se jen loguje warning. Rotace: docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md (cast 4)
# ---------------------------------------------------------------------------

# Zakazane vzory — porovnava se normalizovana hodnota (lowercase, bez '-', '_'
# a mezer), takze "CHANGE_ME" i "Change-Me" matchnou vzor "changeme".
_FORBIDDEN_SECRET_PATTERNS: tuple[str, ...] = ("test", "lokalni", "changeme", "admin123")


def _normalize_secret(value: str) -> str:
    """Lowercase + odstraneni '-', '_' a mezer (kvuli variantam CHANGE_ME apod.)."""
    return value.strip().lower().replace("-", "").replace("_", "").replace(" ", "")


# Zname slabe/testovaci hodnoty, ktere by vzory nezachytily (exact match po
# normalizaci).
# ⭐ F0 skupina E — majitel 3. 11. 2026 „ano": seznam je ulozen JEN jako OTISKY
# (PBKDF2-SHA256 s pevnou soli), ⛔ hodnoty v kodu nejsou (N1: drive tu byly
# doslovne). 10. 12. 2026 (nezavisly audit A-023, majitel): zustaly jen otisky
# 4 obecnych slov (admin, password, heslo, glucobite); otisky drivejsich hodnot
# z .env jsou pryc (hlida tests/test_f0_otisky_slabych_tajemstvi_2026_11_03.py).
# Novou slabou hodnotu pridas jako `_secret_fingerprint(_normalize_secret(v))`
# spocitany lokalne — ⛔ hodnotu samotnou do repa nepis.
_KNOWN_DEFAULT_SECRET_SALT = b"glucobite-slaba-tajemstvi-v1"
_KNOWN_DEFAULT_SECRET_ITERATIONS = 100_000


@lru_cache(maxsize=512)
def _secret_fingerprint(normalized: str) -> str:
    """Otisk normalizovane hodnoty (hex). ⛔ Hodnotu nikam neloguje ani nevraci."""
    return hashlib.pbkdf2_hmac(
        "sha256",
        normalized.encode("utf-8"),
        _KNOWN_DEFAULT_SECRET_SALT,
        _KNOWN_DEFAULT_SECRET_ITERATIONS,
    ).hex()


_KNOWN_DEFAULT_SECRET_HASHES: frozenset[str] = frozenset({
    "5c9a98cb098995c439b591878f5dae9432c1da945cdd7f57fe8a4146cb913931",
    "835165d679ad14ca2cabe7e505c430dfa9333a6f94f087fe67cadd203b07939c",
    "bf5f730fcb3a521a523ceba1d45b4162f82c2e4c02deb22f4e50600c5621c068",
    "f1aaf14777298eb3d73d443a0f0d3b899dfaa004999dd2ebf2cf665b941f0884",
})


def _weak_secret_reason(value: str, *, min_length: int | None = None) -> str | None:
    """Vrati duvod, proc je sekret slaby, jinak None. Hodnotu sekretu NEVRACI (nesmi do logu)."""
    if not value or not value.strip():
        return "je prazdny"
    normalized = _normalize_secret(value)
    for pattern in _FORBIDDEN_SECRET_PATTERNS:
        if pattern in normalized:
            return f"obsahuje zakazany vzor '{pattern}'"
    if _secret_fingerprint(normalized) in _KNOWN_DEFAULT_SECRET_HASHES:
        return "je znamy testovaci default"
    if min_length is not None and len(value.strip()) < min_length:
        return f"je kratsi nez {min_length} znaku"
    return None


def _db_password_from_url(database_url: str) -> str | None:
    """Heslo z DATABASE_URL; None = URL zadne heslo neobsahuje / nelze parsovat."""
    try:
        return urlsplit(database_url).password
    except ValueError:
        return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # Povolit pole s prefixem `model_` (MODEL_SHADOW_ENABLED) — pydantic v2
        # jinak `model_` rezervuje a hlásí konflikt s chráněným namespace.
        protected_namespaces=(),
        # ⭐ RUN7-ROT (RUN8 A15, 5. 11. 2026): chyba validace (např. strážce slabých
        # tajemství při startu) jinak do logu kontejneru vypíše i ``input_value`` =
        # VŠECHNY načtené hodnoty včetně hesel a klíčů. Hláška strážce sama hodnoty
        # nenese, jen jména klíčů a důvod.
        hide_input_in_errors=True,
    )

    # Runtime
    environment: str = "development"
    debug: bool = False

    # PostgreSQL
    database_url: str
    #: ⭐ RUN7-ROT (RUN8 A15, 5. 11. 2026): heslo Postgresu z `.env` (compose ho
    #: dává kontejneru DB jako POSTGRES_PASSWORD; backend se připojuje přes
    #: DATABASE_URL). Backend ho čte JEN kvůli strážci slabých tajemství níže.
    #: Prázdné = nevyplněno (⛔ nic se nemění). Výměna: BFU postup
    #: docs/PROVOZ-VYMENA-PRISTUPOVYCH-KLICU-2026-11-05.md.
    db_password: str = ""
    postgres_password: str = ""
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle: int = 3600

    # JWT
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    # ⭐ U9 (incident 16. 10. 2026): KLOUZAVÁ platnost refresh tokenu.
    # Každý úspěšný `/auth/refresh` posune `expires_at` TÉHOŽ tokenu na
    # `teď + refresh_token_expire_days` (⛔ žádná rotace hodnoty — dva isoláty
    # mobilu, popředí a pozadí, obnovují tímtéž tokenem současně; rotace by
    # druhého odhlásila = rozbitá alarmová cesta). Tenhle strop je ABSOLUTNÍ:
    # token nikdy neplatí déle než `created_at + refresh_token_max_lifetime_days`
    # (pak je nutné nové přihlášení heslem — mobil předem varuje, < 14 dní).
    refresh_token_max_lifetime_days: int = 365

    # CORS — never allow "*"
    allowed_origins: list[str] = ["http://localhost:8765"]

    # 🗑️ 2026-09-17: zde bývaly INFLUXDB_* a HA_* — odchozí zápis jídla do
    # Home Assistantu a InfluxDB. Smazáno i s kódem, viz
    # docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md.
    # ⚠️ Zbylé klíče v serverovém .env nevadí — `extra="ignore"`.
    # ⛔ POZOR: poplachy dohledového centra do HA jsou JINÁ VĚC a žijí dál
    #    (admin-dashboard/app/alerting.py, vlastní konfigurace).

    # App
    app_port: int = 8765
    admin_email: str = "admin@glucobite.local"
    # ⭐ VV-S5 / VV-R1 (29. 10. 2026, majitel 28. 10.: „ok jak doporucujes,
    # admin password prazdne = prvni spravce“):
    #   • NASTAVENÉ  ⇒ při startu na prázdné DB se založí správce z
    #                  ADMIN_EMAIL/ADMIN_PASSWORD (seed.py) — chování beze změny.
    #   • PRÁZDNÉ    ⇒ seed správce se NEzakládá (log `seed.admin_skipped`);
    #                  správcem se stane PRVNÍ registrovaný účet
    #                  (AuthService.register_first_admin, POST /auth/register).
    admin_password: str = ""
    # ⭐ R2-3 (29. 10. 2026): bezpečný PRVNÍ správce. Bez seed správce
    # (prázdné ADMIN_PASSWORD) se správcem stane první účet z
    # `POST /auth/register` na prázdném serveru — kdokoli, kdo server najde
    # dřív než provozovatel. Nastavené FIRST_ADMIN_EMAIL ⇒ první účet smí
    # založit JEN tento e-mail (jiný ⇒ 403 s lidskou větou, ⛔ e-mail se
    # neprozradí). Prázdné = dosavadní chování + VAROVÁNÍ v logu při startu
    # (`seed.first_admin_unprotected`). Server, kde účty už jsou (majitel),
    # se tím nemění — první-správce cesta tam vůbec neběží.
    # ⭐ R3-8 (31. 10. 2026): navíc VŽDY jednorázový instalační kód z logu
    # (`services/setup_token_service.py`) — bez nové proměnné prostředí.
    first_admin_email: str = ""

    # AUDIT-FIX 2026-06 v2: API klic pro GET /api/v1/status/last-meal
    # (Home Assistant polling). Endpoint byl verejny a vyzrazoval zdravotni
    # data. Prazdny default = endpoint vzdy vraci 401, dokud klic neni
    # nastaven v .env (fail-closed). Viz .env.example.
    status_api_key: str = ""

    # DOHLEDOVE CENTRUM 2026-07: dedikovany service credential pro interni admin
    # dashboard (/api/internal/admin-dashboard/v1). ODDELENY od STATUS_API_KEY
    # (jina rotace/scope, neni v browseru). Prazdny default = fail-closed: endpoint
    # vraci 401, dokud neni v .env. Server-to-server; admin identita se overuje
    # zvlast (is_admin). Secret lifecycle podleha backend security review.
    admin_dashboard_service_key: str = ""

    # DOHLEDOVE CENTRUM 2026-07: kde hledat model manifesty (docs/) pro /models
    # hash-allowlist. Prazdny default = auto-resolve (repo docs/ vedle backendu,
    # pripadne /app/docs v containeru). Nastav env ADMIN_DASHBOARD_MANIFEST_DIR,
    # kdyz je docs/ jinde nebo neni v image.
    admin_dashboard_manifest_dir: str = ""

    # DOHLED (2026-07): prahy čerstvosti ingest zdrojů pro admin AGREGÁT
    # (/system/ingest-health). Per zdroj — CGM přísnější, wearables volnější.
    # V sekundách; ne natvrdo v kódu, ať jdou ladit bez redeploye.
    admin_ingest_fresh_cgm_sec: int = 1800        # Dexcom/Libre: 30 min
    admin_ingest_fresh_garmin_sec: int = 10800    # Garmin CIQ (gappy): 3 h
    admin_ingest_fresh_daily_sec: int = 129600    # Oura/HealthConnect (denní): 36 h

    # ── PER-PACIENTSKÝ DOHLED (2026-08-31) ───────────────────────────────────
    # „U vlastní appky si výpadku všimnu sám. U cizího pacienta si ho nevšimne
    # nikdo." Prahy pro services/patient_ops_service. V sekundách, laditelné
    # bez redeploye kódu.
    #
    # ⛔ ANTI-SPAM JE SOUČÁST NÁVRHU, NE DETAIL. Poplach, který chodí každou
    # noc, se za týden ignoruje — a pak proteče ten skutečný. Proto:
    #   * 30 min bez dat  = jen ŽLUTÁ na obrazovce (sprcha, výtah, přendání
    #     senzoru) — NIKDY notifikace,
    #   * 3 h v noci      = ČERVENÁ + notifikace (tou dobou už alarmy
    #     prokazatelně nefungují a ještě se s tím dá něco dělat),
    #   * 6 h ve dne      = ČERVENÁ + notifikace (ve dne je člověk vzhůru
    #     a všimne si sám → práh smí být volnější).
    patient_ops_enabled: bool = True
    # ⌚ W-CIF (23. 10. 2026): `series` (3 h po 5 min) + `delta` v /garmin-ciq/current
    # pro ciferník GlucoBite Face (widget 1.29.0, complication „GB DATA").
    # ⭐ ZAPNUTO OD 1.44.0 (majitel 23. 10. 2026): widget 1.29.0 i ciferník 0.1.0 jsou
    # na hodinkách. Do té doby výchozí vypnuto (O3). Vypnutí bez nového widgetu:
    # `GARMIN_CIFERNIK_DATA=false` v .env + znovuvytvoření kontejneru (např. při OOM pozadí widgetu).
    garmin_cifernik_data: bool = True
    patient_ops_cgm_gap_warn_sec: int = 1800          # 30 min — jen vizuálně
    patient_ops_cgm_gap_night_crit_sec: int = 10800   # 3 h v noci — poplach
    patient_ops_cgm_gap_day_crit_sec: int = 21600     # 6 h ve dne — poplach
    # Tep chodí à 30 min → 3 h ticha = 6 zmeškaných. Míň by budilo na jitter.
    patient_ops_heartbeat_interval_sec: int = 1800
    patient_ops_heartbeat_warn_sec: int = 5400        # 90 min
    patient_ops_heartbeat_crit_sec: int = 10800       # 3 h
    # Noc v LOKÁLNÍM čase (Europe/Prague), ne v UTC — jinak by se v létě
    # hlídalo okno posunuté o dvě hodiny.
    patient_ops_night_start_hour: int = 22
    patient_ops_night_end_hour: int = 8
    # Sůl pro štítek pacienta v dohledu (P-3f9a7c). Prázdné = odvodí se ze
    # service key dashboardu. NENÍ to bezpečnostní opatření, jen hygiena
    # zobrazení — v dohledu nemá co dělat e-mail ani interní ID.
    patient_ops_pseudonym_salt: str = ""
    # ⭐ KDO JE PACIENT (2026-08-31, oprava po nasazení)
    # Pacient = účet, u kterého OČEKÁVÁME, že bude používat mobilní appku.
    # Servisní účet dohledu appku nikdy nespustí → jeho ticho NENÍ nález, ale
    # očekávaný stav. Kdyby se vypisoval jako pacient, byl by poplach špatně
    # hned první den — a poplach, který je první den špatně, se do třetího dne
    # naučí uživatel ignorovat.
    # ⛔ Nejde to poznat automaticky: `created_via='seed'` má i majitel a
    # `is_admin` musí majitel mít, aby směl vydávat zvací kódy do studie
    # (routers/auth.create_study_invite → require_admin). Proto EXPLICITNÍ
    # seznam e-mailů (čárkami; velikost písmen a mezery nevadí) + kanonický
    # DB příznak `users.created_via='service'` pro budoucí servisní účty.
    # Co v seznamu není a nemá created_via='service', je PACIENT — fail-safe
    # směr: přehlédnutý pacient je horší než řádek navíc.
    # ⭐ R2-10 (29. 10. 2026, GlucoBite Open): ⛔ výchozí adresa v kódu —
    # prázdné = žádný servisní účet (každý aktivní účet je pacient, fail-safe
    # směr). Server s účtem dohledu ho nastaví v `.env`.
    patient_ops_service_accounts: str = ""

    # FORCE-UPDATE (2026-07): kontrola verze mobilní appky. Appka volá
    # GET /api/v1/version-info; když běží POD min_supported_app_version,
    # zablokuje se s výzvou k aktualizaci. Default "1.0.0" (= aktuální verze) →
    # NIKOHO neblokuje, dokud v .env nezvýšíš MIN_SUPPORTED_APP_VERSION. Tím
    # vynutíš update BEZ redeploye kódu (jen změna .env + restart). app_update_url
    # = kam poslat uživatele (přímé APK ve studii / Google Play později).
    min_supported_app_version: str = "1.0.0"
    # 🪤 Default byl do 8. 9. 2026 natvrdo "1.0.0" a nikdo ho nepřepsal ⇒
    # server tvrdil telefonu „nejnovější je 1.0.0", zatímco APK bylo 1.1.0+3.
    # Řádek „novější verze" se nemohl objevit NIKDY — a mlčení vypadá stejně
    # jako „máš aktuální". ⇒ Default teď jde z `build_info.LATEST_APP_VERSION`,
    # kterou hlídá test proti CHANGELOG-APK.md. `.env` to pořád přebije.
    latest_app_version: str = _LATEST_APP_VERSION
    app_update_url: str = ""
    app_update_message: str = ""
    # ⭐ P3 RUN9b (majitel 10. 11. 2026: *„pokud to bude nakukovat na github to
    # mi dava smysl -> github je verejne repo -> to klidne at kouka"*): server
    # nejvýš 1× za 24 h přečte VEŘEJNÝ seznam vydání na GitHubu (jen GET, bez
    # dat o instalaci, obecný User-Agent) a dohled / appka ukáže „vyšla verze X".
    # Výchozí ZAPNUTO; vypnutí UPDATE_CHECK_ENABLED=false (⇒ žádné spojení ven).
    # Repo jen ve tvaru `vlastnik/repo` (adresa API je pevná, ⛔ vlastní host).
    update_check_enabled: bool = True
    update_check_repo: str = "glucobite/glucobite"
    # ⭐ U14 / E6 A (rozhodnutí majitele 18. 10. 2026, B17): kontakt v appce
    # (Nastavení → Kontakt) ze serveru, ⛔ ne natvrdo v APK (GlucoBite Open:
    # každý server svůj kontakt). Env SUPPORT_CONTACT_EMAIL; prázdná ⇒
    # `GET /api/v1/app/kontakt` vrátí `{"email": null, "reason":
    # "not_configured", …}` (appka řekne, že správce kontakt nenastavil).
    # ⭐ VV-S1 (28. 10. 2026): ⛔ už bez výchozí adresy majitele (majitel ji
    # 28. 10. nastavil v `.env` na serveru). ⛔ Nikde nelogovat.
    support_contact_email: str = ""

    # ⭐ U14 / F9 (zkušebna U11-A, 18. 10. 2026): potvrzení majitele k soukromí
    # agregátů dohledu (T1-29 / O14 A) — dřív natvrdo v
    # `services/admin_dashboard_service.py`.
    # ⭐ VV-S4 (29. 10. 2026, GlucoBite Open): výchozí = BEZ potvrzení (0, prázdné
    # datum i odkaz) ⇒ cizí server nepřebírá rozhodnutí majitele; hranice
    # 1 pacient a `/overview` pošle `review_confirmed_*` = null (DK11).
    # Server, kde provozovatel potvrzení dal, ho nastaví v `.env`
    # (PRIVACY_REVIEW_CONFIRMED_FOR / _ON / _REF).
    privacy_review_confirmed_for: int = 0
    privacy_review_confirmed_on: str = ""
    privacy_review_confirmed_ref: str = ""

    # AUDIT-FIX P-03 2026-07: ktery uzivatel se vraci z GET /api/v1/status/last-meal.
    # Endpoint mel user_id natvrdo == 1 (Home Assistant integrace majitele). Default 1
    # zachovava puvodni chovani (zpetna kompatibilita), env STATUS_USER_ID ho zmeni.
    # TODO (public multi-user): globalni STATUS_API_KEY nedokaze rozlisit uzivatele —
    # nahradit per-user / per-device status tokenem, ktery user_id nese sam.
    # ⭐ VV-S3 (29. 10. 2026, GlucoBite Open): výchozí už NENÍ 1 — prázdné =
    # endpoint vrátí `last_meal: null` + `reason: status_user_not_configured`.
    status_user_id: Optional[int] = None
    # ⭐ VV-S3 (29. 10. 2026): účet, pro který běží shadow Model A (sběr
    # predikce↔realita, dohled /models). Dřív natvrdo `1` v
    # `services/model_shadow_service.py` i `tasks/model_shadow_sync.py`.
    # Prázdné = nikdo ⇒ sběr neběží (i se zapnutým MODEL_SHADOW_ENABLED),
    # dohled řekne `reason: shadow_user_not_configured`.
    model_shadow_user_id: Optional[int] = None

    @field_validator("status_user_id", "model_shadow_user_id", mode="before")
    @classmethod
    def _prazdne_je_nenastaveno_vv_s3(cls, v):
        """⭐ VV-S3: ``STATUS_USER_ID=`` (prázdné v `.env`) = nenastaveno, ⛔ chyba startu."""
        if isinstance(v, str) and not v.strip():
            return None
        return v

    # 🗑️ 2026-09-17: zde byval `INTEGRATIONS_USER_ID` — fail-closed brana, ktera
    # rikala, CI jidlo smi odejit do Home Assistantu a InfluxDB. Odesla spolu
    # s temi integracemi. ⛔ Nevracet branu bez integrace, ani integraci bez brany.
    # Cely pribeh: docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

    # AUDIT-FIX D-05 + AUD7-005 2026-07: TTL public report tokenu (GET /report/{token}).
    # Token je bearer PHI (bez prihlaseni). AUD7-005 (Codex #7): default zkracen
    # ze 168 h (7 dni) na 48 h — kratsi zivotnost verejneho PHI odkazu. Env
    # REPORT_TOKEN_TTL_HOURS umi prodlouzit/zkratit (napr. 168, kdyz lekar otevira
    # az za tyden). Token se v DB drzi jen jako SHA-256 hash (token_hash).
    # Revokace + audit pristupu resi model report_token + report_html (D-05).
    report_token_ttl_hours: int = 48

    # ⭐ U14 / F4 (zkušebna U11-A, 18. 10. 2026): veřejná adresa serveru pro
    # odkaz na zprávu pro lékaře (`report_url` / `pdf_url` z POST
    # /export/generate-report). Prázdné (default) = PŘESNĚ dosavadní chování:
    # adresa z požadavku a `http://` → `https://` (produkce za nginx s TLS).
    # Nastavené (env PUBLIC_BASE_URL, např. `http://10.0.2.2:8000` ve zkušebně
    # nebo self-host bez TLS) ⇒ použije se DOSLOVA (jen bez koncového `/`),
    # `http` zůstane `http`. Hlídá `tests/test_u14_backend_zbytky_2026_10_18.py`.
    public_base_url: str = ""

    # S-02 (2026-07): tvrdy timeout (s) pro verejne report cesty
    # (GET /report/{token} [+ /pdf]). Middleware PublicReportTimeoutMiddleware
    # i primy guard v report_html ctou STEJNOU env REPORT_REQUEST_TIMEOUT_SECONDS
    # naprimo (middleware/timeout.py) a clampuji ji do [1, 300] s. Tento field je
    # pro prehled ve spravovane konfiguraci.
    # 2026-07-11: 30 -> 240 s. 90denni report generuje >120 s (backlog REP1) a
    # 30 s strop ho vzdy utnul (504). 240 s < nginx/mobil 300 s.
    report_request_timeout_seconds: int = 240

    # Storage
    storage_backend: str = "local"
    upload_dir: str = "/app/data/uploads"

    # Feature flags
    # Fotky jídel (2026-07): implementováno (storage_service + /meal-events/{id}/photo).
    # Endpointy jsou i tak za tímto flagem — na false vrací 503 (dá se vypnout v .env).
    enable_photo_upload: bool = True
    # STUB ONLY for multi-user (migration path) — flip to true in .env only
    enable_registration: bool = False
    # 2026-08-28: je hotový tok ověření e-mailu (odeslání odkazu + potvrzení +
    # blokace nepotvrzeného účtu)? Dnes NENÍ — sloupec `users.email_verified`
    # existuje, ale nikdo ho nekontroluje. Flag je tu jako POJISTKA: veřejnou
    # registraci (`enable_registration`) nejde zapnout, dokud tohle nebude true
    # (viz _guard_registration_requires_consent). Pro invite-only studijní režim
    # se nevyžaduje — tam kontrolu adresy supluje osobně doručený zvací kód.
    email_verification_enabled: bool = False
    # === Studijní režim (uzavřená klinická skupina) — BRIEF-KOLEGA1-studijni-ucty ===
    # TŘETÍ STAV mezi „vše OFF" a plnou veřejnou registrací. Když True, povolí
    # KONTROLOVANOU invite-only registraci (POST /auth/register s platným zvacím
    # kódem od admina) — BEZ zapnutí veřejné registrace (`enable_registration`
    # zůstává False). Legální i bez `consent_enforced`: právní krytí studie =
    # PAPÍROVÝ informovaný souhlas (advokát + doktorka + etická komise), ne veřejné
    # ToS/Privacy v appce. Účet dostane `created_via='study_invite'` + audit.
    # PŘEPNUTÍ DO OSTRA (flip, ne refaktor): study_mode=false + enable_registration=
    # true + consent_enforced=true + finální texty + mobilní consent UI. Runbook:
    # docs/severka/STUDIJNI-REZIM-implementace.md.
    study_mode: bool = False
    # Export is active from Phase B
    enable_export: bool = True

    # === Consent enforcement (D-01) ===
    # Runtime consent model je NEENFORCING, dokud tohle není True. Když False
    # (default), require_consent(...) VŽDY projde → NULOVÁ změna chování; consent
    # endpointy jen spravují záznamy. Přepni na True (env CONSENT_ENFORCED=true) až
    # bude mobilní consent UI hotové a účely nasazené — jinak by se zablokovaly
    # ingestion cesty (app-events) a outcome/labs featury.
    consent_enforced: bool = False

    # === ⚖️ OBNOVENÍ SOUHLASU — LHŮTA (#95, 18. 9. 2026) ===
    #
    # ⭐ Kolik DNÍ má člověk na to, aby po zvýšení verze textu souhlas
    # potvrdil znovu, než se to v dohledu ohlásí jako **po lhůtě**.
    #
    # ⛔⛔ `None` (default) = ❔ **LHŮTA NENÍ STANOVENÁ** ⇒ mechanika je
    # **INERTNÍ**: ⛔ nic se nehlásí jako po lhůtě, ⛔ nic se neblokuje,
    # ⛔ nic se uživateli nevnucuje. Dohled ukáže ❔ *„lhůta není stanovená"*.
    #
    # ⚠️ ⛔ **Číslo sem ⛔ NESMÍ doplnit kód ani odhad.** Je to **právní
    # rozhodnutí** (GDPR nemá pevnou lhůtu pro obnovení souhlasu; u klinické
    # studie ji určuje protokol a etická komise). ⇒ Doplní ho právnička
    # / majitel přes env `RECONSENT_LHUTA_DNU`.
    #
    # 🪤 A pozor na past, kvůli které je default `None` a ⛔ ne třeba 30:
    # jakékoli přednastavené číslo by se po nasazení začalo tvářit jako
    # **rozhodnutí, které nikdo neudělal** — a v dohledu by svítily poplachy
    # odvozené z výmyslu. ⭐ *Nevím ⛔ není nula a ⛔ není třicet.*
    # ⚖️ 18. 9. 2026 — ROZHODNUTO: **10 dní** (majitel, otázka 2).
    # ⭐ Tím past výš přestala platit: číslo už ⛔ není výmysl kódu, ⭐ je to
    # rozhodnutí člověka, a je zapsané v
    # `docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md`.
    # ⚠️ Co to dělá DNES: dohled umí říct „po lhůtě". ⛔ V appce se tím
    # ⛔ samo o sobě ⛔ nemění nic — na to je přepínač níž.
    reconsent_lhuta_dnu: int | None = 10

    # ⚖️ VARIANTA C — „po lhůtě zastavit zpracování pro ten účel".
    #
    # 🔴🔴 ZÁMĚRNĚ `False`, i když majitel variantu C **schválil**. ⭐ Není to
    # neposlušnost — je to nález, který se při stavbě ukázal a který
    # rozhodnutí mění:
    #
    #   „Zastavit zpracování" u `care_analytics` znamená zavřít
    #   `POST /glucose/readings/` ⇒ ⛔ **přestanou téct glykémie**.
    #   U `third_party_integrations` to znamená odpojit CGM ⇒ ⛔ totéž.
    #   ⇒ V obou případech by po 10 dnech mlčení **přestaly chodit noční
    #   hypo alarmy** — ⛔ přesně to, co má výjimka pro alarmy vyloučit.
    #
    # ⇒ Co se smí zastavit, rozhoduje **jmenný seznam** v
    # `services/reconsent_policy.py` (⭐ pozitivní výčet, ⛔ ne výjimky), a
    # tenhle přepínač ho teprve zapíná. ⛔ Zapnout až po odsouhlasení toho
    # seznamu člověkem — env `RECONSENT_ZASTAVIT_PO_LHUTE=true`.
    reconsent_zastavit_po_lhute: bool = False

    # === (D11, 28. 10. 2026) Kostra placených funkcí smazána ===
    # Dřív tu byl přepínač ENTITLEMENTS_ENFORCED (K5); majitel 20. 10. rozhodl
    # kostru smazat. Zbylý řádek v serverovém .env nevadí (extra="ignore").
    # ETICKÁ LINIE zůstává: services/safety_gates.SAFETY_NEVER_GATED.

    # Oura Ring (M284)
    oura_client_id: str = ""
    oura_client_secret: str = ""
    oura_redirect_uri: str = "http://localhost:8321/api/v1/oura/callback"

    # === Sifrovaci klic pro CITLIVE cizi prihlasovaci udaje v DB (Fernet) ===
    # App-wide: Dexcom login, Garmin OAuth token a dalsi do budoucna. NENI
    # per-uzivatel — server-side secret, 1x ho nastavi provozovatel serveru
    # (uzivatele appky s nim nic nedelaji). Prazdne = feature vypnuta (fail-closed).
    # Generuj: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    credentials_encryption_key: str = ""
    # ⚠️ HISTORICKY RELIKT — NEMAZAT, NEPREJMENOVAVAT. Tento klic se JMENUJE
    # "garmin", ale s Garminem vecne NESOUVISI: je to obecny Fernet klic pro
    # sifrovani jakychkoli citlivych creds v DB. Jmeno vzniklo tim, ze Garmin byl
    # HISTORICKY prvni feature (M109), co at-rest sifrovani potreboval, tak klic
    # dostal jeho jmeno. Kdyz jsme 2026-07 pridali Dexcom, kanonicky nazev jsme
    # zobecnili na CREDENTIALS_ENCRYPTION_KEY, ale TENHLE nechavame jako fallback,
    # aby stara .env i UZ ZASIFROVANA data (Garmin token) fungovaly dal.
    # Cti pres property cred_encryption_key. Viz docs/ARCH-encryption-keys.md.
    garmin_encryption_key: str = ""

    # === D-02: Fernet klic pro at-rest sifrovani citlivych NEagregovanych blobu ===
    # Fotky jidel, app_event_log.payload, report_snapshots.metrics,
    # notification_log.extra (a do budoucna labs dokumenty/hodnoty). Objemova
    # DOTAZOVANA data (glukoza, inzulin, meal hodnoty, IOB, cile v profilu) se
    # touto vrstvou ZAMERNE NESIFRUJI — server je musi agregovat v SQL; ty
    # pokryva disk-level sifrovani volume (viz docs/DESIGN-D02-encryption.md).
    # Ctat pres property `data_encryption_key`. Prazdne = fallback na cred klic
    # (aby feature bezela i bez nove env promenne); DOPORUCENI: mit SEPARATNI
    # klic od creds. Backing field ma alias DATA_ENCRYPTION_KEY (nazev je volny
    # pro property, stejne jako credentials_encryption_key vs cred_encryption_key).
    # Generuj: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    data_encryption_key_setting: str = Field(
        default="", validation_alias="DATA_ENCRYPTION_KEY"
    )

    # === Model A SHADOW deployment (izolovaný sběr predikce↔realita, user 1) ===
    # KILL-SWITCH celého shadow subsystému. Default False → deployne se DORMANT:
    # scheduler tik jen zkontroluje tento flag a skončí (žádná práce, žádné DB
    # zápisy). Přepni na True (env MODEL_SHADOW_ENABLED=true) až PO nasazení
    # modelu, chceš-li spustit sběr. Vypnutí (true→false) shadow uspí, aniž se
    # dotkne klinické cesty (bolus/IOB/notifikace/alerty). Čte ho task KAŽDÝ tik.
    model_shadow_enabled: bool = False

    # === F9 Darování dat (23. 10. 2026, spec F9-IMPLEMENTACNI-SPEC §5.8) =====
    # ⭐ Výchozí VYPNUTO. False ⇒ GET /donation/status vrací available=false +
    # reason_code='server_disabled' (DK11) a plánovač ⛔ nedělá ŽÁDNÝ DB dotaz.
    # ⚖️ Zapnout až po advokátovi + DPIA. Server balíčky chystá do odchozí
    # složky; od 1.47.0 je s nastavenou `DONATION_DROPBOX_URL` odešle do
    # přijímací schránky (jinak ⛔ nikam). Výpočet dávky / IOB / alarmy beze změny.
    donation_enabled: bool = False
    # Přepis příjemců z prostředí: "label=age1…;label2=age1…" (log WARNING,
    # stav API to přizná). Prázdné ⇒ soubor níž.
    donation_recipients: str = ""
    # Prázdné ⇒ backend/contracts/donation/recipients.json.
    donation_recipients_file: str = ""
    # ⛔ Ne pod upload_dir (export subjektu ho prochází rekurzivně), ⛔ ne docs/.
    # Prázdné ⇒ SOUROZENEC upload_dir: `<rodič upload_dir>/donation_outbox`
    # (produkce: /app/data/donation_outbox). 🔴 Proč odvozeně a ne natvrdo:
    # testy přesměrují UPLOAD_DIR do dočasné složky (SECOPS08) — výmaz účtu
    # v testu by jinak v produkčním kontejneru (K2 brána) mazal SKUTEČNOU
    # odchozí složku uživatele se stejným id. Čti přes services.donation.odchozi.
    donation_outbox_dir: str = ""
    donation_max_packages_per_user: int = 12
    donation_max_package_bytes: int = 25_000_000
    donation_max_uncompressed_bytes: int = 200_000_000
    donation_outbox_max_total_bytes: int = 2_000_000_000
    donation_build_timeout_s: int = 300
    donation_min_free_disk_bytes: int = 2_000_000_000
    # === F9-S přijímací schránka (25. 10. 2026, kontrakt F9-S-SCHRANKA-KONTRAKT) ===
    # ⭐ Prázdné = schránka NENASTAVENÁ ⇒ nic se neodesílá (appka řekne proč, DK11).
    # Jen `https://` (výjimka: smyčka `http://127.0.0.1` / `http://localhost` pro
    # testy a Zkušebnu). Odesílá `services/donation_schranka.py` — automaticky 1×
    # za interval po jednorázovém souhlasu (majitel 25. 10.) + ruční „Odeslat teď“.
    donation_dropbox_url: str = ""
    donation_dropbox_timeout_s: int = 30
    donation_dropbox_max_bytes: int = 26_214_400
    # === F0 F (majitel 3. 11. 2026: „pustit hned ven"): správce darovaných dat
    # v NÁVRZÍCH textů darování (`contracts/donation/texts/*.json`, zástupné
    # `{spravce}` / `{spravce_email}`, dosazuje `services/donation/dokumenty.py`).
    # ⭐ Prázdné = text řekne „nenastaveno" (DK11), ⛔ jméno natvrdo v kódu.
    # Server majitele: doplnit do .env PŘED nasazením (stejný vykreslený text).
    donation_controller_name: str = ""
    donation_controller_email: str = ""

    # === 2026-09-24: záznam VÝSLEDKŮ upozornění (hit / miss / ❔ nevíme) ======
    # JEDINÝ přepínač celé věci (``TASK_OUTCOME_RECORDING_ENABLED=false``).
    # Vypne ZÁROVEŇ procesní součty v ``tasks/task_registry.record_outcome``
    # I obohacení ``notification_log.extra`` v
    # ``tasks/notification_outcome_monitor`` (data pro modely A/B/C).
    #
    # ⛔ Vypnutím se ⛔ NEROZBIJE nic: smyčky běží dál, sloupec
    # ``notification_log.outcome`` se plní dál (ten je starší než tenhle
    # přepínač), alarmy chodí dál. Jen se přestane MĚŘIT úspěšnost.
    #
    # ⭐ Default je True ZÁMĚRNĚ (⛔ na rozdíl od ``model_shadow_enabled``):
    # zápis je čistě procesní součet + jeden JSONB klíč, ⛔ žádná nová tabulka
    # ani nová cesta ven. Deploy „dormant" by znamenal prázdný ukazatel, který
    # vypadá jako *„nic se nerozbilo"* — přesně past popsaná v
    # ``docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md``.
    task_outcome_recording_enabled: bool = True

    # === Open Food Facts — identifikace serveru (POTRAVINY-OFF, 1. 10. 2026) ===
    # OFF chce u KAŽDÉHO požadavku vlastní User-Agent ve tvaru
    # `AppName/Version (ContactEmail)`, jinak hrozí, že nás vezme za bota a
    # zablokuje IP (celý server = 1 IP ⇒ přestane sken i hledání všem).
    # Zdroj: https://openfoodfacts.github.io/openfoodfacts-server/api/ § Authentication.
    #
    # ⭐ OFF_CONTACT = kontakt, který OFF použije, když s námi bude chtít mluvit
    #   (typicky e-mail provozovatele). Výsledek: `GlucoBite/<BACKEND_VERSION> (<OFF_CONTACT>)`.
    #   ⛔ Default je PRÁZDNÝ — kód si e-mail nevymýšlí. Bez něj jde ven
    #   `GlucoBite/<verze> (contact not configured)` a do logu jednou varování.
    # ⭐ OFF_USER_AGENT = celý řetězec natvrdo (přebije OFF_CONTACT); jen když
    #   je potřeba jiný tvar. Prázdné = složí se z OFF_CONTACT.
    # ⛔ Nic, co by prozradilo zdravotní účel nebo uživatele (dřív tu bylo „DM1").
    off_contact: str = ""
    off_user_agent: str = ""

    # Timezone
    tz: str = "Europe/Prague"

    @property
    def cred_encryption_key(self) -> str:
        """Rozhodnuty Fernet klic pro sifrovani citlivych creds v DB (app-wide).
        Novy genericky nazev credentials_encryption_key s fallbackem na legacy
        garmin_encryption_key (zpetna kompatibilita starych .env + dat)."""
        return self.credentials_encryption_key or self.garmin_encryption_key

    @property
    def data_encryption_key(self) -> str:
        """D-02: rozhodnuty Fernet klic pro at-rest sifrovani citlivych
        NEagregovanych blobu (fotky, app_event payload, report metrics,
        notification extra, budouci labs). DATA_ENCRYPTION_KEY (doporuceno
        SEPARATNI od creds) s fallbackem na cred_encryption_key, aby feature
        bezela i bez nove env promenne."""
        return self.data_encryption_key_setting or self.cred_encryption_key

    # AUDIT-FIX 2026-07 (uloha 6.1): fail-fast guard na slabe sekrety.
    #   ENVIRONMENT=production/prod -> raise (Settings() spadne pri importu
    #                                  config v main.py -> uvicorn NENASTARTUJE)
    #   jine prostredi              -> jen logger.warning
    # Kriticke sekrety: JWT_SECRET_KEY (navic min. 32 znaku),
    # heslo v DATABASE_URL (jen je-li v URL pritomne). ADMIN_PASSWORD (od VV-S5
    # 29. 10. 2026: prazdne = zadny seed spravce, spravcem je prvni registrovany),
    # STATUS_API_KEY a GARMIN_ENCRYPTION_KEY smi byt prazdne (= feature vypnuta, fail-closed),
    # ale kdyz jsou nastavene, nesmi byt slabe.
    @model_validator(mode="after")
    def _guard_weak_secrets(self) -> "Settings":
        problems: list[str] = []

        checks: list[tuple[str, str, int | None]] = [
            ("JWT_SECRET_KEY", self.jwt_secret_key, 32),
        ]
        # ⭐ VV-S5 (29. 10. 2026): ADMIN_PASSWORD smí být PRÁZDNÉ (= seed správce
        # se nezakládá, správcem je první registrovaný účet). Když je nastavené,
        # dál nesmí být slabé / výchozí (CHANGE_ME, admin123…).
        for optional_name, optional_value in (
            ("ADMIN_PASSWORD", self.admin_password),
            ("STATUS_API_KEY", self.status_api_key),
            ("GARMIN_ENCRYPTION_KEY", self.garmin_encryption_key),
            ("CREDENTIALS_ENCRYPTION_KEY", self.credentials_encryption_key),
            ("DATA_ENCRYPTION_KEY", self.data_encryption_key_setting),
            # ⭐ RUN7-ROT (RUN8 A15): i heslo Postgresu a klíč dohledu. Prázdný
            # klíč dohledu = dohled vypnutý (fail-closed 401) ⇒ smí.
            ("DB_PASSWORD", self.db_password),
            ("POSTGRES_PASSWORD", self.postgres_password),
            ("ADMIN_DASHBOARD_SERVICE_KEY", self.admin_dashboard_service_key),
        ):
            if optional_value and optional_value.strip():
                checks.append((optional_name, optional_value, None))

        for name, value, min_len in checks:
            reason = _weak_secret_reason(value, min_length=min_len)
            if reason:
                problems.append(f"{name} {reason}")

        db_password = _db_password_from_url(self.database_url)
        if db_password is not None:
            db_reason = _weak_secret_reason(db_password)
            if db_reason:
                problems.append(f"heslo v DATABASE_URL {db_reason}")

        if not problems:
            return self

        if self.environment.strip().lower() in ("production", "prod"):
            raise ValueError(
                "Slabe/testovaci sekrety v production — backend ODMITA nastartovat:\n  - "
                + "\n  - ".join(problems)
                # RUN10 / VR-7 (13. 11. 2026): obecne pro kazdou instalaci (driv
                # "ve slozce docker" a soukromy runbook autora).
                + "\nVymente slabe sekrety v .env, ktery backend cte (novou hodnotu "
                "vyrobi: openssl rand -hex 32), a backend znovu spustte. "
                # 17. 11. 2026: verejny navod spravce (cast 4, vyzkouseny ve VM);
                # SECURITY-ROTATE-SECRETS.md ma provozni cast autora, do exportu nejde.
                "Postup: docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md, cast 4. "
                "Sifrovaci klice (CREDENTIALS_ENCRYPTION_KEY, GARMIN_ENCRYPTION_KEY, "
                "DATA_ENCRYPTION_KEY) NIKDY nemenit - data by nesla precist."
            )

        logger.warning(
            "SLABE SEKRETY (prostredi '%s' — v production by backend NENASTARTOVAL): %s. "
            "Rotace: docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md, cast 4",
            self.environment,
            "; ".join(problems),
        )
        return self

    # Test 1 (ochrana konfigurace, severka K7): veřejná registrace NESMÍ sbírat
    # data bez vynuceného souhlasu. `enable_registration=True` + `consent_enforced=
    # False` = nebezpečná kombinace → backend ODMÍTNE nastartovat (v JAKÉMKOLI
    # prostředí; invariant je bezpečnostní). Testy zapínají registraci monkeypatchem
    # NA INSTANCI (po konstrukci) → tenhle construction-time guard je NEblokuje.
    @model_validator(mode="after")
    def _guard_registration_requires_consent(self) -> "Settings":
        # VEŘEJNÁ registrace bez vynuceného souhlasu = zakázáno (invariant).
        # (Studijní mód je z tohoto pravidla ZÁMĚRNĚ vyňat — krytí = papírový
        #  informovaný souhlas, ne veřejné texty; consent evidence platí dál.)
        if self.enable_registration and not self.consent_enforced:
            raise ValueError(
                "SEVERKA GUARD: enable_registration=True vyzaduje consent_enforced=True "
                "— verejna registrace nesmi sbirat data bez vynuceneho souhlasu. "
                "Zapni CONSENT_ENFORCED=true, nebo vypni ENABLE_REGISTRATION."
            )
        # Studijní a veřejný mód se VYLUČUJÍ — buď kontrolovaná uzavřená studie,
        # nebo veřejný launch, ne obojí naráz (jinak nejasné, kterou cestou účet
        # vznikl). Do ostra: vypni study_mode a zapni enable_registration +
        # consent_enforced.
        if self.study_mode and self.enable_registration:
            raise ValueError(
                "SEVERKA GUARD: study_mode a enable_registration se VYLUCUJI — "
                "studie neni verejny launch. Do ostra: vypni STUDY_MODE, zapni "
                "ENABLE_REGISTRATION=true + CONSENT_ENFORCED=true."
            )
        # 2026-08-28: VEŘEJNÁ registrace bez ověření e-mailu = kdokoli si založí
        # účet na CIZÍ e-mail (a e-mail je zároveň login i cesta k resetu hesla).
        # Sloupec `users.email_verified` existuje, ale nic ho nevynucuje —
        # registrace ho nechává False a login se na něj nekouká.
        # Dokud ověřovací tok NENÍ hotový, veřejná registrace se nesmí zapnout.
        # Studijní mód (invite-only) je vyňat ZÁMĚRNĚ: kontrolu e-mailu tam
        # supluje zvací kód, který provozovatel doručí adresátovi osobně.
        if self.enable_registration and not self.email_verification_enabled:
            raise ValueError(
                "GUARD: enable_registration=True vyzaduje EMAIL_VERIFICATION_ENABLED=true "
                "— verejna registrace bez overeni e-mailu umozni zalozit ucet na cizi "
                "adresu. Pro POZVANEHO testera pouzij STUDY_MODE=true (invite-only)."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
