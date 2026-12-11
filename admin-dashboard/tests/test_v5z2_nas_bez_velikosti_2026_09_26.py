"""V5-Z2 (V5-D K předání): karta NAS na `/system` nespadne, když potvrzenka
`nas_copy_status.json` nemá `model_registry_bytes` (nebo `uploads_bytes`).

Dřív: `filesizeformat(None)` ⇒ 500 na celé stránce `/system` — dohled by
kvůli jednomu chybějícímu číslu nezobrazil nic (ani hlavní zálohu).
DK11: chybějící údaj = „neznámo“, ⛔ ne „0 B“.
"""
from __future__ import annotations

from tests.test_nas_copy_status_2026_09_02 import _cerstvy, _stranka


def _karta(html: str) -> str:
    return html.split('aria-label="Kopie záloh na NAS"')[1].split(
        'aria-label="Záloha celého serveru"'
    )[0]


def test_potvrzenka_bez_model_registry_nespadne(tmp_path):
    nas = _cerstvy()
    nas.pop("model_registry_bytes")
    karta = _karta(_stranka(tmp_path, nas=nas, hlavni=_cerstvy()))
    assert "model-registry neznámo" in karta
    assert "DB 10.3 MB" in karta


def test_potvrzenka_bez_uploadu_nespadne(tmp_path):
    nas = _cerstvy()
    nas.pop("uploads_bytes")
    karta = _karta(_stranka(tmp_path, nas=nas, hlavni=_cerstvy()))
    assert "uploady neznámo" in karta


def test_nula_model_registry_zustava_nula(tmp_path):
    """Regresní pojistka: 0 je legitimní hodnota (Model A shadow neběží),
    ⛔ nesmí se z ní stát „neznámo“."""
    nas = {**_cerstvy(), "model_registry_bytes": 0}
    karta = _karta(_stranka(tmp_path, nas=nas, hlavni=_cerstvy()))
    assert "model-registry 0 Bytes" in karta
