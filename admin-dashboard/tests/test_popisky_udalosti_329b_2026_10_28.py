"""329b (Zbytky B8) — popisky serverových událostí v dohledu, 28. 10. 2026.

Backend loguje ``diagnostics.purge_failed``, ``account.files_path_unverifiable``
a ``account.trash_unverifiable``; telemetrie je zachytí a `/errors` je ukáže
v řezu „typ chyby“. Do 28. 10. jen syrový slug ⇒ správce nevěděl, co to
znamená a co dělat.

⭐ Proti dohledu bez popisků (1.17.7 před 329b) padá: `server_event_label`
v `app.policy` neexistuje a stránka ukazuje jen slug.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import main
from app.policy import SERVER_EVENT_LABELS, server_event_label

UDALOSTI = (
    "diagnostics.purge_failed",
    "account.files_path_unverifiable",
    "account.trash_unverifiable",
)


@pytest.mark.parametrize("slug", UDALOSTI)
def test_tri_udalosti_maji_cesky_popisek_a_co_delat_2026_10_28(slug):
    popisek = server_event_label(slug)
    assert popisek is not None, slug
    nazev, vysvetleni = popisek
    assert nazev.strip() and vysvetleni.strip()
    assert "Co dělat" in vysvetleni, slug


def test_neznamy_slug_zustane_syrovy_nikdy_nevyhazuje_2026_10_28():
    assert server_event_label("neco.uplne_noveho") is None
    assert server_event_label(None) is None
    assert server_event_label(42) is None
    assert set(UDALOSTI) <= set(SERVER_EVENT_LABELS)


def _render_errors(kind_rows):
    tpl = main.TEMPLATES.get_template("errors.html")
    slices = {"kind": kind_rows}
    data = {
        "window": "7d",
        "total_rows": 3,
        "total_events": 3,
        "channels": {"mobile": {}, "server": {"slices": slices, "pipeline": {"state": "alive"}}},
        "slices": slices,
    }
    request = SimpleNamespace(url=SimpleNamespace(path="/errors"))
    return tpl.render(
        request=request,
        csrf_token="x",
        provoz={},
        history_window="7d",
        sources={"errors": {"state": "ok", "data": data}},
    )


def test_stranka_errors_ukaze_popisek_i_slug_2026_10_28():
    rows = [
        {"key": slug, "events": 1, "rows": 1, "last_seen": None}
        for slug in UDALOSTI
    ] + [{"key": "TimeoutError", "events": 2, "rows": 1, "last_seen": None}]
    html = _render_errors(rows)
    for slug in UDALOSTI:
        nazev, _ = SERVER_EVENT_LABELS[slug]
        assert slug in html, slug  # ⛔ slug nezmizí (DK11)
        assert nazev in html, slug
    assert "TimeoutError" in html  # neznámý typ dál syrově
