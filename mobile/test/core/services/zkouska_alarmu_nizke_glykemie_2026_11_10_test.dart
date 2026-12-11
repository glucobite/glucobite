// 🧪 RUN9c (10. 11. 2026): tlačítko „Vyzkoušet alarm nízké glykémie".
//
// Požadavek: „Vyzkoušet notifikaci" jde jiným kanálem než skutečný hypo alarm
// a neověří přebití Nerušit. Nové tlačítko musí jít STEJNOU cestou jako
// skutečný alarm (kanál, důležitost, CATEGORY_ALARM, přebití Nerušit),
// být jasně označené jako ZKOUŠKA a ⛔ nic nezapsat jako skutečný alarm.
//
// (A) tlačítko existuje s textem z l10n,
// (B) zkouška volá TUTÉŽ zobrazovací funkci a TENTÝŽ výběr kanálu jako
//     skutečný hypo alarm v `_fireThresholdAlarm`,
// (C) titulek i text nesou označení zkoušky (cs / en / sk),
// (D) ⛔ žádný zápis do historie alarmů / serveru / dedupu / fronty / eskalací.
//
// ⭐ Měřidlo měří KÓD, ⛔ ne komentáře (`_bezKomentaru`).
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/background_monitor_watchdog.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/zkouska_alarmu_tile.dart';

String _bezKomentaru(String zdroj) => zdroj
    .split('\n')
    .where((r) => !r.trimLeft().startsWith('//'))
    .join('\n');

String _zdroj(String cesta) {
  final f = File(cesta);
  if (!f.existsSync()) fail('⛔ Nenašel jsem $cesta');
  return _bezKomentaru(f.readAsStringSync());
}

/// Tělo statické metody od hlavičky po další `\n  static ` / `\n}`.
String _metoda(String zdroj, String hlavicka) {
  final i = zdroj.indexOf(hlavicka);
  if (i < 0) fail('⛔ `$hlavicka` v souboru není.');
  final zbytek = zdroj.substring(i + hlavicka.length);
  final konce = <int>[
    zbytek.indexOf('\n  static '),
    zbytek.indexOf('\n  // '),
    zbytek.indexOf('\n}'),
  ].where((k) => k >= 0);
  final konec = konce.isEmpty ? zbytek.length : konce.reduce((a, b) => a < b ? a : b);
  return zbytek.substring(0, konec);
}

/// Hodnota pojmenovaného argumentu `jmeno:` v bloku (do konce řádku).
String? _arg(String blok, String jmeno) {
  final m = RegExp('$jmeno:\\s*([^\\n]+)').firstMatch(blok);
  return m?.group(1)?.trim();
}

const _svc = 'lib/core/services/background_cgm_service.dart';

