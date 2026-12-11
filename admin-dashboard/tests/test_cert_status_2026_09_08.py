"""🔐 Potvrzenka o TLS certifikátu — tři stavy a dvě otázky (2026-09-08).

⭐ PROČ TAHLE KARTA VZNIKLA
Garmin Connect Mobile odmítne server bez platného **veřejného** certifikátu.
⇒ Po expiraci hodinky ⛔ přestanou posílat data a appka v telefonu taky —
a ⛔ **nic to samo neohlásí**. Majitel si všimne, že něco nejde, ⛔ ale ne PROČ.

⭐⭐ A TEĎ TO PODSTATNÉ: MĚŘÍ SE ZVENKU
`scripts/check-cert-expiry.sh` se ptá přes `openssl s_client`, tedy **přesně
tak, jak se ptá Garmin**. ⛔ Čtení souboru z `/etc/letsencrypt/` by nestačilo:
po obnově drží nginx v paměti **starý** certifikát, dokud se nereloadne —
a soubor na disku by v té chvíli ⛔ **lhal**.

🪤 DVĚ PASTI, KTERÉ TENHLE TEST HLÍDÁ
1. ⛔ **Počet dní sám o sobě nestačí.** Self-signed certifikát má platnost
   10 let ⇒ `days_left` by vypadalo ⭐ výborně a Garmin by ho přesto odmítl.
2. ⛔ **Stará potvrzenka ≠ propadlý certifikát.** Znamená „přestali jsme se
   dívat" ⇒ ❔, ⛔ ne poplach. Budit kvůli „nevím" učí poplachy ignorovat.

⛔ Žádná DB, žádná síť — jen dočasné soubory.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

from app.backup_status import (
    STATE_ERROR,
    STATE_OK,
    STATE_UNKNOWN,
    read_cert_status,
    snapshot,
)
from app.policy import CERT_EXPIRY_WARN_DAYS, CERT_STATUS_STALE_AFTER_HOURS

NOW = datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)
_KOREN = Path(__file__).resolve().parents[1]  # admin-dashboard/


def _zapis(path, *, days_left=42, hodin_stare=1.0,
           issuer="C = US, O = Let's Encrypt, CN = R11"):
    checked = NOW - timedelta(hours=hodin_stare)
    path.write_text(
        json.dumps({
            # ⛔ `finished_at`, ⛔ NE `checked_at` — viz test na konci souboru.
            "finished_at": checked.isoformat().replace("+00:00", "Z"),
            "host": "glucobite.example",
            "not_after": "Oct 21 03:54:39 2026 GMT",
            "days_left": days_left,
            "issuer": issuer,
            # ⭐ V5-D (OPS02, 26. 9. 2026): nový skript zapisuje i výsledek
            # ověření řetězu a jména — fixtura modeluje SKUTEČNÝ kontrakt.
            "verify_ok": True,
        }),
        encoding="utf-8",
    )
    return path


# ═══════════════════════════════════════════════════════════════════════════
# 1) Běžný provoz
# ═══════════════════════════════════════════════════════════════════════════

def test_cerstvy_certifikat_s_rezervou_je_OK(tmp_path):
    stav = read_cert_status(_zapis(tmp_path / "c.json"), now=NOW)
    assert stav["state"] == STATE_OK
    assert stav["days_left"] == 42
    assert stav["host"] == "glucobite.example"


def test_prah_se_pta_JESTLI_SELHALA_AUTOMATIKA(tmp_path):
    """⭐⭐ Práh 21 dní ⛔ NENÍ „blíží se konec".

    Certbot obnovuje při **30** zbývajících dnech. ⇒ Když jich zbývá míň
    než 21, obnova měla proběhnout už před ~9 dny a ⛔ neproběhla.
    ⭐ Poplach tedy hlásí **poruchu automatiky**, ⛔ ne blížící se datum —
    a nechává tři týdny na reakci.
    """
    tesne_nad = read_cert_status(
        _zapis(tmp_path / "a.json", days_left=CERT_EXPIRY_WARN_DAYS), now=NOW
    )
    assert tesne_nad["state"] == STATE_OK

    tesne_pod = read_cert_status(
        _zapis(tmp_path / "b.json", days_left=CERT_EXPIRY_WARN_DAYS - 1), now=NOW
    )
    assert tesne_pod["state"] == STATE_ERROR
    assert tesne_pod["reason"] == "expiring_soon"


def test_vyprsely_certifikat_je_PROBLEM(tmp_path):
    """⛔ Nula dní = hodinky už nekomunikují. Skript zápornou hodnotu ořezává
    na nulu právě proto, aby to spadlo do `required_positive`."""
    stav = read_cert_status(_zapis(tmp_path / "c.json", days_left=0), now=NOW)
    assert stav["state"] == STATE_ERROR


# ═══════════════════════════════════════════════════════════════════════════
# 2) 🪤 Past č. 1 — self-signed vypadá skvěle a přitom nefunguje
# ═══════════════════════════════════════════════════════════════════════════

def test_self_signed_s_desetiletou_platnosti_je_PROBLEM(tmp_path):
    """⛔⛔ NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    Kdyby nginx spadl na self-signed certifikát, `days_left` by bylo klidně
    **3650** — ⭐ tedy nejlepší číslo, jaké tahle karta kdy uvidí. A hodinky
    by přesto ⛔ přestaly komunikovat, protože Garmin vyžaduje veřejnou CA.

    ⇒ ⭐ Karta se ⛔ nesmí ptát jen „kolik dní?", ale i **„od koho?"**.
    """
    stav = read_cert_status(
        _zapis(tmp_path / "c.json", days_left=3650, issuer="CN = glucobite-local"),
        now=NOW,
    )
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "wrong_issuer"


def test_chybejici_vydavatel_verdikt_NESHODI(tmp_path):
    """⚠️ Starší potvrzenka nemusí `issuer` mít vůbec.

    ⭐ To ⛔ není důvod tvrdit „špatný vydavatel" — o vydavateli prostě nevíme.
    ⚖️ V5-D (OPS02, audit 2026-09-23, 26. 9. 2026): ⛔ ale ⛔ ani důvod tvrdit ✅.
    Do té doby tu stálo `state == STATE_OK` — test tím zakotvil chybu: selhané
    druhé spojení skriptu (`|| ISSUER=""`) vypadalo jako zdravý certifikát.
    ⇒ ❔ `no_issuer` (⛔ ne 🔴 `wrong_issuer`, ⛔ ne ✅).
    """
    (tmp_path / "c.json").write_text(
        json.dumps({
            "finished_at": (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "days_left": 42,
        }),
        encoding="utf-8",
    )
    stav = read_cert_status(tmp_path / "c.json", now=NOW)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "no_issuer"


# ═══════════════════════════════════════════════════════════════════════════
# 3) 🪤 Past č. 2 — „nevíme" ⛔ není „propadlo"
# ═══════════════════════════════════════════════════════════════════════════

def test_chybejici_potvrzenka_je_NEVIME_ne_porucha(tmp_path):
    """⛔ Kontrola nikdy neběžela ⇒ ❔. ⛔ Nesmí to vypadat jako ✅ ani jako ⛔.
    ⭐ A ve výsledku musí být `path` — aby šlo odlišit „nikdy se nezaložilo"
    od „je to na hostu, ale nedoletlo mountem"."""
    stav = read_cert_status(tmp_path / "neexistuje.json", now=NOW)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["path"]


