// 🌗 RUN8 B9 (5. 11. 2026), fáze 2 — snímky klíčových částí appky
// v TMAVÉM (dnes) a SVĚTLÉM (nově) režimu.
//
// Vždy (každý běh `gb.ps1 mobil`):
//  * scéna se vykreslí v obou režimech bez chyby,
//  * pixel v rohu = pozadí tématu (tmavý = dnešní #131009, světlý #F7F3EE),
//  * ve světlém režimu není v textech scény žádná „tmavá" barva textu z
//    dnešní palety (světlý text na světlém pozadí = nečitelné).
//
// PNG do `docs/design/obrazky/` se zapíše JEN s proměnnou prostředí
// `GB_SNIMKY=1` (běžný běh repo nemění):
//     $env:GB_SNIMKY = '1'; .\scripts\gb.ps1 test
import 'dart:io';
import 'dart:ui' as ui;

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/ds/app_button.dart';
import 'package:mobile/presentation/widgets/ds/app_card.dart';
import 'package:mobile/presentation/widgets/ds/app_chip.dart';
import 'package:mobile/presentation/widgets/ds/app_toggle.dart';
import 'package:mobile/presentation/widgets/ds/big_glucose_readout.dart';
import 'package:mobile/presentation/widgets/ds/list_rows.dart';
import 'package:mobile/presentation/widgets/ds/section_label.dart';
import 'package:mobile/presentation/widgets/ds/stat_tile.dart';
import 'package:mobile/presentation/widgets/ds/status_badge.dart';
import 'package:mobile/presentation/widgets/ds/tir_bar.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart';

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

const _sirka = 390.0;
const _vyska = 844.0;
const _pomer = 2.0;

final bool _ulozit = Platform.environment['GB_SNIMKY'] == '1';

Future<void> _nactiFonty() async {
  final hanken = FontLoader('HankenGrotesk');
  for (final w in ['Regular', 'Medium', 'SemiBold', 'Bold', 'ExtraBold']) {
    final f = File('assets/fonts/HankenGrotesk-$w.ttf');
    hanken.addFont(
      Future.value(ByteData.sublistView(f.readAsBytesSync())),
    );
  }
  await hanken.load();
  // Ikony Materialu (bez nich se kreslí čtverečky). Když SDK font
  // nenajdeme, snímek je jen bez ikon — test kvůli tomu nepadá.
  final root = Platform.environment['FLUTTER_ROOT'];
  if (root != null) {
    final f = File(
      '$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
    );
    if (f.existsSync()) {
      final ikony = FontLoader('MaterialIcons')
        ..addFont(Future.value(ByteData.sublistView(f.readAsBytesSync())));
      await ikony.load();
    }
  }
}

Map<String, dynamic> _navrhDavky() {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 914,
    'suggested_dose': 6.2,
    'primary_source': 'icr',
    'confidence': 'high',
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

/// Scéna „stavebnice": velké číslo glykémie (nízko), odznaky, TIR,
/// dlaždice, řádky, tlačítka, čipy, přepínač.
Widget _stavebnice() => ListView(
      padding: const EdgeInsets.all(16),
      children: const [
        SectionLabel('Glykémie'),
        AppCard(child: BigGlucoseReadout(value: 3.2, trendText: '↘')),
        SizedBox(height: 12),
        AppCard(child: BigGlucoseReadout(value: 12.4, trendText: '↗')),
        SizedBox(height: 12),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            StatusBadge(label: 'V rozmezí', kind: StatusBadgeKind.good),
            StatusBadge(label: 'Pozor', kind: StatusBadgeKind.warn),
            StatusBadge(label: 'Nízko', kind: StatusBadgeKind.bad),
            StatusBadge(label: 'Info', kind: StatusBadgeKind.info),
            StatusBadge(label: 'Neutrální'),
          ],
        ),
        SizedBox(height: 12),
        AppCard(child: TirBar(inPct: 72, lowPct: 4, highPct: 24)),
        SizedBox(height: 12),
        StatTilesRow(
          tiles: [
            StatTile(label: 'Průměr', value: '7,4'),
            StatTile(label: 'TIR', value: '72 %'),
            StatTile(label: 'CV', value: '31 %'),
          ],
        ),
        SizedBox(height: 12),
        AppCard(
          padding: EdgeInsets.symmetric(horizontal: 12),
          child: Column(
            children: [
              DsListRow(
                icon: Icons.restaurant,
                title: 'Oběd',
                meta: '70 g sacharidů',
                rightVal: '6,2 U',
                time: '12:30',
              ),
              MenuRow(icon: Icons.settings, title: 'Nastavení', sub: 'Vzhled'),
            ],
          ),
        ),
        SizedBox(height: 12),
        AppButton(label: 'Potvrdit dávku'),
        SizedBox(height: 8),
        AppButton(label: 'Upravit', variant: AppButtonVariant.soft),
        SizedBox(height: 8),
        Row(
          children: [
            AppChip(label: 'Vybraný', active: true),
            SizedBox(width: 8),
            AppChip(label: 'Nevybraný'),
            Spacer(),
            AppToggle(value: true),
            SizedBox(width: 8),
            AppToggle(value: false),
          ],
        ),
      ],
    );

