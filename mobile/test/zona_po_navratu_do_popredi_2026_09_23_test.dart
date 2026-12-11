/// ════════════════════════════════════════════════════════════════════════
/// „APPKA SROVNÁ ČASOVOU ZÓNU AŽ PO RESTARTU" (backlog, 23. 9. 2026)
///
/// 🗣️ Rozhodnutí majitele 22. 9. 2026: zóna pacienta na VŠE — musí
/// korespondovat s pacientem a jeho AKTUÁLNÍ polohou.
///
/// PROČ TENHLE TEST EXISTUJE
/// `main._syncTimezoneToProfile` běžel JEN při startu appky. Po přeletu do
/// jiné zóny appka i server (report, denní agregace Garminu, noční okno
/// dohledu) jely na staré zóně, dokud uživatel appku nezabil a nepustil
/// znovu. Oprava: `TimezoneSyncService.syncOnResume()` volaná při návratu
/// appky do popředí (`MainScaffold.didChangeAppLifecycleState`).
///
/// ⭐ BRZDA: ⛔ netlouct na server při každém přepnutí appky — request jde
/// JEN když se zóna opravdu změnila, a mezi kontrolami je minimální rozestup.
///
/// CO SE HLÍDÁ
///   1. Návrat do popředí po změně zóny ⇒ PUT s novou zónou se odešle.
///   2. Návrat BEZE změny zóny ⇒ ⛔ žádný request.
///   3. Chyba sítě ⇒ ⛔ nespadne (vrátí `failed`), a po intervalu to zkusí znovu.
///   4. Brzda: dva návraty krátce po sobě ⇒ druhý ⛔ ani nedetekuje.
///   5. Detekce selže ⇒ ⛔ neposílá se nic (server zůstane na Europe/Prague).
///   6. Nepřihlášený uživatel ⇒ ⛔ žádný request (skončil by 401).
///   7. Server nepotvrdí ⇒ neuloží se jako synchronizované (retry příště).
///   8. Start appky: chování z `main.dart` beze změny (pošle jen při rozdílu).
///   9. `MainScaffold` volá `syncOnResume` v `resumed` (zdrojový text).
///  10. ⛔ `flutter_timezone` v `pubspec.yaml` NENÍ (KGP past — 7 pluginů).
///
///     cd mobile && flutter test test/zona_po_navratu_do_popredi_2026_09_23_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/timezone_sync_service.dart';

const praha = 'Europe/Prague';
const newYork = 'America/New_York';

/// Falešný svět kolem služby: detekovaná zóna, server, hodiny, přihlášení.
class _Svet {
  String? zona = praha;
  bool prihlasen = true;
  bool sitPada = false;
  String? Function(String poslano)? odpovedServeru;
  DateTime ted = DateTime(2026, 9, 23, 10, 0);
  final odeslano = <Map<String, dynamic>>[];
  int detekci = 0;

  TimezoneSyncService sluzba({Duration? interval}) => TimezoneSyncService(
        detect: () {
          detekci++;
          return zona;
        },
        updateProfile: (fields) async {
          if (sitPada) throw const SocketException('bez sítě');
          odeslano.add(Map<String, dynamic>.from(fields));
          final poslano = fields['timezone'] as String;
          final potvrzeno =
              odpovedServeru != null ? odpovedServeru!(poslano) : poslano;
          return <String, dynamic>{'timezone': potvrzeno};
        },
        isAuthenticated: () async => prihlasen,
        now: () => ted,
        resumeCheckInterval: interval ?? const Duration(minutes: 5),
      );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<SharedPreferences> prefsPotvrzeno(String? zona) async {
    SharedPreferences.setMockInitialValues(
      zona == null ? {} : {kProfileTimezoneSyncedKey: zona},
    );
    SharedPreferences.resetStatic();
    return SharedPreferences.getInstance();
  }

