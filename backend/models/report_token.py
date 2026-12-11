"""Report token — temporary URL-safe token for HTML/PDF report access."""
from datetime import datetime
from typing import Optional
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from models.base import Base


class ReportToken(Base):
    __tablename__ = "report_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    # AUD7-005 (audit Codex #7, 2026-07): bearer token se v DB drzi JEN jako
    # SHA-256 hash (token_hash, index). Plaintext `token` je od migrace 0053 vzdy
    # NULL (sloupec ponechan kvuli zpetne kompatibilite schematu). Unik DB tak uz
    # nedava pouzitelne verejne PHI odkazy. Validace: sha256(URL token)==token_hash.
    token: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    token_hash: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    pdf_cached: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    # D-05 (AUDIT-CODEX 2026-07): revokace + audit přístupu k bearer-PHI tokenu.
    # revoked_at != NULL → public read (report_html) vrací 404. last_accessed_at
    # + access_count = best-effort telemetrie otevření (kdo/kdy report načetl).
    # Migrace 0046 (additivní, nullable). Viz models/audit_log 'report.viewed'.
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_accessed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    # ⭐ 2026-09-09 (export pro lékaře, migrace 0082): klíče wearable zdrojů
    # (``wearable_source_registry``), které pacient z TOHOTO JEDNOHO exportu
    # vynechal (``POST /export/generate`` + ``exclude_sources``). NULL = nic
    # (= dnešní chování; starší APK tělo neposílá).
    # PROČ NA TOKENU: report se NEstaví při ``generate`` — až při otevření
    # ``/report/{token}`` (i o hodiny později, i na pozadí). Volba proto musí
    # cestovat s tokenem, jinak by se tiše ztratila a lékařka by viděla data,
    # která pacient vynechat chtěl. ⛔ NENÍ to preference uživatele — trvalá
    # volba je ``intent`` v ``user_data_sources``; tady je jen „co platilo pro
    # tuhle jednu zprávu" (a s tokenem to i vyprší/zmizí). ⛔ Žádná PHI: jen
    # klíče typu "garmin".
    excluded_sources: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    # ⚖️ 2026-09-18 (migrace 0084): POTVRZENÍ ÚKONU „vydávám odkaz ven".
    # Nahradilo souhlas ``report_sharing``, který byl 18. 9. odebrán z
    # ``ConsentPurpose`` — rozhodnutí majitele: potvrzuje se POKAŽDÉ znovu,
    # ⛔ ne jednou trvalým přepínačem. Viz docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md.
    #
    # ⚠️⚠️ ❔ NULL ⛔ NENÍ „nepotvrzeno" — JE TO „NEVÍME":
    #   - token vydalo starší APK (≤ 1.9.0+15), které pole ⛔ neumí poslat, NEBO
    #   - token vydal jiný klient než appka (skript, test).
    # ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.* ⇒ Kdo z tohohle
    # sloupce počítá, ⛔ NESMÍ NULL spočítat jako „false" — patří do ❔.
    #
    # ⭐ Odmítnutí (``sharing_acknowledged=false``) se sem ⛔ NIKDY nedostane:
    # router vrátí 422 a token ⛔ vůbec nezaloží. ⇒ Řádek „člověk řekl NE"
    # v téhle tabulce ⛔ neexistuje a existovat nemá.
    sharing_acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    # 🔎 2026-09-23 (migrace 0088): KDO potvrzení tvrdí — verze klienta
    # (``1.9.1+16``, tj. ``DeviceContext.knownAppVersion`` v appce; tentýž
    # řetězec, který appka posílá v heartbeatu a telemetrii chyb jako
    # ``app_version``). Čas výš doloží *„někdo potvrdil tehdy"*; verze doloží
    # *„potvrdil TOHLE ZNĚNÍ věty"* — znění žije v ``.arb`` appky a mění se
    # jen s verzí APK, takže verze APK = klíč ke znění.
    #
    # ⚠️⚠️ ❔ NULL = NEVÍME (⛔ ne „neznámý klient", ⛔ ne „starý klient"):
    #   - potvrdilo APK, které pole ještě ⛔ neumí poslat (≤ 1.9.1+16), NEBO
    #   - potvrdil jiný klient (skript, test), NEBO
    #   - potvrzení vůbec nepřišlo (``sharing_acknowledged_at`` je NULL).
    # ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.* ⛔ Žádný
    # default, ⛔ žádný backfill, ⛔ nikdy nedosazovat „unknown" ani verzi
    # serveru — ta by tvrdila, že něco víme.
    #
    # ⭐ Plní se JEN spolu s ``sharing_acknowledged_at`` (``True`` v těle):
    # verze bez potvrzení nemá co dokládat. ⛔ Žádná PHI: řetězec verze.
    sharing_ack_client: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True)
