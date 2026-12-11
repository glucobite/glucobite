// 🔴🔴 KARANTÉNA: 30denní lhůta — a hlavně KDY SE MAZAT ⛔ NESMÍ.
//
// ## O co tu jde
//
// `*.necitelna-<ms>.bak` je **poslední kopie pacientových dat**, ke které se
// ztratil klíč (AUD-04). Majitel 16. 9. 2026 rozhodl, že se má sama smazat
// **po 30 dnech**. ⚠️ Tenhle test hlídá hlavně tu druhou půlku rozhodnutí:
//
// ⭐⭐ *Nemazat smí být výsledek nejistoty. **Smazat nikdy.***
//
// ⇒ Každý stav, ve kterém stáří ⛔ **neumíme doložit**, musí skončit
// „nechat ležet". Doložit ho umí jedině **razítko ve JMÉNĚ souboru** —
// to přežije smazání prefs, přepnutí účtu i reinstalaci.
//
// ## 🪤 Past, na kterou tenhle test existuje
//
// Zastaralý zápis v backlogu tvrdil, že `account_switch_cleanup.dart:136`
// klíče karantény **maže**. ⛔ Kód dělá přesně opak — `prefsZarizeni` je
// seznam klíčů, které se ZÁMĚRNĚ NEMAŽOU. Kdo by ten zápis vzal vážně,
// začal by řešit problém, který neexistuje, a minul ten skutečný.
// ⇒ Poslední skupina testů to zamyká z obou stran.
//
//     cd mobile && flutter test test/data/local/karantena_lhuta_test.dart
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/karantena_db.dart';
import 'package:mobile/core/services/notification_center.dart';

/// Pevný „teď" — ⭐ test o lhůtách se ⛔ nesmí ptát systémových hodin.
final DateTime _ted = DateTime.utc(2026, 9, 22, 12);

String _karantenaStara(int dnu) {
  final razitko = _ted.subtract(Duration(days: dnu)).millisecondsSinceEpoch;
  return '/data/glucobite.sqlite.necitelna-$razitko.bak';
}

