"""ConsentService — runtime consent model (D-01).

Per-user grant / revoke + stav souhlasu per účel. JEDEN živý řádek per
(user_id, purpose) — grant/revoke ho přepisují in-place; historie žije v
audit_logs (consent.granted / consent.revoked).

db se předává v konstruktoru (stejný vzor jako AuditService/AppEventService).
Tenant scoping: všechny metody berou user_id a filtrují na něj.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.consent_purpose import CONSENT_PURPOSES, ConsentPurpose, is_valid_purpose
from models.consent_version import ConsentVersion
from models.user_consent import UserConsent
from repositories.consent_repo import ConsentRepository
from services.audit_service import AuditService
from services.consent_katalog import prehled as prehled_textu
from services.consent_katalog import pouzity_locale, stav_textu
# ⚖️ Varianta C3 (18. 9. 2026) — souhlas po lhůtě se chová jako neudělený,
# ⛔ ale JEN u účelů z `reconsent_policy.ZASTAVITELNE_PO_LHUTE`.
# ⏸️ Vypnuté, dokud `RECONSENT_ZASTAVIT_PO_LHUTE` není `true`.
from services.reconsent_stav import je_zastaveny
from services.diagnostics_purge import after_revoke_committed, purge_diagnostics_for_user
from services.erasure_ledger import (
    DUVOD_ODVOLANI,
    DUVOD_ZNOVUUDELENI,
    zapis_udalost,
)
from services.integrations_disconnect import (
    disconnect_all_integrations,
    pocet_aktivnich_integraci,
)
from services.training_suppression import (
    purge_artifacts_for_subject,
    supersede_suppression,
    suppress_subject,
)
from utils.logging import get_logger
from utils.pseudonym import pseudonymous_subject_id

logger = get_logger(__name__)

STATUS_GRANTED = "granted"
STATUS_REVOKED = "revoked"
# Když uživatel k účelu nikdy nic nenastavil → bereme jako neudělený souhlas.
_DEFAULT_STATUS = STATUS_REVOKED
# Účel, jehož odvolání spouští K7 výmaz z de-id datasetu (tombstone + SLA purge).
_MODEL_TRAINING = ConsentPurpose.MODEL_TRAINING.value
# Účel, jehož odvolání maže už nasbíranou diagnostickou telemetrii (app_error_log).
_ANALYTICS_DIAGNOSTICS = ConsentPurpose.ANALYTICS_DIAGNOSTICS.value
_THIRD_PARTY_INTEGRATIONS = ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value


class OdvolaniVyzadujePotvrzeni(Exception):
    """Odvolání by vypnulo sběr, na kterém visí alarmy — chce potvrzení.

    🔴 AUD-07/2 (14. 9. 2026). Nese s sebou, **co konkrétně** se vypne,
    ať appka umí říct „vypneš si sběr z Dexcomu", ⛔ ne obecné
    „opravdu chcete?". Hodnota ``-1`` u zdroje znamená ❔ **NEVÍME**
    (nešlo zjistit) — ⛔ a i to je důvod se zeptat, ⛔ ne mlčet.
    """

    def __init__(self, aktivni_integrace: dict[str, int]) -> None:
        self.aktivni_integrace = aktivni_integrace
        super().__init__("odvolani_vyzaduje_potvrzeni")


class ConsentVerificationError(Exception):
    """Grant odmítnut: podvržená/zastaralá verze nebo nesouhlasící ``text_hash``
    proti aktivní ``consent_versions`` (akceptační test 7). Router → 409."""


class SouhlasBezTextu(Exception):
    """⚖️🔴 Grant odmítnut: ⛔ pro tenhle účel ⛔ **NEEXISTUJE TEXT**.

    ⭐⭐ *Souhlas se zástupným textem je právně **HORŠÍ** než žádný souhlas.*

    🔴 Nález 17. 9. 2026: účel ``report_sharing`` je v ``ConsentPurpose`` od
    14. 9., ⛔ ale v ``consent_texts.json`` pro něj ⛔ není ani řádka.
    🪤 A protože pro něj neexistuje ani řádek v ``consent_versions``,
    ``_active_version()`` vrací ``None`` ⇒ ⛔ **ověření se přeskočilo** a
    ``grant()`` klidně uložil ``status='granted'``. ⇒ V databázi by vznikl
    doklad *„uživatel souhlasil"* o textu, který mu ⛔ **nikdo nikdy neukázal**.

    ⇒ Od teď je to **409**, ⛔ ne tichý zápis.

    ⚠️ ⛔ **Odvolání se tímhle ⛔ NEBLOKUJE.** *Cestu VEN nikdy nezamykej* —
    kdyby v DB z minulosti ležel `granted` řádek pro účel bez textu, musí jít
    odvolat. Zamyká se ⛔ jen **vznik** souhlasu.
    """

    def __init__(self, purpose: str, duvod: str) -> None:
        self.purpose = purpose
        #: Konstanta z ``services/consent_katalog`` — ⭐ proč text nejde použít.
        self.duvod = duvod
        super().__init__(f"consent_text_missing:{purpose}:{duvod}")


class ConsentService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ConsentRepository(db)
        self.audit = AuditService(db)

    async def get_status(self, user_id: int) -> dict[str, dict]:
        """Stav souhlasu per účel. Default 'revoked'/None, když k účelu není řádek.

        Vrací dict: {purpose: {status, version, locale, shown_locale,
        granted_at, revoked_at}} pro VŠECHNY účely (i ty bez záznamu).

        ⚖️ ``shown_locale`` = jazyk, ve kterém člověk text **opravdu viděl**
        (od 22. 9. 2026, migrace 0086). ❔ ``None`` = **nevíme** — ⛔ ne
        „čeština": u řádků z dřívějška se to nikam nezapisovalo."""
        rows = await self.repo.list_by_user(user_id)
        by_purpose = {r.purpose: r for r in rows}
        active_versions = await self._active_versions_by_purpose()
        # ⚖️ Jedno čtení katalogu pro všechny účely (⛔ ne per-účel I/O).
        # ⭐ `text_available` jde ven schválně: klient, který ho uvidí `false`,
        # ⛔ nesmí ten účel nabídnout — a dohled to má vidět taky.
        texty = prehled_textu()
        out: dict[str, dict] = {}
        for purpose in CONSENT_PURPOSES:
            ma_text_ucel = purpose in texty and texty[purpose].ma_text
            row = by_purpose.get(purpose)
            if row is None:
                out[purpose] = {
                    "status": _DEFAULT_STATUS,
                    "version": None,
                    "locale": None,
                    "shown_locale": None,
                    "granted_at": None,
                    "revoked_at": None,
                    "needs_reconsent": False,
                    "text_available": ma_text_ucel,
                }
            else:
                active_v = active_versions.get(purpose)
                granted_v = row.consent_version
                # Test 8: granted STARŠÍ verze než aktivní = podstatná změna textu
                # → vyžádat nový souhlas (jen signál pro UI, neblokuje).
                #
                # ⚖️ 18. 9. 2026 — ⭐ A NAVÍC: ⛔ bez textu se ⛔ **NIKDY**
                # neptáme. 🪤 Jinak by stačilo, aby někdo seedl `consent_versions`
                # dřív, než právnička text napíše, a appka by otevřela
                # re-consent dialog nad ❔ prázdnem. ⭐ Pozitivní detekce:
                # `needs_reconsent` smí zezelenat ⛔ jen u účelu s textem.
                needs = (
                    ma_text_ucel
                    and row.status == STATUS_GRANTED
                    and active_v is not None
                    and (granted_v is None or granted_v < active_v)
                )
                out[purpose] = {
                    "status": row.status,
                    "version": granted_v,
                    "locale": row.locale,
                    "shown_locale": row.shown_locale,
                    "granted_at": row.granted_at,
                    "revoked_at": row.revoked_at,
                    "needs_reconsent": needs,
                    "text_available": ma_text_ucel,
                }
        await self._doplnit_obnoveni_sberu(user_id, out, texty)
        return out

    async def _doplnit_obnoveni_sberu(
        self, user_id: int, out: dict[str, dict], texty: dict
    ) -> None:
        """⚖️🔴 22. 9. 2026 — ⭐ RE-CONSENT I PRO **ODVOLANÝ** / **CHYBĚJÍCÍ** SOUHLAS.

        🔴 Díra, kterou to zavírá: smyčka výš rozsvítí ``needs_reconsent``
        ⛔ **jen** u ``status == granted`` se starší verzí. ⇒ Kdo souhlas
        ⛔ **odvolal** (a integrace mu přesto zůstaly aktivní) nebo komu řádek
        souhlasu ⛔ **chybí úplně** (obnova staré zálohy, ruční zásah v DB),
        se dotazu ⛔ **nikdy nedočkal** — a sběr mu přitom běžel dál
        (fail-open, ``utils/consent_pro_ulohy``).

        🗣️ Rozhodnutí majitele 16. 9. 2026: ⭐ sbírat dál, ⛔ ale **zeptat se
        při příštím otevření appky** a ⭐ **nahlásit to do dohledu**.

        ⭐⭐ DVĚ POJISTKY, ⛔ obě nutné:

        1. ⭐ **Jen účel, který má TEXT.** Táž podmínka jako u smyčky výš —
           🪤 jinak by se appka ptala na souhlas, který ⛔ nemá čím vysvětlit
           (⛔ a ``grant()`` by ho stejně odmítl 409 ``consent_text_missing``).
        2. ⭐ **Jen když se opravdu SBÍRÁ.** Rozhoduje
           ``reconsent_potreba.potreba_obnovit`` — ⛔ ne pouhé „nemá granted".
           ⇒ Kdo si nikdy žádnou integraci nepřipojil, ⛔ **žádný dialog
           nedostane**.

        ❔ ⛔ A CO ⛔ NEVÍME: ``potreba`` je tri-state a ❔ ``None`` se tady
        překlápí na ⛔ ``False``, tedy ⭐ **neptat se**.
        ⛔ ⛔ Není to ztráta informace — ⭐ je to **rozdělení adresátů**:

          * 👤 **Uživatel** dostane dotaz ⛔ jen z JISTOTY. ⚠️ Vyrušit ho
            dialogem kvůli tomu, že se ⛔ nepovedl dotaz do databáze, ⛔ by
            ho naučilo dialog odklikávat bez čtení.
          * 🛠️ **Provozovatel** dostane ❔ i tak — má na to vlastní, ⛔ jiné
            číslo (``reconsent_potreba.prehled_pro_dohled`` → ``nevime``,
            dlaždice na ``/accounts-consents``).

        ⭐⭐ *Uživateli řekni, CO MÁ UDĚLAT. Provozovateli řekni, CO SE
        POKAZILO.* (Pravidlo majitele, 16. 9. 2026.)

        ⚠️ ⛔ NIC TU NEBLOKUJE — je to výhradně příznak pro UI.
        """
        zaznam = out.get(_THIRD_PARTY_INTEGRATIONS)
        if zaznam is None or zaznam.get("needs_reconsent"):
            return  # ⛔ Už svítí z bumpu verze ⇒ ⛔ není co přidávat.
        stav_textu_ucelu = texty.get(_THIRD_PARTY_INTEGRATIONS)
        if stav_textu_ucelu is None or not stav_textu_ucelu.ma_text:
            return  # ⛔ Bez textu se ⛔ neptáme (pojistka č. 1).
        try:
            from services.reconsent_potreba import potreba_obnovit

            verdikt = await potreba_obnovit(self.db, user_id)
        except Exception as e:  # noqa: BLE001
            # ⛔ Tenhle příznak ⛔ NESMÍ shodit `GET /consents` — bez něj
            # appka nezobrazí ani souhlasy, které fungují.
            logger.warning(
                "consent.obnoveni_nezjisteno",
                user_id=user_id,
                chyba=type(e).__name__,
            )
            return
        if verdikt.potreba is not True:
            return  # ⭐ ⛔ Včetně ❔ `None` — viz docstring.
        zaznam["needs_reconsent"] = True
        logger.info(
            "consent.obnoveni_potreba",
            user_id=user_id,
            purpose=_THIRD_PARTY_INTEGRATIONS,
            stav=verdikt.stav_souhlasu,
            duvod=verdikt.duvod,
        )

    async def has_consent(self, user_id: int, purpose: str) -> bool:
        """True jen když existuje řádek se status='granted' pro (user_id, purpose).

        ⚖️ **18. 9. 2026 — VARIANTA C3.** Od téhle verze `granted` ⛔ nestačí:
        souhlas, který je sice udělený, ⛔ ale **po lhůtě nepotvrzený na nové
        znění**, se chová jako neudělený — ⭐ ale ⛔ **jen u účelů, které jsou
        jmenovitě v ``ZASTAVITELNE_PO_LHUTE``**.

        🔴🔴 PROČ ZROVNA TADY: tohle je **jediné hrdlo**, kterým prochází tři
        ze čtyř zastavitelných účelů — `require_consent` (labs),
        `diagnostics_consent` (telemetrie) i inline kontrola v
        `crash_report`. ⇒ Jedno místo, ⛔ ne čtyři, které se rozejdou.
        ⚠️ Čtvrtý (`model_training`) jde mimo — má vlastní dávkové SQL
        v ``services/consent_data_gate.py`` a je ošetřený tam.

        ⏸️ ⛔ **Dnes to nic nemění:** ``reconsent_zastavit_po_lhute`` je
        ``False`` a ``je_zastaveny`` se na to ptá jako na **první řádek, PŘED
        jakýmkoli dotazem do databáze**. ⇒ Horká cesta (telemetrie, ingest)
        ⛔ nezpomalí ani o jeden dotaz.

        ⭐ **Alarmová cesta je mimo dosah:** `care_analytics` ani
        `third_party_integrations` v tom seznamu ⛔ nejsou a být ⛔ nesmějí —
        jejich zastavení by umlčelo noční hypo alarmy. Hlídá to
        ``tests/test_reconsent_varianta_c_neumlci_alarm_2026_09_18.py``.
        """
        row = await self.repo.get(user_id, purpose)
        if row is None or row.status != STATUS_GRANTED:
            return False
        stav = await je_zastaveny(self.db, user_id, purpose)
        if stav.zastaveno:
            logger.info(
                "consent.zastaveno_po_lhute",
                purpose=purpose,
                user_id=user_id,
                dnu_po_lhute=stav.dnu_po_lhute,
            )
            return False
        return True

    async def _active_version(
        self, purpose: str, locale: Optional[str]
    ) -> Optional[ConsentVersion]:
        """Aktivní řádek consent_versions pro účel (preferuj locale, fallback cs)."""
        rows = (
            await self.db.execute(
                select(ConsentVersion)
                .where(
                    ConsentVersion.purpose == purpose,
                    ConsentVersion.is_active.is_(True),
                )
                .order_by(ConsentVersion.version.desc())
            )
        ).scalars().all()
        if not rows:
            return None
        loc = locale or "cs"
        for r in rows:
            if r.locale == loc:
                return r
        for r in rows:
            if r.locale == "cs":
                return r
        return rows[0]

    async def _active_versions_by_purpose(self) -> dict[str, int]:
        """Nejvyšší AKTIVNÍ verze per účel (pro detekci re-consent)."""
        rows = (
            await self.db.execute(
                select(ConsentVersion.purpose, func.max(ConsentVersion.version))
                .where(ConsentVersion.is_active.is_(True))
                .group_by(ConsentVersion.purpose)
            )
        ).all()
        return {p: v for p, v in rows}

    async def needs_reconsent(self, user_id: int, purpose: str) -> bool:
        """True když má uživatel granted STARŠÍ verzi, než je aktuálně aktivní
        (podstatná změna textu = test 8). Neblokuje — jen signál pro UI."""
        # ⚖️🔴 22. 9. 2026 — ⭐ DRUHÁ CESTA K TÉMUŽ PŘÍZNAKU, ⛔ a proto musí
        # odpovídat **stejně** jako ``get_status``.
        # 🪤 ⛔ Dvě odpovědi na tutéž otázku je past (⭐ komentář o pár řádků
        # níž to říká už od 18. 9. o účelech bez textu) — ⛔ bez tohohle bloku
        # by ``get_status`` u odvolaného souhlasu vracel ``True``
        # a tahle metoda ``False``.
        if purpose == _THIRD_PARTY_INTEGRATIONS:
            stav = await self.get_status(user_id)
            zaznam = stav.get(purpose) or {}
            return bool(zaznam.get("needs_reconsent"))
        row = await self.repo.get(user_id, purpose)
        if row is None or row.status != STATUS_GRANTED:
            return False
        # ⚖️ Bez textu se ⛔ neptáme (viz `get_status`). ⭐ Obě cesty musí
        # odpovídat stejně — ⛔ dvě odpovědi na tutéž otázku je past.
        #
        # ⚖️ 22. 9. 2026: porovnává se proti jazyku, který člověk **viděl**
        # (`shown_locale`), ⛔ ne proti tomu, o který požádal. ⭐ Ptát se
        # znovu se totiž má na **text, na který kýval** — a to je ten
        # zobrazený. ❔ U starších řádků `shown_locale` není ⇒ ⭐ padá se
        # zpátky na `locale` přesně jako dosud (⛔ žádná změna chování).
        cteny_locale = row.shown_locale or row.locale or "cs"
        if not stav_textu(purpose, cteny_locale).ma_text:
            return False
        active = await self._active_version(purpose, cteny_locale)
        if active is None:
            return False
        return row.consent_version is None or row.consent_version < active.version

    async def grant(
        self,
        user_id: int,
        purpose: str,
        version: Optional[int] = None,
        locale: Optional[str] = None,
        source: Optional[str] = None,
        text_hash: Optional[str] = None,
    ) -> UserConsent:
        """Udělí souhlas: upsert → status='granted', granted_at=now, revoked_at=None.

        Test 7 (server-side integrita): je-li pro účel AKTIVNÍ verze v
        consent_versions, ověř proti ní klientovu ``version``/``text_hash`` a ulož
        SERVEROVOU verzi (klient nepodstrčí číslo/hash). Bez definované verze
        (neseeded dev/test) se přijme klientova hodnota (zpětná kompatibilita)."""
        if not is_valid_purpose(purpose):
            raise ValueError(f"neznámý účel souhlasu: {purpose}")

        # ⚖️🔴 22. 9. 2026 — JAZYK, KTERÝ ČLOVĚK OPRAVDU VIDĚL.
        #
        # ⭐⭐ *Doklad o souhlasu musí říct, CO ČLOVĚK VIDĚL, ⛔ ne co si
        # přál vidět.* ``locale`` je jazyk **požadovaný klientem**; katalog
        # má dnes jen ``cs``, takže Slovákovi se zobrazí **český** text.
        # ⇒ Do 22. 9. v DB vznikal řádek „souhlas v `sk`" nad českým zněním.
        #
        # ⚠️ Počítá se **týmž fallbackem**, jakým text vybírá
        # ``/consents/texts`` (jedna funkce pro obojí) — ⛔ jinak by tahle
        # hodnota tvrdila jeden jazyk a člověk četl jiný.
        zobrazeny_locale = pouzity_locale(locale)

        # ═══════════════════════════════════════════════════════════════════
        # ⚖️🔴 ZÁMEK „ÚČEL BEZ TEXTU SE NENABÍZÍ" — ⭐ POZITIVNÍ DETEKCE
        # ═══════════════════════════════════════════════════════════════════
        # ⭐ Projde ⛔ JEN účel, který má **prokazatelně** text. Všechno
        # ostatní — chybí, prázdné, „TBD", ⛔ i ❔ „katalog nejde přečíst" —
        # končí tady, ⛔ ne v databázi.
        #
        # 🪤 PROČ TO ⛔ NESTAČILO ŘEŠIT VÝŠ: ověření ``text_hash`` níž se
        # dělá **jen když existuje aktivní `consent_versions`**. Pro účel bez
        # textu ho seed skript nikdy nezaložil ⇒ ⛔ ověření se přeskočilo
        # úplně a grant prošel. ⭐ Zámek proto stojí PŘED ním, ⛔ ne v něm.
        stav = stav_textu(purpose, locale or "cs")
        if not stav.ma_text:
            logger.warning(
                "consent.grant_odmitnut_bez_textu",
                user_id=user_id,
                purpose=purpose,
                duvod=stav.duvod,
            )
            raise SouhlasBezTextu(purpose, stav.duvod or "chybi_uplne")

        active = await self._active_version(purpose, locale)
        if active is not None:
            if version is not None and version != active.version:
                raise ConsentVerificationError(
                    f"stale_or_unknown_version:{purpose}:{version}"
                )
            if (
                text_hash is not None
                and active.text_hash is not None
                and text_hash != active.text_hash
            ):
                raise ConsentVerificationError(f"text_hash_mismatch:{purpose}")
            version = active.version  # server-authoritative

        now = datetime.now(timezone.utc)
        row = await self.repo.get(user_id, purpose)
        if row is None:
            row = UserConsent(user_id=user_id, purpose=purpose)
            self.db.add(row)
        row.status = STATUS_GRANTED
        row.consent_version = version
        # ⭐ Co si klient PŘÁL (beze změny — rozdíl proti `shown_locale` je
        # měřitelný důkaz, že appka mluví jazykem, který server neumí).
        row.locale = locale
        # ⚖️ Co člověk SKUTEČNĚ VIDĚL. ⛔ Tohle je ten doklad.
        row.shown_locale = zobrazeny_locale
        row.source = source
        row.granted_at = now
        row.revoked_at = None
        row.updated_at = now
        await self.db.flush()  # zajistí row.id pro audit entity_id

        await self.audit.log(
            action="consent.granted",
            user_id=user_id,
            entity_type="user_consent",
            entity_id=row.id,
            new_value={
                "purpose": purpose,
                "version": version,
                # ⭐ Obojí, ⛔ ne jen jedno: auditní stopa musí unést i otázku
                # „⛔ proč se ty dva liší?" — sama o sobě ⛔ neodpoví ta,
                # která zná jen jeden z nich.
                "locale": locale,
                "shown_locale": zobrazeny_locale,
                "source": source,
            },
        )
        # K7 (test 6/re-consent): EXPLICITNÍ znovuudělení model_training zruší
        # případný tombstone → subjekt smí zpět do de-id datasetu. Atomické s
        # grantem (společný commit níže). Nikdy se neodvozuje z consent timestampů.
        if purpose == _MODEL_TRAINING:
            await supersede_suppression(self.db, pseudonymous_subject_id(user_id))
        await self.db.commit()
        # SECOPS06 / Q23 A (vlna V5-B): deník odvolání mimo DB — až PO commitu.
        # Udělení tréninku se zapisuje taky: po obnově zálohy platí POSLEDNÍ
        # vůle (odvolal → znovu udělil ⇒ přehrání ho nepotlačí).
        if purpose == _MODEL_TRAINING:
            zapis_udalost(
                pseudonymous_subject_id(user_id), DUVOD_ZNOVUUDELENI, ucel=purpose,
            )
        await self.db.refresh(row)
        logger.info("consent.granted", user_id=user_id, purpose=purpose, version=version)
        return row

    async def revoke(
        self,
        user_id: int,
        purpose: str,
        source: Optional[str] = None,
        *,
        potvrzen_dopad_na_alarmy: bool = False,
    ) -> UserConsent:
        """Odvolá souhlas: upsert → status='revoked', revoked_at=now.

        🔴 AUD-07/2: u ``third_party_integrations`` to nově **opravdu
        zastaví sběr** (``is_active = False``). Pro uživatele, který má jen
        Dexcom, tím ⛔ **skončí i noční hypo alarmy** — serverová cesta je
        jeho jediný zdroj.

        ⇒ ``potvrzen_dopad_na_alarmy`` musí být ``True``, jinak se vyhodí
        [`OdvolaniVyzadujePotvrzeni`]. ⭐ Není to byrokracie: **stará appka
        ten příznak neposílá**, takže po nasazení backendu dřív než nové
        APK dostane srozumitelné odmítnutí, ⛔ **ne tiché vypnutí alarmů**.
        (Pořadí nasazení je backend → dohled → APK, takže tenhle okamžik
        nastane vždy.)

        ⛔ Ostatních účelů se to netýká — ty alarmy nevypínají.
        """
        if not is_valid_purpose(purpose):
            raise ValueError(f"neznámý účel souhlasu: {purpose}")

        if purpose == _THIRD_PARTY_INTEGRATIONS and not potvrzen_dopad_na_alarmy:
            aktivni = await pocet_aktivnich_integraci(self.db, user_id)
            # ⭐ Odmítáme JEN když je opravdu co vypnout. Kdo žádnou
            # integraci nemá, ⛔ nemá co potvrzovat — varovat ho nad
            # stavem, který nenastane, je výcvik varování přehlížet.
            if any(v != 0 for v in aktivni.values()):
                raise OdvolaniVyzadujePotvrzeni(aktivni)

        now = datetime.now(timezone.utc)
        row = await self.repo.get(user_id, purpose)
        if row is None:
            # Explicitní revoke bez předchozího řádku → založ „revoked" záznam.
            row = UserConsent(user_id=user_id, purpose=purpose)
            self.db.add(row)
        row.status = STATUS_REVOKED
        row.revoked_at = now
        row.source = source
        row.updated_at = now
        await self.db.flush()  # zajistí row.id pro audit entity_id

        await self.audit.log(
            action="consent.revoked",
            user_id=user_id,
            entity_type="user_consent",
            entity_id=row.id,
            new_value={"purpose": purpose, "source": source},
        )
        # K7 (test 5): odvolání model_training → tombstone (subjekt VEN z de-id
        # datasetu, přežije i obnovu zálohy) + SLA výmaz persistovaných kopií
        # obsahujících subjekt. Atomické s revoke (společný commit níže).
        if purpose == _MODEL_TRAINING:
            subject_id = pseudonymous_subject_id(user_id)
            await suppress_subject(self.db, subject_id)
            await purge_artifacts_for_subject(self.db, subject_id)
        # Odvolání analytics_diagnostics → smaž už nasbírané technické logy.
        # Stejný vzor „revoke = suppress + purge": další sběr zastaví fail-closed
        # gate (utils/diagnostics_consent), tohle uklidí, co už na serveru leží.
        # Fail-safe uvnitř (chybí-li tabulka app_error_log, revoke jede dál).
        if purpose == _ANALYTICS_DIAGNOSTICS:
            await purge_diagnostics_for_user(self.db, user_id)
        # 🔴 AUD-07/2: odvolání third_party_integrations = ZASTAV SBĚR.
        # Do 14. 9. tu nebylo nic a Dexcom sbíral dál. ⚠️ Zámek na routeru
        # by to nespravil — úlohy v `tasks/` žádný HTTP požadavek nemají.
        # ⭐ Ve stejné transakci, ať nikdy nenastane „souhlas odvolán,
        # sběr běží".
        if purpose == _THIRD_PARTY_INTEGRATIONS:
            await disconnect_all_integrations(self.db, user_id)
        await self.db.commit()
        # ⭐ SO-NEW-01 (Q-D3 A): paměť souhlasů smazat ZNOVU až po commitu
        # (+ idempotentní druhé odjmenování) — viz `after_revoke_committed`.
        if purpose == _ANALYTICS_DIAGNOSTICS:
            await after_revoke_committed(self.db, user_id)
        # SECOPS06 / Q23 A (vlna V5-B): append-only deník odvolání MIMO DB
        # (pseudonym + čas + důvod + účel). ⭐ Až PO commitu — neprovedené
        # odvolání do deníku nesmí. ⛔ Zápis nikdy neshodí odvolání (jen
        # `logger.error`). Po obnově zálohy ho přehraje
        # `scripts/prehraj_denik_odvolani.py`.
        zapis_udalost(pseudonymous_subject_id(user_id), DUVOD_ODVOLANI, ucel=purpose)
        await self.db.refresh(row)
        logger.info("consent.revoked", user_id=user_id, purpose=purpose)
        return row
