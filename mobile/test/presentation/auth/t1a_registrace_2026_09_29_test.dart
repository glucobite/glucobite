/// ════════════════════════════════════════════════════════════════════════
/// T1-14 + T1-15 (29. 9. 2026) — registrace: česká hláška místo syrové chyby
/// validace, příliš dlouhý zvací kód se neposílá, a po úspěchu se na
/// přihlášení předvyplní e-mail.
///
/// PROČ: tester dostal červenou hlášku *„string too long … invite code … at
/// most 64 characters"* (i s ozvěnou vloženého textu) — `register_page.dart`
/// ukazoval `detail.toString()`. Po registraci pak musel e-mail psát znovu.
///
/// CO SE HLÍDÁ
///   1. 422 kvůli zvacímu kódu ⇒ česká věta, ⛔ žádné `string_too_long` ani
///      vložený text (dnes: syrový seznam).
///   2. 403 „neplatný kód" ⇒ věta ze serveru (dnes: obecné „nepodařilo se").
///   3. Kód delší než 64 znaků ⇒ lokální hláška a ⛔ žádný request.
///   4. Mezery / uvozovky kolem kódu se ořežou, než se kód pošle.
///   5. Úspěch ⇒ e-mail čeká na přihlašovací stránce ([LoginEmailPrefill]).
///   6. Přihlašovací stránka e-mail převezme — při vzniku i když už je
///      otevřená pod registrací (návrat `go('/login')` ji znovu použije).
///
/// MUTACE: `message = detail['detail'].toString()` zpátky ⇒ test 1;
/// validator pole kódu pryč ⇒ test 3; `LoginEmailPrefill.nastav` pryč ⇒ 5.
///
///     cd mobile && flutter test test/presentation/auth/t1a_registrace_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/pages/auth/register_page.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockAuthApi extends Mock implements AuthApi {}

class _MockAuthRepository extends Mock implements AuthRepository {}

const _tooLongCs = 'Zvací kód má obvykle 16 znaků — vložte jen samotný kód.';

