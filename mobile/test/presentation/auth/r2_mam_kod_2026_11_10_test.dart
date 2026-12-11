/// ════════════════════════════════════════════════════════════════════════
/// 🔑 R2 „Zapomenuté heslo → Mám kód" (RUN9b, 10. 11. 2026)
///
/// Majitel 10. 11. 2026 doslova: *„R2 - ano"*.
///
/// PROČ: e-mail obnovy („Forgot password -> I have a code") i stránka
/// `nginx/public/reset-password.html` („Zapomenuté heslo → Mám kód…") slibují
/// ruční zadání kódu — v appce ale nebylo. Kód od správce serveru
/// (`deploy/glucobite.py reset-heslo <email>`, P1) šel použít jen klepnutím na
/// odkaz, a ten některé chatovací aplikace neumí otevřít (VR-5).
///
/// CO SE HLÍDÁ
///   A. `vytahniKodObnovy` — vložený kód ořízne (mezery, odřádkování),
///      z celého odkazu vezme jen `token`.
///   B. Obrazovka bez tokenu ukáže pole pro kód; s tokenem z odkazu ne.
///   C. Odeslání pošle **ručně zadaný** kód na existující
///      `POST /auth/reset-password` (stejná cesta jako odkaz).
///   D. 400 „expired" ⇒ lidská věta o vypršení (ne anglická hláška serveru).
///   E. Dialog „Zapomenuté heslo" na přihlášení má tlačítko „Mám kód".
///
///     cd mobile && flutter test test/presentation/auth/r2_mam_kod_2026_11_10_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/presentation/pages/auth/reset_password_page.dart';

class _MockApiClient extends Mock implements ApiClient {}

const _kod =
    'AbC-def_123ghiJKLmnoPQRstuVWXyz0123456789-_abcdefghijklmnopqrstuvwxyzABCDEFGHIJ';

void main() {
  final l10n = AppLocalizationsCs();

  group('A. vytahniKodObnovy', () {
    test('prázdno ⇒ null', () {
      expect(vytahniKodObnovy(null), isNull);
      expect(vytahniKodObnovy('   \n '), isNull);
    });
    test('ořízne mezery a zalomení (vloženo z e-mailu)', () {
      expect(vytahniKodObnovy('  ${_kod.substring(0, 40)}\n${_kod.substring(40)}  '), _kod);
    });
    test('z celého odkazu vezme jen token', () {
      expect(vytahniKodObnovy('glucobite://reset-password?token=$_kod'), _kod);
      expect(
        vytahniKodObnovy('https://server.example/reset-password?token=$_kod&x=1'),
        _kod,
      );
      expect(vytahniKodObnovy('?token=$_kod'), _kod);
    });
  });

  group('B–D. obrazovka obnovy hesla', () {
    late List<RequestOptions> odeslane;

    Future<void> pump(
      WidgetTester t, {
      String? token,
      int status = 200,
      Object? data,
    }) async {
      odeslane = [];
      final dio = Dio()
        ..interceptors.add(
          InterceptorsWrapper(
            onRequest: (o, h) {
              odeslane.add(o);
              final r = Response<Object?>(
                requestOptions: o,
                statusCode: status,
                data: data,
              );
              if (status >= 400) {
                return h.reject(
                  DioException.badResponse(
                    statusCode: status,
                    requestOptions: o,
                    response: r,
                  ),
                  true,
                );
              }
              return h.resolve(r);
            },
          ),
        );
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(dio);
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<ApiClient>(api);
      await t.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: ResetPasswordPage(token: token),
        ),
      );
      await t.pumpAndSettle();
    }

    tearDown(() => GetIt.instance.reset());

    Future<void> vyplnHeslo(WidgetTester t) async {
      final pole = find.byType(TextFormField);
      await t.enterText(pole.at(pole.evaluate().length - 2), 'NoveHeslo-2026');
      await t.enterText(pole.last, 'NoveHeslo-2026');
    }

    testWidgets('bez tokenu ⇒ pole pro kód je vidět', (t) async {
      await pump(t);
      expect(find.byKey(const Key('reset_kod_pole')), findsOneWidget);
      expect(find.text(l10n.resetPasswordCodeLabel), findsOneWidget);
    });

    testWidgets('s tokenem z odkazu ⇒ pole pro kód není', (t) async {
      await pump(t, token: _kod);
      expect(find.byKey(const Key('reset_kod_pole')), findsNothing);
    });

    testWidgets('ručně vložený odkaz ⇒ POST s čistým kódem', (t) async {
      await pump(t, data: {'message': 'ok'});
      await t.enterText(
        find.byKey(const Key('reset_kod_pole')),
        ' glucobite://reset-password?token=$_kod\n',
      );
      await vyplnHeslo(t);
      await t.tap(find.text(l10n.resetPasswordSubmit));
      await t.pumpAndSettle();
      expect(odeslane, hasLength(1));
      expect(odeslane.single.path, contains('reset-password'));
      expect((odeslane.single.data as Map)['token'], _kod);
      expect(find.text(l10n.resetPasswordSuccess), findsOneWidget);
    });

    testWidgets('bez kódu ⇒ nic se neodešle', (t) async {
      await pump(t);
      await vyplnHeslo(t);
      await t.tap(find.text(l10n.resetPasswordSubmit));
      await t.pumpAndSettle();
      expect(odeslane, isEmpty);
    });

    testWidgets('prošlý kód ⇒ lidská věta, ne anglická hláška', (t) async {
      await pump(t, status: 400, data: {'detail': 'Reset token has expired.'});
      await t.enterText(find.byKey(const Key('reset_kod_pole')), _kod);
      await vyplnHeslo(t);
      await t.tap(find.text(l10n.resetPasswordSubmit));
      await t.pumpAndSettle();
      expect(find.text(l10n.resetPasswordCodeExpired), findsOneWidget);
      expect(find.textContaining('has expired'), findsNothing);
    });

    testWidgets('neplatný kód ⇒ lidská věta', (t) async {
      await pump(
        t,
        status: 400,
        data: {'detail': 'Invalid or expired reset token.'},
      );
      await t.enterText(find.byKey(const Key('reset_kod_pole')), _kod);
      await vyplnHeslo(t);
      await t.tap(find.text(l10n.resetPasswordSubmit));
      await t.pumpAndSettle();
      expect(find.text(l10n.resetPasswordCodeInvalid), findsOneWidget);
    });
  });

  test('E. dialog „Zapomenuté heslo" má tlačítko „Mám kód" → /reset-password', () {
    final src =
        File('lib/presentation/pages/auth/login_page.dart').readAsStringSync();
    expect(src, contains('l10n.forgotPasswordHaveCode'));
    expect(src, contains("context.push('/reset-password')"));
    expect(l10n.forgotPasswordHaveCode, 'Mám kód');
  });
}
