"""
Simple sliding-window in-memory rate limiter.

Per-IP, per-endpoint. Automatically disabled in test environment to avoid
flaky tests.

D-06 (AUDIT-CODEX-3 2026-07) — MEZE TOHOTO LIMITERU (číst před škálováním!):

  * ⭐ ZMĚŘENO 23. 9. 2026 — a to měření tohle rozhodnutí ZRUŠILO, ne zlepšilo:
    `docker/Dockerfile` spouští `uvicorn … --workers 1`, `docker-compose.yml`
    má službu `glucobite` s `container_name` (⇒ nejde škálovat na repliky)
    a v repu není ani `gunicorn`, ani `WEB_CONCURRENCY`, ani druhé
    `uvicorn.run`. ⇒ JEDEN worker, JEDNA instance ⇒ níž popsaná mez je dnes
    NEŠKODNÁ a sdílený store (Redis / DB) by řešil poruchu, která nemůže
    nastat — za cenu další součástky, která umí tiše umřít.
    ⛔ Proto se tu záměrně NIC nepřepsalo. Kotva, která se ozve, až workerů
    přibude: `tests/test_rate_limit_jeden_worker_2026_09_23.py`.

  * IN-MEMORY, SINGLE-PROCESS. Stav (_buckets) žije v paměti JEDNOHO procesu.
    Limity platí přesně jen pro `uvicorn --workers 1` a jedinou instanci
    backendu (= aktuální nasazení, viz docker-compose). Při N workerech nebo
    více instancích má každý proces vlastní _buckets → efektivní limit je až
    N× volnější a útočník ho může round-robinem přes procesy dál ředit.
    Restart procesu čítače vynuluje. Redis tu záměrně NENÍ (žádná další infra
    pro 1 instanci) — viz doporučení níže, až bude potřeba škálovat.

  * CO UDĚLAT PŘI ŠKÁLOVÁNÍ (workers > 1 nebo druhá instance):

    1) DOPORUČENO (bez nové infry): nginx `limit_req` — vynucuje limit
       v reverse proxy PŘED backendem, funguje pro libovolný počet workerů
       i instancí za jedním nginxem. Do nginx.conf (http blok):

           limit_req_zone $binary_remote_addr zone=rl_login:10m   rate=5r/m;
           limit_req_zone $binary_remote_addr zone=rl_refresh:10m rate=30r/m;
           limit_req_zone $binary_remote_addr zone=rl_pwreset:10m rate=3r/m;

       a v `server` bloku před obecným `location /api/`:

           location = /api/v1/auth/login {
               limit_req zone=rl_login burst=5 nodelay;
               # ... stejné proxy_pass/hlavičky jako location /api/ ...
           }

       Tenhle modul pak může zůstat jako druhá (volnější) pojistka za proxy.

    2) ALTERNATIVA (nová infra): sdílený stav v Redis — hotová knihovna
       (fastapi-limiter, slowapi s Redis storage), nebo ručně INCR + EXPIRE
       na klíč f"rl:{endpoint}:{ip}:{epocha_minuty}" (fixed window; pro
       sliding window Lua skript / sorted set). Vyžaduje provozovat Redis;
       pro současné nasazení zbytečné.

  * HARDENING (tady v kódu, D-06): _buckets má strop (_MAX_BUCKETS) a klíče
    bez nedávného provozu se periodicky uklízí (_purge_stale) — dřív dict
    rostl donekonečna (1 záznam na IP×endpoint navždy; flood z mnoha IP =
    neomezený růst paměti). Při plném stropu se požadavky s NOVÝM klíčem
    odmítají 429 (fail-closed): vyčerpaný strop znamená probíhající flood
    a fail-open by rate limiting vypnul přesně ve chvíli útoku. Aktivní
    (existující) klíče fungují dál, legitimní provoz z už viděných IP
    tedy strop nezasáhne.
"""
import os
import hashlib
import threading
import time

from fastapi import HTTPException, Request, status

from utils.logging import get_logger
from utils.i18n import resolve_locale, translator

