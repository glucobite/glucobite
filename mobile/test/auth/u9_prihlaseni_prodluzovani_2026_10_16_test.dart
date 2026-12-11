// 🔴 U9 (incident 16. 10. 2026) — přihlášení k serveru ⛔ nesmí vypršet potichu
//
// Refresh token vznikl 16. 9., server ho držel pevně 30 dní a obnova ho
// neprodlužovala. 16. 10. server obnovu odmítl ⇒ telefon odhlášen ⇒ červený
// pruh „Aplikace není přihlášená k serveru…", alarmy na pozadí stály.
// Klepnutí na pruh vedlo na stránku SENZORU (Dexcom přihlášený) a majitel
// musel přes Nastavení → odhlásit → přihlásit.
//
// Hlídá:
//  * žlutý pruh „vyprší za X dní" (< 14 dní ano, ≥ 14 ne, neznámé datum ne)
//    a jeho tlačítko vede na přihlášení;
//  * červený pruh „není přihlášená k serveru" vede na přihlášení;
//  * notifikace „odhlášeno od serveru" z pozadí nejvýš JEDNOU za událost;
//  * odpověď obnovy BEZ nového pole (starý server) nic nerozbije.
//
// Na kódu PŘED U9 (HEAD b38ff92e) soubor ⛔ ani nepřeloží: chybí
// `PlatnostPrihlaseni`, `VyprseniPrihlaseniPruh`, `cgmVarovaniCil`,
// `NotifTapTarget.prihlaseni`, `obnovaNaPozadiOdmitnuta` (= padá);
// a pruh vedl natvrdo na `/sensor`. Po opravě projde.
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart';
import 'package:mobile/core/services/vynucene_odhlaseni.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart'
    show znovuPrihlaseniCilPoUspechu;
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart'
    show cgmVarovaniCil, kVarovaniNeprihlasenoKServeru,
        kVarovaniPrihlaseniNecitelne;
import 'package:mobile/presentation/pages/dashboard/vyprseni_prihlaseni_pruh.dart';

class _Brana implements NotificationGateway {
  final List<NotificationSpec> zobrazeno = <NotificationSpec>[];
  final List<int> zruseno = <int>[];

  @override
  Future<void> show(int id, NotificationSpec spec) async => zobrazeno.add(spec);

  @override
  Future<bool> scheduleExact(int id, DateTime fireAt, NotificationSpec spec) async =>
      true;

  @override
  Future<void> cancel(int id) async => zruseno.add(id);

  @override
  Future<Set<int>?> pendingAlarmIds() async => <int>{};
}

/// Zdroják bez komentářů (gotcha: pojistku nesmí uspokojit komentář).
String _bezKomentaru(String zdroj) => zdroj
    .replaceAll(RegExp(r'/\*[\s\S]*?\*/'), '')
    .split('\n')
    .map((r) {
      final i = r.indexOf('//');
      return i < 0 ? r : r.substring(0, i);
    })
    .join('\n');

final DateTime _ted = DateTime.utc(2026, 10, 16, 10, 10);

