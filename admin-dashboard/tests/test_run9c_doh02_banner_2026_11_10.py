"""RUN9c (10. 11. 2026) -- DOH-02: banner o soukromí bez „majitele“.

VR-9: veřejný snímek DOH-02 ukazoval červený pruh „…Odůvodnění stálo na tom,
že **majitel je jediný pacient**… projdi znovu docs/BACKLOG.md“. Majitel
k tomu doslova: *„3 ne"*.

Kdy se pruh ukazuje: backend (`admin_dashboard_service.privacy_review_state`)
pošle ``privacy.review == "required"``, jakmile je skutečných pacientů víc,
než kolik kryje potvrzené rozhodnutí (bez potvrzení = od 2. pacienta). Na
veřejné instalaci s rodinou / víc lidmi tedy svítí běžně.

Řešení: pruh ⛔ neschovat (pojistka soukromí se nesmí ztratit potichu, DK11),
ale mluvit obecně a vykat: žádný „majitel“, žádný interní ``docs/BACKLOG.md``
a místo toho říct, KDE se rozhodnutí potvrzuje (konfigurace serveru a dohledu).
"""
from __future__ import annotations

# Čistý self-host klient (bez konfigurace produkce) — sdílená fixtura z U14.
from tests.test_u14_dohled_konfigurace_2026_10_18 import bez_env, selfhost_client  # noqa: F401

PRUH = 'role="alert" aria-label="Rozhodnutí o soukromí je nutné zvážit znovu"'


def _prehled(klient, fake_api, *, review, real_patients, potvrzeno=True):
    data = fake_api.responses["/overview"]["data"]
    privacy = data["privacy"]
    privacy.update({"review": review, "real_patients": real_patients})
    if not potvrzeno:
        for key in ("review_confirmed_for", "review_confirmed_on", "review_confirmed_ref"):
            privacy.pop(key, None)
        privacy["review_limit"] = 1
    if "review_confirmed_ref" in privacy:
        # Odkaz na zápis je DATA z konfigurace backendu (fixtura nese text
        # produkce „…Rozhodnutí majitele…“) — hlídáme texty dohledu, ne data.
        privacy["review_confirmed_ref"] = "zapis-o14a"
    data["accounts"] = {"total": real_patients, "active": real_patients}
    return klient.get("/").text


def test_verejna_instalace_pruh_bez_majitele_a_bez_internich_docs(selfhost_client, fake_api):
    """Čistý self-host (bez potvrzení), 2 pacienti ⇒ pruh svítí, ale obecně."""
    text = _prehled(selfhost_client, fake_api, review="required", real_patients=2, potvrzeno=False)
    assert PRUH in text  # ⛔ pojistka nezmizela
    assert "majitel" not in text.lower()
    assert "docs/BACKLOG.md" not in text
    assert "projdi" not in text
    # ⭐ místo toho řekne, kde se rozhodnutí potvrzuje
    assert "PRIVACY_REVIEW_CONFIRMED_FOR" in text
    assert "DASHBOARD_PRIVACY_REVIEW_CONFIRMED" in text
    assert "Zvažte" in text


def test_produkce_s_potvrzenim_pruh_ani_radek_neuvadi_majitele(admin_client, fake_api):
    """Konfigurace produkce: 3. pacient nad potvrzení i tichý ✅ řádek u 2."""
    text = _prehled(admin_client, fake_api, review="required", real_patients=3)
    assert PRUH in text and "29. 9. 2026" in text
    assert "majitel" not in text.lower()
    text = _prehled(admin_client, fake_api, review="not_required", real_patients=2)
    assert "Rozhodnutí o soukromí potvrzeno" in text
    assert "majitel" not in text.lower()


def test_zadna_stranka_dohledu_nemluvi_o_majiteli(admin_client):
    """RUN9-NAL-DOHLED-AUTORSKE-TEXTY: týž případ i na Pacientech („…všimne majitel sám“)."""
    import re

    for cesta in ("/", "/patients", "/system", "/models", "/errors", "/foods",
                  "/accounts-consents", "/study", "/provenance"):
        text = re.sub(r"<script.*?</script>", "", admin_client.get(cesta).text, flags=re.S)
        text = text.replace("Rozhodnutí majitele 29. 9. 2026", "")  # data fixtury (odkaz na zápis)
        assert "majitel" not in text.lower(), cesta


def test_prehled_bez_pruhu_taky_bez_majitele(selfhost_client, fake_api):
    """Vysvětlivky karet na Přehledu (🔒 Ochrana souhrnů, 🧑‍⚕️ Skutečných pacientů)."""
    text = _prehled(selfhost_client, fake_api, review="not_required", real_patients=1)
    assert "majitel" not in text.lower()
