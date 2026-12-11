import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart' show MissingPluginException;
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/db_encryption_service.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart'; // ZK-4
import 'package:mobile/core/services/syai/syai_do_db.dart'
    show prevedFrontuSyaiPredPrepnutim; // ZK-4
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_category_dao.dart';
import 'package:mobile/data/local/dao/meal_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/local/dao/food_cache_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/local/dao/app_event_log_dao.dart'; // F4
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/local/tables/blood_pressure_table.dart';
import 'package:mobile/data/local/tables/hba1c_table.dart';
import 'package:mobile/data/local/tables/weight_table.dart';
import 'package:mobile/data/local/tables/public_foods_cache_table.dart';
import 'package:mobile/data/local/tables/glucose_readings_table.dart';
import 'package:mobile/data/local/tables/insulin_doses_table.dart';
import 'package:mobile/data/local/tables/meal_categories_table.dart';
import 'package:mobile/data/local/tables/meal_events_table.dart';
import 'package:mobile/data/local/tables/meals_table.dart';
import 'package:mobile/data/local/tables/rescue_events_table.dart';
import 'package:mobile/data/local/tables/app_event_logs_table.dart'; // F4
import 'package:mobile/data/local/tables/sync_queue_table.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqlcipher_flutter_libs/sqlcipher_flutter_libs.dart';
import 'package:sqlite3/open.dart';
import 'package:sqlite3/sqlite3.dart' as sqlite;

part 'app_database.g.dart';

@DriftDatabase(
  tables: [
    MealCategoriesTable,
    MealsTable,
    MealEventsTable,
    SyncQueueTable,
    GlucoseReadingsTable,
    InsulinDosesTable,
    RescueEventsTable, // M257b
    BloodPressureTable, // M295
    Hba1cTable, // PHASE 2
    WeightTable, // PHASE 2
    PublicFoodsCacheTable, // M307b
    AppEventLogsTable, // F4 (logging feature)
  ],
  daos: [
    MealCategoryDao,
    MealDao,
    MealEventDao,
    SyncQueueDao,
    GlucoseReadingDao,
    InsulinDoseDao,
    RescueEventDao, // M257b
    BloodPressureDao, // M295
    Hba1cDao, // PHASE 2
    WeightDao, // PHASE 2
    FoodCacheDao, // M307b
    AppEventLogDao, // F4 (logging feature)
  ],
)
class AppDatabase extends _$AppDatabase {
  AppDatabase() : super(_openConnection());

  AppDatabase.forTesting(super.e);

  @override
  // v14 (T2-C): makra v katalogu + snímek výživy.
  // v15 (vlna „Tvůj server" §3.7 c3, O-6): SAMOSTATNÁ tabulka karantény
  // neodeslaných záznamů [kTabulkaKaranteny] — ⛔ žádná změna živých tabulek.
  @override
  int get schemaVersion => 15;

