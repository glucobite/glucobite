// R8-C1 (KONTROLA-RUN8, 6. 11. 2026) — štítek spolehlivosti na kartě dávky
// („Spolehlivé" / „Orientační — ověřte" / „Omezené") musí být čitelný
// v OBOU režimech: kontrast textu vůči SKUTEČNÉMU pozadí (poloprůhledný
// podklad štítku složený na nejbližší neprůhlednou plochu pod ním) ≥ 4,5 : 1.
//
// „Dnes spadne": bílé písmo na zelené / oranžové / šedé s alfou 0,35 na bílé
// kartě světlého režimu ≈ 1,3–1,4 : 1.
// ⛔ Jen barvy — logika karty dávky beze změny (návrh dávky jde z mocku).
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

double _kontrast(Color popredi, Color pozadi) {
  final p = popredi.a < 1 ? Color.alphaBlend(popredi, pozadi) : popredi;
  final la = p.computeLuminance();
  final lb = pozadi.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

Map<String, dynamic> _navrh(String confidence) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 915,
    'suggested_dose': 6.2,
    'primary_source': 'icr',
    'confidence': confidence,
    'midi_count': 0,
    'pre_bolus_min': 10,
    'warnings': const <String>[],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': 6.2,
      'icr': 10.0,
      'carbs_grams': 70.0,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 7.0,
      'correction': 0.0,
      'iob_adjustment': 0.0,
      'trend_adjustment': -0.8,
      'guardrails_applied': const <String>[],
      'target_cgm': 6.0,
      'isf': 1.7,
      'isf_source': 'blok',
    },
  };
}

/// Barva plochy, kterou widget sám kreslí (null = průhledný / nic).
Color? _barvaPlochy(Widget w, ThemeData tema) {
  if (w is Container) {
    final d = w.decoration;
    if (d is BoxDecoration && d.color != null) return d.color;
    return w.color;
  }
  if (w is DecoratedBox) {
    final d = w.decoration;
    if (d is BoxDecoration) return d.color;
  }
  if (w is ColoredBox) return w.color;
  if (w is Card) return w.color ?? tema.cardTheme.color ?? tema.cardColor;
  if (w is Material) {
    if (w.type == MaterialType.transparency) return null;
    return w.color ?? tema.canvasColor;
  }
  if (w is Scaffold) return w.backgroundColor ?? tema.scaffoldBackgroundColor;
  return null;
}

/// Skutečné pozadí pod textem: vrstvy od textu nahoru až po první
/// neprůhlednou, pak složené odspodu.
Color _skutecnePozadi(WidgetTester tester, Finder text, ThemeData tema) {
  final vrstvy = <Color>[];
  tester.element(text).visitAncestorElements((e) {
    final c = _barvaPlochy(e.widget, tema);
    if (c != null && c.a > 0) {
      vrstvy.add(c);
      if (c.a >= 1) return false;
    }
    return true;
  });
  var pozadi = tema.scaffoldBackgroundColor;
  for (final c in vrstvy.reversed) {
    pozadi = Color.alphaBlend(c, pozadi);
  }
  return pozadi;
}

void main() {
  late AppDatabase db;
  late _MockBolusApi api;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    RozpisVypoctuStore.zobrazitAutomaticky.value = false;
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = _MockBolusApi();
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);
    final now = DateTime.now();
    await db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: 'dex-r8c1',
        userId: 1,
        value: 7.4,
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

  final rezimy = <String, ThemeData>{
    'svetly': AppTheme.light(),
    'tmavy': AppTheme.dark(),
  };
  const stitky = <String, String>{
    'high': 'Spolehlivé',
    'medium': '⚠ Orientační — ověřte',
    'low': 'Omezené',
  };

  for (final r in rezimy.entries) {
    for (final s in stitky.entries) {
      testWidgets('štítek ${s.key} — ${r.key}: text ≥ 4,5 : 1 vůči pozadí',
          (tester) async {
        // široké okno: testovací písmo (Ahem) je širší než skutečné ⇒ jinak přetečení řádků mimo štítek
        tester.view.physicalSize = const Size(2400, 4000);
        tester.view.devicePixelRatio = 2;
        addTearDown(tester.view.reset);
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
            ),).thenAnswer(
          (_) async => BolusSuggestionResponse.fromJson(_navrh(s.key)),
        );
        final cubit = BolusCalculatorCubit(
          api: api,
          glucoseDao: db.glucoseReadingDao,
          insulinDao: db.insulinDoseDao,
        );
        await tester.runAsync(
          () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 70),
        );
        await tester.pumpWidget(
          MaterialApp(
            theme: r.value,
            locale: const Locale('cs'),
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(12),
                child: BlocProvider<BolusCalculatorCubit>.value(
                  value: cubit,
                  child: MealInsightCard(
                    mealId: 1,
                    mealName: 'Oběd',
                    portions: 1,
                    onConfirm: (_) {},
                    onCancel: () {},
                  ),
                ),
              ),
            ),
          ),
        );
        for (var i = 0; i < 4; i++) {
          await tester.pump(const Duration(milliseconds: 100));
        }
        final f = find.text(s.value);
        expect(f, findsOneWidget);
        final barva = tester.widget<Text>(f).style!.color!;
        final pozadi = _skutecnePozadi(tester, f, r.value);
        final pomer = _kontrast(barva, pozadi);
        expect(pomer, greaterThanOrEqualTo(4.5),
            reason: '${s.value} (${r.key}) = ${pomer.toStringAsFixed(2)} : 1',);
        await tester.runAsync(cubit.close);
      });
    }
  }
}
