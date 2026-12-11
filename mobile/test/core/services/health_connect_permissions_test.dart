// Health Connect: TŘI STAVY + pojistka, aby pád HC nevzal s sebou alarmy.
//
// PROČ tenhle soubor existuje (2026-09-04):
//   * `hasPermissions()` mělo `catch → false` a `result ?? false`, takže
//     ⛔ SELHANÁ KONTROLA se tvářila jako ODEBRANÉ OPRÁVNĚNÍ. Ptáme se hned
//     při startu appky, takže stačila jediná přechodná chyba a uživatel
//     dostal „udělte znovu oprávnění", přestože měl v Health Connectu
//     zaškrtnuté všechno.
//   * Balíček `health` volá HC v Kotlinu bez try/catch → nativní chyba
//     SHODÍ PROCES, ve kterém běží i monitorovací služba s hypo alarmem.
//     Dart to nechytí; jde jen nevstupovat tam zbytečně a po pádu to
//     nezkoušet znovu. To hlídají testy pojistky dole.
//
//     cd mobile && flutter test test/core/services/health_connect_permissions_test.dart
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/health_connect_service.dart';

const _channel = MethodChannel('com.glucobite.mobile/health_connect');

const _steps = 'android.permission.health.READ_STEPS';
const _sleep = 'android.permission.health.READ_SLEEP';
const _hr = 'android.permission.health.READ_HEART_RATE';
const _restingHr = 'android.permission.health.READ_RESTING_HEART_RATE';
const _spo2 = 'android.permission.health.READ_OXYGEN_SATURATION';
const _calories = 'android.permission.health.READ_TOTAL_CALORIES_BURNED';