  @override
  MigrationStrategy get migration => MigrationStrategy(
        onCreate: (m) async {
          await m.createAll();
          // ⭐ v15: karanténa je surová SQL tabulka (bez build_runneru) —
          // drift ji nezná, takže ji `createAll` nezaloží.
          await customStatement(kSqlTabulkaKaranteny);
        },
        onUpgrade: (m, from, to) async {
          // ⭐ M11 (V4-F1, audit 2026-09-23): KAŽDÝ `addColumn` jde přes
          // [_pridatSloupecPokudChybi]. `createTable` níž vytváří tabulku
          // v AKTUÁLNÍM tvaru (i se sloupci pozdějších verzí) ⇒ upgrade ze
          // staré DB (v1–v4) pak padal na „duplicate column name: is_prime"
          // ⇒ DB se neotevřela ⇒ appka bez dat i bez alarmů. `createTable`
          // je v driftu `CREATE TABLE IF NOT EXISTS` ⇒ tam kontrola netřeba.
          // ⛔ Schéma ani `schemaVersion` se tím NEMĚNÍ (build_runner netřeba),
          // ⛔ DB se nikdy nemaže.
          if (from < 2) {
            // M9+M10: add glucose_readings and insulin_doses tables.
            await m.createTable(glucoseReadingsTable);
            await m.createTable(insulinDosesTable);
          }
          if (from < 3) {
            // M89: add is_prime column to insulin_doses.
            await _pridatSloupecPokudChybi(
              m,
              insulinDosesTable,
              insulinDosesTable.isPrime,
            );
          }
          if (from < 4) {
            // M236c: add insulin_subtype column to insulin_doses.
            await _pridatSloupecPokudChybi(
              m,
              insulinDosesTable,
              insulinDosesTable.insulinSubtype,
            );
          }
          if (from < 5) {
            // M257b: add rescue_events table.
            await m.createTable(rescueEventsTable);
          }
          if (from < 6) {
            // M281: add carbs_grams column to meals.
            await _pridatSloupecPokudChybi(
              m,
              mealsTable,
              mealsTable.carbsGrams,
            );
          }
          if (from < 7) {
            // M295: add blood_pressure_readings table.
            await m.createTable(bloodPressureTable);
          }
          if (from < 8) {
            // M307b: add public_foods_cache table.
            await m.createTable(publicFoodsCacheTable);
          }
          if (from < 9) {
            // Sprint 10 D: add meal_event_id column to insulin_doses so
            // the history UI can render linked doses under their meal.
            await _pridatSloupecPokudChybi(
              m,
              insulinDosesTable,
              insulinDosesTable.mealEventId,
            );
          }
          if (from < 10) {
            // PHASE 2: add hba1c_readings + weight_readings tables.
            await m.createTable(hba1cTable);
            await m.createTable(weightTable);
          }
          if (from < 11) {
            // F1 (logging feature): link dose → bolus suggestion (server FK).
            await _pridatSloupecPokudChybi(
              m,
              insulinDosesTable,
              insulinDosesTable.bolusSuggestionId,
            );
            // F4 (logging feature): generic app-event log table.
            await m.createTable(appEventLogsTable);
          }
          if (from < 12) {
            // is_prime backfill: staré „průtok pera" dávky nebyly na serveru
            // (routing bug — mobil pushuje /insulin/doses/, ne /sync/push). Re-queue
            // je → znovu se pushnou s is_prime → opravený server je updatuje.
            // Jen data (žádná schema změna) → build_runner NETŘEBA.
            await customStatement(
              "UPDATE insulin_doses SET sync_status = 'pending' "
              'WHERE is_prime = 1 AND is_deleted = 0',
            );
          }
          if (from < 13) {
            // Léčba hypoglykémie v GRAMECH (server migrace 0071).
            //
            // ⚠️ HISTORIE SE NEPŘEPISUJE. Přidáváme jen NULLABLE sloupce:
            // stávající řádky („kostky"/„lzicky" + amount) zůstávají bit po
            // bitu stejné a `sync_status` se NEMĚNÍ (žádné re-queue → žádný
            // push, který by mohl přepsat serverovou historii). Gramy k nim
            // dopočítá server (`carbs_source='estimated'`) a doručí je
            // běžným pullem. Kdybychom je dopočítali lokálně, měli bychom
            // dvě různá čísla pro tentýž záznam.
            await _pridatSloupecPokudChybi(
              m,
              rescueEventsTable,
              rescueEventsTable.carbsGrams,
            );
            await _pridatSloupecPokudChybi(
              m,
              rescueEventsTable,
              rescueEventsTable.carbsSource,
            );
            await _pridatSloupecPokudChybi(
              m,
              rescueEventsTable,
              rescueEventsTable.carbType,
            );
            await _pridatSloupecPokudChybi(
              m,
              rescueEventsTable,
              rescueEventsTable.rescueItemKey,
            );
          }
          if (from < 14) {
            // ⭐ T2-C (T1-09 / O4a A / O4b A / T1-11, server migrace 0095).
            //
            // ⚠️ JEN PŘIDÁVÁME NULLABLE SLOUPCE, bez defaultu a bez dopočtu:
            // stávající řádky zůstávají bit po bitu stejné, `sync_status` se
            // NEMĚNÍ (žádné re-queue ⇒ žádný push, který by přepsal server).
            // Chybějící makra = `null` = „nevím" (⛔ nikdy 0). Historické
            // záznamy jídel snímek nemají — ⛔ nedopočítáváme ho z dnešního
            // katalogu (vymýšleli bychom historii, O4b).
            for (final sloupec in [
              mealsTable.kcal,
              mealsTable.proteinG,
              mealsTable.fatG,
              mealsTable.fiberG,
              mealsTable.portionGrams,
              mealsTable.source,
            ]) {
              await _pridatSloupecPokudChybi(m, mealsTable, sloupec);
            }
            for (final sloupec in [
              mealEventsTable.nutritionCarbsG,
              mealEventsTable.nutritionKcal,
              mealEventsTable.nutritionProteinG,
              mealEventsTable.nutritionFatG,
              mealEventsTable.nutritionFiberG,
            ]) {
              await _pridatSloupecPokudChybi(m, mealEventsTable, sloupec);
            }
            await _pridatSloupecPokudChybi(
              m,
              publicFoodsCacheTable,
              publicFoodsCacheTable.fiberPer100g,
            );
          }
          if (from < 15) {
            // ⭐ Vlna „Tvůj server" (§3.7 c3, O-6, 27. 10. 2026): karanténa
            // neodeslaných záznamů ze STARÉHO serveru = NOVÁ samostatná
            // tabulka. ⛔ Živé tabulky (glykémie, dávky, jídla…) ani jejich
            // filtry se NEMĚNÍ — IOB, alarmy, graf i sync karanténu nevidí.
            // `CREATE TABLE IF NOT EXISTS` ⇒ napůl doběhlý upgrade nespadne.
            // Návrat jen vpřed (Android verzi nesníží; 1.37.1).
            await customStatement(kSqlTabulkaKaranteny);
          }
        },
        beforeOpen: (details) async {
          // GB-012 (S1): index server_id on the three change-feed tables.
          // `findByServerId` is called PER ITEM while consuming the v2 change
          // feed (glucose/insulin/meal_events); on a fresh-phone full-history
          // pull that would be O(N^2) without an index. IF NOT EXISTS → safe to
          // run on every open (idempotent), so no schemaVersion bump and no
          // build_runner needed (raw runtime SQL, like the v12 data migration).
          // Also speeds up the legacy per-entity pulls (same lookup). Column
          // name is snake_case of `serverId` = server_id.
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_glucose_readings_server_id '
            'ON glucose_readings (server_id)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_insulin_doses_server_id '
            'ON insulin_doses (server_id)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_meal_events_server_id '
            'ON meal_events (server_id)',
          );

          // [PERF 2026-07] Sonda DBPERF ukázala, že čtecí/dedup dotazy filtrují
          // a řadí podle `timestamp` / `is_deleted` / `sync_status` / `event_time`
          // — na těch ale NEBYL index → každý dotaz = full-table scan, a se
          // SQLCipherem se každá projetá stránka dešifruje (~100 ms místo ~2 ms).
          // Tyhle indexy pokrývají: okno grafu (is_deleted+timestamp), dedup
          // čtení (timestamp+source), výběr pending pro sync (sync_status),
          // historii dávek/jídel a filtr aktivních jídel v katalogu. Stejný
          // vzor jako server_id indexy výše: IF NOT EXISTS = idempotentní na
          // každém open, žádný bump `schemaVersion`, build_runner NETŘEBA.
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_gr_deleted_ts '
            'ON glucose_readings (is_deleted, timestamp)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_gr_ts_source '
            'ON glucose_readings (timestamp, source)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_gr_sync '
            'ON glucose_readings (sync_status)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_id_deleted_ts '
            'ON insulin_doses (is_deleted, timestamp)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_id_sync '
            'ON insulin_doses (sync_status)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_me_deleted_evt '
            'ON meal_events (is_deleted, event_time)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_me_sync '
            'ON meal_events (sync_status)',
          );
          await customStatement(
            'CREATE INDEX IF NOT EXISTS idx_meals_active '
            'ON meals (is_active)',
          );
        },
      );

  /// ⭐ M11 (V4-F1): přidá sloupec JEN když v tabulce ještě není
  /// (`PRAGMA table_info`). Idempotentní — upgrade, který doběhne jen zčásti
  /// nebo narazí na tabulku založenou už v aktuálním tvaru, nespadne.
  /// Porovnává se SQL jméno sloupce (`$name`, snake_case).
  Future<void> _pridatSloupecPokudChybi(
    Migrator m,
    TableInfo table,
    GeneratedColumn column,
  ) async {
    final radky = await customSelect(
      'PRAGMA table_info("${table.actualTableName}")',
    ).get();
    final uzExistuje = radky.any((r) => r.data['name'] == column.$name);
    if (uzExistuje) return;
    await m.addColumn(table, column);
  }

  /// P-01 (Codex audit 2026-07): smaž VŠECHNA lokální uživatelská/zdravotní
  /// data. Volá se při PŘEPNUTÍ účtu (viz `AuthRepositoryImpl._reconcileAccount`),
  /// aby se na sdíleném telefonu nikdy nepromíchala data účtu A do session B.
  ///
  /// Maže obsah (ne schéma — ŽÁDNÁ migrace, `schemaVersion` beze změny) všech
  /// tabulek vázaných na uživatele + frontu syncu, v jedné transakci:
  ///   glucose_readings, insulin_doses, meal_events, meals, meal_categories,
  ///   rescue_events, blood_pressure_readings, hba1c_readings, weight_readings,
  ///   app_event_logs, sync_queue.
  ///
  /// ÚMYSLNĚ NEMAŽE `public_foods_cache` — to je cache VEŘEJNÉ databáze potravin
  /// (bez user_id), žádný privátní únik, a je drahá na obnovu.
  ///
  /// AUD7-002 (audit Codex #7): tahle metoda maže JEN DB tabulky. Lokální fotky
  /// jídel leží MIMO DB (soubory v app documents + SharedPreferences mapování) —
  /// ty maže volající `AuthRepositoryImpl._clearLocalPhotos()` na TÉŽE
  /// switch/logout cestě (`MealEventPhotoService.clearAll` + `FoodPhotoService`).
  /// NEpřidávej sem file I/O — DB transakce ho nepokryje a vrstva by se smíchala.
  ///
  /// POZOR (viz audit): případná dosud NENASYNCOVANÁ data předchozího účtu se
  /// tímto ztratí. Je to vědomý kompromis — v okamžiku přepnutí už drží
  /// interceptor token NOVÉHO účtu, takže „dopushovat" stará pending data
  /// nelze bezpečně (poslala by se pod cizí účet = přesně ten únik, kterému
  /// bráníme). Server je SSOT; wipe běží JEN při skutečné změně účtu.
  ///
  /// ⭐ Vlna „Tvůj server" (§3.7 c3 bod 2): karanténu neodeslaných záznamů
  /// ([kTabulkaKaranteny]) tahle metoda ⛔ NEMAŽE — schválně. Karanténa
  /// vzniká právě PŘED úklidem změny serveru a musí ho přežít (zmizí jen
  /// vědomým přenosem, exportem + uvolněním, nebo zahozením s opsáním slova).
  Future<void> wipeAllHealthData() async {
    await transaction(() async {
      await delete(glucoseReadingsTable).go();
      await delete(insulinDosesTable).go();
      await delete(mealEventsTable).go();
      await delete(mealsTable).go();
      await delete(mealCategoriesTable).go();
      await delete(rescueEventsTable).go();
      await delete(bloodPressureTable).go();
      await delete(hba1cTable).go();
      await delete(weightTable).go();
      await delete(appEventLogsTable).go();
      await delete(syncQueueTable).go();
    });
  }

  /// ⭐ Vlna „Tvůj server" (Q3 / K-VLNA-2 / O-3, 27. 10. 2026): kolik záznamů
  /// v telefonu ještě NEBYLO odesláno na server — souhrn i podle druhu.
  ///
  /// JEDINÉ místo počítání (dialog odhlášení, přihlášení jiného účtu, změna
  /// serveru, A7b). Vyjmenovává VŠECHNY zdroje:
  ///   * 8 tabulek se `sync_status` — čeká: `pending`, `pending_update`
  ///     (neodeslaná oprava) a `deleted` (neodeslané smazání);
  ///     ⛔ `rejected` / `deleted_unresolved` (server je už odmítl) ne;
  ///   * celá `sync_queue` (podle `entity_type`);
  ///   * fotky jídel čekající na nahrání (soubory mimo DB — fronty
  ///     v SharedPreferences, mazané `_clearLocalPhotos`).
  ///
  /// Rozhodnutí majitele O-3 (a)(b): BLOKUJÍ zdravotní tabulky + celá fronta
  /// (nejasný typ ⇒ blokuje) + fotky; telemetrie `app_event_logs` ⛔
  /// neblokuje (jen se ukáže a zahodí s větou).
  /// ⛔ Nic nemění — jen čte.
  Future<PocetNeodeslanych> pocetNeodeslanych({
    SharedPreferences? prefs,
    Directory? syaiSlozka,
  }) async {
    Future<int> pocet(String tabulka) async {
      final r = await customSelect(
        'SELECT COUNT(*) AS c FROM $tabulka '
        "WHERE sync_status IN ('pending', 'pending_update', 'deleted')",
      ).getSingle();
      return r.data['c'] as int? ?? 0;
    }

    final podleDruhu = <String, int>{
      for (final e in PocetNeodeslanych.tabulkyDruhu.entries)
        e.key: await pocet(e.value),
    };
    final fronta = <String, int>{};
    final radky = await customSelect(
      'SELECT entity_type AS t, COUNT(*) AS c FROM sync_queue '
      'GROUP BY entity_type',
    ).get();
    for (final r in radky) {
      final typ = r.data['t'] as String? ?? '?';
      fronta[typ] = r.data['c'] as int? ?? 0;
    }
    final telemetrie = await pocet('app_event_logs');
    var fotky = 0;
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      fotky = PocetNeodeslanych.fotkyZPrefs(p);
    } catch (_) {
      // ⚠️ Nejde-li fronty fotek přečíst, nepočítáme je jako 0 potichu —
      // radši zablokovat (DK11: chybějící ≠ 0).
      fotky = 1;
    }
    // ⭐ „Nikdy o žádná data nepřijít" (ZK-4, 27. 10. 2026): měření Syai ve
    // frontě (soubor mimo DB), která nejsou ani v DB, ani na serveru. Úklid
    // přepnutí by je jinak smazal ⇒ BLOKUJÍ jako ostatní zdravotní záznamy.
    var syai = 0;
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      Directory? slozka = syaiSlozka;
      try {
        slozka ??= await SyaiNastaveni.slozka();
      } on MissingPluginException {
        slozka = null; // bez platformy (testy) fronta Syai neexistuje
      } on FlutterError {
        slozka = null; // bez inicializované platformy (čisté unit testy)
      }
      if (slozka != null) {
        final n =
            await SyaiNastaveni.pocetNeodeslanychZFronty(prefs: p, dir: slozka);
        syai = n < 0 ? 1 : n; // nevíme ⇒ blokovat (DK11: chybějící ≠ 0)
      }
    } catch (_) {
      syai = 1;
    }
    // ⭐ N-4 (majitel 3. 11. 2026 „6 → ano"): senzory (životnost) žijí jen
    // v SharedPreferences a záloha na server je odložená (fail-open). Změna
    // senzoru, kterou server ještě nepotvrdil, BLOKUJE jako ostatní záznamy
    // — úklid přepnutí by seznam senzorů smazal.
    var senzory = 0;
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      senzory = PocetNeodeslanych.senzoryZPrefs(p);
    } catch (_) {
      senzory = 1; // nevíme ⇒ blokovat (DK11: chybějící ≠ 0)
    }
    return PocetNeodeslanych(
      podleDruhu: podleDruhu,
      fronta: fronta,
      fotky: fotky,
      telemetrie: telemetrie,
      syaiFronta: syai,
      senzory: senzory,
    );
  }

  /// ⭐ §3.7 (c4): VĚDOMÉ zahození neodeslaných záznamů — jen po opsání
  /// slova v UI (`ZahoditNeodeslaneDialog`). Smaže přesně to, co počítá
  /// [pocetNeodeslanych] (8 tabulek, `sync_queue`, fronty fotek). Vrací,
  /// co se zahodilo (do diagnostiky jen počet, ⛔ obsah).
  /// ⛔ Synchronizované záznamy se tu nemažou (ty smaže až úklid přepnutí).
  Future<PocetNeodeslanych> zahodNeodeslane({
    SharedPreferences? prefs,
  }) async {
    final p = prefs ?? await SharedPreferences.getInstance();
    // ZK-4: fronta Syai nejdřív do DB ⇒ vědomé zahození ji zahrne (⛔ aby
    // úklid změny smazal měření, o kterých člověk při opisování slova nevěděl).
    await prevedFrontuSyaiPredPrepnutim(db: this, prefs: p);
    final pred = await pocetNeodeslanych(prefs: p);
    await transaction(() async {
      for (final t in [
        ...PocetNeodeslanych.tabulkyDruhu.values,
        'app_event_logs',
      ]) {
        await customStatement(
          'DELETE FROM $t '
          "WHERE sync_status IN ('pending', 'pending_update', 'deleted')",
        );
      }
      await delete(syncQueueTable).go();
    });
    await p.remove(PocetNeodeslanych.prefFotkyJidel);
    // N-4: vědomě zahozená změna senzoru (seznam smaže až úklid přepnutí).
    await p.remove(PocetNeodeslanych.prefSenzory);
    final katalog = p.getString(PocetNeodeslanych.prefFotkyKatalogu);
    if (katalog != null && katalog.isNotEmpty) {
      try {
        final m = jsonDecode(katalog);
        if (m is Map) {
          m['uploads'] = <String, Object?>{};
          await p.setString(PocetNeodeslanych.prefFotkyKatalogu, jsonEncode(m));
        }
      } catch (_) {
        await p.remove(PocetNeodeslanych.prefFotkyKatalogu);
      }
    }
    debugPrint('[DB] zahozeno neodeslanych: ${pred.blokujici} '
        '(+ ${pred.telemetrie} diagnostiky)');
    return pred;
  }

  // ─── ⭐ Karanténa neodeslaných záznamů (v15, §3.7 c3) ──────────────────

  /// ⭐ Pro kartu dávky (agent S, O-6 / §3.7 c3 bod 5): kolik DÁVEK
  /// v karanténě je mladších než [okno] (typicky `kIobWarningWindow`, 6 h).
  /// Takové dávky NEJSOU v IOB nového účtu ⇒ karta ukáže jen řádek textu.
  /// ⛔ Do výpočtu nic nevstupuje — jen počet. Chyba čtení ⇒ 0 se ⛔ netvrdí
  /// potichu: vrací `-1` (= „nevíme", volající ukáže obecné varování).
  ///
  /// ⭐ D-3 (majitel 27. 10. 2026 „D3 jak doporučuješ"): počítá JEN dávky,
  /// které by IOB započetlo ([davkaKarantenyPatriDoIob]: rychlý inzulin jako
  /// `IobCalculator._isRapid`, ⛔ průtok pera `is_prime`) a ⛔ řádky ve stavu
  /// `odmitnuto` („nepatří mně"). Bazál / průtok pera / odmítnuté by jinak
  /// varovaly „aktivní inzulin může být vyšší" zbytečně.
  Future<int> pocetDavekVKaranteneMladsich(
    Duration okno, {
    DateTime? ted,
  }) async {
    try {
      final od = (ted ?? DateTime.now()).toUtc().subtract(okno);
      final r = await customSelect(
        'SELECT data FROM $kTabulkaKaranteny '
        "WHERE druh = 'davky' AND cas_ms >= ? AND stav != 'odmitnuto'",
        variables: [Variable<int>(od.millisecondsSinceEpoch)],
      ).get();
      var n = 0;
      for (final x in r) {
        if (davkaKarantenyPatriDoIob(x.data['data'])) n++;
      }
      return n;
    } catch (e) {
      debugPrint('[DB] karantena: pocet davek nejde precist: $e');
      return -1;
    }
  }

  /// Všechny řádky karantény (nejstarší první). ⛔ Nic nemění.
  Future<List<Map<String, Object?>>> radkyKaranteny() async {
    final r = await customSelect(
      'SELECT * FROM $kTabulkaKaranteny ORDER BY cas_ms, id',
    ).get();
    return [for (final x in r) Map<String, Object?>.of(x.data)];
  }

  /// Vloží řádek do karantény (stejný druh + klíč + zdroj ⇒ přeskočí).
  /// Vrací `true`, když přibyl.
  Future<bool> vlozDoKaranteny({
    required String druh,
    required String klic,
    required DateTime cas,
    required String dataJson,
    required String zdrojOtisk,
    required String zdrojServer,
    required int? zdrojUcet,
    required String cilServer,
    DateTime? ted,
  }) async {
    final pred = await customSelect(
      'SELECT COUNT(*) AS c FROM $kTabulkaKaranteny',
    ).getSingle();
    await customStatement(
      'INSERT OR IGNORE INTO $kTabulkaKaranteny (druh, klic, cas_ms, data, '
      'zdroj_otisk, zdroj_server, zdroj_ucet, cil_server, cil_ucet, stav, '
      "vytvoreno_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'ceka', ?)",
      [
        druh,
        klic,
        cas.toUtc().millisecondsSinceEpoch,
        dataJson,
        zdrojOtisk,
        zdrojServer,
        zdrojUcet,
        cilServer,
        (ted ?? DateTime.now()).toUtc().millisecondsSinceEpoch,
      ],
    );
    final po = await customSelect(
      'SELECT COUNT(*) AS c FROM $kTabulkaKaranteny',
    ).getSingle();
    return (po.data['c'] as int) > (pred.data['c'] as int);
  }

  /// §3.7 c3 bod 3–4: první účet přihlášený na CÍLOVÉM serveru po změně si
  /// karanténu „zamluví" (jen on dostane nabídku přenosu). Vrací počet řádků.
  Future<int> priradKarantenuUctu({
    required String origin,
    required String klicUctu,
  }) async {
    return customUpdate(
      'UPDATE $kTabulkaKaranteny SET cil_ucet = ? '
      'WHERE cil_server = ? AND cil_ucet IS NULL',
      variables: [Variable<String>(klicUctu), Variable<String>(origin)],
      updates: const {},
    );
  }

  /// §3.7 c3 bod 4: „nepatří mně" ⇒ přenos se už nenabídne (jen export /
  /// zahodit). ⛔ Nic se nemaže.
  Future<int> odmitniPrenosKaranteny() async {
    return customUpdate(
      "UPDATE $kTabulkaKaranteny SET stav = 'odmitnuto'",
      updates: const {},
    );
  }

  /// Smaže vybrané řádky karantény (po přenosu / ověřeném exportu /
  /// zahození). [idcka] `null` = všechny.
  Future<int> smazZKaranteny({Iterable<int>? idcka}) async {
    if (idcka == null) {
      return customUpdate(
        'DELETE FROM $kTabulkaKaranteny',
        updates: const {},
      );
    }
    var n = 0;
    await transaction(() async {
      for (final id in idcka) {
        n += await customUpdate(
          'DELETE FROM $kTabulkaKaranteny WHERE id = ?',
          variables: [Variable<int>(id)],
          updates: const {},
        );
      }
    });
    return n;
  }
}

