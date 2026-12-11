import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart'; // V2b-M1 (M30)
import 'package:mobile/data/local/tables/insulin_doses_table.dart';
import 'package:mobile/utils/iob_calculator.dart'; // B7 / A8: okno dávek

part 'insulin_dose_dao.g.dart';

/// ⭐ M30 (V2b-M1): stav ručního přiřazení dávky k jídlu, které ještě
/// neodešlo na server (pro historii — „čeká na odeslání").
enum StavZameruVazby {
  /// Přiřazení k jídlu čeká na odeslání.
  cekaPrirazeni,

  /// Odpárování od jídla čeká na odeslání.
  cekaOdparovani,

  /// Vazbu se nepodařilo doručit (server ji odmítl — dávka/jídlo tam není —
  /// nebo došly pokusy) — neopakuje se, ale ⛔ nezmizí potichu.
  /// Nové přiřazení záměr obnoví.
  odmitnuto,
}

@DriftAccessor(tables: [InsulinDosesTable])
class InsulinDoseDao extends DatabaseAccessor<AppDatabase>
    with _$InsulinDoseDaoMixin {
  InsulinDoseDao(super.db);

  /// Watch recent doses (newest first).
  Stream<List<InsulinDoseRow>> watchRecent({int limit = 50}) {
    return (select(insulinDosesTable)
          ..where((t) => t.isDeleted.equals(false))
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .watch();
  }

  /// Get doses in a time range.
  Future<List<InsulinDoseRow>> getByTimeRange({
    required DateTime from,
    required DateTime to,
  }) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.timestamp.isBiggerOrEqualValue(from) &
                t.timestamp.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .get();
  }

  /// Insert a single dose. Returns localId.
  Future<int> insertDose(InsulinDosesTableCompanion entry) {
    return into(insulinDosesTable).insert(entry);
  }

  /// Insert a batch of doses.
  Future<void> insertBatch(List<InsulinDosesTableCompanion> entries) {
    return batch((b) {
      b.insertAll(insulinDosesTable, entries);
    });
  }

  /// Stav řádku: uživatelská OPRAVA dávky čeká na odeslání (M05/M19, Q2a).
  /// Push ji pošle s `update_existing: true` (kontrakt V2a-A1).
  static const String stavCekaOprava = 'pending_update';

  /// Stav řádku: dávka je lokálně SMAZANÁ (tombstone, `isDeleted = true`,
  /// klíč zůstává) a smazání čeká na odeslání na server (M29, Q2f).
  static const String stavCekaSmazani = 'deleted';

  /// Get pending doses for sync push.
  ///
  /// ⭐ V2a-M2 (M05/M19): vrací nové dávky (`pending`) I opravy
  /// (`pending_update`). Smazané řádky ne — ty jdou přes [getPendingDeletes].
  Future<List<InsulinDoseRow>> getPending({int limit = 500}) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.syncStatus.isIn(const ['pending', stavCekaOprava]),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.createdAtLocal)])
          ..limit(limit))
        .get();
  }

  /// ⭐ V2a-M2 (M29): lokálně smazané dávky, jejichž smazání ještě neodešlo.
  Future<List<InsulinDoseRow>> getPendingDeletes({int limit = 500}) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(true) &
                t.syncStatus.equals(stavCekaSmazani),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.updatedAtLocal)])
          ..limit(limit))
        .get();
  }

  /// ⭐ V2a-M2 (M19): potvrzení pushe JEN tehdy, když se řádek od odeslaného
  /// snímku NEZMĚNIL. Dřív `markSynced` přepsal na `synced` i opravu, kterou
  /// uživatel udělal během letu požadavku (např. prostřik) ⇒ oprava se nikdy
  /// neodeslala. Porovnává se obsah (množství, typ, čas, prostřik), stav a
  /// smazání — ne `updatedAtLocal` (Drift ho ukládá po sekundách).
  ///
  /// `serverId` zůstává, jaký byl (0 jen tam, kde ještě žádný nebyl).
  /// Vrací počet změněných řádků (0 = mezitím změněno ⇒ zůstává ve frontě).
  ///
  /// 🟡 V2a-OPRAVY (revize V2a, nález 10): `serverId` se zapisuje JEN do
  /// řádku, který platné id ještě nemá (`NULL`/0). Dřív se psal snímek
  /// (`snapshot.serverId ?? 0`) ⇒ id, které mezitím navázal souběžný pull,
  /// se přepsalo zpátky na 0.
  Future<int> markSyncedIfUnchanged(InsulinDoseRow snapshot) {
    return transaction(() async {
      final zmeneno = await (update(insulinDosesTable)
            ..where((t) => _stejnyObsah(t, snapshot)))
          .write(
        InsulinDosesTableCompanion(
          syncStatus: const Value('synced'),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      if (zmeneno > 0) {
        final snimekId = snapshot.serverId;
        final platneId = (snimekId != null && snimekId > 0) ? snimekId : 0;
        await (update(insulinDosesTable)
              ..where(
                (t) =>
                    t.localUuid.equals(snapshot.localUuid) &
                    (t.serverId.isNull() | t.serverId.equals(0)),
              ))
            .write(InsulinDosesTableCompanion(serverId: Value(platneId)));
      }
      return zmeneno;
    });
  }

  /// Řádek pořád nese TENTÝŽ obsah a stav jako odeslaný snímek (M19).
  static Expression<bool> _stejnyObsah(
    $InsulinDosesTableTable t,
    InsulinDoseRow snapshot,
  ) =>
      t.localUuid.equals(snapshot.localUuid) &
      t.syncStatus.equals(snapshot.syncStatus) &
      t.isDeleted.equals(false) &
      t.amount.equals(snapshot.amount) &
      t.insulinType.equals(snapshot.insulinType) &
      t.timestamp.equals(snapshot.timestamp) &
      t.isPrime.equals(snapshot.isPrime);

  /// 🟠 V2a-OPRAVY (DK11): server položku TRVALE odmítl (např.
  /// `edited_amount_exceeds_100_units`) ⇒ neposílat ji dokola. Řádek ⛔
  /// NEMIZÍ: zůstává v historii i v IOB (lokální hodnota), v historii je
  /// označený a sync to hlásí (doména `insulin_neodeslano`). Nová oprava
  /// uživatele ([updateDoseFields]) ho vrátí do fronty.
  static const String stavOdmitnuto = 'rejected';

  /// 🟠 V2a-OPRAVY (DK11): tombstone, ke kterému se na serveru nepodařilo
  /// dohledat id ani po projití celého okna (stránkování narazilo na
  /// pojistku). Už se neopakuje, ale sync ho dál hlásí.
  static const String stavSmazaniNedohledano = 'deleted_unresolved';

  /// Označí položku jako trvale odmítnutou — jen když se od odeslání
  /// nezměnila (jinak nese novou opravu a má se poslat znovu).
  Future<int> markRejectedIfUnchanged(InsulinDoseRow snapshot) {
    return (update(insulinDosesTable)
          ..where((t) => _stejnyObsah(t, snapshot)))
        .write(
      InsulinDosesTableCompanion(
        syncStatus: const Value(stavOdmitnuto),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Tombstone, jehož serverové id nejde dohledat ⇒ přestat opakovat
  /// (stav [stavSmazaniNedohledano]); `isDeleted` i klíč zůstávají.
  Future<int> markDeleteUnresolved(String localUuid) {
    return (update(insulinDosesTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.isDeleted.equals(true) &
                t.syncStatus.equals(stavCekaSmazani),
          ))
        .write(
      InsulinDosesTableCompanion(
        syncStatus: const Value(stavSmazaniNedohledano),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Počet dávek, které se na server trvale NEDOSTALY (odmítnutá oprava +
  /// nedohledatelné smazání) — sync je hlásí, ⛔ nic nezmizí potichu (DK11).
  Future<int> countNeodeslatelne() async {
    final rows = await (select(insulinDosesTable)
          ..where(
            (t) => t.syncStatus.isIn(
              const [stavOdmitnuto, stavSmazaniNedohledano],
            ),
          ))
        .get();
    return rows.length;
  }

  /// ⭐ PA-P1 (O48, 27. 9. 2026): živý počet dávek, které se na server
  /// TRVALE nedostaly (stejná množina jako [countNeodeslatelne]) — pro ikonu
  /// „vyžaduje pozornost" (`SyncPozornostIkona`). Dávky jsou vstup IOB ⇒
  /// odmítnutá dávka musí být vidět i mimo historii (DK11).
  Stream<int> watchPocetNeodeslatelnych() {
    final cnt = insulinDosesTable.localId.count();
    return (selectOnly(insulinDosesTable)
          ..addColumns([cnt])
          ..where(
            insulinDosesTable.syncStatus.isIn(
              const [stavOdmitnuto, stavSmazaniNedohledano],
            ),
          ))
        .map((row) => row.read(cnt) ?? 0)
        .watchSingle();
  }

  /// ⭐ V2a-M2 (M29, Q2f): uživatel dávku smazal. Tombstone: `isDeleted = true`
  /// (zmizí z historie, grafů i IOB — všechna čtení filtrují `isDeleted`),
  /// `syncStatus = 'deleted'` (smazání odejde při dalším syncu, i offline),
  /// ⛔ řádek ani `idempotencyKey` se nemažou — sken pera (V2a-M1) podle klíče
  /// pozná, že dávku nemá vzkřísit.
  Future<int> markDeletedLocally(int localId) {
    return (update(insulinDosesTable)..where((t) => t.localId.equals(localId)))
        .write(
      InsulinDosesTableCompanion(
        isDeleted: const Value(true),
        syncStatus: const Value(stavCekaSmazani),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// ⭐ V2a-M2 (M29): server smazání potvrdil (nebo dávku nemá) ⇒ tombstone
  /// přestane čekat. `isDeleted` zůstává `true`, klíč zůstává. [serverId]
  /// (když ho push dohledal) se naváže. Mění jen řádek, který pořád čeká na
  /// smazání.
  Future<int> finalizeDeleted({required String localUuid, int? serverId}) {
    return (update(insulinDosesTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.isDeleted.equals(true) &
                t.syncStatus.equals(stavCekaSmazani),
          ))
        .write(
      InsulinDosesTableCompanion(
        serverId: serverId != null ? Value(serverId) : const Value.absent(),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// ⭐ V2a-M2 (M05): server opravu odmítl, protože dávku má SMAZANOU
  /// (`dose_deleted`). Server je autorita pro smazání (stejně jako tombstone
  /// z change feedu, [markDeletedByServerId]) ⇒ lokálně taky smazat. Jen řádek,
  /// který pořád nese TUTÉŽ opravu (stav se mezitím nezměnil).
  Future<int> markDeletedFromServerIfPending({
    required String localUuid,
    required String expectedSyncStatus,
  }) {
    return (update(insulinDosesTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.syncStatus.equals(expectedSyncStatus),
          ))
        .write(
      InsulinDosesTableCompanion(
        isDeleted: const Value(true),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Recent rapid dose insulin names, newest first with duplicates removed.
  Future<List<String>> getRecentRapidInsulinNames({int limit = 500}) async {
    final rows = await (select(insulinDosesTable)
          ..where(
            (t) => t.isDeleted.equals(false) & t.insulinType.equals('rapid'),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .get();

    final seen = <String>{};
    final names = <String>[];
    for (final row in rows) {
      final name = row.insulinName.trim();
      if (name.isEmpty || seen.contains(name)) continue;
      seen.add(name);
      names.add(name);
    }
    return names;
  }

  /// Mark a dose as synced.
  Future<int> markSynced({
    required String localUuid,
    required int serverId,
  }) {
    return (update(insulinDosesTable)
          ..where((t) => t.localUuid.equals(localUuid)))
        .write(
      InsulinDosesTableCompanion(
        serverId: Value(serverId),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// M105: Update serverId on a locally-pushed dose that was matched by iKey.
  ///
  /// ⭐ V2a-M2 (M05): na `synced` se přepíná JEN nová dávka, kterou server ještě
  /// nikdy nepotvrdil (`pending` a `serverId == null`) — server ji prokazatelně
  /// má. Neodeslaná OPRAVA (`pending_update`, i legacy `pending` se `serverId`
  /// = už jednou potvrzená a pak upravená) ani neodeslané SMAZÁNÍ (`deleted`)
  /// ⛔ nesmí pullem „zmizet" — dřív tu pull přes idempotency_key přepnul
  /// opravu 8 → 3 U na `synced` a server zůstal na 8 U.
  Future<void> updateServerId(String localUuid, int serverId) {
    return transaction(() async {
      // Pořadí je závazné: stav se rozhoduje podle PŮVODNÍHO serverId.
      await (update(insulinDosesTable)
            ..where(
              (t) =>
                  t.localUuid.equals(localUuid) &
                  t.syncStatus.equals('pending') &
                  t.serverId.isNull(),
            ))
          .write(
        const InsulinDosesTableCompanion(
          syncStatus: Value('synced'),
        ),
      );
      await (update(insulinDosesTable)
            ..where((t) => t.localUuid.equals(localUuid)))
          .write(
        InsulinDosesTableCompanion(
          serverId: Value(serverId),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
    });
  }

  /// Find by server ID.
  Future<InsulinDoseRow?> findByServerId(int serverId) {
    return (select(insulinDosesTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Find by local UUID.
  Future<InsulinDoseRow?> findByLocalUuid(String localUuid) {
    return (select(insulinDosesTable)
          ..where((t) => t.localUuid.equals(localUuid))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Find by idempotency key (for NFC deduplication).
  Future<InsulinDoseRow?> findByIdempotencyKey(String key) {
    return (select(insulinDosesTable)
          ..where((t) => t.idempotencyKey.equals(key))
          ..limit(1))
        .getSingleOrNull();
  }

  /// #232b: najdi BLÍZKÝ duplikát dávky. NovoPen ukládá časy s ~1min přesností
  /// a mezi skeny jitterují VTEŘINY; když jitter přeskočí hranici minuty, změní
  /// se zaokrouhlený idempotency klíč (`serial:HH:MM:units`) → `findByIdempotencyKey`
  /// duplikát nechytí a vznikne 2. řádek. Stejné pero + částka + typ v okně
  /// [from,to] = fyzicky nemůže být 2. reálná dávka (nedá se tak rychle píchnout).
  /// Vrací 1. shodu nebo null.
  Future<InsulinDoseRow?> findNearDuplicate({
    required double amount,
    required String insulinType,
    required String penSerial,
    required DateTime from,
    required DateTime to,
  }) {
    return (select(insulinDosesTable)
          ..where((t) =>
              t.isDeleted.equals(false) &
              t.penSerial.equals(penSerial) &
              t.insulinType.equals(insulinType) &
              t.amount.equals(amount) &
              t.timestamp.isBiggerOrEqualValue(from) &
              t.timestamp.isSmallerOrEqualValue(to),)
          ..limit(1))
        .getSingleOrNull();
  }

  /// Update a dose.
  Future<bool> updateDose(InsulinDosesTableCompanion entry) {
    return update(insulinDosesTable).replace(entry);
  }

  /// M89: Watch all doses (non-deleted), for history page.
  Stream<List<InsulinDoseRow>> watchAll() {
    return (select(insulinDosesTable)
          ..where((t) => t.isDeleted.equals(false))
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .watch();
  }

  /// M89: Get doses for statistics (non-deleted, non-prime).
  Future<List<InsulinDoseRow>> getForStatistics({
    required DateTime from,
    required DateTime to,
  }) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.isPrime.equals(false) &
                t.timestamp.isBiggerOrEqualValue(from) &
                t.timestamp.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .get();
  }

  /// M89: Toggle isPrime flag on a dose.
  ///
  /// ⭐ V2a-M2 (M19): změna prostřiku je OPRAVA ⇒ `pending_update`, aby ji
  /// push poslal (`is_prime` + `update_existing`). Dřív zůstal stav beze změny
  /// a server se o prostřiku nedozvěděl.
  Future<void> setIsPrime({required int localId, required bool isPrime}) {
    return (update(insulinDosesTable)..where((t) => t.localId.equals(localId)))
        .write(
      InsulinDosesTableCompanion(
        isPrime: Value(isPrime),
        updatedAtLocal: Value(DateTime.now()),
        syncStatus: const Value(stavCekaOprava),
      ),
    );
  }

  /// 💉 PROSTŘIK-AUTO (29. 9. 2026): (od)značení prostřiku PRAVIDLEM pera —
  /// automaticky po skenu NFC, nebo „Vrátit" v hlášce po skenu.
  ///
  /// * Dávka, která ještě NIKDY neodešla (`pending`, bez `serverId`), zůstane
  ///   NOVOU dávkou ⇒ odejde v prvním pushi rovnou s `is_prime`.
  /// * Jinak jde změna jako OPRAVA `pending_update` — stejně jako ruční
  ///   přepínač v historii ([setIsPrime]; server `is_prime` na existující
  ///   dávce přepíše vždy a přepočítá IOB).
  ///
  /// Souběh s pushem v letu hlídá [markSyncedIfUnchanged] (porovnává i
  /// `isPrime`) ⇒ změna udělaná během letu požadavku se neztratí.
  /// Smazanou dávku nemění. Vrací počet změněných řádků (0 = nenalezena).
  Future<int> setIsPrimeByPenRule({
    required int localId,
    required bool isPrime,
  }) {
    return transaction(() async {
      final now = DateTime.now();
      final nova = await (update(insulinDosesTable)
            ..where(
              (t) =>
                  t.localId.equals(localId) &
                  t.isDeleted.equals(false) &
                  t.syncStatus.equals('pending') &
                  t.serverId.isNull(),
            ))
          .write(
        InsulinDosesTableCompanion(
          isPrime: Value(isPrime),
          updatedAtLocal: Value(now),
        ),
      );
      if (nova > 0) return nova;
      return (update(insulinDosesTable)
            ..where(
              (t) => t.localId.equals(localId) & t.isDeleted.equals(false),
            ))
          .write(
        InsulinDosesTableCompanion(
          isPrime: Value(isPrime),
          updatedAtLocal: Value(now),
          syncStatus: const Value(stavCekaOprava),
        ),
      );
    });
  }

  /// ⭐ U2-4 (7. 10. 2026): odkaz na přijatý návrh korekce (`bolus_suggestion_id`)
  /// na dávku z pera, která ještě NIKDY neodešla (`pending`, bez `serverId`,
  /// bez odkazu) ⇒ odejde v prvním pushi rovnou s ním (jako PROSTŘIK-AUTO).
  /// ⛔ Odeslaný řádek ani řádek s jiným odkazem nemění. Vrací počet
  /// změněných řádků (0 = nic).
  Future<int> nastavitNavrhNoveDavce({
    required String idempotencyKey,
    required int suggestionId,
  }) {
    return (update(insulinDosesTable)
          ..where(
            (t) =>
                t.idempotencyKey.equals(idempotencyKey) &
                t.isDeleted.equals(false) &
                t.syncStatus.equals('pending') &
                t.serverId.isNull() &
                t.bolusSuggestionId.isNull(),
          ))
        .write(
      InsulinDosesTableCompanion(
        bolusSuggestionId: Value(suggestionId),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// M89: Update dose fields (for edit dialog).
  ///
  /// ⭐ V2a-M2 (M05, Q2a): oprava jde do TRVALÉ fronty jako `pending_update`
  /// (dřív `pending` + jednorázový PATCH, který se offline ztratil). Push ji
  /// pošle s `update_existing: true` a potvrdí jen při `mutation_ack_version`.
  Future<void> updateDoseFields({
    required int localId,
    required double amount,
    required String insulinType,
    required DateTime timestamp,
    required bool isPrime,
  }) {
    return (update(insulinDosesTable)..where((t) => t.localId.equals(localId)))
        .write(
      InsulinDosesTableCompanion(
        amount: Value(amount),
        insulinType: Value(insulinType),
        timestamp: Value(timestamp),
        isPrime: Value(isPrime),
        updatedAtLocal: Value(DateTime.now()),
        syncStatus: const Value(stavCekaOprava),
      ),
    );
  }

  // ─── ⭐ M30 / Q4 A (V2b-M1): záměr ruční vazby dávka ↔ jídlo ve frontě ───
  //
  // Dřív ruční přiřazení bez signálu jen zapsalo lokální `mealEventId`
  // (u jídla bez `serverId` rovnou `null` = odpárování!), PATCH se zkusil
  // jednou a appka napsala „server bude aktualizován při synchronizaci" —
  // ⛔ nic ho ale neopakovalo a další pull vazbu přepsal serverovou.
  //
  // Teď se ZÁMĚR uloží do existující tabulky `sync_queue` (⛔ bez změny
  // schématu Drift): `entity_type = 'insulin_link'`, `entity_local_uuid` =
  // lokální UUID dávky, `operation` = `'link:<lokální UUID jídla>'` nebo
  // `'unlink'`. Sync ho odešle (`PATCH /insulin/doses/{id}/link`), až mají
  // dávka i jídlo serverové id; pull vazbu nevyřízeného záměru nepřepíše.

  /// `sync_queue.entity_type` záměru vazby dávky k jídlu.
  static const String frontaVazbaDavky = 'insulin_link';

  /// `sync_queue.operation`: odpárovat dávku od jídla.
  static const String zamerOdparovat = 'unlink';

  /// `sync_queue.operation`: přiřadit k jídlu — za prefixem je lokální UUID
  /// záznamu jídla (`meal_events.local_uuid`).
  static const String zamerPrefixPriradit = 'link:';

  /// Lokální UUID jídla ze záměru, nebo `null` = odpárovat.
  static String? jidloZeZameru(String operation) =>
      operation.startsWith(zamerPrefixPriradit)
          ? operation.substring(zamerPrefixPriradit.length)
          : null;

  /// Uloží záměr vazby [dose] ↔ jídlo ([mealEventLocalUuid], `null` =
  /// odpárovat) do fronty a hned ho promítne lokálně: `mealEventId` =
  /// [mealEventServerId] (serverové id jídla; když ho jídlo ještě nemá,
  /// `null` — dávka pak v historii ukazuje „čeká na odeslání").
  /// Novější záměr téže dávky nahradí starší (platí poslední volba).
  Future<void> ulozitZamerVazby({
    required InsulinDoseRow dose,
    required String? mealEventLocalUuid,
    required int? mealEventServerId,
  }) {
    final fronta = attachedDatabase.syncQueueTable;
    return transaction(() async {
      await (delete(fronta)
            ..where(
              (t) =>
                  t.entityType.equals(frontaVazbaDavky) &
                  t.entityLocalUuid.equals(dose.localUuid),
            ))
          .go();
      await into(fronta).insert(
        SyncQueueTableCompanion.insert(
          entityType: frontaVazbaDavky,
          entityLocalUuid: dose.localUuid,
          operation: mealEventLocalUuid == null
              ? zamerOdparovat
              : '$zamerPrefixPriradit$mealEventLocalUuid',
          createdAt: DateTime.now(),
        ),
      );
      await updateMealEventId(dose.localId, mealEventServerId);
    });
  }

  /// Nevyřízené záměry vazby (včetně trvale odmítnutých — ty se už
  /// neposílají, ale v historii zůstávají vidět).
  Future<List<SyncQueueRow>> getZameryVazby() {
    final fronta = attachedDatabase.syncQueueTable;
    return (select(fronta)
          ..where((t) => t.entityType.equals(frontaVazbaDavky))
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)]))
        .get();
  }

  /// Živě: lokální UUID dávky → stav nevyřízeného záměru (pro historii).
  Stream<Map<String, StavZameruVazby>> watchZameryVazby() {
    final fronta = attachedDatabase.syncQueueTable;
    return (select(fronta)
          ..where((t) => t.entityType.equals(frontaVazbaDavky)))
        .watch()
        .map(
          (rows) => <String, StavZameruVazby>{
            for (final r in rows) r.entityLocalUuid: stavZameru(r),
          },
        );
  }

  /// Stav záměru z řádku fronty.
  static StavZameruVazby stavZameru(SyncQueueRow r) {
    if (r.attempts >= SyncQueueDao.maxSyncAttempts) {
      return StavZameruVazby.odmitnuto;
    }
    return jidloZeZameru(r.operation) == null
        ? StavZameruVazby.cekaOdparovani
        : StavZameruVazby.cekaPrirazeni;
  }

  /// Má dávka AKTIVNÍ (ještě se posílající) záměr vazby? Pull pak
  /// `mealEventId` ⛔ nepřepíše. Trvale odmítnutý záměr pull nechrání —
  /// platí pak serverová vazba (záměr zůstává vidět jako odmítnutý).
  Future<bool> maZamerVazby(String doseLocalUuid) async {
    final fronta = attachedDatabase.syncQueueTable;
    final r = await (select(fronta)
          ..where(
            (t) =>
                t.entityType.equals(frontaVazbaDavky) &
                t.entityLocalUuid.equals(doseLocalUuid) &
                t.attempts.isSmallerThanValue(SyncQueueDao.maxSyncAttempts),
          )
          ..limit(1))
        .getSingleOrNull();
    return r != null;
  }

  /// Záměr [queueId] odešel (server vazbu přijal) ⇒ z fronty pryč a lokálně
  /// `mealEventId` = [mealEventServerId]. Když uživatel mezitím zadal NOVĚJŠÍ
  /// záměr (řádek [queueId] už neexistuje), ⛔ nic se nemění — novější čeká.
  /// Vrací `true`, když se záměr uzavřel.
  Future<bool> uzavritZamerVazby({
    required int queueId,
    required String doseLocalUuid,
    required int? mealEventServerId,
  }) {
    final fronta = attachedDatabase.syncQueueTable;
    return transaction(() async {
      final smazano =
          await (delete(fronta)..where((t) => t.id.equals(queueId))).go();
      if (smazano == 0) return false;
      await (update(insulinDosesTable)
            ..where((t) => t.localUuid.equals(doseLocalUuid)))
          .write(
        InsulinDosesTableCompanion(
          mealEventId: Value(mealEventServerId),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      return true;
    });
  }

  /// Sprint 10 D: write the server-assigned meal_event pairing back to the
  /// local row. Pass null to clear. Uses localId — idempotent.
  Future<int> updateMealEventId(int localId, int? mealEventId) {
    return (update(insulinDosesTable)..where((t) => t.localId.equals(localId)))
        .write(
      InsulinDosesTableCompanion(
        mealEventId: Value(mealEventId),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Sync-fix 2026-07: propagate a SERVER-side insulin_type / name / subtype
  /// correction back onto an already-synced local dose (e.g. a basal dose the
  /// server relabelled from 'rapid' to 'long'). Uses localId — idempotent.
  ///
  /// IMPORTANT: does NOT flip syncStatus to 'pending' (mirrors
  /// [updateMealEventId]/[updateServerId]) — this is a server→local refresh,
  /// so we must not re-push the server's own correction back. The caller is
  /// responsible for only invoking this on doses that are already 'synced'
  /// (i.e. have no pending local edits), so local un-synced changes are never
  /// clobbered.
  Future<int> updateTypeFields({
    required int localId,
    required String insulinType,
    required String insulinName,
    String? insulinSubtype,
    String? penSerial,
  }) {
    // ⭐ V2a-M2 (M05): pojistka i v SQL — mezi kontrolou volajícího a zápisem
    // mohl uživatel dávku opravit; jeho oprava vyhrává.
    return (update(insulinDosesTable)
          ..where(
            (t) => t.localId.equals(localId) & t.syncStatus.equals('synced'),
          ))
        .write(
      InsulinDosesTableCompanion(
        insulinType: Value(insulinType),
        insulinName: Value(insulinName),
        insulinSubtype: Value(insulinSubtype),
        penSerial: Value(penSerial),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Sprint 10 D: list rapid doses linked to a meal_event, in chronological
  /// order. Used by the history UI to render each bolus as a sub-tile under
  /// its meal. ``mealEventId`` is the LOCAL meal_events.local_id — not the
  /// server id.
  Future<List<InsulinDoseRow>> getByMealEventId(int mealEventId) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.mealEventId.equals(mealEventId) & t.isDeleted.equals(false),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.timestamp)]))
        .get();
  }

  /// Sprint 10 D: reactive variant for history page StreamBuilders.
  Stream<List<InsulinDoseRow>> watchByMealEventId(int mealEventId) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.mealEventId.equals(mealEventId) & t.isDeleted.equals(false),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.timestamp)]))
        .watch();
  }

  /// 💉 B7 (M2, 30. 9. 2026): dávky přiřazené k JAKÉMUKOLI z jídel
  /// [mealEventServerIds] (serverová id jídel, stejně jako
  /// [watchByMealEventId] v Deníku) — jeden dotaz pro celý výpis „Poslední
  /// záznamy" (součet dávek u řádku jídla). Prázdný seznam ⇒ prázdný výsledek.
  /// ⛔ Jen čtení pro zobrazení.
  Stream<List<InsulinDoseRow>> watchByMealEventIds(
    Iterable<int> mealEventServerIds,
  ) {
    final ids = mealEventServerIds.toSet().toList();
    if (ids.isEmpty) return Stream<List<InsulinDoseRow>>.value(const []);
    return (select(insulinDosesTable)
          ..where(
            (t) => t.mealEventId.isIn(ids) & t.isDeleted.equals(false),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.timestamp)]))
        .watch();
  }

  /// ⭐ B7 / A8 (2. 10. 2026): okno dávek pro IOB. Bez [hoursBack] =
  /// [IobCalculator.oknoMin] = max(DIA) aktivních parametrů uživatele
  /// (nikdy méně než 300 min). Dřív natvrdo 5 h — při DIA 6 h by mobil
  /// počítal jinak než server. [hoursBack] zůstává pro volající, kteří chtějí
  /// VĚDOMĚ jiné okno (např. 30 dní na obrazovce zápisu dávky).
  static Duration oknoIob({int? hoursBack}) => hoursBack != null
      ? Duration(hours: hoursBack)
      : Duration(minutes: IobCalculator.oknoMin);

  /// M119: Get recent doses for IOB calculation.
  /// Returns non-deleted doses from the IOB window ([oknoIob]).
  Future<List<InsulinDoseRow>> getRecentForIob({int? hoursBack}) {
    final since =
        DateTime.now().toUtc().subtract(oknoIob(hoursBack: hoursBack));
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.timestamp.isBiggerOrEqualValue(since),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .get();
  }

  /// GB-001 (2026-07): dávky za posledních [hoursBack] h, které JEŠTĚ NEJSOU
  /// na serveru — `syncStatus != 'synced'` (pokrývá 'pending' i
  /// 'pending_update', tj. i lokálně editované už-synced dávky, jejichž
  /// serverová kopie může být zastaralá). Z nich se počítá
  /// `client_unsynced_iob` = přesně ten inzulin, který server možná nevidí;
  /// bolus kalkulačka ho posílá jako "ledger digest", aby server mohl
  /// fail-closed degradovat návrh (guardrail G_iob_unsynced).
  /// Filtr zrcadlí [getRecentForIob] (isDeleted=false + časové okno).
  Future<List<InsulinDoseRow>> getUnsyncedRecentForIob({int? hoursBack}) {
    final since =
        DateTime.now().toUtc().subtract(oknoIob(hoursBack: hoursBack));
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.syncStatus.equals('synced').not() &
                t.timestamp.isBiggerOrEqualValue(since),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .get();
  }

  /// M119: Watch recent doses for reactive IOB updates.
  /// Emits new list whenever insulin_doses table changes.
  /// ⚠️ Okno ([oknoIob]) se počítá při přihlášení k odběru ⇒ po změně
  /// parametrů se musí odběr obnovit (dashboard poslouchá
  /// [IobCalculator.zmenaParametru]).
  Stream<List<InsulinDoseRow>> watchRecentForIob({int? hoursBack}) {
    final since =
        DateTime.now().toUtc().subtract(oknoIob(hoursBack: hoursBack));
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.timestamp.isBiggerOrEqualValue(since),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .watch();
  }

  /// 💡 RUN6-IOB-BOLUS (3. 11. 2026): nejnovější dávky RYCHLÉHO inzulinu pro
  /// řádek „poslední bolus před X h Y min" pod IOB. Stejný výběr jako
  /// `last_bolus_ago_s` ciferníku (backend `_newest_dose_age_seconds`,
  /// `insulin_type == "rapid"`): ⛔ smazané, ⛔ prostřik (`isPrime`).
  /// Podmínku „ne v budoucnu" (`timestamp <= now`) dělá zobrazení v okamžiku
  /// vykreslení — proto [limit] víc než 1 řádek.
  /// ⛔ Jen zobrazení: IOB ani výpočet dávky tenhle dotaz nečtou.
  Stream<List<InsulinDoseRow>> watchPosledniRychleDavky({int limit = 5}) {
    return (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.isPrime.equals(false) &
                t.insulinType.equals('rapid'),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .watch();
  }

  /// ⭐ B6 (medicínský audit 2026-10): sériové číslo pera poslední
  /// (nesmazané) dávky RYCHLÉHO inzulinu — „výchozí pero" pro krok „Na pero".
  /// `null` = žádná taková dávka z pera (ruční zápisy sériové číslo nemají).
  Future<String?> getLastRapidPenSerial() async {
    final row = await (select(insulinDosesTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.insulinType.equals('rapid') &
                t.penSerial.isNotNull(),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(1))
        .getSingleOrNull();
    final s = row?.penSerial?.trim();
    return (s == null || s.isEmpty) ? null : s;
  }

  /// M34: Count doses for a specific pen serial.
  Future<int> countByPenSerial(String penSerial) async {
    final result = await (select(insulinDosesTable)
          ..where((t) => t.penSerial.equals(penSerial)))
        .get();
    return result.length;
  }

  /// M34: Delete all doses for a specific pen serial. Returns count deleted.
  Future<int> deleteByPenSerial(String penSerial) {
    return (delete(insulinDosesTable)
          ..where((t) => t.penSerial.equals(penSerial)))
        .go();
  }

  /// GB-012 (S1): soft-delete a dose by SERVER id (tombstone from the v2 change
  /// feed). Idempotent — a no-op when the row isn't present locally
  /// (delete-if-exists). Sets isDeleted=true (drops it from history / charts /
  /// IOB — every query filters isDeleted=false) and syncStatus='synced' so it
  /// is never re-pushed. Returns rows affected (0 = not present locally).
  Future<int> markDeletedByServerId(int serverId) {
    return (update(insulinDosesTable)
          ..where((t) => t.serverId.equals(serverId)))
        .write(
      InsulinDosesTableCompanion(
        isDeleted: const Value(true),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// AUD7-006 (2026-07): tombstone FALLBACK for a dose THIS device batch-pushed
  /// that still carries serverId=0 — batch push doesn't return per-item ids, so
  /// the real server id is backfilled later from the change feed (see
  /// _pushInsulinDoses, which pushes idempotency_key, then markSynced(
  /// ...serverId:0); _upsertInsulinFromServer links it by idempotency_key). If
  /// the dose's tombstone arrives BEFORE that link happens,
  /// [markDeletedByServerId] matches nothing and the dose would wrongly stay
  /// active in IOB / history. This matches the row by its idempotency_key,
  /// LINKS [serverId] so a page replay short-circuits on
  /// [markDeletedByServerId], and soft-deletes it (isDeleted=true drops it from
  /// IOB / history / statistics — all reads filter isDeleted=false;
  /// syncStatus='synced' so it is never re-pushed). One atomic write. Returns
  /// rows affected (0 = no such local row → legitimate no-op).
  Future<int> markDeletedByIdempotencyKey({
    required String idempotencyKey,
    required int serverId,
  }) {
    return (update(insulinDosesTable)
          ..where((t) => t.idempotencyKey.equals(idempotencyKey)))
        .write(
      InsulinDosesTableCompanion(
        serverId: Value(serverId),
        isDeleted: const Value(true),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// GB-012 (S1): server-wins refresh of the mutable clinical fields on an
  /// already-synced dose (amount/timestamp/note/isPrime) + undelete. Mirrors
  /// [updateTypeFields] (which covers type/name/subtype/pen): does NOT flip
  /// syncStatus to 'pending' — a server→local refresh must not be re-pushed.
  /// The caller only invokes this on rows already 'synced' (no pending local
  /// edits), so user changes are never clobbered. Uses localId → idempotent.
  Future<int> refreshClinicalFieldsFromServer({
    required int localId,
    required double amount,
    required DateTime timestamp,
    String? note,
    required bool isPrime,
  }) {
    // ⭐ V2a-M2 (M05): server-wins jen pro `synced` — i v SQL, ne jen
    // u volajícího (neodeslaná oprava 8 → 3 U se nesmí přepsat zpět na 8 U).
    return (update(insulinDosesTable)
          ..where(
            (t) => t.localId.equals(localId) & t.syncStatus.equals('synced'),
          ))
        .write(
      InsulinDosesTableCompanion(
        amount: Value(amount),
        timestamp: Value(timestamp),
        note: Value(note),
        isPrime: Value(isPrime),
        isDeleted: const Value(false),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }
}