DioException _chyba(int status, Object data) {
  final req = RequestOptions(path: '/api/v1/auth/register');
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

void main() {
  late _MockAuthApi api;

  setUp(() async {
    await GetIt.I.reset();
    api = _MockAuthApi();
    GetIt.I.registerSingleton<AuthApi>(api);
    // Schránka je statická ⇒ mezi testy vyprázdnit.
    LoginEmailPrefill.vyzvednout();
  });

  tearDown(() async => GetIt.I.reset());

  void registerOdpovi(Future<void> Function() odpoved) {
    when(
      () => api.register(
        email: any(named: 'email'),
        password: any(named: 'password'),
        inviteCode: any(named: 'inviteCode'),
      ),
    ).thenAnswer((_) => odpoved());
  }

  Future<void> vyplnitAOdeslat(WidgetTester tester, {String kod = ''}) async {
    final pole = find.byType(TextFormField);
    await tester.enterText(pole.at(0), 'novy@example.com');
    await tester.enterText(pole.at(1), 'dlouhe-heslo-123');
    await tester.enterText(pole.at(2), 'dlouhe-heslo-123');
    await tester.enterText(pole.at(3), kod);
    final tlacitko = find.widgetWithText(FilledButton, 'Vytvořit účet');
    await tester.ensureVisible(tlacitko);
    await tester.tap(tlacitko);
    await tester.pumpAndSettle();
  }

  testWidgets('1) 422 kvůli zvacímu kódu ⇒ česky, bez syrového seznamu',
      (tester) async {
    const vlozeno = 'Ahoj, posílám kód do studie AbCdEfGh12345678';
    registerOdpovi(
      () async => throw _chyba(422, <String, dynamic>{
        'error': 'VALIDATION_ERROR',
        'detail': [
          {
            'type': 'string_too_long',
            'loc': ['body', 'invite_code'],
            'msg': 'String should have at most 64 characters',
            'input': vlozeno,
          },
        ],
        'message': 'Pole invite_code: zadaný text („$vlozeno") je delší '
            'než povolené maximum 64 znaků.',
        'field': 'invite_code',
      }),
    );
    await tester.pumpWidget(_host(const RegisterPage()));
    await vyplnitAOdeslat(tester, kod: 'AbCdEfGh12345678');

    expect(find.text(_tooLongCs), findsOneWidget);
    expect(find.textContaining('string_too_long'), findsNothing);
    expect(find.textContaining('at most 64'), findsNothing);
    expect(find.textContaining('Ahoj, posílám'), findsNothing);
  });

  testWidgets('2) 403 neplatný kód ⇒ věta ze serveru', (tester) async {
    registerOdpovi(
      () async => throw _chyba(403, <String, dynamic>{
        'error': 'Neplatný nebo použitý zvací kód.',
        'status_code': 403,
      }),
    );
    await tester.pumpWidget(_host(const RegisterPage()));
    await vyplnitAOdeslat(tester, kod: 'AbCdEfGh12345678');

    expect(find.text('Neplatný nebo použitý zvací kód.'), findsOneWidget);
  });

  testWidgets('3) kód delší než 64 znaků ⇒ lokální hláška, ⛔ žádný request',
      (tester) async {
    registerOdpovi(() async {});
    await tester.pumpWidget(_host(const RegisterPage()));
    await vyplnitAOdeslat(tester, kod: 'x' * 80);

    expect(find.text(_tooLongCs), findsOneWidget);
    verifyNever(
      () => api.register(
        email: any(named: 'email'),
        password: any(named: 'password'),
        inviteCode: any(named: 'inviteCode'),
      ),
    );
  });

  test('4) vycistitZvaciKod ořeže mezery, konce řádků a uvozovky', () {
    expect(vycistitZvaciKod('  „AbCd-123_xyz"  '), 'AbCd-123_xyz');
    expect(vycistitZvaciKod('"AbCd-123_xyz"\n'), 'AbCd-123_xyz');
    expect(vycistitZvaciKod("'AbCd 123'"), 'AbCd123');
    expect(vycistitZvaciKod(''), '');
    expect(vycistitZvaciKod('AbCdEfGh12345678'), 'AbCdEfGh12345678');
  });

  testWidgets('4b) posílá se vyčištěný kód + 5) e-mail čeká na přihlášení',
      (tester) async {
    registerOdpovi(() async {});
    await tester.pumpWidget(_host(const RegisterPage()));
    await vyplnitAOdeslat(tester, kod: ' „AbCdEfGh12345678" ');

    verify(
      () => api.register(
        email: 'novy@example.com',
        password: 'dlouhe-heslo-123',
        inviteCode: 'AbCdEfGh12345678',
      ),
    ).called(1);
    expect(LoginEmailPrefill.vyzvednout(), 'novy@example.com');
  });

  group('6) přihlašovací stránka převezme e-mail', () {
    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final auth = _MockAuthRepository();
      when(() => auth.tryAutoLogin()).thenAnswer((_) async => false);
      when(() => auth.isAuthenticated).thenAnswer((_) async => false);
      GetIt.I.registerSingleton<AuthRepository>(auth);
      GetIt.I.registerSingleton<UserSettingsService>(
        createMockUserSettingsService(),
      );
    });

    Future<void> usadit(WidgetTester tester) async {
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
    }

    testWidgets('nově otevřená stránka', (tester) async {
      LoginEmailPrefill.nastav('  novy@example.com ');
      await tester.pumpWidget(_host(const LoginPage()));
      await usadit(tester);

      expect(find.text('novy@example.com'), findsOneWidget);
      // Jednorázové: schránka je prázdná.
      expect(LoginEmailPrefill.vyzvednout(), isNull);
    });

    testWidgets('už otevřená stránka (návrat z registrace)', (tester) async {
      await tester.pumpWidget(_host(const LoginPage()));
      await usadit(tester);
      expect(find.text('novy@example.com'), findsNothing);

      LoginEmailPrefill.nastav('novy@example.com');
      await tester.pump();

      expect(find.text('novy@example.com'), findsOneWidget);
    });

    testWidgets('bez registrace se nic nepředvyplní', (tester) async {
      await tester.pumpWidget(_host(const LoginPage()));
      await usadit(tester);
      final pole = tester.widget<TextFormField>(find.byType(TextFormField).first);
      expect(pole.controller?.text ?? '', isEmpty);
    });
  });
}