/// ⭐ v15 (§3.7 c3): jméno SAMOSTATNÉ tabulky karantény neodeslaných
/// záznamů. ⛔ Nezaměňovat s `KarantenaDb` (odložené nečitelné databáze).
const String kTabulkaKaranteny = 'neodeslane_karantena';

/// ⭐ D-3 (28. 10. 2026): rychlé (bolusové) typy inzulinu — OPIS
/// `IobCalculator._rapidTypes` (= `backend/utils/insulin_types.py::
/// RAPID_TYPES`). Jen pro POČET varování na kartě dávky, ⛔ výpočet IOB.
/// Shodu s kalkulátorem hlídá test `karantena_d3_..._2026_10_28`.
const Set<String> kRychleTypyInzulinuKaranteny = {
  'rapid', 'novorapid', 'humalog', 'apidra', 'fiasp', 'lispro', 'aspart',
};

/// ⭐ D-3: patří dávka z karantény ([dataJson] = sloupec `data`, JSON
/// `NeodeslanyZaznam`) mezi ty, které by IOB započetlo? Stejné pravidlo jako
/// IOB: typ `null` / rychlý ⇒ ano; bazál / mix ⇒ ne; průtok pera
/// (`is_prime`) ⇒ ne. Nečitelný záznam ⇒ ANO (⛔ tiše vynechat — DK11, raději
/// varovat zbytečně než mlčet).
bool davkaKarantenyPatriDoIob(Object? dataJson) {
  Map<Object?, Object?>? d;
  try {
    final j = dataJson is String ? jsonDecode(dataJson) : null;
    final dd = j is Map ? j['data'] : null;
    if (dd is Map) d = dd;
  } catch (_) {
    d = null;
  }
  if (d == null) return true;
  final prime = d['is_prime'];
  if (prime == true || prime == 1) return false;
  final typ = d['insulin_type'];
  if (typ == null) return true;
  if (typ is! String) return true;
  return kRychleTypyInzulinuKaranteny.contains(typ.toLowerCase());
}

