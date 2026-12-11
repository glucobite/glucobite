// V5-E (audit 2026-09-25): telemetrie chyb, hlášení pádů, karanténa DB,
// exporty.
//
// Nálezy: M44, M58, M56, M59 + PŘEDAT V4-6 (popis účelu „Hlášení chyb a
// pádů" na obrazovce Souhlasy).
//
// ⭐ Každý test popisuje SPRÁVNÉ chování. U každého je napsáno, proč by na
// kódu před V5-E spadl. (Flutter se v balíku nespouštěl — ověří majitel přes
// `gb.ps1 mobil`.)
//
// ⛔ Mantinely, které tu zůstávají: hlášení pádů jen se souhlasem (M57,
// `updateConsent` + kontrola před každou položkou + Bearer — hlídá
// `nastaveni_souhlasy_2026_09_2x_test.dart`), karanténa DB ⛔ nic nemaže
// potichu ani před lhůtou (hlídá i `karantena_lhuta_test.dart`), klíč DB se
// ⛔ nikdy nemaže (tady se na něj vůbec nesahá).
//
//     cd mobile && flutter test test/core/services/telemetrie_karantena_2026_09_2x_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/crash_reporter.dart';
import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/karantena_db.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';

// ─────────────────────────────────────────────────────────── podvrhy ──

/// Souhlas s hlášením pádů bez trezoru (ten v testech nemá nativní stranu).
class _Souhlas extends Fake implements UserSettingsService {
  _Souhlas({required this.udelen});

  bool udelen;

  @override
  Future<bool> isCrashReportingEnabled() async => udelen;

  @override
  Future<void> setCrashReportingEnabled(bool value) async {
    udelen = value;
  }
}

