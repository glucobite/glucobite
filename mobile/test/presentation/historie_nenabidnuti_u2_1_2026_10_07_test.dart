// ⭐ U2-1 C (7. 10. 2026): appka řekne, PROČ se dávka „Z historie" nenabízí
// (DK11 — „návrh / nevíme proč / vědomě nenabízíme proč", nikdy prázdno).
//
// Dnes (HEAD před U2-1) karta ukáže jen „Z historie: jen 2 podání — zatím
// informativně" (nebo vůbec nic, když použitelné podání není žádné) a důvod
// neřekne; `HistorieNabidka` ani `duvodyNenabidnutiHistorie` neexistují ⇒
// tahle sada dnes nejde ani přeložit a po opravě projde.
//
// ⛔ Výpočet dávky, práh 3 podání ani pravidla úspěchu se nemění — testuje se
// jen čtení pole `historie_nabidka` ze serveru a text na kartě.
//
//     přes .\scripts\gb.ps1 mobil
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/historie_nenabidnuti.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));
final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _sk = lookupAppLocalizations(const Locale('sk'));

Map<String, dynamic> _pole({
  int zapocteno = 2,
  int celkem = 2,
  int ceka = 0,
  int nelze = 0,
  int neuspech = 0,
  int sdileny = 0,
  int bezDavky = 0,
  int? jina = 0,
  bool bezMealId = false,
}) =>
    <String, dynamic>{
      'min_podani': 3,
      'meal_id_chybi': bezMealId,
      'celkem': celkem,
      'ceka_na_vyhodnoceni': ceka,
      'nelze_posoudit': nelze,
      'neuspech': neuspech,
      'uspech': zapocteno + sdileny + bezDavky + (jina ?? 0),
      'sdileny_bolus': sdileny,
      'bez_vlastni_davky': bezDavky,
      'pouzitelna': zapocteno + (jina ?? 0),
      'zapocteno': zapocteno,
      'jina_skupina_iob': jina,
      'nabizi_se': zapocteno >= 3,
    };

List<String>? _duvody(
  Map<String, dynamic>? pole, {
  int mealId = 23,
  int zapocteno = 2,
  bool poslano = true,
  AppLocalizations? l,
}) =>
    duvodyNenabidnutiHistorie(
      l: l ?? _cs,
      mealId: mealId,
      zapocteno: zapocteno,
      poslano: poslano,
      h: pole == null ? null : HistorieNabidka.fromJson(pole),
    );