/// SQL tabulky karantény (v15). Čas v ms UTC; `data` = JSON záznamu ve
/// formátu exportu (c1). `zdroj_otisk` = otisk `origin|id` zdrojového
/// účtu; `cil_ucet` = klíč `origin|id` prvního účtu po změně serveru.
const String kSqlTabulkaKaranteny =
    'CREATE TABLE IF NOT EXISTS $kTabulkaKaranteny ('
    'id INTEGER PRIMARY KEY AUTOINCREMENT, '
    'druh TEXT NOT NULL, '
    'klic TEXT NOT NULL, '
    'cas_ms INTEGER NOT NULL, '
    'data TEXT NOT NULL, '
    'zdroj_otisk TEXT NOT NULL, '
    'zdroj_server TEXT NOT NULL, '
    'zdroj_ucet INTEGER, '
    'cil_server TEXT NOT NULL, '
    'cil_ucet TEXT, '
    "stav TEXT NOT NULL DEFAULT 'ceka', "
    'vytvoreno_ms INTEGER NOT NULL, '
    'UNIQUE (druh, klic, zdroj_otisk))';

/// Výsledek [AppDatabase.pocetNeodeslanych] (O-3).
@immutable
class PocetNeodeslanych {
  const PocetNeodeslanych({
    required this.podleDruhu,
    required this.fronta,
    required this.fotky,
    required this.telemetrie,
    this.syaiFronta = 0,
    this.senzory = 0,
  });