int _msPred(int dnu) =>
    _ted.subtract(Duration(days: dnu)).millisecondsSinceEpoch;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

  // ───────────────────────────────── 1) PRAVIDLO (čistá funkce, bez disku)

  group('🔴 ⛔ NEMAZAT: každá nejistota končí „nechat"', () {
    test('⛔ cizí soubor se karantény vůbec netýká', () {
      for (final cesta in <String>[
        '/data/glucobite.sqlite',
        '/data/glucobite.sqlite-wal',
        '/data/glucobite.sqlite.necitelna-1750000000000.bak-wal',
        '/data/export.zip',
      ]) {
        expect(
          KarantenaDb.vyhodnot(
            cesta: cesta,
            zmenenoMs: _msPred(900),
            nyniMs: _ted.millisecondsSinceEpoch,
          ),
          VerdiktUklidu.neniKarantena,
          reason: '🔴 $cesta ⛔ není karanténa — sahat na něj je cizí mazání. '
              'Postranní `-wal` se maže JEN s hlavním souborem.',
        );
      }
    });

    test('⛔ nečitelné razítko ⇒ stáří NEZNÁME ⇒ nechat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: '/data/glucobite.sqlite.necitelna-'
              '99999999999999999999999999999.bak',
          zmenenoMs: _msPred(900),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.razitkoNecitelne,
        reason: '⭐ Číslo mimo rozsah je totéž co žádné číslo. ⛔ Nehádat.',
      );
    });

    test('🪤 razítko Z BUDOUCNOSTI ⇒ hodiny lžou ⇒ nechat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: _karantenaStara(-3), // o tři dny dopředu
          zmenenoMs: _msPred(900),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.hodinyNesedi,
        reason: '🔴 Záporné stáří není stáří. Kdyby se počítalo, '
            'posunuté hodiny by smazaly čerstvou karanténu.',
      );
    });

    test('🪤 razítko z pravěku ⇒ hodiny lžou ⇒ nechat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: '/data/glucobite.sqlite.necitelna-12345.bak',
          zmenenoMs: _msPred(900),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.hodinyNesedi,
        reason: '⭐ 1970 appka vyrobit nemohla ⇒ razítko nevypovídá o ničem.',
      );
    });

    test('⛔ čas změny se nezjistil ⇒ chybí druhý podpis ⇒ nechat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: _karantenaStara(400),
          zmenenoMs: null,
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.zmenaNezjistena,
      );
    });

    test('🪤 nedávno zapsaný soubor ⇒ OBNOVA ZE ZÁLOHY ⇒ nechat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: _karantenaStara(400),
          zmenenoMs: _msPred(2),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.souborJeCerstvy,
        reason: '🔴🔴 Obnova telefonu ze zálohy je JEDINÝ případ, kdy se '
            'klíč může vrátit. ⛔ Právě tehdy soubor zahodit nesmíme — '
            'a právě tehdy má jméno prastaré razítko.',
      );
    });
  });

  group('⏱️ lhůta: 30 dní, ⛔ ani o den dřív', () {
    test('29 dní ⇒ ⛔ nechat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: _karantenaStara(29),
          zmenenoMs: _msPred(40),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.lhutaNeuplynula,
      );
    });

    test('🪤 o milisekundu dřív ⇒ ⛔ pořád nechat', () {
      final razitko = _ted
          .subtract(KarantenaDb.lhutaVychozi)
          .add(const Duration(milliseconds: 1))
          .millisecondsSinceEpoch;
      expect(
        KarantenaDb.vyhodnot(
          cesta: '/data/glucobite.sqlite.necitelna-$razitko.bak',
          zmenenoMs: _msPred(40),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.lhutaNeuplynula,
        reason: '⭐ Hranice se měří, ⛔ neodhaduje.',
      );
    });

    test('✅ 31 dní + starý zápis ⇒ smazat', () {
      expect(
        KarantenaDb.vyhodnot(
          cesta: _karantenaStara(31),
          zmenenoMs: _msPred(40),
          nyniMs: _ted.millisecondsSinceEpoch,
        ),
        VerdiktUklidu.smazat,
      );
    });

    test('⚠️ lhůta je 30 dní — rozhodnutí majitele 16. 9. 2026', () {
      expect(KarantenaDb.lhutaVychozi, const Duration(days: 30));
    });
  });

  // ───────────────────────────────────── 2) SKUTEČNÉ SOUBORY NA DISKU

  group('🗄️ úklid na disku', () {
    late Directory adresar;

    setUp(() {
      adresar = Directory.systemTemp.createTempSync('glucobite_karantena');
    });

    tearDown(() {
      if (adresar.existsSync()) adresar.deleteSync(recursive: true);
    });

    /// Vyrobí karanténu starou [dnu] dní i s postranními soubory.
    /// Čas změny se nastaví na [zmenenoPredDny] (default = stejně starý).
    String polozKarantenu(int dnu, {int? zmenenoPredDny}) {
      final razitko = _ted.subtract(Duration(days: dnu)).millisecondsSinceEpoch;
      final zaklad = '${adresar.path}${Platform.pathSeparator}'
          'glucobite.sqlite.necitelna-$razitko.bak';
      final zmeneno = _ted.subtract(Duration(days: zmenenoPredDny ?? dnu));
      for (final pripona in <String>['', '-wal', '-shm']) {
        final f = File('$zaklad$pripona')..writeAsStringSync('data$pripona');
        f.setLastModifiedSync(zmeneno);
      }
      return zaklad;
    }

    test('🔴 smaže SE jen ta po lhůtě — i s `-wal` a `-shm`', () async {
      final stara = polozKarantenu(45);
      final cerstva = polozKarantenu(3);
      // ⭐ Živá databáze vedle. Kdyby ji úklid trefil, je to katastrofa.
      final ziva = File('${adresar.path}${Platform.pathSeparator}'
          'glucobite.sqlite')
        ..writeAsStringSync('ZIVA DB');

      final smazano = await KarantenaDb.uklidPoLhute(
        ted: _ted,
        adresar: adresar,
      );

      expect(smazano, 1);
      for (final pripona in <String>['', '-wal', '-shm']) {
        expect(
          File('$stara$pripona').existsSync(),
          isFalse,
          reason: '⭐ `-wal` musí jít S databází — samotný by to bylo '
              'jen smetí, o kterém nikdo neví, proč tam je.',
        );
        expect(
          File('$cerstva$pripona').existsSync(),
          isTrue,
          reason: '🔴 Karanténa před lhůtou ⛔ ZŮSTÁVÁ.',
        );
      }
      expect(
        ziva.existsSync(),
        isTrue,
        reason: '🔴🔴 Úklid se ⛔ NESMÍ dotknout ničeho, co není karanténa.',
      );
    });

    test('🪤 stará podle jména, ale ČERSTVĚ zapsaná ⇒ ⛔ NEMAZAT', () async {
      final obnovena = polozKarantenu(400, zmenenoPredDny: 1);

      final smazano = await KarantenaDb.uklidPoLhute(
        ted: _ted,
        adresar: adresar,
      );

      expect(smazano, 0);
      expect(
        File(obnovena).existsSync(),
        isTrue,
        reason: '🔴🔴 Přesně takhle vypadá soubor po obnově telefonu ze '
            'zálohy — a to je jediná situace, kdy se klíč může vrátit.',
      );
    });

    test('⭐ po smazání zůstane STOPA v historii', () async {
      polozKarantenu(60);

      await KarantenaDb.uklidPoLhute(ted: _ted, adresar: adresar);

      final historie = await NotificationCenter.load();
      expect(
        historie.where((z) => z.type == KarantenaDb.typStopy),
        isNotEmpty,
        reason: '⭐ Tiché mazání dat je přesně to, proti čemu AUD-04 vznikl. '
            'I to legitimní musí být dohledatelné.',
      );
    });

    test('⛔ když se nic nesmazalo, ⛔ žádná stopa se nevyrábí', () async {
      polozKarantenu(3);

      await KarantenaDb.uklidPoLhute(ted: _ted, adresar: adresar);

      final historie = await NotificationCenter.load();
      expect(
        historie.where((z) => z.type == KarantenaDb.typStopy),
        isEmpty,
        reason: '🪤 Záznam „smazáno" u nesmazaného souboru je lež v historii.',
      );
    });

    test('📊 velikost sčítá hlavní soubor I postranní', () async {
      polozKarantenu(3); // 'data' + 'data-wal' + 'data-shm'
      final velikost = await KarantenaDb.velikostBajtu(adresar: adresar);
      expect(velikost, 4 + 8 + 8);
    });

    test('📊 bez karantény je velikost 0 (⇒ na obrazovce se nic neukáže)',
        () async {
      expect(await KarantenaDb.velikostBajtu(adresar: adresar), 0);
    });

    test('🗑️ na VÝSLOVNOU žádost se smaže i ta před lhůtou', () async {
      final cerstva = polozKarantenu(1);

      final smazano = await KarantenaDb.smazNaZadostUzivatele(
        duvod: 'test',
        adresar: adresar,
      );

      expect(smazano, 1);
      expect(
        File(cerstva).existsSync(),
        isFalse,
        reason: '⭐ Člověk nechal smazat svá data. Nechat mu v telefonu '
            'šifrovaný pozůstatek by bylo porušení toho, oč požádal.',
      );
    });

    test('⭐ záznam v prefs se zahodí AŽ když soubor opravdu zmizel',
        () async {
      final stara = polozKarantenu(45);
      final cerstva = polozKarantenu(2);

      // Záznam ukazuje na tu ČERSTVOU, která přežije ⇒ ⛔ nesmí zmizet.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.dbQuarantinePath: cerstva,
        PrefKeys.dbQuarantineAt: _msPred(2),
      });
      await KarantenaDb.uklidPoLhute(ted: _ted, adresar: adresar);
      var prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getString(PrefKeys.dbQuarantinePath),
        cerstva,
        reason: '🔴 Cesta k EXISTUJÍCÍ karanténě je jediné, co o ní víme.',
      );

      // A teď na tu smazanou.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.dbQuarantinePath: stara,
        PrefKeys.dbQuarantineAt: _msPred(45),
      });
      await KarantenaDb.uklidPoLhute(ted: _ted, adresar: adresar);
      prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(PrefKeys.dbQuarantinePath), isNull);
      expect(prefs.getInt(PrefKeys.dbQuarantineAt), isNull);
    });
  });

  // ─────────────────────────── 3) NAPOJENÍ (a 🪤 past ze zastaralého zápisu)

  group('🪤 kdo karanténu maže a kdo ⛔ NE', () {
    String zdroj(String cesta) => File(cesta).readAsStringSync();

    test('✅ start aplikace spouští úklid po lhůtě', () {
      expect(
        zdroj('lib/main.dart'),
        contains('KarantenaDb.uklidPoLhute('),
        reason: '⛔ Bez volání je lhůta jen komentář.',
      );
    });

    test('✅ smazání účtu karanténu uklidí', () {
      expect(
        zdroj('lib/data/repositories/auth_repository_impl.dart'),
        contains('KarantenaDb.smazNaZadostUzivatele('),
        reason: '⭐ `wipeAllHealthData()` o odloženém souboru neví — '
            'leží mimo Drift.',
      );
    });

    test('🔴🔴 PŘEPNUTÍ ÚČTU karanténu ⛔ NEMAŽE (ani soubor, ani klíče)', () {
      // 🪤 Zastaralý zápis v backlogu tvrdil opak. ⭐ Klíče popisují
      // ZAŘÍZENÍ, ⛔ ne člověka — a soubor patří tomu, komu se ztratil klíč.
      expect(
        zdroj('lib/core/services/account_switch_cleanup.dart'),
        isNot(contains('KarantenaDb')),
        reason: '🔴 Přepnutí účtu ⛔ není žádost o výmaz dat.',
      );
      expect(
        AccountSwitchCleanup.prefsZarizeni,
        containsAll(<String>[
          PrefKeys.dbQuarantinePath,
          PrefKeys.dbQuarantineAt,
        ]),
      );
      expect(
        AccountSwitchCleanup.prefsOsobni,
        isNot(contains(PrefKeys.dbQuarantinePath)),
      );
    });

    test('⭐ lhůta se odpočítává z JMÉNA souboru, ⛔ ne z prefs', () {
      // 🔴 Klíče v prefs drží jen POSLEDNÍ karanténu a dají se ztratit.
      // Jméno přežije všechno — proto je zdrojem pravdy ono.
      final telo = zdroj('lib/core/services/karantena_db.dart');
      expect(telo, contains(r'\.necitelna-(\d+)\.bak$'));
      expect(
        KarantenaDb.vzorJmena.hasMatch(
          '/x/glucobite.sqlite.necitelna-1750000000000.bak',
        ),
        isTrue,
        reason: '🪤 Kdyby se změnil formát jména v `app_database.dart`, '
            'úklid by soubor přestal poznávat a ten by zůstal navždy.',
      );
    });
  });
}
