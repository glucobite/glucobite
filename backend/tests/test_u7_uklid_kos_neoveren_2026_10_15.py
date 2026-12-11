"""⭐ U7-5 (15. 10. 2026) — `kos_neoveren` v info řádku `cleanup.erasure_leftovers`.

`data_subject_service.uklid_kose` vrací i `kos_neoveren` (B8-SOUBORY:
nečitelný kořen koše ⇒ 1 + ERROR). Souhrnný info řádek týdenního úklidu
(`cleanup_tasks.cleanup_erasure_leftovers`) ale logoval jen `smazano` /
`zbylo` ⇒ z logu úklidu nešlo poznat, že se koš vůbec nepodařilo ověřit
(BACKLOG „🧾 Zbytky B8", `B8-BACKEND.md` PŘEDAT 2b).

Proti kódu PŘED U7-5 (15. 10. 2026, `git archive HEAD backend`): test padá
(`kos_neoveren` v řádku chybí). Po opravě prochází. Bez DB (falešná session,
falešné služby, falešný logger).
    cd backend && .venv\\Scripts\\python.exe -m pytest --noconftest -q \
        tests/test_u7_uklid_kos_neoveren_2026_10_15.py
"""
from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def commit(self):
        pass


class _Logger:
    def __init__(self):
        self.info_radky: list = []

    def info(self, udalost, **kw):
        self.info_radky.append((udalost, kw))

    def exception(self, *a, **kw):  # pragma: no cover — nemá nastat
        raise AssertionError(f"neočekávaná výjimka v úklidu: {a} {kw}")

    def warning(self, *a, **kw):
        pass

    error = warning


async def test_kos_neoveren_v_info_radku_uklidu_2026_10_15(monkeypatch):
    import cleanup_tasks
    from services import data_subject_service, training_suppression

    async def _kos(db):
        return {"smazano": 0, "zbylo": 0, "kos_neoveren": 1}

    async def _artefakty(db):
        return {"purged": 0, "failed": 0}

    falesny = _Logger()
    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", _Session)
    monkeypatch.setattr(cleanup_tasks, "logger", falesny)
    monkeypatch.setattr(data_subject_service, "uklid_kose", _kos)
    monkeypatch.setattr(training_suppression, "opakuj_nedokonceny_vymaz", _artefakty)

    out = await cleanup_tasks.cleanup_erasure_leftovers()

    assert out["kos"]["kos_neoveren"] == 1
    radky = [kw for u, kw in falesny.info_radky if u == "cleanup.erasure_leftovers"]
    assert len(radky) == 1
    assert radky[0].get("kos_neoveren") == 1, radky[0]
    # Dosavadní pole zůstávají.
    assert {"smazano", "zbylo", "purged", "failed"} <= set(radky[0])
