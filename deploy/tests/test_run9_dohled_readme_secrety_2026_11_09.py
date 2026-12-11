"""RUN9-DOHLED-README (9. 11. 2026): navod k dohledu musi rict o VSECH souborech, bez kterych nejdou upozorneni.

Modelova situace: provozovatel zapne ``GB_DOHLED_ALERTING=true`` a da do ``deploy/dohled-secrets/`` jen
``ha-webhook-url`` (tak to dnes rika tabulka v ``deploy/README-dohled.md``). Hlidac upozorneni se ale bez
``admin-username`` a ``admin-password`` vubec nespusti (``admin-dashboard/app/main.py`` ``_build_alert_watcher``
=> ``alert_watcher.disabled_missing_or_invalid_config`` jen v logu) => zadna zprava nikdy neprijde a nikdo nevi proc.

Druha past: karty zaloh na strance System. Dohled cte stav zaloh ze souboru ``/data/*_status.json``
(``admin-dashboard/app/config.py``), vzor ``deploy/docker-compose.example.yml`` je do dohledu nepripojuje
(verejna instalace je nevyrabi - zalohy jsou rucni, ``deploy/README.md`` krok 10). Pripojit je "naslepo" nejde:
chybejici zdrojovy soubor by Docker vyrobil jako prazdnou SLOZKU (past N9 u nginx). => karty ukazuji
``nevime`` a navod to musi rict, aby to provozovatel nebral jako poruchu.

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import re
from pathlib import Path

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent
_README = _DEPLOY / "README-dohled.md"
_COMPOSE = _DEPLOY / "docker-compose.example.yml"
_MAIN = _REPO / "admin-dashboard" / "app" / "main.py"


def _telo_funkce(zdroj: str, jmeno: str) -> str:
    zacatek = zdroj.index(f"def {jmeno}(")
    dalsi = re.search(r"^def |^async def ", zdroj[zacatek + 1:], flags=re.M)
    return zdroj[zacatek: zacatek + 1 + dalsi.start()] if dalsi else zdroj[zacatek:]


def _secrety_hlidace() -> tuple[set[str], set[str]]:
    telo = _telo_funkce(_MAIN.read_text(encoding="utf-8"), "_build_alert_watcher")
    povinne = set(re.findall(r'read_runtime_secret\("([a-z0-9-]+)"\)', telo))
    volitelne = set(re.findall(r'_optional_secret\("([a-z0-9-]+)"\)', telo))
    return povinne, volitelne


def test_hlidac_ma_povinne_prihlaseni_2026_11_09():
    """Pojistka testu: kdyby se kod zmenil, test musi znovu porovnat skutecnost."""
    povinne, volitelne = _secrety_hlidace()
    assert {"ha-webhook-url", "admin-username", "admin-password"} <= povinne
    assert volitelne, "hlidac nema zadny volitelny kanal - zkontroluj test"


def test_readme_jmenuje_vsechny_soubory_hlidace_2026_11_09():
    text = _README.read_text(encoding="utf-8")
    povinne, volitelne = _secrety_hlidace()
    chybi = sorted(n for n in povinne | volitelne if f"`{n}`" not in text)
    assert not chybi, f"deploy/README-dohled.md nezminuje soubory hlidace: {chybi}"


def test_readme_rika_ze_bez_prihlaseni_upozorneni_nejdou_2026_11_09():
    text = _README.read_text(encoding="utf-8")
    radek = next((r for r in text.splitlines() if "GB_DOHLED_ALERTING" in r and "|" in r), "")
    assert "admin-username" in radek and "admin-password" in radek, (
        "radek tabulky GB_DOHLED_ALERTING musi rict, ze bez admin-username / admin-password upozorneni nejdou"
    )
    # Hlidac se prihlasuje k backendu jako spravce - navod musi rict, jak ten ucet vznikne.
    assert "create_dashboard_admin.py" in text


def test_compose_nepripojuje_neexistujici_potvrzenky_zaloh_2026_11_09():
    compose = _COMPOSE.read_text(encoding="utf-8")
    dohled = compose[compose.index("\n  dohled:"):]
    dohled = dohled[: dohled.index("\nvolumes:")]
    dohled = "\n".join(r for r in dohled.splitlines() if not r.strip().startswith("#"))
    assert "_status.json" not in dohled and "_failures.json" not in dohled, (
        "verejna instalace potvrzenky zaloh nevyrabi - bind mount chybejiciho souboru = prazdna slozka"
    )


def test_readme_vysvetluje_karty_zaloh_nevime_2026_11_09():
    text = _README.read_text(encoding="utf-8")
    odstavce = [o for o in re.split(r"\n\s*\n|\n- ", text) if "záloh" in o.lower() and "Systém" in o]
    assert any("❔" in o and "nevíme" in o.lower() for o in odstavce), (
        "README-dohled.md musi rict, ze karty zaloh na strance Systém ukazuji ❔ nevime a proc"
    )
