"""✨ POZNÁMKY MATICE VERZÍ SE MUSÍ VYKRESLIT — a ⛔ nesmí pustit HTML z dat.

🪤 **Co se stalo (10. 9. 2026, doloženo snímkem z provozu).** Na `/patients`,
sekce „🔢 Co má nainstalované", se doslova vypisovalo:

    ⭐⭐ **Pacient si sám řekne, která zařízení používá** — Menu → …

Poznámky v `app/versions.py` jsou psané markdownem (`**tučně**`, `` `kód` ``),
ale šablona je vykreslovala jako **holý text**. ⇒ Zvýraznění, které mělo
pomoct rychle najít podstatné, větu naopak zaneřádilo hvězdičkami.

⛔ **Tři stavy, z nichž jeden je zakázaný.** Buď se markdown nepíše, nebo se
renderuje — ⛔ ale „je tam a nikdo ho nerenderuje" je nejhorší: text tvrdí,
že je formátovaný, a není.

⭐ **Zvolená cesta: renderovat, ⛔ ale NE přes `|safe`.** Dohled nikde
nevkládá HTML z dat (`textContent` v `dashboard.js`, k-anonymita, jen LAN)
a tohle ⛔ nesmí být první výjimka — `|safe` je souhlas napořád a nikdo ho
v šabloně nepřečte jako riziko. `note_html` proto **nejdřív escapuje všechno**
a **teprve pak** převede právě dva vzory. ⇒ Značky vznikají jen z literálů
ve `versions.py`, ⛔ nikdy ze vstupu.

⚠️ **Všechno podstatné se tu tvrdí nad VYKRESLENOU STRÁNKOU**, ⛔ ne nad
řetězcem ve `versions.py`. Test, který kontroluje vstup místo výstupu, by
tenhle nález ⛔ nezachytil — vstup byl celou dobu v pořádku.
"""
import pytest

from app.versions import (
    APP_COMPATIBILITY,
    BACKEND_COMPATIBILITY,
    WIDGET_COMPATIBILITY,
    app_version_verdict,
    note_html,
    note_plain,
)
from tests.conftest import envelope, patient, patient_ops_data


#: Poznámky, jaké by dovnitř dostal jen útočník (nebo hodně nešťastný překlep).
#: ⭐ Každá míří na jinou část escapování: značka, atribut s událostí, uvozovka
#: (útěk z `title="…"`), apostrof a syrový ampersand.
_HOSTILE = [
    '<script>alert(1)</script>',
    '<img src=x onerror="alert(1)">',
    'uvozovka " a apostrof \' uprostřed věty',
    '<a href="javascript:alert(1)">klikni</a>',
    'AT&T & spol.',
]


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⛔ NA OBRAZOVCE ⛔ NESMÍ BÝT DOSLOVNÉ `**`
# ═══════════════════════════════════════════════════════════════════════════


def test_patients_page_has_no_literal_asterisks(fake_api, admin_client):
    """🔴 Přesně ten snímek z provozu. Stránka Pacienti ukazuje poznámku
    k verzi APK i k verzi widgetu — v žádné z nich ⛔ nesmí zůstat `**`."""
    fake_api.patient_ops = envelope(
        data=patient_ops_data([
            patient(
                label="P-aa11bb",
                app={
                    "version": "1.3.1+7", "os": "android", "os_sdk": 36,
                    "widget_version": "1.26.0",
                    "widget_version_at": "2026-09-10T05:00:00Z",
                },
            ),
        ])
    )
    page = admin_client.get("/patients")
    assert page.status_code == 200
    assert "**" not in page.text, (
        "⛔ Na vykreslené stránce Pacienti je doslovné `**` — poznámka se "
        "vypisuje jako holý text místo zvýraznění (nález 10. 9. 2026)."
    )
    # ⭐ A ⛔ nestačí, že `**` zmizely — musí se opravdu VYKRESLIT.
    assert "<strong>" in page.text
    assert 'class="note-code"' in page.text


