from dataclasses import dataclass, field
import os
from pathlib import Path


#: 🧩 U14 / F8 (18. 10. 2026): dřív natvrdo; teď env.
#: ⭐ VV-D1 (29. 10. 2026, GlucoBite Open): výchozí hodnoty už ⛔ nejsou adresy
#: serveru majitele (LAN IP, uživatel NUC v cestě) — jen neutrální `localhost`.
#: Konkrétní server je dává v env (`deploy/redeploy.sh` je čte ze souboru
#: `dashboard.env` vedle secretů, viz tamtéž). ⚠️ `deploy/redeploy.sh`
#: mountuje secrety právě sem (`CONTAINER_SECRET_DIR`) — když env změníš,
#: musí se změnit i cíl mountu.
DEFAULT_SECRET_DIR = "/run/secrets/glucobite-dashboard"
DEFAULT_BACKEND_ORIGIN = "http://glucobite:8765"
DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1")
DEFAULT_ALLOWED_ORIGINS: tuple[str, ...] = ("https://localhost:9443",)
DEFAULT_PUBLIC_DASHBOARD_URL = "https://localhost:9443"
#: ⭐ F0 skupina D / R3-15 — majitel 3. 11. 2026 „ano": stránka Systém už nemá
#: cestu projektu na serveru a provozního uživatele natvrdo v šabloně, ale
#: z env `DASHBOARD_SERVER_PROJECT_DIR` / `DASHBOARD_SERVER_OPS_USER`.
#: ⭐ Den D (5. 11. 2026, majitel 4. 11. „Ano, kód + test, krok na serveru až před
#: nasazením“): výchozí hodnoty jsou NEUTRÁLNÍ (cesta z veřejných návodů
#: `docs/self-host/NAVOD-*.md`, uživatel `$USER` = kdo příkaz spustí — v shellu se
#: sám dosadí). Konkrétní server je dává v `dashboard.env` (`deploy/redeploy.sh`,
#: `DASH_ENV_KEYS`); ⭐ DD-17 (6. 11. 2026): chybí-li tam, `redeploy.sh` je doplní
#: sám z toho serveru (kořen repa, uživatel, který nasazuje). Výchozí text níž
#: platí jen pro dohled spuštěný bez `redeploy.sh` (vývoj, testy).
DEFAULT_SERVER_PROJECT_DIR = "/opt/glucobite"
DEFAULT_SERVER_OPS_USER = "$USER"
#: ⭐ VV-D2/D3 (29. 10. 2026): veřejné jméno serveru (TLS certifikát, návod
#: s `curl`). ⛔ Bez výchozí hodnoty — prázdné ⇒ dohled řekne „nenastaveno".
ZASTUPNA_ADRESA_SERVERU = "<adresa-serveru>"


def verejny_host_serveru() -> str:
    """⭐ VV-D2/D3: ``DASHBOARD_PUBLIC_SERVER_HOST`` (např. ``server.example.org``),
    bez schématu a lomítek; prázdné = nenastaveno (``""``)."""
    raw = (os.getenv("DASHBOARD_PUBLIC_SERVER_HOST") or "").strip()
    for prefix in ("https://", "http://"):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix):]
    return raw.strip("/")


