"""RUN9-PI5-BOOT (9. 11. 2026): navod Raspberry Pi nesmi slibovat start Pi 5 z USB "rovnou".

Modelova situace: BFU koupi Pi 5 s levnym 3A zdrojem a USB SSD, navod mu rekne, ze Pi 5 "umi
nabehnout z USB disku rovnou". Podle oficialni dokumentace Raspberry Pi (raspberry-pi.html, nacteno
9. 11. 2026) je ale se 3A zdrojem start z USB ve vychozim stavu VYPNUTY a USB zarizeni dostanou jen
600 mA misto 1,6 A; doporuceny zdroj je 27W USB-C. => Pi nenabehne a BFU nevi proc.

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

from pathlib import Path

_NAVOD = Path(__file__).resolve().parents[2] / "docs" / "self-host" / "NAVOD-RASPBERRY-TAILSCALE.md"


def _text() -> str:
    return _NAVOD.read_text(encoding="utf-8")


def test_neslibuje_pi5_usb_boot_rovnou_2026_11_09():
    assert "Pi 5 a novější Pi 4 umí naběhnout z USB / NVMe disku rovnou" not in _text()


def test_pi5_zdroj_27w_a_600ma_2026_11_09():
    text = _text()
    assert "27W" in text
    assert "600 mA" in text
    assert "usb_max_current_enable=1" in text


def test_pi4_pi5_oznaceno_neovereno_2026_11_09():
    text = _text()
    sekce = text[text.index("Spouštění ze SSD"):]
    sekce = sekce[: sekce.index("## 1️⃣")]
    assert "neověřeno" in sekce  # Sestava 1.0.0 (majitel 7. 12.): bez ⏳, stačí věcné „neověřeno“
    assert "raspberrypi.com/documentation" in sekce
