/// ════════════════════════════════════════════════════════════════════════
/// 🔒 `MealEventDao.findByServerId` — ZÁMEK na dnešní chování (23. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Audit označil za vadu, že `findByServerId` **nefiltruje** `isDeleted`.
/// Prověřeno u volajícího a ⛔ vada to NENÍ — je to schválně:
///
///   Jediný volající v `lib/` je hledání v Deníku
///   (`record_history_cubit.dart → _upsertSearchResult`) a ptá se
///   „**existuje už u mě řádek s tímhle `server_id`?**", ⛔ ne
///   „je ten řádek vidět?". Kdyby se tombstony filtrovaly, vrátilo by se
///   `null`, hledání by vložilo DRUHÝ řádek k témuž `server_id` a
///     • uživatelem smazané jídlo by se ⛔ VZKŘÍSILO, jen protože si ho
///       vyhledal,
///     • vznikl by duplicitní `server_id`, na kterém `getSingleOrNull()`
///       hází ⇒ rozbité hledání i do budoucna.
///
/// ⚠️ Klinicky: jídlo ⛔ NEVSTUPUJE do IOB (ten počítají dávky inzulínu),
/// takže hrozba „smazaný záznam dál žere IOB" se téhle metody netýká.
/// Viditelnost řeší `watchRecent` / `getByDateRange`, které filtrují — a
/// tenhle test hlídá, že to tak zůstane.
///
/// CO SE HLÍDÁ
///   A. `findByServerId` NAJDE i soft-smazaný řádek (jinak vzkříšení).
///   B. Viditelné dotazy (`getRecent`, `watchRecent`, `getByDateRange`)
///      smazaný řádek ⛔ NEVRACÍ — filtr se nesmí „sjednotit" opačně.
///   C. `firstByServerId` je TOLERANTNÍ k duplicitám (`limit(1)`), kdežto
///      `findByServerId` na duplicitě ZAHLÁSÍ poruchu — to je skutečný
///      rozdíl mezi nimi (starý komentář tvrdil rozdíl v `isDeleted`, což
///      byla ⛔ nepravda; opraveno 23. 9. 2026).
///   D. `getUnsyncedWithoutServerId` smazané nevrací.
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * do `findByServerId` přidán `t.isDeleted.equals(false)` → A.
///   * z `watchRecent` odebrán filtr `isDeleted` → B.
///   * `findByServerId` doplněn o `limit(1)` → C.
///
///     cd mobile && flutter test test/meal_event_dao_server_id_2026_09_23_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

// 🪤 `hide isNull, isNotNull` je POVINNÉ, ⛔ ne kosmetika:
//    drift i flutter_test obě vyvážejí jména `isNull` / `isNotNull`
//    (drift = SQL výraz „sloupec IS NULL", matcher = „hodnota je null").
//    Bez `hide` je import nejednoznačný a `flutter analyze` je ČERVENÝ.
//    ⭐ Skrývá se ta DRIFTOVA varianta — tady se testují hodnoty v Dartu,
//    ⛔ nestaví se SQL dotaz.
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/local/app_database.dart';