void main() {
  group('PlatnostPrihlaseni — kdy varovat', () {
    test('zbývá 13 dní ⇒ varovat (< 14) _2026_10_16', () {
      final v = _ted.add(const Duration(days: 13));
      expect(PlatnostPrihlaseni.ukazatVarovani(v, _ted), isTrue);
      expect(PlatnostPrihlaseni.dnyDoVyprseni(v, _ted), 13);
    });

    test('zbývá 14 dní a víc ⇒ NEvarovat _2026_10_16', () {
      expect(
        PlatnostPrihlaseni.ukazatVarovani(
          _ted.add(const Duration(days: 14)),
          _ted,
        ),
        isFalse,
      );
      expect(
        PlatnostPrihlaseni.ukazatVarovani(
          _ted.add(const Duration(days: 30)),
          _ted,
        ),
        isFalse,
      );
    });

    test('neznámé datum (starý server) ⇒ nic _2026_10_16', () {
      expect(PlatnostPrihlaseni.ukazatVarovani(null, _ted), isFalse);
      expect(PlatnostPrihlaseni.dnyDoVyprseni(null, _ted), isNull);
    });

    test('dny se zaokrouhlují nahoru, prošlé = 0 _2026_10_16', () {
      expect(
        PlatnostPrihlaseni.dnyDoVyprseni(
          _ted.add(const Duration(hours: 30)),
          _ted,
        ),
        2,
      );
      expect(
        PlatnostPrihlaseni.dnyDoVyprseni(
          _ted.subtract(const Duration(hours: 1)),
          _ted,
        ),
        0,
      );
    });
  });

  group('ukládání data z odpovědi', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('nový server: datum se uloží _2026_10_16', () async {
      final prefs = await SharedPreferences.getInstance();
      await PlatnostPrihlaseni.ulozZOdpovedi(
        <String, dynamic>{
          'access_token': 'a',
          'refresh_expires_at': '2026-11-15T10:10:00+00:00',
        },
        novePrihlaseni: false,
        prefs: prefs,
      );
      expect(
        PlatnostPrihlaseni.vyprsi(prefs),
        DateTime.utc(2026, 11, 15, 10, 10),
      );
    });

    test('obnova ze STARÉHO serveru (bez pole) nechá datum být _2026_10_16',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.serverPrihlaseniVyprsiAt: '2026-11-15T10:10:00.000Z',
      });
      final prefs = await SharedPreferences.getInstance();
      await PlatnostPrihlaseni.ulozZOdpovedi(
        <String, dynamic>{'access_token': 'a', 'token_type': 'bearer'},
        novePrihlaseni: false,
        prefs: prefs,
      );
      expect(PlatnostPrihlaseni.vyprsi(prefs), isNotNull);
    });

    test('login na STARÝ server (bez pole) datum smaže — nevymýšlet '
        '_2026_10_16', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.serverPrihlaseniVyprsiAt: '2026-11-15T10:10:00.000Z',
      });
      final prefs = await SharedPreferences.getInstance();
      await PlatnostPrihlaseni.ulozZOdpovedi(
        <String, dynamic>{'access_token': 'a'},
        novePrihlaseni: true,
        prefs: prefs,
      );
      expect(PlatnostPrihlaseni.vyprsi(prefs), isNull);
    });

    test('AuthApi.refresh se starým serverem (bez pole) vrátí token '
        '_2026_10_16', () async {
      final dio = Dio(BaseOptions(baseUrl: 'https://test'));
      dio.interceptors.add(
        InterceptorsWrapper(
          onRequest: (o, h) => h.resolve(
            Response<Map<String, dynamic>>(
              requestOptions: o,
              statusCode: 200,
              data: <String, dynamic>{
                'access_token': 'novy',
                'token_type': 'bearer',
              },
            ),
          ),
        ),
      );
      expect(await AuthApi(dio: dio).refresh(), 'novy');
      final prefs = await SharedPreferences.getInstance();
      expect(PlatnostPrihlaseni.vyprsi(prefs), isNull);
    });

    test('AuthApi.refresh s novým serverem datum uloží _2026_10_16', () async {
      final dio = Dio(BaseOptions(baseUrl: 'https://test'));
      dio.interceptors.add(
        InterceptorsWrapper(
          onRequest: (o, h) => h.resolve(
            Response<Map<String, dynamic>>(
              requestOptions: o,
              statusCode: 200,
              data: <String, dynamic>{
                'access_token': 'novy',
                'refresh_expires_at': '2026-11-15T10:10:00+00:00',
              },
            ),
          ),
        ),
      );
      expect(await AuthApi(dio: dio).refresh(), 'novy');
      final prefs = await SharedPreferences.getInstance();
      expect(PlatnostPrihlaseni.vyprsi(prefs), isNotNull);
    });
  });

  group('kam vede klepnutí', () {
    test('červený pruh „není přihlášená k serveru" ⇒ přihlášení _2026_10_16',
        () {
      expect(cgmVarovaniCil(kVarovaniNeprihlasenoKServeru), '/relogin');
      expect(cgmVarovaniCil(kVarovaniPrihlaseniNecitelne), '/relogin');
      expect(kZnovuPrihlaseniRoute, '/relogin');
    });

    test('ostatní varování (senzor) dál na senzor _2026_10_16', () {
      expect(
        cgmVarovaniCil('Dexcom není přihlášen na tomto telefonu — data jdou '
            'jen ze serveru (zpoždění). Přihlaste se: Menu → Senzor'),
        '/sensor',
      );
    });

    test('pruh na Přehledu cíl bere z cgmVarovaniCil (⛔ natvrdo /sensor) '
        '_2026_10_16', () {
      final kod = _bezKomentaru(
        File('lib/presentation/pages/dashboard/dashboard_page.dart')
            .readAsStringSync(),
      );
      final i = kod.indexOf('class _CgmSourceWarningBanner');
      expect(i, greaterThan(0));
      final banner = kod.substring(i, kod.indexOf('\nclass ', i + 10));
      expect(banner, contains('cgmVarovaniCil(message)'));
      expect(banner, isNot(contains("push('/sensor')")));
    });

    test('routa /relogin existuje a router ji nepřesměruje _2026_10_16', () {
      final kod = _bezKomentaru(
        File('lib/core/router/app_router.dart').readAsStringSync(),
      );
      expect(kod, contains('path: kZnovuPrihlaseniRoute'));
      expect(kod, contains('LoginPage(znovuPrihlaseni: true)'));
      expect(
        kod,
        contains('if (isOnReset || isOnRegister || isOnRelogin) return null;'),
      );
    });

    test('po znovu přihlášení zpět (nebo Přehled) _2026_10_16', () {
      expect(znovuPrihlaseniCilPoUspechu(lzeZpet: true), isNull);
      expect(znovuPrihlaseniCilPoUspechu(lzeZpet: false), '/dashboard');
    });

    test('notifikace z pozadí vede na přihlášení _2026_10_16', () {
      final payload = NotificationCenter.payloadFor(
        'h1',
        base: const <String, dynamic>{'kind': VynuceneOdhlaseni.kindPrihlaseni},
      );
      expect(
        NotificationCenter.tapTargetFor(payload),
        NotifTapTarget.prihlaseni,
      );
    });
  });

  group('notifikace při odhlášení na pozadí', () {
    late SharedPreferences prefs;
    late _Brana brana;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      prefs = await SharedPreferences.getInstance();
      brana = _Brana();
    });

    test('1. odmítnutí ticho, 2. JEDNA notifikace, další už ne _2026_10_16',
        () async {
      expect(
        await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana),
        isFalse,
      );
      expect(brana.zobrazeno, isEmpty);
      expect(
        await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana),
        isTrue,
      );
      for (var i = 0; i < 10; i++) {
        await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      }
      expect(brana.zobrazeno, hasLength(1), reason: '⛔ žádný spam');
      final spec = brana.zobrazeno.single;
      expect(spec.channelId, VynuceneOdhlaseni.channelId);
      expect(
        spec.channelId,
        isNot(startsWith('cgm_alarm')),
        reason: '⛔ ne kanál hypo alarmu',
      );
      expect(spec.importance, 'high');
      expect(spec.title, contains('odhlášeno od serveru'));
      expect(
        NotificationCenter.tapTargetFor(spec.payload),
        NotifTapTarget.prihlaseni,
      );
      expect(VynuceneOdhlaseni.cekaNaPrihlaseni(prefs), isTrue);
    });

    test('popředí už odhlášení hlásí (nastalo) ⇒ pozadí mlčí _2026_10_16',
        () async {
      await prefs.setInt(PrefKeys.vynuceneOdhlaseniAt, 1);
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      expect(brana.zobrazeno, isEmpty);
    });

    test('obnova prošla ⇒ počítadlo i hlášení pryč, nová událost cinkne '
        'znovu _2026_10_16', () async {
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      await VynuceneOdhlaseni.obnovaNaPozadiProsla(prefs, gateway: brana);
      expect(brana.zruseno, [VynuceneOdhlaseni.notifId]);
      expect(prefs.getInt(PrefKeys.bgObnovaOdmitnutaPocet), isNull);
      expect(VynuceneOdhlaseni.cekaNaPrihlaseni(prefs), isFalse);
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      expect(brana.zobrazeno, hasLength(2));
    });

    test('úspěšný login (vyreseno) uklidí hlášení z pozadí _2026_10_16',
        () async {
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(prefs, gateway: brana);
      await VynuceneOdhlaseni.vyreseno(prefs: prefs, gateway: brana);
      expect(VynuceneOdhlaseni.cekaNaPrihlaseni(prefs), isFalse);
      expect(prefs.getInt(PrefKeys.bgObnovaOdmitnutaPocet), isNull);
    });

    test('pozadí na odmítnutí obnovy hlásí (⛔ ne ticho) _2026_10_16', () {
      final kod = _bezKomentaru(
        File('lib/core/services/background_cgm_service.dart')
            .readAsStringSync(),
      );
      expect(
        kod,
        contains('resp.statusCode == 401 || resp.statusCode == 403'),
      );
      expect(kod, contains('VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta('));
      expect(kod, contains('VynuceneOdhlaseni.obnovaNaPozadiProsla('));
    });
  });

  group('žlutý pruh na Přehledu', () {
    Future<void> postav(
      WidgetTester tester, {
      String? vyprsi,
    }) async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        if (vyprsi != null) PrefKeys.serverPrihlaseniVyprsiAt: vyprsi,
      });
      final router = GoRouter(
        routes: [
          GoRoute(
            path: '/',
            builder: (_, __) => Scaffold(
              body: VyprseniPrihlaseniPruh(ted: () => _ted),
            ),
          ),
          GoRoute(
            path: kZnovuPrihlaseniRoute,
            builder: (_, __) => const Scaffold(body: Text('PRIHLASENI')),
          ),
        ],
      );
      await tester.pumpWidget(
        MaterialApp.router(
          routerConfig: router,
          locale: const Locale('cs'),
          supportedLocales: AppLocalizations.supportedLocales,
          localizationsDelegates: const [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
        ),
      );
      await tester.pump();
      await tester.pump();
    }

    testWidgets('zbývá 5 dní ⇒ pruh, tlačítko vede na přihlášení _2026_10_16',
        (tester) async {
      await postav(tester, vyprsi: '2026-10-21T10:10:00.000Z');
      expect(
        find.byKey(const ValueKey('u9-vyprseni-prihlaseni')),
        findsOneWidget,
      );
      expect(find.textContaining('vyprší za 5 dní'), findsOneWidget);
      await tester.tap(
        find.byKey(const ValueKey('u9-vyprseni-prihlaseni-tlacitko')),
      );
      await tester.pump();
      await tester.pump();
      expect(find.text('PRIHLASENI'), findsOneWidget);
    });

    testWidgets('zbývá 20 dní ⇒ nic _2026_10_16', (tester) async {
      await postav(tester, vyprsi: '2026-11-05T10:10:00.000Z');
      expect(
        find.byKey(const ValueKey('u9-vyprseni-prihlaseni')),
        findsNothing,
      );
    });

    testWidgets('neznámé datum ⇒ nic _2026_10_16', (tester) async {
      await postav(tester);
      expect(
        find.byKey(const ValueKey('u9-vyprseni-prihlaseni')),
        findsNothing,
      );
    });
  });
}
