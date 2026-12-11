"""❔ `hc_permissions_unknown` — ZAPNUTO, ale ⛔ jen tam, kde to něco znamená.

## Co se zapíná

Od 21. 9. 2026 backend přijímá `hc_permissions_granted` (migrace 0085)
a hlásí ⛔ `hc_permissions_missing`, když je pole prokazatelně `False`.
Stav ❔ *„nevíme"* zůstal **záměrně vypnutý** — a v kódu k tomu byl
poctivý komentář: dokud neexistuje APK, které to pole posílá, přepnulo by
`hc_permissions_unknown` **celou kohortu** z „ok" na „unknown" kvůli
oprávnění, které ⛔ neohrožuje hypo alarm.

⭐⭐ *Poplach, který je špatně hned první den, se do třetího dne naučí
člověk ignorovat.*

## 🪤 Proč to ⛔ NENÍ „teď už APK existuje, tak to zapneme"

APK **1.12.0** to pole posílá. Jenže na telefonech pořád běží i starší
appky — a ty ho poslat ⛔ **neumějí**. Jejich mlčení tedy ⛔ **není
nevědomost o oprávnění**; je to *očekávané ticho*.

⭐⭐ *Každé tvrzení o NEPŘÍTOMNOSTI potřebuje napřed důkaz, že se dívalo
na něco neprázdného.*

⇒ ❔ se hlásí **jen u appky, která to pole poslat UMÍ** (`app_version`
≥ 1.12.0) a přesto ho neposlala. To už je skutečná nevědomost.

## 🪤 A past, na kterou tenhle soubor cílí nejvíc

``"1.9.0" >= "1.12.0"`` je v Pythonu **True** — řetězce se porovnávají
znak po znaku a ``9`` > ``1``. Kdyby se verze porovnávala takhle, pustila
by ❔ přesně na tu kohortu starých APK, kterou má výjimka chránit.
⇒ Oddíl 2 to měří jmenovitě.
"""

from __future__ import annotations

import inspect

import pytest

from services import patient_ops_service as ops


# ═══════════════════════════════════════════════════════════════════════════
# 1 · KDY SE ❔ HLÁSÍ A KDY ⛔ NE
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("verze", ["1.12.0", "1.12.1", "1.12.1+20", "1.13.0", "2.0.0"])
def test_nova_appka_ktera_pole_neposlala_je_NEVIME(verze: str) -> None:
    """⭐ Umí to poslat a neposlala ⇒ skutečná nevědomost."""
    assert ops._appka_umi_hc_pole(verze) is True


@pytest.mark.parametrize("verze", ["1.11.0", "1.9.0", "1.9.0+15", "1.7.0", "0.9.9"])
def test_stara_appka_MLCI_a_je_to_v_poradku(verze: str) -> None:
    """🪤 TA PAST. `"1.9.0" >= "1.12.0"` je jako řetězec **True**.

    Kdyby se porovnávalo textově, dostala by celá kohorta starých APK ❔
    kvůli poli, které ⛔ neumí poslat.
    """
    assert ops._appka_umi_hc_pole(verze) is False, (
        f"⛔ Verze {verze} je STARŠÍ než 1.12.0 a pole poslat NEUMÍ. "
        f"Hlásit u ní ❔ je jako hlásit, že auto bez tachometru „neví, "
        f"jak rychle jede\"."
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2 · ⛔ NEZJISTITELNÁ VERZE ⇒ ⛔ ŽÁDNÝ NÁLEZ (fail-safe je False)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("verze", [None, "", "   ", "nesmysl", "v1.12", "1.12.0-beta", "..."])
def test_neprecitelna_verze_radsi_MLCI(verze: object) -> None:
    """⭐⭐ Fail-safe je tady `False`, ⛔ ne `True`.

    Tvrzení *„nevíme, jestli má oprávnění"* už samo předpokládá, že appka
    umí odpovědět — a **to právě nevíme**.
    ⇒ Raději žádný nález než nález postavený na domněnce.
    """
    assert ops._appka_umi_hc_pole(verze) is False  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════════════
# 3 · ⛔⛔ TŘÍSTAVOVOST SE ⛔ NESMÍ SLÉT DOHROMADY
# ═══════════════════════════════════════════════════════════════════════════


def test_false_zustava_degraded_a_unknown_zustava_unknown() -> None:
    """⛔ `False` (prokazatelně chybí) a `None` (nevíme) ⛔ NEJSOU totéž.

    🔍 Čte se ZDROJ, protože rozdíl je právě v tom, který stav se přidá —
    a to je jednořádkové rozhodnutí, které jde omylem sjednotit.
    """
    zdroj = inspect.getsource(ops)
    i_miss = zdroj.index('reasons.append("hc_permissions_missing")')
    i_unk = zdroj.index('reasons.append("hc_permissions_unknown")')
    assert i_miss < i_unk, "⛔ Pořadí větví se prohodilo — `False` musí být první."
    assert '"degraded"' in zdroj[i_miss : i_miss + 120], (
        "⛔ Prokazatelně chybějící oprávnění přestalo být `degraded`."
    )
    assert '"unknown"' in zdroj[i_unk : i_unk + 160], (
        "⛔ ❔ se zvedlo nad `unknown`. Health Connect ⛔ NENESE glykémii — "
        "hypo alarm tím neohrožuje a `degraded` by byl planý poplach."
    )


def test_hc_NIKDY_nezvedne_stav_na_critical() -> None:
    """🔴 Pojistka proti budoucímu „sjednocení" s DND/monitoringem.

    `dnd_unknown` a `monitoring_unknown` sedí **na cestě hypo alarmu**.
    Health Connect ⛔ ne. Kdyby to někdo sjednotil, vyrobí planý poplach.
    """
    zdroj = inspect.getsource(ops)
    i_unk = zdroj.index('reasons.append("hc_permissions_unknown")')
    okoli = zdroj[i_unk : i_unk + 200]
    assert '"critical"' not in okoli, (
        "🔴 hc_permissions_unknown zvedá stav na `critical`. To je planý "
        "poplach: Health Connect nenese glykémii."
    )


def test_popisek_existuje_i_v_dohledu() -> None:
    """⭐ *Údaj, který nikdo neuvidí, je totéž co údaj, který neexistuje.*

    🪤 Backend smí nález vyrobit jen tehdy, když ho dohled umí pojmenovat —
    jinak se na obrazovce objeví holý technický řetězec.
    """
    from pathlib import Path

    policy = (
        Path(__file__).resolve().parents[2]
        / "admin-dashboard"
        / "app"
        / "policy.py"
    )
    if not policy.exists():  # pragma: no cover
        pytest.skip(
            "❔ NEZMĚŘENO: admin-dashboard/app/policy.py není v téhle kopii "
            "(brána kopíruje celé repo, takže tady být MÁ)."
        )
    assert "hc_permissions_unknown" in policy.read_text(encoding="utf-8"), (
        "⛔ Dohled pro ten nález nemá popisek ⇒ člověk uvidí holý kód."
    )
