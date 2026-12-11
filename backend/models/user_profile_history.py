"""K9 (F9, 23. 10. 2026): append-only historie parametrů profilu (migrace 0104).

PROČ
----
ICR / ruční ISF / cíle se v ``user_profiles`` drží JEN jako aktuální hodnota
(``updated_at`` je společné pro všechna pole). Historie nastavení tedy dnes
neexistuje a ⛔ nejde zrekonstruovat. Majitel (K9): *„plná historie rovnou"* ⇒
od zavedení se každá změna zapíše sem; stav při zavedení doplní migrace 0104
(poctivě: když nevíme „od kdy", je ``valid_from`` NULL + ``reason``).

JAK (⭐ jedno místo, žádný zásah do logiky routerů)
--------------------------------------------------
Globální háček ``before_flush`` na ``sqlalchemy.orm.Session`` (platí i pro
``AsyncSession`` — ta flushuje přes svou sync session). Projde jen objekty
``UserProfile`` / ``UserAppSettings`` a přes historii atributů přidá řádky
``UserProfileHistory`` do TÉŽE transakce (historie a hodnota se nerozejdou).

⛔ Háček NIKDY nemění hodnoty objektů. Výjimka uvnitř ⇒ ``logger.error``
(``profile_history.capture_failed``, bez hodnot) a flush pokračuje — uložení
profilu kvůli historii ⛔ nesmí selhat.
⚠️ Raw SQL ``UPDATE user_profiles`` (skripty) zachycen ⛔ není.
⛔ Append-only: v kódu žádné ``update()`` / ``delete()`` nad touto tabulkou;
maže se jen kaskádou / registrem při výmazu účtu.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    event,
    func,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from models.base import Base

ENTITY_PROFILE = "user_profiles"
ENTITY_APP_SETTINGS = "user_app_settings"

KIND_ZMENA = "zmena"
KIND_ZALOZENI = "zalozeni"
KIND_STAV_PRI_ZAVEDENI = "stav_pri_zavedeni"

#: Povolené zdroje (``session.info["profile_history_source"]``).
ZDROJE = ("api_profile", "api_app_settings", "registrace", "health_readings",
          "migrace_0104", "jine")

#: ⭐ Sledovaná pole ``user_profiles``. ⛔ first_name / last_name / address /
#: birth_date se NEPÍŠOU (zbytečně by množily osobní údaje).
#: ⚠️ Shodnou kopii drží migrace 0104 (migrace nesmí importovat aplikační kód);
#: shodu hlídá ``tests/test_k9_historie_parametru_2026_10_23.py``.
SLEDOVANA_POLE_PROFILU: tuple[str, ...] = (
    "icr",
    "isf_manual",
    "target_low",
    "target_high",
    "target_postmeal",
    "post_meal_threshold",
    "carbs_max_g",
    "eating_window_start",
    "eating_window_end",
    "timezone",
    "data_source_preferences",
)

#: ⭐ K-F9-2 (25. 10. 2026): z ``user_app_settings`` se do historie píšou JEN
#: tyhle klíče (cíle, prahy a přepínače alarmů, jednotka, zdroje — parametry
#: terapie). ⛔ Ostatní (adresy služeb, které můžou nést token — např. starý
#: ``nightscout_url``; volný text jako jména per; UX) NE: historie je append-only
#: a maže se jen s účtem. Nový klíč = vědomé rozhodnutí sem (⛔ vzor / heuristika).
#: ⚠️ Mění jen to, co se píše do HISTORIE — ``user_app_settings`` ani
#: ``user_profiles`` se ukládají beze změny.
SLEDOVANE_KLICE_NASTAVENI: frozenset[str] = frozenset({
    "glucose_unit", "glucose_target_low", "glucose_target_high",
    "alarm_hypo_enabled", "alarm_hypo_threshold", "alarm_hyper_enabled",
    "alarm_hyper_threshold", "alarm_rapid_rise_enabled", "alarm_rapid_fall_enabled",
    "alarm_snooze_minutes", "alert_rising_threshold", "alert_falling_threshold",
    "notifications_enabled", "post_meal_check_enabled",
    "notif_low_enabled", "notif_high_enabled", "notif_rising_enabled",
    "notif_falling_enabled", "notif_rapid_rise_enabled", "notif_rapid_fall_enabled",
    "notif_signal_loss_enabled", "notif_low_threshold", "notif_high_threshold",
    "notif_rising_threshold", "notif_falling_threshold", "notif_rapid_rise_threshold",
    "notif_rapid_fall_threshold", "notif_signal_loss_minutes",
    "background_monitoring_enabled", "night_hypo_pattern_notifications",
    "hypo_prediction_notifications", "hypo_risk_notifications",
    "cgm_smoothing_enabled", "pen_type", "sensor_type", "connection_mode",
})

#: DK11 důvod, proč ``valid_from`` chybí.
DUVOD_PRED_0104 = "historie_pred_0104_nezaznamenana"
DUVOD_STARA_NENACTENA = "stara_hodnota_nenactena"


class UserProfileHistory(Base):
    __tablename__ = "user_profile_history"
    __table_args__ = (
        Index(
            "ix_user_profile_history_user_field_time",
            "user_id", "entity", "field", "changed_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    entity: Mapped[str] = mapped_column(String(32), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    # none_as_null ⇒ Python None = SQL NULL („hodnota nebyla"), ⛔ JSON 'null'.
    old_value: Mapped[Optional[Any]] = mapped_column(JSONB(none_as_null=True), nullable=True)
    new_value: Mapped[Optional[Any]] = mapped_column(JSONB(none_as_null=True), nullable=True)
    change_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    valid_from: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    known_valid_since: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    backend_version: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)


# ─────────────────────────────────────────────────────── zachytávač ──

def json_hodnota(v: Any) -> Any:
    """Hodnota pro JSONB **přesně** (⛔ zaokrouhlení). Datum ⇒ ISO řetězec."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, Decimal):
        # Decimal ⇒ float je u našich polí (Float/Integer sloupce) bezeztrátové.
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): json_hodnota(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [json_hodnota(x) for x in v]
    return str(v)


def _server_default(model_cls, pole: str) -> Any:
    """Hodnota ``server_default`` sloupce z modelu (doložitelná z DDL).

    ``None`` = sloupec default nemá (nebo ho neumíme přečíst ⇒ ⛔ nehádat)."""
    try:
        sd = model_cls.__table__.c[pole].server_default
        txt = getattr(getattr(sd, "arg", None), "text", getattr(sd, "arg", None))
        if not isinstance(txt, str):
            return None
        typ = model_cls.__table__.c[pole].type.python_type
        if typ is float:
            return float(txt)
        if typ is int:
            return int(txt)
        if typ is dict:
            import json

            return json.loads(txt)
        return None
    except Exception:  # noqa: BLE001 — nevíme ⇒ žádná hodnota
        return None


def _verze_backendu() -> Optional[str]:
    try:
        from build_info import BACKEND_VERSION

        return str(BACKEND_VERSION)[:20]
    except Exception:  # noqa: BLE001
        return None


def _radek(user_id, entity, field, old, new, kind, zdroj, actor, ted, reason=None):
    return UserProfileHistory(
        user_id=user_id,
        entity=entity,
        field=field,
        old_value=json_hodnota(old),
        new_value=json_hodnota(new),
        change_kind=kind,
        source=zdroj if zdroj in ZDROJE else "jine",
        changed_by_user_id=actor if actor is not None else user_id,
        changed_at=ted,
        valid_from=ted,
        reason=reason,
        backend_version=_verze_backendu(),
    )


def _rozdil_profilu(obj, je_novy: bool, zdroj, actor, ted) -> list:
    from models.user_profile import UserProfile

    if obj.user_id is None:
        return []
    out = []
    stav = inspect(obj)
    for pole in SLEDOVANA_POLE_PROFILU:
        if je_novy:
            hodnota = getattr(obj, pole, None)
            if hodnota is None:
                hodnota = _server_default(UserProfile, pole)
            if hodnota is None or hodnota == {}:
                continue
            out.append(_radek(obj.user_id, ENTITY_PROFILE, pole, None, hodnota,
                              KIND_ZALOZENI, zdroj, actor, ted))
            continue
        hist = stav.attrs[pole].history
        if not hist.added:
            continue
        nova = hist.added[0]
        reason = None
        if hist.deleted:
            stara = hist.deleted[0]
        else:
            # Stará hodnota nebyla načtená ⇒ ⛔ nehádat; řádek s důvodem.
            stara, reason = None, DUVOD_STARA_NENACTENA
        if reason is None and json_hodnota(stara) == json_hodnota(nova):
            continue
        out.append(_radek(obj.user_id, ENTITY_PROFILE, pole, stara, nova,
                          KIND_ZMENA, zdroj, actor, ted, reason))
    return out


def _rozdil_nastaveni(obj, je_novy: bool, zdroj, actor, ted) -> list:
    if obj.user_id is None:
        return []
    out = []
    if je_novy:
        nove = obj.settings or {}
        for k in sorted(k for k in nove if k in SLEDOVANE_KLICE_NASTAVENI):
            out.append(_radek(obj.user_id, ENTITY_APP_SETTINGS, str(k)[:64], None,
                              nove[k], KIND_ZALOZENI, zdroj, actor, ted))
        return out
    hist = inspect(obj).attrs["settings"].history
    if not hist.added:
        return out
    nove = hist.added[0] or {}
    if not hist.deleted:
        # Celý blob přepsán bez načtené staré hodnoty ⇒ jen nové klíče s důvodem.
        for k in sorted(k for k in nove if k in SLEDOVANE_KLICE_NASTAVENI):
            out.append(_radek(obj.user_id, ENTITY_APP_SETTINGS, str(k)[:64], None,
                              nove[k], KIND_ZMENA, zdroj, actor, ted,
                              DUVOD_STARA_NENACTENA))
        return out
    stare = hist.deleted[0] or {}
    for k in sorted((set(stare) | set(nove)) & SLEDOVANE_KLICE_NASTAVENI):
        s, n = stare.get(k), nove.get(k)
        if json_hodnota(s) == json_hodnota(n) and ((k in stare) == (k in nove)):
            continue
        out.append(_radek(obj.user_id, ENTITY_APP_SETTINGS, str(k)[:64], s, n,
                          KIND_ZMENA, zdroj, actor, ted))
    return out


def _zachyt(session: Session, flush_context, instances) -> None:  # noqa: ARG001
    """``before_flush``: přidá řádky historie. ⛔ Nikdy nevyhodí, ⛔ nic nemění."""
    try:
        from models.user_app_settings import UserAppSettings
        from models.user_profile import UserProfile

        kandidati = [
            (o, True) for o in session.new if isinstance(o, (UserProfile, UserAppSettings))
        ] + [
            (o, False) for o in session.dirty if isinstance(o, (UserProfile, UserAppSettings))
        ]
        if not kandidati:
            return
        zdroj = session.info.get("profile_history_source", "jine")
        actor = session.info.get("profile_history_actor")
        ted = datetime.now(timezone.utc)
        radky: list[UserProfileHistory] = []
        for obj, je_novy in kandidati:
            if isinstance(obj, UserProfile):
                radky.extend(_rozdil_profilu(obj, je_novy, zdroj, actor, ted))
            else:
                radky.extend(_rozdil_nastaveni(obj, je_novy, zdroj, actor, ted))
        for r in radky:
            session.add(r)
    except Exception as exc:  # noqa: BLE001 — historie nesmí shodit uložení
        try:
            from utils.logging import get_logger

            get_logger(__name__).error(
                "profile_history.capture_failed", error=type(exc).__name__
            )
        except Exception:  # noqa: BLE001
            pass


#: Registrace při importu (``models/__init__`` modul importuje). ``contains``
#: brání dvojí registraci při opakovaném importu.
if not event.contains(Session, "before_flush", _zachyt):
    event.listen(Session, "before_flush", _zachyt)
