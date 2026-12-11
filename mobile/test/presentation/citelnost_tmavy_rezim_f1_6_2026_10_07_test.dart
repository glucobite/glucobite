// ⭐ F1-6 (7. 10. 2026): barevné boxy s BEZPEČNOSTNÍMI varováními na kartě
// návrhu dávky (`meal_insight_card.dart`) byly v tmavém režimu appky
// NEČITELNÉ — stejná příčina jako F1-1 (commit 1e3d3821):
// text natvrdo `Colors.grey.shade900` (#212121) / `shade800` (#424242)
// na průsvitném barevném pozadí (oranžová / jantarová / modrá s alfou
// 0,12–0,30) ⇒ na tmavé kartě (DT.surface #1E1810) kontrast ≈ 1–2 : 1
// (WCAG chce ≥ 4,5).
//
// Hlídané boxy: strop aktivního inzulinu (`bolus_iob_strop`), nedávno
// léčená hypoglykémie (`rescueRecentDisclaimer`), „Počítáno z glukometru"
// (`bolus_z_glukometru`), nemoc, nízká regenerace, pizza efekt, „Vysoký
// aktivní inzulín" + „Snězte sacharidy", konflikt CGM × glukometr,
// „Není aktuální CGM", „Dávky nejsou sladěné", USDA vláknina.
//
// „Dnes padá" (HEAD před F1-6): každý z těch textů měl barvu #212121 /
// #424242 ⇒ widgetové testy níž by padly na kontrastu (doklad: záporná
// kontrola s dřívějšími barvami) a statická kontrola by našla
// `Colors.grey.shade900` u `TextStyle`. Po opravě (barva z
// `colorScheme.onSurface`) projde v tmavém i světlém tématu.
//
// ⛔ Mění se jen barva textu — texty, pozadí boxů, výpočet dávky ani
// alarmy ne.
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

/// Cubit, kterému test nastaví stav přímo (bez serveru) — karta se
/// vykreslí přesně v daném stavu.
class _StavCubit extends BolusCalculatorCubit {
  _StavCubit({
    required super.api,
    required super.glucoseDao,
    required super.insulinDao,
  });

  void nastav(BolusCalcState stav) => emit(stav);
}

double _kontrast(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

/// Odpověď `suggest` s IOB stropem a pizza efektem.
BolusSuggestionResponse _navrh() {
  final now = DateTime.now();
  return BolusSuggestionResponse.fromJson(<String, dynamic>{
    'suggestion_id': 61,
    'suggested_dose': 10.0,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 0,
    'warnings': <String>[],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': 10.0,
      'icr': 10.0,
      'carbs_grams': 180.0,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 18.0,
      'correction': 0.0,
      'iob_adjustment': -6.0,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[],
      'target_cgm': 6.0,
      'isf': 2.0,
      'isf_source': 'manual',
    },
    'iob_strop': <String, dynamic>{
      'iob': 6.0,
      'davka_bez_stropu': 12.0,
      'davka_se_stropem': 10.0,
      'strop_u': 16.0,
      'na_strope': false,
      'text': '🛑 Strop aktivního inzulinu: 10.0 U.',
      'text_odkryti': 'Bez stropu appka spočítala 12.0 U.',
      'reason': null,
    },
    'delayed_absorption': <String, dynamic>{
      'detected': true,
      'source': 'declared',
    },
  });
}

/// Pozadí, na kterých boxy skutečně leží: povrch karty i pozadí Scaffoldu.
List<Color> _zakladniPozadi(ThemeData tema) =>
    <Color>[tema.colorScheme.surface, tema.scaffoldBackgroundColor];

/// Barvy pozadí boxů na kartě (dřívější stav F1-6 pro zápornou kontrolu).
final List<Color> _barvyBoxu = <Color>[
  Colors.orange.withValues(alpha: 0.25),
  Colors.orange.withValues(alpha: 0.28),
  Colors.amber.withValues(alpha: 0.30),
  Colors.amber.withValues(alpha: 0.12),
  Colors.lightBlue.withValues(alpha: 0.22),
  Colors.green.withValues(alpha: 0.20),
  Colors.blueGrey.withValues(alpha: 0.15),
];

/// Nejbližší předek s barevnou `BoxDecoration` (= box varování).
Finder _boxKolem(Finder text) => find
    .ancestor(
      of: text.first,
      matching: find.byWidgetPredicate(
        (w) =>
            w is Container &&
            w.decoration is BoxDecoration &&
            (w.decoration! as BoxDecoration).color != null,
      ),
    )
    .first;