def test_stara_potvrzenka_je_NEVIME(tmp_path):
    """⭐ Přestali jsme se dívat ⛔ ≠ certifikát propadl.

    ⚠️ Rozdíl proti zálohám: tam „starý status" znamená prokázanou poruchu
    a `read_status` z něj dělá ⛔ `error`. Tady by to byla ⛔ **lež** —
    certifikát může být v naprostém pořádku. ⇒ ❔, ⛔ ne poplach.

    🪤🪤 **PRVNÍ VERZE TOHOHLE TESTU TU CHYBU PUSTILA.** Stálo v něm
    ``assert stav["state"] != STATE_OK`` — což ⭐ projde i pro `error`.
    Kód tedy na zestárlou potvrzenku **budil poplach**, zatímco docstring,
    changelog i příručka tvrdily opak. ⛔ Tři dokumenty a jeden zelený test
    proti jednomu řádku kódu — a pravdu měl ten řádek.
    ⇒ ⭐ **Tvrď PŘESNĚ ten stav, o kterém píšeš v dokumentaci.**
    ``!=`` v assertu na stav je ⛔ skoro vždycky chyba.
    """
    stav = read_cert_status(
        _zapis(tmp_path / "c.json", hodin_stare=CERT_STATUS_STALE_AFTER_HOURS + 1),
        now=NOW,
    )
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "stale"
    # ⛔ A popisek ⛔ NESMÍ posílat člověka hledat spadlý NFS mount a plný NAS.
    assert "NAS" not in str(stav["reason_label"])
    assert "cron" in str(stav["reason_label"])