  /// Prázdný stav (nic neodeslaného).
  static const PocetNeodeslanych nic = PocetNeodeslanych(
    podleDruhu: <String, int>{},
    fronta: <String, int>{},
    fotky: 0,
    telemetrie: 0,
  );

  /// Druh → tabulka (7 zdravotních tabulek; `app_event_logs` zvlášť).
  static const Map<String, String> tabulkyDruhu = {
    'glykemie': 'glucose_readings',
    'davky': 'insulin_doses',
    'jidla': 'meal_events',
    'hypo': 'rescue_events',
    'tlak': 'blood_pressure_readings',
    'hba1c': 'hba1c_readings',
    'vaha': 'weight_readings',
  };

  /// = `MealPhotoUploadService._pendingKey` (JSON mapa uuid → cesta).
  static const String prefFotkyJidel = 'meal_event_pending_photo_v1';

  /// = `SharedPrefsMealCatalogPhotoQueueStore.prefsKey` (`uploads`).
  static const String prefFotkyKatalogu = 'meal_catalog_photo_queue_v1';

  /// ⭐ N-4: = `SensorSessionService.unsentKey` (příznak neodeslané změny
  /// senzoru). Opsáno ručně (DB nemá importovat službu se sítí); shodu
  /// hlídá test `senzor_neodeslany_blokuje_prepnuti_2026_11_03`.
  static const String prefSenzory = 'sensor_sessions_unsent_v1';

  /// = `SensorSessionService.storageKey` (seznam senzorů, JSON pole).
  static const String prefSenzoryList = 'sensor_sessions_v1';

  /// ⭐ N-4: 1 = seznam senzorů má změnu, kterou server nepotvrdil (příznak
  /// + neprázdný seznam), jinak 0. Prázdný seznam ⇒ není co ztratit.
  static int senzoryZPrefs(SharedPreferences prefs) {
    final znacka = prefs.getString(prefSenzory);
    if (znacka == null) return 0;
    final seznam = prefs.getString(prefSenzoryList);
    if (seznam == null || seznam.isEmpty) return 0;
    try {
      final j = jsonDecode(seznam);
      if (j is List && j.isEmpty) return 0;
    } catch (_) {
      // poškozený seznam ⇒ radši blokovat (⛔ tvrdit „nic")
    }
    return 1;
  }

  /// Počet fotek čekajících na nahrání (obě fronty). Poškozený JSON ⇒ 1
  /// (⛔ tvrdit „nic", když to nevíme).
  static int fotkyZPrefs(SharedPreferences prefs) {
    var n = 0;
    final jidla = prefs.getString(prefFotkyJidel);
    if (jidla != null && jidla.isNotEmpty) {
      try {
        final m = jsonDecode(jidla);
        n += m is Map ? m.length : 1;
      } catch (_) {
        n += 1;
      }
    }
    final katalog = prefs.getString(prefFotkyKatalogu);
    if (katalog != null && katalog.isNotEmpty) {
      try {
        final m = jsonDecode(katalog);
        final up = m is Map ? m['uploads'] : null;
        n += up is Map ? up.length : (up is List ? up.length : 0);
      } catch (_) {
        n += 1;
      }
    }
    return n;
  }

  /// Zdravotní záznamy podle druhu (bez telemetrie).
  final Map<String, int> podleDruhu;

  /// `sync_queue` podle `entity_type` (vše blokuje).
  final Map<String, int> fronta;

  /// Fotky jídel čekající na nahrání (blokují).
  final int fotky;

  /// Telemetrie `app_event_logs` (⛔ neblokuje, O-3 b).
  final int telemetrie;

  /// ⭐ ZK-4 (27. 10. 2026): měření Syai ve frontě, která nejsou v DB ani na
  /// serveru (blokují; před přepnutím je `prevedFrontuSyaiPredPrepnutim`
  /// převede do DB, odkud jdou do exportu / karantény).
  final int syaiFronta;

  /// ⭐ N-4 (3. 11. 2026): změna senzoru (nasazení / výměna / úprava), kterou
  /// server ještě nepotvrdil (0/1; blokuje). Do souboru se nepřenáší.
  final int senzory;

  int get _soucetDruhu => podleDruhu.values.fold(0, (a, b) => a + b);
  int get _soucetFronty => fronta.values.fold(0, (a, b) => a + b);

  /// Kolik záznamů BLOKUJE změnu serveru / účtu.
  int get blokujici =>
      _soucetDruhu + _soucetFronty + fotky + syaiFronta + senzory;

