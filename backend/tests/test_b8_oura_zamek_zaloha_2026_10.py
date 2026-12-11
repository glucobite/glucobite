"""⭐ B8-OURA (vlna B8, nález 5 / NEW-INT-29-01) — „záloha při zámku".

Rozhodnutí majitele O-B8-6 **A** (1. 10. 2026), kontrolní SQL 1. 10.:
``zranitelne_ted = 0``, ``podezrele = 0`` ⇒ chyba je v produkční DB čistě
latentní (hrozí po obnově zálohy DB starší než 27. 9. 19:37 UTC); oprava se
přesto dělá.

Dnes: zámek se v ``_sync_sleep`` zjistí správně, ale hned potom se ``raw_json``
přepíše novou položkou ``/sleep`` s jinou připraveností ⇒ při DRUHÉM běhu
``_is_legacy_readiness_score`` zámek nepozná a ``_sync_daily_sleep`` zapíše
skóre spánku ⛔ bez zálohy historického čísla.

Po opravě: při zjištění zámku se historické číslo zazálohuje do
``score_legacy_readiness`` (jako skript O111), v dalším běhu se ``score``
přepíše skutečným skóre spánku. ⛔ Existující zálohu nikdy nepřepsat.
⛔ Řádky po cutoveru (VINT-04) se nezálohují.

Vychází z dočasného ``test_ov5_oura.py`` (příloha OVERENI-AUDIT-2026-10-01.md).
Bez DB (falešný klient i session) — přesné funkce ``_sync_sleep`` +
``_sync_daily_sleep``.
"""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import services.oura_sync_service as oss

DAY = "2026-09-20"
PRED_CUTOVER = datetime(2026, 9, 21, 6, 0, tzinfo=timezone.utc)
PO_CUTOVERU = datetime(2026, 9, 28, 6, 0, tzinfo=timezone.utc)


class _Resp:
    def __init__(self, data):
        self.status_code = 200
        self._d = data

    def json(self):
        return {"data": self._d, "next_token": None}


class _Client:
    def __init__(self, readiness, sleep_score):
        self.sleep = [{"day": DAY, "id": "s1", "type": "long_sleep",
                       "total_sleep_duration": 25000,
                       "readiness": {"score": readiness}}]
        self.daily = [{"day": DAY, "score": sleep_score}]

    async def get(self, url, params=None, headers=None):
        return _Resp(self.daily if url.endswith("/daily_sleep") else self.sleep)


class _Res:
    def __init__(self, rec):
        self.rec = rec

    def scalar(self):
        return self.rec


class _DB:
    def __init__(self, rec):
        self.rec = rec

    async def execute(self, *_a, **_k):
        return _Res(self.rec)

    def add(self, _o):
        raise AssertionError("nemá zakládat nový řádek")


async def _beh(rec, client):
    """Jeden běh synchronizace spánku tak, jak ho skládá ``sync_oura_data``."""
    by_day, legacy = {}, set()
    await oss._sync_sleep(client, _DB(rec), 1, {}, DAY, DAY,
                          sleep_by_day=by_day, legacy_score_days=legacy)
    await oss._sync_daily_sleep(client, _DB(rec), 1, {}, DAY, DAY,
                                sleep_by_day=by_day, legacy_score_days=legacy)
    return legacy


def _radek(score=83, zaloha=None, created_at=PRED_CUTOVER, raw_readiness=83):
    return SimpleNamespace(
        score=score, score_legacy_readiness=zaloha, total_sleep_seconds=25000,
        raw_json={"day": DAY, "readiness": {"score": raw_readiness}},
        created_at=created_at,
    )


def test_1_dva_behy_zmenena_pripravenost_historicke_cislo_se_zazalohuje():
    """⭐ DNES SPADNE (``backup=None``): připravenost 83 → 80, skóre spánku 58.
    Po opravě: záloha 83, skóre 58."""
    rec = _radek()
    c = _Client(readiness=80, sleep_score=58)
    l1 = asyncio.run(_beh(rec, c))
    # běh 1: zamčeno ⇒ skóre se nemění, ale záloha už je
    assert l1 == {datetime(2026, 9, 20).date()}
    assert rec.score == 83
    assert rec.score_legacy_readiness == 83
    assert rec.raw_json["readiness"]["score"] == 80
    # běh 2: řádek je „zálohovaný" ⇒ přepis skutečným skóre spánku
    l2 = asyncio.run(_beh(rec, c))
    assert l2 == set()
    assert rec.score == 58
    assert rec.score_legacy_readiness == 83


def test_2_dva_behy_nezmenena_pripravenost_nove_chovani_o_b8_6():
    """⭐ DNES SPADNE (zůstane 83 navždy): připravenost beze změny. Nové
    chování potvrzené v O-B8-6 A: záloha 83, skóre 58 (= O111 → C)."""
    rec = _radek()
    c = _Client(readiness=83, sleep_score=58)
    asyncio.run(_beh(rec, c))
    assert rec.score == 83 and rec.score_legacy_readiness == 83
    asyncio.run(_beh(rec, c))
    assert rec.score == 58
    assert rec.score_legacy_readiness == 83


def test_3_existujici_zaloha_se_nikdy_neprepise():
    """Řádek už má zálohu 70 (skript O111) ⇒ záloha zůstane 70, skóre se
    aktualizuje jako u každého jiného řádku."""
    rec = _radek(score=83, zaloha=70)
    c = _Client(readiness=83, sleep_score=58)
    asyncio.run(_beh(rec, c))
    asyncio.run(_beh(rec, c))
    assert rec.score_legacy_readiness == 70
    assert rec.score == 58


def test_4_novy_radek_po_cutoveru_83_83_nezamyka_ani_nezalohuje():
    """Pozitivní kontrola VINT-04: řádek založený novým kódem se nezamyká
    a ⛔ nedostane zálohu (jeho ``score`` není historická připravenost)."""
    rec = _radek(created_at=PO_CUTOVERU)
    c = _Client(readiness=83, sleep_score=58)
    legacy = asyncio.run(_beh(rec, c))
    assert legacy == set()
    assert rec.score == 58
    assert rec.score_legacy_readiness is None


def test_5_zamek_zjisteny_az_v_daily_sleep_taky_zazalohuje():
    """Druhé místo zámku: řádek, který ``_sync_sleep`` v tomhle běhu nepotkal
    (``/sleep`` pro den nic nevrátil), zjistí zámek až ``_sync_daily_sleep``
    ⇒ i tam záloha, skóre v tomto běhu beze změny."""
    rec = _radek()

    class _JenDaily(_Client):
        def __init__(self):
            super().__init__(readiness=83, sleep_score=58)
            self.sleep = []

    legacy = asyncio.run(_beh(rec, _JenDaily()))
    assert legacy == {datetime(2026, 9, 20).date()}
    assert rec.score == 83
    assert rec.score_legacy_readiness == 83


def test_6_is_legacy_readiness_score_beze_zmeny():
    """⛔ Funkci sdílí skript O111 — chování se nezměnilo."""
    assert oss._is_legacy_readiness_score(_radek()) is True
    assert oss._is_legacy_readiness_score(_radek(zaloha=83)) is False
    assert oss._is_legacy_readiness_score(_radek(raw_readiness=80)) is False


def test_7_zalohovaci_pomocnik_neprepise_zalohu():
    rec = _radek(score=83, zaloha=70)
    oss._zalohuj_historickou_pripravenost(rec)
    assert rec.score_legacy_readiness == 70
    rec2 = _radek(score=83, zaloha=None)
    oss._zalohuj_historickou_pripravenost(rec2)
    assert rec2.score_legacy_readiness == 83