logger = get_logger(__name__)

# Disabled in test environment — prevents interference with test isolation
_ENABLED = os.getenv("ENVIRONMENT", "production") not in ("test",)

# bucket: key → list of request timestamps (float, epoch seconds)
_buckets: dict[str, list[float]] = {}

# D-06 hardening: strop velikosti + periodický úklid (memory-growth ochrana).
_MAX_BUCKETS = 10_000          # max počet klíčů (IP×endpoint) držených v paměti
_PURGE_INTERVAL_SECONDS = 300  # plošný úklid nejvýš jednou za 5 minut
_last_purge = 0.0
# R8-B2 (KONTROLA-RUN8, 6. 11. 2026): okno KE KLÍČI. Klíč je „stale" teprve,
# když je jeho poslední timestamp starší než JEHO okno (kdyby se uklízelo podle
# kratšího okna, purge by resetoval čítače endpointů s delším oknem). Dřív
# globální maximum: jediný endpoint s oknem 3 600 s držel VŠECHNY klíče 4×
# déle (900 → 3 600 s) a strop _MAX_BUCKETS se při záplavě plnil dřív.
_okno_klice: dict[str, float] = {}
_VYCHOZI_OKNO = 60.0
# FastAPI spouští sync dependencies v threadpoolu → _buckets sdílí víc vláken.
_lock = threading.Lock()


def _purge_stale(now: float) -> None:
    """Smaž klíče bez requestu za posledních N sekund, N = okno TOHO klíče (R8-B2).

    Volat výhradně POD _lock (mutuje _buckets, _okno_klice a _last_purge)."""
    global _last_purge
    _last_purge = now
    stale = [
        key
        for key, ts_list in _buckets.items()
        if not ts_list or now - ts_list[-1] >= _okno_klice.get(key, _VYCHOZI_OKNO)
    ]
    for key in stale:
        _buckets.pop(key, None)
        _okno_klice.pop(key, None)


def _check(key: str, max_requests: int, window_seconds: int = 60) -> None:
    """Sliding-window check. Raises HTTP 429 when limit is exceeded."""
    if not _ENABLED:
        return
    now = time.time()
    with _lock:
        # Periodický úklid klíčů bez nedávného provozu (D-06).
        if now - _last_purge >= _PURGE_INTERVAL_SECONDS:
            _purge_stale(now)

        bucket = _buckets.get(key)
        if bucket is None:
            # Nový klíč → vynucení stropu. Nejdřív zkus uvolnit místo úklidem
            # (max ~1× za sekundu, ať flood nevyvolá O(n) scan na každý
            # request); když je dict pořád plný, fail-closed 429 (viz
            # docstring modulu — plný strop = probíhající flood).
            if len(_buckets) >= _MAX_BUCKETS:
                if now - _last_purge >= 1.0:
                    _purge_stale(now)
                    if len(_buckets) >= _MAX_BUCKETS:
                        logger.warning(
                            "rate_limit.bucket_cap_reached",
                            buckets=len(_buckets),
                            max_buckets=_MAX_BUCKETS,
                        )
                if len(_buckets) >= _MAX_BUCKETS:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Too many requests — try again later",
                    )
            bucket = []
        # Evict timestamps outside the window
        bucket = [t for t in bucket if now - t < window_seconds]
        if len(bucket) >= max_requests:
            # Ulož zúžený bucket (ať eviction není zbytečně opakovaná) a odmítni.
            _uloz(key, bucket, window_seconds)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests — try again later",
            )
        bucket.append(now)
        _uloz(key, bucket, window_seconds)


def _uloz(key: str, bucket: list[float], window_seconds: int) -> None:
    """R8-B2: bucket + okno klíče spolu (okno jen u uloženého bucketu ⇒ záplava
    odmítnutých nových klíčů nic nehromadí). Volat POD _lock."""
    _buckets[key] = bucket
    if window_seconds > _okno_klice.get(key, 0.0):
        _okno_klice[key] = float(window_seconds)