class _TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      data[key];

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Brana implements NotificationGateway {
  @override
  Future<void> cancel(int id) async {}

  @override
  Future<void> show(int id, NotificationSpec spec) async {}

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async =>
      false;

  @override
  Future<Set<int>?> pendingAlarmIds() async => <int>{};

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Pevný „teď" pro karanténu — ⭐ test o lhůtách se ⛔ neptá hodin.
final DateTime _ted = DateTime.utc(2026, 9, 26, 12);

String _bezKomentaru(String zdroj) => zdroj
    .split('\n')
    .where((radek) => !radek.trimLeft().startsWith('//'))
    .join('\n');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═════════════════════════════════════════════════════════════════ M58
  group('⭐ M58 — hlášení pádu vzniklé během odesílání fronty se neztratí', () {
    test(
        '⭐ během odesílání starého hlášení spadne appka znovu ⇒ nové '
        'hlášení ve frontě ZŮSTANE, odeslané zmizí', () async {
      // Dnes by spadl: `flushQueue` na konci zapsal `list.sublist(i)`
      // odvozený ze snímku PŘED odesíláním ⇒ `[]` ⇒ hlášení, které mezitím
      // přidal `_enqueue`, se přepsalo (fronta prázdná).
      final stare = jsonEncode(<String, String>{
        'app_version': 'x',
        'platform': 'android',
        'device': 'd',
        'error': 'STARY PAD',
        'stack_trace': '',
        'extra': '',
      });
      SharedPreferences.setMockInitialValues(<String, Object>{
        'crash_report_queue': <String>[stare],
      });
      final prvniDorazil = Completer<void>();
      final drz = Completer<void>();
      final pozadavky = <http.Request>[];
      final r = CrashReporter(
        settings: _Souhlas(udelen: true),
        client: MockClient((request) async {
          pozadavky.add(request);
          if (pozadavky.length == 1) {
            prvniDorazil.complete();
            await drz.future;
            return http.Response('{}', 200);
          }
          // Nový pád: server zrovna nedostupný ⇒ hlášení jde do fronty.
          return http.Response('', 503);
        }),
        accessToken: () async => null,
      );

      final flush = r.flushQueue();
      await prvniDorazil.future;
      await r.recordError(StateError('NOVY PAD'), StackTrace.current);
      drz.complete();
      await flush;

      final prefs = await SharedPreferences.getInstance();
      final fronta = prefs.getStringList('crash_report_queue') ?? <String>[];
      expect(
        fronta,
        hasLength(1),
        reason: '🔴 Nové hlášení se ztratilo (nebo zůstalo i odeslané).',
      );
      expect(fronta.single, contains('NOVY PAD'));
      expect(fronta.single, isNot(contains('STARY PAD')));
    });

    test('odeslaná fronta se vyprázdní (klíč zmizí)', () async {
      final polozka = jsonEncode(<String, String>{'error': 'e'});
      SharedPreferences.setMockInitialValues(<String, Object>{
        'crash_report_queue': <String>[polozka, 'poskozeny{'],
      });
      final r = CrashReporter(
        settings: _Souhlas(udelen: true),
        client: MockClient((_) async => http.Response('{}', 200)),
        accessToken: () async => null,
      );

      await r.flushQueue();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getStringList('crash_report_queue'), isNull);
    });

    test('⛔ výpadek sítě: neodeslané položky ve frontě zůstanou', () async {
      final a = jsonEncode(<String, String>{'error': 'A'});
      final b = jsonEncode(<String, String>{'error': 'B'});
      SharedPreferences.setMockInitialValues(<String, Object>{
        'crash_report_queue': <String>[a, b],
      });
      final r = CrashReporter(
        settings: _Souhlas(udelen: true),
        client: MockClient((_) async => http.Response('', 503)),
        accessToken: () async => null,
      );

      await r.flushQueue();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getStringList('crash_report_queue'), <String>[a, b]);
    });

    test('⛔ M57 drží: bez souhlasu se fronta neodesílá a zahodí', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'crash_report_queue': <String>[jsonEncode(<String, String>{})],
      });
      final pozadavky = <http.Request>[];
      final r = CrashReporter(
        settings: _Souhlas(udelen: false),
        client: MockClient((request) async {
          pozadavky.add(request);
          return http.Response('{}', 200);
        }),
        accessToken: () async => null,
      );

      await r.flushQueue();

      expect(pozadavky, isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getStringList('crash_report_queue'), isNull);
    });
  });

  // ═════════════════════════════════════════════════════════════════ M44
  group('⭐ M44 — odeslaný počet opakování se odečte jen jednou', () {
    String radek(String klic, int pocet) => jsonEncode(<String, Object>{
          'error_kind': 'StateError',
          'occurred_at': '2026-09-26T10:00:00.000Z',
          'occurrence_count': pocet,
          'idempotency_key': klic,
        });

    test('čistá funkce: počet mezitím vzrostl ⇒ zůstane ROZDÍL s NOVÝM klíčem',
        () {
      final zbytek = ErrorTelemetry.zbytekFrontyPoOdeslani(
        <String>[radek('k1', 5), radek('k2', 2), radek('k3', 1), 'rozbite{'],
        <String, int>{'k1': 2, 'k2': 2},
        novyKlic: () => 'NOVY',
      );

      expect(zbytek, hasLength(2));
      final prvni = jsonDecode(zbytek[0]) as Map<String, dynamic>;
      expect(prvni['occurrence_count'], 3, reason: '5 − 2 odeslané = 3');
      expect(
        prvni['idempotency_key'],
        'NOVY',
        reason: '🪤 Pod starým klíčem to server už má a druhé odeslání by '
            'zahodil (idempotence).',
      );
      // k2 odeslán celý ⇒ pryč; k3 neodeslán ⇒ beze změny; rozbitý ⇒ pryč.
      expect(zbytek[1], radek('k3', 1));
    });

    group('flush s podrženým odesláním', () {
      late Completer<void> prvniDorazil;
      late Completer<void> drz;
      late List<Map<String, dynamic>> tela;

      setUp(() {
        SharedPreferences.setMockInitialValues(<String, Object>{
          ErrorTelemetry.kConsentGrantedKey: true,
          ErrorTelemetry.kConsentCheckedAtKey:
              DateTime.now().toUtc().toIso8601String(),
        });
        ErrorTelemetry.setCurrentScreen(null);
        prvniDorazil = Completer<void>();
        drz = Completer<void>();
        tela = <Map<String, dynamic>>[];
        ErrorTelemetry.debugAccessToken = () async => 'tok';
        ErrorTelemetry.debugClient = MockClient((request) async {
          tela.add(jsonDecode(request.body) as Map<String, dynamic>);
          if (!prvniDorazil.isCompleted) prvniDorazil.complete();
          await drz.future;
          return http.Response('{}', 200);
        });
      });

      tearDown(() {
        ErrorTelemetry.debugAccessToken = null;
        ErrorTelemetry.debugClient = null;
      });

      test(
          '⭐ chyba 2× ⇒ odesílá se; mezitím se stane potřetí ⇒ po úspěchu '
          've frontě zůstane 1 výskyt (ne 0)', () async {
        // Dnes by spadl: úklid po odeslání zahodil řádek podle klíče
        // (`doneKeys.contains(key)`) i s výskytem, který `_enqueue` mezitím
        // přičetl ⇒ fronta prázdná, server zná jen 2 ze 3.
        final t = ErrorTelemetry.instance;
        await t.recordError(StateError('x'), null, code: 'm44');
        await t.recordError(StateError('x'), null, code: 'm44');

        final flush = t.flush();
        await prvniDorazil.future;
        await t.recordError(StateError('x'), null, code: 'm44');
        drz.complete();
        await flush;

        final odeslane = (tela.single['errors'] as List<dynamic>).single
            as Map<String, dynamic>;
        expect(odeslane['occurrence_count'], 2);

        final prefs = await SharedPreferences.getInstance();
        final fronta = prefs.getStringList(ErrorTelemetry.kQueueKey) ??
            <String>[];
        expect(
          fronta,
          hasLength(1),
          reason: '🔴 Třetí výskyt se ztratil — diagnostika podhodnotí, '
              'kolikrát se chyba opakovala.',
        );
        final zbyva = jsonDecode(fronta.single) as Map<String, dynamic>;
        expect(zbyva['occurrence_count'], 1);
        expect(zbyva['idempotency_key'], isNot(odeslane['idempotency_key']));
      });

      test('bez souběhu: odeslaný řádek z fronty zmizí celý', () async {
        final t = ErrorTelemetry.instance;
        await t.recordError(StateError('y'), null, code: 'm44b');
        drz.complete();

        await t.flush();

        final prefs = await SharedPreferences.getInstance();
        expect(prefs.getStringList(ErrorTelemetry.kQueueKey), isEmpty);
      });
    });
  });

  // ═════════════════════════════════════════════════════════════════ M56
  group('⭐ M56 — karanténa DB: postranní soubory první, nic nezůstane '
      'neviditelné', () {
    late Directory adresar;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      adresar = Directory.systemTemp.createTempSync('glucobite_m56');
    });

    tearDown(() {
      if (adresar.existsSync()) adresar.deleteSync(recursive: true);
    });

    String zakladKaranteny(int dnu) {
      final razitko = _ted.subtract(Duration(days: dnu)).millisecondsSinceEpoch;
      return '${adresar.path}${Platform.pathSeparator}'
          'glucobite.sqlite.necitelna-$razitko.bak';
    }

    File polozCast(String cesta, {required int zmenenoPredDny}) {
      final f = File(cesta)..writeAsStringSync('x' * 8);
      f.setLastModifiedSync(_ted.subtract(Duration(days: zmenenoPredDny)));
      return f;
    }

    test(
        '⭐ `-wal` smazat nejde ⇒ hlavní soubor ZŮSTANE a příští pokus '
        'dokončí', () async {
      // Dnes by spadl: hlavní soubor se mazal PRVNÍ a `true` se vrátilo,
      // jakmile zmizel ⇒ smazáno 1, hlavní pryč, `-wal` navždy osiřelý.
      final zaklad = zakladKaranteny(45);
      polozCast(zaklad, zmenenoPredDny: 45);
      polozCast('$zaklad-shm', zmenenoPredDny: 45);
      // „Nesmazatelný" -wal: neprázdný adresář téhož jména (File.delete na
      // něm selže na každém systému).
      final wal = Directory('$zaklad-wal')..createSync();
      File('${wal.path}${Platform.pathSeparator}uvnitr').writeAsStringSync('w');

      final prvni = await KarantenaDb.smazNaZadostUzivatele(
        duvod: 'test',
        adresar: adresar,
      );

      expect(prvni, 0, reason: '🔴 Karanténa NENÍ celá pryč ⇒ ⛔ nehlásit.');
      expect(
        File(zaklad).existsSync(),
        isTrue,
        reason: '🔴 Hlavní soubor se maže až POSLEDNÍ — jinak zbytek '
            'zmizí z dohledu (úklid i „Moje data" hledají hlavní soubor).',
      );

      // Porucha pominula ⇒ příští úklid dokončí.
      wal.deleteSync(recursive: true);
      final druhy = await KarantenaDb.smazNaZadostUzivatele(
        duvod: 'test',
        adresar: adresar,
      );

      expect(druhy, 1);
      expect(File(zaklad).existsSync(), isFalse);
      expect(File('$zaklad-shm').existsSync(), isFalse);
    });

    test(
        '⭐ osiřelý `-wal` (hlavní už není) se ZAPOČÍTÁ do velikosti '
        'a po lhůtě se smaže', () async {
      // Dnes by spadl: `soubory()` hledal jen `….necitelna-<ms>.bak` ⇒
      // velikost 0 B a úklid o souboru nevěděl.
      final zaklad = zakladKaranteny(45);
      polozCast('$zaklad-wal', zmenenoPredDny: 45);

      expect(await KarantenaDb.velikostBajtu(adresar: adresar), 8);

      final smazano = await KarantenaDb.uklidPoLhute(
        ted: _ted,
        adresar: adresar,
      );

      expect(smazano, 1);
      expect(File('$zaklad-wal').existsSync(), isFalse);
      final historie = await NotificationCenter.load();
      expect(
        historie.where((z) => z.type == KarantenaDb.typStopy),
        isNotEmpty,
        reason: '⭐ I smazání zbytku musí mít stopu v historii.',
      );
    });

    test('⛔ osiřelý `-wal` PŘED lhůtou zůstává', () async {
      final zaklad = zakladKaranteny(3);
      polozCast('$zaklad-wal', zmenenoPredDny: 3);

      final smazano = await KarantenaDb.uklidPoLhute(
        ted: _ted,
        adresar: adresar,
      );

      expect(smazano, 0);
      expect(File('$zaklad-wal').existsSync(), isTrue);
    });

    test(
        '🪤 stará karanténa, ale ČERSTVĚ zapsaný `-wal` (obnova ze zálohy) '
        '⇒ ⛔ nemazat nic', () async {
      // Dnes by spadl: druhý podpis se bral jen z hlavního souboru ⇒ starý
      // ⇒ smazat, i když se do karantény nedávno psalo.
      final zaklad = zakladKaranteny(45);
      polozCast(zaklad, zmenenoPredDny: 45);
      polozCast('$zaklad-wal', zmenenoPredDny: 1);

      final smazano = await KarantenaDb.uklidPoLhute(
        ted: _ted,
        adresar: adresar,
      );

      expect(smazano, 0);
      expect(File(zaklad).existsSync(), isTrue);
      expect(File('$zaklad-wal').existsSync(), isTrue);
    });

    test('⛔ živé databáze a jejich `-wal` se úklid nedotkne', () async {
      final ziva = polozCast(
        '${adresar.path}${Platform.pathSeparator}glucobite.sqlite',
        zmenenoPredDny: 400,
      );
      final zivaWal = polozCast('${ziva.path}-wal', zmenenoPredDny: 400);

      await KarantenaDb.uklidPoLhute(ted: _ted, adresar: adresar);
      await KarantenaDb.smazNaZadostUzivatele(duvod: 'x', adresar: adresar);

      expect(ziva.existsSync(), isTrue);
      expect(zivaWal.existsSync(), isTrue);
      expect(await KarantenaDb.velikostBajtu(adresar: adresar), 0);
    });
  });

  // ═════════════════════════════════════════════════════════════════ M59
  group('M59 — export všech dat nezůstane v mezipaměti', () {
    late Directory temp;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      temp = Directory.systemTemp.createTempSync('glucobite_m59');
    });

    tearDown(() {
      PizzaEffectReminderService.gatewayOverride = null;
      if (temp.existsSync()) temp.deleteSync(recursive: true);
    });

    Future<File> polozExport(
      String jmeno, {
      Duration stari = Duration.zero,
    }) async {
      final dir = await AccountSwitchCleanup.adresarExportu(tempAdresar: temp);
      dir.createSync(recursive: true);
      final f = File('${dir.path}${Platform.pathSeparator}$jmeno')
        ..writeAsStringSync('ZIP');
      f.setLastModifiedSync(DateTime.now().subtract(stari));
      return f;
    }

    test('⭐ přepnutí účtu smaže export účtu A (a nic jiného z mezipaměti)',
        () async {
      // Dnes by spadl: `smazOsobniNastaveni` exporty neznal (ani parametr
      // `tempAdresar`) ⇒ ZIP se všemi daty účtu A ležel dál.
      final export = await polozExport('glucobite-export.zip');
      final cizi = File('${temp.path}${Platform.pathSeparator}jina_cache.bin')
        ..writeAsStringSync('cache');
      final brana = _Brana();
      PizzaEffectReminderService.gatewayOverride = brana;

      await AccountSwitchCleanup.smazOsobniNastaveni(
        trezor: _TrezorVPameti(),
        brana: brana,
        tempAdresar: temp,
      );

      expect(export.existsSync(), isFalse);
      expect(
        cizi.existsSync(),
        isTrue,
        reason: '⛔ Úklid smí jen `<temp>/exports/`, nic dalšího.',
      );
    });

    test('bez lhůty smaže všechny exporty; se lhůtou jen starší', () async {
      final stary = await polozExport(
        'stary.zip',
        stari: const Duration(hours: 2),
      );
      final cerstvy = await polozExport('cerstvy.zip');

      final poLhute = await AccountSwitchCleanup.smazExporty(
        tempAdresar: temp,
        starsiNez: AccountSwitchCleanup.exportyLhuta,
      );
      expect(poLhute, 1);
      expect(stary.existsSync(), isFalse);
      expect(
        cerstvy.existsSync(),
        isTrue,
        reason: '⭐ Čerstvý export si může zrovna číst sdílení.',
      );

      final vse = await AccountSwitchCleanup.smazExporty(tempAdresar: temp);
      expect(vse, 1);
      expect(cerstvy.existsSync(), isFalse);
    });

    test('bez adresáře exportů ⇒ 0, nic nevyhodí', () async {
      expect(await AccountSwitchCleanup.smazExporty(tempAdresar: temp), 0);
    });

    test('⭐ „Moje data" zapisuje export do `<temp>/exports` a po smazání '
        'účtu ho uklidí', () {
      // Dnes by spadl: export šel rovnou do `getTemporaryDirectory()` a po
      // `purgeLocalAccountData` se nic neuklízelo.
      final f = File('lib/presentation/pages/settings/my_data_page.dart');
      expect(f.existsSync(), isTrue, reason: 'měřidlo je slepé');
      final kod = _bezKomentaru(f.readAsStringSync());
      expect(kod, contains('purgeLocalAccountData()')); // pozitivní kontrola
      expect(kod, contains('AccountSwitchCleanup.adresarExportu()'));
      expect(kod, isNot(contains('getTemporaryDirectory()')));
      final poPurge = kod.substring(kod.indexOf('purgeLocalAccountData()'));
      expect(poPurge, contains('AccountSwitchCleanup.smazExporty()'));
    });
  });

  // ═══════════════════════════════════════════════════════ PŘEDAT V4-6
  group('PŘEDAT V4-6 — popis účelu „Hlášení chyb a pádů" nelže', () {
    test('⭐ popis NEslibuje anonymitu (přihlášený posílá token)', () {
      // Dnes by spadl: „Anonymní technická hlášení o pádech aplikace…",
      // přitom od M57 server ví, od koho hlášení je.
      final f = File('lib/presentation/pages/consents/consents_page.dart');
      expect(f.existsSync(), isTrue, reason: 'měřidlo je slepé');
      final kod = _bezKomentaru(f.readAsStringSync());
      final start = kod.indexOf("key: 'crash_reports'");
      expect(start, greaterThanOrEqualTo(0), reason: 'měřidlo je slepé');
      final konec = kod.indexOf('_ConsentPurpose(', start);
      final blok = kod.substring(start, konec < 0 ? kod.length : konec);
      expect(blok, contains('Hlášení chyb a pádů')); // pozitivní kontrola
      expect(blok, contains('Neobsahují vaše zdravotní data'));
      expect(blok.toLowerCase(), isNot(contains('anonym')));
    });
  });
}