/// Ověří, že KAŽDÝ text (i ikona) v boxu má kontrast ≥ 4,5 : 1 proti
/// skutečnému pozadí boxu (průsvitná barva boxu přes povrch karty i přes
/// pozadí Scaffoldu — bere se horší z obou). Text uvnitř tlačítek se
/// nebere (barvu tlačítka určuje téma, F1-6 na ni nesahá).
void _overBox(WidgetTester tester, ThemeData tema, Finder box, String jmeno) {
  expect(box, findsOneWidget, reason: 'box „$jmeno" na kartě není');
  final dekor = tester.widget<Container>(box).decoration! as BoxDecoration;
  final barvaBoxu = dekor.color!;
  final pozadi = _zakladniPozadi(tema)
      .map((z) => Color.alphaBlend(barvaBoxu, z))
      .toList();

  final texty = find.descendant(of: box, matching: find.byType(RichText));
  final prvky = texty.evaluate().where((e) {
    var vTlacitku = false;
    e.visitAncestorElements((a) {
      if (a.widget is ButtonStyleButton) {
        vTlacitku = true;
        return false;
      }
      return a.widget != tester.widget(box);
    });
    return !vTlacitku;
  }).toList();
  expect(prvky, isNotEmpty, reason: 'box „$jmeno" nemá žádný text');
  for (final e in prvky) {
    final rt = e.widget as RichText;
    final barva = rt.text.style?.color;
    final obsah = rt.text.toPlainText();
    expect(barva, isNotNull, reason: '„$jmeno": text „$obsah" nemá barvu');
    for (final p in pozadi) {
      expect(
        _kontrast(barva!, p),
        greaterThanOrEqualTo(4.5),
        reason: '„$jmeno": text „$obsah" je nečitelný: $barva na $p',
      );
    }
  }
}