def _client_ip(request: Request) -> str:
    """AUDIT-FIX 2026-07 (B1): rate-limit klic MUSI byt duveryhodna IP.

    Drive se bral prvni prvek X-Forwarded-For. Nginx ale v `location /api/`
    posilal `X-Forwarded-For $proxy_add_x_forwarded_for`, coz ZACHOVA klientem
    poslanou XFF a jen za ni prida realnou IP -> utocnik mohl pri kazdem pokusu
    poslat jinou XFF a dostat jiny bucket => brute-force ochrana loginu/refresh/
    password-resetu se dala obejit.

    Nove cteme `X-Real-IP`, kterou nastavuje VYHRADNE nas nginx na `$remote_addr`
    (klientskou hodnotu proxy_set_header prepise, nelze ji podvrhnout). Nginx
    zaroven prepisuje i X-Forwarded-For na $remote_addr (viz nginx.conf), takze
    klientska hodnota se k appce vubec nedostane. Primy pristup na backend neni
    mozny po zavreni portu 8765 (viz docker-compose) — chodi se jen pres nginx.
    """
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def login_rate_limit(request: Request) -> None:
    """Max 5 login attempts per minute per IP (security checklist §33)."""
    ip = _client_ip(request)
    _check(f"login:{ip}", max_requests=5, window_seconds=60)


def register_rate_limit(request: Request) -> None:
    """K1 severka: max 5 registrací za minutu na IP (anti-abuse; endpoint bez auth)."""
    ip = _client_ip(request)
    _check(f"register:{ip}", max_requests=5, window_seconds=60)


# AUDIT-FIX 2026-06 v2: rate limit rozsiren i na dalsi neautentizovane /
# citlive endpointy (drive jen login). Limity volene tak, aby nerusily
# bezny provoz jednoho uzivatele, ale zastavily brute-force / e-mail bombing.

def refresh_rate_limit(request: Request) -> None:
    """Max 30 token refreshes per minute per IP (brute-force ochrana)."""
    ip = _client_ip(request)
    _check(f"refresh:{ip}", max_requests=30, window_seconds=60)


def password_reset_request_rate_limit(request: Request) -> None:
    """Max 3 reset requests per minute per IP (e-mail bombing bez auth)."""
    ip = _client_ip(request)
    _check(f"pwreset_req:{ip}", max_requests=3, window_seconds=60)


#: ⭐ K6-7 (RUN8 A16, 5. 11. 2026): R3-9 „poslat znovu ověřovací e-mail“ —
#: kromě IP (``password_reset_request_rate_limit``) i na ÚČET a na E-MAIL.
#: Střídání IP (mobilní síť, VPN) jinak dovolilo neomezeně e-mailů jednomu
#: člověku (bombing schránky, SMTP kvóta serveru). 3 odeslání / hodinu stačí
#: i na překlep ve filtru pošty.
OVERENI_ZNOVU_MAX_ZA_HODINU = 3


def klice_limitu_overeni(user_id: int, email: str) -> tuple[str, str]:
    """Klíče limiteru pro účet a e-mail. ⛔ E-mail jen jako otisk (klíče žijí
    v paměti a mohou se objevit v diagnostice); velikost písmen nerozhoduje."""
    import hashlib

    otisk = hashlib.sha256((email or "").strip().lower().encode("utf-8")).hexdigest()[:16]
    return (f"verify_resend_user:{int(user_id)}", f"verify_resend_email:{otisk}")


def verification_resend_account_limit(user_id: int, email: str) -> None:
    """K6-7: max 3 ověřovací e-maily za hodinu na účet i na e-mail (429)."""
    for klic in klice_limitu_overeni(user_id, email):
        _check(klic, max_requests=OVERENI_ZNOVU_MAX_ZA_HODINU, window_seconds=3600)


def password_reset_rate_limit(request: Request) -> None:
    """Max 5 reset-password attempts per minute per IP (token brute-force)."""
    ip = _client_ip(request)
    _check(f"pwreset:{ip}", max_requests=5, window_seconds=60)


