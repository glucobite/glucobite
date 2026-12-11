"""RUN9 (9. 11. 2026) — darování dat připravené NAOSTRO, ⭐ fail-closed bez klíče.

Majitel 9. 11. 2026 doslova: *„ZAPNI ten export a import dat -> mame uz adresu atd tak to
zprovozni -> klice atd dodam pozdeji … zapni to na pravnika ted necekame“* + odpověď
„Připravit naostro, zapnout při nasazení“. ⇒ Dokud na serveru NENÍ veřejný klíč příjemce,
⛔ do schránky nesmí odejít NIC — ani při ``DONATION_ENABLED=true`` a vyplněné
``DONATION_DROPBOX_URL`` (ani starší balíček z odchozí složky, ani odvolání) — a server
řekne proč (``reason_code``, DK11).

⭐ Dnes (před opravou) spadne: ``odesli_balicek`` / ``odesli_odvolani`` / automat
``odesli_cekajici`` příjemce nekontrolovaly — balíček ``ready`` z odchozí složky by
při prázdném ``recipients.json`` odešel (viz ``test_automat_odesle_po_souhlasu…``).

Bez DB: fail-closed (``httpx.MockTransport`` počítá požadavky — musí být 0, session
factory se nesmí ani otevřít). S DB (``@pytest.mark.db``): PRODUKČNÍ konfigurace
(flag + soubor příjemců ve formátu ``recipients.json`` s VYMYŠLENÝM klíčem + adresa
na místní SKUTEČNÝ Worker ``darovani-schranka/src/index.js`` přes ``node``) →
plánovač postaví, zašifruje a nahraje → rozšifrování vymyšleným klíčem; je-li po ruce
``vyzkum/``, navíc ``vyzvedni.py`` → ``intake --potvrdit`` → ``export-csv``.
⛔ Žádná skutečná data, ⛔ žádný skutečný klíč, ⛔ žádná skutečná adresa schránky.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import models  # noqa: F401 — registrace háku K9
from config import settings
from models.donation import KIND_DATA, PKG_READY
from services import donation_schranka as S
from services.donation import konfigurace as K

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
URL = "http://127.0.0.1:8787"
ZPRAVA_KLIC = "veřejný klíč"


# ───────────────────────────────────────────────────────────── pomůcky ──

def _prazdny_soubor_prijemcu(tmp_path: Path) -> Path:
    """Stejný tvar jako dodávaný ``backend/contracts/donation/recipients.json`` dnes."""
    p = tmp_path / "recipients.json"
    p.write_text(json.dumps({"format_version": 1, "recipients": [], "revoked": []}),
                 encoding="utf-8")
    return p


def _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path: Path, *, env_prazdna=True):
    """DONATION_ENABLED=true + adresa schránky, ale ⛔ žádný veřejný klíč."""
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_dropbox_url", URL)
    monkeypatch.setattr(settings, "donation_recipients", "" if env_prazdna else "   ")
    monkeypatch.setattr(settings, "donation_recipients_file",
                        str(_prazdny_soubor_prijemcu(tmp_path)))
    pozadavky: list[httpx.Request] = []

    def _h(r: httpx.Request) -> httpx.Response:
        pozadavky.append(r)
        return httpx.Response(201, json={"key": "d/" + "a" * 32})

    monkeypatch.setattr(S, "_transport", httpx.MockTransport(_h))
    return pozadavky


class _HlidanaSF:
    """Session factory, která si zapíše KAŽDÉ otevření (⛔ DB dotaz bez klíče)."""

    def __init__(self):
        self.otevreno = 0

    def __call__(self):
        self.otevreno += 1
        raise AssertionError("⛔ DB dotaz bez veřejného klíče příjemce")


class _FalesnaDB:
    """Jen ``get`` balíčku ``ready`` — cokoli dalšího = test selže (kontrola musí být dřív)."""

    def __init__(self):
        self.balicek = SimpleNamespace(user_id=1, kind=KIND_DATA, status=PKG_READY,
                                       file_name=f"{uuid.uuid4()}.gbdonation", sent_at=None,
                                       identity_id=1, donation_id=uuid.uuid4(), id=7)

    async def get(self, _model, _pid):
        return self.balicek

    def __getattr__(self, jmeno):  # execute / commit / rollback …
        raise AssertionError(f"⛔ db.{jmeno} před kontrolou příjemců")


# ─────────────────────────────────────────────────── bez DB: fail-closed ──

def test_vychozi_konfigurace_vse_prazdne_a_vypnute_2026_11_09():
    """Výchozí hodnoty (``config.py`` — needitovat, jen hlídat): vypnuto, ⛔ adresa, ⛔ klíč."""
    assert settings.donation_enabled is False
    assert settings.donation_dropbox_url == ""
    assert settings.donation_recipients == ""
    assert settings.donation_recipients_file == ""
    assert K.schranka_nastavena() is False


def test_dodavany_soubor_prijemcu_jen_verejne_klice_2026_11_09():
    """``recipients.json`` jde do repa i do exportu ⇒ jen ``age1…``, ⛔ soukromý klíč, ⛔ adresa."""
    surovy = K.VYCHOZI_SOUBOR_PRIJEMCU.read_text(encoding="utf-8")
    import re

    assert not re.search(r"AGE-SECRET-KEY-1[0-9A-Z]{20,}", surovy.upper())  # poznámka varování smí
    assert "://" not in surovy and "workers.dev" not in surovy  # adresa schránky jen v .env
    data = json.loads(surovy)
    assert data["format_version"] == 1
    for r in data["recipients"]:
        assert r["recipient"].startswith("age1") and r["label"]


@pytest.mark.parametrize("env_prazdna", [True, False])
def test_bez_klice_dostupnost_rika_proc_2026_11_09(monkeypatch, tmp_path, env_prazdna):
    _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path, env_prazdna=env_prazdna)
    d = K.dostupnost_serveru()
    assert (d.available, d.reason_code) == (False, K.R_NO_RECIPIENTS)
    assert K.R_NO_RECIPIENTS in K.REASON_CODES  # mobil má větu (darovani_duvody.dart)
    assert K.prijemci_pro_odvolani() == ([], K.R_NO_RECIPIENTS)


@pytest.mark.asyncio
async def test_bez_klice_automat_nic_neodesle_ani_nesahne_do_db_2026_11_09(monkeypatch, tmp_path):
    req = _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path)
    sf = _HlidanaSF()
    assert await S.odesli_cekajici(sf) == 0
    assert sf.otevreno == 0, "⛔ automat bez klíče otevřel DB (a chystal se odesílat)"
    assert req == []


@pytest.mark.asyncio
async def test_bez_klice_rucni_odeslani_409_no_recipients_bez_http_2026_11_09(monkeypatch, tmp_path):
    req = _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path)
    with pytest.raises(S.OdeslaniChyba) as e:
        await S.odesli_balicek(_FalesnaDB(), 1, 7)
    assert (e.value.status, e.value.reason_code) == (409, K.R_NO_RECIPIENTS)
    assert ZPRAVA_KLIC in e.value.message  # DK11: lidská věta proč
    assert URL not in e.value.message
    assert req == []


@pytest.mark.asyncio
async def test_neplatny_klic_taky_nic_neodesle_2026_11_09(monkeypatch, tmp_path):
    req = _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "donation_recipients", "hlavni=age1nesmysl")
    with pytest.raises(S.OdeslaniChyba) as e:
        await S.odesli_balicek(_FalesnaDB(), 1, 7)
    assert e.value.reason_code == K.R_RECIPIENTS_INVALID
    assert await S.odesli_cekajici(_HlidanaSF()) == 0
    assert req == []


@pytest.mark.asyncio
async def test_tik_planovace_bez_klice_neposila_2026_11_09(monkeypatch, tmp_path):
    """Celý tik plánovače při produkční konfiguraci bez klíče: ⛔ HTTP."""
    from tasks import donation_export_monitor as M
    import services.donation.sluzba as sluzba

    req = _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path)

    async def _due(db, limit):
        return []

    monkeypatch.setattr(sluzba, "due_uzivatele", _due)

    class _SF:
        def __init__(self):
            self.n = 0

        def __call__(self):
            self.n += 1
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *a):
            return False

    sf = _SF()
    assert await M.jeden_tik(sf) == 0
    assert sf.n == 1  # jen dotaz „kdo je na řadě“, ⛔ dotaz na čekající balíčky
    assert req == []


# ═══════════════════════════════════════════════════ s DB: celá cesta ══

ENABLE = {"categories": {}, "interval_days": 1, "adult_and_own_data": True,
          "consent_version": "5"}
LOKALNI_SCHRANKA = REPO / "darovani-schranka" / "pomucky" / "lokalni-schranka.js"


class _SFDB:
    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *a):
        return False


class _MistniWorker:
    """SKUTEČNÝ ``darovani-schranka/src/index.js`` nad falešným R2 na 127.0.0.1 (node)."""

    def __init__(self, token: str):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("DONATION_", "GB_"))}
        env["GB_SCHRANKA_ADMIN_TOKEN"] = token
        self.p = subprocess.Popen(["node", str(LOKALNI_SCHRANKA)], cwd=str(LOKALNI_SCHRANKA.parents[1]),
                                  env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        radek = self.p.stdout.readline()
        assert radek, "místní schránka nenastartovala"
        self.url = json.loads(radek)["url"]
        self.token = token

    def admin(self, metoda: str, cesta: str) -> httpx.Response:
        return httpx.request(metoda, self.url + cesta, headers={"authorization": "Bearer " + self.token},
                             timeout=10)

    def zavri(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=5)
        except Exception:  # noqa: BLE001
            self.p.kill()


def _vyzkum_k_dispozici() -> bool:
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        return False
    return (REPO / "vyzkum" / "schranka" / "vyzvedni.py").exists()


@pytest.mark.db
@pytest.mark.asyncio
async def test_produkcni_konfigurace_falesny_klic_cela_cesta_2026_11_09(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    """⭐ Produkční konfigurace s VYMYŠLENÝM klíčem: plánovač → age → PUT → rozšifrovat (→ výzkum)."""
    if shutil.which("node") is None or not LOKALNI_SCHRANKA.exists():
        pytest.skip("chybí node nebo darovani-schranka/ (mimo veřejný export) — skutečný Worker nejde pustit")
    import secrets

    import pyrage

    from models.glucose_reading import GlucoseReading
    from services.consent_service import ConsentService
    from tasks import donation_export_monitor as M

    uid = test_user.id
    ident = pyrage.x25519.Identity.generate()  # ⭐ vymyšlený, jen v tmp
    verejny = str(ident.to_public())
    soubor = tmp_path / "recipients.json"
    soubor.write_text(json.dumps({"format_version": 1, "recipients": [{
        "label": "falesny-hlavni", "recipient": verejny, "fingerprint": K.otisk(verejny),
        "status": "active"}], "revoked": []}), encoding="utf-8")
    worker = _MistniWorker(secrets.token_urlsafe(36))
    try:
        monkeypatch.setattr(settings, "donation_enabled", True)
        monkeypatch.setattr(settings, "donation_recipients", "")
        monkeypatch.setattr(settings, "donation_recipients_file", str(soubor))
        monkeypatch.setattr(settings, "donation_dropbox_url", worker.url)
        monkeypatch.setattr(settings, "donation_outbox_dir", str(tmp_path / "outbox"))
        monkeypatch.setattr(settings, "donation_min_free_disk_bytes", 0)
        monkeypatch.setattr(S, "_transport", None)  # ⭐ skutečné HTTP (jen 127.0.0.1)

        st = (await client.get("/api/v1/donation/status", headers=auth_headers)).json()
        assert (st["available"], st["dropbox_configured"]) == (True, True)  # server ok, chybí jen souhlas
        assert st["reason_code"] == "consent_missing"
        assert st["recipients"][0]["label"] == "falesny-hlavni"
        assert st["recipients_overridden_by_env"] is False

        await ConsentService(db).grant(uid, "data_donation", version=5, locale="cs")
        await db.commit()
        r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
        assert r.status_code == 200, r.text
        t0 = datetime.now(timezone.utc) - timedelta(hours=3)
        for i in range(12):
            db.add(GlucoseReading(user_id=uid, value=6.0 + i / 10, source="libre_llu",
                                  timestamp=t0 + timedelta(minutes=5 * i),
                                  idempotency_key=str(uuid.uuid4())))
        await db.commit()

        # ⭐ Skutečný tik plánovače (stavba + odeslání), jako na serveru 1× za hodinu.
        assert await M.jeden_tik(_SFDB(db)) == 1
        seznam = worker.admin("GET", "/v1/admin/list?prefix=d/").json()["objects"]
        assert len(seznam) == 1
        klic = seznam[0]["key"]
        obsah = worker.admin("GET", f"/v1/admin/object/{klic}").content
        assert obsah.startswith(b"age-encryption.org/v1\n")
        with zipfile.ZipFile(io.BytesIO(pyrage.decrypt(obsah, [ident]))) as zf:
            assert "manifest.json" in zf.namelist() and "entries.json" in zf.namelist()
            man = json.loads(zf.read("manifest.json"))
        assert K.otisk(verejny) in json.dumps(man)  # balíček zamčen na klíč ze souboru příjemců
        balicky = (await client.get("/api/v1/donation/packages", headers=auth_headers)).json()
        assert balicky[0]["status"] == "sent"
        # Druhý tik nic nového (balíček už je odeslaný, další až za interval).
        assert await M.jeden_tik(_SFDB(db)) == 0
        assert len(worker.admin("GET", "/v1/admin/list?prefix=d/").json()["objects"]) == 1

        if _vyzkum_k_dispozici():
            vyzkum = REPO / "vyzkum"
            klicovy = tmp_path / "falesny.agekey"
            klicovy.write_text("# VYMYSLENY klic RUN9 (test)\n" + str(ident) + "\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("DONATION_", "GB_"))}
            env.update(GB_SCHRANKA_ADMIN_TOKEN=worker.token, PYTHONIOENCODING="utf-8")
            vystup = tmp_path / "vyzvednuto"

            def _py(*args):
                r = subprocess.run([sys.executable, *map(str, args)], cwd=str(vyzkum), env=env,
                                   capture_output=True, text=True, encoding="utf-8", timeout=300)
                assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
                return r.stdout

            v = json.loads(_py(vyzkum / "schranka" / "vyzvedni.py", "--url", worker.url, "--vystup", vystup,
                               "--identita", klicovy, "--smazat").strip().splitlines()[-1])
            assert (v["stazeno_balicku"], v["overeno_rozsifrovani"], v["smazano"]) == (1, 1, 1)
            assert worker.admin("GET", "/v1/admin/list?prefix=d/").json()["objects"] == []
            dbv = f"sqlite:{tmp_path / 'vyzkum.sqlite'}"
            _py("-m", "gb_vyzkum", "init-db", "--db", dbv)
            soubory = sorted((vystup / "balicky").glob("*.gbdonation"))
            out = _py("-m", "gb_vyzkum", "intake", *soubory, "--klic", klicovy, "--data", tmp_path / "data",
                      "--db", dbv, "--potvrdit")
            assert out.count(": prijato") == 1, out[-1500:]
    finally:
        worker.zavri()


@pytest.mark.db
@pytest.mark.asyncio
async def test_produkcni_konfigurace_bez_klice_status_a_zapnuti_rika_proc_2026_11_09(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    """Bez klíče: appka uvidí ``available=false`` + ``no_recipients``; zapnutí 409 s důvodem."""
    from services.consent_service import ConsentService

    req = _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path)
    st = (await client.get("/api/v1/donation/status", headers=auth_headers)).json()
    assert (st["available"], st["reason_code"]) == (False, "no_recipients")
    assert st["next_send_after"] is None
    await ConsentService(db).grant(test_user.id, "data_donation", version=5, locale="cs")
    await db.commit()
    r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r.status_code == 409
    assert "no_recipients" in r.text
    assert req == []


@pytest.mark.db
@pytest.mark.asyncio
async def test_bez_klice_odvolani_bez_http_2026_11_09(client, auth_headers, monkeypatch, tmp_path):
    """Bez klíče nikdo darování nezapne ⇒ odvolání nemá co poslat ani mazat ⇒ ⛔ HTTP.
    (⭐ Mazání dříve odeslaných dat při odvolání jde ZÁMĚRNĚ i bez klíče —
    ``test_odvolani_do_schranky_smaze_odeslane_2026_10_25``.)"""
    req = _produkcni_konfigurace_bez_klice(monkeypatch, tmp_path)
    r = await client.post("/api/v1/donation/revocation/send", headers=auth_headers)
    assert r.status_code in (200, 409), r.text
    assert req == []
