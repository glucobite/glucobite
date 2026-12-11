/// ════════════════════════════════════════════════════════════════════════
/// „T4: `canScheduleExactAlarms` se za běhu nekontroluje — appka neřekne,
/// že jí systém přesné budíky odepřel" (backlog, balíček B2, 21. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Připomínky dávky, pizza efekt i pojistka mrtvého muže jedou přes PŘESNÉ
/// budíky. Android 12+ umí oprávnění `SCHEDULE_EXACT_ALARM` odebrat (uživatel
/// nebo OEM „uspávač"). Appka si stav zjišťovala (`Permission.scheduleExactAlarm
/// .isGranted`), ⛔ ale jen do provozního tepu pro dohled — uživateli to
/// neřekla nikde. 🪤 Backlog tvrdil „0 nálezů v lib/" — to platí jen pro
/// řetězec `canScheduleExactAlarms`; kontrola existovala, chybělo její UI.
///
/// Oprava: `ExactAlarmStatusRow` v Nastavení (stejný vzor jako řádky
/// „notifikace" a „baterie"): ukáže se JEN když oprávnění PROKAZATELNĚ chybí,
/// s tlačítkem „Povolit".
///
/// CO SE HLÍDÁ
///   1. `needsAttention`: `null` (nevíme) ⇒ NEukazovat; `granted` ⇒ ne;
///      `denied` ⇒ ano. Pozitivní detekce — poplach jen s důkazem.
///   2. Widget: s odepřeným oprávněním (mock pluginu) je řádek vidět.
///   3. Widget: s uděleným oprávněním se řádek NEZOBRAZÍ (žádná zelená za nic).
///   4. Widget: bez pluginu (MissingPluginException) se nic nezobrazí a nic
///      nespadne — obrazovka Nastavení nesmí umřít kvůli diagnostice.
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `needsAttention` ⇒ `status == null || !status.isGranted` → test 1 a 4.
///   * `needsAttention` ⇒ `true` → test 3.
///   * `_load` ignoruje výsledek pluginu (nechá `null`) → test 2.
///
///     cd mobile && flutter test test/presne_budiky_stav_2026_09_21_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/exact_alarm_status_row.dart';

const _kanal = MethodChannel('flutter.baseflow.com/permissions/methods');
const _permExactAlarm = 34; // Permission.scheduleExactAlarm.value
const _denied = 0; // PermissionStatus.denied.index
const _granted = 1; // PermissionStatus.granted.index

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  void mockExactAlarm(int? status) {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_kanal, (call) async {
      if (call.method == 'checkPermissionStatus' &&
          call.arguments == _permExactAlarm) {
        return status;
      }
      throw PlatformException(code: 'unexpected', message: call.method);
    });
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_kanal, null);
  });

  Widget host() => const MaterialApp(
        locale: Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: ExactAlarmStatusRow()),
      );

  group('needsAttention — čisté rozhodnutí', () {
    test('„nevím" (null) ⇒ ⛔ neukazovat: poplach bez důkazu není poplach', () {
      expect(ExactAlarmStatusRow.needsAttention(null), isFalse);
    });
    test('uděleno ⇒ neukazovat', () {
      expect(
        ExactAlarmStatusRow.needsAttention(PermissionStatus.granted),
        isFalse,
      );
    });
    test('odepřeno / trvale odepřeno ⇒ ukázat', () {
      expect(
        ExactAlarmStatusRow.needsAttention(PermissionStatus.denied),
        isTrue,
      );
      expect(
        ExactAlarmStatusRow.needsAttention(PermissionStatus.permanentlyDenied),
        isTrue,
      );
    });
  });

  group('ExactAlarmStatusRow — widget', () {
    testWidgets('odepřené oprávnění ⇒ červený řádek s „Povolit"', (tester) async {
      mockExactAlarm(_denied);
      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('settings_exact_alarm_row')), findsOneWidget);
      expect(find.byKey(const Key('settings_exact_alarm_fix')), findsOneWidget);
      expect(find.textContaining('přesné budíky'), findsOneWidget);
    });

    testWidgets('udělené oprávnění ⇒ nic (žádná zelená za nic)', (tester) async {
      mockExactAlarm(_granted);
      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('settings_exact_alarm_row')), findsNothing);
    });

    testWidgets('bez pluginu ⇒ nic a nic nespadne', (tester) async {
      // Žádný mock ⇒ MissingPluginException uvnitř `_load`.
      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('settings_exact_alarm_row')), findsNothing);
      expect(tester.takeException(), isNull);
    });
  });
}