def account_delete_rate_limit(request: Request) -> None:
    """AUD8-025: max 5 pokusů o smazání účtu za minutu na IP.

    Endpoint nově ověřuje heslo (step-up), takže by se bez limitu dal zneužít
    k hádání hesla s platným ukradeným tokenem. Legitimní uživatel ho použije
    jednou za život, takže limit nikoho neomezí.
    """
    ip = _client_ip(request)
    _check(f"account_delete:{ip}", max_requests=5, window_seconds=60)


def garmin_pair_rate_limit(request: Request) -> None:
    """⛔ BEZ TOHOHLE LIMITU JE PÁROVACÍ KÓD K NIČEMU.

    ``POST /garmin-ciq/pair`` běží BEZ autentizace — jediné, co ho drží, je
    znalost osmiznakového kódu (31⁸ ≈ 8,5·10¹¹ kombinací). Bez omezení pokusů
    se takový prostor dá projít hrubou silou; s tímhle limitem by útok z jedné
    IP trval řádově statisíce let.

    5 pokusů / 15 minut na IP: legitimní uživatel páruje jednou a i s pár
    překlepy se do pěti pokusů vejde.

    ⚠️ Omezení stejná jako u zbytku modulu: in-memory, single-process (viz
    docstring nahoře). Pro tenhle endpoint je to přijatelné — nasazení jede
    jeden worker za nginxem. Při škálování musí přibýt `limit_req` v nginxu,
    jinak se limit ředí počtem procesů.
    """
    ip = _client_ip(request)
    _check(f"garmin_pair:{ip}", max_requests=5, window_seconds=900)


def garmin_pair_code_rate_limit(request: Request) -> None:
    """Max 10 vydaných párovacích kódů za minutu na IP.

    Endpoint je za uživatelským JWT, takže tohle není brute-force ochrana —
    jen strop proti zacyklené appce (každé vydání ruší předchozí kód, takže
    smyčka by uživateli párování rozbíjela pod rukama).
    """
    ip = _client_ip(request)
    _check(f"garmin_pair_code:{ip}", max_requests=10, window_seconds=60)


# ── OTOČENÉ PÁROVÁNÍ (hodinky → appka), migrace 0077 ────────────────────────
# Čtyři endpointy, tři různé profily provozu. Kdyby sdílely jeden kbelík,
# doptávání hodinek (desítky požadavků) by vyčerpalo limit, který má chránit
# hádání kódu (jednotky požadavků) — a naopak.
#
# ⭐ 2026-08-27 (druhá vlna): ``/pair-claim`` se rozpadl na ``/pair-lookup``
# (jen přečte model hodinek) a ``/pair-confirm`` (teprve sváže s účtem).
# Tím vzniklo DRUHÉ místo, kde jde kód hádat — a to dokonce **bez vedlejšího
# účinku**, takže útočník může zkoušet „zadarmo". Rozvržení kbelíků to musí
# ustát:
#
#   * per-IP kbelíky jsou ODDĚLENÉ, ale lookup má **stejně přísný** limit jako
#     confirm (5 / 15 min) — rozdělením na dva kroky se hádání nesmí zlevnit,
#   * per-UŽIVATEL kbelík je **SDÍLENÝ** (:func:`garmin_pair_user_limit`).
#     Tohle je ta podstatná věc: obě volání vyžadují uživatelský JWT, takže
#     celkový rozpočet pokusů NA ÚČET zůstal 10 / 15 min — přesně jako když
#     byl endpoint jeden. Legitimní párování spotřebuje 2 (lookup + confirm),
#     takže se do okna pořád vejde pět celých párování.