void main() {
  group('U2-1 C — důvody (čistá funkce)', () {
    test('čeká na vyhodnocení ⇒ řádek „Čeká na vyhodnocení: 1" '
        '(_2026_10_07)', () {
      final r = _duvody(_pole(zapocteno: 2, celkem: 3, ceka: 1))!;
      expect(r.first, contains('jen 2 z 3'));
      expect(r, contains(_cs.historieDuvodCeka(1)));
      expect(r.join('\n'), contains('Čeká na vyhodnocení: 1'));
      expect(r.last, _cs.historieDuvodPribude(3));
    });

    test('nelze posoudit (mezera CGM) ⇒ řádek s důvodem (_2026_10_07)', () {
      final r = _duvody(_pole(zapocteno: 1, celkem: 3, nelze: 2))!;
      expect(r.join('\n'), contains('Nelze posoudit: 2'));
      expect(r.join('\n'), contains('mezera v CGM'));
    });

    test('jen 2 z 3 bez dalších důvodů ⇒ hlavička + „nabídne se samo" '
        '(_2026_10_07)', () {
      final r = _duvody(_pole(zapocteno: 2, celkem: 2))!;
      expect(r, [_cs.historieNenabiziSe(2, 3), _cs.historieDuvodPribude(3)]);
    });

    test('chybí vlastní dávka + sdílený bolus + neúspěch + jiná skupina IOB '
        '(_2026_10_07)', () {
      final r = _duvody(_pole(
        zapocteno: 0,
        celkem: 6,
        neuspech: 1,
        sdileny: 1,
        bezDavky: 2,
        jina: 2,
      ),)!;
      final t = r.join('\n');
      expect(t, contains('Bez vlastní dávky: 2'));
      expect(t, contains('Sdílený bolus: 1'));
      expect(t, contains('Neúspěšné: 1'));
      expect(t, contains('Jiné množství aktivního inzulinu: 2'));
      expect(r.first, contains('jen 0 z 3'));
    });

    test('žádný záznam ⇒ řekne to (ne prázdno) (_2026_10_07)', () {
      final r = _duvody(_pole(zapocteno: 0, celkem: 0))!;
      expect(r, contains(_cs.historieDuvodZadnyZaznam));
    });

    test('starší server bez pole ⇒ „nevíme — server důvod neposílá" '
        '(_2026_10_07)', () {
      final r = _duvody(null, poslano: false, zapocteno: 2)!;
      expect(r, [_cs.historieDuvodServerNeposila(2, 3)]);
      expect(r.single, contains('server důvod neposílá'));
    });

    test('server pole poslal jako null ⇒ „teď nevíme" (_2026_10_07)', () {
      final r = _duvody(null, poslano: true, zapocteno: 1)!;
      expect(r, [_cs.historieDuvodNespocitano(1, 3)]);
    });

    test('jídlo bez serverového id ⇒ vědomě nenabízíme proč (_2026_10_07)', () {
      expect(_duvody(null, mealId: 0, poslano: false),
          [_cs.historieDuvodBezMealId],);
      expect(_duvody(_pole(bezMealId: true)), [_cs.historieDuvodBezMealId]);
    });

    test('historie se nabízí (≥ 3) ⇒ žádný box (_2026_10_07)', () {
      expect(_duvody(_pole(zapocteno: 3, celkem: 3)), isNull);
      expect(_duvody(null, poslano: false, zapocteno: 4), isNull);
    });

    test('návrh skončil z jiného důvodu (zapocteno null) ⇒ žádný box — '
        'vysvětluje zpráva návrhu (_2026_10_07)', () {
      final pole = _pole()..['zapocteno'] = null;
      expect(_duvody(pole), isNull);
    });

    test('texty jsou i v EN a SK (_2026_10_07)', () {
      final en = _duvody(_pole(zapocteno: 2, celkem: 3, ceka: 1), l: _en)!;
      expect(en.first, contains('only 2 of the 3'));
      expect(en.join('\n'), contains('Waiting for evaluation: 1'));
      final sk = _duvody(_pole(zapocteno: 2, celkem: 3, nelze: 1), l: _sk)!;
      expect(sk.join('\n'), contains('Nedá sa posúdiť: 1'));
      expect(_duvody(null, poslano: false, l: _en)!.single,
          contains('does not send the reason'),);
    });
  });

  group('U2-1 C — čtení odpovědi', () {
    Map<String, dynamic> zaklad() => <String, dynamic>{
          'suggested_dose': 4.0,
          'confidence': 'low',
          'midi_count': 2,
          'warnings': <String>[],
        };

    test('bez klíče ⇒ nepřišlo (starší server) (_2026_10_07)', () {
      final s = BolusSuggestionResponse.fromJson(zaklad());
      expect(s.historieNabidkaPoslana, isFalse);
      expect(s.historieNabidka, isNull);
    });

    test('klíč s null ⇒ poslal, ale nespočítal (_2026_10_07)', () {
      final s = BolusSuggestionResponse.fromJson(
        zaklad()..['historie_nabidka'] = null,
      );
      expect(s.historieNabidkaPoslana, isTrue);
      expect(s.historieNabidka, isNull);
    });

    test('počty podle stavu se načtou (_2026_10_07)', () {
      final s = BolusSuggestionResponse.fromJson(
        zaklad()..['historie_nabidka'] = _pole(ceka: 1, nelze: 2, celkem: 5),
      );
      final h = s.historieNabidka!;
      expect(h.cekaNaVyhodnoceni, 1);
      expect(h.nelzePosoudit, 2);
      expect(h.zapocteno, 2);
      expect(h.minPodani, 3);
      expect(s.suggestedDose, 4.0); // 🔒 dávka beze změny
    });
  });

  group('U2-1 C — karta návrhu', () {
    late AppDatabase db;
    late MockBolusApi api;
    late BolusSuggestionResponse odpoved;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      when(() => api.suggest(
            mealId: any(named: 'mealId'),
            portions: any(named: 'portions'),
            currentCgm: any(named: 'currentCgm'),
            currentIob: any(named: 'currentIob'),
            currentTrend: any(named: 'currentTrend'),
            currentTrendRate: any(named: 'currentTrendRate'),
            carbsGrams: any(named: 'carbsGrams'),
            currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
            cgmFresh: any(named: 'cgmFresh'),
            clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
            clientDoseCount5h: any(named: 'clientDoseCount5h'),
            clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          ),).thenAnswer((_) async => odpoved);
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-1',
          userId: 1,
          value: 6.0,
          timestamp: now.subtract(const Duration(minutes: 2)),
          source: 'dexcom_share',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<BolusCalculatorCubit> pumpCard(
      WidgetTester tester, {
      double? carbs = 60,
    }) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 100, carbsGrams: carbs),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: BlocProvider<BolusCalculatorCubit>.value(
              value: cubit,
              child: MealInsightCard(
                mealId: 1,
                mealName: 'Burrito',
                portions: 100,
                portionUnit: 'g',
                onConfirm: (_) {},
                onCancel: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      return cubit;
    }

    Map<String, dynamic> navrh({Map<String, dynamic>? pole, bool klic = true}) {
      final now = DateTime.now();
      return <String, dynamic>{
        'suggestion_id': 7,
        'suggested_dose': 6.0,
        'confidence': 'low',
        'midi_count': 2,
        'warnings': <String>[],
        'primary_source': 'icr',
        'icr_suggestion': <String, dynamic>{'dose': 6.0},
        'midi_suggestion': <String, dynamic>{
          'dose': 9.0,
          'count': 2,
          'informativni': true,
          'min_podani': 3,
        },
        if (klic) 'historie_nabidka': pole,
        'generated_at': now.toIso8601String(),
        'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
      };
    }

    Finder vBoxu(String text) => find.descendant(
          of: find.byKey(const Key('bolus_historie_duvod')),
          matching: find.textContaining(text),
        );

    testWidgets('jen 2 z 3 + nelze posoudit ⇒ box s důvodem, dávka beze '
        'změny (_2026_10_07)', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        navrh(pole: _pole(zapocteno: 2, celkem: 3, nelze: 1)),
      );
      final cubit = await pumpCard(tester);
      expect(cubit.state, isA<BolusCalcReady>());
      expect(find.byKey(const Key('bolus_historie_duvod')), findsOneWidget);
      expect(vBoxu('jen 2 z 3'), findsOneWidget);
      expect(vBoxu('Nelze posoudit: 1'), findsOneWidget);
      expect(find.text('6.0 U'), findsOneWidget); // 🔒 dávka beze změny
      await tester.runAsync(cubit.close);
    });

    testWidgets('starší server bez pole ⇒ „důvod nevíme (server ho '
        'neposílá)", karta funguje dál (_2026_10_07)', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(navrh(klic: false));
      final cubit = await pumpCard(tester);
      expect(cubit.state, isA<BolusCalcReady>());
      expect(vBoxu('server důvod neposílá'), findsOneWidget);
      expect(find.text('6.0 U'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('bez dávky (bez sacharidů, málo historie) ⇒ i na kartě '
        '„Dávku zatím nespočítám" box s důvodem (_2026_10_07)', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(<String, dynamic>{
        'suggested_dose': null,
        'confidence': 'insufficient',
        'midi_count': 1,
        'message': 'Málo historie.',
        'missing_inputs': <String>['carbs', 'meal_history'],
        'warnings': <String>[],
        'breakdown': <String, dynamic>{
          'guardrails_applied': <String>['G7_insufficient_data'],
        },
        'historie_nabidka':
            _pole(zapocteno: 1, celkem: 3, ceka: 1, bezDavky: 1),
      });
      final cubit = await pumpCard(tester, carbs: null);
      expect(cubit.state, isA<BolusCalcNoData>());
      expect(vBoxu('jen 1 z 3'), findsOneWidget);
      expect(vBoxu('Čeká na vyhodnocení: 1'), findsOneWidget);
      expect(vBoxu('Bez vlastní dávky: 1'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('historie se nabízí (3 podání) ⇒ žádný box (_2026_10_07)',
        (tester) async {
      final j = navrh(pole: _pole(zapocteno: 3, celkem: 3));
      j['primary_source'] = 'midi';
      j['midi_count'] = 3;
      (j['midi_suggestion'] as Map<String, dynamic>)
        ..['count'] = 3
        ..['informativni'] = false;
      odpoved = BolusSuggestionResponse.fromJson(j);
      final cubit = await pumpCard(tester);
      expect(find.byKey(const Key('bolus_historie_duvod')), findsNothing);
      await tester.runAsync(cubit.close);
    });
  });
}
