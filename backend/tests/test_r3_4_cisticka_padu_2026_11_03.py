"""⭐ R3-4 (3. 11. 2026): čistička hlášení pádů (R2-6) propouštěla odkaz na
report pro lékaře (``/report/<token>``), zvací kód (``invite_code=…``) a OAuth
``code=`` / ``state=``; varování navíc šlo do telemetrie (anonymní POST plnil
dohled).

Dnes spadne (token / kód v logu, chybí ``telemetry=False``) → po opravě projde.
Bez DB.
"""
from structlog.testing import capture_logs

TOKEN = "Zr8kQ2-x_Yw9PqLmN3vB7cT1aS5dF0smyslenyM8nO2"  # smysleny, tvar token_urlsafe(32)


def _zaznam(error="", stack=""):
    import routers.crash_report as cr

    report = cr.CrashReportRequest(app_version="1.42.0", platform="android",
                                   error=error, stack_trace=stack)
    with capture_logs() as logy:
        cr._zaloguj_ocistene(report)
    return next(z for z in logy if z["event"] == "crash_report.logged_without_email")


def test_r3_4_odkaz_reportu_bez_tokenu_2026_11_03():
    z = _zaznam(error=f"DioException GET https://x.test/report/{TOKEN}/pdf 500",
                stack=f"#0 open (package:mobile/r.dart:1:1) /report/{TOKEN}")
    assert TOKEN not in z["error"] and TOKEN not in z["stack_trace"]
    assert "/report/<redacted>/pdf" in z["error"]
    assert "DioException" in z["error"] and "r.dart:1:1" in z["stack_trace"]


def test_r3_4_zvaci_kod_a_oauth_bez_hodnoty_2026_11_03():
    z = _zaznam(error=(
        "FormatException glucobite://register?invite_code=K7QX-M2PA&server=x "
        "callback?code=oauthSECRET123&state=podpisSTATE9 kod: ABCD-EFGH"))
    for tajne in ("K7QX-M2PA", "oauthSECRET123", "podpisSTATE9", "ABCD-EFGH"):
        assert tajne not in z["error"], tajne
    assert "invite_code=<redacted>" in z["error"]
    assert "FormatException" in z["error"]


def test_r3_4_status_code_v_textu_zustava_2026_11_03():
    z = _zaznam(error="HttpException: status code: 403, error_code=E42")
    assert "status code: 403" in z["error"]
    assert "error_code=E42" in z["error"]


def test_r3_4_varovani_nejde_do_telemetrie_2026_11_03():
    z = _zaznam(error="StateError: boom")
    assert z["telemetry"] is False
    assert z["log_level"] == "warning"  # ⛔ záznam v logu kontejneru zůstává


def test_r3_4_assets_reportu_zustavaji_citelne_2026_11_03():
    z = _zaznam(error="load /report/_assets/chart.js failed")
    assert "/report/_assets/chart.js" in z["error"]