def test_stara_potvrzenka_NEUMLCI_dochazejici_certifikat(tmp_path):
    """⛔⛔ Nejnebezpečnější kombinace: ⭐ mrtvý cron **a** docházející cert.

    Kdyby zestárlá potvrzenka jen mlčky spadla do ❔, karta by tiše svítila
    „nevíme" a certifikát by za pár týdnů propadl — ⛔ **přesně to selhání,
    kvůli kterému karta vznikla.**

    ⭐ Datum expirace je ale **absolutní fakt** a tím, že jsme přestali měřit,
    se ⛔ nezmění. ⇒ Ze starého razítka se dopočítá dnešní rezerva.
    Tady: 25 dní naměřeno − 10 dní stará potvrzenka = **15** ⇒ pod prahem.
    """
    stav = read_cert_status(
        _zapis(tmp_path / "c.json", days_left=25, hodin_stare=24 * 10),
        now=NOW,
    )
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "expiring_soon_stale"
    assert stav["days_left_extrapolated"] == 15
    # ⚠️ Popisek musí přiznat, že je to DOPOČET, ⛔ ne měření.
    assert "dopoč" in str(stav["reason_label"]).lower()


def test_dopocet_umi_jen_PODSTRELIT(tmp_path):
    """⭐ Pojistka proti tomu, aby se z dopočtu stal falešný klid.

    Dopočet jde ⛔ **jen dolů** (rezerva se časem zmenšuje). Kdyby ho někdo
    obrátil nebo o něj opřel ✅, mlčela by karta právě tehdy, když má křičet.
    """
    stav = read_cert_status(
        _zapis(tmp_path / "c.json", days_left=42, hodin_stare=24 * 5), now=NOW
    )
    assert stav["days_left_extrapolated"] == 37 < 42
    # ⭐ Rezerva je pořád velká ⇒ ❔ „přestali jsme se dívat", ⛔ ne poplach.
    assert stav["state"] == STATE_UNKNOWN


def test_zestarly_vydavatel_se_NEPOSUZUJE(tmp_path):
    """⭐ Ze staré potvrzenky ⛔ nevíme, jestli se vydavatel nezměnil.

    ⇒ Tvrdit „špatná autorita" ze zastaralého údaje se ⛔ nesmí — na rozdíl
    od data expirace, které je absolutní. ⭐ Zbývá ❔.
    """
    stav = read_cert_status(
        _zapis(
            tmp_path / "c.json",
            days_left=90,
            hodin_stare=24 * 5,
            issuer="CN = glucobite-local",
        ),
        now=NOW,
    )
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] != "wrong_issuer"


