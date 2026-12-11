// 🔴🔴 POJISTKA: vynucené odhlášení ⛔ NESMÍ být tiché (AUD-03, zbytek)
//
// ## Co to hlídá
//
// Když serveru 2× selže obnova přihlášení (401/403), `AuthInterceptor` zavolá
// `forceLogout()`. Od té chvíle **stojí sběr dat a nevyhodnocují se alarmy** —
// a obnovit to umí jedině vědomé přihlášení.
//
// Do 16. 9. 2026 se to člověk dozvěděl **až za 45 minut** z pojistky mrtvého
// muže, a to hláškou, která ⛔ neřekla PROČ. ⇒ Nejhorší varianta: usne s tím,
// že mu appka hlídá noc, a ona nehlídá.
//
// ⭐⭐ PRAVIDLO: *Když se bezpečnostní funkce zastaví, ⛔ nesmí to být ticho —
// a cesta zpátky musí být kratší než hledání v nastavení.*
//
// ## ❓ Rozhodnutí majitele (16. 9. 2026)
//
// ⛔ **Žádný tichý pokus o přihlášení.** Sem se chodí, až když obnova
// **dvakrát** dostala 401/403 ⇒ další pokus by stejně neprošel a tiché
// opakované přihlašování je vlastní třída rizik.
// 🪤 Tenhle test to zamyká: kdyby někdo „pro pohodlí" doplnil automatický
// retry, ⭐ musí to být **vědomé rozhodnutí**, ⛔ ne mimochodem.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/vynucene_odhlaseni.dart';

/// Brána na oko — pamatuje si, co jí kdo poslal.
class _Brana implements NotificationGateway {
  final List<int> zobrazeno = <int>[];
  final List<int> zruseno = <int>[];

  /// Když je `true`, `show` selže — ⭐ simulace chybějícího oprávnění.
  bool showSelze = false;

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    if (showSelze) throw StateError('bez opravneni (simulace)');
    zobrazeno.add(id);
  }

  @override
  Future<bool> scheduleExact(int id, DateTime fireAt, NotificationSpec spec) async =>
      true;

  @override
  Future<void> cancel(int id) async => zruseno.add(id);

  @override
  Future<Set<int>?> pendingAlarmIds() async => <int>{};
}

