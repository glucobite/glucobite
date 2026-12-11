"""B-2 (KONTROLA-VLNA-SYAI-R1-SERVER, 28. 10. 2026): ``/version-info`` řekne
appce, že server zná zdroj ``syai_app``.

PROČ
----
APK 1.37 proti serveru < 1.48.0 posílá Syai na server, který zdroj nezná
(201 + ``rejected_items`` ``unknown_source``) a kurzor se posune ⇒ body by
se na server už nikdy nedostaly. Appka se podle ``modules.cgm_syai`` pozná,
že push Syai má smysl. Starší server pole nepošle ⇒ appka ví „nevíme"
(DK11: chybějící ≠ vypnuto).

🔴 Dnes spadne: ``modules`` klíč ``cgm_syai`` nemá.
"""
from __future__ import annotations

import asyncio

from routers import version_info as vi


def test_moduly_hlasi_ze_server_zna_syai_2026_10_28():
    moduly = vi.server_modules()
    assert moduly["cgm_syai"] is True


def test_cgm_syai_je_v_odpovedi_endpointu_jen_jako_bool_2026_10_28():
    body = asyncio.run(vi.version_info())
    assert body["modules"]["cgm_syai"] is True
    assert isinstance(body["modules"]["cgm_syai"], bool)


def test_cgm_syai_odpovida_schematu_prijmu_2026_10_28():
    """``cgm_syai`` smí být True jen tehdy, když příjem zdroj opravdu bere."""
    from typing import get_args

    from schemas.glucose import GlucoseSourceLiteral

    assert "syai_app" in get_args(GlucoseSourceLiteral)
    assert vi.server_modules()["cgm_syai"] is True
