/// ════════════════════════════════════════════════════════════════════════
/// ⭐ RUN6 (3. 11. 2026) — R3-9 „Poslat ověřovací e-mail znovu" + N-7 jazyk
/// vět o prvním správci.
///
/// „Dnes spadne → po opravě projde":
///   • R3-9: appka neměla jak znovu poslat odkaz k ověření e-mailu
///     (`POST /api/v1/auth/resend-verification` nikdo nevolal) a nikde
///     neříkala, že e-mail není ověřený ⇒ účet bez doručeného e-mailu
///     zůstal neověřený navždy. 429 / 503 + `reason` / bez sítě neměly větu.
///   • N-7: přihlášení ani registrace neposílaly jazyk appky (`Accept-Language`)
///     ⇒ server odpovídal česky i anglické / slovenské appce; a appka poznala
///     větu o prvním správci jen česky („nemá správce") ⇒ en / sk věta by se
///     přebila vlastním „kód neplatný".
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/data/remote/account_api_client.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/presentation/pages/account/account_page.dart';
import 'package:mobile/presentation/pages/account/overeni_emailu.dart';
import 'package:mobile/presentation/pages/auth/register_page.dart';

const _baseUrl = 'https://server.example.test';

/// Věty serveru o prvním správci — PŘESNĚ jako `backend/services/
/// auth_service.py` `_ZPRAVY_PRVNI_SPRAVCE` (cs / en / sk).
const _vetyServeru = <String>[
  // cs
  'Tento server ještě nemá správce a instalační kód teď neplatí. Provozovatel '
      'serveru získá nový kód restartem backendu — vypíše se do logu serveru.',
  // en
  'This server has no administrator yet and the first account is reserved '
      'for the e-mail address set by the server operator. Register with that '
      'e-mail address, or ask the operator for an invitation.',
  'This server has no administrator yet. The first account can only be '
      'created by someone who enters, in the “Invite code” field, the one-time '
      'setup code that the server printed to its log at startup (line '
      'seed.first_admin_setup_token). If you do not run this server, ask the '
      'operator for an invitation.',
  'This server has no administrator yet and the setup code is not valid '
      'right now. The server operator gets a new code by restarting the '
      'backend — it is printed to the server log.',
  // sk
  'Tento server ešte nemá správcu a prvý účet je vyhradený pre e-mail, ktorý '
      'nastavil prevádzkovateľ servera. Zaregistrujte sa týmto e-mailom alebo '
      'požiadajte prevádzkovateľa o pozvánku.',
  'Tento server ešte nemá správcu. Prvý účet založí len ten, kto do poľa „Kód '
      'pozvánky“ zadá jednorazový inštalačný kód, ktorý server vypísal pri '
      'štarte do svojho logu (riadok seed.first_admin_setup_token). Ak server '
      'nespravujete, požiadajte prevádzkovateľa o pozvánku.',
  'Tento server ešte nemá správcu a inštalačný kód teraz neplatí. '
      'Prevádzkovateľ servera získa nový kód reštartom backendu — vypíše sa do '
      'logu servera.',
];

DioException _chyba(int? status, [Object? data]) {
  final req = RequestOptions(path: ApiConstants.resendVerificationPath);
  return DioException(
    requestOptions: req,
    type: status == null
        ? DioExceptionType.connectionError
        : DioExceptionType.badResponse,
    response: status == null
        ? null
        : Response<dynamic>(
            requestOptions: req,
            statusCode: status,
            data: data,
          ),
  );
}

/// Zaznamená požadavky a vrátí připravenou odpověď.
class _Server implements HttpClientAdapter {
  _Server(this.status, this.telo);

