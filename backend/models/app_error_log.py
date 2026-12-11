"""Diagnostická telemetrie chyb aplikace — ``app_error_log`` (migrace 0065).

PROČ SAMOSTATNÁ TABULKA (a ne ``app_event_log``)
------------------------------------------------
``app_event_log`` (F4) je catch-all *chování* appky a jeho ``payload`` je
**celý Fernetem zašifrovaný** (D-02, ``{"_enc": token}``). To je pro klinickou
telemetrii správně — a pro vyhodnocování chyb fatální:

  1. **Nejde agregovat v SQL.** Zadání zní „ze kterých endpointů jde zjistit,
     co se nejčastěji rozbíjí (podle typu chyby / obrazovky / verze APK)".
     Nad zašifrovaným JSONB blobem to znamená stáhnout a dešifrovat VŠECHNY
     řádky v Pythonu. Tady jsou proto rozhodující atributy **typované sloupce**
     (``error_kind`` / ``endpoint`` / ``screen`` / ``app_version``) a jen
     volný text (zpráva, stack, výřez těla odpovědi) je šifrovaný blob.
  2. **Jiný účel souhlasu.** ``app_event_log`` visí na ``care_analytics``,
     tahle tabulka na ``analytics_diagnostics`` (opt-in, default VYPNUTO).
     Oddělené tabulky = odvolání souhlasu se řeší ``DELETE FROM app_error_log``
     bez filtrování podle ``event_type`` a bez rizika, že se smaže i to, na co
     souhlas platí dál.
  3. **Jiná retence.** Provozní chyby mají hodnotu dny až týdny, ne kvartál
     (``APP_ERROR_LOG_RETENTION_DAYS = 30`` vs 90 u app_event_log).
  4. **Jiný objem a jiná odolnost.** Chyby chodí v návalech (offline fronta po
     výpadku sítě), mají vlastní rate limit a ``occurrence_count`` (klient
     opakování slučuje) — ať jeden zacyklený retry neudělá 10 tisíc řádků.

ŽÁDNÉ PHI
---------
Sloupce jsou VÝHRADNĚ technický kontext. Do téhle tabulky nesmí glykémie,
sacharidy, dávky, poznámky, e-maily ani sériová čísla. Vynucuje to
``services/app_error_service`` (allowlist klíčů + coercion na string +
``utils/log_redaction.redact_technical``) a testy
``tests/test_app_error_telemetry_2026_08.py``.

ŠIFROVÁNÍ (rozhodnutí)
----------------------
**Hybrid.** Typované technické sloupce plaintext (jinak by nešly agregovat a
PHI v nich být nemůže — jsou to enumy/validované tvary), volný text v
``detail`` (message/stack/výřez odpovědi) **Fernetem** přes
``utils/field_crypto`` — protože přesně tam PHI historicky uniklo (AUD8-024)
a hodnotu ke čtení má jen člověk, ne SQL.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class AppErrorLog(Base):
    __tablename__ = "app_error_log"
    __table_args__ = (
        # Idempotence per user — retry téže dávky je duplicate, ne error
        # (stejný vzor jako uq_app_event_log_idem).
        UniqueConstraint(
            "user_id", "idempotency_key", name="uq_app_error_log_idem"
        ),
        # Uživatelský výpis / summary „od kdy".
        Index("ix_app_error_log_user_occurred", "user_id", "occurred_at"),
        # Retence (cleanup_tasks.cleanup_app_error_log maže dle created_at).
        Index("ix_app_error_log_created_at", "created_at"),
        # Agregace „co se nejčastěji rozbíjí" napříč uživateli.
        Index("ix_app_error_log_fingerprint", "fingerprint", "occurred_at"),
        # 0068: řez „mobil vs. server" v dohledu.
        Index("ix_app_error_log_source_occurred", "source", "occurred_at"),
        # 0068: idempotence SYSTÉMOVÝCH řádků. Constraint výš je
        # (user_id, idempotency_key) a Postgres bere NULLy jako navzájem RŮZNÉ
        # → u serverových řádků (user_id IS NULL) by nezabral. Proto parciální
        # unikátní index jen přes klíč; míří na něj ON CONFLICT v
        # ``repositories.app_error_log_repo.upsert_system_rows``.
        Index(
            "uq_app_error_log_system_idem",
            "idempotency_key",
            unique=True,
            postgresql_where=text("user_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL = řádek BEZ vazby na osobu. U serverových zdrojů je to normální stav:
    # chyba backendu je provozní log správce infrastruktury (jiný právní režim
    # než mobilní diagnostika pod souhlasem ``analytics_diagnostics``) a sbírá se
    # bez ohledu na souhlas.
    #
    # 2026-08 (ROZHODNUTÍ 1b, ``utils/logging_telemetry.py``): jmenovka na
    # serverovém řádku je PODMÍNĚNÁ — vyplní se JEN uživateli, který má souhlas
    # ``analytics_diagnostics`` udělený; bez souhlasu, u systémové chyby bez
    # uživatele a při jakékoli nejistotě zůstává NULL (fail-closed).
    # Odvolání souhlasu jmenovku vynuluje (UPDATE), řádek NEMAŽE — chyba
    # infrastruktury musí přežít, osobní vazba ne
    # (``services/diagnostics_purge.py``).
    # Důsledek pro user-scoped endpointy (/app-errors/summary, /recent, DELETE):
    # NULL řádky uživatel nevidí; ty se jmenovkou vidí, ale DELETE je nemaže —
    # jen jim sundá jmenovku.
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )

    # Kdy chyba nastala NA KLIENTOVI (ne kdy dorazila na server).
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # ── Klasifikace (enum-like, validuje service vrstva) ────────────────────
    # MOBIL:  flutter_error | zone_error | platform_dispatcher | http |
    #         background | isolate | manual
    # SERVER (0068): server_exception (neošetřená 500) | server_log
    #         (logger.error/warning) | server_task (scheduler / poller)
    # Serverové hodnoty NEJSOU v klientském allowlistu
    # (services.app_error_service.SOURCES), takže se jimi mobil nemůže označit.
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    # warning | error | fatal
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    # Typ chyby — třída výjimky / normalizovaný druh ("DioException.badResponse",
    # "StateError", "cgm_fetch_failed"). Jediný nejdůležitější grupovací klíč.
    #
    # ⛔ 2026-09-11: TADY NESMÍ BÝT VĚTA ANI PAYLOAD. Dostal se sem uříznutý
    # slovník z odpovědi Dexcomu (`{'timestamp': …, 'path': '/ShareWebSer`) ⇒
    # každý řádek měl vlastní „druh" a ⛔ v agregaci se nespočítal dohromady —
    # porucha se rozdrolila a v tom šumu zapadla jiná, skutečná chyba.
    # ⭐ Vynucuje to `utils/log_redaction.normalize_error_kind` (jedno pravidlo
    # pro mobilní i serverovou cestu); volný text patří do `detail` níž.
    error_kind: Mapped[str] = mapped_column(String(80), nullable=False)
    # Volitelný aplikační kód ("http_422", "llu_relogin_failed"). ⭐ Prochází
    # TOUTÉŽ normalizací jako `error_kind` — je to taky grupovací sloupec.
    error_code: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # ── HTTP kontext (jen u source='http') ─────────────────────────────────
    http_status: Mapped[Optional[int]] = mapped_column(
        SmallInteger, nullable=True
    )
    http_method: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    # ŠABLONA cesty bez query a bez ID ("/api/v1/meal-events/{id}") — konkrétní
    # ID jsou identifikátory záznamů, do agregace nepatří a zbytečně tříští
    # skupiny.
    endpoint: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    # ── Kde v appce ────────────────────────────────────────────────────────
    # Slug obrazovky ("bolus_calculator", "dashboard"), ne titulek.
    screen: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # ── Prostředí (pro „která verze APK / které zařízení to rozbilo") ──────
    # Kontext zařízení posílá klient JEDNOU ZA DÁVKU (schemas.AppErrorDeviceContext)
    # a server ho rozkopíruje sem, aby se podle něj dalo agregovat v SQL.
    # ⛔ Jen KATEGORICKÉ hodnoty — žádný identifikátor zařízení (viz migrace 0067).
    app_version: Mapped[str] = mapped_column(String(30), nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    # Čitelná verze systému: "Android 15 (SDK 35)".
    os_version: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    # SDK level (35) — strojově porovnatelné „od Androidu 15" (0067).
    os_sdk: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    # "samsung" (lowercase) — grupovací klíč „padá to jen na Samsungu?" (0067).
    device_manufacturer: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )
    # "samsung SM-S911B" — výrobce + model (samotný kód modelu je nečitelný).
    device_model: Mapped[Optional[str]] = mapped_column(
        String(60), nullable=True
    )

    # ── Slučování ──────────────────────────────────────────────────────────
    # sha256[:32] z (error_kind|error_code|http_status|endpoint|screen) —
    # počítá SERVER, aby se skupiny nedaly rozbít starým/rozbitým klientem.
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    # Kolikrát se táž chyba na klientu opakovala, než se odeslala (klient
    # opakování slučuje → zacyklený retry nevyrobí tisíce řádků).
    occurrence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )

    # ── Volný text (ŠIFROVANÝ, D-02) ───────────────────────────────────────
    # {"message": ..., "stack": ..., "response_excerpt": ..., "context": ...}
    # Do DB jde jako {"_enc": "<fernet token>"} — viz repositář.
    detail: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