def garmin_pair_init_rate_limit(request: Request) -> None:
    """``POST /garmin-ciq/pair-init`` — max 6 vydaných kódů / 10 min na IP.

    ⛔ Endpoint běží **bez autentizace** a každé volání ZAKLÁDÁ ŘÁDEK v DB.
    Bez limitu si může kdokoli nechat generovat kódy donekonečna a zaplnit
    ``garmin_pair_codes``. Tohle není brute-force ochrana (nic se tu nehádá),
    ale ochrana proti zaplavení tabulky.

    Šest za deset minut je pohodlně nad reálnou potřebou: uživatel páruje
    jednou a i s pár opakovanými pokusy („nestihl jsem to opsat") se do toho
    vejde. Zacyklený widget se naopak zastaví dřív, než něco nafoukne.
    """
    ip = _client_ip(request)
    _check(f"garmin_pair_init:{ip}", max_requests=6, window_seconds=600)


def garmin_pair_lookup_rate_limit(request: Request) -> None:
    """``POST /garmin-ciq/pair-lookup`` — max 5 pokusů / 15 min na IP.

    ⛔ **STEJNĚ PŘÍSNÝ JAKO :func:`garmin_pair_confirm_rate_limit`, A TO
    ZÁMĚRNĚ.** Lookup je nový endpoint, na kterém jde kód hádat úplně stejně
    jako na confirmu — jen s tím rozdílem, že **nemá vedlejší efekt** (nic
    neváže, nic nemaže), takže útočníka nic nestojí zkusit to znovu. To z něj
    dělá pohodlnější orákulum než confirm, ne méně pohodlné.

    ⛔ Tenhle limit se proto NIKDY nesmí uvolnit „vždyť to jen čte". Kdyby tu
    bylo třeba 90 / 5 min jako u ``/pair-poll``, rozdělení claimu na dva kroky
    by hádání kódu zlevnilo o dva řády — a bezpečnostní oprava by byla čistý
    ústup.

    Legitimní uživatel opisuje kód z displeje hodinek — pětka pokryje i pár
    překlepů (překlep spotřebuje jen lookup, k confirmu se vůbec nedostane).
    """
    ip = _client_ip(request)
    _check(f"garmin_pair_lookup:{ip}", max_requests=5, window_seconds=900)


def garmin_pair_confirm_rate_limit(request: Request) -> None:
    """``POST /garmin-ciq/pair-confirm`` — max 5 pokusů / 15 min na IP.

    ⛔ **TOHLE JE MÍSTO, KDE SE KÓD MĚNÍ NA PŘÍSTUP K DATŮM**, a limit je
    proto kritický — přesně jako u ``/pair`` (viz
    :func:`garmin_pair_rate_limit`). Prostor je 31⁸ ≈ 8,5·10¹¹; s pěti pokusy
    za čtvrt hodiny by průchod z jedné IP trval řádově statisíce let.

    ⚠️ Vlastní kbelík (ne sdílený s ``/pair`` ani s ``/pair-lookup``): jinak by
    hodinky testující starou cestu odčerpaly rozpočet nové a naopak, a hlavně
    by legitimní dvoukrokový průběh (lookup + confirm) ujídal sám sobě.

    ⚠️ MEZERA, KTEROU TOHLE NEZAVŘE: limit je **per IP**. Útočník s účtem
    a mnoha IP adresami ho ředí. Doplňkovou brzdu per uživatel dělá
    :func:`garmin_pair_user_limit`, kterou volá sám endpoint (potřebuje
    k tomu ověřeného uživatele, takže se nedá zapsat jako dependency).
    """
    ip = _client_ip(request)
    _check(f"garmin_pair_confirm:{ip}", max_requests=5, window_seconds=900)