def test_system_page_has_no_literal_asterisks(admin_client):
    """`/system` kreslí poznámky backendu, dohledu i widgetu (`WIDGET_SYSTEM_NOTE`
    má `**per pacient**` a `**Pacienti**` hned ve dvou větách)."""
    page = admin_client.get("/system")
    assert page.status_code == 200
    assert "**" not in page.text
    assert "<strong>" in page.text


def test_tooltip_is_plain_text_without_markers(fake_api, admin_client):
    """🪤 `title="…"` je ta část, na kterou se dá nejsnáz zapomenout: HTML se
    v atributu ⛔ nevykreslí, takže tam ⛔ nesmí jít `note_html` — a syrová
    poznámka by tam zase nechala `**`. ⇒ `note_plain`."""
    page = admin_client.get("/patients")
    assert 'title="' in page.text
    # Kdyby v `title=` skončilo HTML, escapovalo by se na `&lt;strong&gt;`.
    assert "&lt;strong&gt;" not in page.text
    assert "&lt;code" not in page.text


# ═══════════════════════════════════════════════════════════════════════════
# 2) 🔴 BEZPEČNOST — poznámka ⛔ NEMÁ jak pustit HTML ven
# ═══════════════════════════════════════════════════════════════════════════


#: ⭐ Jediné dvě značky, které smí z filtru vylézt. Test níž je odstraní
#: a pak tvrdí, že ⛔ NEZBYLA ani jedna špičatá závorka — tedy že všechno
#: ostatní je escapované.
_ALLOWED_TAGS = ('<strong>', '</strong>', '<code class="note-code">', '</code>')


@pytest.mark.parametrize("hostile", _HOSTILE)
def test_note_html_escapes_everything_first(hostile):
    """⭐ Celá bezpečnostní úvaha je v POŘADÍ: escape nad vším, teprve pak
    zvýraznění. ⇒ Vstup může přispět jen obsahem MEZI značkami, a ten je
    v tu chvíli už inertní.

    ⭐ Tvrzení je schválně **negativní a úplné**: ⛔ nevyjmenovává, co všechno
    je zakázané (na to se dá zapomenout), ale odstraní dvě povolené značky
    a řekne, že ⛔ **nic dalšího značkou být nemůže**.
    """
    rendered = str(note_html(hostile))
    zbytek = rendered
    for tag in _ALLOWED_TAGS:
        zbytek = zbytek.replace(tag, "")
    assert "<" not in zbytek and ">" not in zbytek, (
        f"⛔ Z poznámky {hostile!r} vylezla značka mimo <strong>/<code>: "
        f"{rendered!r}"
    )
    # ⭐ A ty znaky se ⛔ neztratily — jsou tam jako escapovaný TEXT.
    if "<" in hostile:
        assert "&lt;" in rendered
    if '"' in hostile:
        assert "&#34;" in rendered
    if "'" in hostile:
        assert "&#39;" in rendered
    if "&" in hostile:
        assert "&amp;" in rendered


def test_note_html_lets_through_only_the_two_intended_tags():
    """⭐ Auditovatelnost: z filtru mohou vylézt PRÁVĚ dvě značky. Kdyby
    někdo přidal třetí (odkaz, obrázek), spadne tohle."""
    rendered = str(note_html("**tučně** a `kód` a <b>ne</b>"))
    assert rendered == (
        "<strong>tučně</strong> a <code class=\"note-code\">kód</code> a "
        "&lt;b&gt;ne&lt;/b&gt;"
    )