void main() {
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;

  setUp(() {
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
  });

  tearDown(() async => db.close());

  /// Vloží jídlo; `smazano` = tombstone (soft delete).
  Future<void> vlozJidlo({
    required String uuid,
    int? serverId,
    bool smazano = false,
    String nazev = 'Rohlík',
    DateTime? kdy,
  }) async {
    final cas = kdy ?? DateTime(2026, 9, 23, 12);
    await db.mealEventDao.insertEvent(
      MealEventsTableCompanion.insert(
        localUuid: uuid,
        serverId: Value(serverId),
        userId: 1,
        mealId: 7,
        mealNameSnapshot: nazev,
        portionValue: 1,
        portionUnit: 'ks',
        eventTime: cas,
        isDeleted: Value(smazano),
        syncStatus: const Value('synced'),
        createdAtLocal: cas,
        updatedAtLocal: cas,
      ),
    );
  }

  group('A — findByServerId vidí i smazané (⛔ jinak by se vzkřísila)', () {
    test('soft-smazané jídlo se podle server_id NAJDE', () async {
      await vlozJidlo(uuid: 'a', serverId: 900, smazano: true);

      final row = await db.mealEventDao.findByServerId(900);

      expect(row, isNotNull,
          reason: '⛔ null by znamenal „u mě takové není" ⇒ hledání v Deníku '
              'by vložilo druhý řádek a smazané jídlo by se vrátilo',);
      expect(row!.isDeleted, isTrue, reason: 'vrací se TOMBSTONE, ne živý řádek');
    });

    test('živé jídlo se najde taky (metoda rozhoduje o klíči, ne o vzhledu)',
        () async {
      await vlozJidlo(uuid: 'b', serverId: 901);

      expect((await db.mealEventDao.findByServerId(901))?.isDeleted, isFalse);
    });

    test('neznámé server_id ⇒ null (jediný důvod, proč smí vzniknout nový řádek)',
        () async {
      expect(await db.mealEventDao.findByServerId(999), isNull);
    });
  });

  group('B — co je VIDĚT, se ptá jinými dotazy a ty filtrují', () {
    test('getRecent / watchRecent / getByDateRange smazané ⛔ nevracejí',
        () async {
      await vlozJidlo(uuid: 'zivy', serverId: 910, nazev: 'Živé');
      await vlozJidlo(
          uuid: 'mrtvy', serverId: 911, smazano: true, nazev: 'Smazané',);

      final recent = await db.mealEventDao.getRecent();
      expect(recent.map((r) => r.mealNameSnapshot), ['Živé']);

      final stream = await db.mealEventDao.watchRecent().first;
      expect(stream.map((r) => r.mealNameSnapshot), ['Živé']);

      final rozsah = await db.mealEventDao.getByDateRange(
        from: DateTime(2026, 9, 1),
        to: DateTime(2026, 9, 30),
      );
      expect(rozsah.map((r) => r.mealNameSnapshot), ['Živé']);
    });
  });

  group('C — skutečný rozdíl findByServerId × firstByServerId', () {
    test('duplicitní server_id: firstByServerId vrátí řádek, findByServerId '
        'poruchu ZAHLÁSÍ (⛔ nepolyká ji)', () async {
      // Duplicitu umí vyrobit jen chyba (legacy data / rozbitý pull) —
      // schéma ji nezakazuje, unikátní je jen `local_uuid`.
      await vlozJidlo(uuid: 'dup1', serverId: 920, nazev: 'První');
      await vlozJidlo(uuid: 'dup2', serverId: 920, nazev: 'Druhý');

      expect((await db.mealEventDao.firstByServerId(920))?.mealNameSnapshot,
          'První',);
      await expectLater(
        db.mealEventDao.findByServerId(920),
        throwsA(isA<StateError>()),
        reason: '⭐ duplicita je PORUCHA DAT, ne stav k tichému přejití — '
            'proto tu ⛔ není `limit(1)`',
      );
    });

    test('firstByServerId vidí i smazané (change-feed musí trefit tombstone)',
        () async {
      await vlozJidlo(uuid: 'c', serverId: 921, smazano: true);

      expect((await db.mealEventDao.firstByServerId(921))?.isDeleted, isTrue);
    });
  });

  group('D — sebeléčení orphanů se smazaných netýká', () {
    test('getUnsyncedWithoutServerId ⛔ nevrací smazané', () async {
      await vlozJidlo(uuid: 'p1', nazev: 'Čeká');
      await vlozJidlo(uuid: 'p2', smazano: true, nazev: 'Smazané čeká');
      // Obě bez serverId; `syncStatus` musí být 'pending'.
      await db.mealEventDao.updateFieldsByLocalId(
        1,
        const MealEventsTableCompanion(syncStatus: Value('pending')),
      );
      await db.mealEventDao.updateFieldsByLocalId(
        2,
        const MealEventsTableCompanion(syncStatus: Value('pending')),
      );

      final orphans = await db.mealEventDao.getUnsyncedWithoutServerId();

      expect(orphans.map((r) => r.mealNameSnapshot), ['Čeká']);
    });
  });
}