  /// Blokuje něco změnu serveru / účtu?
  bool get blokuje => blokujici > 0;

  /// Lidský výpis podle druhu (cs) — pro větu DK11, např.
  /// „2 jídla, 1 dávka, 3 fotky". Telemetrii nevypisuje (ta jde zvlášť).
  String popisCs() {
    final casti = <String>[];
    void pridej(int n, String jedno, String malo, String mnoho) {
      if (n <= 0) return;
      final slovo = n == 1 ? jedno : (n < 5 ? malo : mnoho);
      casti.add('$n $slovo');
    }

    pridej(podleDruhu['jidla'] ?? 0, 'jídlo', 'jídla', 'jídel');
    pridej(podleDruhu['davky'] ?? 0, 'dávka', 'dávky', 'dávek');
    pridej(podleDruhu['glykemie'] ?? 0, 'glykémie', 'glykémie', 'glykémií');
    pridej(podleDruhu['hypo'] ?? 0, 'léčba hypo', 'léčby hypo',
        'léčeb hypo',);
    pridej(podleDruhu['tlak'] ?? 0, 'tlak', 'tlaky', 'tlaků');
    pridej(podleDruhu['hba1c'] ?? 0, 'HbA1c', 'HbA1c', 'HbA1c');
    pridej(podleDruhu['vaha'] ?? 0, 'váha', 'váhy', 'vah');
    pridej(_soucetFronty, 'čekající operace', 'čekající operace',
        'čekajících operací',);
    pridej(fotky, 'fotka', 'fotky', 'fotek');
    pridej(syaiFronta, 'hodnota Syai ve frontě', 'hodnoty Syai ve frontě',
        'hodnot Syai ve frontě',);
    pridej(senzory, 'změna senzoru', 'změny senzoru', 'změn senzoru');
    return casti.join(', ');
  }
}

LazyDatabase _openConnection() {
  return LazyDatabase(() async {
    try {
      debugPrint('[DB] open: SQLCipher initialization started');

      // The platform-channel workaround must run on the main isolate before
      // any sqlite3 call. The library override itself is isolate-local, so the
      // Drift worker repeats it through isolateSetup below.
      if (Platform.isAndroid) {
        await applyWorkaroundToOpenSqlCipherOnOldAndroidVersions();
      }
      _configureSqlCipherForCurrentIsolate();

      final encryption = DbEncryptionService();
      final keyHex = await encryption.getOrCreateKeyHex();
      final dir = await getApplicationDocumentsDirectory();
      final file = File(p.join(dir.path, 'glucobite.sqlite'));

      await _prepareEncryptedDatabase(file, keyHex, encryption);

      return NativeDatabase.createInBackground(
        file,
        isolateSetup: _configureSqlCipherForCurrentIsolate,
        setup: (rawDb) {
          try {
            rawDb.execute(_keyPragma(keyHex));
            final cipherVersion = _requireSqlCipher(rawDb);
            // Force a keyed read now, so a wrong key is reported here instead
            // of surfacing later as an unrelated DAO error.
            rawDb.select('SELECT count(*) FROM sqlite_master;');
            // [PERF 2026-07] Write-path tuning ŠIFROVANÉ DB (běží AŽ po keying).
            // Bez WAL jede DB v rollback-žurnálu → fsync na KAŽDÝ commit →
            // jeden UPDATE ~100 ms. WAL + synchronous=NORMAL je bezpečné a
            // řádově zlevní zápisy; cache_size drží víc dešifrovaných stránek
            // v RAM. POZOR: NEMĚNÍME cipher_page_size/kdf_iter (ty by nutily
            // re-key/migraci) — jen runtime pragmy, idempotentní per-open.
            rawDb.execute('PRAGMA journal_mode = WAL;');
            rawDb.execute('PRAGMA synchronous = NORMAL;');
            rawDb.execute('PRAGMA cache_size = -8000;');
            debugPrint(
              '[DB] open: encrypted database ready '
              '(SQLCipher $cipherVersion)',
            );
          } catch (error, stackTrace) {
            debugPrint(
              '[DB] open: encrypted database FAILED: ${_redactDbError(error)}',
            );
            debugPrint('[DB] open stack: $stackTrace');
            rethrow;
          }
        },
      );
    } catch (error, stackTrace) {
      debugPrint(
        '[DB] open: initialization FAILED: ${_redactDbError(error)}',
      );
      debugPrint('[DB] open stack: $stackTrace');
      rethrow;
    }
  });
}

void _configureSqlCipherForCurrentIsolate() {
  if (Platform.isAndroid) {
    open.overrideFor(OperatingSystem.android, openCipherOnAndroid);
  }
}

String _keyPragma(String keyHex) => 'PRAGMA key = "x\'$keyHex\'";';

String _requireSqlCipher(sqlite.Database database) {
  final result = database.select('PRAGMA cipher_version;');
  if (result.isEmpty || result.first.values.isEmpty) {
    throw StateError('SQLCipher not active (PRAGMA cipher_version is empty)');
  }
  final version = result.first.values.first?.toString().trim() ?? '';
  if (version.isEmpty) {
    throw StateError('SQLCipher not active (cipher version is blank)');
  }
  return version;
}

Future<void> _prepareEncryptedDatabase(
  File databaseFile,
  String keyHex,
  DbEncryptionService encryption,
) async {
  final tempFile = File('${databaseFile.path}.sqlcipher-v1.tmp');
  final backupFile = File('${databaseFile.path}.plaintext-v1.bak');
  final marker = await encryption.isMigrationMarkedComplete();
  debugPrint(
    '[DB] migrate: inspect (marker=$marker, exists=${await databaseFile.exists()})',
  );

  // Recover either side of the two-rename replacement if the process was
  // killed between them. A verified encrypted temp file always wins.
  if (!await databaseFile.exists()) {
    if (await tempFile.exists() &&
        _canOpenEncrypted(tempFile, keyHex, logFailure: false)) {
      debugPrint('[DB] migrate: recovering verified encrypted temp file');
      await tempFile.rename(databaseFile.path);
      await _deleteIfExists(backupFile, reason: 'plaintext migration backup');
    } else if (await backupFile.exists()) {
      debugPrint('[DB] migrate: restoring plaintext backup before retry');
      await _deleteIfExists(tempFile, reason: 'invalid migration temp');
      await backupFile.rename(databaseFile.path);
    }
  }

  if (await databaseFile.exists() &&
      _canOpenEncrypted(databaseFile, keyHex, logFailure: false)) {
    debugPrint('[DB] migrate: existing database is encrypted and verified');
    await _deleteIfExists(tempFile, reason: 'stale migration temp');
    await _deleteIfExists(backupFile, reason: 'plaintext migration backup');
    await encryption.markMigrationComplete();
    return;
  }

  if (await databaseFile.exists() && _canOpenPlaintext(databaseFile)) {
    try {
      debugPrint('[DB] sqlcipher migrate: plaintext export started');
      await _exportPlaintextDatabase(
        sourceFile: databaseFile,
        encryptedFile: tempFile,
        keyHex: keyHex,
      );
      await _replaceWithEncryptedFile(
        databaseFile: databaseFile,
        encryptedFile: tempFile,
        backupFile: backupFile,
      );
    } catch (error, stackTrace) {
      debugPrint(
        '[DB] db.migration.export_failed -> fresh+resync: '
        '${_redactDbError(error)}',
      );
      debugPrint('[DB] sqlcipher migrate stack: $stackTrace');
      await _recoverWithFreshDatabase(
        databaseFile: databaseFile,
        tempFile: tempFile,
        backupFile: backupFile,
        keyHex: keyHex,
        encryption: encryption,
      );
      return;
    }
    // A marker write failure must not destroy the successfully exported DB.
    // The next launch can verify the encrypted file and retry only the marker.
    await encryption.markMigrationComplete();
    debugPrint('[DB] sqlcipher migrate: export verified and committed');
    return;
  }

  if (await databaseFile.exists()) {
    debugPrint(
      '[DB] db.open.encrypted_failed -> fresh+resync '
      '(wrong key or unreadable database)',
    );
  } else {
    debugPrint('[DB] create: no database found, creating encrypted database');
  }
  await _recoverWithFreshDatabase(
    databaseFile: databaseFile,
    tempFile: tempFile,
    backupFile: backupFile,
    keyHex: keyHex,
    encryption: encryption,
  );
}

