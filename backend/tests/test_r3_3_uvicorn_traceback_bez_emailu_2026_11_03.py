"""⭐ R3-3 (3. 11. 2026): traceback v `uvicorn.error` nesmí nést `Key (email)=…`.

R2-8 vyčistilo jen náš zápis (`main._popis_neosetrene_chyby`); Starlette
výjimku po handleru znovu vyhodí a uvicorn ji zaloguje celou („Exception in
ASGI application“) ⇒ e-mail z DETAILu asyncpg + parametry INSERTu ve stdout.

Dnes spadne (`install_uvicorn_error_redaction` neexistuje, traceback nese
e-mail) → po opravě projde. Bez DB.
"""
import io
import logging

from sqlalchemy.exc import IntegrityError

EMAIL = "jan.novak@example.test"


class _UniqueViolation(Exception):
    """Napodobenina asyncpg `UniqueViolationError` (nese `constraint_name`)."""

    constraint_name = "uq_users_email"


def _integrity() -> IntegrityError:
    orig = _UniqueViolation(
        'duplicate key value violates unique constraint "uq_users_email"\n'
        f"DETAIL:  Key (email)=({EMAIL}) already exists.")
    try:
        try:
            raise orig
        except _UniqueViolation as e:
            raise IntegrityError(
                "INSERT INTO users (email, password_hash) VALUES ($1, $2)",
                (EMAIL, "$2b$12$tajnyhash"), e) from e
    except IntegrityError as exc:
        return exc


def _zaloguj(exc: BaseException, jmeno="uvicorn.error") -> str:
    from utils.access_log import install_uvicorn_error_redaction

    log = logging.getLogger(jmeno)
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    log.addHandler(h)
    stara_uroven, stary_propagate = log.level, log.propagate
    log.setLevel(logging.ERROR)
    log.propagate = False
    try:
        install_uvicorn_error_redaction()
        # Tvar volání uvicornu (`httptools_impl` / `h11_impl`).
        log.error("Exception in ASGI application\n", exc_info=exc)
    finally:
        log.removeHandler(h)
        log.setLevel(stara_uroven)
        log.propagate = stary_propagate
    return buf.getvalue()


def test_r3_3_integrity_traceback_bez_emailu_a_hashe_2026_11_03():
    vystup = _zaloguj(_integrity())
    assert "Exception in ASGI application" in vystup  # ⛔ záznam nezmizel
    assert EMAIL not in vystup
    assert "tajnyhash" not in vystup
    assert "Key (" not in vystup
    assert "IntegrityError" in vystup and "uq_users_email" in vystup


def test_r3_3_obycejna_vyjimka_traceback_zustava_2026_11_03():
    try:
        raise ValueError("neco jineho")
    except ValueError as e:
        vystup = _zaloguj(e)
    assert "Traceback" in vystup and "neco jineho" in vystup


def test_r3_3_instalace_je_idempotentni_a_v_main_2026_11_03():
    from pathlib import Path

    from utils.access_log import (UvicornErrorIntegrityRedactionFilter,
                                  install_uvicorn_error_redaction)

    install_uvicorn_error_redaction()
    install_uvicorn_error_redaction()
    filtry = [f for f in logging.getLogger("uvicorn.error").filters
              if isinstance(f, UvicornErrorIntegrityRedactionFilter)]
    assert len(filtry) == 1
    src = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
    assert "install_uvicorn_error_redaction()" in src