Widget _app(Widget child, {Locale locale = const Locale('cs')}) => MaterialApp(
      locale: locale,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

void main() {
  group('(A) tlačítko v Nastavení', () {
    testWidgets('⭐ existuje s textem z l10n a po stisku pošle ZKOUŠKU',
        (tester) async {
      String? titulek;
      String? text;
      await tester.pumpWidget(_app(ZkouskaAlarmuTile(
        odeslat: ({required String title, required String body}) async {
          titulek = title;
          text = body;
          return 'cgm_alarm_low_dnd';
        },
      ),),);
      await tester.pumpAndSettle();
      final l10n = await AppLocalizations.delegate.load(const Locale('cs'));
      expect(find.byKey(const Key('settings_test_low_alarm_tile')), findsOneWidget);
      expect(find.text(l10n.settingsTestLowAlarmTitle), findsOneWidget);
      expect(find.text(l10n.settingsTestLowAlarmSubtitle), findsOneWidget);

      await tester.tap(find.byKey(const Key('settings_test_low_alarm_tile')));
      await tester.pumpAndSettle();
      expect(titulek, l10n.settingsTestLowAlarmNotifTitle);
      expect(text, l10n.settingsTestLowAlarmNotifBody);
      expect(find.text(l10n.settingsTestLowAlarmSent), findsOneWidget);
    });

    testWidgets('⛔ selhání neshodí obrazovku — ukáže chybu', (tester) async {
      await tester.pumpWidget(_app(ZkouskaAlarmuTile(
        odeslat: ({required String title, required String body}) async =>
            throw StateError('x'),
      ),),);
      await tester.tap(find.byKey(const Key('settings_test_low_alarm_tile')));
      await tester.pumpAndSettle();
      final l10n = await AppLocalizations.delegate.load(const Locale('cs'));
      expect(find.text(l10n.settingsTestNotificationFailed('Bad state: x')),
          findsOneWidget,);
    });

    test('⭐ dlaždice je v Nastavení hned za „Vyzkoušet notifikaci"', () {
      final s = _zdroj('lib/presentation/pages/settings/settings_page.dart');
      final a = s.indexOf('const _TestNotificationTile(),');
      final b = s.indexOf('const ZkouskaAlarmuTile(),');
      expect(a, greaterThan(0));
      expect(b, greaterThan(a));
    });

    test('⭐ výchozí odesílač = BackgroundCgmService.sendTestLowAlarm', () {
      final s = _zdroj('lib/presentation/pages/settings/zkouska_alarmu_tile.dart');
      expect(s, contains('this.odeslat = BackgroundCgmService.sendTestLowAlarm'));
    });
  });

  group('(B) stejná cesta jako skutečný hypo alarm', () {
    final zdroj = _zdroj(_svc);
    final ostry = _metoda(zdroj, 'static Future<void> _fireThresholdAlarm(');
    final zkouska = _metoda(zdroj, 'static Future<String> sendTestLowAlarm(');

    String volani(String blok) {
      final i = blok.indexOf('await _showNotification(');
      if (i < 0) fail('⛔ v bloku chybí `await _showNotification(`');
      final konec = blok.indexOf(');', i);
      return blok.substring(i, konec);
    }

    test('⭐ obě cesty volají TUTÉŽ zobrazovací funkci _showNotification', () {
      expect(ostry, contains('await _showNotification('));
      expect(zkouska, contains('await _showNotification('));
    });

    test('⭐ kanál: obojí z AlarmDndService.lowAlarmChannelId(prefs)', () {
      expect(_arg(volani(ostry), 'channelId'), isNotNull);
      expect(volani(ostry), contains('AlarmDndService.lowAlarmChannelId(prefs)'));
      expect(zkouska, contains('AlarmDndService.lowAlarmChannelId(prefs)'));
      expect(_arg(volani(zkouska), 'channelId'), 'channelId,');
      expect(zkouska, contains('final channelId = AlarmDndService.lowAlarmChannelId(prefs);'));
    });

    test('⭐ CATEGORY_ALARM: ostrý hypo `asAlarmCategory: isLow`, zkouška true', () {
      expect(_arg(volani(ostry), 'asAlarmCategory'), 'isLow,');
      expect(_arg(volani(zkouska), 'asAlarmCategory'), 'true,');
    });

    test('🔴 nejdřív AlarmDndService.refresh(), teprve pak čtení kanálu', () {
      final r = zkouska.indexOf('AlarmDndService.refresh(');
      final c = zkouska.indexOf('AlarmDndService.lowAlarmChannelId(');
      expect(r, greaterThanOrEqualTo(0),
          reason: '🔴 Bez refresh() hrozí založení cgm_alarm_low_dnd bez '
              'bypassu — NEVRATNĚ.',);
      expect(c, greaterThan(r));
    });

    test('⛔ zkouška nemá vlastní nastavení kanálu / notifikace', () {
      for (final zakazane in [
        'AndroidNotificationDetails(',
        'AndroidNotificationChannel(',
        'createNotificationChannel',
        'Importance.',
        'AudioAttributesUsage',
        '_notifications.show(',
      ]) {
        expect(zkouska.contains(zakazane), isFalse,
            reason: '⛔ `$zakazane` ve zkoušce = kopie nastavení kanálu.',);
      }
    });

    test('⭐ _showNotification odvozuje Importance.max / Priority.max a '
        'CATEGORY_ALARM z kanálu hypo alarmu a příznaku', () {
      final show = _metoda(zdroj, 'static Future<void> _showNotification({');
      expect(show, contains('AlarmDndService.isLowAlarmChannel(channelId)'));
      expect(show, contains('Importance.max'));
      expect(show, contains('Priority.max'));
      expect(show, contains('asAlarmCategory ? AndroidNotificationCategory.alarm'));
    });

    test('⭐ vlastní ID — nepřepíše ostrý hypo (2) ani jiné hlášky', () {
      const obsazena = <int>{1, 2, 3, 4, 5, 6, 7, 10, 11, 21, 22, 30, 31, 33,
          41, 42, 43, 44, 50, 888,};
      expect(obsazena, isNot(contains(BackgroundCgmService.testLowAlarmNotificationId)));
      expect(BackgroundCgmService.testLowAlarmNotificationId,
          isNot(BackgroundCgmService.testNotificationId),);
      expect(BackgroundCgmService.testLowAlarmNotificationId,
          isNot(BackgroundMonitorWatchdog.notifId),);
      expect(_arg(volani(zkouska), 'id'), 'testLowAlarmNotificationId,');
    });
  });

  group('(C) označení zkoušky', () {
    for (final loc in const ['cs', 'en', 'sk']) {
      test('⭐ $loc: titulek i text notifikace nesou označení zkoušky', () async {
        final l = await AppLocalizations.delegate.load(Locale(loc));
        final znacka = {'cs': 'ZKOUŠKA', 'en': 'TEST', 'sk': 'SKÚŠKA'}[loc]!;
        expect(l.settingsTestLowAlarmNotifTitle, contains(znacka));
        expect(l.settingsTestLowAlarmNotifBody.toUpperCase(),
            contains(znacka.toUpperCase()),);
        expect(l.settingsTestLowAlarmTitle, isNotEmpty);
        expect(l.settingsTestLowAlarmSent, isNotEmpty);
      });
    }
  });

  group('(D) ⛔ nic se nezapíše jako skutečný alarm', () {
    final zkouska = _metoda(_zdroj(_svc), 'static Future<String> sendTestLowAlarm(');

    test('⛔ žádný zapisovač alarmu / sync / server / eskalace', () {
      for (final zakazane in [
        '_logNotification', // serverový log = historie alarmů
        'bgcgm_alarm_shown_', // dedup ostrého alarmu
        '_fireThresholdAlarm',
        'checkGlucoseAlarm',
        'ScheduledNotificationQueue',
        'ExactAlarmScheduler',
        'http.',
        'ApiClient',
        'Garmin',
        'Sms',
        'Follower',
        'escal',
        'Eskal',
        'snooze',
        'Snooze',
        'Sync',
        'setInt(',
        'setBool(',
        'setDouble(',
      ]) {
        expect(zkouska.contains(zakazane), isFalse,
            reason: '⛔ Zkouška obsahuje `$zakazane`.',);
      }
    });

    test('⭐ v Centru notifikací jako ZKOUŠKA, ⛔ ne cgm_alarm_low', () {
      expect(_arg(zkouska, 'type'), 'testLowAlarmHistoryType,');
      expect(BackgroundCgmService.testLowAlarmHistoryType, isNot('cgm_alarm_low'));
      expect(BackgroundCgmService.testLowAlarmHistoryType,
          isNot(startsWith('cgm_')),);
    });

    test('⭐ _showNotification sám nic neposílá na server ani do logu alarmů', () {
      final show = _metoda(_zdroj(_svc), 'static Future<void> _showNotification({');
      expect(show.contains('_logNotification'), isFalse);
      expect(show.contains('http.'), isFalse);
      // klepnutí: payload `kind: info` ⇒ jen dialog s textem
      expect(show, contains("'kind': 'info'"));
    });
  });
}
