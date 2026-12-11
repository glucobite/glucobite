/// ════════════════════════════════════════════════════════════════════════
/// ⭐ VV-R1 B (29. 10. 2026) — registrace s pozvánkou + pozvánky domácnosti.
///
/// Majitel 28. 10. 2026: *„ohledne registrace a domacnosti -> prosim B ->
/// jednoznacne“*; zadání 27. 10.: *„aby si kazdy mohl pridat sam sebe a pka
/// i pripadne dalsi cleny "domacnosti"“*.
///
/// „Dnes spadne → po opravě projde": před VV-R1 v mobilu
///   • registrace neměla odkaz pozvánky (`glucobite://register?…` = nic),
///   • 403 / 404 / 429 ukazovaly anglickou / obecnou větu,
///   • správa pozvánek (vytvořit, seznam, zrušit) neexistovala,
///   • na serveru jen s pozvánkami (bez `registration`) chyběl odkaz
///     „Vytvořit účet" ⇒ pozvaný neměl kam kód zadat.
///
///     cd mobile && flutter test test/presentation/auth/vv_r1_registrace_domacnost_2026_10_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/router/prichozi_odkaz.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/household_invites_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/account/pozvanky_domacnosti_page.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/pages/auth/register_page.dart';
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart';

class _MockAuthApi extends Mock implements AuthApi {}

const _kod = 'K7QM-3XRA-PZ9D-WT4H';

DioException _chyba(int status, Object? data, {String path = '/x'}) {
  final req = RequestOptions(path: path);
  return DioException(
    requestOptions: req,
    type: DioExceptionType.badResponse,
    response: Response<dynamic>(
      requestOptions: req,
      statusCode: status,
      data: data,
    ),
  );
}

