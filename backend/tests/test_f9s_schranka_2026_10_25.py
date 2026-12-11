"""F9-S (25. 10. 2026) — přijímací schránka, dokumenty, K-F9-1, K-F9-2.

⭐ Dnes spadne (``services/donation_schranka.py``, ``dokumenty``, endpointy,
migrace 0106 ani allowlist historie neexistují) → po implementaci projde.
Bez DB: adresa schránky, odvozené klíče, HTTP přes ``httpx.MockTransport``
(⛔ žádná síť), dokumenty, plánovač vypnutý ⇒ ⛔ DB dotaz, K-F9-2 allowlist,
migrace 0106, logy bez klíčů. S DB (``@pytest.mark.db``, Zkušebna): ruční
i automatické odeslání, odvolání do schránky, chyby (DK11), výmaz účtu (K-F9-1).
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session, make_transient_to_detached

import models  # noqa: F401 — registrace háku K9
from config import settings
from models import user_profile_history as H
from models.user_app_settings import UserAppSettings
from services import donation_schranka as S
from services.donation import dokumenty as D
from services.donation import konfigurace as K

BACKEND = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8787"


# ───────────────────────────────────────────────────────── adresa schránky ──

@pytest.mark.parametrize("url, ok", [
    ("", False), ("   ", False),
    ("https://schranka.example.org", True), ("https://schranka.example.org/", True),
    ("http://schranka.example.org", False),  # ⛔ http mimo smyčku
    ("http://127.0.0.1:8787", True), ("http://localhost:8787", True),
    ("https://user:heslo@schranka.example.org", False),
    ("https://schranka.example.org/?token=x", False),
    ("ftp://schranka.example.org", False), ("nesmysl", False),
])
def test_adresa_schranky_jen_https_nebo_smycka_2026_10_25(monkeypatch, url, ok):
    monkeypatch.setattr(settings, "donation_dropbox_url", url)
    assert K.schranka_nastavena() is ok
    if ok:
        assert not K.adresa_schranky().endswith("/")


def test_vychozi_schranka_nenastavena_2026_10_25():
    assert settings.donation_dropbox_url == ""
    assert settings.donation_dropbox_timeout_s == 30
    assert settings.donation_dropbox_max_bytes == 26_214_400
    assert K.schranka_nastavena() is False


# ──────────────────────────────────────────────────────── odvozené klíče ──

def test_klic_a_token_deterministicke_a_nespojitelne_2026_10_25():
    k1, k2 = b"\x01" * 32, b"\x02" * 32
    d1, d2 = str(uuid.uuid4()), str(uuid.uuid4())
    klic = S.klic_objektu(k1, d1)
    assert klic == S.klic_objektu(k1, d1) and len(klic) == 32
    assert all(c in "0123456789abcdef" for c in klic)
    assert klic != S.klic_objektu(k1, d2) != S.klic_objektu(k2, d1)
    tok = S.mazaci_token(k1, d1)
    assert len(tok) == 64 and tok != S.mazaci_token(k1, d2)
    assert klic not in tok  # jiný účel HMAC ⇒ jiná hodnota
    # Kanonický otisk = SHA-256 UTF-8 hex řetězce tokenu (= Worker).
    assert S.otisk_tokenu(tok) == hashlib.sha256(tok.encode("utf-8")).hexdigest()
    assert S.otisk_tokenu(tok.upper()) == S.otisk_tokenu(tok)


# ───────────────────────────────────────────────── HTTP (MockTransport) ──

def _mock(monkeypatch, handler):
    zachyceno: list[httpx.Request] = []

    def _h(req: httpx.Request) -> httpx.Response:
        zachyceno.append(req)
        return handler(req)

    monkeypatch.setattr(settings, "donation_dropbox_url", URL)
    monkeypatch.setattr(S, "_transport", httpx.MockTransport(_h))
    return zachyceno


@pytest.mark.asyncio
async def test_nahrani_201_a_409_exists_je_uspech_2026_10_25(monkeypatch):
    stavy = iter([201, 409])

    def _h(r):
        st = next(stavy)
        if st == 201:
            return httpx.Response(201, json={"key": "d/" + "a" * 32})
        return httpx.Response(409, json={"error": {"code": "exists", "message": "x"}})

    req = _mock(monkeypatch, _h)
    await S._nahraj("/v1/drop/" + "a" * 32, b"age-encryption.org/v1\n", {"x-gb-delete-hash": "b" * 64})
    await S._nahraj("/v1/drop/" + "a" * 32, b"age-encryption.org/v1\n", {"x-gb-delete-hash": "b" * 64})
    assert req[0].method == "PUT" and req[0].url.path == "/v1/drop/" + "a" * 32
    assert req[0].headers["x-gb-delete-hash"] == "b" * 64
    assert req[0].headers["content-length"] == str(len(b"age-encryption.org/v1\n"))
    assert req[0].headers["content-type"] == "application/octet-stream"


@pytest.mark.asyncio
@pytest.mark.parametrize("stav, kod, zapis", [
    (413, "too_large", "dropbox_rejected:too_large"),
    (400, "not_age", "dropbox_rejected:not_age"),
    (429, "quota_exceeded", "dropbox_rejected:quota_exceeded"),
    (409, "neco_jineho", "dropbox_rejected:neco_jineho"),
    (500, None, "dropbox_rejected:server_error"),
])
async def test_odmitnuti_schrankou_dropbox_rejected_2026_10_25(monkeypatch, stav, kod, zapis):
    _mock(monkeypatch, lambda r: httpx.Response(
        stav, json={"error": {"code": kod, "message": "m"}} if kod else None))
    with pytest.raises(S.OdeslaniChyba) as e:
        await S._nahraj("/v1/drop/" + "a" * 32, b"x", {})
    assert e.value.status == 502 and e.value.reason_code == S.R_DROPBOX_REJECTED
    assert e.value.kod_pro_zapis == zapis and len(zapis) <= 48
    assert (zapis in S.OPAKOVATELNE) is (stav in (429, 500))


@pytest.mark.asyncio
async def test_nedostupna_schranka_dropbox_unreachable_2026_10_25(monkeypatch):
    def _h(r):
        raise httpx.ConnectError("spojení odmítnuto", request=r)

    _mock(monkeypatch, _h)
    with pytest.raises(S.OdeslaniChyba) as e:
        await S._nahraj("/v1/drop/" + "a" * 32, b"x", {})
    assert (e.value.status, e.value.reason_code) == (502, S.R_DROPBOX_UNREACHABLE)
    assert URL not in e.value.message  # ⛔ adresa do zprávy


@pytest.mark.asyncio
async def test_bez_adresy_nic_neodesle_2026_10_25(monkeypatch):
    zavolano = []
    monkeypatch.setattr(S, "_transport", httpx.MockTransport(
        lambda r: zavolano.append(r) or httpx.Response(201)))
    monkeypatch.setattr(settings, "donation_dropbox_url", "")
    with pytest.raises(S.OdeslaniChyba) as e:
        await S._nahraj("/v1/drop/" + "a" * 32, b"x", {})
    assert (e.value.status, e.value.reason_code) == (409, S.R_DROPBOX_NOT_CONFIGURED)
    assert await S._smaz_ve_schrance("a" * 32, "b" * 64) == "failed"
    assert zavolano == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stav, vysledek", [(204, "deleted"), (404, "not_found"),
                                            (500, "failed"), (401, "failed")])
async def test_smazani_ve_schrance_2026_10_25(monkeypatch, stav, vysledek):
    req = _mock(monkeypatch, lambda r: httpx.Response(stav))
    assert await S._smaz_ve_schrance("a" * 32, "b" * 64) == vysledek
    assert req[0].method == "DELETE" and req[0].url.path == "/v1/drop/" + "a" * 32
    assert req[0].headers["x-gb-delete-token"] == "b" * 64


# ───────────────────────────────────────────── plánovač: výchozí VYPNUTO ──

class _Zakazana:
    """Session factory, která spadne při jakémkoli použití (⛔ DB dotaz)."""

    def __call__(self):
        raise AssertionError("⛔ DB dotaz při vypnutém darování / bez schránky")


@pytest.mark.asyncio
async def test_automat_bez_flagu_ani_adresy_nedela_db_dotaz_2026_10_25(monkeypatch):
    monkeypatch.setattr(settings, "donation_enabled", False)
    monkeypatch.setattr(settings, "donation_dropbox_url", URL)
    assert await S.odesli_cekajici(_Zakazana()) == 0
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_dropbox_url", "")
    assert await S.odesli_cekajici(_Zakazana()) == 0


@pytest.mark.asyncio
async def test_tik_bez_schranky_neposila_2026_10_25(monkeypatch):
    from tasks import donation_export_monitor as M

    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_dropbox_url", "")

    async def _due(db, limit):
        return []

    async def _nesmi(*_a, **_k):
        raise AssertionError("⛔ odesílání bez schránky")

    class _SF:
        def __call__(self):
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *a):
            return False

    import services.donation.sluzba as sluzba

    monkeypatch.setattr(sluzba, "due_uzivatele", _due)
    monkeypatch.setattr(S, "odesli_cekajici", _nesmi)
    assert await M.jeden_tik(_SF()) == 0


@pytest.mark.asyncio
async def test_tik_se_schrankou_posila_2026_10_25(monkeypatch):
    from tasks import donation_export_monitor as M

    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_dropbox_url", URL)
    volano = []

    async def _due(db, limit):
        return []

    async def _posli(sf, *a, **k):
        volano.append(sf)
        return 2

    class _SF:
        def __call__(self):
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *a):
            return False

    import services.donation.sluzba as sluzba

    monkeypatch.setattr(sluzba, "due_uzivatele", _due)
    monkeypatch.setattr(S, "odesli_cekajici", _posli)
    sf = _SF()
    await M.jeden_tik(sf)
    assert volano == [sf]


# ───────────────────────────────────────────────────────────── dokumenty ──

def test_dokumenty_navrh_ve_trech_jazycich_2026_10_25():
    for lang in ("cs", "en", "sk"):
        d = D.dokumenty(lang)
        assert d["status"] == "approved" and d["lang"] == lang and d["reason_code"] is None
        assert d["version"] and d["documents"]
        for doc in d["documents"]:
            assert doc["id"] and doc["title"] and doc["body_markdown"]
    # ⭐ RUN10 (majitel 13. 11. 2026 „slovo navrh -> smazat vsude“): bez NÁVRH.
    assert "NÁVRH" not in D.dokumenty("cs")["documents"][0]["body_markdown"]
    assert "DRAFT" not in D.dokumenty("en")["documents"][0]["body_markdown"]


@pytest.mark.parametrize("lang, cekam", [(None, "cs"), ("", "cs"), ("de", "cs"),
                                         ("EN", "en"), ("sk-SK", "sk"), ("cs_CZ", "cs")])
def test_dokumenty_jazyk_chybi_cs_2026_10_25(lang, cekam):
    assert D.dokumenty(lang)["lang"] == cekam


def test_dokumenty_vadny_soubor_dk11_2026_10_25(tmp_path):
    (tmp_path / "cs.json").write_text(json.dumps({
        "status": "draft", "version": "1", "documents": [
            {"id": "a", "title": "A", "body_markdown": "x"}]}), encoding="utf-8")
    (tmp_path / "en.json").write_text("{nesmysl", encoding="utf-8")
    d = D.dokumenty("en", slozka=tmp_path)  # vadný en ⇒ cs
    assert d["lang"] == "cs" and d["status"] == "draft"
    assert D.dokumenty("sk", slozka=tmp_path)["lang"] == "cs"  # chybí sk ⇒ cs
    (tmp_path / "cs.json").write_text(json.dumps({"status": "hotovo", "version": "1",
                                                  "documents": []}), encoding="utf-8")
    d = D.dokumenty("cs", slozka=tmp_path)
    assert d["status"] == "unavailable" and d["documents"] == []
    assert d["reason_code"] == D.R_DOCUMENTS_UNAVAILABLE


# ─────────────────────────────────────────────── schémata a tvar API ──

def test_schemata_aditivni_2026_10_25():
    from schemas.donation import (
        DonationDocumentsOut,
        DonationRevocationSendOut,
        DonationSendOut,
        DonationStatus,
        PackageOut,
    )

    for pole in ("dropbox_configured", "last_sent_at", "next_send_after"):
        assert pole in DonationStatus.model_fields
    assert DonationStatus.model_fields["dropbox_configured"].default is False
    assert {"sent_at", "send_error"} <= set(PackageOut.model_fields)
    assert DonationSendOut(status="sent").status == "sent"
    assert DonationRevocationSendOut().drops_failed == 0
    assert DonationDocumentsOut(status="draft", lang="cs").documents == []


def test_routy_schranky_existuji_2026_10_25():
    from routers.donation import router

    cesty = {(r.path, tuple(sorted(r.methods))) for r in router.routes}
    assert ("/donation/packages/{package_id}/send", ("POST",)) in cesty
    assert ("/donation/revocation/send", ("POST",)) in cesty
    assert ("/donation/documents", ("GET",)) in cesty


def test_kody_odeslani_unikatni_a_bez_kolize_2026_10_25():
    assert len(set(S.SEND_REASON_CODES)) == len(S.SEND_REASON_CODES)
    assert not set(S.SEND_REASON_CODES) & set(K.REASON_CODES)


# ───────────────────────────────────────── H-4 a logy bez tajemství ──

def test_http_klient_jen_v_modulu_schranky_2026_10_25():
    """⭐ Exportér ``services/donation/**`` dál nic neodesílá (H-4); httpx jen
    ``services/donation_schranka.py``."""
    zdroj = (BACKEND / "services" / "donation_schranka.py").read_text(encoding="utf-8")
    assert "import httpx" in zdroj
    for p in (BACKEND / "services" / "donation").rglob("*.py"):
        assert "httpx" not in p.read_text(encoding="utf-8"), p.name


def test_logy_schranky_bez_klicu_tokenu_a_donor_id_2026_10_25():
    strom = ast.parse((BACKEND / "services" / "donation_schranka.py").read_text(encoding="utf-8"))
    zakazane = {"klic", "tok", "token", "hash_", "taj", "donor_id", "data", "zaklad", "ident"}
    nalezy = []
    for n in ast.walk(strom):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger"):
            for kw in n.keywords:
                jmena = {x.id for x in ast.walk(kw.value) if isinstance(x, ast.Name)}
                if jmena & zakazane or kw.arg in zakazane | {"url", "key"}:
                    nalezy.append((n.lineno, kw.arg))
    assert not nalezy, f"⛔ log s tajemstvím: {nalezy}"


# ─────────────────────────────────────────────── K-F9-2 allowlist ──

def _perzistentni(obj, session: Session):
    make_transient_to_detached(obj)
    session.add(obj)
    return obj


def _historie(session: Session) -> list:
    return [o for o in session.new if isinstance(o, H.UserProfileHistory)]


def test_k_f9_2_nightscout_url_do_historie_nejde_2026_10_25():
    s = Session()
    a = _perzistentni(UserAppSettings(id=1, user_id=5, settings={
        "alarm_hypo_threshold": 3.9, "nightscout_url": "https://ns.example/?token=x"}), s)
    a.settings = {"alarm_hypo_threshold": 3.5, "nightscout_url": "https://ns2.example/?token=y",
                  "theme_mode": "dark", "pens": [{"name": "Moje pero"}]}
    H._zachyt(s, None, None)
    assert [(r.field, r.old_value, r.new_value) for r in _historie(s)] == [
        ("alarm_hypo_threshold", 3.9, 3.5)]
    assert a.settings["nightscout_url"] == "https://ns2.example/?token=y"  # ⛔ hodnotu nemění


def test_k_f9_2_zalozeni_a_prepis_bez_stare_jen_allowlist_2026_10_25():
    s = Session()
    s.add(UserAppSettings(user_id=9, settings={"nightscout_url": "x", "glucose_unit": "mmol",
                                               "influx_token": "t"}))
    H._zachyt(s, None, None)
    assert [r.field for r in _historie(s)] == ["glucose_unit"]
    assert "nightscout_url" not in H.SLEDOVANE_KLICE_NASTAVENI
    for k in H.SLEDOVANE_KLICE_NASTAVENI:
        assert not any(z in k for z in ("url", "token", "password", "secret", "key", "name"))


# ─────────────────────────────────────────────── K-F9-1 (bez DB) ──

@pytest.mark.asyncio
async def test_k_f9_1_chyba_zjisteni_darovani_vymaz_neblokuje_2026_10_25():
    from services.data_subject_service import _stav_darovani_pred_vymazem

    class _Boom:
        def begin_nested(self):
            raise RuntimeError("db pryč")

    out = await _stav_darovani_pred_vymazem(_Boom(), 1)
    assert out == {"had_donation": None, "donation_revoked": None,
                   "donation_sent_not_revoked": None}


def test_k_f9_1_odpoved_vymazu_aditivni_2026_10_25():
    from routers.data_subject import AccountDeleteResponse

    r = AccountDeleteResponse(user_id=1, total_rows=0, files_deleted=0, deleted={})
    assert r.had_donation is None and r.donation_sent_not_revoked is None


# ───────────────────────────────────────────────────────── migrace 0106 ──

def test_migrace_0106_retez_a_aditivni_2026_10_25():
    verze = BACKEND / "migrations" / "versions"
    spec = importlib.util.spec_from_file_location("m0106", verze / "0106_darovani_schranka.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0106", "0105")
    dedici = [p.name for p in verze.glob("*.py")
              if 'down_revision = "0105"' in p.read_text(encoding="utf-8")]
    assert dedici == ["0106_darovani_schranka.py"]
    zdroj = (verze / "0106_darovani_schranka.py").read_text(encoding="utf-8")
    assert '"sent_at"' in zdroj and '"send_error"' in zdroj
    assert '"drop_key"' not in zdroj  # ⛔ klíč objektu se neukládá
    assert "import models" not in zdroj and "from models" not in zdroj
    from models.donation import DonationPackage

    assert "drop_key" not in DonationPackage.__table__.c
    assert DonationPackage.__table__.c["sent_at"].nullable


# ═════════════════════════════════════════════════════════════ s DB ══

ENABLE = {"categories": {}, "interval_days": 7, "adult_and_own_data": True,
          "consent_version": "5"}


def _chyba(r) -> dict:
    body = r.json()
    assert isinstance(body.get("error"), dict), r.text
    return body["error"]


class _SF:
    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *a):
        return False


class _FalesnaSchranka:
    """Paměťová schránka podle kontraktu (PUT / DELETE), ⛔ síť."""

    def __init__(self):
        self.objekty: dict[str, tuple[bytes, str | None]] = {}
        self.pozadavky: list[httpx.Request] = []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.pozadavky.append(r)
        cesta = r.url.path
        if r.method == "PUT" and cesta.startswith(("/v1/drop/", "/v1/revoke/")):
            pref = "d/" if cesta.startswith("/v1/drop/") else "r/"
            klic = pref + cesta.rsplit("/", 1)[-1]
            if klic in self.objekty:
                return httpx.Response(409, json={"error": {"code": "exists", "message": "x"}})
            self.objekty[klic] = (r.content, r.headers.get("x-gb-delete-hash"))
            return httpx.Response(201, json={"key": klic})
        if r.method == "DELETE" and cesta.startswith("/v1/drop/"):
            klic = "d/" + cesta.rsplit("/", 1)[-1]
            obj = self.objekty.get(klic)
            tok = r.headers.get("x-gb-delete-token", "")
            if obj is None or obj[1] != hashlib.sha256(tok.encode()).hexdigest():
                return httpx.Response(404, json={"error": {"code": "not_found", "message": "x"}})
            del self.objekty[klic]
            return httpx.Response(204)
        return httpx.Response(404)


def _zapni(monkeypatch, tmp_path, *, schranka=True):
    """Flag + schránka (falešná, ⛔ síť). ⭐ Bez ``pyrage``: balíček se do odchozí
    složky zapíše přímo (``_priprav_balicek``) — odeslání šifrování nepotřebuje.
    Skutečnou stavbu + šifrování kryje ``test_skutecny_balicek_…`` (pyrage)."""
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_outbox_dir", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "donation_min_free_disk_bytes", 0)
    fs = _FalesnaSchranka()
    monkeypatch.setattr(S, "_transport", httpx.MockTransport(fs))
    monkeypatch.setattr(settings, "donation_dropbox_url", URL if schranka else "")
    # RUN9 (9. 11. 2026): bez veřejného klíče příjemce se NIC neodešle (fail-closed,
    # test_run9_darovani_naostro_2026_11_09.py) ⇒ VYMYŠLENÝ příjemce jen v paměti testu.
    try:
        import pyrage

        rec = str(pyrage.x25519.Identity.generate().to_public())
    except ImportError:
        rec = "age1" + "q" * 58  # bez pyrage jen tvar; šifrování se tu nepoužije
        monkeypatch.setattr(K, "sifrovani_dostupne", lambda: True)
    monkeypatch.setattr(settings, "donation_recipients", f"test={rec}")
    return None, fs


AGE = b"age-encryption.org/v1\n-> X25519 vymysleno\n--- vymysleno\n" + b"\x00" * 64


async def _priprav_balicek(client, auth_headers, db, uid):
    """Souhlas + zapnuté darování + identita + 1 balíček ``ready`` se souborem."""
    from models.donation import KIND_DATA, PKG_READY, DonationPackage, DonationSettings
    from services.consent_service import ConsentService
    from services.donation import odchozi
    from services.donation.identita import zaloz_identitu

    await ConsentService(db).grant(uid, "data_donation", version=5, locale="cs")
    db.add(DonationSettings(user_id=uid, enabled=True, categories={}, interval_days=1,
                            cursor={}, next_due_at=datetime.now(timezone.utc)))
    ident, _t = await zaloz_identitu(db, uid)
    did = uuid.uuid4()
    db.add(DonationPackage(user_id=uid, identity_id=ident.id, donation_id=did, kind=KIND_DATA,
                           status=PKG_READY, trigger="manual", package_seq=1,
                           file_name=f"{did}.gbdonation", size_bytes=len(AGE),
                           ready_at=datetime.now(timezone.utc)))
    await db.commit()
    odchozi.zapis_atomicky(uid, f"{did}.gbdonation", AGE)
    odchozi.zapis_atomicky(uid, f"{did}.preview.txt", b"nahled")
    return (await client.get("/api/v1/donation/packages", headers=auth_headers)).json()[0]


@pytest.mark.db
@pytest.mark.asyncio
async def test_status_bez_schranky_dropbox_configured_false_2026_10_25(client, auth_headers):
    r = await client.get("/api/v1/donation/status", headers=auth_headers)
    assert r.status_code == 200
    b = r.json()
    assert b["dropbox_configured"] is False
    assert b["last_sent_at"] is None and b["next_send_after"] is None


@pytest.mark.db
@pytest.mark.asyncio
async def test_dokumenty_i_pri_vypnutem_darovani_2026_10_25(client, auth_headers):
    assert settings.donation_enabled is False
    r = await client.get("/api/v1/donation/documents?lang=sk", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["lang"] == "sk"
    assert (await client.get("/api/v1/donation/documents")).status_code == 401


@pytest.mark.db
@pytest.mark.asyncio
async def test_rucni_odeslani_a_opakovani_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    from services.donation import odchozi

    uid = test_user.id
    _, fs = _zapni(monkeypatch, tmp_path)
    p = await _priprav_balicek(client, auth_headers, db, uid)
    r = await client.post(f"/api/v1/donation/packages/{p['id']}/send", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sent" and r.json()["sent_at"]
    assert len(fs.objekty) == 1
    klic, (obsah, otisk) = next(iter(fs.objekty.items()))
    assert klic.startswith("d/") and len(klic) == 34 and len(otisk) == 64
    assert obsah == AGE
    assert odchozi.precti(uid, f"{p['donation_id']}.gbdonation") is None  # soubor pryč
    assert odchozi.precti(uid, f"{p['donation_id']}.preview.txt") is None
    r2 = await client.post(f"/api/v1/donation/packages/{p['id']}/send", headers=auth_headers)
    assert r2.json()["status"] == "already_sent"
    st = (await client.get("/api/v1/donation/status", headers=auth_headers)).json()
    assert st["dropbox_configured"] is True and st["last_sent_at"]
    seznam = (await client.get("/api/v1/donation/packages", headers=auth_headers)).json()
    assert seznam[0]["status"] == "sent" and seznam[0]["sent_at"]
    assert (await client.post("/api/v1/donation/packages/999999/send",
                              headers=auth_headers)).status_code == 404


@pytest.mark.db
@pytest.mark.asyncio
async def test_odeslani_chyby_dk11_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    uid = test_user.id
    _zapni(monkeypatch, tmp_path)
    p = await _priprav_balicek(client, auth_headers, db, uid)
    cesta = f"/api/v1/donation/packages/{p['id']}/send"
    monkeypatch.setattr(settings, "donation_dropbox_url", "")
    r = await client.post(cesta, headers=auth_headers)
    assert r.status_code == 409 and _chyba(r)["reason_code"] == "dropbox_not_configured"
    monkeypatch.setattr(settings, "donation_dropbox_url", URL)
    monkeypatch.setattr(settings, "donation_enabled", False)
    r = await client.post(cesta, headers=auth_headers)
    assert r.status_code == 409 and _chyba(r)["reason_code"] == "donation_disabled"
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_dropbox_max_bytes", 10)
    r = await client.post(cesta, headers=auth_headers)
    assert r.status_code == 413 and _chyba(r)["reason_code"] == "package_too_large"
    monkeypatch.setattr(settings, "donation_dropbox_max_bytes", 26_214_400)

    def _down(req):
        raise httpx.ConnectTimeout("t", request=req)

    monkeypatch.setattr(S, "_transport", httpx.MockTransport(_down))
    r = await client.post(cesta, headers=auth_headers)
    assert r.status_code == 502 and _chyba(r)["reason_code"] == "dropbox_unreachable"
    seznam = (await client.get("/api/v1/donation/packages", headers=auth_headers)).json()
    assert seznam[0]["status"] == "ready" and seznam[0]["send_error"] == "dropbox_unreachable"


@pytest.mark.db
@pytest.mark.asyncio
async def test_automat_odesle_po_souhlasu_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    uid = test_user.id
    _, fs = _zapni(monkeypatch, tmp_path)
    await _priprav_balicek(client, auth_headers, db, uid)
    assert await S.odesli_cekajici(_SF(db)) == 1
    assert len(fs.objekty) == 1
    assert await S.odesli_cekajici(_SF(db)) == 0  # nic dalšího čekajícího


@pytest.mark.db
@pytest.mark.asyncio
async def test_automat_bez_souhlasu_neodesle_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    from services.consent_service import ConsentService

    uid = test_user.id
    _, fs = _zapni(monkeypatch, tmp_path)
    await _priprav_balicek(client, auth_headers, db, uid)
    await ConsentService(db).revoke(uid, "data_donation")
    await db.commit()
    assert await S.odesli_cekajici(_SF(db)) == 0
    assert fs.objekty == {}


@pytest.mark.db
@pytest.mark.asyncio
async def test_odvolani_do_schranky_smaze_odeslane_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    uid = test_user.id
    _, fs = _zapni(monkeypatch, tmp_path)
    p = await _priprav_balicek(client, auth_headers, db, uid)
    r = await client.post("/api/v1/donation/revocation/send", headers=auth_headers)
    assert r.status_code == 409 and _chyba(r)["reason_code"] == "not_revoked"
    assert (await client.post(f"/api/v1/donation/packages/{p['id']}/send",
                              headers=auth_headers)).status_code == 200
    # RUN9: _zapni dává vymyšleného příjemce ⇒ tady ho před odvoláním zase odebrat (i soubor = prázdný).
    monkeypatch.setattr(settings, "donation_recipients", "")
    prazdny = tmp_path / "recipients-prazdny.json"
    prazdny.write_text('{"format_version": 1, "recipients": [], "revoked": []}', encoding="utf-8")
    monkeypatch.setattr(settings, "donation_recipients_file", str(prazdny))
    assert (await client.post("/api/v1/donation/revoke", json={"confirm": True},
                              headers=auth_headers)).status_code == 200
    monkeypatch.setattr(settings, "donation_enabled", False)  # ⭐ odvolání vždy
    # Bez příjemců odvolací zpráva nevznikne — smazání odeslaných i tak proběhne (DK11).
    r = await client.post("/api/v1/donation/revocation/send", headers=auth_headers)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["revocation"] is None and b["reason_code_if_null"]
    assert b["drops_deleted"] == 1 and fs.objekty == {}
    # Odvolací balíček (jako by ho při odvolání vyrobili příjemci) ⇒ odešle se.
    from models.donation import KIND_REVOCATION, PKG_READY, DonationIdentity, DonationPackage
    from services.donation import odchozi
    from sqlalchemy import select

    ident = (await db.execute(select(DonationIdentity).where(
        DonationIdentity.user_id == uid))).scalar_one()
    did = uuid.uuid4()
    db.add(DonationPackage(user_id=uid, identity_id=ident.id, donation_id=did,
                           kind=KIND_REVOCATION, status=PKG_READY, trigger="revoke",
                           file_name=f"{did}.gbrevoke", size_bytes=len(AGE)))
    await db.commit()
    odchozi.zapis_atomicky(uid, f"{did}.gbrevoke", AGE)
    b = (await client.post("/api/v1/donation/revocation/send", headers=auth_headers)).json()
    assert b["revocation"]["status"] == "sent" and b["drops_deleted"] == 0
    assert [k[:2] for k in fs.objekty] == ["r/"]  # data smazána, odvolání zůstalo
    assert odchozi.precti(uid, f"{did}.gbrevoke") is None
    r2 = (await client.post("/api/v1/donation/revocation/send", headers=auth_headers)).json()
    assert r2["revocation"]["status"] == "already_sent" and r2["drops_deleted"] == 0


@pytest.mark.db
@pytest.mark.asyncio
async def test_k_f9_1_vymaz_uctu_hlasi_darovani_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    from services.data_subject_service import DataSubjectService

    uid = test_user.id
    _zapni(monkeypatch, tmp_path)
    p = await _priprav_balicek(client, auth_headers, db, uid)
    assert (await client.post(f"/api/v1/donation/packages/{p['id']}/send",
                              headers=auth_headers)).status_code == 200
    from models.user import User

    user = await db.get(User, uid)
    out = await DataSubjectService(db).hard_delete(user)
    assert out["had_donation"] is True and out["donation_revoked"] is False
    assert out["donation_sent_not_revoked"] == 1
    assert out["deleted"]["donation_identity"] == 1  # ⛔ výmaz neblokován


# ─────────────────────── doplněk: kontakt (opt-in) a označení rodiny ──

def _maly_model():
    from services.donation import cteni
    from services.donation import model as M
    from services.donation.kategorie import KATEGORIE

    m = M.ExportniModel(kategorie={k: True for k in KATEGORIE}, zony=[(None, "Europe/Prague")])
    t0 = datetime(2026, 3, 1, 8, 0, tzinfo=timezone.utc)
    for i in range(3):
        cteni.radek_sekvencni("glucose_readings", {
            "id": i + 1, "value": 5.0 + i / 10, "timestamp": t0 + timedelta(minutes=5 * i),
            "source": "libre_llu", "is_deleted": False}, m)
    return m


def _soubory(**kw):
    from services.donation.identita import Tajemstvi
    from services.donation.konfigurace import Prijemce, otisk
    from services.donation.sluzba import sestav_soubory

    rec = "age1" + "q" * 58
    taj = Tajemstvi(b"\x03" * 32, -7 * 100, "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567")
    soubory, _ = sestav_soubory(_maly_model(), taj, donation_id=str(uuid.uuid4()),
                                donor_id=str(uuid.uuid4()), package_seq=1,
                                recipients=[Prijemce("test", rec, otisk(rec))], **kw)
    return {n: json.loads(b) for n, b in soubory.items() if n.endswith(".json")}, soubory


def test_bez_opt_in_v_balicku_zadny_email_ani_rodina_2026_10_25():
    j, soubory = _soubory()
    assert "contact" not in j["meta.json"]
    assert "household_id" not in j["manifest.json"]
    assert b"contact" not in soubory["meta.json"]


def test_opt_in_kontakt_a_rodina_v_balicku_2026_10_25():
    hh = "ab" * 16
    j, _ = _soubory(contact_email="darce@example.org", household_id=hh)
    assert j["meta.json"]["contact"] == {"email": "darce@example.org"}
    assert j["manifest.json"]["household_id"] == hh
    jsonschema = pytest.importorskip("jsonschema")
    v1 = BACKEND / "contracts" / "donation" / "v1"
    for nazev in ("meta", "manifest"):
        schema = json.loads((v1 / f"{nazev}.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(j[f"{nazev}.json"], schema)
        jsonschema.validate(_soubory()[0][f"{nazev}.json"], schema)  # i bez nepovinných


def test_nastaveni_email_validace_a_none_beze_zmeny_2026_10_25():
    from pydantic import ValidationError

    from schemas.donation import DonationSettingsIn, DonationSettingsOut

    b = DonationSettingsIn(categories={})
    assert (b.contact_email, b.contact_opt_in, b.share_household) == (None, None, None)
    assert DonationSettingsIn(categories={}, contact_email=" a@example.com ").contact_email == "a@example.com"
    assert DonationSettingsIn(categories={}, contact_email="").contact_email == ""
    for spatne in ("bez-zavinace", "a@b", "a b@example.com", "x" * 250 + "@example.com"):
        with pytest.raises(ValidationError):
            DonationSettingsIn(categories={}, contact_email=spatne)
    o = DonationSettingsOut()
    assert (o.contact_email, o.contact_opt_in, o.share_household) == (None, False, False)


def test_household_id_cisty_random_a_jednou_2026_10_25():
    zdroj = (BACKEND / "services" / "donation" / "sluzba.py").read_text(encoding="utf-8")
    telo = zdroj.split("async def household_id", 1)[1].split("\nasync def ", 1)[0]
    assert "secrets.token_hex(16)" in telo
    for z in ("socket", "gethostname", "platform", "client_ip", "uuid1", "getnode"):
        assert z not in telo, z
    from models.donation import DonationServer, DonationSettings

    assert DonationServer.__table__.c["household_id"].type.length == 32
    for c in ("contact_email", "contact_opt_in", "share_household"):
        assert c in DonationSettings.__table__.c
    assert DonationSettings.__table__.c["contact_email"].type.length == 254


@pytest.mark.db
@pytest.mark.asyncio
async def test_nastaveni_kontakt_opt_in_a_vypnuti_smaze_2026_10_25(client, auth_headers, db,
                                                                   test_user):
    from models.donation import DonationSettings
    from sqlalchemy import select

    uid = test_user.id
    zaklad = {"categories": {}, "interval_days": 7}
    r = await client.put("/api/v1/donation/settings", headers=auth_headers, json={
        **zaklad, "contact_email": "darce@example.org", "contact_opt_in": True,
        "share_household": True})
    assert r.status_code == 200, r.text
    assert r.json()["contact_email"] == "darce@example.org" and r.json()["share_household"]
    # starší APK pole neposílá ⇒ beze změny
    r = await client.put("/api/v1/donation/settings", headers=auth_headers, json=zaklad)
    assert r.json()["contact_opt_in"] is True and r.json()["contact_email"] == "darce@example.org"
    st = (await client.get("/api/v1/donation/status", headers=auth_headers)).json()
    assert st["settings"]["contact_opt_in"] is True
    r = await client.put("/api/v1/donation/settings", headers=auth_headers, json={
        **zaklad, "contact_opt_in": False})
    assert r.json()["contact_email"] is None and r.json()["contact_opt_in"] is False
    s = (await db.execute(select(DonationSettings).where(
        DonationSettings.user_id == uid).execution_options(populate_existing=True))).scalar_one()
    assert s.contact_email is None  # ⭐ v DB pryč
    r = await client.put("/api/v1/donation/settings", headers=auth_headers, json={
        **zaklad, "contact_email": "neplatny"})
    assert r.status_code == 422


@pytest.mark.db
@pytest.mark.asyncio
async def test_household_id_vznikne_jednou_2026_10_25(db):
    from services.donation import sluzba

    a = await sluzba.household_id(_SF(db))
    b = await sluzba.household_id(_SF(db))
    assert a == b and len(a) == 32 and all(c in "0123456789abcdef" for c in a)


@pytest.mark.db
@pytest.mark.asyncio
async def test_skutecny_balicek_odeslan_a_jde_rozsifrovat_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    """⭐ Celá cesta: stavba (age) → automat → schránka → rozšifrovat (pyrage).
    ⛔ pyrage se nepřeskakuje (K-G5-3) — v bráně / Zkušebně je."""
    import io
    import zipfile

    import pyrage

    from models.glucose_reading import GlucoseReading
    from services.consent_service import ConsentService
    from services.donation import sluzba

    uid = test_user.id
    _, fs = _zapni(monkeypatch, tmp_path)
    ident = pyrage.x25519.Identity.generate()  # ⭐ v testu, ⛔ v repu
    monkeypatch.setattr(settings, "donation_recipients", f"test={ident.to_public()}")
    await ConsentService(db).grant(uid, "data_donation", version=5, locale="cs")
    await db.commit()
    r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r.status_code == 200, r.text
    r = await client.put("/api/v1/donation/settings", headers=auth_headers, json={
        "categories": {}, "interval_days": 1, "contact_email": "darce@example.org",
        "contact_opt_in": True, "share_household": True})
    assert r.status_code == 200, r.text
    t0 = datetime.now(timezone.utc) - timedelta(hours=2)
    for i in range(3):
        db.add(GlucoseReading(user_id=uid, value=6.0 + i / 10, source="libre_llu",
                              timestamp=t0 + timedelta(minutes=5 * i),
                              idempotency_key=str(uuid.uuid4())))
    await db.commit()
    assert await sluzba.postav_balicek(uid, "manual", session_factory=_SF(db)) == "ok"
    assert await S.odesli_cekajici(_SF(db)) == 1
    ((_klic, (obsah, _hash)),) = fs.objekty.items()
    with zipfile.ZipFile(io.BytesIO(pyrage.decrypt(obsah, [ident]))) as zf:
        meta = json.loads(zf.read("meta.json"))
        man = json.loads(zf.read("manifest.json"))
    assert meta["contact"] == {"email": "darce@example.org"}
    assert len(man["household_id"]) == 32
    st = (await client.get("/api/v1/donation/status", headers=auth_headers)).json()
    assert st["last_sent_at"] and st["next_send_after"]


# ═══════════════════════════ druhá vlna: F9-M údaje o dárci (25. 10. 2026) ══

from datetime import date  # noqa: E402

from services.donation import subjekt as SJ  # noqa: E402


@pytest.mark.parametrize("narozeni, k, cekam", [
    (date(1990, 6, 15), date(2026, 6, 14), "35-39"),   # den před narozeninami
    (date(1990, 6, 15), date(2026, 6, 15), "35-39"),   # 36 let
    (date(1986, 1, 1), date(2026, 1, 1), "40-44"),
    (date(2005, 1, 1), date(2026, 1, 1), "18-24"),
    (date(2001, 1, 2), date(2026, 1, 1), "18-24"),     # ještě 24
    (date(2001, 1, 1), date(2026, 1, 1), "25-29"),
    (date(1950, 1, 1), date(2026, 1, 1), "70+"),       # ⛔ přesný věk nad 70
    (date(2010, 1, 1), date(2026, 1, 1), "<18"),       # ⛔ přesný věk pod 18
])
def test_pasmo_veku_po_5_letech_2026_10_25(narozeni, k, cekam):
    assert SJ.pasmo_veku(narozeni, k) == (cekam, None)


def test_pasmo_veku_a_delky_chybi_dk11_2026_10_25():
    assert SJ.pasmo_veku(None, date(2026, 1, 1)) == (None, SJ.R_NAROZENI_NEVYPLNENO)
    assert SJ.pasmo_veku(date(2027, 1, 1), date(2026, 1, 1))[1] == SJ.R_NAROZENI_PO_ZACATKU
    assert SJ.pasmo_delky(None, date(2026, 1, 1)) == (None, SJ.R_DIAGNOZA_NEVYPLNENA)
    assert SJ.pasmo_delky(date(2026, 5, 1), date(2026, 1, 1))[1] == SJ.R_DIAGNOZA_PO_ZACATKU


@pytest.mark.parametrize("dg, cekam", [
    (date(2025, 6, 1), "<1"), (date(2025, 1, 1), "1-4"), (date(2021, 1, 2), "1-4"),
    (date(2021, 1, 1), "5-9"), (date(2016, 1, 1), "10-19"), (date(2006, 1, 1), "20-29"),
    (date(1990, 1, 1), "30+"),
])
def test_pasmo_delky_diabetu_2026_10_25(dg, cekam):
    assert SJ.pasmo_delky(dg, date(2026, 1, 1)) == (cekam, None)


def test_m1_vek_k_zacatku_dat_ne_z_posunuteho_kalendare_2026_10_25():
    """M1: Petr (nar. 1990) daruje data od 2026 ⇒ pásmo 35–39 bez ohledu na posun
    kalendáře (posun −8 let by z roku narození dal 28)."""
    p = SJ.spocti_pasma(date(1990, 3, 1), date(2010, 5, 1), date(2026, 4, 1))
    assert p == {"age_band_at_start": "35-39", "diabetes_duration_band_at_start": "10-19",
                 "bands_missing": {}}


@pytest.mark.parametrize("v, cekam", [(178.4, 180), (172.4, 170), (172.6, 175), (None, None),
                                      (float("nan"), None), (0, None)])
def test_vyska_po_5_cm_2026_10_25(v, cekam):
    assert SJ.vyska_po_5_cm(v) == cekam


def _subjekt(**kw):
    vychozi = dict(pasma={"age_band_at_start": "35-39", "diabetes_duration_band_at_start": "10-19",
                          "bands_missing": {}},
                   sex="female", insulins=[{"type": "rapid", "subtype": "fiasp"}],
                   sensor_types=["libre3"], cgm_sources=["libre_llu"], kategorie={},
                   height_cm=172.6, pregnancy_status="pregnant", profil_existuje=True)
    vychozi.update(kw)
    return SJ.postav_subjekt(**vychozi)


def test_subjekt_jadro_bez_tela_a_cyklu_2026_10_25():
    s = _subjekt()
    assert s["age_band_at_start"] == "35-39" and s["sex"] == "female" and s["therapy"] == "mdi"
    assert "height_cm_5" not in s and "pregnancy_status" not in s
    assert s["gb_missing"]["height_cm_5"] == SJ.R_BODY_VYPNUTA
    assert s["gb_missing"]["pregnancy_status"] == SJ.R_CYCLE_VYPNUTA
    for zakazane in ("birth_date", "birth_year", "diabetes_onset_date", "height_cm", "weight_kg"):
        assert zakazane not in s


def test_subjekt_telo_a_cyklus_se_souhlasem_2026_10_25():
    s = _subjekt(kategorie={"body": True, "cycle": True})
    assert s["height_cm_5"] == 175 and s["pregnancy_status"] == "pregnant"
    assert s["gb_missing"]["menstruation"] == SJ.R_CYCLE_DATA_NOT_COLLECTED


def test_cyklus_bez_souhlasu_cycle_consent_missing_2026_10_25():
    s = _subjekt(kategorie={"cycle": False}, cyklus_bez_souhlasu=True)
    assert "pregnancy_status" not in s
    assert s["gb_missing"]["pregnancy_status"] == SJ.R_CYCLE_CONSENT_MISSING


def test_subjekt_chybi_pohlavi_a_pasma_dk11_2026_10_25():
    s = _subjekt(sex=None, pasma={"age_band_at_start": None,
                                  "diabetes_duration_band_at_start": None,
                                  "bands_missing": {"age_band_at_start": SJ.R_NAROZENI_NEVYPLNENO}})
    assert "sex" not in s and s["gb_missing"]["sex"] == SJ.R_POHLAVI_NEVYPLNENO
    assert s["gb_missing"]["age_band_at_start"] == SJ.R_NAROZENI_NEVYPLNENO
    assert "age_band_at_start" not in s and "diabetes_duration_band_at_start" not in s


def test_subjekt_a_telo_v_balicku_odpovidaji_schematu_2026_10_25():
    from services.donation import cteni
    from services.donation.identita import Tajemstvi
    from services.donation.konfigurace import Prijemce, otisk
    from services.donation.sluzba import sestav_soubory

    m = _maly_model()
    m.kategorie["body"] = True
    m.subjekt = _subjekt(kategorie={"body": True})
    t0 = datetime(2026, 3, 1, 7, 0, tzinfo=timezone.utc)
    cteni.radek_okenkovy("weight_readings", {"id": 1, "measured_at": t0, "value": 71.6,
                                             "is_deleted": False, "note": "tajna poznamka"}, m)
    cteni.radek_okenkovy("hba1c_readings", {"id": 2, "measured_at": t0, "value": 6.8,
                                            "is_deleted": False}, m)
    cteni.radek_okenkovy("weight_readings", {"id": 3, "measured_at": t0, "value": 70.0,
                                             "is_deleted": True}, m)
    rec = "age1" + "q" * 58
    taj = Tajemstvi(b"\x04" * 32, -7 * 60, "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567")
    soubory, souhrn = sestav_soubory(m, taj, donation_id=str(uuid.uuid4()),
                                     donor_id=str(uuid.uuid4()), package_seq=1,
                                     recipients=[Prijemce("t", rec, otisk(rec))])
    body = json.loads(soubory["body.json"])
    subj = json.loads(soubory["subject.json"])
    assert [w["kg"] for w in body["weight"]] == [72]          # ⭐ celé kg
    assert body["hba1c"][0]["percent"] == 6.8
    assert b"note" not in soubory["body.json"] and b"tajna" not in soubory["body.json"]
    assert subj["height_cm_5"] == 175
    assert "subject" not in souhrn["counts"] and souhrn["counts"]["body"] == 2
    man = json.loads(soubory["manifest.json"])
    assert man["format_version"] == "1.2.0"  # B-7 run6 3. 11. 2026 (FORMAT_VERSION 1.1.0 -> 1.2.0)
    assert any(f["path"] == "subject.json" for f in man["files"])
    deleted = json.loads(soubory["deleted.json"])
    assert any(x["gb_table"] == "weight_readings" for x in deleted)
    jsonschema = pytest.importorskip("jsonschema")
    v1 = BACKEND / "contracts" / "donation" / "v1"
    for n in ("subject", "body", "deleted", "manifest", "meta"):
        jsonschema.validate(json.loads(soubory[f"{n}.json"]),
                            json.loads((v1 / f"{n}.schema.json").read_text(encoding="utf-8")))


def test_allowlist_f9m_bez_data_narozeni_2026_10_25():
    from models.base import Base
    from services.donation import kategorie as KK

    assert KK.KATEGORIE["body"].vychozi is False and KK.KATEGORIE["cycle"].vychozi is False
    assert "body" not in KK.JADRO and "cycle" not in KK.JADRO
    vse = {s for k in KK.KATEGORIE.values() for t in k.sloupce.values() for s in t}
    vse |= {s for t in KK.SUBJEKT_SLOUPCE.values() for s in t}
    for z in ("birth_date", "diabetes_onset_date", "weight_kg", "note", "first_name"):
        assert z not in vse, z
    for t in ("weight_readings", "hba1c_readings"):
        assert t not in KK.NIKDY_NEEXPORTOVAT and KK.ROZHODNUTO[t] == "body"
    for tab, sl in KK.SUBJEKT_SLOUPCE.items():
        for c in sl:
            assert c in Base.metadata.tables[tab].c, (tab, c)


def test_profil_api_pohlavi_a_tehotenstvi_aditivne_2026_10_25():
    from pydantic import ValidationError

    from routers.profile import ProfileResponse, ProfileUpdateRequest

    assert ProfileUpdateRequest(sex="undisclosed").sex == "undisclosed"
    assert ProfileUpdateRequest(pregnancy_status="not_pregnant").pregnancy_status == "not_pregnant"
    with pytest.raises(ValidationError):
        ProfileUpdateRequest(sex="muz")
    with pytest.raises(ValidationError):
        ProfileUpdateRequest(pregnancy_status="ano")
    assert "sex" not in ProfileUpdateRequest().model_dump(exclude_unset=True)
    assert {"sex", "pregnancy_status"} <= set(ProfileResponse.model_fields)


@pytest.mark.asyncio
async def test_souhlas_cyklu_fail_closed_a_ucel_s_textem_2026_10_25(monkeypatch):
    from models.consent_purpose import CONSENT_PURPOSE_SET
    from services import consent_katalog, reconsent_policy
    from services.donation import souhlas

    assert "data_donation_cycle" in CONSENT_PURPOSE_SET
    assert consent_katalog.ma_text("data_donation_cycle") is True
    assert reconsent_policy.smi_se_zastavit("data_donation_cycle") is True

    class _Rozbita:
        def __init__(self, _db):
            pass

        async def has_consent(self, *_a):
            raise RuntimeError("DB pryc")

    monkeypatch.setattr(souhlas, "ConsentService", _Rozbita)
    monkeypatch.setattr(settings, "consent_enforced", False)
    assert await souhlas.ma_souhlas_cyklu(object(), 1) is False
    zdroj = (BACKEND / "services" / "donation" / "souhlas.py").read_text(encoding="utf-8")
    assert "require_consent(" not in zdroj


def test_novy_text_souhlasu_jen_data_donation_verze_6_2026_10_25():
    """Re-consent jen u data_donation (verze per účel) — ostatní účely beze změny."""
    from services import consent_katalog

    prehled = consent_katalog.verze_ucelu_prehled()
    # ⭐ RUN10 13. 11. 2026: data_donation 7, cyklus vlastní 6 (znění bez NÁVRH).
    assert prehled["data_donation"] == 7
    for u, v in prehled.items():
        if u not in ("data_donation", "data_donation_cycle"):
            assert v == consent_katalog.verze_ucelu(u), u
    assert prehled["data_donation_cycle"] == 6  # vlastní verze od RUN10


def test_vychozi_interval_1_den_2026_10_25():
    from schemas.donation import DonationEnableIn, DonationSettingsIn, DonationSettingsOut

    assert DonationSettingsIn(categories={}).interval_days == 1
    assert DonationEnableIn(categories={}, adult_and_own_data=True,
                            consent_version="6").interval_days == 1
    assert DonationSettingsOut().interval_days == 1


def test_texty_dokumentu_navrh_0_1_0_2026_10_25(monkeypatch):
    # ⭐ F0 F (majitel 3. 11. 2026): verze návrhu 0.2.0 (správce z konfigurace,
    # „NÁVRH – zatím neschváleno advokátem"); kontakt = vymyšlená konfigurace.
    from config import settings

    monkeypatch.setattr(settings, "donation_controller_email", "spravce@example.test")
    # ⭐ RUN10 (13. 11. 2026): verze 0.3.0 bez označení NÁVRH / DRAFT.
    for lang, slovo in (("cs", "NÁVRH"), ("en", "DRAFT"), ("sk", "NÁVRH")):
        d = D.dokumenty(lang)
        assert d["status"] == "approved" and d["version"] == "0.3.0-2026-11-13"
        assert [x["id"] for x in d["documents"]] == ["souhlas", "informace", "odvolani"]
        vse = "\n".join(x["body_markdown"] for x in d["documents"])
        assert slovo not in vse
        denne = {"cs": "1× denně", "en": "once a day", "sk": "1× denne"}[lang]
        for nutne in ("spravce@example.test", denne, "70+"):
            assert nutne in vse, (lang, nutne)


@pytest.mark.db
@pytest.mark.asyncio
async def test_pasma_zmrazena_pri_zapnuti_a_nemeni_se_2026_10_25(db, test_user):
    """M2: po zmrazení se pásmo NEPŘEPOČÍTÁ, i když se profil změní."""
    from sqlalchemy import select

    from models.user_profile import UserProfile
    from services.donation.identita import zaloz_identitu

    uid = test_user.id
    db.add(UserProfile(user_id=uid, birth_date=date(1990, 1, 1),
                       diabetes_onset_date=date(2010, 1, 1)))
    ident, _t = await zaloz_identitu(db, uid)
    p1 = await SJ.zmraz_pasma(db, uid, ident)
    await db.commit()
    assert ident.bands_frozen_at is not None and p1["age_band_at_start"]
    prof = (await db.execute(select(UserProfile).where(UserProfile.user_id == uid))).scalar_one()
    prof.birth_date = date(1960, 1, 1)
    await db.commit()
    p2 = await SJ.zmraz_pasma(db, uid, ident)
    assert p2["age_band_at_start"] == p1["age_band_at_start"]  # ⛔ přepočet


@pytest.mark.db
@pytest.mark.asyncio
async def test_profil_put_get_pohlavi_2026_10_25(client, auth_headers):
    r = await client.put("/api/v1/profile", headers=auth_headers,
                         json={"sex": "female", "pregnancy_status": "undisclosed"})
    assert r.status_code == 200, r.text
    assert r.json()["sex"] == "female" and r.json()["pregnancy_status"] == "undisclosed"
    r = await client.put("/api/v1/profile", headers=auth_headers, json={"icr": 10.0})
    assert r.json()["sex"] == "female"  # ⭐ partial update nesmaže
    assert (await client.put("/api/v1/profile", headers=auth_headers,
                             json={"sex": "x"})).status_code == 422


@pytest.mark.db
@pytest.mark.asyncio
async def test_balicek_s_cyklem_bez_souhlasu_bez_tehotenstvi_2026_10_25(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    """⚖️ Kategorie cycle zapnutá, zvláštní souhlas chybí ⇒ cyklus ⛔ v balíčku."""
    from models.user_profile import UserProfile
    from services.consent_service import ConsentService
    from services.donation import sluzba

    uid = test_user.id
    await ConsentService(db).grant(uid, "data_donation", version=6, locale="cs")
    db.add(UserProfile(user_id=uid, sex="female", pregnancy_status="pregnant",
                       birth_date=date(1990, 1, 1)))
    await db.commit()
    out = await sluzba.nahled(db, uid, {"cycle": True, "body": True})
    assert '"pregnancy_status": "pregnant"' not in out["preview_text"]
    assert "cycle_consent_missing" in out["preview_text"]
    await db.rollback()
    await ConsentService(db).grant(uid, "data_donation_cycle", version=5, locale="cs")
    await db.commit()
    out = await sluzba.nahled(db, uid, {"cycle": True})
    assert '"pregnancy_status": "pregnant"' in out["preview_text"]


# ─────────────────── požadavky mobilu (koordinátor 25. 10.): profil a texty ──

@pytest.mark.db
@pytest.mark.asyncio
async def test_profil_vraci_klice_sex_a_pregnancy_vzdy_a_prijme_null_2026_10_25(
        client, auth_headers):
    """Mobil pozná nový server podle PŘÍTOMNOSTI klíčů (i s null); u „muž“ posílá
    ``pregnancy_status: null``."""
    r = await client.put("/api/v1/profile", headers=auth_headers, json={"icr": 9.0})
    assert r.status_code == 200, r.text
    b = r.json()
    assert "sex" in b and b["sex"] is None
    assert "pregnancy_status" in b and b["pregnancy_status"] is None
    g = (await client.get("/api/v1/profile", headers=auth_headers)).json()
    assert "sex" in g and "pregnancy_status" in g
    r = await client.put("/api/v1/profile", headers=auth_headers,
                         json={"sex": "female", "pregnancy_status": "pregnant"})
    assert r.json()["pregnancy_status"] == "pregnant"
    r = await client.put("/api/v1/profile", headers=auth_headers,
                         json={"sex": "male", "pregnancy_status": None})
    assert r.status_code == 200, r.text
    assert r.json()["sex"] == "male" and r.json()["pregnancy_status"] is None


@pytest.mark.db
@pytest.mark.asyncio
async def test_texty_souhlasu_obsahuji_cyklus_ve_vsech_jazycich_2026_10_25(client):
    """⭐ ``data_donation_cycle`` v GET /consents/texts pro cs / en / sk.
    ⚠️ Katalog souhlasů má zatím jen cs ⇒ en / sk dostanou cs znění s
    ``fallback_locale=true`` (přiznaný fallback, ⛔ chybějící účel)."""
    for loc in ("cs", "en", "sk"):
        r = await client.get(f"/api/v1/consents/texts?locale={loc}")
        assert r.status_code == 200, r.text
        b = r.json()
        assert "data_donation_cycle" in b["purposes"], loc
        assert "data_donation" in b["purposes"], loc
        assert b["fallback_locale"] is (loc != "cs")
