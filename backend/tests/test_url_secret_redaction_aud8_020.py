"""AUD8-020 + AUD8-014 — tajemství v URL se nesmí dostat do žádného logu.

CO TAHLE SADA HLÍDÁ
-------------------
Odkaz na report pro lékaře (``/report/{token}``) je **jednorázový 48hodinový
přístup ke kompletní zdravotní dokumentaci bez přihlášení** — token JE heslo.
Před opravou končil ve třech záznamech naráz:

  A  nginx access log (``combined`` formát loguje ``$request`` i ``$http_referer``)
  B  uvicorn access log (``"GET /report/<token> HTTP/1.1" 200`` → docker logs)
  C  **tabulka ``app_error_log`` v DB** — ``main.unhandled_exception_handler``
     loguje ``path=request.url.path`` a structlog processor to odbočí do
     ``app_error_log.endpoint``; ``normalize_endpoint()`` šablonovala jen
     číselná/hex/UUID ID, takže base64url token jí prošel CELÝ

Sekce:

  A  ``redact_url_path`` — co redaguje a co (schválně) NE
  B  filtr na uvicorn access logu — token zmizí z reálného tvaru záznamu
  C  telemetrie / ``app_error_log`` — druhá obranná linie
  D  ZDROJOVÁ KONTROLA main.py + nginx.conf — regresní pojistka, že se
     redakce z těch dvou míst zase nevytratí
  E  auditní stopa ``report.viewed`` ZŮSTÁVÁ (cílem bylo zbavit se tokenu,
     ne přehledu o přístupech)
  F  AUD8-014 — e-mail o resetu hesla a hostovaný assetlinks.json

Testy NEVYŽADUJÍ PostgreSQL ani běžící aplikaci.

    cd backend && python -m pytest tests/test_url_secret_redaction_aud8_020.py -q
"""
import logging
import re
from pathlib import Path

import pytest

from services.app_error_service import normalize_endpoint
from utils.access_log import (
    AccessLogPathRedactionFilter,
    install_access_log_redaction,
    redact_url_path,
)
from tests import _cesty_repa as cr

_BACKEND = Path(__file__).resolve().parents[1]
_REPO = _BACKEND.parent

