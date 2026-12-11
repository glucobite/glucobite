"""F9: pseudonymizace — posun kalendáře + ``event_uid`` (spec §5.2). ČISTÉ funkce.

| Pole | Hodnota |
|---|---|
| ``utcOffset`` | ``Z.utcoffset(t)`` v minutách ve SKUTEČNÉM okamžiku ``t`` |
| ``t'`` | ``t + shift_days × 86 400 s`` (přesně, v UTC) |
| ``date`` | epoch ms z ``t'`` |
| ``dateString`` | ISO 8601 z ``t'`` vyjádřené s offsetem ``utcOffset`` |
| denní ``date`` | ``den + shift_days`` |

⇒ místní čas dne = přesně původní (H4), den v týdnu zachován (posun = 7k).
🔴 R1: změna ``utcOffset`` (letní čas) leží na posunutém datu přechodu ⇒ kdo
zná pravidla letního času, posun dopočítá. ``meta.dst_reveals_shift = true``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from services.donation.identita import Tajemstvi, event_uid
from services.donation.model import (
    ODKAZY,
    DenniZaznam,
    ExportniModel,
    IntervalProfilu,
    Udalost,
)
from utils.time_utils import safe_zoneinfo

EPOCHA = datetime(1970, 1, 1, tzinfo=timezone.utc)


@dataclass
class PCas:
    ms: int
    iso: str
    offset: int


@dataclass
class PUdalost:
    druh: str
    tabulka: str
    uid: str
    cas: PCas
    hodnoty: dict[str, Any]
    chybi: dict[str, str]
    konec_ms: Optional[int] = None


@dataclass
class PDenni:
    zdroj: str
    tabulka: str
    uid: str
    den: str
    hodnoty: dict[str, Any]
    casy: dict[str, Optional[str]] = field(default_factory=dict)


@dataclass
class PProfil:
    uid: str
    start: Optional[PCas]
    hodnoty: dict[str, Any]
    iob_settings: list[dict]
    known_valid_since: Optional[str]
    reason: Optional[str]
    chybi: dict[str, str]


@dataclass
class PNahrobek:
    tabulka: str
    uid: str
    ms: Optional[int]


@dataclass
class PseudoModel:
    kategorie: dict[str, bool]
    udalosti: list[PUdalost]
    denni: list[PDenni]
    profily: list[PProfil]
    nahrobky: list[PNahrobek]
    tz_history_known_since: Optional[str]
    period_from: Optional[str]
    period_to: Optional[str]
    #: F9-M: ``subject.json`` (⛔ data ⇒ beze změny).
    subjekt: Optional[dict] = None


def _utc(t: datetime) -> datetime:
    if t.tzinfo is None:
        # ⚠️ Naivní čas v DB = UTC (konvence repa, timestamptz se vrací aware).
        return t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc)


def offset_min(zona: ZoneInfo, t: datetime) -> int:
    """Skutečný offset zóny v minutách v okamžiku ``t``."""
    off = _utc(t).astimezone(zona).utcoffset() or timedelta(0)
    return int(off.total_seconds() // 60)


def posun_okamzik(t: datetime, shift_days: int) -> datetime:
    return _utc(t) + timedelta(days=shift_days)


def epoch_ms(t: datetime) -> int:
    return (_utc(t) - EPOCHA) // timedelta(milliseconds=1)


def iso_s_offsetem(t_posunuty: datetime, offset: int) -> str:
    return _utc(t_posunuty).astimezone(timezone(timedelta(minutes=offset))).isoformat(
        timespec="milliseconds")


def posun_den(d: date, shift_days: int) -> str:
    return (d + timedelta(days=shift_days)).isoformat()


def zona_v_case(zony: list, t: datetime) -> ZoneInfo:
    """Zóna platná v ``t`` (seřazené ``(od, iana)``; ``od=None`` = od počátku)."""
    vybrana = None
    for od, iana in zony:
        if od is None or _utc(od) <= _utc(t):
            vybrana = iana
        else:
            break
    return safe_zoneinfo(vybrana)


def pcas(t: datetime, shift_days: int, zony: list) -> PCas:
    off = offset_min(zona_v_case(zony, t), t)
    tp = posun_okamzik(t, shift_days)
    return PCas(epoch_ms(tp), iso_s_offsetem(tp, off), off)


def _odkazy(t: Tajemstvi, hodnoty: dict) -> dict:
    out = {}
    for k, v in hodnoty.items():
        if k in ODKAZY:
            tabulka, novy = ODKAZY[k]
            if v is not None:
                out[novy] = event_uid(t.hmac_key, tabulka, v)
            continue
        out[k] = v
    return out


def _udalost(u: Udalost, t: Tajemstvi, zony) -> PUdalost:
    return PUdalost(
        druh=u.druh, tabulka=u.tabulka, uid=event_uid(t.hmac_key, u.tabulka, u.zdroj_id),
        cas=pcas(u.t_utc, t.shift_days, zony), hodnoty=_odkazy(t, u.hodnoty),
        chybi=dict(u.chybi),
        konec_ms=(epoch_ms(posun_okamzik(u.t_konec_utc, t.shift_days))
                  if u.t_konec_utc is not None else None),
    )


def _denni(d: DenniZaznam, t: Tajemstvi, zony) -> PDenni:
    casy = {}
    for k, v in d.casy.items():
        casy[k] = pcas(v, t.shift_days, zony).iso if v is not None else None
    return PDenni(d.zdroj, d.tabulka, event_uid(t.hmac_key, d.tabulka, d.zdroj_id),
                  posun_den(d.den, t.shift_days), dict(d.hodnoty), casy)


def _profil(p: IntervalProfilu, t: Tajemstvi, zony) -> PProfil:
    return PProfil(
        uid=event_uid(t.hmac_key, "profile_interval", p.klic),
        start=pcas(p.start_utc, t.shift_days, zony) if p.start_utc is not None else None,
        hodnoty=dict(p.hodnoty), iob_settings=[dict(x) for x in p.iob_settings],
        known_valid_since=(pcas(p.known_valid_since, t.shift_days, zony).iso
                           if p.known_valid_since is not None else None),
        reason=p.reason, chybi=dict(p.chybi),
    )


def pseudonymizuj(model: ExportniModel, t: Tajemstvi) -> PseudoModel:
    """Model se skutečným časem → pseudonymní model. ⛔ Nic nečte, nic nemění."""
    zony = model.zony or [(None, None)]
    ud = sorted((_udalost(u, t, zony) for u in model.udalosti),
                key=lambda x: (x.cas.ms, x.tabulka, x.uid))
    vsechny = [u.cas.ms for u in ud]
    return PseudoModel(
        kategorie=dict(model.kategorie),
        udalosti=ud,
        denni=sorted((_denni(d, t, zony) for d in model.denni),
                     key=lambda x: (x.den, x.tabulka, x.uid)),
        profily=[_profil(p, t, zony) for p in model.profily],
        nahrobky=sorted(
            (PNahrobek(n.tabulka, event_uid(t.hmac_key, n.tabulka, n.zdroj_id),
                       epoch_ms(posun_okamzik(n.t_utc, t.shift_days))
                       if n.t_utc is not None else None)
             for n in model.nahrobky),
            key=lambda x: (x.tabulka, x.uid)),
        tz_history_known_since=(pcas(model.tz_history_known_since, t.shift_days, zony).iso
                                if model.tz_history_known_since is not None else None),
        period_from=(iso_s_offsetem(datetime.fromtimestamp(min(vsechny) / 1000, timezone.utc), 0)
                     if vsechny else None),
        period_to=(iso_s_offsetem(datetime.fromtimestamp(max(vsechny) / 1000, timezone.utc), 0)
                   if vsechny else None),
        subjekt=dict(model.subjekt) if model.subjekt is not None else None,
    )
