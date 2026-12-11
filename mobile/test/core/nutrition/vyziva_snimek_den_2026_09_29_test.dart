/// ════════════════════════════════════════════════════════════════════════
/// T2-C (29. 9. 2026) — výživa: snímek při zápisu (O4b A), denní souhrn
/// (O5 A), null ≠ 0 (DK11), makra ⛔ neovlivní návrh dávky.
///
/// „Dnes spadne": `nutrition_values.dart` ani sloupce snímku před T2-C
/// neexistují; zápis jídla přes QuickAdd snímek neukládal.
///
///     cd mobile && flutter test test/core/nutrition/vyziva_snimek_den_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/nutrition_values.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';
import 'package:mobile/presentation/widgets/nutrition_day_card.dart';

final DateTime _t = DateTime(2026, 9, 29, 12);

MealsTableData jidlo({
  double porce = 1,
  String jednotka = 'ks',
  double? sacharidy = 24.5,
  double? kcal = 125,
  double? bilkoviny = 4,
  double? tuky = 0,
  double? vlaknina,
}) =>
    MealsTableData(
      id: 1,
      name: 'Rohlík',
      defaultPortionUnit: jednotka,
      defaultPortionValue: porce,
      carbsGrams: sacharidy,
      isFavorite: false,
      isActive: true,
      createdAtLocal: _t,
      updatedAtLocal: _t,
      kcal: kcal,
      proteinG: bilkoviny,
      fatG: tuky,
      fiberG: vlaknina,
    );