void main() {
  late SharedPreferences prefs;
  late _Brana brana;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    prefs = await SharedPreferences.getInstance();
    brana = _Brana();
  });

  group('🔴 odhlášení se OZVE', () {
    test('🔴🔴 pošle notifikaci HNED — ⛔ ne za 45 minut', () async {
      await VynuceneOdhlaseni.nastalo(prefs: prefs, gateway: brana);

      expect(
        brana.zobrazeno,
        <int>[VynuceneOdhlaseni.notifId],
        reason: '🔴 Bez okamžité notifikace se člověk dozví až z pojistky '
            'mrtvého muže — a to je 45 minut ticha nad nevyhodnocenými '
            'nočními alarmy.',
      );
    });

    test('⭐ zapíše TRVALÝ příznak (přežije restart appky i telefonu)',
        () async {
      final kdy = DateTime(2026, 9, 16, 3, 20);
      await VynuceneOdhlaseni.nastalo(
        prefs: prefs,
        gateway: brana,
        now: kdy,
      );

      expect(VynuceneOdhlaseni.kdy(prefs), kdy);
    });

    test('🪤 když notifikace selže, příznak se zapíše STEJNĚ', () async {
      // ⭐ Dvě nezávislé cesty. Notifikaci může sežrat chybějící oprávnění;
      // příznak na přihlašovací obrazovce přežije i to.
      brana.showSelze = true;

      await VynuceneOdhlaseni.nastalo(prefs: prefs, gateway: brana);

      expect(brana.zobrazeno, isEmpty);
      expect(
        VynuceneOdhlaseni.kdy(prefs),
        isNotNull,
        reason: '⛔ Kdyby selhání notifikace shodilo i zápis příznaku, '
            'zůstalo by po vynuceném odhlášení ÚPLNÉ ticho.',
      );
    });

    test('⛔ nikdy nehází — běží uvnitř onError interceptoru', () async {
      brana.showSelze = true;
      // Nesmí vyhodit ⇒ absence výjimky je celé tvrzení.
      await VynuceneOdhlaseni.nastalo(prefs: prefs, gateway: brana);
    });
  });

  group('⭐ cesta zpátky', () {
    test('✅ po přihlášení příznak zmizí a notifikace se zruší', () async {
      await VynuceneOdhlaseni.nastalo(prefs: prefs, gateway: brana);
      expect(VynuceneOdhlaseni.kdy(prefs), isNotNull);

      await VynuceneOdhlaseni.vyreseno(prefs: prefs, gateway: brana);

      expect(VynuceneOdhlaseni.kdy(prefs), isNull);
      expect(brana.zruseno, contains(VynuceneOdhlaseni.notifId));
    });

    test('⭐ bez odhlášení je příznak prázdný (⛔ žádný planý banner)', () {
      expect(VynuceneOdhlaseni.kdy(prefs), isNull);
    });
  });

  group('🪤 pojistky proti tichému zrušení', () {
    test('🔴 kód ⛔ NESMÍ obsahovat automatický pokus o přihlášení', () {
      // ⭐ Rozhodnutí majitele 16. 9. 2026: ⛔ žádný tichý retry.
      // Kdyby ho někdo doplnil, tenhle test zčervená a donutí ho to
      // rozhodnout znovu — ⛔ ne to protlačit mimochodem.
      //
      // 🪤 PRVNÍ VERZE TOHOHLE TESTU SPADLA NA VLASTNÍ DOKUMENTACI:
      // hledala `login(` v celém souboru a našla ho v komentáři
      // *„monitoring umí obnovit jedině `login()`"* — tedy ve větě, která
      // to pravidlo VYSVĚTLUJE.
      // ⭐⭐ PRAVIDLO: *Měřidlo musí měřit KÓD, ⛔ ne komentář, který ho
      // vysvětluje.* (Sourozenec pravidla „měřidlo nesmí trestat za to,
      // že se kód píše čistě".)
      final zdroj = _bezKomentaru(
        _precti('lib/core/services/vynucene_odhlaseni.dart'),
      );
      for (final zakazane in <String>['login(', 'tryAutoLogin', 'refresh(']) {
        expect(
          zdroj.contains(zakazane),
          isFalse,
          reason: '⛔ `$zakazane` v KÓDU téhle služby znamená pokus '
              'o automatické přihlášení. To je ZAKÁZANÉ rozhodnutím '
              'majitele — sem se chodí, až když obnova 2× dostala 401/403.',
        );
      }
    });

    test('⭐ měřidlo umí zčervenat (pozitivní kontrola)', () {
      // ⛔ Kdyby `_bezKomentaru` omylem zahodilo všechno, test výš by
      // procházel naprázdno a netvrdil by nic.
      const vzorek = '''
/// login( v komentari
void f() {
  neco.login(); // tohle je KOD
}
''';
      final ocistene = _bezKomentaru(vzorek);
      expect(ocistene.contains('login('), isTrue,
          reason: '⛔ Volání v kódu musí přežít.',);
      expect(ocistene.contains('v komentari'), isFalse,
          reason: '⛔ Komentář se měl zahodit.',);
    });

    test('⭐ ID notifikace se ⛔ nesmí krýt s pojistkou mrtvého muže', () {
      // 43 = watchdog. Obě hlášky mohou platit zároveň a ⛔ nesmí se přebít.
      expect(VynuceneOdhlaseni.notifId, isNot(43));
    });

    test('⭐ vlastní kanál — ⛔ nedá se ztlumit spolu s hypo alarmem', () {
      expect(VynuceneOdhlaseni.channelId, isNot('cgm_monitor_watchdog'));
      expect(VynuceneOdhlaseni.channelId.isNotEmpty, isTrue);
    });

    test('🔴 příznak je zařazený jako OSOBNÍ (⛔ účet B ho nezdědí)', () {
      expect(
        AccountSwitchCleanup.prefsOsobni,
        contains(PrefKeys.vynuceneOdhlaseniAt),
        reason: '⛔ Kdyby zůstal, uvidí nově přihlášený člověk varování '
            'o CIZÍM odhlášení — a jeho alarmy přitom běží.',
      );
    });

    test('⭐ text notifikace říká, že alarmy NEBĚŽÍ', () {
      // ⛔ Obecné „byli jste odhlášeni" se odklikne. Důsledek musí být vidět.
      expect(VynuceneOdhlaseni.spec.body, contains('NEBĚŽÍ'));
      expect(VynuceneOdhlaseni.spec.body, contains('hypo'));
    });

    test('⭐ přihlašovací obrazovka ten příznak OPRAVDU čte', () {
      final zdroj = _precti('lib/presentation/pages/auth/login_page.dart');
      expect(
        zdroj.contains('VynuceneOdhlaseni.kdy'),
        isTrue,
        reason: '⛔ Bez toho by byl příznak jen mrtvý zápis v prefs.',
      );
    });

    test('⭐ příznak maže JEN úspěšný login', () {
      final zdroj = _precti('lib/data/repositories/auth_repository_impl.dart');
      expect(zdroj.contains('VynuceneOdhlaseni.nastalo'), isTrue);
      expect(zdroj.contains('VynuceneOdhlaseni.vyreseno'), isTrue);
    });
  });
}

/// Vyhodí ze zdroje komentáře (`///` i `//`), ať měřidlo měří **kód**.
///
/// ⚠️ Je to záměrně jednoduché, ⛔ ne plnohodnotný parser: `//` uvnitř
/// řetězce by se taky uřízlo. ⭐ Pro tenhle účel to stačí a je to
/// **bezpečný směr** — po ořezu zbude MÍŇ textu, takže test může leda
/// přehlédnout, ⛔ nikdy ne obvinit nevinného.
String _bezKomentaru(String zdroj) {
  final out = StringBuffer();
  for (final radek in zdroj.split('\n')) {
    final orez = radek.trimLeft();
    if (orez.startsWith('///') || orez.startsWith('//')) continue;
    final i = radek.indexOf('//');
    out.writeln(i >= 0 ? radek.substring(0, i) : radek);
  }
  return out.toString();
}

String _precti(String cesta) {
  // ignore: avoid_slow_async_io
  final f = File(cesta);
  expect(f.existsSync(), isTrue, reason: '⛔ Nenasel jsem $cesta.');
  return f.readAsStringSync();
}
