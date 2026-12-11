"""🔴 „ZÁLOHA SELHALA 5×" místo ❔ „NEVÍME" — 21. 9. 2026.

⭐⭐ PROČ: kopie na NAS padala **pět dní po sobě** (17.–21. 9.) a dohled o tom
hlásil ❔ *„NEVÍME, jestli proběhla — potvrzenka je stará 120 h"*. Skript
přitom **věděl**, že selhal: měl to v ``nas-copy.log`` pětkrát za sebou.
Ven ale uměl říct jen *nepřítomnost potvrzenky* — a ta je nerozlišitelná od
*„skript vůbec neběžel"*.

⭐ *Pojistka, která zná svou chybu a mlčí o ní, je horší než žádná — vypadá
totiž jako „zatím nic".*

⛔⛔ **ČEHO SE TENHLE TEST NEJVÍC BOJÍ** (oddíl 3): že se ve snaze „hlásit
poruchy" rozpustí třístavovost. ❔ *nevíme* ⛔ **NENÍ** 🔴 *selhalo*.
Nula selhání ani chybějící deník ⛔ nesmí vyrobit červenou — a naopak
doložené selhání ⛔ nesmí zůstat šedé.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import inspect
import json
from pathlib import Path

from app.backup_status import (
    STATE_ERROR,
    STATE_OK,
    precti_denik,
    read_status,
    snapshot,
)

TEDKA = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)


def _potvrzenka(tmp_path: Path, *, stari_h: float) -> Path:
    p = tmp_path / "stav.json"
    kdy = TEDKA - timedelta(hours=stari_h)
    p.write_text(
        json.dumps(
            {
                "finished_at": kdy.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "db_bytes": 12_583_314,
                "uploads_bytes": 4_479_407,
            }
        ),
        encoding="utf-8",
    )
    return p


def _denik(tmp_path: Path, **pole: object) -> Path:
    p = tmp_path / "denik.json"
    p.write_text(json.dumps(pole), encoding="utf-8")
    return p


def _stav(potvrzenka: Path, denik: Path | None):
    return read_status(
        potvrzenka,
        stale_after_hours=30,
        now=TEDKA,
        failures_path=denik,
        log_path="/var/log/glucobite-nas-copy.log",
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1 · ČTENÍ DENÍKU — ⛔ nikdy nevyhazuje a ⛔ nikdy si nevymýšlí nulu
# ═══════════════════════════════════════════════════════════════════════════


def test_denik_ktery_neexistuje_je_NEVIME_a_nikoli_nula(tmp_path: Path) -> None:
    """⭐⭐ Nula je TVRZENÍ („neselhalo"). Chybějící soubor je ❔ NEZNALOST."""
    assert precti_denik(tmp_path / "neni.json")["consecutive"] is None


def test_denik_bez_cesty_je_NEVIME() -> None:
    assert precti_denik(None)["consecutive"] is None


def test_rozbity_json_je_NEVIME_a_nespadne(tmp_path: Path) -> None:
    p = tmp_path / "rozbity.json"
    p.write_text("{tohle ⛔ není json", encoding="utf-8")
    assert precti_denik(p)["consecutive"] is None


def test_denik_ktery_neni_slovnik_je_NEVIME(tmp_path: Path) -> None:
    p = tmp_path / "pole.json"
    p.write_text("[1, 2, 3]", encoding="utf-8")
    assert precti_denik(p)["consecutive"] is None


def test_denik_precte_pocet_i_duvod(tmp_path: Path) -> None:
    p = _denik(tmp_path, consecutive=5, last_error="nejde založit strukturu")
    assert precti_denik(p)["consecutive"] == 5
    assert precti_denik(p)["last_error"] == "nejde založit strukturu"


def test_prazdny_duvod_se_necte_jako_duvod(tmp_path: Path) -> None:
    """⛔ Prázdný řetězec by se v popisku vykreslil jako uříznutá věta."""
    p = _denik(tmp_path, consecutive=2, last_error="")
    assert precti_denik(p)["last_error"] is None


# ═══════════════════════════════════════════════════════════════════════════
# 2 · DOLOŽENÉ SELHÁNÍ ⇒ 🔴 „SELHALA 5×", ⛔ ne ❔ „nevíme"
# ═══════════════════════════════════════════════════════════════════════════


def test_stara_potvrzenka_plus_selhani_je_failing(tmp_path: Path) -> None:
    vysledek = _stav(
        _potvrzenka(tmp_path, stari_h=120),
        _denik(tmp_path, consecutive=5, last_error="nejde založit strukturu"),
    )
    assert vysledek["reason"] == "failing"
    assert vysledek["failures_count"] == 5


def test_popisek_rekne_POCET_i_DUVOD(tmp_path: Path) -> None:
    """⭐ Číslo bez důvodu pošle člověka hledat; důvod bez čísla neřekne, jak dlouho."""
    vysledek = _stav(
        _potvrzenka(tmp_path, stari_h=120),
        _denik(tmp_path, consecutive=5, last_error="nejde založit strukturu"),
    )
    popisek = str(vysledek["reason_label"])
    assert "5×" in popisek
    assert "nejde založit strukturu" in popisek


def test_popisek_nema_nevyplneny_placeholder(tmp_path: Path) -> None:
    """🪤 `{pocet}` v textu na obrazovce je ostuda — stalo se to 10. 9. u matice verzí."""
    vysledek = _stav(
        _potvrzenka(tmp_path, stari_h=120),
        _denik(tmp_path, consecutive=3, last_error="cíl je read-only"),
    )
    popisek = str(vysledek["reason_label"])
    assert "{" not in popisek and "}" not in popisek


def test_selhani_bez_zapsaneho_duvodu_to_PRIZNA(tmp_path: Path) -> None:
    """❔ Chybějící důvod se řekne nahlas, ⛔ nenahrazuje se prázdnem."""
    vysledek = _stav(
        _potvrzenka(tmp_path, stari_h=120), _denik(tmp_path, consecutive=2)
    )
    assert "nezapsal" in str(vysledek["reason_label"])


# ═══════════════════════════════════════════════════════════════════════════
# 3 · ⛔⛔ TŘÍSTAVOVOST SE ⛔ NESMÍ ROZPUSTIT
# ═══════════════════════════════════════════════════════════════════════════


def test_nula_selhani_zustava_NEVIME(tmp_path: Path) -> None:
    """⛔ `consecutive=0` ⛔ NENÍ důkaz poruchy — je to důkaz, že poslední běh prošel."""
    vysledek = _stav(
        _potvrzenka(tmp_path, stari_h=120), _denik(tmp_path, consecutive=0)
    )
    assert vysledek["reason"] == "stale"


def test_chybejici_denik_zustava_NEVIME(tmp_path: Path) -> None:
    """⭐ Skript možná vůbec neběžel — a to je JINÝ stav než „selhal"."""
    vysledek = _stav(_potvrzenka(tmp_path, stari_h=120), tmp_path / "neni.json")
    assert vysledek["reason"] == "stale"


def test_cerstva_potvrzenka_PREBIJI_denik(tmp_path: Path) -> None:
    """⭐⭐ Doběhlo to teď ⇒ stará selhání ⛔ nesmí barvit obrazovku načerveno.

    Jinak by po opravě poruchy zůstala karta červená navždy.
    """
    vysledek = _stav(
        _potvrzenka(tmp_path, stari_h=1),
        _denik(tmp_path, consecutive=5, last_error="stará chyba"),
    )
    assert vysledek["state"] == STATE_OK
    assert vysledek["reason"] == "fresh"


def test_zavaznost_se_NEMENI(tmp_path: Path) -> None:
    """⚠️ Mění se jen to, CO se tvrdí — ⛔ ne jak hlasitě. Poplach chodí dál."""
    for denik in (
        _denik(tmp_path, consecutive=5, last_error="x"),
        _denik(tmp_path, consecutive=0),
    ):
        assert _stav(_potvrzenka(tmp_path, stari_h=120), denik)["state"] == STATE_ERROR


# ═══════════════════════════════════════════════════════════════════════════
# 4 · ŘETĚZ AŽ K DIVÁKOVI — ⭐ údaj, který nikdo neuvidí, neexistuje
# ═══════════════════════════════════════════════════════════════════════════


def test_snapshot_umi_prijmout_oba_deniky() -> None:
    """🪤 Kdyby se parametr někde po cestě ztratil, deník by se psal a ⛔ nikdo by ho nečetl."""
    parametry = inspect.signature(snapshot).parameters
    assert "nas_copy_failures_path" in parametry
    assert "server_backup_failures_path" in parametry


def test_main_predava_obe_cesty_z_konfigurace() -> None:
    """⭐ Čte se ZDROJ, ⛔ ne chování — tenhle řetěz nejde otestovat bez běžícího serveru."""
    zdroj = Path(__file__).resolve().parents[1] / "app" / "main.py"
    text = zdroj.read_text(encoding="utf-8")
    assert "nas_copy_failures_path=settings.nas_copy_failures_path" in text
    assert "server_backup_failures_path=settings.server_backup_failures_path" in text


def test_snapshot_propusti_denik_az_do_vysledku(tmp_path: Path) -> None:
    """⭐⭐ Nejdůležitější test oddílu: ⛔ ne „parametr existuje", ale „projde skrz"."""
    vysledek = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=_potvrzenka(tmp_path, stari_h=120),
        server_backup_path=tmp_path / "c.json",
        cert_path=tmp_path / "d.json",
        cleanup_path=tmp_path / "e.json",
        now=TEDKA,
        nas_copy_failures_path=_denik(
            tmp_path, consecutive=5, last_error="nejde založit strukturu"
        ),
    )
    assert vysledek["backup_nas"]["reason"] == "failing"
    assert "5×" in str(vysledek["backup_nas"]["reason_label"])
