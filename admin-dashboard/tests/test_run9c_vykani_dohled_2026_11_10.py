"""RUN9c (10. 11. 2026) -- strážce: dohled čtenáři VYKÁ, stejně jako web.

Požadavek (od webu, majitel „ano, udělat hned"): všechny hlášky, vysvětlivky
(otazníky ?), rady na kartách (např. karta záloh „spusť znovu
admin-dashboard/deploy/redeploy.sh“) a texty v admin-dashboardu přepsat na
vykání.

Co se kontroluje (jen LIDSKÉ texty, ne komentáře pro vývojáře):

* šablony ``app/templates/*.html`` bez Jinja komentářů ``{# … #}`` a HTML
  komentářů ``<!-- … -->``,
* řetězcové literály v ``app/**/*.py`` (vč. částí f-stringů) BEZ docstringů
  -- docstringy a ``#`` komentáře čte jen vývojář,
* ``app/static/*.js`` bez komentářů.

Výjimky (zdůvodněné):

* **citace v „…“** se vynechávají -- jsou to doslovné texty mobilní appky
  (např. „Mezitím se změnil účet — připoj senzor znovu.“) nebo doslovná slova
  majitele; dohled je cituje, ne jimi mluví ke čtenáři,
* **„Tvůj server“** je název funkce / vlny vydání (vlastní jméno),
* **„buď … nebo“** je spojka (nejde o rozkaz „buď opatrný“) ⇒ „buď“ projde jen
  tehdy, když za ním v tomtéž textu následuje „nebo“,
* tvary ``oprav`` / ``obnov`` se nehlídají -- jsou to i 2. pády množného čísla
  („fronta oprav“), falešné shody by převážily,
* zakončení ``-eš/-íš/-áš`` hlídá obecný vzor; ``nejspíš``, ``příliš``,
  ``spíš``, ``keš``, ``guláš``, ``náš``, ``váš``, ``též`` jsou příslovce /
  podstatná jména / zájmena, ne 2. osoba.
"""

from __future__ import annotations

import ast
import pathlib
import re

APP = pathlib.Path(__file__).resolve().parents[1] / "app"

_SLOVA = (
    "spusť|zkontroluj|klikni|máš|nemáš|tvůj|tvoje|tvoji|tvého|tvém|tvému|tvou|tvá|"
    "tvých|tvým|tvými|otevři|podívej|nastav|zadej|vyber|ulož|přihlas|ověř|smaž|"
    "můžeš|nemůžeš|musíš|nemusíš|chceš|nechceš|najdeš|uvidíš|buď|ti|tě|tobě|tebe|"
    "tebou|sis|ses|jsi|nejsi|bys|víš|nevíš|vidíš|nevidíš|dej|udělej|pošli|zavolej|"
    "zkus|doplň|vrať|zapni|vypni|použij|přidej|odeber|počkej|pusť|projdi|mrkni|"
    "koukni|přečti|stáhni|restartuj|nainstaluj|vytvoř|zjisti|sleduj|ignoruj|"
    "potvrď|změň|vyplň|odhlas|připoj|odpoj|aktualizuj|nech|řekni|napiš|založ|"
    "porovnej|nasaď|hledej|uprav|přepni|nahraj|zálohuj|odstraň|řeš|neřeš|"
    "kontroluj|kontaktuj|přepiš|zvaž|rozhodni|vyřeš|hlídej|pohlídej|ber|vezmi|"
    "opakuj|přejdi|jdi|zapiš|zeptej|nezapomeň|pamatuj|neodkládej|počítej|předej|"
    "rekni|všimni|spust|zkontroluj"
)
_TYKANI = re.compile(r"(?<![\w-])(" + _SLOVA + r")(?![\w-])", re.IGNORECASE)
_DRUHA_OSOBA = re.compile(r"(?<![\w-])(\w+(?:eš|íš|áš))(?![\w-])", re.IGNORECASE)
_NE_DRUHA_OSOBA = {"nejspíš", "příliš", "spíš", "keš", "guláš", "náš", "váš", "též"}
_CITACE = re.compile(r"„[^“\"\n]{0,200}[“\"]")
_VLASTNI_JMENA = re.compile(r"Tvůj server")