void main() {
  late AppDatabase db;
  late MockBolusApi api;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = MockBolusApi();
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  Future<_StavCubit> pumpCard(
    WidgetTester tester,
    ThemeData tema,
    BolusCalcState stav,
  ) async {
    tester.view.physicalSize = const Size(1000, 9000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final cubit = _StavCubit(
      api: api,
      glucoseDao: db.glucoseReadingDao,
      insulinDao: db.insulinDoseDao,
    )..nastav(stav);
    await tester.pumpWidget(
      MaterialApp(
        theme: tema,
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: BlocProvider<BolusCalculatorCubit>.value(
            value: cubit,
            child: MealInsightCard(
              mealId: 1,
              mealName: 'Pizza',
              portions: 1,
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

  BolusCalcReady stavReady() => BolusCalcReady(
        suggestion: _navrh(),
        currentCgm: 9.4,
        currentIob: 6.0,
        currentTrend: 'stable',
        cgmTimestamp: DateTime.now().subtract(const Duration(minutes: 3)),
        doseFingerprint: 'f1-6',
        editedDose: 10.0,
        sickDayDetected: true,
        sickDayNadpis: 'Tělo pod zátěží',
        sickDayText: 'Text nemoci ze serveru.',
        recoveryLow: true,
        recentRescueMinutesAgo: 18,
        zGlukometru: true,
        stropOdkryt: true,
      );

  Future<void> overReady(WidgetTester tester, ThemeData tema) async {
    final cubit = await pumpCard(tester, tema, stavReady());
    _overBox(
      tester,
      tema,
      find.byKey(const Key('bolus_iob_strop')),
      'strop aktivního inzulinu',
    );
    expect(
      find.byKey(const Key('bolus_iob_strop_odkryto')),
      findsOneWidget,
    ); // i odkrytá dávka bez stropu je hlídaná
    _overBox(
      tester,
      tema,
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      _boxKolem(find.textContaining('jste léčili hypoglykémii')),
      'nedávno léčená hypoglykémie',
    );
    _overBox(
      tester,
      tema,
      find.byKey(const Key('bolus_z_glukometru')),
      'počítáno z glukometru',
    );
    _overBox(
      tester,
      tema,
      find.byKey(const Key('bolus_sick_day')),
      'nemoc',
    );
    _overBox(
      tester,
      tema,
      _boxKolem(find.byKey(const Key('bolus_recovery_low'))),
      'nízká regenerace',
    );
    _overBox(
      tester,
      tema,
      _boxKolem(find.textContaining('Pizza efekt')),
      'pizza efekt',
    );
    await tester.runAsync(cubit.close);
  }

  Future<void> overOstatniStavy(WidgetTester tester, ThemeData tema) async {
    final ted = DateTime.now();
    final stavy = <(BolusCalcState, List<(String, String)>)>[
      (
        BolusCalcEatCarbs(
          suggestion: _navrh(),
          currentCgm: 5.1,
          currentIob: 7.0,
          recommendedCarbsG: 15,
          reason: 'Aktivní inzulin pokryje víc, než je potřeba.',
          zGlukometru: true,
        ),
        <(String, String)>[
          ('Vysoký aktivní inzulín', 'vysoký aktivní inzulín'),
          ('Snězte ~15g sacharidů', 'snězte sacharidy'),
        ],
      ),
      (
        BolusCalcGlukometrKonflikt(
          cgmHodnota: 8.1,
          cgmCas: ted,
          glukometrHodnota: 3.6,
          glukometrCas: ted,
          currentIob: 1.0,
        ),
        <(String, String)>[
          ('CGM a glukometr se liší', 'konflikt CGM × glukometr'),
        ],
      ),
      (
        const BolusCalcStaleCgm(
          currentIob: 1.0,
          lastCgmValue: 6.2,
          lastReadingAgeMinutes: 40,
        ),
        <(String, String)>[('Není aktuální CGM', 'není aktuální CGM')],
      ),
      (
        const BolusCalcIobUnsynced(
          currentIob: 3.0,
          unsyncedIob: 2.0,
          unsyncedDoseCount: 1,
        ),
        <(String, String)>[
          ('Dávky nejsou sladěné se serverem', 'dávky nejsou sladěné'),
        ],
      ),
    ];
    for (final (stav, boxy) in stavy) {
      final cubit = await pumpCard(tester, tema, stav);
      for (final (nadpis, jmeno) in boxy) {
        _overBox(tester, tema, _boxKolem(find.text(nadpis)), jmeno);
      }
      await tester.runAsync(cubit.close);
    }
  }

  Future<void> overUsda(WidgetTester tester, ThemeData tema) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: tema,
        home: const Scaffold(body: UsdaVlakninaBox()),
      ),
    );
    _overBox(
      tester,
      tema,
      _boxKolem(find.text(kUsdaVlakninaText)),
      'USDA vláknina',
    );
  }

  test('záporná kontrola: dřívější šedé #212121 / #424242 na průsvitných '
      'boxech tmavé karty jsou nečitelné (_2026_10_07)', () {
    // Stav před F1-6 — doklad, proč testy níž dnes (HEAD) padaly.
    final tema = AppTheme.dark();
    for (final box in _barvyBoxu) {
      for (final z in _zakladniPozadi(tema)) {
        final p = Color.alphaBlend(box, z);
        expect(_kontrast(Colors.grey.shade900, p), lessThan(4.5));
        expect(_kontrast(Colors.grey.shade800, p), lessThan(4.5));
        // … a barva z tématu je čitelná:
        expect(
          _kontrast(tema.colorScheme.onSurface, p),
          greaterThanOrEqualTo(4.5),
        );
      }
    }
  });

  test('statická kontrola: v boxech karty dávky, korekce a potraviny už '
      'nezůstala natvrdo tmavá šedá u textu (_2026_10_07)', () {
    // Výjimky: žádné. Komentáře (// …) se nepočítají.
    final vzor = RegExp(r'Colors\.grey\.shade(900|800)|Colors\.black87');
    for (final cesta in <String>[
      'lib/presentation/widgets/meal_insight_card.dart',
      'lib/presentation/pages/korekce/korekce_page.dart',
      'lib/presentation/widgets/nutrition_card.dart',
    ]) {
      final radky = File(cesta).readAsLinesSync();
      final nalezy = <String>[];
      for (var i = 0; i < radky.length; i++) {
        final kod = radky[i].split('//').first;
        if (vzor.hasMatch(kod)) nalezy.add('$cesta:${i + 1}: ${radky[i]}');
      }
      expect(nalezy, isEmpty, reason: nalezy.join('\n'));
    }
  });

  testWidgets('tmavé téma ⇒ varování na kartě dávky (IOB strop, léčená hypo, '
      'glukometr, nemoc, regenerace, pizza) čitelná, kontrast ≥ 4,5 '
      '(_2026_10_07)', (tester) async {
    await overReady(tester, AppTheme.dark());
  });

  testWidgets('tmavé téma ⇒ boxy „sněz sacharidy", konflikt glukometru, '
      'staré CGM a nesladěné dávky čitelné (_2026_10_07)', (tester) async {
    await overOstatniStavy(tester, AppTheme.dark());
  });

  testWidgets('tmavé téma ⇒ USDA vláknina čitelná (_2026_10_07)',
      (tester) async {
    await overUsda(tester, AppTheme.dark());
  });

  testWidgets('světlé téma ⇒ všechna varování čitelná, kontrast ≥ 4,5 '
      '(_2026_10_07)', (tester) async {
    final tema = ThemeData(brightness: Brightness.light, useMaterial3: true);
    await overReady(tester, tema);
    await overOstatniStavy(tester, tema);
    await overUsda(tester, tema);
  });
}