const _all = [_steps, _sleep, _hr, _restingHr, _spo2, _calories];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  /// Odpovídá za nativní stranu. `null` = kanál v tomhle isolate neexistuje
  /// (přesně to, co uvidí monitorovací isolate).
  void mockNative(Future<Object?> Function(MethodCall call)? handler) {
    messenger.setMockMethodCallHandler(_channel, handler);
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    HealthConnectService.clock = DateTime.now;
  });

  tearDown(() {
    mockNative(null);
    HealthConnectService.clock = DateTime.now;
  });

  // ───────────────────────── mapování oprávnění ─────────────────────────

  group('které oprávnění chybí', () {
    test('šest rodin = šest skutečných oprávnění (⛔ ne devět datových typů)',
        () {
      // 4 spánkové Dart typy = 1 READ_SLEEP. Kdyby se sem někdo pokusil
      // přidat sedmou položku, musí to udělat vědomě i na Kotlin straně.
      expect(HealthPermissionGroup.values.length, 6);
      expect(
        HealthPermissionGroup.values.map((g) => g.androidPermission).toSet(),
        _all.toSet(),
      );
    });

    test('všech šest → ✅ granted, nic nechybí', () {
      final s = HealthConnectPermissionStatus.fromAndroidPermissions(_all.toSet());
      expect(s.isGranted, isTrue);
      expect(s.missing, isEmpty);
      expect(s.canAttemptRead, isTrue);
      expect(s.shouldAskForPermissions, isFalse);
    });

    test('⭐ částečné udělení řekne KONKRÉTNĚ, co chybí', () {
      final s = HealthConnectPermissionStatus.fromAndroidPermissions(
        {_steps, _sleep, _hr, _restingHr},
      );
      expect(s.isDenied, isTrue);
      expect(s.isPartial, isTrue);
      expect(s.missing, {
        HealthPermissionGroup.oxygenSaturation,
        HealthPermissionGroup.caloriesBurned,
      });
      expect(s.missingLabels, contains('Saturace kyslíkem'));
      expect(s.missingLabels, contains('Spálené kalorie'));
      // ⭐ Chybí kalorie, ale kroky číst umíme → čte se.
      expect(s.canAttemptRead, isTrue);
      // ⛔ Velká výzva „udělte oprávnění" při 4/6 nedává smysl.
      expect(s.shouldAskForPermissions, isFalse);
    });

    test('0/6 = jediný stav, kde se vyzývá k udělení', () {
      final s = HealthConnectPermissionStatus.fromAndroidPermissions(const {});
      expect(s.isDenied, isTrue);
      expect(s.shouldAskForPermissions, isTrue);
      expect(s.canAttemptRead, isFalse);
      expect(s.missing.length, 6);
    });

    test('⛔ „nevíme" se NESMÍ tvářit jako „nemáme" ani jako „máme"', () {
      final s = HealthConnectPermissionStatus.unknown('kanál mlčel');
      expect(s.isUnknown, isTrue);
      expect(s.isDenied, isFalse);
      expect(s.isGranted, isFalse);
      // ⭐ Data se přesto zkusí přečíst — dotaz zadarmo neublíží.
      expect(s.canAttemptRead, isTrue);
      // ⛔ A žádná výzva k akci.
      expect(s.shouldAskForPermissions, isFalse);
    });
  });

  // ─────────── smlouva mezi Dartem, Kotlinem a manifestem ───────────────

  test('⭐ seznam oprávnění se nesmí tiše rozejít mezi Dartem a Kotlinem', () {
    // Seznam oprávnění je smlouva mezi třemi soubory. Kdyby se rozešly,
    // appka by kontrolovala něco, co nežádá (⇒ trvale „chybí oprávnění"),
    // nebo by o chybějícím oprávnění mlčela. ⛔ Dokumentace to neuhlídá.
    const recordFor = <HealthPermissionGroup, String>{
      HealthPermissionGroup.steps: 'StepsRecord',
      HealthPermissionGroup.sleep: 'SleepSessionRecord',
      HealthPermissionGroup.heartRate: 'HeartRateRecord',
      HealthPermissionGroup.restingHeartRate: 'RestingHeartRateRecord',
      HealthPermissionGroup.oxygenSaturation: 'OxygenSaturationRecord',
      HealthPermissionGroup.caloriesBurned: 'TotalCaloriesBurnedRecord',
    };

    final kotlin = File(
      'android/app/src/main/kotlin/com/glucobite/mobile/MainActivity.kt',
    ).readAsStringSync();
    final manifest =
        File('android/app/src/main/AndroidManifest.xml').readAsStringSync();

    final start = kotlin.indexOf('private fun hcReadPermissions()');
    expect(start, greaterThan(-1),
        reason: 'hcReadPermissions() v MainActivity.kt zmizela',);
    // Okno pevné délky — ⛔ ne hledání konce podle `)\n`, na to má repo
    // půlku souborů s CRLF (OneDrive) a test by padal na koncích řádků.
    final end = start + 650 < kotlin.length ? start + 650 : kotlin.length;
    final block = kotlin.substring(start, end);

    for (final group in HealthPermissionGroup.values) {
      expect(recordFor.containsKey(group), isTrue,
          reason: 'nová rodina ${group.name} — dopiš ji i do Kotlinu',);
      expect(block, contains('getReadPermission(${recordFor[group]}::class)'),
          reason: '${group.name} chybí v MainActivity.hcReadPermissions()',);
      expect(manifest, contains('android:name="${group.androidPermission}"'),
          reason: '${group.androidPermission} chybí v manifestu — systém by '
              'ho nikdy neudělil',);
    }
    expect('getReadPermission('.allMatches(block).length,
        HealthPermissionGroup.values.length,
        reason: 'Kotlin kontroluje jiný počet oprávnění než Dart',);
  });

  // ───────────────────────── co ukázat na obrazovce ─────────────────────

  group('healthConnectNotice', () {
    test('❔ nevíme → tichá věta, ⛔ NIKDY karta „udělte oprávnění"', () {
      expect(
        healthConnectNotice(
          available: true,
          status: HealthConnectPermissionStatus.unknown('dotaz selhal'),
        ),
        HealthConnectNotice.unknown,
      );
    });

    test('✅ vše uděleno → ⛔ nic neříkat', () {
      expect(
        healthConnectNotice(
          available: true,
          status:
              HealthConnectPermissionStatus.fromAndroidPermissions(_all.toSet()),
        ),
        HealthConnectNotice.none,
      );
    });

    test('⚠️ částečně → „chybí …", ⛔ ne velká karta', () {
      expect(
        healthConnectNotice(
          available: true,
          status:
              HealthConnectPermissionStatus.fromAndroidPermissions({_steps}),
        ),
        HealthConnectNotice.partial,
      );
    });

    test('⛔ 0/6 → karta s výzvou', () {
      expect(
        healthConnectNotice(
          available: true,
          status: HealthConnectPermissionStatus.fromAndroidPermissions(const {}),
        ),
        HealthConnectNotice.noPermission,
      );
    });

    test('Health Connect chybí → jiná hláška než „nemá oprávnění"', () {
      expect(
        healthConnectNotice(
          available: false,
          status: HealthConnectPermissionStatus.unknown('nezjištěno'),
        ),
        HealthConnectNotice.notInstalled,
      );
    });
  });

  // ───────────────────────── kontrola přes nativní kanál ────────────────

  group('checkPermissions()', () {
    test('systém odpověděl → přesně ví, co je udělené', () async {
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') return [_steps, _sleep];
        return null;
      });

      final status = await HealthConnectService().checkPermissions();

      expect(status.isDenied, isTrue);
      expect(status.granted, {
        HealthPermissionGroup.steps,
        HealthPermissionGroup.sleep,
      });
      expect(status.missing.length, 4);
    });

    test('⭐ CHYBA DOTAZU = ❔ nevíme, ⛔ NIKDY „oprávnění odebráno"', () async {
      // Přesně ta cesta, kvůli které appka „velmi často" chtěla znovu
      // připojit oprávnění, přestože v Health Connectu bylo zaškrtnuté vše.
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        throw PlatformException(code: 'HC_ERROR', message: 'boom');
      });

      final status = await HealthConnectService().checkPermissions();

      expect(status.isUnknown, isTrue);
      expect(status.isDenied, isFalse);
      expect(status.canAttemptRead, isTrue);
      expect(status.shouldAskForPermissions, isFalse);
    });

    test('⭐ kanál v tomhle isolate není → ❔ nevíme (a do pluginu se nesahá)',
        () async {
      // Monitorovací isolate: `MainActivity` tam nežije. ⛔ Volat odtamtud
      // Health Connect je zakázané — pád pluginu by vzal alarmy s sebou.
      mockNative(null);

      final status = await HealthConnectService().checkPermissions();

      expect(status.isUnknown, isTrue);
      expect(status.isDenied, isFalse);
    });

    test('hasPermissions() při ❔ vrací true = „zkus číst"', () async {
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        throw PlatformException(code: 'HC_ERROR');
      });

      // ⛔ NENÍ to „máme oprávnění"; je to „nemáme důvod nečíst".
      expect(await HealthConnectService().hasPermissions(), isTrue);
    });

    test('hasPermissions() při prokazatelném 0/6 vrací false', () async {
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') return <String>[];
        return null;
      });

      expect(await HealthConnectService().hasPermissions(), isFalse);
    });
  });

  // ───────────────────────── udělování oprávnění ────────────────────────

  group('requestPermissions()', () {
    test('⭐ dialog nic nezměnil → hlásí se SKUTEČNÝ stav, ⛔ ne úspěch',
        () async {
      // 🪤 USER_FIXED: po dvojím odmítnutí Android dialog VŮBEC neotevře
      // a přesto vrátí dřív udělená oprávnění. `granted.isNotEmpty()` z toho
      // dělalo „Oprávnění uděleno ✅" donekonečna.
      mockNative((call) async {
        switch (call.method) {
          case 'isAvailable':
            return true;
          case 'getGrantedPermissions':
            return [_steps];
          case 'requestPermissions':
            return [_steps];
        }
        return null;
      });

      final r = await HealthConnectService().requestPermissions();

      expect(r.status.isGranted, isFalse);
      expect(r.changed, isFalse);
      expect(r.systemWontAskAgain, isTrue,
          reason: 'uživatel musí být poslán do nastavení Health Connectu',);
    });

    test('oprávnění opravdu přibylo → changed', () async {
      var afterDialog = false;
      mockNative((call) async {
        switch (call.method) {
          case 'isAvailable':
            return true;
          case 'getGrantedPermissions':
            return afterDialog ? _all : [_steps];
          case 'requestPermissions':
            afterDialog = true;
            return _all;
        }
        return null;
      });

      final r = await HealthConnectService().requestPermissions();

      expect(r.status.isGranted, isTrue);
      expect(r.changed, isTrue);
      expect(r.systemWontAskAgain, isFalse);
    });

    test('⛔ dialog se nepodařilo vyvolat ≠ „zamítnuto"', () async {
      mockNative((call) async {
        switch (call.method) {
          case 'isAvailable':
            return true;
          case 'getGrantedPermissions':
            return <String>[];
          case 'requestPermissions':
            throw PlatformException(code: 'HC_NO_LAUNCHER');
        }
        return null;
      });

      final r = await HealthConnectService().requestPermissions();

      expect(r.dialogUnavailable, isTrue);
      // ⛔ „Nešel dialog" se nesmí vydávat za „Android už se neptá".
      expect(r.systemWontAskAgain, isFalse);
    });
  });

  // ───────────────── pojistka: pád HC nesmí vzít alarmy ─────────────────

  group('pojistka po pádu Health Connectu', () {
    test('jedno nedokončené volání = varování, ⛔ ne vypnutí', () async {
      // Appku může zabít i uživatel swipnutím. Jedna značka sama o sobě
      // nestačí — jinak by se HC vypínal po každém zavření obrazovky.
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_guard_inflight_since': 1000,
      });
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') return _all;
        return null;
      });

      final status = await HealthConnectService().checkPermissions();

      expect(status.isGranted, isTrue, reason: 'první strike HC nevypíná');
    });

    test('⭐ dvě nedokončená volání po sobě → HC se přestane volat', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_guard_inflight_since': 1000,
        'hc_guard_strikes': 1,
      });
      var nativeCalls = 0;
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        nativeCalls++;
        if (call.method == 'getGrantedPermissions') return _all;
        return null;
      });

      final status = await HealthConnectService().checkPermissions();

      expect(status.isUnknown, isTrue,
          reason: 'zablokované volání je ❔, ⛔ ne „nemáme oprávnění"',);
      expect(nativeCalls, 0, reason: 'do Health Connectu se vůbec nesáhlo');
    });

    test('⭐ po otevření pojistky se to nezkouší dokola', () async {
      final now = DateTime(2026, 9, 4, 12);
      HealthConnectService.clock = () => now;
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_guard_inflight_since': 1000,
        'hc_guard_strikes': 1,
      });
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') return _all;
        return null;
      });

      final hc = HealthConnectService();
      await hc.checkPermissions(); // otevře pojistku

      // O hodinu později pořád drží.
      HealthConnectService.clock = () => now.add(const Duration(hours: 1));
      expect((await hc.checkPermissions()).isUnknown, isTrue);

      // Po vychladnutí (6 h) se zase ptáme.
      HealthConnectService.clock =
          () => now.add(const Duration(hours: 6, minutes: 1));
      expect((await hc.checkPermissions()).isGranted, isTrue);
    });

    test('úspěšné volání smaže značku i strike', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_guard_strikes': 1,
      });
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') return _all;
        return null;
      });

      await HealthConnectService().checkPermissions();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('hc_guard_inflight_since'), isNull,
          reason: 'značka „jsem uvnitř HC" musí po návratu zmizet',);
      expect(prefs.getInt('hc_guard_strikes'), 0);
    });
  });
}
