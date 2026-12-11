"""SQL pro ``app_error_log`` (diagnostická telemetrie chyb, migrace 0065).

Veškerý SQL téhle tabulky bydlí TADY a nikde jinde (vzor
``repositories/app_event_log_repo.py``).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from models.app_error_log import AppErrorLog
from utils.field_crypto import encrypt_json
from utils.logging import get_logger
# Zdroje serverových řádků (``server_exception`` / ``server_log`` /
# ``server_task``). Bydlí v telemetrii, protože tam se vyrábějí; SQL je potřebuje
# na dvě věci: aby výmaz uživatelovy diagnostiky NESMAZAL provozní log serveru
# a aby odvolání souhlasu umělo serverovým řádkům sundat jmenovku.
from utils.logging_telemetry import SERVER_SOURCES

logger = get_logger(__name__)

# B8-DIAG: prefix klíče odjmenovaného serverového řádku (``anon:<id>``, viz
# ``unlink_server_rows_for_user``). ⛔ Nikdy nesmí začínat ``srv:`` (tvar klíčů
# z ``logging_telemetry.build_rows``), jinak by mohl kolidovat s živým řádkem.
ANON_KEY_PREFIX = "anon:"

# Grupovací sloupce povolené v agregaci (allowlist — do ORDER BY / GROUP BY
# se NIKDY nedostane řetězec z requestu).
GROUP_COLUMNS = {
    "kind": AppErrorLog.error_kind,
    "endpoint": AppErrorLog.endpoint,
    "screen": AppErrorLog.screen,
    "version": AppErrorLog.app_version,
    "fingerprint": AppErrorLog.fingerprint,
    "source": AppErrorLog.source,
    "status": AppErrorLog.http_status,
    # Kontext zařízení (0067) — kvůli tomuhle celý kontext vzniká:
    #   device       „na jakých telefonech to padá"     (samsung SM-S911B)
    #   manufacturer „padá to jen na Samsungu?"         (samsung)
    #   os           „rozbilo se to od Androidu 15?"    (Android 15 (SDK 35))
    #   os_sdk       totéž strojově porovnatelně        (35)
    #   platform     android vs ios
    "device": AppErrorLog.device_model,
    "manufacturer": AppErrorLog.device_manufacturer,
    "os": AppErrorLog.os_version,
    "os_sdk": AppErrorLog.os_sdk,
    "platform": AppErrorLog.platform,
}


class AppErrorLogRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_batch_bulk(self, rows: list[dict]) -> int:
        """Bulk upsert celé dávky JEDNÍM ``INSERT ... ON CONFLICT
        (user_id, idempotency_key) DO NOTHING RETURNING id``.

        ⚠️ D-02: ``detail`` se ŠIFRUJE TADY, těsně před INSERTem (jediné místo,
        ať se token nezabalí dvakrát) — stejně jako ``app_event_log.payload``.
        ``encrypt_json`` je fail-fast: chybějící ``DATA_ENCRYPTION_KEY`` →
        výjimka JEŠTĚ PŘED ``execute`` → nic se nezapíše (radši selhat než tiše
        uložit volný text v plaintextu).

        Vrací počet SKUTEČNĚ vložených řádků (konflikty RETURNING nevrací).
        """
        if not rows:
            return 0
        encrypted_rows = [
            {**row, "detail": encrypt_json(row.get("detail"))} for row in rows
        ]
        stmt = (
            pg_insert(AppErrorLog)
            .values(encrypted_rows)
            .on_conflict_do_nothing(
                index_elements=["user_id", "idempotency_key"]
            )
            .returning(AppErrorLog.id)
        )
        result = await self.db.execute(stmt)
        return len(result.fetchall())

    async def upsert_system_rows(self, rows: list[dict]) -> int:
        """SERVEROVÉ (systémové) řádky — ``user_id IS NULL``, migrace 0068.

        Proč vlastní metoda a ne ``create_batch_bulk``:

        1. **Idempotence jinak nefunguje.** Constraint ``uq_app_error_log_idem``
           je ``(user_id, idempotency_key)`` a Postgres považuje NULLy za
           navzájem RŮZNÉ — u systémových řádků by tedy DO NOTHING nikdy
           nezabralo a každý flush by vyrobil nový řádek. Migrace 0068 proto
           přidává PARCIÁLNÍ unikátní index přes samotný ``idempotency_key``
           ``WHERE user_id IS NULL`` a tenhle upsert cílí na něj.
        2. **DO UPDATE místo DO NOTHING.** Serverová chyba se v jednom časovém
           kbelíku slévá do jednoho řádku; opakovaný flush ve stejném kbelíku
           musí ``occurrence_count`` PŘIČÍST, ne zahodit. Bez toho by se ztratilo
           „kolikrát" — a to je jediná metrika, ze které jde poznat náraz.

        ``detail`` se při update NEPŘEPISUJE (``COALESCE(existing, new)``):
        drží se PRVNÍ vzorek. Levnější (žádné opakované Fernet šifrování téhož
        textu) a stabilnější (v dohledu se hláška pod rukama nemění).

        3. **Dvě dávky, dva arbitry** (2026-08, podmíněné ``user_id``). Serverový
           řádek smí nést ``user_id``, má-li uživatel souhlas
           ``analytics_diagnostics`` (ROZHODNUTÍ 1b v ``utils/logging_telemetry``).
           Řádky BEZ jmenovky míří na parciální index ``WHERE user_id IS NULL``
           (jiný by je ani nechytil), řádky SE jmenovkou na původní constraint
           ``uq_app_error_log_idem (user_id, idempotency_key)``. Jeden INSERT
           umí jen JEDEN ``ON CONFLICT`` cíl, proto dva statementy — a proto
           taky žádná změna schématu (0068 zůstává, jak je).

        Vrací počet vložených + aktualizovaných řádků.
        """
        if not rows:
            return 0
        written = 0
        system_rows = [r for r in rows if r.get("user_id") is None]
        user_rows = [r for r in rows if r.get("user_id") is not None]
        if system_rows:
            written += await self._upsert(system_rows, system=True)
        if user_rows:
            written += await self._upsert(user_rows, system=False)
        return written

    async def _upsert(self, rows: list[dict], *, system: bool) -> int:
        """Jedna dávka serverových řádků. ``system`` volí ON CONFLICT cíl."""
        encrypted_rows = [
            {**row, "detail": encrypt_json(row.get("detail"))} for row in rows
        ]
        stmt = pg_insert(AppErrorLog).values(encrypted_rows)
        set_ = {
            "occurrence_count": (
                AppErrorLog.occurrence_count + stmt.excluded.occurrence_count
            ),
            "occurred_at": func.least(
                AppErrorLog.occurred_at, stmt.excluded.occurred_at
            ),
            "detail": func.coalesce(AppErrorLog.detail, stmt.excluded.detail),
        }
        if system:
            stmt = stmt.on_conflict_do_update(
                index_elements=[AppErrorLog.idempotency_key],
                index_where=AppErrorLog.user_id.is_(None),
                set_=set_,
            )
        else:
            stmt = stmt.on_conflict_do_update(
                constraint="uq_app_error_log_idem",
                set_=set_,
                # Pojistka: ``idempotency_key`` řádku SE jmenovkou by teoreticky
                # mohl kolidovat s MOBILNÍM řádkem téhož uživatele (klient si
                # klíč volí sám). Podmínka zajistí, že se v takovém případě
                # neaktualizuje cizí (klientský) řádek — konflikt se jen tiše
                # přeskočí a přijde se o jeden provozní záznam, ne o data.
                where=AppErrorLog.source.in_(sorted(SERVER_SOURCES)),
            )
        result = await self.db.execute(stmt.returning(AppErrorLog.id))
        return len(result.fetchall())

    async def list_recent(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[AppErrorLog]:
        """Uživatelův výpis vlastních chyb — VÝHRADNĚ z jeho zařízení.

        ⚠️ Serverové řádky jsou odfiltrované na SQL vrstvě. Od 2026-08 můžou
        nést ``user_id`` (podmíněně souhlasem), takže samotné user-scoping už
        nestačí — bez tohohle filtru by uživateli začaly chodit stack trace
        z backendu (interní cesty, jména modulů). Provozní log serveru patří
        provozovateli, ne uživateli.
        """
        query = select(AppErrorLog).where(
            AppErrorLog.user_id == user_id,
            AppErrorLog.source.notin_(sorted(SERVER_SOURCES)),
        )
        if since is not None:
            query = query.where(AppErrorLog.occurred_at >= since)
        query = query.order_by(AppErrorLog.occurred_at.desc()).limit(limit)
        return list((await self.db.execute(query)).scalars().all())

    async def aggregate(
        self,
        group_by: str,
        since: datetime,
        *,
        user_id: Optional[int] = None,
        limit: int = 25,
        sources: Optional[set] = None,
        exclude_sources: Optional[set] = None,
    ) -> list[tuple]:
        """GROUP BY podle allowlistovaného sloupce.

        ``user_id=None`` = agregace napříč platformou (admin dohled).
        ``sources`` (2026-08) = volitelný filtr na ``source`` — dohled tím dělí
        mobilní řádky od serverových, aniž by se duplikoval SQL.
        Vrací n-tice ``(key, rows, events, first_seen, last_seen,
        sample_kind, sample_endpoint, sample_status, sample_screen,
        sample_device_model, sample_app_version, device_variants)``.

        ``device_variants`` = COUNT(DISTINCT device_model). Odpovídá na „týká
        se to jednoho telefonu, nebo všech?" — což je u chyby typu „od Androidu
        15 umřela služba" ta rozhodující informace. Je to počet MODELŮ, ne
        lidí (žádná kohortní veličina, viz k-anon poznámka v dohledu).
        """
        col = GROUP_COLUMNS[group_by]  # KeyError = chyba volajícího, ne vstupu
        stmt = (
            select(
                col.label("key"),
                func.count().label("rows"),
                func.coalesce(
                    func.sum(AppErrorLog.occurrence_count), 0
                ).label("events"),
                func.min(AppErrorLog.occurred_at).label("first_seen"),
                func.max(AppErrorLog.occurred_at).label("last_seen"),
                func.min(AppErrorLog.error_kind).label("sample_kind"),
                func.min(AppErrorLog.endpoint).label("sample_endpoint"),
                func.min(AppErrorLog.http_status).label("sample_status"),
                func.min(AppErrorLog.screen).label("sample_screen"),
                func.min(AppErrorLog.device_model).label("sample_device"),
                func.min(AppErrorLog.app_version).label("sample_version"),
                func.count(func.distinct(AppErrorLog.device_model)).label(
                    "device_variants"
                ),
            )
            .where(AppErrorLog.occurred_at >= since)
            .group_by(col)
            .order_by(func.sum(AppErrorLog.occurrence_count).desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.where(AppErrorLog.user_id == user_id)
        if sources:
            stmt = stmt.where(AppErrorLog.source.in_(sorted(sources)))
        if exclude_sources:
            stmt = stmt.where(AppErrorLog.source.notin_(sorted(exclude_sources)))
        return list((await self.db.execute(stmt)).all())

    async def totals(
        self,
        since: datetime,
        *,
        user_id: Optional[int] = None,
        sources: Optional[set] = None,
        exclude_sources: Optional[set] = None,
    ) -> tuple[int, int]:
        """(počet řádků, součet occurrence_count) od ``since``.

        ``sources`` / ``exclude_sources`` (2026-08) = řez „mobil vs. server"
        pro dohled. Bez parametru se chování nemění (celá tabulka)."""
        stmt = select(
            func.count(),
            func.coalesce(func.sum(AppErrorLog.occurrence_count), 0),
        ).where(AppErrorLog.occurred_at >= since)
        if user_id is not None:
            stmt = stmt.where(AppErrorLog.user_id == user_id)
        if sources:
            stmt = stmt.where(AppErrorLog.source.in_(sorted(sources)))
        if exclude_sources:
            stmt = stmt.where(AppErrorLog.source.notin_(sorted(exclude_sources)))
        row = (await self.db.execute(stmt)).one()
        return int(row[0] or 0), int(row[1] or 0)

    async def delete_for_user(self, user_id: int) -> int:
        """Smaž diagnostiku uživatele Z MOBILU (odvolání souhlasu / D-04).
        Idempotentní; vrací počet smazaných řádků.

        ⚠️ SERVEROVÉ řádky se ZÁMĚRNĚ NEMAŽOU (filtr na ``source``). Serverová
        chyba není uživatelova diagnostika pod souhlasem, ale provozní log
        správce infrastruktury (oprávněný zájem + čl. 32) — „server mi spadl na
        téhle rutě" musí zůstat, i když si uživatel odvolá souhlas. Co zmizet
        MUSÍ, je osobní vazba: ta se nevymaže smazáním řádku, ale
        ``unlink_server_rows_for_user`` níž (``SET user_id = NULL``).

        Bez toho filtru by odvolání souhlasu (nebo DELETE /app-errors) tiše
        mazalo provozní log serveru — přesně to, co dohled potřebuje nejvíc.
        Retenci řeší ``cleanup_app_error_log`` (30 dní)."""
        result = await self.db.execute(
            delete(AppErrorLog).where(
                AppErrorLog.user_id == user_id,
                AppErrorLog.source.notin_(sorted(SERVER_SOURCES)),
            )
        )
        return int(result.rowcount or 0)

    async def unlink_server_rows_for_user(self, user_id: int) -> int:
        """Odvolání souhlasu → serverovým řádkům sundej jmenovku (ne řádek).

        ``UPDATE app_error_log SET user_id = NULL, idempotency_key =
        'anon:' || id WHERE user_id = :uid AND source IN (serverové)``. Chyba
        zůstane (provozní log, dohled ji potřebuje), zmizí jen vazba na osobu.
        Idempotentní — druhé zavolání aktualizuje 0 řádků.

        ⭐ B8-DIAG (nález 4 / SO29-NEW-02, 1. 10. 2026) — PROČ SE PŘEPISUJE
        I KLÍČ. Klíč řádku SE jmenovkou nese suffix ``:u<id>`` (viz
        ``logging_telemetry.build_rows``). Do 1. 10. se nuloval jen
        ``user_id`` a:

        * (a) ID uživatele zůstalo čitelné v klíči až do retence (30 dní)
          — „zmizí vazba na osobu" neplatilo (VŽDY);
        * (b) ⛔ původní tvrzení „kolize nehrozí" NEPLATILO: odvolat →
          znovu udělit → stejná chyba ve stejném 5min kbelíku → odvolat
          podruhé ⇒ dva řádky s TÝMŽ klíčem ``…:u<id>`` a ``user_id IS
          NULL`` ⇒ parciální unikátní index ``uq_app_error_log_system_idem``
          shodil CELÝ UPDATE (neodjmenovalo se nic) a ``DELETE
          /api/v1/app-errors`` vracel 500.

        ``anon:<id>``: ``id`` je PK ⇒ klíč je jedinečný (≤ 25 znaků, sloupec
        má 64), nikdy se nepotká se ``srv:…`` ani s jiným ``anon:``. Jeden
        UPDATE, ⛔ bez migrace. Řádky se ⛔ NESLÉVAJÍ (sčítání
        ``occurrence_count``): dohled seskupuje podle ``fingerprint``, ten se
        nemění, takže dva anonymní řádky téže chyby se v přehledu sečtou samy.
        """
        result = await self.db.execute(
            update(AppErrorLog)
            .where(
                AppErrorLog.user_id == user_id,
                AppErrorLog.source.in_(sorted(SERVER_SOURCES)),
            )
            .values(
                user_id=None,
                idempotency_key=func.concat(ANON_KEY_PREFIX, AppErrorLog.id),
            )
        )
        return int(result.rowcount or 0)
