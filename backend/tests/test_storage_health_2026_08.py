"""2026-08-04: `/app/data` nebyl zapisovatelny a NIKDO se to nedozvedel.

CO SE STALO V PROVOZU
---------------------
Hostitelsky adresar patril ``root:root``, kontejner bezi jako ``uid=100``.
Bind-mount ``../data:/app/data`` prekryje adresar z obrazu, takze ``chown``
v Dockerfile na nej nema vliv. Zapis tise selhaval:

* cache reportu se neulozila -> report se pocital znovu pri kazdem otevreni,
* **nesly nahrat lekarske dokumenty** — ukazalo by se az u pacientky ve studii.

Selhani bylo pritom zalogovane (``report.cache_write_failed``, ERROR). Jenze se
hlidal PRIZNAK ("spadl request?"), ne STAV ("funguje uloziste?").

CO TENHLE SOUBOR HLIDA
----------------------
Projektove pravidlo — pojistky hlidaji STAV. Testy nize proto overuji obe strany:
uloziste, ktere funguje, se ohlasi jako ``ok``; uloziste, ktere nefunguje, se
ohlasi HLASITE (``error`` + ERROR log) a zaroven **nikdy neshodi start
aplikace** a **nikdy nevypusti cestu ani text vyjimky do verejne odpovedi**.

Spusteni (z adresare backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_storage_health_2026_08.py -q --noconftest
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from config import settings
from utils import storage_health as sh


@pytest.fixture(autouse=True)
def _clean_state():
    sh.reset_for_tests()
    yield
    sh.reset_for_tests()


def _point_upload_dir(monkeypatch, path):
    monkeypatch.setattr(settings, "upload_dir", str(path), raising=False)


# ═══════════════════════════════════════════════════════════════════════════
# 1) FUNGUJICI ULOZISTE
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_writable_dir_reports_ok_and_leaves_nothing_behind(monkeypatch, tmp_path):
    target = tmp_path / "uploads"
    _point_upload_dir(monkeypatch, target)

    snap = await sh.check_upload_dir(force=True, at_startup=True)

    assert snap["state"] == sh.STATE_OK and snap["writable"] is True
    assert snap["checked_at"] and snap["error_type"] is None
    assert target.is_dir(), "test ma adresar rovnou vyrobit (mkdir -p)"
    # Zkusebni soubor se MUSI uklidit — jinak by po kazdem startu prirustal.
    assert list(target.iterdir()) == []


@pytest.mark.asyncio
async def test_probe_is_a_real_write_not_just_an_os_access_check(monkeypatch, tmp_path):
    """Jadro pravidla: kontroluje se STAV zapisu, ne prava v metadatech.

    ``os.access``/``stat`` umi rict "smis zapisovat" i tam, kde zapis realne
    selze (read-only mount, plny disk). Test proto hlida, ze se soubor opravdu
    vytvori a jeho obsah se zpetne precte — sledujeme skutecne volani.
    """
    target = tmp_path / "uploads"
    _point_upload_dir(monkeypatch, target)
    seen: list[str] = []
    real_open = os.open

    def spy_open(path, flags, *a, **kw):
        if sh._PROBE_PREFIX in str(path):
            seen.append(str(path))
        return real_open(path, flags, *a, **kw)

    monkeypatch.setattr(os, "open", spy_open)
    snap = await sh.check_upload_dir(force=True)

    assert snap["state"] == sh.STATE_OK
    assert seen, "test se netvaril jako zapis — nevznikl zadny zkusebni soubor"


def test_readback_mismatch_is_treated_as_failure(monkeypatch, tmp_path):
    """Zapis, ktery "projde", ale data nedosednou (read-only mount, plny disk),
    se NESMI vyhodnotit jako ok."""
    target = tmp_path / "uploads"
    _point_upload_dir(monkeypatch, target)
    monkeypatch.setattr(Path, "read_bytes", lambda self: b"neco jineho")

    result = sh.probe_upload_dir_sync()

    assert result["state"] == sh.STATE_ERROR and result["stage"] == "verify"


# ═══════════════════════════════════════════════════════════════════════════
# 2) ROZBITE ULOZISTE — HLASITE, ALE BEZ PADU
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_unwritable_dir_reports_error_but_never_raises(monkeypatch, tmp_path):
    """Presne incident 2026-08-04: do adresare nejde zapsat.

    Fail-loud, ne fail-stop — funkce nesmi vyhodit (start aplikace na ni ceka),
    ale stav musi byt `error`.
    """
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("jsem soubor, ne adresar")
    _point_upload_dir(monkeypatch, blocker / "uploads")

    snap = await sh.check_upload_dir(force=True, at_startup=True)

    assert snap["state"] == sh.STATE_ERROR and snap["writable"] is False
    assert snap["stage"] == "mkdir" and snap["error_type"]


@pytest.mark.asyncio
async def test_broken_storage_is_visible_in_health_projections(monkeypatch, tmp_path):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    _point_upload_dir(monkeypatch, blocker / "uploads")

    await sh.check_upload_dir(force=True)

    # /api/health je NEAUTENTIZOVANY -> smi obsahovat jen status.
    assert sh.public_status() == {"status": sh.STATE_ERROR}
    # /api/health/ops + dohledove centrum: vic detailu, ale porad zadna cesta
    # ani text vyjimky (info-disclosure).
    ops = sh.ops_status()
    assert ops["state"] == sh.STATE_ERROR and ops["writable"] is False
    assert set(ops) == {"state", "writable", "checked_at", "stage", "error_type"}
    blob = repr(ops)
    assert str(tmp_path) not in blob and "not-a-dir" not in blob


@pytest.mark.asyncio
async def test_probe_crash_degrades_to_unknown_and_does_not_propagate(monkeypatch):
    """I kdyby selhal SAMOTNY test, aplikace se o tom nesmi dozvedet vyjimkou —
    report a uploady jsou mene dulezite nez alarmy a CGM cesta."""
    def boom():
        raise RuntimeError("rozbity probe")

    monkeypatch.setattr(sh, "probe_upload_dir_sync", boom)

    snap = await sh.check_upload_dir(force=True)

    assert snap["state"] == sh.STATE_UNKNOWN


@pytest.mark.asyncio
async def test_error_is_logged_loudly_with_remediation(monkeypatch, tmp_path):
    """ERROR uroven je zamer: structlog telemetry processor z ni udela radek
    v `app_error_log`, takze poruchu vidi i dohledove centrum."""
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    _point_upload_dir(monkeypatch, blocker / "uploads")
    calls: list[tuple] = []
    monkeypatch.setattr(sh.logger, "error", lambda event, **kw: calls.append((event, kw)))
    monkeypatch.setattr(sh.logger, "info", lambda event, **kw: None)

    await sh.check_upload_dir(force=True, at_startup=True)

    assert calls, "nefunkcni uloziste se nezalogovalo na urovni ERROR"
    event, fields = calls[0]
    assert event == "storage.upload_dir.not_writable"
    # Log (na rozdil od HTTP odpovedi) MUSI rict kde a co s tim.
    assert fields["path"] and fields["remediation"] and fields["impact"]
    assert fields["at_startup"] is True


# ═══════════════════════════════════════════════════════════════════════════
# 3) CACHE VYSLEDKU — /api/health se polluje, nesmi zapisovat pri kazdem dotazu
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_result_is_cached_between_checks_but_force_always_measures(
    monkeypatch, tmp_path,
):
    _point_upload_dir(monkeypatch, tmp_path / "uploads")
    probes = {"n": 0}
    real = sh.probe_upload_dir_sync

    def counting():
        probes["n"] += 1
        return real()

    monkeypatch.setattr(sh, "probe_upload_dir_sync", counting)

    await sh.check_upload_dir(force=True)
    await sh.check_upload_dir()                      # v cache -> bez I/O
    await sh.check_upload_dir(max_age_seconds=0)     # vyprsela -> znovu
    await sh.check_upload_dir(force=True)            # vzdy znovu

    assert probes["n"] == 3


def test_last_result_does_no_io_before_any_check():
    """Cteni stavu odkudkoli (i pred prvnim merenim) je bezpecne a rika `unknown`
    — NIKDY falesne `ok`."""
    assert sh.last_result()["state"] == sh.STATE_UNKNOWN
    assert sh.public_status() == {"status": sh.STATE_UNKNOWN}