def garmin_pair_user_limit(user_id: int) -> None:
    """Druhá brzda párování: max 10 pokusů / 15 min na UŽIVATELE.

    ⭐ **SDÍLENÝ kbelík pro ``/pair-lookup`` I ``/pair-confirm``.** To je jádro
    toho, proč rozdělení claimu na dva kroky NEZVĚTŠILO prostor pro hádání:
    obě volání vyžadují uživatelský JWT, takže na jeden účet připadá pořád
    deset pokusů za čtvrt hodiny — stejně jako když byl endpoint jeden.
    Legitimní párování spotřebuje dva (lookup + confirm), takže se do okna
    vejde pět celých párování; hádání naopak ujídá z téhož rozpočtu.

    Per-IP limit se dá ředit rotací IP adres (proxy, mobilní síť). Kbelík na
    ``user_id`` platí bez ohledu na to, odkud se útočník připojuje — a účet
    si musí opatřit, což samo o sobě prostor zužuje.

    Deset je volnější než per-IP pětka schválně: tenhle limit má chytit
    systematické hádání, ne trestat uživatele, který se pral s překlepy
    z jedné IP (toho zastaví ta pětka dřív).

    ⚠️ Nezapisuje se jako FastAPI dependency — ta by běžela PŘED ověřením
    tokenu a ``user_id`` by neměla k dispozici. Volá se z těla endpointu.
    """
    _check(f"garmin_pair_user:{user_id}", max_requests=10, window_seconds=900)


def garmin_pair_poll_rate_limit(request: Request) -> None:
    """``POST /garmin-ciq/pair-poll`` — max 90 dotazů / 5 min na IP.

    ⚠️ Tenhle limit je ZÁMĚRNĚ VOLNÝ a je to v pořádku. Hodinky se doptávají
    v cyklu, dokud uživatel kód nepotvrdí — při doporučené kadenci 5 s a TTL
    5 minut je to ~60 dotazů na jedno párování. Kdyby tu byla pětka jako
    u ``/pair-confirm``, párování by se rozbilo hned po prvních vteřinách.

    Proč je volnost bezpečná: přes ``/pair-poll`` se kód prakticky hádat nedá.
    Aby útočník dostal token, musí trefit ZÁROVEŇ kód **a** ``device_id``
    zařízení, které si o něj požádalo (náhodné ID instalace, ~64 znaků),
    a to celé v pětiminutovém okně mezi potvrzením a vyzvednutím. I tak platí
    strop: 90 / 5 min ≈ 26 tisíc pokusů denně proti prostoru 8,5·10¹¹ jen pro
    samotný kód → řádově 90 tisíc let na jednu IP.
    """
    ip = _client_ip(request)
    _check(f"garmin_pair_poll:{ip}", max_requests=90, window_seconds=300)


def garmin_unpair_rate_limit(request: Request) -> None:
    """``POST /garmin-ciq/unpair`` — max 10 odvolání / 15 min na IP.

    Endpoint běží na DEVICE TOKENU, takže se tu nedá nic hádat: kdo token má,
    už přístup má, a jediné, co s ním svede, je zrušit ho **sám sobě**. Limit
    proto není brute-force ochrana, ale strop proti zacyklenému widgetu
    a proti tomu, aby se z endpointu dal dělat zápisový flood do DB.

    ⚠️ Nesmí být přísnější: odpárování a nové spárování hned po sobě je
    legitimní scénář (uživatel řeší problém tím, že to „dá znovu") a 429 by
    z něj udělalo hodinky, které se tváří spárované a nejsou.
    """
    ip = _client_ip(request)
    _check(f"garmin_unpair:{ip}", max_requests=10, window_seconds=900)


def crash_report_rate_limit(request: Request) -> None:
    """Max 5 crash reports per minute per IP (endpoint je bez auth)."""
    ip = _client_ip(request)
    _check(f"crash:{ip}", max_requests=5, window_seconds=60)


def app_errors_rate_limit(request: Request) -> None:
    """Diagnostická telemetrie: max 12 dávek za minutu na IP (0065).

    Jedna dávka veze až 200 chyb, takže tohle je strop ~2400 chyb/min — dost
    i na naval z offline fronty po výpadku sítě, ale zacyklený klient (retry
    smyčka hlásící vlastní selhání) nemůže zaplavit DB. Mobil navíc opakování
    slučuje do `occurrence_count` a odesílá s exponenciálním backoffem.
    """
    ip = _client_ip(request)
    _check(f"app_errors:{ip}", max_requests=12, window_seconds=60)