Future<void> _exportPlaintextDatabase({
  required File sourceFile,
  required File encryptedFile,
  required String keyHex,
}) async {
  await _deleteIfExists(encryptedFile, reason: 'old migration temp');

  sqlite.Database? source;
  var attached = false;
  Map<String, int> sourceCounts = const {};
  try {
    source = sqlite.sqlite3.open(sourceFile.path);
    _requireSqlCipher(source);
    _requireIntegrity(source);
    // Ensure the main file contains all committed WAL frames before sidecars
    // are removed during the atomic replacement / possible rollback.
    source.select('PRAGMA wal_checkpoint(TRUNCATE);');
    sourceCounts = _readUserTableCounts(source);
    final userVersion = _readIntPragma(source, 'user_version');
    final escapedPath = _escapeSqlString(encryptedFile.path);

    source.execute(
      'ATTACH DATABASE \'$escapedPath\' AS encrypted '
      'KEY "x\'$keyHex\'";',
    );
    attached = true;
    source.select("SELECT sqlcipher_export('encrypted');");
    source.execute('PRAGMA encrypted.user_version = $userVersion;');
    source.execute('DETACH DATABASE encrypted;');
    attached = false;
  } finally {
    if (attached && source != null) {
      try {
        source.execute('DETACH DATABASE encrypted;');
      } catch (error) {
        debugPrint(
          '[DB] sqlcipher migrate: detach after failure: '
          '${_redactDbError(error)}',
        );
      }
    }
    source?.dispose();
  }

  _verifyEncryptedDatabase(
    encryptedFile,
    keyHex,
    expectedTableCounts: sourceCounts,
  );
}

Future<void> _replaceWithEncryptedFile({
  required File databaseFile,
  required File encryptedFile,
  required File backupFile,
}) async {
  await _deleteIfExists(backupFile, reason: 'stale plaintext backup');
  await _deleteSidecars(databaseFile);
  await databaseFile.rename(backupFile.path);
  try {
    await encryptedFile.rename(databaseFile.path);
  } catch (_) {
    // Restore the known-good plaintext source. The next start can retry.
    if (!await databaseFile.exists() && await backupFile.exists()) {
      await backupFile.rename(databaseFile.path);
    }
    rethrow;
  }

  // Do not set the marker while any plaintext backup remains on disk.
  await _deleteIfExists(backupFile, reason: 'plaintext migration backup');
}

Future<void> _recoverWithFreshDatabase({
  required File databaseFile,
  required File tempFile,
  required File backupFile,
  required String keyHex,
  required DbEncryptionService encryption,
}) async {
  await encryption.clearSyncCursorsForFreshResync();
  await _deleteIfExists(tempFile, reason: 'old recovery temp');
  _createFreshEncryptedDatabase(tempFile, keyHex);

  // Keep the unreadable source in place until a fresh encrypted replacement
  // has been created and verified.
  //
  // 🔴🔴 AUD-04 (14. 9. 2026): tady se dřív volalo `_replaceWithEncryptedFile`,
  // které na konci (`_deleteIfExists(backupFile, ...)`) původní soubor
  // **fyzicky smazalo**. V migrační cestě je to správně — tam je „backup"
  // jen nezašifrovaný duplikát, který se už prokazatelně vyexportoval, a
  // nechat ho ležet by byla bezpečnostní díra.
  //
  // ⛔ Tady je to ale **jediná kopie uživatelových dat**. A jde do ní víc,
  // než co je na serveru: záznamy se `syncStatus = 'pending'` v osmi
  // tabulkách, celá `sync_queue`, `app_event_logs` (ty se jen pushují,
  // ⛔ nikdy nestahují) i fotky jídel čekající na upload.
  //
  // ⭐⭐ PRAVIDLO: *Stejné jméno proměnné ještě neznamená stejnou věc.*
  // `backupFile` byl v jedné cestě duplikát a ve druhé originál — a sdílená
  // funkce s ním zacházela stejně.
  //
  // ⇒ Originál se ⛔ NEMAŽE, jen odkládá stranou. Viz `_odlozNecitelnouDb`.
  if (await databaseFile.exists()) {
    await _odlozNecitelnouDb(databaseFile);
  }
  await _deleteIfExists(backupFile, reason: 'stale database backup');
  await tempFile.rename(databaseFile.path);
  _verifyEncryptedDatabase(databaseFile, keyHex);
  await encryption.markMigrationComplete();
  debugPrint('[DB] recovery: fresh encrypted database ready; re-sync pending');
}

void _createFreshEncryptedDatabase(File file, String keyHex) {
  sqlite.Database? database;
  try {
    database = sqlite.sqlite3.open(file.path);
    database.execute(_keyPragma(keyHex));
    final cipherVersion = _requireSqlCipher(database);
    // Force an encrypted page to disk without leaving an application table.
    database.execute(
      'CREATE TABLE __sqlcipher_creation_probe (value INTEGER);',
    );
    database.execute('DROP TABLE __sqlcipher_creation_probe;');
    debugPrint('[DB] create: SQLCipher $cipherVersion write verified');
  } finally {
    database?.dispose();
  }
  _verifyEncryptedDatabase(file, keyHex);
}

bool _canOpenEncrypted(
  File file,
  String keyHex, {
  required bool logFailure,
}) {
  try {
    _verifyEncryptedDatabase(file, keyHex);
    return true;
  } catch (error) {
    if (logFailure) {
      debugPrint(
        '[DB] verify: encrypted open failed for ${file.path}: '
        '${_redactDbError(error)}',
      );
    }
    return false;
  }
}

bool _canOpenPlaintext(File file) {
  sqlite.Database? database;
  try {
    database = sqlite.sqlite3.open(file.path);
    _requireSqlCipher(database);
    database.select('SELECT count(*) FROM sqlite_master;');
    _requireIntegrity(database);
    debugPrint('[DB] migrate: plaintext database detected and readable');
    return true;
  } catch (_) {
    return false;
  } finally {
    database?.dispose();
  }
}