# Realistický token: přesně to, co dělá routers/export_report.py
# (``secrets.token_urlsafe(32)`` → 43 znaků base64url).
TOKEN = "Yb3Qw9xK-nT2rLzA_pV7sD4gH1jM0smyslenyN5tXaZ"  # smysleny
RESET_TOKEN = "hV0kP3wQ-zR9tYuIoA1sD2fG4hJ6kL8mN0bV5cX7zQwErTyUiOpAsDfGsmysleny"  # smysleny


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tahle sada nepotřebuje DB."""
    yield


# ═══════════════════════════════════════════════════════════════════════════
# A — redact_url_path
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("raw,expected", [
    # report token ve všech tvarech, které router opravdu vystavuje
    (f"/report/{TOKEN}", "/report/[REDACTED]"),
    (f"/report/{TOKEN}/pdf", "/report/[REDACTED]/pdf"),
    (f"/report/{TOKEN}/status", "/report/[REDACTED]/status"),
    (f"/report/{TOKEN}/", "/report/[REDACTED]/"),
    (f"/report/{TOKEN}?lang=cs", "/report/[REDACTED]?lang=cs"),
    # token v query stringu (AUD8-014 reset hesla)
    (f"/reset-password?token={RESET_TOKEN}", "/reset-password?token=[REDACTED]"),
    ("/reset-password?token=abc&lang=cs", "/reset-password?token=[REDACTED]&lang=cs"),
    ("/x?access_token=abc&refresh_token=def", "/x?access_token=[REDACTED]&refresh_token=[REDACTED]"),
    ("/x?TOKEN=abc", "/x?TOKEN=[REDACTED]"),
])
def test_a_secrets_are_removed(raw, expected):
    assert redact_url_path(raw) == expected


@pytest.mark.parametrize("raw", [
    # Fixní literál, který si drží backend — podle něj se pozná, jestli se
    # reportu vůbec načetly grafy. Není to tajemství, tak zůstává čitelný.
    "/report/_assets/chart.min.js",
    "/report/_assets/chartjs-plugin-annotation.min.js",
    # Běžné API cesty se nesmí měnit, jinak by se rozbila agregace v dohledu.
    "/api/v1/glucose/readings",
    "/api/v1/meal-events/8123",
    "/api/health/live",
    "/report/",
    "/",
    "",
])
def test_a_non_secrets_pass_through_unchanged(raw):
    assert redact_url_path(raw) == raw


def test_a_is_idempotent_and_typesafe():
    once = redact_url_path(f"/report/{TOKEN}")
    assert redact_url_path(once) == once
    assert redact_url_path(None) is None
    assert redact_url_path(123) == 123


def test_a_token_string_never_survives():
    """Nejtvrdší formulace zadání: token se v návratové hodnotě NESMÍ objevit."""
    for raw in (f"/report/{TOKEN}", f"/report/{TOKEN}/pdf",
                f"/report/{TOKEN}/status?x=1",
                f"/reset-password?token={RESET_TOKEN}"):
        assert TOKEN not in redact_url_path(raw)
        assert RESET_TOKEN not in redact_url_path(raw)


# ═══════════════════════════════════════════════════════════════════════════
# B — filtr na uvicorn access logu
# ═══════════════════════════════════════════════════════════════════════════

def _uvicorn_access_record(path: str, status: int = 200) -> logging.LogRecord:
    """PŘESNĚ ten tvar záznamu, který uvicorn 0.27.1 posílá do uvicorn.access.

    Viz ``uvicorn/protocols/http/*_impl.py`` a ``uvicorn.logging.AccessFormatter``:
    pětice (client_addr, method, full_path, http_version, status_code),
    kde ``full_path`` je cesta VČETNĚ query stringu.
    """
    return logging.LogRecord(
        name="uvicorn.access", level=logging.INFO, pathname=__file__, lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("203.0.113.9:51234", "GET", path, "1.1", status),
        exc_info=None,
    )


def test_b_filter_strips_token_from_access_record():
    record = _uvicorn_access_record(f"/report/{TOKEN}")
    assert AccessLogPathRedactionFilter().filter(record) is True
    rendered = record.getMessage()
    assert TOKEN not in rendered
    assert "/report/[REDACTED]" in rendered
    # Auditně cenné části řádku musí zůstat.
    assert "203.0.113.9" in rendered
    assert "GET" in rendered
    assert rendered.endswith("200")


def test_b_filter_strips_reset_token_from_query():
    record = _uvicorn_access_record(f"/reset-password?token={RESET_TOKEN}")
    assert AccessLogPathRedactionFilter().filter(record) is True
    assert RESET_TOKEN not in record.getMessage()


def test_b_filter_leaves_normal_requests_byte_identical():
    record = _uvicorn_access_record("/api/v1/glucose/readings?since=2026-08-01")
    before = record.getMessage()
    assert AccessLogPathRedactionFilter().filter(record) is True
    assert record.getMessage() == before


def test_b_unknown_record_shape_fails_closed():
    """Jiná verze uvicornu → jiný tvar záznamu. Radši zahodit než pustit token."""
    leaky = logging.LogRecord(
        name="uvicorn.access", level=logging.INFO, pathname=__file__, lineno=1,
        msg=f'GET /report/{TOKEN} -> 200', args=None, exc_info=None,
    )
    assert AccessLogPathRedactionFilter().filter(leaky) is False

    harmless = logging.LogRecord(
        name="uvicorn.access", level=logging.INFO, pathname=__file__, lineno=1,
        msg="GET /api/health/live -> 200", args=None, exc_info=None,
    )
    assert AccessLogPathRedactionFilter().filter(harmless) is True


def test_b_install_is_idempotent_and_actually_attaches():
    logger = logging.getLogger("uvicorn.access")
    for _ in range(3):
        install_access_log_redaction()
    attached = [f for f in logger.filters
                if isinstance(f, AccessLogPathRedactionFilter)]
    assert len(attached) == 1, "opakovaná instalace nesmí navršit filtry"


def test_b_against_real_uvicorn_access_formatter():
    """Nejsilnější důkaz: záznam projde SKUTEČNÝM formatterem uvicornu.

    Kdyby uvicorn někdy změnil tvar ``record.args``, tenhle test spadne dřív,
    než se token začne tiše logovat do stdout kontejneru.
    """
    pytest.importorskip("uvicorn")
    from uvicorn.logging import AccessFormatter

    formatter = AccessFormatter(
        fmt='%(client_addr)s - "%(request_line)s" %(status_code)s',
        use_colors=False,
    )
    record = _uvicorn_access_record(f"/report/{TOKEN}")

    # Bez filtru token v access logu PROKAZATELNĚ je (= původní nález).
    assert TOKEN in formatter.format(record)

    # S filtrem už ne — a řádek si zachová auditní hodnotu.
    record = _uvicorn_access_record(f"/report/{TOKEN}")
    assert AccessLogPathRedactionFilter().filter(record) is True
    rendered = formatter.format(record)
    assert TOKEN not in rendered
    assert "/report/[REDACTED]" in rendered
    assert "203.0.113.9" in rendered


def test_b_end_to_end_through_logging_pipeline(caplog):
    """Záznam projde skutečným logging potrubím, ne jen filtrem naprázdno."""
    install_access_log_redaction()
    logger = logging.getLogger("uvicorn.access")
    previous = logger.propagate
    logger.propagate = True  # ať to caplog vidí; filtr na loggeru běží tak jako tak
    try:
        with caplog.at_level(logging.INFO, logger="uvicorn.access"):
            logger.info('%s - "%s %s HTTP/%s" %d',
                        "203.0.113.9:5000", "GET", f"/report/{TOKEN}/pdf", "1.1", 200)
    finally:
        logger.propagate = previous
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert TOKEN not in text
    assert "/report/[REDACTED]/pdf" in text


# ═══════════════════════════════════════════════════════════════════════════
# C — app_error_log / dohled (druhá obranná linie)
# ═══════════════════════════════════════════════════════════════════════════

def test_c_normalize_endpoint_no_longer_stores_report_token():
    """Regrese původního nálezu: base64url token není hex, takže PROŠEL."""
    out = normalize_endpoint(f"/report/{TOKEN}")
    assert TOKEN not in out
    assert out == "/report/{id}"


def test_c_normalize_endpoint_keeps_known_shapes():
    """Doplněné pravidlo nesmí rozbít stávající šablonování ani běžné cesty."""
    assert normalize_endpoint("/api/v1/meal-events/8123") == "/api/v1/meal-events/{id}"
    assert normalize_endpoint("/report/deadbeefdeadbeefdeadbeef") == "/report/{id}"
    assert normalize_endpoint("/api/v1/bolus-suggestions") == "/api/v1/bolus-suggestions"
    assert normalize_endpoint("/api/v1/sensor-sessions") == "/api/v1/sensor-sessions"
    assert normalize_endpoint("/api/v1/glucose/readings/?since=2026-08-01") \
        == "/api/v1/glucose/readings/"


# ═══════════════════════════════════════════════════════════════════════════
# D — zdrojová kontrola (aby se redakce z těch míst zase nevytratila)
# ═══════════════════════════════════════════════════════════════════════════

def test_d_main_redacts_every_logged_request_path():
    src = (_BACKEND / "main.py").read_text(encoding="utf-8")
    raw = re.findall(r"path=\s*str\(request\.url\.path\)", src)
    assert not raw, (
        "main.py loguje syrovou cestu — tenhle řádek končí v app_error_log "
        "v DB i v dohledu, takže by tudy odtekl report token. "
        "Obal ho do redact_url_path()."
    )
    assert "install_access_log_redaction()" in src


def test_g2_nginx_i_compose_v_repu_jsou_2026_11_19():
    """G-2 (19. 11. 2026): testy níž čtou každou nginx / compose konfiguraci, která v repu je
    (soukromé: produkce i vzor ``deploy/``, veřejný export: vzor). Měřidlo: nic povinného nechybí."""
    assert not cr.povinne_chybi(), cr.povinne_chybi()
    assert cr.nginx_konfigurace() and cr.compose_s_mountem()


_NGINXY = pytest.mark.parametrize("conf_cesta", cr.nginx_konfigurace(),
                                  ids=lambda p: p.relative_to(cr.KOREN).as_posix())


@_NGINXY
def test_d_nginx_report_location_has_redacted_access_log(conf_cesta):
    conf = conf_cesta.read_text(encoding="utf-8")
    assert "log_format glucobite_report_redacted" in conf
    assert "access_log /var/log/nginx/access.log glucobite_report_redacted;" in conf

    # Redigované formáty NESMÍ obsahovat nic, v čem token je.
    for name in ("glucobite_report_redacted", "glucobite_reset_redacted"):
        start = conf.index(f"log_format {name}")
        block = conf[start:conf.index(";", start)]
        for forbidden in ("$request_uri", "$uri", "$args", "$http_referer"):
            assert forbidden not in block, f"{name} obsahuje {forbidden}"
        # `$request` je celý řádek požadavku i s cestou; `$request_method`
        # a `$request_time` jsou jiné proměnné a jsou v pořádku.
        assert not re.search(r"\$request(?![a-z_])", block), \
            f"{name} obsahuje $request (celá cesta i s tokenem)"


@_NGINXY
def test_d_report_location_is_the_one_that_got_the_redacted_log(conf_cesta):
    """Pojistka na umístění: direktiva musí být UVNITŘ `location /report/`."""
    conf = conf_cesta.read_text(encoding="utf-8")
    start = conf.index("location /report/ {")
    end = conf.index("\n        }", start)
    block = conf[start:end]
    assert "glucobite_report_redacted" in block


# ═══════════════════════════════════════════════════════════════════════════
# E — auditní stopa přístupu k reportu ZŮSTÁVÁ (D-05)
# ═══════════════════════════════════════════════════════════════════════════

def test_e_report_access_audit_trail_survives():
    """Cílem bylo zbavit se tokenu, ne přehledu o přístupech.

    Access log tedy smí přijít o token — ale aplikační stopa (kdo, kdy, odkud
    report otevřel) musí zůstat, jinak je D-05 nesplněné.
    """
    src = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    assert 'action="report.viewed"' in src
    assert "_record_access" in src
    for field in ("ip_address=", "user_agent=", "last_accessed_at", "access_count"):
        assert field in src, f"auditní stopa přišla o {field}"

    audit = (_BACKEND / "models" / "audit_log.py").read_text(encoding="utf-8")
    assert "report.viewed" in audit


# ═══════════════════════════════════════════════════════════════════════════
# F — AUD8-014: App Link pro reset hesla
# ═══════════════════════════════════════════════════════════════════════════

def test_f_reset_email_offers_https_link_but_keeps_old_paths(monkeypatch):
    """HTTPS odkaz je nový primární — ale starý klient nesmí zůstat bez cesty."""
    import routers.password_reset as pr

    captured = {}

    async def _fake_send(msg, **kwargs):
        captured["msg"] = msg

    # ⭐ VV-S1/VV-S2 (28. 10. 2026): host i veřejná adresa už nemají výchozí
    # hodnotu majitele ⇒ test je nastaví jako `.env` na serveru.
    monkeypatch.setattr(pr, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(pr, "PUBLIC_BASE_URL", "https://glucobite.example.test")
    monkeypatch.setattr(pr, "SMTP_USER", "user@example.test")
    monkeypatch.setattr(pr, "SMTP_PASSWORD", "x")
    monkeypatch.setattr(pr.aiosmtplib, "send", _fake_send)

    import asyncio
    asyncio.run(pr._send_reset_email("patient@example.test", RESET_TOKEN))

    body = captured["msg"].get_content()
    # 1) nový primární odkaz (App Link)
    assert f"{pr.PUBLIC_BASE_URL}/reset-password?token={RESET_TOKEN}" in body
    # 2) ZPĚTNÁ KOMPATIBILITA — starý APK bez ověřeného App Linku
    assert f"glucobite://reset-password?token={RESET_TOKEN}" in body
    # 3) poslední jistota: ruční opsání kódu
    assert RESET_TOKEN in body
    assert "manually" in body
    # HTTPS odkaz musí být uveden PŘED custom scheme (pořadí = priorita)
    assert body.index("https://") < body.index("glucobite://")


def test_f_reset_email_base_url_matches_app_link_host():
    """Adresa v e-mailu se MUSÍ shodovat s android:host v manifestu,
    jinak Android odkaz neověří a otevře prohlížeč."""
    import routers.password_reset as pr

    manifest = (_REPO / "mobile" / "android" / "app" / "src" / "main"
                / "AndroidManifest.xml").read_text(encoding="utf-8")
    host = re.search(r'android:host="([^"]+)"\s+android:path="/reset-password"',
                     manifest)
    assert host, "manifest už nemá App Link na /reset-password"
    h = host.group(1)
    if h == "${gbAppLinkHost}":
        # VV-B5 (28. 10. 2026): host z konfigurace sestavení; výchozí (bez
        # glucobite.config.json) je v build.gradle.kts `gbVychoziAppLinkHost`.
        gradle = (_REPO / "mobile" / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        m = re.search(r'val gbVychoziAppLinkHost = "([^"]+)"', gradle)
        assert m, "build.gradle.kts nemá výchozí host App Linku"
        h = m.group(1)
        # K-A3G5-1 (STOP A3 run3, 30. 10. 2026): záloha je neutrální (A2) a
        # release ji nepoužije (build-apk.ps1 bez platné GB_API_BASE_URL
        # zastaví). Skutečný host dosazuje build z glucobite.config.json (mimo
        # git) ⇒ shodu s PUBLIC_BASE_URL tady ověřit nejde — hlídá ji ruční P2 /
        # health-check (K-A3G5-2). ⛔ porovnávat PUBLIC_BASE_URL se zálohou.
        assert h == "glucobite.example", "záloha hostu App Linku není neutrální"
        if pr.PUBLIC_BASE_URL:
            assert re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?", pr.PUBLIC_BASE_URL)
    # ⭐ VV-S2 (28. 10. 2026): adresa jde jen z `PUBLIC_BASE_URL` (⛔ výchozí
    # adresa majitele v kódu). Nastavená ⇒ musí sedět s hostem App Linku
    # (jen u hostu natvrdo v manifestu — starý tvar).
    elif pr.PUBLIC_BASE_URL:
        assert pr.PUBLIC_BASE_URL == f"https://{h}"
    src = Path(pr.__file__).read_text(encoding="utf-8")
    assert h not in src, "výchozí host App Linku zase natvrdo v routers/password_reset.py"


def test_f_app_link_host_na_produkci_2026_10_30(monkeypatch):
    """K-A3G5-1: na produkci je PUBLIC_BASE_URL nastavená (G5 na serveru).
    Dnes spadne (srovnání se zálohou glucobite.example) → po opravě projde;
    výsledek nezávisí na .env stroje, kde test běží."""
    import routers.password_reset as pr

    monkeypatch.setattr(pr, "PUBLIC_BASE_URL", "https://provozovatel.example")
    test_f_reset_email_base_url_matches_app_link_host()

    monkeypatch.setattr(pr, "PUBLIC_BASE_URL", "https://provozovatel.example/cesta")
    with pytest.raises(AssertionError):
        test_f_reset_email_base_url_matches_app_link_host()


# test_f_assetlinks_is_hosted_and_wellformed a test_f_assetlinks_ma_SKUTECNY_otisk_ne_zastupny_text
# (G-2, 19. 11. 2026) -> test_url_secret_redaction_aud8_020_soukrome_2026_11_19.py: čtou skutečný
# nginx/public/assetlinks.json autora (veřejné repo má jen deploy/assetlinks.json.template).


def test_f_v_repu_NENI_privatni_klic_k_tomu_otisku():
    """⭐ Doplněk k testu výš — ať se nezamění „otisk smí" za „klíč smí".

    🔴 Otisk (veřejný) v repu být **musí**. Privátní klíč (`*.jks`,
    `key.properties`) ⛔ **nikdy**. Tenhle test stojí hned vedle, aby ta
    hranice byla vidět na jednom místě.
    """
    ci = (_REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    # ⭐ Napřed měřidlo: soubor musí existovat a nést ten guard.
    assert "PATTERN=" in ci, "⛔ CI guard zmizel — kontrola níž netvrdí nic."
    for tajemstvi in (r"\.jks$", r"key\.properties$", r"developer_key", r"\.der$"):
        assert tajemstvi in ci, (
            f"⛔ CI přestalo blokovat {tajemstvi!r}. Otisk je veřejný, "
            f"ale podpisový KLÍČ v repu ⛔ nemá co dělat."
        )


@_NGINXY
def test_f_nginx_serves_assetlinks_without_redirect(conf_cesta):
    conf = conf_cesta.read_text(encoding="utf-8")
    start = conf.index("location = /.well-known/assetlinks.json {")
    block = conf[start:conf.index("\n        }", start)]
    assert "alias /etc/nginx/public/assetlinks.json;" in block
    assert "default_type application/json;" in block
    # Přesná shoda `=` má prednost pred `location /` (které vrací 404),
    # a v bloku nesmí být žádné přesměrování — Android verifier ho odmítne.
    assert "return " not in block
    assert "rewrite " not in block


@pytest.mark.parametrize("compose_cesta,mount", cr.compose_s_mountem(),
                         ids=lambda x: x.relative_to(cr.KOREN).as_posix() if hasattr(x, "relative_to") else "")
def test_f_compose_mountuje_nginx_public(compose_cesta, mount):
    """Bez mountu by `alias /etc/nginx/public/assetlinks.json` vracel 404 (z test_f_nginx_serves_…)."""
    assert mount in compose_cesta.read_text(encoding="utf-8")


def test_f_reset_password_landing_has_no_script_and_no_token_echo():
    html = cr.nginx_soubor("public/reset-password.html").read_text(encoding="utf-8")
    assert "<script" not in html.lower(), \
        "CSP povoluje jen script-src 'self'; a stránka nemá s tokenem nic dělat"
    assert "token" not in html.lower().split("<body")[1], \
        "záložní stránka nesmí token zobrazovat ani zpracovávat"