Widget _host(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

const _sPozvankami = VersionInfoModuly(<String, bool>{
  'registration': false,
  'household_invites': true,
});

/// Falešné API pozvánek (stav v paměti).
class _FalesneApi extends HouseholdInvitesApi {
  _FalesneApi() : super(dio: Dio());

  final List<PolozkaPozvanky> polozky = <PolozkaPozvanky>[];
  final List<String?> vytvoreno = <String?>[];
  final List<int> zruseno = <int>[];
  Object? chybaSeznamu;
  Object? chybaVytvoreni;
  int _id = 0;

  @override
  Future<List<PolozkaPozvanky>> seznam() async {
    final c = chybaSeznamu;
    if (c != null) throw c;
    return List<PolozkaPozvanky>.of(polozky);
  }

  @override
  Future<NovaPozvanka> vytvor({String? poznamka}) async {
    final c = chybaVytvoreni;
    if (c != null) throw c;
    vytvoreno.add(poznamka);
    final id = ++_id;
    final platiDo = DateTime.utc(2026, 11, 5, 12);
    polozky.add(
      PolozkaPozvanky(
        id: id,
        stav: StavPozvanky.aktivni,
        poznamka: poznamka,
        platiDo: platiDo,
      ),
    );
    return NovaPozvanka(
      id: id,
      kod: _kod,
      odkaz: 'glucobite://register?invite_code=$_kod',
      poznamka: poznamka,
      platiDo: platiDo,
    );
  }

  @override
  Future<void> zrus(int id) async {
    zruseno.add(id);
    final i = polozky.indexWhere((p) => p.id == id);
    final p = polozky[i];
    polozky[i] = PolozkaPozvanky(
      id: p.id,
      stav: StavPozvanky.zrusena,
      poznamka: p.poznamka,
      platiDo: p.platiDo,
      zruseno: DateTime.utc(2026, 10, 29, 10),
    );
  }
}

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));

  tearDown(() {
    ServerConfig.moduly.value = VersionInfoModuly.neznamo;
    ServerConfig.nastavProTest(null);
  });

  group('1) chyby registrace (vzor ZK-8)', () {
    String t(int s, {bool kod = true, Object? data, bool pozvanky = true}) =>
        textChybyRegistrace(s, data, pozvanky: pozvanky, sKodem: kod, l10n: cs);

    test('403 s kódem ⇒ „kód pozvánky neplatí"_2026_10_29', () {
      expect(
        t(403, data: {'error': 'Neplatná, prošlá, použitá nebo zrušená pozvánka.'}),
        cs.vr1ChybaKodNeplatny,
      );
      expect(cs.vr1ChybaKodNeplatny, contains('správce serveru'));
    });

    test('403 / 404 bez kódu ⇒ „bez pozvánky to nejde"_2026_10_29', () {
      expect(t(403, kod: false), cs.vr1ChybaBezKodu);
      expect(t(404, kod: false, data: {'detail': 'Not found'}), cs.vr1ChybaBezKodu);
    });

    test('422 slabé heslo / 429 limit ⇒ česky, ⛔ syrový výpis_2026_10_29', () {
      expect(
        t(
          422,
          data: {
            'detail': [
              {
                'loc': ['body', 'password'],
                'type': 'value_error',
              },
            ],
          },
        ),
        cs.vr1ChybaSlabeHeslo,
      );
      expect(t(429, data: {'detail': 'Rate limit exceeded'}), cs.vr1ChybaLimit);
    });

    test('starší server bez pozvánek ⇒ jako dřív (404 = nedostupná)_2026_10_29',
        () {
      expect(t(404, pozvanky: false), cs.registerUnavailable);
      expect(
        t(403, pozvanky: false, data: {'error': 'Neplatný zvací kód.'}),
        'Neplatný zvací kód.',
      );
    });
  });

  group('2) registrace s kódem pozvánky', () {
    late _MockAuthApi api;

    setUp(() async {
      await GetIt.I.reset();
      api = _MockAuthApi();
      GetIt.I.registerSingleton<AuthApi>(api);
      LoginEmailPrefill.vyzvednout();
      ServerConfig.moduly.value = _sPozvankami;
    });

    tearDown(() async => GetIt.I.reset());

    Future<void> vyplnitAOdeslat(WidgetTester tester) async {
      final pole = find.byType(TextFormField);
      await tester.enterText(pole.at(0), 'manzelka@example.com');
      await tester.enterText(pole.at(1), 'dlouhe-heslo-123');
      await tester.enterText(pole.at(2), 'dlouhe-heslo-123');
      final tlacitko = find.widgetWithText(FilledButton, 'Vytvořit účet');
      await tester.ensureVisible(tlacitko);
      await tester.tap(tlacitko);
      await tester.pumpAndSettle();
    }

    testWidgets('kód z odkazu je předvyplněný a odejde na server_2026_10_29',
        (tester) async {
      when(
        () => api.register(
          email: any(named: 'email'),
          password: any(named: 'password'),
          inviteCode: any(named: 'inviteCode'),
        ),
      ).thenAnswer((_) async {});
      await tester.pumpWidget(_host(const RegisterPage(kodPozvanky: _kod)));

      expect(find.text('Kód pozvánky (od správce serveru)'), findsOneWidget);
      expect(find.text(_kod), findsOneWidget);
      await vyplnitAOdeslat(tester);

      verify(
        () => api.register(
          email: 'manzelka@example.com',
          password: 'dlouhe-heslo-123',
          inviteCode: _kod,
        ),
      ).called(1);
    });

    testWidgets('403 ⇒ srozumitelná věta o pozvánce_2026_10_29', (tester) async {
      when(
        () => api.register(
          email: any(named: 'email'),
          password: any(named: 'password'),
          inviteCode: any(named: 'inviteCode'),
        ),
      ).thenThrow(_chyba(403, {'error': 'Neplatná pozvánka.'}));
      await tester.pumpWidget(_host(const RegisterPage(kodPozvanky: _kod)));
      await vyplnitAOdeslat(tester);

      expect(find.text(cs.vr1ChybaKodNeplatny), findsOneWidget);
    });
  });

  group('3) odkaz glucobite://register', () {
    test('odkaz ⇒ cesta registrace s kódem a serverem_2026_10_29', () {
      final c = cestaZOdkazuPozvanky(
        Uri.parse(
          'glucobite://register?invite_code=$_kod&server=https://gb.example.cz',
        ),
      );
      final u = Uri.parse(c!);
      expect(u.path, '/register');
      expect(u.queryParameters['invite_code'], _kod);
      expect(u.queryParameters['server'], 'https://gb.example.cz');
    });

    test('jiné odkazy nechá routeru_2026_10_29', () {
      expect(
        cestaZOdkazuPozvanky(Uri.parse('glucobite://reset-password?token=x')),
        isNull,
      );
      expect(cestaZOdkazuPozvanky(Uri.parse('/dashboard')), isNull);
      expect(
        cestaZOdkazuPozvanky(Uri.parse('https://gb.example.cz/register')),
        isNull,
      );
      expect(
        cestaZOdkazuPozvanky(Uri.parse('glucobite://register')),
        '/register',
      );
    });

    testWidgets('za běhu: odkaz otevře registraci s předvyplněným kódem'
        '_2026_10_29', (tester) async {
      await GetIt.I.reset();
      GetIt.I.registerSingleton<AuthApi>(_MockAuthApi());
      final router = GoRouter(
        initialLocation: '/login',
        routes: [
          GoRoute(path: '/login', builder: (context, state) => const Text('login')),
          GoRoute(
            path: '/register',
            builder: (context, s) => RegisterPage(
              kodPozvanky: s.uri.queryParameters['invite_code'],
              serverZOdkazu: s.uri.queryParameters['server'],
            ),
          ),
        ],
      );
      final observer = PrichoziOdkazObserver(router.go);
      await tester.pumpWidget(
        MaterialApp.router(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      );
      final obslouzeno = await observer.didPushRouteInformation(
        RouteInformation(
          uri: Uri.parse('glucobite://register?invite_code=$_kod'),
        ),
      );
      await tester.pumpAndSettle();

      expect(obslouzeno, isTrue);
      expect(find.byType(RegisterPage), findsOneWidget);
      expect(find.text(_kod), findsOneWidget);
      expect(
        await observer.didPushRouteInformation(
          RouteInformation(uri: Uri.parse('/login')),
        ),
        isFalse,
      );
      await GetIt.I.reset();
    });
  });

  group('4) server z odkazu — ⛔ automatická změna', () {
    setUp(() async {
      await GetIt.I.reset();
      GetIt.I.registerSingleton<AuthApi>(_MockAuthApi());
      ServerConfig.nastavProTest('https://muj.example.cz');
    });

    tearDown(() async => GetIt.I.reset());

    testWidgets('jiný server ⇒ jen nabídka; přepne až po potvrzení_2026_10_29',
        (tester) async {
      final zmeny = <String>[];
      await tester.pumpWidget(
        _host(
          RegisterPage(
            kodPozvanky: _kod,
            serverZOdkazu: 'https://gb.example.cz/',
            jePrihlaseno: () async => false,
            zmenServerFn: (o) async {
              zmeny.add(o);
              return VysledekZmenyServeru(StavZmenyServeru.ok, origin: o);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('registrace-server-jiny')), findsOneWidget);
      expect(zmeny, isEmpty); // ⛔ samo od sebe nic

      // Zrušit ⇒ nic.
      await tester.tap(find.byKey(const ValueKey('registrace-prepnout-server')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Zrušit'));
      await tester.pumpAndSettle();
      expect(zmeny, isEmpty);

      // Potvrdit ⇒ přes tok „Tvůj server".
      await tester.tap(find.byKey(const ValueKey('registrace-prepnout-server')));
      await tester.pumpAndSettle();
      await tester
          .tap(find.byKey(const ValueKey('registrace-prepnout-potvrdit')));
      await tester.pumpAndSettle();
      expect(zmeny, ['https://gb.example.cz']);
    });

    testWidgets('přihlášená appka ⇒ ⛔ tlačítko přepnutí_2026_10_29',
        (tester) async {
      await tester.pumpWidget(
        _host(
          RegisterPage(
            serverZOdkazu: 'https://gb.example.cz',
            jePrihlaseno: () async => true,
            zmenServerFn: (o) async => throw StateError('nesmí se volat'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('registrace-prepnout-server')), findsNothing);
      expect(find.text(cs.vr1OdkazServerPrihlaseno), findsOneWidget);
    });

    test('neplatná adresa / stejný server_2026_10_29', () {
      expect(
        nabidkaServeru('javascript:alert(1)', 'https://muj.example.cz'),
        NabidkaServeruZOdkazu.neplatna,
      );
      expect(
        nabidkaServeru('https://MUJ.example.cz/', 'https://muj.example.cz'),
        NabidkaServeruZOdkazu.zadna,
      );
      expect(nabidkaServeru(null, null), NabidkaServeruZOdkazu.zadna);
    });
  });

  group('5) správce: vytvořit, ukázat jednou, zrušit', () {
    testWidgets('vytvoří pozvánku, kód se ukáže jen jednou_2026_10_29',
        (tester) async {
      final api = _FalesneApi();
      final sdileno = <String>[];
      await tester.pumpWidget(
        _host(
          PozvankyDomacnostiPage(
            api: api,
            sdilejText: (t, _) async => sdileno.add(t),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text(cs.vr1SeznamPrazdny), findsOneWidget);

      await tester.enterText(
        find.byKey(const ValueKey('pozvanka-poznamka')),
        'manželka',
      );
      await tester.tap(find.byKey(const ValueKey('pozvanka-vytvorit')));
      await tester.pumpAndSettle();

      expect(api.vytvoreno, ['manželka']);
      expect(find.text(_kod), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('pozvanka-sdilet')));
      await tester.pumpAndSettle();
      expect(sdileno.single, contains(_kod));

      await tester.tap(find.byKey(const ValueKey('pozvanka-zavrit')));
      await tester.pumpAndSettle();

      // ⭐ Podruhé už kód nikde (seznam kódy nemá).
      expect(find.text(_kod), findsNothing);
      expect(find.textContaining(_kod), findsNothing);
      expect(find.text('manželka'), findsOneWidget);
      expect(find.textContaining('Čeká na použití'), findsOneWidget);
    });

    testWidgets('zrušení jen po potvrzení_2026_10_29', (tester) async {
      final api = _FalesneApi()
        ..polozky.add(
          PolozkaPozvanky(
            id: 7,
            stav: StavPozvanky.aktivni,
            poznamka: 'babička',
            platiDo: DateTime.utc(2026, 11, 5),
          ),
        );
      await tester.pumpWidget(_host(PozvankyDomacnostiPage(api: api)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('pozvanka-zrusit-7')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ponechat'));
      await tester.pumpAndSettle();
      expect(api.zruseno, isEmpty);

      await tester.tap(find.byKey(const ValueKey('pozvanka-zrusit-7')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('pozvanka-zrusit-potvrdit')));
      await tester.pumpAndSettle();
      expect(api.zruseno, [7]);
      expect(find.textContaining('Zrušená'), findsOneWidget);
      expect(find.byKey(const ValueKey('pozvanka-zrusit-7')), findsNothing);
    });

    testWidgets('403 ⇒ „Pozvánky vytváří jen správce serveru"; 409 ⇒ strop'
        '_2026_10_29', (tester) async {
      final api = _FalesneApi()
        ..chybaSeznamu = _chyba(403, {'error': 'insufficient_permissions'})
        ..chybaVytvoreni = _chyba(409, {'error': 'Máš 20 aktivních…'});
      await tester.pumpWidget(_host(PozvankyDomacnostiPage(api: api)));
      await tester.pumpAndSettle();
      expect(find.text(cs.vr1ChybaNeniSpravce), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('pozvanka-vytvorit')));
      await tester.pumpAndSettle();
      expect(find.text(cs.vr1ChybaStrop), findsOneWidget);
      expect(find.textContaining('Máš'), findsNothing);
    });

    test('kód ⛔ v toString (log)_2026_10_29', () {
      const p = NovaPozvanka(id: 1, kod: _kod, odkaz: 'glucobite://x');
      expect(p.toString(), isNot(contains(_kod)));
    });
  });

  group('6) bez household_invites ⇒ UI skryté, ale řečeno proč (DK11)', () {
    testWidgets('server bez pozvánek ⇒ položka pryč + věta_2026_10_29',
        (tester) async {
      ServerConfig.moduly.value =
          const VersionInfoModuly(<String, bool>{'registration': true});
      await tester.pumpWidget(
        _host(const Scaffold(body: PozvankyDomacnostiPolozka(jeSpravce: true))),
      );
      expect(find.byKey(const ValueKey('pozvanky-polozka')), findsNothing);
      expect(find.text(cs.vr1ServerNeumi), findsOneWidget);
    });

    testWidgets('správce na serveru s pozvánkami ⇒ položka_2026_10_29',
        (tester) async {
      ServerConfig.moduly.value = _sPozvankami;
      await tester.pumpWidget(
        _host(const Scaffold(body: PozvankyDomacnostiPolozka(jeSpravce: true))),
      );
      expect(find.byKey(const ValueKey('pozvanky-polozka')), findsOneWidget);
      expect(find.text('Pozvat člena domácnosti'), findsOneWidget);
    });

    test('stavy sekce Domácnost_2026_10_29', () {
      expect(
        stavPozvanekUctu(moduly: _sPozvankami, jeSpravce: false),
        StavPozvanekUctu.nejsteSpravce,
      );
      // nevíme, kdo je správce ⇒ ukázat (403 přeloží stránka)
      expect(
        stavPozvanekUctu(moduly: _sPozvankami, jeSpravce: null),
        StavPozvanekUctu.dostupne,
      );
      expect(
        stavPozvanekUctu(moduly: VersionInfoModuly.neznamo, jeSpravce: true),
        StavPozvanekUctu.nezname,
      );
    });

    test('server jen s pozvánkami ⇒ odkaz „Vytvořit účet" na loginu'
        '_2026_10_29', () {
      expect(
        ukazatRegistraci(
          flagBuildu: true,
          registraceNaServeru: false,
          pozvankyNaServeru: true,
        ),
        isTrue,
      );
      expect(
        ukazatRegistraci(flagBuildu: true, registraceNaServeru: false),
        isFalse,
      );
      expect(
        ukazatRegistraci(
          flagBuildu: false,
          registraceNaServeru: true,
          pozvankyNaServeru: true,
        ),
        isFalse,
      );
    });
  });
}