void _verifyEncryptedDatabase(
  File file,
  String keyHex, {
  Map<String, int>? expectedTableCounts,
}) {
  sqlite.Database? database;
  try {
    database = sqlite.sqlite3.open(file.path);
    database.execute(_keyPragma(keyHex));
    _requireSqlCipher(database);
    database.select('SELECT count(*) FROM sqlite_master;');
    _requireIntegrity(database);

    if (expectedTableCounts != null) {
      final actualCounts = _readUserTableCounts(database);
      if (!_sameCounts(expectedTableCounts, actualCounts)) {
        throw StateError(
          'SQLCipher export row-count verification failed '
          '(expected $expectedTableCounts, got $actualCounts)',
        );
      }
    }
  } finally {
    database?.dispose();
  }
}

void _requireIntegrity(sqlite.Database database) {
  final result = database.select('PRAGMA integrity_check;');
  final value = result.isEmpty || result.first.values.isEmpty
      ? ''
      : result.first.values.first?.toString().toLowerCase() ?? '';
  if (value != 'ok') {
    throw StateError('Database integrity_check failed: $value');
  }
}

Map<String, int> _readUserTableCounts(sqlite.Database database) {
  final tables = database.select(
    'SELECT name FROM sqlite_master '
    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;",
  );
  final counts = <String, int>{};
  for (final row in tables) {
    final name = row.values.first?.toString();
    if (name == null || name.isEmpty) continue;
    final quotedName = name.replaceAll('"', '""');
    final countResult = database.select('SELECT count(*) FROM "$quotedName";');
    counts[name] = (countResult.first.values.first as num).toInt();
  }
  return counts;
}

int _readIntPragma(sqlite.Database database, String pragma) {
  final result = database.select('PRAGMA $pragma;');
  if (result.isEmpty || result.first.values.isEmpty) return 0;
  return (result.first.values.first as num?)?.toInt() ?? 0;
}

bool _sameCounts(Map<String, int> expected, Map<String, int> actual) {
  if (expected.length != actual.length) return false;
  for (final entry in expected.entries) {
    if (actual[entry.key] != entry.value) return false;
  }
  return true;
}

String _escapeSqlString(String value) => value.replaceAll("'", "''");

String _redactDbError(Object error) => error.toString().replaceAll(
      RegExp(r'[0-9a-f]{64}', caseSensitive: false),
      '[REDACTED]',
    );

/// 🔒 AUD-04: kolik odložených databází se nejvýš drží na disku.
///
/// ⚠️ Strop tu je kvůli místu v telefonu — ⛔ ne kvůli úklidu. Když se
/// naplní, ⭐ maže se **ta nová**, ⛔ nikdy ta nejstarší: první karanténa
/// drží skutečná uživatelova data, každá další už jen prázdnou databázi
/// vyrobenou o start dřív.
const int _maxKaranten = 3;

/// 🔴 AUD-04 (14. 9. 2026): odlož nečitelnou databázi stranou, ⛔ nemaž ji.
///
/// „Nedá se otevřít" ⛔ **není** „je prázdná". Může to být ztracený klíč,
/// poškozený soubor, nedokončená migrace — a ve všech případech v souboru
/// pořád leží data, která nikde jinde nejsou (nenasyncované záznamy,
/// `sync_queue`, `app_event_logs`). Smazat je na základě neúspěšného
/// `PRAGMA key` je ⛔ hádání, ne úklid.
///
/// ⚠️ Postranní soubory (`-wal`, `-shm`) jdou S NÍ. V `-wal` leží poslední
/// potvrzené zápisy — ty úplně nejčerstvější. Smazat je a odložit jen
/// hlavní soubor by znamenalo odložit databázi bez toho nejcennějšího.
///
/// ⏱️ **Kdo ji uklidí (22. 9. 2026):** `core/services/karantena_db.dart` —
/// po **30 dnech** (rozhodnutí majitele 16. 9. 2026), nebo dřív, když člověk
/// sám nechá smazat účet. ⭐ Lhůtu odpočítává **razítko v TOMHLE jméně**
/// (`.necitelna-<ms>.bak`), ⛔ ne klíče v prefs — ty se dají ztratit.
/// ⇒ 🪤 Kdo změní formát jména, ⛔ rozbije úklid: `KarantenaDb.vzorJmena`
/// pak soubor nepozná a ten zůstane v telefonu navždy.
Future<void> _odlozNecitelnouDb(File databaseFile) async {
  final razitko = DateTime.now().millisecondsSinceEpoch;
  final cil = File('${databaseFile.path}.necitelna-$razitko.bak');

  if (await _pocetKaranten(databaseFile) >= _maxKaranten) {
    debugPrint(
      '[DB] ⚠️ karantena: uz je ${_maxKaranten}x odlozena databaze -> '
      'tuhle NEODKLADAM (misto v telefonu). ⛔ Nejstarsi karantena '
      '(ta s daty) zustava netknuta.',
    );
    await _deleteSidecars(databaseFile);
    await _deleteIfExists(databaseFile, reason: 'nectena DB nad strop karanten');
    return;
  }

  for (final suffix in const ['-wal', '-shm', '-journal']) {
    final zdroj = File('${databaseFile.path}$suffix');
    if (await zdroj.exists()) {
      await zdroj.rename('${cil.path}$suffix');
    }
  }
  await databaseFile.rename(cil.path);

  // Trvalý záznam — ⭐ jinak by odložený soubor byl jen záhadné smetí,
  // o kterém nikdo neví, proč tam je a jestli se smí smazat.
  try {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(PrefKeys.dbQuarantinePath, cil.path);
    await prefs.setInt(PrefKeys.dbQuarantineAt, razitko);
  } catch (_) {
    // Záznam je diagnostika — ⛔ nikdy nesmí zabránit startu.
  }
  debugPrint(
    '[DB] 🔒 karantena: necitelna databaze ODLOZENA (⛔ nesmazana) -> '
    '${cil.path}',
  );
}

Future<int> _pocetKaranten(File databaseFile) async {
  try {
    final adresar = databaseFile.parent;
    final vzor = RegExp(r'\.necitelna-\d+\.bak$');
    var pocet = 0;
    await for (final polozka in adresar.list()) {
      if (polozka is File && vzor.hasMatch(polozka.path)) pocet++;
    }
    return pocet;
  } catch (_) {
    // ❔ NEVÍME, kolik jich je ⇒ ⭐ chovej se, jako by strop nebyl dosažen.
    // Raději soubor navíc než smazaná data.
    return 0;
  }
}

Future<void> _deleteSidecars(File databaseFile) async {
  for (final suffix in const ['-wal', '-shm', '-journal']) {
    await _deleteIfExists(
      File('${databaseFile.path}$suffix'),
      reason: 'SQLite sidecar $suffix',
    );
  }
}

Future<void> _deleteIfExists(File file, {required String reason}) async {
  if (await file.exists()) {
    await file.delete();
    debugPrint('[DB] cleanup: removed $reason');
  }
}