def test_read_status_neztrati_subject_ani_u_zdraveho_stavu(tmp_path):
    """🪤 Opravená past **na její vlastní úrovni** — ⛔ ne přes certifikát.

    `read_status()` má šest míst, kde vrací výsledek. Pět z nich předávalo
    `subject`, ⛔ šesté (větev ✅ `fresh`) ho zapomínalo ⇒ padalo se na výchozí
    „kopie". ⭐ U tří ze čtyř volajících to náhodou sedělo, takže si toho
    ⛔ nikdo nevšiml.

    ⚠️ **Proč se to netestuje přes certifikát:** `read_cert_status` si popisky
    stejně přepisuje vlastními, takže by tuhle chybu ⛔ **zamaskoval** —
    ověřeno mutací. ⇒ Oprava se musí pojistit tam, kde bydlí.
    """
    from app.backup_status import read_status

    cesta = tmp_path / "s.json"
    cesta.write_text(
        json.dumps({
            "finished_at": (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "db_bytes": 1,
            "uploads_bytes": 1,
        }),
        encoding="utf-8",
    )
    stav = read_status(
        cesta, stale_after_hours=48, now=NOW, subject="kontrola certifikátu"
    )
    assert stav["state"] == STATE_OK
    assert "kontrola certifikátu" in str(stav["reason_label"])
    assert "kopie" not in str(stav["reason_label"])


def test_popisek_mluvi_o_CERTIFIKATU_ne_o_zaloze(tmp_path):
    """🪤 `read_status` má výchozí `subject="kopie"` a jedna ze šesti větví
    ho ⛔ zapomínala předat ⇒ zdravý certifikát hlásil *„kopie prokazatelně
    doběhla a byla ověřená na cíli"*.

    ⭐ U tří ze čtyř volajících byla ta výchozí hodnota náhodou správně —
    ⛔ proto si toho nikdo nevšiml. **Výchozí hodnota, která je pro většinu
    volajících správná, je past, ⛔ ne pohodlí.**
    """
    stav = read_cert_status(_zapis(tmp_path / "c.json"), now=NOW)
    popisek = str(stav["reason_label"])
    assert "kopie" not in popisek.lower()
    assert "certifikát" in popisek.lower()


def test_nesmyslny_obsah_je_NEVIME(tmp_path):
    for obsah in ("", "{rozbité", "[]", '{"host": "x"}'):
        cesta = tmp_path / "c.json"
        cesta.write_text(obsah, encoding="utf-8")
        assert read_cert_status(cesta, now=NOW)["state"] == STATE_UNKNOWN, obsah


# ═══════════════════════════════════════════════════════════════════════════
# 4) Zapojení do celku
# ═══════════════════════════════════════════════════════════════════════════

def test_snapshot_nese_cert_vedle_zaloh(tmp_path):
    """⭐ Jedna funkce pro obrazovku i pro poplach — ⛔ ne dvě cesty, které se
    můžou rozejít."""
    vysledek = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=tmp_path / "b.json",
        server_backup_path=tmp_path / "c.json",
        cert_path=_zapis(tmp_path / "cert.json"),
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
        now=NOW,
    )
    # ⭐ 2026-09-17: ze čtyř je PĚT (`cleanup` — úklid dat).
    # ⭐⭐ Tenhle assert ten přírůstek CHYTIL při prvním spuštění, přesně na to
    # tu je: ⛔ nová potvrzenka se ⛔ nesmí dostat do produkce, aniž by o ní
    # někdo vědomě rozhodl. ⇒ Množina se ⛔ nepamatuje, ⭐ hlídá.
    assert set(vysledek) == {
        "backup",
        "backup_nas",
        "server_backup",
        "cert",
        "cleanup",
    }
    assert vysledek["cert"]["state"] == STATE_OK


def test_poplach_na_cert_existuje_a_mluvi_o_DUSLEDKU():
    """⚠️ „Certifikát vyprší" nikoho neprobudí. ⭐ „Hodinky přestanou posílat
    data" ano. ⇒ Text poplachu musí říct DŮSLEDEK, ⛔ ne jen fakt."""
    from app.alerting import ALERTS

    assert "cert" in ALERTS
    text = ALERTS["cert"].message.lower()
    assert "certifik" in text
    assert "hodinky" in text or "data" in text


# G-2 (19. 11. 2026): test_redeploy_mountuje_potvrzenku_certifikatu, test_potvrzenka_ma_razitko_finished_at
# a test_skript_nesaha_na_klice_ani_env -> test_cert_status_soukrome_2026_11_19.py
# (čtou soukromé deploy/redeploy.sh a scripts/check-cert-expiry.sh, veřejný export je nenese).


# ═══════════════════════════════════════════════════════════════════════════
# 5) 🪤🪤 STRÁNKA SE MUSÍ DOOPRAVDY VYKRESLIT
#
# ⛔⛔ Všechny testy výš můžou být zelené a `/system` přesto spadne.
# Přesně to se stalo: panel sahal na `policy.CERT_EXPIRY_WARN_DAYS`, ⛔ jenže
# `policy` v globálech šablon VŮBEC NENÍ. Stránka by shodila `UndefinedError`
# **v okamžiku, kdy potvrzenka poprvé vznikne** — ⛔ tedy až na serveru.
#
# ⭐ Proč to nechytil žádný existující test: ve všech byl certifikát ❔
# s `days_left = None`, takže se ta větev ⛔ NIKDY nevyhodnotila.
# ⇒ **Test, který kreslí jen prázdný stav, netestuje obrazovku.**
# ═══════════════════════════════════════════════════════════════════════════

import re  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.config import DashboardSettings  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.test_server_backup_status_2026_09_02 import FakeApiClient  # noqa: E402

