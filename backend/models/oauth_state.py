"""oauth_states — krátkodobé CSRF `state` hodnoty pro OAuth2 přesměrování.

E2 (2026-08-26). `state` v OAuth2 dělá DVĚ věci najednou:
  1) **CSRF ochrana** — callback musí jít prokazatelně z toho přihlášení, které
     jsme sami zahájili; cizí/podvržený `state` se MUSÍ odmítnout,
  2) **nosič identity** — callback z Oury přichází BEZ přihlášení (prohlížeč,
     žádný JWT), takže jediné, co říká „komu ten prsten patří", je `state`.

Do 26. 8. 2026 se držely v obyčejném dictu v paměti procesu
(`routers/oura.py::_pending_states`). Restart backendu uprostřed přihlašování
(deploy, OOM, `docker compose up -d`) = mapa je prázdná → callback skončil
hláškou „odkaz je neplatný nebo vypršel" a uživatel neměl jak zjistit proč.
Při víc workerech (uvicorn --workers) to navíc selhávalo i BEZ restartu:
`/login-url` obsloužil worker A, `/callback` worker B.

Bezpečnostní vlastnosti (nesmí se ztratit při žádné budoucí úpravě):
  * ukládá se **jen SHA-256 hash** `state` (stejná disciplína jako
    `study_invites.code_hash` / password reset). `state` prochází Ourou,
    URL řádkem prohlížeče a přístupovými logy — z obsahu DB nesmí jít
    rozdělaný flow unést,
  * **jednorázovost**: konzumace je `DELETE ... RETURNING` = atomická i při
    dvou souběžných callbacích (druhý nedostane řádek),
  * **expirace**: `expires_at` (default 10 min) se ověřuje AŽ PO smazání
    řádku, takže expirovaný `state` nejde použít ani „na druhý pokus",
  * `provider` odděluje jmenné prostory (Oura / budoucí Dexcom, Garmin…),
    aby `state` vydaný pro jednu integraci nešel uplatnit u jiné.

Tabulka je čistě přechodná (řádek žije <= 10 minut) a neobsahuje žádná
zdravotní data — jen `user_id` + hash náhodného čísla.
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class OAuthState(Base):
    __tablename__ = "oauth_states"
    __table_args__ = (
        # Unikátní → lookup při callbacku a zároveň pojistka proti kolizi.
        Index("ix_oauth_states_state_hash", "state_hash", unique=True),
        # Úklid expirovaných řádků (běží při každém zahájení přihlášení).
        Index("ix_oauth_states_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # SHA-256 hex hodnoty `state` — NIKDY plaintext.
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # "oura" / (do budoucna) "dexcom", "garmin"…
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    # Komu callback patří. CASCADE: smazání účtu (GDPR) uklidí i rozdělané flow.
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
