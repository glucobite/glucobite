import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/glucose_readings_table.dart';

part 'glucose_reading_dao.g.dart';

@DriftAccessor(tables: [GlucoseReadingsTable])
class GlucoseReadingDao extends DatabaseAccessor<AppDatabase>
    with _$GlucoseReadingDaoMixin {
  GlucoseReadingDao(super.db);

  /// Watch recent readings (newest first).
  Stream<List<GlucoseReadingRow>> watchRecent({int limit = 200}) {
    return (select(glucoseReadingsTable)
          ..where((t) => t.isDeleted.equals(false))
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .watch();
  }

  /// Get readings in a time range (oldest first, for charts).
  Future<List<GlucoseReadingRow>> getByTimeRange({
    required DateTime from,
    required DateTime to,
  }) {
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.timestamp.isBiggerOrEqualValue(from) &
                t.timestamp.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.timestamp)]))
        .get();
  }

  /// Watch readings for last N hours (oldest first, for charts).
  Stream<List<GlucoseReadingRow>> watchLastHours(int hours) {
    final cutoff = DateTime.now().subtract(Duration(hours: hours));
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.timestamp.isBiggerOrEqualValue(cutoff),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.timestamp)]))
        .watch();
  }

  /// Insert a single reading. Returns localId.
  Future<int> insertReading(GlucoseReadingsTableCompanion entry) {
    return into(glucoseReadingsTable).insert(entry);
  }

  /// M89: Convenience insert (used by manual glucose entry).
  Future<int> insert(GlucoseReadingsTableCompanion entry) {
    return into(glucoseReadingsTable).insert(entry);
  }

  /// Insert a batch of readings.
  Future<void> insertBatch(List<GlucoseReadingsTableCompanion> entries) {
    return batch((b) {
      b.insertAll(glucoseReadingsTable, entries);
    });
  }

  /// Get pending readings for sync push.
  ///
  /// [bezZdroju] — NEW22 (O2, 26. 9. 2026): řádky s těmito `source` se do
  /// pushe nevyberou (zrušený most Juggluco; server zdroj nezná). Filtr je
  /// v dotazu, ne až po načtení, aby staré řádky nezabraly [limit] a
  /// nevytlačily nové glykémie. Řádky v DB zůstávají beze změny.
  Future<List<GlucoseReadingRow>> getPending({
    int limit = 500,
    Set<String> bezZdroju = const <String>{},
  }) {
    return (select(glucoseReadingsTable)
          ..where((t) {
            final zaklad =
                t.isDeleted.equals(false) & t.syncStatus.equals('pending');
            return bezZdroju.isEmpty
                ? zaklad
                : zaklad & t.source.isNotIn(bezZdroju);
          })
          ..orderBy([(t) => OrderingTerm.asc(t.createdAtLocal)])
          ..limit(limit))
        .get();
  }

  /// ⭐ PA-P1 (O138 B, 27. 9. 2026): server hodnotu TRVALE odmítl
  /// (`rejected_items[].permanent == true` — hodnota mimo rozsah, rozbité
  /// hodiny o dny napřed, vadný záznam) ⇒ už ji neposílat dokola. Řádek
  /// ⛔ NEMIZÍ (zůstává v telefonu) a ukazuje se v ikoně „vyžaduje
  /// pozornost" ([watchPocetOdmitnutych], DK11). [getPending] ho nevybere.
  static const String stavOdmitnuto = 'rejected';

  /// Označí hodnotu jako trvale odmítnutou — jen když pořád čeká na
  /// odeslání (`pending`, nesmazaná). Vrací počet změněných řádků (0/1).
  Future<int> markRejectedIfPending(String localUuid) {
    return (update(glucoseReadingsTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.isDeleted.equals(false) &
                t.syncStatus.equals('pending'),
          ))
        .write(
      GlucoseReadingsTableCompanion(
        syncStatus: const Value(stavOdmitnuto),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// ⭐ PA-P1: živý počet trvale odmítnutých (nesmazaných) hodnot — pro
  /// ikonu „vyžaduje pozornost" (`SyncPozornostIkona`).
  Stream<int> watchPocetOdmitnutych() {
    final cnt = glucoseReadingsTable.localId.count();
    return (selectOnly(glucoseReadingsTable)
          ..addColumns([cnt])
          ..where(
            glucoseReadingsTable.isDeleted.equals(false) &
                glucoseReadingsTable.syncStatus.equals(stavOdmitnuto),
          ))
        .map((row) => row.read(cnt) ?? 0)
        .watchSingle();
  }

  /// ⭐ U15 / B6 B (majitel 19. 10. 2026): klíče trvale odmítnutých
  /// (nesmazaných) hodnot pro „Beru na vědomí" — `localUuid@ms`, kde `ms`
  /// = `updatedAtLocal` (nastaví ho [markRejectedIfPending]). Hodnota, která
  /// se po úpravě odmítne ZNOVU, dostane nový klíč ⇒ ⚠ se ukáže znovu
  /// (Drift ukládá čas na sekundy — nové odmítnutí téže hodnoty ve STEJNÉ
  /// sekundě jako předchozí by se nepoznalo; prakticky nenastane).
  /// ⛔ Jen čtení; řádky se nemažou ani nemění.
  Stream<List<String>> watchKliceOdmitnutych() {
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.syncStatus.equals(stavOdmitnuto),
          ))
        .watch()
        .map(
          (rows) => <String>[
            for (final r in rows) klicOdmitnuti(r.localUuid, r.updatedAtLocal),
          ],
        );
  }

  /// `localUuid@updatedAtLocal(ms)` — viz [watchKliceOdmitnutych].
  static String klicOdmitnuti(String localUuid, DateTime updatedAtLocal) =>
      '$localUuid@${updatedAtLocal.millisecondsSinceEpoch}';

  /// Mark a reading as synced.
  ///
  /// ⭐ RUN8 B11 (5. 11. 2026): čekající ÚPRAVA / SMAZÁNÍ ruční glykémie
  /// ([stavCekaOprava] / [stavCekaSmazani]) se ⛔ nepřepíše na `synced` —
  /// souběh „POST založení v letu + mezitím úprava / smazání v Deníku“ by
  /// jinak změnu potichu zahodil (DK11). U takového řádku se jen propojí
  /// [serverId]; změna odejde dalším syncem.
  Future<int> markSynced({
    required String localUuid,
    required int serverId,
  }) {
    return transaction(() async {
      final n = await (update(glucoseReadingsTable)
            ..where(
              (t) =>
                  t.localUuid.equals(localUuid) &
                  t.syncStatus.isNotIn(_cekajiciZmenyRucni),
            ))
          .write(
        GlucoseReadingsTableCompanion(
          serverId: Value(serverId),
          syncStatus: const Value('synced'),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      final m = await (update(glucoseReadingsTable)
            ..where(
              (t) =>
                  t.localUuid.equals(localUuid) &
                  t.syncStatus.isIn(_cekajiciZmenyRucni),
            ))
          .write(GlucoseReadingsTableCompanion(serverId: Value(serverId)));
      return n + m;
    });
  }

  // ── ⭐ RUN8 B11 (5. 11. 2026): úprava a smazání RUČNÍ glykémie ──────────
  //
  // Majitel 5. 11. 2026: *„udělej rovnou v run8“* (B11). Jen `source ==
  // 'manual'` (glukometr), ⛔ CGM ze senzoru, ⛔ kalibrace. Změna jde do
  // TRVALÉ fronty (sync ji odešle, i když je teď bez signálu):
  //   * úprava ⇒ [stavCekaOprava] (`PATCH …/manual/{localUuid}`),
  //   * smazání ⇒ `isDeleted` + [stavCekaSmazani] (`DELETE …`).
  // ⛔ Výpočet dávky se tu nevolá; uložené návrhy se zpětně nepřepočítávají.

  /// Ruční úprava čeká na odeslání (stejné slovo jako u dávek).
  static const String stavCekaOprava = 'pending_update';

  /// Ruční smazání čeká na odeslání (stejné slovo jako u jídel / dávek).
  static const String stavCekaSmazani = 'deleted';

  static const List<String> _cekajiciZmenyRucni = <String>[
    stavCekaOprava,
    stavCekaSmazani,
  ];

  Expression<bool> _jeUpravitelnaRucni($GlucoseReadingsTableTable t) =>
      t.source.equals(zdrojRucni) &
      t.isCalibration.equals(false) &
      t.isDeleted.equals(false);

  Future<GlucoseReadingRow?> _upravitelnaRucni(String localUuid) =>
      (select(glucoseReadingsTable)
            ..where(
              (t) => t.localUuid.equals(localUuid) & _jeUpravitelnaRucni(t),
            )
            ..limit(1))
          .getSingleOrNull();

  /// Upraví hodnotu RUČNÍ glykémie. `false` = záznam není ruční / neexistuje
  /// / je smazaný (⛔ nic se nezměnilo). Trvale odmítnutá hodnota se pošle
  /// znovu jako nová (`pending`), jinak jde úprava do fronty jako
  /// [stavCekaOprava] (i u ještě neodeslané — souběh s POSTem v letu; server,
  /// který záznam nezná, vrátí 404 ⇒ sync ho pošle jako nový).
  Future<bool> upravitRucni({
    required String localUuid,
    required double hodnota,
  }) {
    return transaction(() async {
      final r = await _upravitelnaRucni(localUuid);
      if (r == null) return false;
      final stav = r.syncStatus == stavOdmitnuto ? 'pending' : stavCekaOprava;
      final n = await (update(glucoseReadingsTable)
            ..where((t) => t.localId.equals(r.localId)))
          .write(
        GlucoseReadingsTableCompanion(
          value: Value(hodnota),
          syncStatus: Value(stav),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      return n > 0;
    });
  }

  /// Smaže RUČNÍ glykémii (měkce: `isDeleted`). `false` = není ruční /
  /// neexistuje / už smazaná. Hodnota, kterou server trvale odmítl (nikdy ji
  /// nepřijal), se nikam neposílá (`synced`); ostatní ⇒ [stavCekaSmazani].
  Future<bool> smazatRucni(String localUuid) {
    return transaction(() async {
      final r = await _upravitelnaRucni(localUuid);
      if (r == null) return false;
      final stav = r.syncStatus == stavOdmitnuto ? 'synced' : stavCekaSmazani;
      final n = await (update(glucoseReadingsTable)
            ..where((t) => t.localId.equals(r.localId)))
          .write(
        GlucoseReadingsTableCompanion(
          isDeleted: const Value(true),
          syncStatus: Value(stav),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      return n > 0;
    });
  }

  /// Ruční glykémie s neodeslanou úpravou.
  Future<List<GlucoseReadingRow>> getRucniCekajiciOprava({int limit = 200}) {
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.source.equals(zdrojRucni) &
                t.isDeleted.equals(false) &
                t.syncStatus.equals(stavCekaOprava),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.updatedAtLocal)])
          ..limit(limit))
        .get();
  }

  /// Ruční glykémie s neodeslaným smazáním.
  Future<List<GlucoseReadingRow>> getRucniCekajiciSmazani({int limit = 200}) {
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.source.equals(zdrojRucni) &
                t.isDeleted.equals(true) &
                t.syncStatus.equals(stavCekaSmazani),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.updatedAtLocal)])
          ..limit(limit))
        .get();
  }

  /// Server úpravu přijal ⇒ `synced` — „compare-and-set“: jen když se
  /// hodnota od odeslání ([odeslano]) nezměnila (úprava během letu počká).
  Future<bool> potvrditOdeslaniUpravy(GlucoseReadingRow odeslano) async {
    final n = await (update(glucoseReadingsTable)
          ..where(
            (t) =>
                t.localUuid.equals(odeslano.localUuid) &
                t.syncStatus.equals(stavCekaOprava) &
                t.isDeleted.equals(false) &
                t.value.equals(odeslano.value),
          ))
        .write(
      const GlucoseReadingsTableCompanion(syncStatus: Value('synced')),
    );
    return n > 0;
  }

  /// Server záznam nezná (404) ⇒ poslat ho jako NOVÝ (s aktuální hodnotou).
  Future<int> vratitNaZalozeni(String localUuid) {
    return (update(glucoseReadingsTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.syncStatus.equals(stavCekaOprava) &
                t.isDeleted.equals(false),
          ))
        .write(
      const GlucoseReadingsTableCompanion(syncStatus: Value('pending')),
    );
  }

  /// Smazání odešlo (nebo ho server nezná) ⇒ hotovo (`synced`, zůstává
  /// smazané).
  Future<int> potvrditSmazani(String localUuid) {
    return (update(glucoseReadingsTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.isDeleted.equals(true) &
                t.syncStatus.equals(stavCekaSmazani),
          ))
        .write(
      const GlucoseReadingsTableCompanion(syncStatus: Value('synced')),
    );
  }

  /// Úprava se neuložila — na serveru byl záznam mezitím SMAZÁN (409,
  /// třeba z jiného telefonu) ⇒ smazání přijmout (⛔ vzkříšení).
  Future<int> prijmoutSmazaniZeServeru(String localUuid) {
    return (update(glucoseReadingsTable)
          ..where((t) => t.localUuid.equals(localUuid)))
        .write(
      GlucoseReadingsTableCompanion(
        isDeleted: const Value(true),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Server změnu trvale odmítl (např. záznam není ruční) ⇒ přestat posílat
  /// (zůstává v telefonu, DK11).
  Future<int> oznacitZmenuOdmitnutou(String localUuid) {
    return (update(glucoseReadingsTable)
          ..where(
            (t) =>
                t.localUuid.equals(localUuid) &
                t.syncStatus.isIn(_cekajiciZmenyRucni),
          ))
        .write(
      GlucoseReadingsTableCompanion(
        syncStatus: const Value(stavOdmitnuto),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Find by server ID.
  Future<GlucoseReadingRow?> findByServerId(int serverId) {
    return (select(glucoseReadingsTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Find by local UUID.
  Future<GlucoseReadingRow?> findByLocalUuid(String localUuid) {
    return (select(glucoseReadingsTable)
          ..where((t) => t.localUuid.equals(localUuid))
          ..limit(1))
        .getSingleOrNull();
  }

  /// M88: Get the most recent reading (by timestamp), BEZ ohledu na zdroj.
  ///
  /// ⚠️ 2026-08-25: tohle je „přišlo vůbec něco?", NE „aktuální glykémie".
  /// Pro zobrazovanou / do kalkulačky vstupující hodnotu použij
  /// [getRecentForArbitration] + `CgmSourceSelector.select` — jinak obejdeš
  /// uživatelovu prioritu zdroje a hodnota začne poskakovat mezi senzory.
  /// Zbylá legitimní použití: detekce mezer v datech a backfill (tam se ptáme
  /// „máme jakákoli data?", a preference by tam byla škodlivá).
  Future<GlucoseReadingRow?> getLastReading() {
    return (select(glucoseReadingsTable)
          ..where((t) => t.isDeleted.equals(false))
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(1))
        .getSingleOrNull();
  }

  /// 2026-08-25: čerstvá SENZOROVÁ čtení, ze kterých se vybírá „aktuální
  /// glykémie" (`CgmSourceSelector.select`).
  ///
  /// Okno musí být pohodlně větší než nejřidší kadence zdroje (Dexcom ~5 min)
  /// i než práh čerstvosti (15 min), aby pomalejší senzor vůbec byl mezi
  /// kandidáty. Jeden krátký dotaz s limitem — CGM cesta se nesmí zpozdit.
  ///
  /// Kalibrace se NEfiltrují v SQL, ale až v selektoru (`isCalibration`), aby
  /// zůstal jediný popis toho, co je platný kandidát.
  Future<List<GlucoseReadingRow>> getRecentForArbitration({
    Duration lookback = const Duration(minutes: 45),
    int limit = 200,
  }) {
    final cutoff = DateTime.now().subtract(lookback);
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.timestamp.isBiggerOrEqualValue(cutoff),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .get();
  }

  /// M88: Check if a reading exists at the given timestamp (for deduplication).
  Future<bool> existsByTimestamp(DateTime timestamp) async {
    final count = await (selectOnly(glucoseReadingsTable)
          ..addColumns([glucoseReadingsTable.localId.count()])
          ..where(glucoseReadingsTable.timestamp.equals(timestamp)))
        .map((row) => row.read(glucoseReadingsTable.localId.count()))
        .getSingle();
    return (count ?? 0) > 0;
  }

  /// Dexcom (2026-07): SOURCE-AWARE varianta [existsByTimestamp].
  ///
  /// [existsByTimestamp] je source-AGNOSTICKÁ → Dexcom čtení na stejném
  /// timestampu jako Libre by se zahodilo. Tato varianta deduplikuje jen v
  /// rámci TÉHOŽ zdroje, takže Libre + Dexcom paralelní čtení oba přežijí.
  /// LLU dál používá source-agnostickou [existsByTimestamp] (beze změny).
  Future<bool> existsByTimestampAndSource(
      DateTime timestamp, String source,) async {
    final count = await (selectOnly(glucoseReadingsTable)
          ..addColumns([glucoseReadingsTable.localId.count()])
          ..where(
            glucoseReadingsTable.timestamp.equals(timestamp) &
                glucoseReadingsTable.source.equals(source),
          ))
        .map((row) => row.read(glucoseReadingsTable.localId.count()))
        .getSingle();
    return (count ?? 0) > 0;
  }

  /// Dexcom detail (#189): posledních [limit] čtení daného zdroje (nejnovější
  /// první). Read-only, ADITIVNÍ — nemění žádný existující dotaz. Slouží
  /// mini-historii Dexcom detail obrazovky (source='dexcom_share'); funguje pro
  /// libovolný zdroj. isDeleted=false drží konzistenci s ostatními čteními.
  Future<List<GlucoseReadingRow>> getRecentBySource(
    String source, {
    int limit = 12,
  }) {
    return (select(glucoseReadingsTable)
          ..where(
            (t) => t.isDeleted.equals(false) & t.source.equals(source),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .get();
  }

  /// Zdroj ručně zapsané glykémie (glukometr) — `ManualGlucoseEntryPage`.
  static const String zdrojRucni = 'manual';

  /// ⭐ U3-1 (8. 10. 2026): RUČNÍ glykémie (glukometr) v rozsahu — pro
  /// Deník (jen zobrazení). Jen `source == 'manual'`, nesmazané, ⛔ bez
  /// kalibračních bodů (`isCalibration`) a ⛔ bez senzorových (CGM) čtení
  /// — ta by Deník zaplavila (stovky denně). Nejnovější první.
  /// Read-only, ADITIVNÍ — žádný existující dotaz se nemění.
  Future<List<GlucoseReadingRow>> getManualByTimeRange({
    required DateTime from,
    required DateTime to,
  }) {
    return (select(glucoseReadingsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.isCalibration.equals(false) &
                t.source.equals(zdrojRucni) &
                t.timestamp.isBiggerOrEqualValue(from) &
                t.timestamp.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)]))
        .get();
  }

  /// Update a reading.
  Future<bool> updateReading(GlucoseReadingsTableCompanion entry) {
    return update(glucoseReadingsTable).replace(entry);
  }

  /// GB-012 (S1): soft-delete a reading by SERVER id (tombstone from the v2
  /// change feed). Idempotent — a no-op when the row isn't present locally
  /// (delete-if-exists). Sets isDeleted=true so it disappears from history /
  /// charts (every query filters isDeleted=false) and syncStatus='synced' so it
  /// is never re-pushed. Returns rows affected (0 = not present locally).
  Future<int> markDeletedByServerId(int serverId) {
    return (update(glucoseReadingsTable)
          ..where((t) => t.serverId.equals(serverId)))
        .write(
      GlucoseReadingsTableCompanion(
        isDeleted: const Value(true),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// AUD7-006 (2026-07): tombstone FALLBACK for a reading THIS device
  /// batch-pushed that still carries serverId=0 — batch push doesn't return
  /// per-item ids, so the real server id is backfilled later from the change
  /// feed (see _pushGlucoseReadings, which pushes idempotency_key == localUuid,
  /// then markSynced(...serverId:0)). If the reading's tombstone arrives BEFORE
  /// that link happens, [markDeletedByServerId] matches nothing and the row
  /// would wrongly stay active in IOB / history. This matches the row by its
  /// idempotency_key (== localUuid for glucose), LINKS [serverId] so a page
  /// replay short-circuits on [markDeletedByServerId], and soft-deletes it
  /// (isDeleted=true drops it from every query — all reads filter
  /// isDeleted=false; syncStatus='synced' so it is never re-pushed). One atomic
  /// write. Returns rows affected (0 = no such local row → legitimate no-op).
  Future<int> markDeletedByLocalUuid({
    required String localUuid,
    required int serverId,
  }) {
    return (update(glucoseReadingsTable)
          ..where((t) => t.localUuid.equals(localUuid)))
        .write(
      GlucoseReadingsTableCompanion(
        serverId: Value(serverId),
        isDeleted: const Value(true),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// GB-012 (S1): server-wins refresh of a reading already stored locally
  /// (matched by SERVER id) — used when the v2 change feed carries an EDIT to a
  /// reading we already have. Also clears isDeleted (undelete) so a restored
  /// row reappears. The caller gates on syncStatus=='synced' so un-pushed local
  /// edits are never clobbered. Does NOT flip syncStatus to 'pending' — this is
  /// a server→local refresh; re-pushing the server's own value would be wrong.
  /// Returns rows affected.
  Future<int> applyServerEditByServerId({
    required int serverId,
    required double value,
    required DateTime timestamp,
    required String source,
    String? sensorSerial,
    int? rawValue,
    bool isCalibration = false,
  }) {
    return (update(glucoseReadingsTable)
          ..where((t) => t.serverId.equals(serverId)))
        .write(
      GlucoseReadingsTableCompanion(
        value: Value(value),
        timestamp: Value(timestamp),
        source: Value(source),
        sensorSerial: Value(sensorSerial),
        rawValue: Value(rawValue),
        isCalibration: Value(isCalibration),
        isDeleted: const Value(false),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }
}