  group('návrat do popředí', () {
    test('1. po změně zóny se nová zóna odešle a uloží jako potvrzená',
        () async {
      final prefs = await prefsPotvrzeno(praha);
      final svet = _Svet();
      final s = svet.sluzba();
      s.initAtStartup(); // start v Praze

      svet.zona = newYork; // přelet
      svet.ted = svet.ted.add(const Duration(hours: 9));
      final vysledek = await s.syncOnResume();

      expect(vysledek, TimezoneSyncOutcome.sent);
      expect(svet.odeslano, [
        {'timezone': newYork},
      ]);
      expect(prefs.getString(kProfileTimezoneSyncedKey), newYork);
      // AUD8-006: kanonická zóna pro naivní Abbott časy = potvrzená serverem
      expect(prefs.getString(PrefKeys.cgmLibreTimezone), newYork);
      expect(s.detectedTimeZone, newYork);
    });

    test('2. beze změny zóny se ⛔ NIC neodešle', () async {
      await prefsPotvrzeno(praha);
      final svet = _Svet();
      final s = svet.sluzba();
      s.initAtStartup();

      svet.ted = svet.ted.add(const Duration(hours: 1));
      final vysledek = await s.syncOnResume();

      expect(vysledek, TimezoneSyncOutcome.unchanged);
      expect(svet.odeslano, isEmpty, reason: 'zóna stejná → žádný request');
    });

    test('3. chyba sítě ⛔ nespadne a po intervalu se zkusí znovu', () async {
      final prefs = await prefsPotvrzeno(praha);
      final svet = _Svet()..sitPada = true;
      final s = svet.sluzba();
      s.initAtStartup();

      svet.zona = newYork;
      svet.ted = svet.ted.add(const Duration(hours: 9));
      final prvni = await s.syncOnResume();
      expect(prvni, TimezoneSyncOutcome.failed);
      expect(prefs.getString(kProfileTimezoneSyncedKey), praha,
          reason: 'neúspěch se nesmí tvářit jako sync',);

      // síť se vrátila, uplynul interval → druhý pokus projde
      svet.sitPada = false;
      svet.ted = svet.ted.add(const Duration(minutes: 6));
      final druhy = await s.syncOnResume();
      expect(druhy, TimezoneSyncOutcome.sent);
      expect(svet.odeslano, [
        {'timezone': newYork},
      ]);
    });

    test('4. brzda: druhý návrat krátce po prvním ⛔ ani nedetekuje', () async {
      await prefsPotvrzeno(praha);
      final svet = _Svet();
      final s = svet.sluzba();
      s.initAtStartup();
      final detekciPoStartu = svet.detekci;

      svet.ted = svet.ted.add(const Duration(hours: 1));
      await s.syncOnResume(); // první kontrola
      expect(svet.detekci, detekciPoStartu + 1);

      svet.zona = newYork; // změna během 30 s — počká na další okno
      svet.ted = svet.ted.add(const Duration(seconds: 30));
      final vysledek = await s.syncOnResume();

      expect(vysledek, TimezoneSyncOutcome.throttled);
      expect(svet.detekci, detekciPoStartu + 1, reason: 'brzda = ani detekce');
      expect(svet.odeslano, isEmpty);

      // po uplynutí intervalu se změna dožene
      svet.ted = svet.ted.add(const Duration(minutes: 5));
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);
      expect(svet.odeslano.single['timezone'], newYork);
    });

    test('5. detekce selže ⇒ ⛔ neposílá se nic (server zůstane na Praze)',
        () async {
      final prefs = await prefsPotvrzeno(null);
      final svet = _Svet()..zona = null;
      final s = svet.sluzba();
      s.initAtStartup();

      svet.ted = svet.ted.add(const Duration(hours: 1));
      final vysledek = await s.syncOnResume();

      expect(vysledek, TimezoneSyncOutcome.detectionFailed);
      expect(svet.odeslano, isEmpty);
      expect(prefs.getString(kProfileTimezoneSyncedKey), isNull);
      expect(prefs.getString(PrefKeys.cgmLibreTimezone), isNull,
          reason: 'bez potvrzení serverem se kanonická zóna Libre nemění',);
    });

    test('6. nepřihlášený uživatel ⇒ ⛔ žádný request', () async {
      await prefsPotvrzeno(praha);
      final svet = _Svet()..prihlasen = false;
      final s = svet.sluzba();
      s.initAtStartup();

      svet.zona = newYork;
      svet.ted = svet.ted.add(const Duration(hours: 1));
      expect(await s.syncOnResume(), TimezoneSyncOutcome.notAuthenticated);
      expect(svet.odeslano, isEmpty);
    });

    test('7. server nepotvrdí ⇒ neuloží se jako synchronizované', () async {
      final prefs = await prefsPotvrzeno(praha);
      final svet = _Svet()..odpovedServeru = (_) => null; // starý backend
      final s = svet.sluzba();
      s.initAtStartup();

      svet.zona = newYork;
      svet.ted = svet.ted.add(const Duration(hours: 1));
      expect(await s.syncOnResume(), TimezoneSyncOutcome.notConfirmed);
      expect(prefs.getString(kProfileTimezoneSyncedKey), praha);
    });
  });

  group('start appky (chování z main.dart beze změny)', () {
    test('8a. zóna shodná s potvrzenou ⇒ ⛔ žádný request', () async {
      await prefsPotvrzeno(praha);
      final svet = _Svet();
      final s = svet.sluzba();
      s.initAtStartup();
      expect(await s.syncAtStartup(), TimezoneSyncOutcome.unchanged);
      expect(svet.odeslano, isEmpty);
    });

    test('8b. první start (nic potvrzeno) ⇒ pošle detekovanou zónu', () async {
      final prefs = await prefsPotvrzeno(null);
      final svet = _Svet();
      final s = svet.sluzba();
      s.initAtStartup();
      expect(await s.syncAtStartup(), TimezoneSyncOutcome.sent);
      expect(svet.odeslano.single['timezone'], praha);
      expect(prefs.getString(kProfileTimezoneSyncedKey), praha);
    });

    test('8c. server normalizuje jinak ⇒ Libre zóna = pravda SERVERU',
        () async {
      final prefs = await prefsPotvrzeno(null);
      final svet = _Svet()..odpovedServeru = (_) => 'Europe/Berlin';
      final s = svet.sluzba();
      s.initAtStartup();
      expect(await s.syncAtStartup(), TimezoneSyncOutcome.notConfirmed);
      expect(prefs.getString(PrefKeys.cgmLibreTimezone), 'Europe/Berlin');
      expect(prefs.getString(kProfileTimezoneSyncedKey), isNull);
    });
  });

  group('detekce zóny (otisk offsetu, ⛔ bez flutter_timezone)', () {
    test('vrátí IANA název nebo null, nikdy nevyhodí', () {
      final zona = detectIanaTimeZone(setLocal: false);
      // Na CI/sandboxu bývá UTC → 'UTC' nebo ekvivalent; jinde skutečná zóna.
      expect(zona, anyOf(isNull, isA<String>()));
      if (zona != null) {
        expect(zona, isNot(startsWith('+')));
        expect(zona, isNot(startsWith('-')));
      }
    });
  });

  group('napojení', () {
    test('9. MainScaffold volá syncOnResume při `resumed`', () {
      final zdroj = File('lib/presentation/widgets/main_scaffold.dart')
          .readAsStringSync();
      final zacatek = zdroj.indexOf('void didChangeAppLifecycleState(');
      expect(zacatek, greaterThan(0));
      final konec =
          zdroj.indexOf('Future<void> _showPendingNotification', zacatek);
      final telo = zdroj.substring(zacatek, konec);
      expect(telo, contains('AppLifecycleState.resumed'));
      expect(telo, contains('TimezoneSyncService.instance.syncOnResume()'),
          reason: 'bez tohohle se zóna srovná zase až po restartu appky',);
    });

    test('9b. main.dart při startu používá TÝŽ mechanismus (žádný druhý)', () {
      final zdroj = File('lib/main.dart').readAsStringSync();
      expect(zdroj, contains('TimezoneSyncService.instance.initAtStartup()'));
      expect(zdroj, contains('TimezoneSyncService.instance.syncAtStartup()'));
      expect(zdroj, isNot(contains('tzdata.initializeTimeZones()')),
          reason: 'detekce žije jen v timezone_sync_service.dart',);
    });

    test('10. ⛔ flutter_timezone se nepřidal (KGP past)', () {
      final pubspec = File('pubspec.yaml').readAsStringSync();
      expect(pubspec, isNot(contains('flutter_timezone')));
    });
  });
}
