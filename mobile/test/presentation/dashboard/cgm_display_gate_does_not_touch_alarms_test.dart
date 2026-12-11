// ════════════════════════════════════════════════════════════════════════
// 🔴🔴 NEJDŮLEŽITĚJŠÍ TEST CELÉ ZMĚNY Z 10. 9. 2026
//
// Skrytí čísla na obrazovce je změna ZOBRAZENÍ. ⛔ NIKDY ne rozhodování.
// Alarmy (hypo/hyper/signal-loss) musí dál vyhodnocovat KAŽDÉ čtení, i to,
// které se na obrazovku nedostane. ⭐ Kdyby prázdný displej umlčel alarm,
// je to katastrofa — v appce pro diabetika 1. typu doslova.
//
// Test to dokládá DVĚMA nezávislými způsoby:
//   1. CHOVÁNÍM — tatáž hodnota, kterou karta odmítne nakreslit, projde
//      vstupní bránou alarmové cesty (`acceptAlarmReading`) k vyhodnocení.
//   2. STRUKTUROU — alarmová cesta zobrazovací bránu vůbec nezná (žádný
//      import, žádná zmínka). ⭐ Hranice, kterou nejde omylem překročit.
//
//     cd mobile && flutter test test/presentation/dashboard/cgm_display_gate_does_not_touch_alarms_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  testWidgets(
      '🔴 hodnota, kterou karta ODMÍTNE nakreslit, přesto DOJDE alarmové cestě',
      (tester) async {
    // Hypoglykemická hodnota se starým razítkem — přesně ta kombinace, kde by
    // nedopatření nejvíc bolelo.
    final ts = DateTime.now().subtract(const Duration(hours: 3));
    const value = 3.2;

    // ── 1) OBRAZOVKA: číslo se ⛔ nekreslí ────────────────────────────────
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: CgmCombinedCard(
            state: DashboardState(
              status: DashboardStatus.loaded,
              currentGlucose: GlucoseReading(timestamp: ts, value: value),
              trend: GlucoseTrend.falling,
              cgmSource: 'libre_api',
              hasAnyData: true,
              isDataStale: true,
            ),
          ),
        ),
      ),
    );
    await tester.pump();
    expect(
      find.text('3,2'),
      findsNothing,
      reason: 'nad hodinu se číslo nekreslí — to je ta změna',
    );

    // ── 2) ALARMOVÁ CESTA: TÁŽ hodnota projde k vyhodnocení ───────────────
    // `acceptAlarmReading` je vstupní brána, přes kterou musí projít KAŽDÉ
    // čtení, než se vůbec sáhne na prahy. Když projde, alarmová cesta tu
    // hodnotu DOSTALA — a dál si o ní rozhoduje sama (vlastní max-age gate
    // a signal-loss, viz `checkGlucoseAlarm`), ⛔ ne zobrazovací vrstva.
    final prefs = await SharedPreferences.getInstance();
    expect(
      await BackgroundCgmService.acceptAlarmReading(
        prefs,
        sourceId: 'libre_linkup',
        readingTimestamp: ts,
      ),
      isTrue,
      reason: '⛔ TOHLE je ta věta: skrytí čísla na obrazovce nesmí zabránit '
          'tomu, aby se čtení dostalo k vyhodnocení prahů.',
    );

    // A pojistka proti „opravě", která by bránu obešla naopak: čerstvé čtení
    // z DRUHÉHO zdroje musí projít taky (per-zdroj brána, viz
    // `cgm_alarm_multisource_test.dart`).
    expect(
      await BackgroundCgmService.acceptAlarmReading(
        prefs,
        sourceId: 'dexcom_share',
        readingTimestamp: DateTime.now(),
      ),
      isTrue,
    );
  });

  group('⭐ STRUKTURA: alarmová cesta zobrazovací bránu vůbec nezná', () {
    // ⚠️ Hledá se KÓD i ZMÍNKA — tenhle konkrétní název se v alarmových
    // souborech nemá vyskytovat ani v komentáři, aby nikoho nenapadlo ho
    // „jen na chvilku" použít.
    const forbidden = <String>[
      'GlucoseDisplayGate',
      'glucose_display_freshness',
      'kGlucoseDisplayMaxAge',
    ];

    final alarmPath = <String>[
      'lib/core/services/background_cgm_service.dart',
      'lib/core/services/hypo_prediction_alert.dart',
      'lib/core/services/background_monitor_watchdog.dart',
      'lib/core/services/libre_link_up_service.dart',
      'lib/core/services/dexcom_share_service.dart',
    ];

    for (final path in alarmPath) {
      test('$path ⛔ nesahá na zobrazovací práh', () {
        final f = File(path);
        expect(f.existsSync(), isTrue, reason: 'soubor alarmové cesty zmizel?');
        final src = f.readAsStringSync();
        for (final needle in forbidden) {
          expect(
            src.contains(needle),
            isFalse,
            reason: '⛔ „$needle" nemá v alarmové cestě co dělat. Zobrazení '
                'a rozhodování jsou dvě různé věci a musí jimi zůstat.',
          );
        }
      });
    }

    test('⭐ zobrazovací práh sám sebe označuje jako JEN zobrazení', () {
      // Kdyby někdo ten soubor v budoucnu „zobecnil", tahle kotva padne dřív,
      // než se stihne přilepit na alarmy.
      final src =
          File('lib/core/constants/glucose_display_freshness.dart')
              .readAsStringSync();
      expect(src.contains('checkGlucoseAlarm'), isTrue,
          reason: 'hlavička musí pojmenovat, KUDY alarmy jdou místo toho',);
      expect(src.contains('60'), isTrue,
          reason: 'práh 60 minut musí být v souboru dohledatelný',);
    });
  });
}