def _env_text(name: str, default: str) -> str:
    """Env proměnná, ⭐ prázdná / jen mezery = nenastaveno ⇒ výchozí hodnota."""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _env_tuple(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Seznam oddělený čárkami. ⛔ Prázdný výsledek ⇒ výchozí hodnota
    (prázdná allowlist hostů by dohled zavřela úplně — ⛔ ne potichu)."""
    value = os.getenv(name)
    if value is None:
        return default
    items = tuple(part.strip() for part in value.split(",") if part.strip())
    return items or default


def _env_secret_dir() -> Path:
    return Path(_env_text("DASHBOARD_SECRET_DIR", DEFAULT_SECRET_DIR))


SECRET_DIR = _env_secret_dir()


class SecretUnavailable(Exception):
    pass


#: ⛔ URL druhé cesty i dead-man pingu jsou SECRETY (nesou token/topic/UUID),
#: ne konfigurace — proto sem, a ne do env v compose souboru.
_SECRET_NAMES = {
    "service-key",
    "admin-username",
    "admin-password",
    "ha-webhook-url",
    # 2026-08-31: nezávislá cesta ven. Home Assistant běží na TOMTÉŽ stroji
    # jako backend i dohled — když stroj umře, zmizí zdroj poplachu i cesta
    # současně. Tyhle dvě míří MIMO stroj.
    "alert-webhook-secondary-url",   # druhý příjemce (ntfy / Pushover / bot)
    "alert-deadman-ping-url",        # externí hlídka: mlčení = poplach
}


def read_runtime_secret(name: str) -> str:
    if name not in _SECRET_NAMES:
        raise SecretUnavailable("secret_not_allowlisted")
    path = SECRET_DIR / name
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        raise SecretUnavailable("secret_unavailable") from None
    if not value:
        raise SecretUnavailable("secret_unavailable")
    return value


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def _env_interval() -> int:
    try:
        return max(30, int(os.getenv("ALERTING_INTERVAL_SECONDS", "300")))
    except ValueError:
        return 300


def _env_reminder_hours() -> float:
    value = os.getenv("ALERTING_REMINDER_HOURS")
    if value is None:
        return 3.0
    if not value.strip():
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        return 3.0


#: F9: známé hodnoty `DASHBOARD_IP_ALLOWLIST` → text v patičce.
IP_ALLOWLIST_LABELS = {
    "lan_vpn": "aktivní · LAN + VPN",
}


@dataclass(frozen=True)
class DashboardSettings:
    # 🧩 U14 / F8: env `DASHBOARD_BACKEND_ORIGIN` (výchozí = dnešní hodnota).
    backend_origin: str = field(
        default_factory=lambda: _env_text("DASHBOARD_BACKEND_ORIGIN", DEFAULT_BACKEND_ORIGIN)
    )
    session_cookie: str = "glucobite_admin_session"
    login_csrf_cookie: str = "glucobite_login_csrf"
    login_csrf_seconds: int = 10 * 60
    session_idle_seconds: int = 15 * 60
    session_absolute_seconds: int = 8 * 60 * 60
    admin_revalidate_seconds: int = 5 * 60
    # AUD8-016: backendovy access JWT plati 60 min (backend/config.py
    # access_token_expire_minutes), ale dashboard session az 8 h. Bez obnovy
    # token po hodine tise vyprsel, 401 se prepsal na "unknown" a dohled
    # vypadal prihlaseny, ale ukazoval "neznama data". Tady je prah, po kterem
    # se access token PROAKTIVNE vymeni pres refresh cookie. MUSI byt mensi nez
    # access_token_expire_minutes, jinak se to zase rozejde.
    access_refresh_after_seconds: int = 45 * 60
    # AUD8-036: overview dela az 7 fetchu; blokujici urllib se posila do
    # threadpoolu a bezi paralelne s TIMHLE stropem (bounded gather), aby
    # pomaly backend neotevrel neomezeny pocet spojeni.
    fetch_concurrency: int = 4
    api_timeout_seconds: float = 4.0
    stale_after_seconds: int = 15 * 60
    # 🧩 U14 / F8: env `DASHBOARD_ALLOWED_HOSTS` / `DASHBOARD_ALLOWED_ORIGINS`
    # (čárkami oddělené; prázdné ⇒ výchozí = dnešní produkční hodnoty).
    allowed_hosts: tuple[str, ...] = field(
        default_factory=lambda: _env_tuple("DASHBOARD_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)
    )
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: _env_tuple("DASHBOARD_ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS)
    )
    # 2026-08: default ZAPNUTO. Dřív bylo vypnuto, takže dohled alerty uměl,
    # ale nikdy je neposlal — a majitel se o poruše nedozvěděl. Zapnutí je
    # bezpečné: bez secretu `ha-webhook-url` se watcher vůbec nepostaví
    # (_build_alert_watcher → None + varování do logu), takže „zapnuto bez
    # nakonfigurovaného HA" nic nerozbije ani nikam neposílá. Vypnout jde
    # kdykoli přes ALERTING_ENABLED=false.
    alerting_enabled: bool = field(
        default_factory=lambda: _env_bool("ALERTING_ENABLED", True)
    )
    alerting_interval_seconds: int = field(default_factory=_env_interval)
    alerting_reminder_hours: float = field(default_factory=_env_reminder_hours)
    # 🧩 U14 / F8: env `DASHBOARD_PUBLIC_URL` (odkaz v poplachu; výchozí = dnešní).
    public_dashboard_url: str = field(
        default_factory=lambda: _env_text("DASHBOARD_PUBLIC_URL", DEFAULT_PUBLIC_DASHBOARD_URL)
    )
    # 🧩 U14 / F9 (18. 10. 2026): tvrzení platná JEN pro produkci majitele.
    # ⛔ Výchozí = NENASTAVENO ⇒ čerstvý self-host je ⛔ netvrdí (❔ „nenastaveno").
    # ⭐ Produkce je zapíná v `deploy/redeploy.sh` (`--env`) ⇒ majitel vidí
    # tentýž text jako dřív.
    #: Rozhodnutí o soukromí pro víc pacientů potvrzené majitelem (údaje
    #: `review_confirmed_*` posílá backend). Bez tohohle dohled potvrzení
    #: ⛔ nevydává za platné, jen řekne „nenastaveno".
    privacy_review_confirmed: bool = field(
        default_factory=lambda: _env_bool("DASHBOARD_PRIVACY_REVIEW_CONFIRMED", False)
    )
    #: Co hlídá IP allowlist PŘED dohledem (nginx). Dohled to sám ⛔ nezjistí ⇒
    #: jen z konfigurace. Známá hodnota `lan_vpn` = „aktivní · LAN + VPN";
    #: jiný neprázdný text se ukáže tak, jak je; prázdné = „nenastaveno".
    ip_allowlist: str = field(
        default_factory=lambda: _env_text("DASHBOARD_IP_ALLOWLIST", "")
    )
    #: 🔒 RUN9d (10. 11. 2026): karta „Kopie záloh na NAS“ na `/system` popisuje
    #: jen instalaci majitele (NAS, cron, interní příručka) ⇒ ⛔ výchozí vypnuto
    #: (veřejná instalace vidí obecnou kartu „Denní záloha“). Produkce ji
    #: zapíná v `deploy/redeploy.sh`. ⛔ Mění jen zobrazení, ne čtení potvrzenek
    #: ani poplachy.
    nas_copy_card: bool = field(
        default_factory=lambda: _env_bool("DASHBOARD_NAS_COPY_CARD", False)
    )
    #: ⭐ VV-D2/D3 (29. 10. 2026): veřejné jméno serveru (certifikát, návod
    #: s `curl` na stránce Studie). Prázdné = „nenastaveno".
    public_server_host: str = field(default_factory=verejny_host_serveru)
    #: ⭐ F0 D (majitel 3. 11. 2026): cesta projektu na serveru a provozní
    #: uživatel v návodech stránky Systém (výchozí = neutrální `/opt/glucobite` /
    #: `$USER`; na serveru je dosadí `redeploy.sh` — DD-17).
    server_project_dir: str = field(
        default_factory=lambda: _env_text("DASHBOARD_SERVER_PROJECT_DIR",
                                          DEFAULT_SERVER_PROJECT_DIR).rstrip("/")
        or DEFAULT_SERVER_PROJECT_DIR
    )
    server_ops_user: str = field(
        default_factory=lambda: _env_text("DASHBOARD_SERVER_OPS_USER", DEFAULT_SERVER_OPS_USER)
    )

    def provoz_context(self) -> dict:
        """F9: tvrzení o provozu pro šablony (patička, potvrzení soukromí)."""
        raw = (self.ip_allowlist or "").strip()
        if not raw:
            allowlist = None
        else:
            allowlist = IP_ALLOWLIST_LABELS.get(raw.lower(), raw)
        return {
            "ip_allowlist_label": allowlist,
            "privacy_review_confirmed": bool(self.privacy_review_confirmed),
        }

    def server_ops_context(self) -> dict:
        """F0 D (majitel 3. 11. 2026): cesta projektu a provozní uživatel pro
        návody na stránce Systém (výchozí = neutrální text, viz výš)."""
        return {
            "project_dir": self.server_project_dir,
            "data_dir": f"{self.server_project_dir}/data",
            "ops_user": self.server_ops_user,
        }
    study_recruitment_target: int = 15
    # ── Status soubory záloh (2026-09-02) ───────────────────────────────────
    # ⭐ Cesty UVNITŘ kontejneru dohledu. Na hostu leží obojí v
    # `${GB_HOME}/data/` a `deploy/redeploy.sh` je sem mountuje
    # read-only — ⛔ podmíněně, jen když na hostu existují (chybějící soubor
    # nesmí shodit deploy dohledu kvůli informaci o zálohách).
    #
    # ⛔ ZÁMĚRNĚ to NEJSOU secrety (nejsou v `_SECRET_NAMES`): není v nich
    # token ani URL, jen velikosti a časy. Kdyby tu byly, `read_runtime_secret`
    # by je hledal v adresáři se secrety a statická kontrola mountů
    # (`test_redeploy_mounts_all_secrets_2026_09_01.py`) by je porovnávala
    # jinou cestou, než jakou se doopravdy mountují.
    #
    # ⚠️ Když soubor na téhle cestě není, dohled o zálohách NEVÍ — a musí to
    # tak i ukázat (❔), ⛔ ne mlčet a ⛔ ne to vydávat za pořádek.
    backup_status_path: str = "/data/backup_status.json"
    nas_copy_status_path: str = "/data/nas_copy_status.json"
    # ⭐ 2026-09-02: třetí zdroj — ZÁLOHA CELÉHO SERVERU
    # (`scripts/server/backup-server.sh`, cron 4:45). Ta se do 2. 9. 2026
    # nehlídala vůbec: skript padal každou noc na `tar` a jeho jediný hlásič
    # (e-mail) byl rozbitý taky. ⛔ Nový soubor MUSÍ přibýt i v `redeploy.sh`
    # (mountuje se podmíněně, read-only) — jinak vznikne přesně ta past, co
    # `alert-deadman-ping-url`: na hostu je, dohled ho nevidí, a vypadá to
    # stejně jako „nikdy neproběhlo".
    server_backup_status_path: str = "/data/server_backup_status.json"
    #: 🔴 2026-09-21 — DENÍKY SELHÁNÍ (`*_failures.json`).
    #: ⭐ Potvrzenka výš dokládá ÚSPĚCH. Tyhle dva soubory dokládají NEÚSPĚCH —
    #: a to je jiná informace, ⛔ ne její opak. Bez nich dohled u pěti dní
    #: padajících záloh hlásil ❔ „NEVÍME", přestože skripty to samy věděly.
    #: ⚠️ ⛔ ZÁMĚRNĚ oddělené soubory: kdyby do potvrzenky směl psát i
    #: neúspěšný běh, porucha by se tvářila jako čerstvá záloha.
    #: 📌 Musí přibýt i v `redeploy.sh` (mount read-only) — jinak vznikne táž
    #: past jako u `server_backup_status_path`: na hostu je, dohled ho nevidí.
    nas_copy_failures_path: str = "/data/nas_copy_failures.json"
    server_backup_failures_path: str = "/data/server_backup_failures.json"
    #: 🔬 2026-09-23 — NOČNÍ BĚH CELÉ BACKENDOVÉ SADY (cron 3:30,
    #: `scripts/nightly-full-gate.sh` → `docker/run-full-gate.sh`).
    #: Potvrzenku psal skript od 22. 9. a ⛔ nikdo ji nečetl — sada byla
    #: 19.–21. 9. červená a nikdo to nevěděl. ⭐ Karta na `/system`, tři stavy
    #: (✅ / 🔴 / ❔ nevíme), práh 26 h (`policy.TEST_GATE_STALE_AFTER_HOURS`).
    #: ⚠️ Deník selhání píše jen noční obal, když se brána k výsledku ⛔ vůbec
    #: nedostala (docker neběží, sběr spadl). Červená SADA je v potvrzence.
    #: 📌 Obojí musí přibýt i v `redeploy.sh` (mount read-only) — jinak vznikne
    #: táž past jako u `server_backup_status_path`: na hostu je, dohled ho nevidí.
    test_gate_status_path: str = "/data/test_gate_status.json"
    test_gate_failures_path: str = "/data/test_gate_failures.json"
    #: 🔐 Potvrzenka o platnosti TLS certifikátu (`scripts/check-cert-expiry.sh`,
    #: cron 5:35). ⭐ Měří se ZVENKU (`openssl s_client`), tedy přesně tak, jak
    #: se ptá Garmin — ⛔ ne čtením souboru z disku, který by lhal ve chvíli,
    #: kdy nginx drží v paměti starý certifikát.
    cert_status_path: str = "/data/cert_status.json"
    #: 🧹 Potvrzenka o ÚKLIDU dat (`scripts/cleanup.sh`, cron **neděle 4:00**).
    #: ⭐ Soubor se psal od 26. 8. 2026 — a do 17. 9. ho ⛔ NIKDO NEČETL.
    #: Vypadalo to jako hotová funkce: zapisovatel byl, práh nebyl, karta nebyl,
    #: poplach nebyl. ⭐ PRAVIDLO: *potvrzenka bez čtenáře není potvrzenka.*
    #: ⚠️ Kadence je TÝDENNÍ ⇒ práh je 180 h, ⛔ ne 36–52 h jako u záloh
    #: (`policy.CLEANUP_STALE_AFTER_HOURS`).
    #: ⛔ Nový soubor MUSÍ přibýt i v `redeploy.sh` (podmíněný read-only mount)
    #: a v seznamu `STATUSY=` v `scripts/deploy-backend.ps1` — jinak vznikne
    #: past „na hostu je, dohled ho nevidí, a vypadá to jako nikdy neproběhlo".
    cleanup_status_path: str = "/data/cleanup_status.json"
    #: 🧹 2026-09-26 (V5-Z3) — DENÍK SELHÁNÍ ÚKLIDU. `scripts/cleanup.sh` ho od
    #: V5-A píše při selhání (potvrzenku pak ⛔ nezapíše). ⭐ Bez něj dohled
    #: nad spadlým úklidem říkal jen ❔ „NEVÍME". 📌 Mount v `redeploy.sh`
    #: (smyčka deníků — umí soubor založit).
    cleanup_failures_path: str = "/data/cleanup_failures.json"
    # ⚠️ ⛔ ČTVRTÝ zdroj `nas_pull_status.json` tu byl od 3. 9. do 4. 9. 2026
    # (dohled 1.9.0 → 1.9.2) a je ODSTRANĚNÝ: varianta „NAS si zálohy sám
    # odveze přes SSH" byla 3. 9. zamítnuta a ⛔ nikdy neběžela, takže ten
    # soubor ⛔ nikdy nevznikl. ⭐ Nechávat cestu na něco, co se nemůže stát,
    # znamená trvalé „❔ nevíme" na `/system` a varování při každém deployi —
    # a to člověka jenom naučí varování přehlížet.
    # 📌 `docs/prirucka/54-ARCHITEKTURA-ZALOH.md` (náhrada = trezor na NASu).


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