MealEventRow zaznam(
  int id, {
  double? kcal,
  double? sacharidy,
  double? bilkoviny,
  double? tuky,
  double? vlaknina,
  bool smazano = false,
  int? serverId = 1,
}) =>
    MealEventRow(
      localId: id,
      localUuid: 'u$id',
      serverId: serverId,
      userId: 1,
      mealId: 1,
      mealNameSnapshot: 'X',
      portionValue: 1,
      portionUnit: 'ks',
      eventTime: _t,
      isDeleted: smazano,
      syncStatus: 'synced',
      createdAtLocal: _t,
      updatedAtLocal: _t,
      nutritionKcal: kcal,
      nutritionCarbsG: sacharidy,
      nutritionProteinG: bilkoviny,
      nutritionFatG: tuky,
      nutritionFiberG: vlaknina,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  group('snímek z katalogu (zrcadlo serveru snapshot_from_catalog)', () {
    test('⭐ 2 ks ⇒ hodnoty ×2; neznámé zůstanou null, 0 zůstane 0', () {
      final s = snimekZKatalogu(
        jidlo: jidlo(),
        snedenaPorce: 2,
        jednotka: 'ks',
      );
      expect(s.carbsG, 49);
      expect(s.kcal, 250);
      expect(s.proteinG, 8);
      expect(s.fatG, 0.0, reason: '0 g je známá nula');
      expect(s.fiberG, isNull, reason: '⛔ nevím ≠ 0');
    });

    test('⭐ jiná jednotka (ks × g) ⇒ nevím (⛔ nehádá se)', () {
      expect(
        snimekZKatalogu(jidlo: jidlo(), snedenaPorce: 80, jednotka: 'g')
            .jePrazdne,
        isTrue,
      );
      expect(
        snimekZKatalogu(jidlo: jidlo(), snedenaPorce: 2, jednotka: ' KS ')
            .kcal,
        250,
        reason: 'velikost písmen a mezery jednotky nevadí (jako server)',
      );
    });

    test('bez katalogu / porce ≤ 0 ⇒ nevím', () {
      expect(
        snimekZKatalogu(jidlo: null, snedenaPorce: 1, jednotka: 'ks').jePrazdne,
        isTrue,
      );
      expect(
        snimekZKatalogu(jidlo: jidlo(porce: 0), snedenaPorce: 1, jednotka: 'ks')
            .jePrazdne,
        isTrue,
      );
    });

    test('payload pro server: všech 5 najednou, null = nevím', () {
      final p = snimekZKatalogu(jidlo: jidlo(), snedenaPorce: 1, jednotka: 'ks')
          .doPayloadu();
      expect(p.keys, [
        'nutrition_carbs_g',
        'nutrition_kcal',
        'nutrition_protein_g',
        'nutrition_fat_g',
        'nutrition_fiber_g',
      ]);
      expect(p['nutrition_fiber_g'], isNull);
    });
  });

  group('⭐ zápis jídla (QuickAdd → repozitář) uloží snímek', () {
    late AppDatabase db;
    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
    });
    tearDown(() => db.close());

    test('2 ks rohlíku ⇒ snímek za 2 ks; pozdější oprava katalogu historii '
        'nepřepíše', () async {
      final id = await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Rohlík',
          defaultPortionUnit: const Value('ks'),
          defaultPortionValue: const Value(1),
          carbsGrams: const Value(24.5),
          kcal: const Value(125),
          fatG: const Value(1.3),
          createdAtLocal: _t,
          updatedAtLocal: _t,
        ),
      );
      final repo = MealEventRepositoryImpl(db: db);
      await repo.addMealEvent(
        localUuid: 'zapis-1',
        userId: 1,
        mealId: id,
        mealNameSnapshot: 'Rohlík',
        portionValue: 2,
        portionUnit: 'ks',
        eventTime: _t,
      );
      await db.mealDao.updateMealById(
        id,
        const MealsTableCompanion(kcal: Value(999)),
      );
      final e = (await db.mealEventDao.getByLocalUuid('zapis-1'))!;
      expect(e.nutritionCarbsG, 49);
      expect(e.nutritionKcal, 250, reason: 'snímek z doby zápisu, ne 999×2');
      expect(e.nutritionFatG, 2.6);
      expect(e.nutritionProteinG, isNull, reason: '⛔ nevím ≠ 0');
      expect(e.nutritionFiberG, isNull);
      // Zápis jde do fronty jako dřív.
      final fronta = await db.syncQueueDao.getAllQueued();
      expect(fronta.single.entityLocalUuid, 'zapis-1');
    });
  });

  group('T1-11: Open Food Facts / USDA ⇒ makra se ⛔ nezahodí', () {
    const potravina = PublicFood(
      barcode: '8594001021497',
      name: 'Rohlík',
      carbsPer100g: 57,
      fatPer100g: 3,
      proteinPer100g: 9,
      energyKcalPer100g: 290,
      fiberPer100g: 3,
    );

    test('⭐ výživa na porci 50 g včetně vlákniny; neznámé = null', () {
      final v = vyzivaPotravinyNaPorci(potravina, 50);
      expect(v.carbsG, 28.5);
      expect(v.kcal, 145);
      expect(v.proteinG, 4.5);
      expect(v.fatG, 1.5);
      expect(v.fiberG, 1.5, reason: 'dnes se vláknina zahodí');
      const bez = PublicFood(name: 'X', carbsPer100g: 10);
      expect(vyzivaPotravinyNaPorci(bez, 100).kcal, isNull);
      expect(zdrojPolozkyZDb(potravina), 'barcode');
      expect(zdrojPolozkyZDb(bez), 'food_db');
    });

    test('⭐ cache telefonu vlákninu uloží a vrátí (offline karta)', () async {
      final db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      addTearDown(db.close);
      await db.into(db.publicFoodsCacheTable).insert(potravinaDoCache(potravina));
      final row = await db.select(db.publicFoodsCacheTable).getSingle();
      expect(row.fiberPer100g, 3);
      expect(potravinaZCache(row).fiberPer100g, 3);
    });
  });

  group('denní souhrn — neúplná data (DK11)', () {
    test('⭐ 2 jídla, jedno bez kcal ⇒ „nejméně" + 1 bez údaje, ne přesný '
        'součet', () {
      final den = vyzivaDneZeZaznamu(DateTime(2026, 9, 29), [
        zaznam(1, kcal: 300, sacharidy: 40, bilkoviny: 10, tuky: 5, vlaknina: 2),
        zaznam(2, sacharidy: 20),
        zaznam(3, kcal: 500, smazano: true),
      ]);
      expect(den.pocetJidel, 2, reason: 'smazané se nepočítá');
      expect(den.uplnychJidel, 1);
      expect(den.uplne, isFalse);
      expect(den.kcal.soucet, 300);
      expect(den.kcal.znamych, 1);
      expect(den.kcal.neznamych, 1);
      expect(den.sacharidy.soucet, 60);
      expect(den.sacharidy.uplne, isTrue);
      expect(den.zdroj, ZdrojVyzivyDne.telefon);

      final r = radekZiviny(den.kcal);
      expect(r.stav, StavRadkuZiviny.nejmene);
      expect(r.hodnota, 300);
      expect(r.bezUdaje, 1);
      expect(radekZiviny(den.sacharidy).stav, StavRadkuZiviny.presne);
    });

    test('⭐ nic známého ⇒ „nevím", ⛔ ne 0; prázdný den ⇒ žádné jídlo', () {
      final den = vyzivaDneZeZaznamu(DateTime(2026, 9, 29), [zaznam(1)]);
      expect(den.kcal.soucet, isNull);
      expect(radekZiviny(den.kcal).stav, StavRadkuZiviny.nevime);
      final prazdny = vyzivaDneZeZaznamu(DateTime(2026, 9, 29), const []);
      expect(radekZiviny(prazdny.kcal).stav, StavRadkuZiviny.zadneJidlo);
    });

    test('texty řádku: „nejméně 300 kcal · 1 bez údaje"', () {
      final l10n = lookupAppLocalizations(const Locale('cs'));
      const castecne = SoucetZiviny(soucet: 300, znamych: 1, neznamych: 1);
      final t = textRadkuZiviny(l10n, castecne, 'kcal');
      expect(t, contains('nejméně 300 kcal'));
      expect(t, contains('1 bez údaje'));
      const presne = SoucetZiviny(soucet: 1234.4, znamych: 2, neznamych: 0);
      expect(textRadkuZiviny(l10n, presne, 'kcal'), '1234 kcal');
      const nic = SoucetZiviny(soucet: null, znamych: 0, neznamych: 2);
      expect(textRadkuZiviny(l10n, nic, 'g'), startsWith('nevím'));
      expect(textRadkuZiviny(l10n, nic, 'g'), isNot(contains('0 g')));
    });

    test('odpověď serveru se přečte; nečitelná ⇒ výjimka (⛔ ne nuly)', () {
      final d = VyzivaDne.zeServeru(const <String, dynamic>{
        'date': '2026-09-29',
        'timezone': 'Europe/Prague',
        'meal_count': 2,
        'fully_known_count': 1,
        'is_complete': false,
        'nutrients': {
          'kcal': {'sum': 300, 'known_count': 1, 'unknown_count': 1},
          'carbs_g': {'sum': 60, 'known_count': 2, 'unknown_count': 0},
          'protein_g': {'sum': null, 'known_count': 0, 'unknown_count': 2},
          'fat_g': {'sum': 5, 'known_count': 1, 'unknown_count': 1},
          'fiber_g': {'sum': 2, 'known_count': 1, 'unknown_count': 1},
        },
      }, DateTime(2026, 9, 29),);
      expect(d.zdroj, ZdrojVyzivyDne.server);
      expect(d.kcal.soucet, 300);
      expect(d.bilkoviny.soucet, isNull);
      expect(radekZiviny(d.bilkoviny).stav, StavRadkuZiviny.nevime);
      expect(
        () => VyzivaDne.zeServeru(const <String, dynamic>{}, DateTime(2026)),
        throwsFormatException,
      );
    });

    test('⭐ zdroj: server; neodeslané jídlo v telefonu nebo chyba serveru ⇒ '
        'dopočet z telefonu', () async {
      final ze = VyzivaDne.zeServeru(const <String, dynamic>{
        'meal_count': 0,
        'fully_known_count': 0,
        'nutrients': <String, dynamic>{},
      }, DateTime(2026, 9, 29),);
      var serverVolan = 0;
      Future<VyzivaDne> server(DateTime d) async {
        serverVolan++;
        return ze;
      }

      // Vše odeslané ⇒ server.
      final a = await nacistVyzivuDne(
        DateTime(2026, 9, 29),
        zeServeru: server,
        zTelefonu: (_, __) async => [zaznam(1, kcal: 100)],
      );
      expect(a.zdroj, ZdrojVyzivyDne.server);

      // Jídlo bez serverId ⇒ server ho nezná ⇒ telefon.
      final b = await nacistVyzivuDne(
        DateTime(2026, 9, 29),
        zeServeru: server,
        zTelefonu: (_, __) async => [zaznam(1, kcal: 100, serverId: null)],
      );
      expect(b.zdroj, ZdrojVyzivyDne.telefon);
      expect(b.kcal.soucet, 100);
      expect(serverVolan, 1);

      // Server spadne ⇒ telefon.
      final c = await nacistVyzivuDne(
        DateTime(2026, 9, 29),
        zeServeru: (_) async => throw Exception('offline'),
        zTelefonu: (_, __) async => [zaznam(1, kcal: 50)],
      );
      expect(c.zdroj, ZdrojVyzivyDne.telefon);
      expect(c.kcal.soucet, 50);
    });

    test('hranice dne přes kalendářní datum (i přes změnu času)', () {
      final h = hraniceDne(DateTime(2026, 10, 25, 15));
      expect(h.zacatek, DateTime(2026, 10, 25));
      expect(h.konec, DateTime(2026, 10, 26));
      expect(datumProServer(DateTime(2026, 3, 5, 23)), '2026-03-05');
    });
  });

  group('rozsah „Den" — posun šipkami', () {
    test('⭐ ← o den zpět, → do budoucna nejde', () {
      final dnes = DateTime(2026, 9, 29, 10);
      expect(posunDne(DateTime(2026, 9, 29), -1, dnes: dnes),
          DateTime(2026, 9, 28),);
      expect(posunDne(DateTime(2026, 9, 1), -1, dnes: dnes),
          DateTime(2026, 8, 31),);
      expect(posunDne(DateTime(2026, 9, 29), 1, dnes: dnes),
          DateTime(2026, 9, 29),);
      final l10n = lookupAppLocalizations(const Locale('cs'));
      expect(popisDne(l10n, DateTime(2026, 9, 29), dnes: dnes), 'Dnes');
      expect(popisDne(l10n, DateTime(2026, 9, 28), dnes: dnes), 'Včera');
      expect(popisDne(l10n, DateTime(2026, 9, 1), dnes: dnes), '1. 9. 2026');
    });
  });

  group('⛔ makra NEOVLIVNÍ návrh dávky', () {
    MealEntity m({double? kcal, double? b, double? t, double? v}) => MealEntity(
          id: 1,
          name: 'Pizza',
          defaultPortionUnit: 'ks',
          defaultPortionValue: 1,
          isFavorite: false,
          carbsGrams: 80,
          kcal: kcal,
          proteinG: b,
          fatG: t,
          fiberG: v,
        );

    test('⭐ vstupy karty dávky jsou stejné s makry i bez nich', () {
      for (final porce in ['1', '0,5', '2']) {
        final bez = vstupyKartyDavky(porceText: porce, meal: m())!;
        final s = vstupyKartyDavky(
          porceText: porce,
          meal: m(kcal: 5000, b: 2000, t: 2000, v: 2000),
        )!;
        expect(s.porce, bez.porce);
        expect(s.sacharidyG, bez.sacharidyG);
        expect(s.bezSacharidu, bez.bezSacharidu);
      }
    });

    test('⭐ statická pojistka: výpočet dávky a karta návrhu nečtou makra ani '
        'snímek výživy', () {
      final zakazane = RegExp(
        r'\b(kcal|proteinG|fatG|fiberG|portionGrams|nutritionCarbsG|'
        r'nutritionKcal|nutritionProteinG|nutritionFatG|nutritionFiberG|'
        r'NutritionValues|snimekZKatalogu)\b',
      );
      for (final cesta in [
        'lib/presentation/pages/quick_add/carbs_scaler.dart',
        'lib/presentation/pages/quick_add/bolus_calculator_cubit.dart',
        'lib/presentation/widgets/meal_insight_card.dart',
        'lib/data/remote/bolus_calculator_api_client.dart',
        'lib/presentation/pages/quick_add/bolus_offer_after_meal.dart',
      ]) {
        final f = File(cesta);
        expect(f.existsSync(), isTrue, reason: cesta);
        expect(
          zakazane.hasMatch(f.readAsStringSync()),
          isFalse,
          reason: '$cesta nesmí číst makra (⛔ do dávky)',
        );
      }
    });
  });
}