#: ⭐ 17. 11. 2026 (úklid rizik, Oura OAuth): stropy ZÁMĚRNĚ volné — legitimní
#: uživatel připojuje prsten jednou, i s pár opakováními se vejde hluboko pod ně.
OURA_OAUTH_START_MAX_ZA_10_MIN = 20
OURA_CALLBACK_MAX_ZA_MINUTU = 30


def oura_oauth_start_user_limit(user_id: int) -> None:
    """``/oura/login`` + ``/oura/login-url`` — max 20 vydaných `state` / 10 min
    na ÚČET (sdílený kbelík). Každé volání zakládá řádek v ``oauth_states``
    (platí 10 min, prošlé se mažou) ⇒ zacyklená appka / skript s platným
    tokenem nenafoukne tabulku. Volá se z těla endpointu (potřebuje user_id)."""
    _check(f"oura_oauth_start:{int(user_id)}",
           max_requests=OURA_OAUTH_START_MAX_ZA_10_MIN, window_seconds=600)


def oura_callback_rate_limit(request: Request) -> None:
    """``/oura/callback`` — max 30 / min na IP. Endpoint je BEZ přihlášení
    (identitu nese jen `state`) a každé volání sahá do DB; `state` se hádat
    prakticky nedá (náhodný / podepsaný HMAC), strop jen brzdí záplavu."""
    ip = _client_ip(request)
    _check(f"oura_callback:{ip}", max_requests=OURA_CALLBACK_MAX_ZA_MINUTU, window_seconds=60)


def public_report_rate_limit(request: Request, token: str) -> None:
    """S-02: two independent limits for bearer-PHI public report links.

    * 60 requests/minute per trusted client IP limits broad scanning/crawlers.
    * 30 requests/minute per token limits a shared/embedded hot link.

    The raw bearer token is never retained in the in-memory bucket key or logs.
    """
    _public_report_limits(request, token, token_max_requests=30)


def public_report_status_rate_limit(request: Request, token: str) -> None:
    """GB-REP-PRELOAD (2026-08-04): limit pro ``/report/{token}/status``.

    PROC VLASTNI KBELIK PODLE TOKENU
    --------------------------------
    Predstranka „Připravujeme report" se ptá na stav kazdych par sekund. Kdyby
    sdilela kbelik se samotnym reportem (30/min), snedla by za minutu jeho
    vetsinu — a dalsi otevreni odkazu (druha zalozka, obnoveni u lekarky) by
    misto reportu skoncilo holym JSON ``429``. Doptavani proto ma vlastni,
    volnejsi kbelik ``report-status-token:``.

    BEZPECNOST SE TIM NEMENI
    ------------------------
    * Kbelik podle IP je TENTYZ (``report-ip:``) a se STEJNYM limitem 60/min.
      Ochrana proti HADANI odkazu stoji prave na nem — utocnik zkousi ruzne
      tokeny z jedne IP, takze ho volnejsi limit "na token" nijak nezrychli
      (kazdy pokus ma jiny otisk a zacina na nule).
    * Vyssi strop tedy plati jen pro drzitele JEDNOHO KONKRETNIHO, uz overeneho
      odkazu — a odpoved stavu neobsahuje zadna PHI ani kus reportu.
    * Samotny token se do klice kbelku ani do logu nikdy nedostane (jen SHA-256
      otisk), stejne jako u reportu.
    """
    _public_report_limits(request, token, token_max_requests=120,
                          token_bucket="report-status-token")


def _public_report_limits(
    request: Request, token: str, *, token_max_requests: int,
    token_bucket: str = "report-token",
) -> None:
    locale = resolve_locale(request=request)
    detail = translator(locale)("report.rate_limited")
    ip = _client_ip(request)
    token_fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()[:24]
    try:
        _check(f"report-ip:{ip}", max_requests=60, window_seconds=60)
        _check(
            f"{token_bucket}:{token_fingerprint}",
            max_requests=token_max_requests,
            window_seconds=60,
        )
    except HTTPException as exc:
        # Preserve status/headers while localising only this public endpoint.
        raise HTTPException(
            status_code=exc.status_code,
            detail=detail,
            headers=exc.headers,
        ) from exc