def _py_texty(zdroj: str):
    strom = ast.parse(zdroj)
    docstringy = set()
    for uzel in ast.walk(strom):
        if isinstance(uzel, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            telo = uzel.body
            if (
                telo
                and isinstance(telo[0], ast.Expr)
                and isinstance(telo[0].value, ast.Constant)
                and isinstance(telo[0].value.value, str)
            ):
                docstringy.add(id(telo[0].value))
    # f-string = JoinedStr z kousků; čte se VCELKU (jinak by „Buď … {x} … nebo“
    # nebo „⭐ Doplň “ + „řádek“ rozpadlo na kusy) a kousky se nečtou podruhé.
    uvnitr_fstringu = set()
    for uzel in ast.walk(strom):
        if isinstance(uzel, ast.JoinedStr):
            casti = []
            for cast in uzel.values:
                uvnitr_fstringu.add(id(cast))
                if isinstance(cast, ast.Constant) and isinstance(cast.value, str):
                    casti.append(cast.value)
                else:
                    casti.append("{}")
            yield uzel.lineno, "".join(casti)
    for uzel in ast.walk(strom):
        if (
            isinstance(uzel, ast.Constant)
            and isinstance(uzel.value, str)
            and id(uzel) not in docstringy
            and id(uzel) not in uvnitr_fstringu
        ):
            yield uzel.lineno, uzel.value


def _bez_komentaru_sablony(zdroj: str) -> str:
    nahrad = lambda m: "\n" * m.group(0).count("\n")  # noqa: E731 -- drží čísla řádků
    zdroj = re.sub(r"\{#.*?#\}", nahrad, zdroj, flags=re.S)
    return re.sub(r"<!--.*?-->", nahrad, zdroj, flags=re.S)


def _bez_komentaru_js(zdroj: str) -> str:
    zdroj = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), zdroj, flags=re.S)
    return re.sub(r"(?m)(^|[^:\\'\"])//.*$", r"\1", zdroj)


def _nalezy_v_textu(text: str, kde: str, radek: int) -> list[str]:
    nalezy = []
    for i, line in enumerate(text.splitlines()):
        cisty = _VLASTNI_JMENA.sub(" ", _CITACE.sub(" ", line))
        for m in _TYKANI.finditer(cisty):
            slovo = m.group(1)
            if slovo.lower() == "buď" and re.search(r"\bnebo\b", cisty[m.end(): m.end() + 400]):
                continue  # spojka „buď … nebo“
            nalezy.append(f"{kde}:{radek + i}: „{slovo}“ … {cisty[max(0, m.start() - 40): m.end() + 40]}")
        for m in _DRUHA_OSOBA.finditer(cisty):
            if m.group(1).lower() in _NE_DRUHA_OSOBA:
                continue
            nalezy.append(f"{kde}:{radek + i}: „{m.group(1)}“ … {cisty[max(0, m.start() - 40): m.end() + 40]}")
    return nalezy


def _vsechny_nalezy() -> list[str]:
    nalezy: list[str] = []
    for soubor in sorted(APP.rglob("*")):
        kde = soubor.relative_to(APP).as_posix()
        if soubor.suffix == ".py":
            for radek, text in _py_texty(soubor.read_text(encoding="utf-8")):
                nalezy += _nalezy_v_textu(text, kde, radek)
        elif soubor.suffix == ".html":
            nalezy += _nalezy_v_textu(_bez_komentaru_sablony(soubor.read_text(encoding="utf-8")), kde, 1)
        elif soubor.suffix == ".js":
            nalezy += _nalezy_v_textu(_bez_komentaru_js(soubor.read_text(encoding="utf-8")), kde, 1)
    return nalezy


def test_dohled_ctenari_vyka_zadne_tykani_v_lidskych_textech():
    nalezy = _vsechny_nalezy()
    assert not nalezy, "Tykání v lidských textech dohledu:\n" + "\n".join(nalezy)


def test_rada_karty_zaloh_je_vykana():
    """Konkrétní příklad z požadavku: rada na kartě záloh."""
    system = (APP / "templates" / "system.html").read_text(encoding="utf-8")
    assert "spusť znovu" not in system
    assert "Spusťte znovu" in system or "spusťte znovu" in system


def test_strazce_opravdu_chyta_tykani_a_pousti_vyjimky():
    """Strážce sám nesmí být slepý (mutace) ani přísný na výjimky."""
    assert _nalezy_v_textu("Spusť znovu redeploy.sh", "x", 1)
    assert _nalezy_v_textu("když to vidíš, běží starší backend", "x", 1)
    assert _nalezy_v_textu("Když ti tu někdo chybí", "x", 1)
    assert not _nalezy_v_textu("Spusťte znovu redeploy.sh; když to vidíte", "x", 1)
    assert not _nalezy_v_textu("Buď kopie neproběhla, nebo soubor chybí.", "x", 1)
    assert not _nalezy_v_textu("appka napíše „připoj senzor znovu.“", "x", 1)
    assert not _nalezy_v_textu("vlna Syai + R1 + Tvůj server; nejspíš příliš", "x", 1)