def test_hostile_note_stays_inert_on_the_rendered_page(fake_api, admin_client):
    """⭐ Tvrzení nad VYKRESLENOU stránkou, ⛔ ne nad funkcí: poznámka se
    dosadí do matice a projde celou cestou přes šablonu (tělo i `title=`)."""
    APP_COMPATIBILITY["9.9.9"] = {
        "verdict": "ok",
        "note": '<script>alert(1)</script> a <img src=x onerror="alert(1)"> a "'
                ' plus **tučně**',
    }
    try:
        fake_api.patient_ops = envelope(
            data=patient_ops_data([
                patient(label="P-zz99xx",
                        app={"version": "9.9.9+1", "os": "android", "os_sdk": 36}),
            ])
        )
        page = admin_client.get("/patients")
        assert page.status_code == 200
        assert "<script>alert(1)</script>" not in page.text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
        assert "<img src=x" not in page.text
        assert 'onerror="alert(1)"' not in page.text
        # ⭐ Zvýraznění z TÉŽE poznámky přitom funguje — escapování ⛔ nezabilo
        # to, kvůli čemu se filtr psal.
        assert "<strong>tučně</strong>" in page.text
    finally:
        APP_COMPATIBILITY.pop("9.9.9", None)


def test_hostile_note_never_breaks_the_render():
    """⛔ Kosmetika poznámky ⛔ nesmí být důvod, proč se nezobrazí Pacienti.
    ⇒ Filtr nevyhazuje ani nad tvarem, který nikdy neměl přijít."""
    for junk in (None, 3.14, b"bajty", object(), ["seznam"]):
        assert isinstance(str(note_html(junk)), str)
        assert isinstance(note_plain(junk), str)


def test_note_plain_strips_markers_but_keeps_the_sentence():
    assert note_plain("**Pacienti** → `versions.py`") == "Pacienti → versions.py"
    # ⛔ `note_plain` ⛔ NIC neescapuje — o to se stará Jinja v atributu.
    # ⭐ Kdyby escapovala i tady, escapovalo by se dvakrát („&amp;lt;").
    assert note_plain("<b>") == "<b>"


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⛔ ABY SE `**` NEMOHLY VRÁTIT ROZBITÉ
# ═══════════════════════════════════════════════════════════════════════════


def _all_notes():
    for name, matrix in (
        ("APP_COMPATIBILITY", APP_COMPATIBILITY),
        ("BACKEND_COMPATIBILITY", BACKEND_COMPATIBILITY),
        ("WIDGET_COMPATIBILITY", WIDGET_COMPATIBILITY),
    ):
        for version, entry in matrix.items():
            yield f"{name}[{version!r}]", entry["note"]


def test_every_matrix_note_has_paired_markers():
    """⚠️ `**` bez páru se ⭐ ZÁMĚRNĚ nespolkne — zůstane doslova na obrazovce.
    ⇒ Musí ho odchytit test, ⛔ ne tester na snímku z provozu."""
    for where, note in _all_notes():
        assert note.count("**") % 2 == 0, (
            f"⛔ {where}: lichý počet `**` — zvýraznění nemá pár a hvězdičky "
            "by se vypsaly doslova."
        )
        assert note.count("`") % 2 == 0, (
            f"⛔ {where}: lichý počet backticků — `kód` nemá pár."
        )


def test_every_matrix_note_renders_without_markers():
    """⭐ Nejtvrdší tvrzení celého souboru: **žádná** poznámka v matici,
    ani ta, kterou dnes na obrazovce nikdo nevidí, po vykreslení neobsahuje
    doslovné `**`. ⇒ Nová poznámka s rozbitým markdownem shodí test."""
    for where, note in _all_notes():
        rendered = str(note_html(note))
        assert "**" not in rendered, f"⛔ {where}: po vykreslení zůstalo `**`."
        assert "`" not in rendered, f"⛔ {where}: po vykreslení zůstal backtick."
        assert "**" not in note_plain(note), f"⛔ {where}: `**` v `title=`."


def test_dynamic_notes_are_rendered_too():
    """⚠️ Ne všechny poznámky jsou v matici — část jich funkce skládají za
    běhu (neznámá verze, nečitelné číslo, stará zpráva z hodinek) a **taky**
    obsahují markdown. ⛔ Ani ty nesmí končit hvězdičkou na obrazovce."""
    for raw in (None, "nesmysl", "9.9.9+1"):
        verdict = app_version_verdict(raw)
        assert "**" not in str(note_html(verdict["note"]))
        assert "`" not in str(note_html(verdict["note"]))


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