Future<void> _vyfot(
  WidgetTester tester, {
  required String jmeno,
  required ThemeData tema,
  required Widget body,
}) async {
  final klic = GlobalKey();
  await tester.pumpWidget(
    RepaintBoundary(
      key: klic,
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: tema,
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SafeArea(child: body)),
      ),
    ),
  );
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
  final barvy = tema.extension<GbColors>()!;

  // ⭐ Ve světlém režimu žádný text v barvě světlého písma tmavé palety.
  if (!barvy.isDark) {
    const svetlePismo = <int>{
      0xFFF4EEE6, // DT.text
      0xFFB8AC9E, // DT.text2
      0xFFA09383, // DT.text3
    };
    for (final rp in tester.renderObjectList<RenderParagraph>(
      find.byType(RichText),
    )) {
      final c = rp.text.style?.color;
      expect(svetlePismo.contains(c?.toARGB32()), isFalse,
          reason: '$jmeno: text „${rp.text.toPlainText()}" má barvu $c',);
    }
  }

  final boundary =
      klic.currentContext!.findRenderObject()! as RenderRepaintBoundary;
  final png = await tester.runAsync(() async {
    final img = await boundary.toImage(pixelRatio: _pomer);
    final raw = await img.toByteData();
    // Pixel (2, 2) = pozadí obrazovky.
    final r = raw!.getUint8(0 + (2 * img.width + 2) * 4);
    final g = raw.getUint8(1 + (2 * img.width + 2) * 4);
    final b = raw.getUint8(2 + (2 * img.width + 2) * 4);
    final ocek = barvy.bg;
    expect(r, closeTo((ocek.r * 255).round(), 2), reason: '$jmeno R');
    expect(g, closeTo((ocek.g * 255).round(), 2), reason: '$jmeno G');
    expect(b, closeTo((ocek.b * 255).round(), 2), reason: '$jmeno B');
    final data = await img.toByteData(format: ui.ImageByteFormat.png);
    img.dispose();
    return data!.buffer.asUint8List();
  });
  expect(png, isNotNull);
  if (_ulozit) {
    final f = File('../docs/design/obrazky/$jmeno.png');
    f.parent.createSync(recursive: true);
    f.writeAsBytesSync(png!);
  }
}

void main() {
  final rezimy = <String, ThemeData>{
    'tmavy': AppTheme.dark(),
    'svetly': AppTheme.light(),
  };

  setUpAll(_nactiFonty);

  Future<void> velikost(WidgetTester tester) async {
    tester.view.physicalSize = const Size(_sirka * _pomer, _vyska * _pomer);
    tester.view.devicePixelRatio = _pomer;
    addTearDown(tester.view.reset);
  }

  for (final r in rezimy.entries) {
    testWidgets('stavebnice — ${r.key}', (tester) async {
      await velikost(tester);
      await _vyfot(
        tester,
        jmeno: 'b9-stavebnice-${r.key}',
        tema: r.value,
        body: _stavebnice(),
      );
    });

    testWidgets('léčba hypa (RescueDialog) — ${r.key}', (tester) async {
      await velikost(tester);
      SharedPreferences.setMockInitialValues(<String, Object>{});
      await GetIt.instance.reset();
      addTearDown(GetIt.instance.reset);
      await _vyfot(
        tester,
        jmeno: 'b9-hypo-${r.key}',
        tema: r.value,
        body: const SingleChildScrollView(child: RescueDialog(cgmValue: 3.1)),
      );
    });
  }

  group('karta dávky', () {
    late AppDatabase db;
    late _MockBolusApi api;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      RozpisVypoctuStore.zobrazitAutomaticky.value = true;
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = _MockBolusApi();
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
        (_) async => BolusSuggestionResponse.fromJson(_navrhDavky()),
      );
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-b9',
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
      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
      await GetIt.instance.reset();
      await db.close();
    });

    for (final r in rezimy.entries) {
      testWidgets('karta dávky — ${r.key}', (tester) async {
        await velikost(tester);
        final cubit = BolusCalculatorCubit(
          api: api,
          glucoseDao: db.glucoseReadingDao,
          insulinDao: db.insulinDoseDao,
        );
        await tester.runAsync(
          () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 70),
        );
        await _vyfot(
          tester,
          jmeno: 'b9-karta-davky-${r.key}',
          tema: r.value,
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
        );
        await tester.runAsync(cubit.close);
      });
    }
  });
}