  final int status;
  final Object telo;
  final List<RequestOptions> pozadavky = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    pozadavky.add(options);
    return ResponseBody.fromString(
      jsonEncode(telo),
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>[Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Dio _dio(_Server server) {
  final dio = Dio(BaseOptions(baseUrl: _baseUrl));
  dio.httpClientAdapter = server;
  return dio;
}

String? _jazykHlavicky(RequestOptions o) {
  for (final e in o.headers.entries) {
    if (e.key.toLowerCase() == 'accept-language') return e.value?.toString();
  }
  return null;
}

Widget _host(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: home),
    );

Widget _ucetApp({Key? key}) => MaterialApp(
      key: key,
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: const AccountPage(),
    );

class _MockProfil extends Mock implements ProfileRepository {}

class _FalesnyUcet extends AccountApiClient {
  _FalesnyUcet(this.me) : super(dio: Dio());

  final Map<String, dynamic> me;
  int odeslano = 0;

  @override
  Future<Map<String, dynamic>> getMe() async => me;

  @override
  Future<Map<String, dynamic>> resendVerification() async {
    odeslano++;
    return <String, dynamic>{'status': 'scheduled'};
  }
}

void main() {
  final l10n = AppLocalizationsCs();

  // ─── R3-9: vyhodnocení odpovědi a chyb ───────────────────────────────
  group('R3-9 vyhodnocení', () {
    test('r3_9_odpoved_200_scheduled_a_already_verified_2026_11_03', () {
      expect(
        vyhodnotOdpovedOvereni(<String, dynamic>{'status': 'scheduled'}).stav,
        StavOdeslaniOvereni.odeslano,
      );
      expect(
        vyhodnotOdpovedOvereni(<String, dynamic>{'status': 'already_verified'})
            .stav,
        StavOdeslaniOvereni.uzOvereno,
      );
    });

    test('r3_9_neznama_odpoved_netvrdi_odeslano_dk11_2026_11_03', () {
      expect(
        vyhodnotOdpovedOvereni(<String, dynamic>{}).stav,
        StavOdeslaniOvereni.nevime,
      );
      expect(
        vyhodnotOdpovedOvereni(<String, dynamic>{'status': 'neco'}).stav,
        StavOdeslaniOvereni.nevime,
      );
    });

    test('r3_9_chyby_429_503_reason_401_404_500_sit_2026_11_03', () {
      expect(vyhodnotChybuOvereni(_chyba(429)).stav, StavOdeslaniOvereni.limit);
      expect(
        vyhodnotChybuOvereni(
          _chyba(503, <String, dynamic>{
            'error': 'email_verification_unavailable',
            'reason': 'smtp_not_configured',
            'message': 'Tento server teď neumí posílat e-maily',
          }),
        ).stav,
        StavOdeslaniOvereni.bezPosty,
      );
      expect(
        vyhodnotChybuOvereni(
          _chyba(503, <String, dynamic>{
            'error': 'email_verification_unavailable',
            'reason': 'public_base_url_not_configured',
          }),
        ).stav,
        StavOdeslaniOvereni.bezAdresy,
      );
      expect(
        vyhodnotChybuOvereni(_chyba(503, 'Service Unavailable')).stav,
        StavOdeslaniOvereni.nelzePoslat,
      );
      expect(
        vyhodnotChybuOvereni(_chyba(401)).stav,
        StavOdeslaniOvereni.neprihlasen,
      );
      expect(
        vyhodnotChybuOvereni(_chyba(404)).stav,
        StavOdeslaniOvereni.serverNeumi,
      );
      final c500 = vyhodnotChybuOvereni(_chyba(500));
      expect(c500.stav, StavOdeslaniOvereni.chybaKod);
      expect(c500.kod, 500);
      expect(
        vyhodnotChybuOvereni(_chyba(null)).stav,
        StavOdeslaniOvereni.bezSpojeni,
      );
      expect(
        vyhodnotChybuOvereni(StateError('x')).stav,
        StavOdeslaniOvereni.nevime,
      );
    });

    test('r3_9_kazdy_stav_ma_vlastni_vetu_2026_11_03', () {
      final texty = <String>{
        for (final s in StavOdeslaniOvereni.values)
          textOdeslaniOvereni(VysledekOdeslaniOvereni(s, kod: 500), l10n),
      };
      expect(texty.length, StavOdeslaniOvereni.values.length);
      expect(texty.every((t) => t.trim().isNotEmpty), isTrue);
      expect(
        textOdeslaniOvereni(
          const VysledekOdeslaniOvereni(StavOdeslaniOvereni.chybaKod, kod: 502),
          l10n,
        ),
        contains('502'),
      );
    });
  });

  // ─── R3-9: API klient ────────────────────────────────────────────────
  test('r3_9_klient_posle_post_na_resend_verification_2026_11_03', () async {
    final server = _Server(200, <String, dynamic>{
      'status': 'scheduled',
      'message': 'Odkaz k ověření jsme poslali',
    });
    final data =
        await AccountApiClient(dio: _dio(server)).resendVerification();
    expect(server.pozadavky, hasLength(1));
    expect(server.pozadavky.single.method, 'POST');
    expect(server.pozadavky.single.path, '/api/v1/auth/resend-verification');
    expect(data['status'], 'scheduled');
  });

  // ─── R3-9: položka v Účtu ────────────────────────────────────────────
  group('R3-9 tlačítko', () {
    testWidgets('r3_9_uspech_ukaze_odeslano_2026_11_03', (tester) async {
      final polozka = OvereniEmailuPolozka(
        odeslat: () async => <String, dynamic>{'status': 'scheduled'},
      );
      await tester.pumpWidget(_host(polozka));
      expect(find.text(l10n.r39EmailNeovereny), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('r39-poslat-znovu')));
      await tester.pump();
      expect(find.text(l10n.r39Odeslano), findsOneWidget);
    });

    testWidgets('r3_9_503_bez_smtp_rekne_proc_2026_11_03', (tester) async {
      final polozka = OvereniEmailuPolozka(
        odeslat: () async => throw _chyba(503, <String, dynamic>{
          'error': 'email_verification_unavailable',
          'reason': 'smtp_not_configured',
        }),
      );
      await tester.pumpWidget(_host(polozka));
      await tester.tap(find.byKey(const ValueKey('r39-poslat-znovu')));
      await tester.pump();
      expect(find.text(l10n.r39BezPosty), findsOneWidget);
    });

    testWidgets('r3_9_limit_a_sit_maji_vetu_2026_11_03', (tester) async {
      var dalsi = _chyba(429);
      final polozka = OvereniEmailuPolozka(
        odeslat: () async => throw dalsi,
      );
      await tester.pumpWidget(_host(polozka));
      await tester.tap(find.byKey(const ValueKey('r39-poslat-znovu')));
      await tester.pump();
      expect(find.text(l10n.r39Limit), findsOneWidget);
      dalsi = _chyba(null);
      await tester.tap(find.byKey(const ValueKey('r39-poslat-znovu')));
      await tester.pump();
      expect(find.text(l10n.r39BezSpojeni), findsOneWidget);
      expect(find.text(l10n.r39Limit), findsNothing);
    });

    testWidgets('r3_9_uz_overeny_zavola_po_overeni_2026_11_03',
        (tester) async {
      var zavolano = 0;
      final polozka = OvereniEmailuPolozka(
        odeslat: () async => <String, dynamic>{'status': 'already_verified'},
        poOvereni: () => zavolano++,
      );
      await tester.pumpWidget(_host(polozka));
      await tester.tap(find.byKey(const ValueKey('r39-poslat-znovu')));
      await tester.pump();
      expect(zavolano, 1);
      expect(find.text(l10n.r39UzOvereno), findsOneWidget);
    });
  });

  group('R3-9 stránka Účet', () {
    late _MockProfil profil;

    setUp(() {
      profil = _MockProfil();
      when(() => profil.getProfile()).thenAnswer((_) async => null);
      GetIt.I.registerSingleton<ProfileRepository>(profil);
    });

    tearDown(() async => GetIt.I.reset());

    testWidgets('r3_9_neovereny_email_ukaze_tlacitko_2026_11_03',
        (tester) async {
      final ucet = _FalesnyUcet(<String, dynamic>{
        'email': 'a@example.com',
        'is_admin': false,
        'email_verified': false,
      });
      GetIt.I.registerSingleton<AccountApiClient>(ucet);
      await tester.pumpWidget(_ucetApp());
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const ValueKey('r39-poslat-znovu')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('r39-poslat-znovu')));
      await tester.pump();
      expect(ucet.odeslano, 1);
      expect(find.text(l10n.r39Odeslano), findsOneWidget);
    });

    testWidgets('r3_9_overeny_nebo_neznamy_email_bez_tlacitka_2026_11_03',
        (tester) async {
      for (final me in <Map<String, dynamic>>[
        <String, dynamic>{'email': 'a@example.com', 'email_verified': true},
        // starší server pole neposílá ⇒ nevíme ⇒ ⛔ nestrašit
        <String, dynamic>{'email': 'a@example.com'},
      ]) {
        if (GetIt.I.isRegistered<AccountApiClient>()) {
          GetIt.I.unregister<AccountApiClient>();
        }
        GetIt.I.registerSingleton<AccountApiClient>(_FalesnyUcet(me));
        await tester.pumpWidget(_ucetApp(key: UniqueKey()));
        await tester.pump();
        await tester.pump();
        expect(find.text('a@example.com'), findsOneWidget);
        expect(find.byKey(const ValueKey('r39-poslat-znovu')), findsNothing);
      }
    });
  });

  // ─── N-7: rozpoznání vět o prvním správci ────────────────────────────
  test('n7_vety_prvniho_spravce_cs_en_sk_rozpoznane_2026_11_03', () {
    for (final v in _vetyServeru) {
      expect(jeVetaPrvnihoSpravce(v), isTrue, reason: v);
    }
    expect(jeVetaPrvnihoSpravce('Invalid invite code.'), isFalse);
    expect(jeVetaPrvnihoSpravce('Neplatná pozvánka.'), isFalse);
  });

  test('n7_403_s_anglickou_vetou_ma_prednost_pred_vlastni_2026_11_03', () {
    for (final v in _vetyServeru) {
      expect(
        textChybyRegistrace(
          403,
          <String, dynamic>{'error': v, 'status_code': 403},
          pozvanky: true,
          sKodem: true,
          l10n: l10n,
        ),
        v,
      );
    }
  });

  // ─── N-7: jazyk appky v požadavcích ──────────────────────────────────
  group('N-7 Accept-Language', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('n7_registrace_posle_jazyk_appky_2026_11_03', () async {
      final server = _Server(202, <String, dynamic>{'status': 'ok'});
      final api = AuthApi(dio: _dio(server), jazykAplikace: () => 'sk');
      await api.register(email: 'a@example.com', password: 'dlouhe-heslo-1');
      final o = server.pozadavky.single;
      expect(o.path, ApiConstants.registerPath);
      expect(_jazykHlavicky(o), 'sk');
      // ⛔ pole `locale` v těle (nastavilo by jazyk profilu)
      expect((o.data as Map).containsKey('locale'), isFalse);
    });

    test('n7_prihlaseni_posle_jazyk_appky_2026_11_03', () async {
      final server = _Server(200, <String, dynamic>{
        'access_token': 'tok',
        'token_type': 'bearer',
      });
      final api = AuthApi(dio: _dio(server), jazykAplikace: () => 'en');
      await api.login(email: 'a@example.com', password: 'heslo');
      expect(_jazykHlavicky(server.pozadavky.single), 'en');
    });

    test('n7_bez_jazyka_nebo_divny_jazyk_bez_hlavicky_2026_11_03', () async {
      for (final jazyk in <String? Function()?>[
        null,
        () => null,
        () => '',
        () => 'cs\r\nX-Evil: 1',
        () => throw StateError('x'),
      ]) {
        final server = _Server(202, <String, dynamic>{});
        final api = AuthApi(dio: _dio(server), jazykAplikace: jazyk);
        await api.register(email: 'a@example.com', password: 'dlouhe-heslo-1');
        expect(_jazykHlavicky(server.pozadavky.single), isNull);
      }
    });
  });
}