#: ⭐ Text HODNOTY v řádku, ⛔ ne slovo z nápovědy. Nápověda o dopočtu mluví
#: taky, takže hledat jen „DOPOČET" by dělalo test ⛔ nastálo zelený.
_DOPOCET_MARKER = "DOPOČET ze zestárlé kontroly"


def _vykresli_system(tmp_path, cert_soubor=None) -> str:
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        backup_status_path=str(tmp_path / "backup_status.json"),
        nas_copy_status_path=str(tmp_path / "nas_copy_status.json"),
        server_backup_status_path=str(tmp_path / "server_backup_status.json"),
        cert_status_path=str(cert_soubor or (tmp_path / "chybi.json")),
    )
    with TestClient(
        create_app(api_client=FakeApiClient(), settings=settings),
        base_url="https://testserver",
    ) as client:
        login = client.get("/login")
        csrf = re.search(r'name="login_csrf_token" value="([^"]+)"', login.text)
        assert csrf is not None
        assert client.post(
            "/login",
            data={
                "email": "admin@example.test",
                "password": "fixture-only",
                "login_csrf_token": csrf.group(1),
            },
            headers={"Origin": "https://testserver"},
            follow_redirects=False,
        ).status_code == 303
        stranka = client.get("/system")
    assert stranka.status_code == 200, "⛔ /system spadlo"
    return stranka.text


def _cerstva_potvrzenka(path, **kw):
    """⭐ Razítko od SKUTEČNÉHO teď — stránka si `now` nebere z testu."""
    ted = datetime.now(timezone.utc)
    data = {
        "finished_at": ted.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": "glucobite.example",
        "not_after": "Oct 21 03:54:39 2026 GMT",
        "days_left": 42,
        "issuer": "C = US, O = Let's Encrypt, CN = R11",
        "verify_ok": True,  # ⭐ V5-D (OPS02) — kontrakt nového skriptu
    }
    data.update(kw)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_system_se_vykresli_kdyz_potvrzenka_EXISTUJE(tmp_path):
    """⛔⛔ TEST, KTERÝ TU MĚL BÝT OD ZAČÁTKU."""
    html = _vykresli_system(tmp_path, _cerstva_potvrzenka(tmp_path / "cert.json"))
    assert "TLS certifikát" in html
    # ⚠️ Hledá se CELÁ vykreslená hodnota. ⛔ Samotné „21" je na stránce
    # i v nápovědě ⇒ test by zůstal zelený, i kdyby se práh přestal posílat
    # a Jinja by na jeho místo vykreslila prázdno (ověřeno mutací).
    assert f"42 dnů (práh {CERT_EXPIRY_WARN_DAYS})" in html


def test_system_se_vykresli_i_bez_potvrzenky(tmp_path):
    """⭐ Prázdný stav ⛔ nesmí zmizet — ❔ musí být vidět."""
    html = _vykresli_system(tmp_path)
    assert "TLS certifikát" in html


def test_zdravy_certifikat_se_NEVYDAVA_za_dopocet(tmp_path):
    """🪤 `Undefined is not none` je v Jinja **TRUE**.

    ⇒ Kdyby se na chybějící klíč sáhlo tečkou místo `.get()`, vykreslil by se
    ⛔ „DOPOČET" i nad čerstvě změřeným certifikátem.
    """
    html = _vykresli_system(tmp_path, _cerstva_potvrzenka(tmp_path / "cert.json"))
    # ⚠️ Hledá se PŘESNÝ text hodnoty, ⛔ ne slovo „DOPOČET" — to je i
    # v nápovědě k řádku a test by tím byl ⛔ nastálo zelený omylem.
    assert _DOPOCET_MARKER not in html


def test_zestarla_potvrzenka_se_na_strance_PRIZNA(tmp_path):
    """⭐ Když se čísla dopočítávají, obrazovka to musí ⛔ přiznat."""
    stare = datetime.now(timezone.utc) - timedelta(hours=24 * 6)
    html = _vykresli_system(
        tmp_path,
        _cerstva_potvrzenka(
            tmp_path / "cert.json",
            finished_at=stare.strftime("%Y-%m-%dT%H:%M:%SZ"),
            days_left=30,
        ),
    )
    assert _DOPOCET_MARKER in html
    assert "24 dnů" in html  # ⭐ 30 naměřeno − 6 dní stáří


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
