// Zkouška Tailscale + Raspberry Pi (24. 11. 2026) — nálezy majitele:
//
// TP-7: s vypnutým Tailscale (server neodpovídá) přihlášení psalo
//       „Přihlášení se nezdařilo. Zkontrolujte údaje." ⇒ člověk hledal chybu
//       v hesle. Teď věta o nedostupném serveru (přihlášení i registrace).
// TP-4: majitel nevěděl, že adresu serveru musí potvrdit „Ověřit a uložit",
//       a o pravidle hesla se dozvěděl až z odmítnutí ⇒ nápovědy DOPŘEDU.
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/l10n/app_localizations.dart';

DioException _chyba(DioExceptionType typ, {Response<dynamic>? odpoved, Object? error}) =>
    DioException(
      requestOptions: RequestOptions(path: '/api/v1/auth/login'),
      type: typ,
      response: odpoved,
      error: error,
    );

void main() {
  group('TP-7 serverNeodpovedel', () {
    test('bez odpovědi serveru (síť / časový limit) ⇒ true', () {
      for (final typ in [
        DioExceptionType.connectionError,
        DioExceptionType.connectionTimeout,
        DioExceptionType.receiveTimeout,
        DioExceptionType.sendTimeout,
      ]) {
        expect(serverNeodpovedel(_chyba(typ)), isTrue, reason: '$typ');
      }
      expect(
        serverNeodpovedel(
          _chyba(
            DioExceptionType.unknown,
            error: const SocketException('Connection refused'),
          ),
        ),
        isTrue,
      );
    });

    test('server odpověděl (401 / 422 / 500) ⇒ false, rozhoduje obsah', () {
      for (final kod in [401, 422, 500]) {
        final odpoved = Response<dynamic>(
          requestOptions: RequestOptions(path: '/api/v1/auth/login'),
          statusCode: kod,
        );
        expect(
          serverNeodpovedel(
            _chyba(DioExceptionType.badResponse, odpoved: odpoved),
          ),
          isFalse,
          reason: '$kod',
        );
      }
      expect(serverNeodpovedel(_chyba(DioExceptionType.cancel)), isFalse);
      expect(serverNeodpovedel(_chyba(DioExceptionType.badCertificate)), isFalse);
    });
  });

  test('TP-7: přihlášení i registrace větu o nedostupném serveru používají', () {
    final login =
        File('lib/presentation/pages/auth/login_page.dart').readAsStringSync();
    final reg =
        File('lib/presentation/pages/auth/register_page.dart').readAsStringSync();
    for (final zdroj in [login, reg]) {
      expect(zdroj, contains('serverNeodpovedel(e)'));
      expect(zdroj, contains('l10n.loginServerNedostupny'));
    }
  });

  test('TP-4: nápověda u pole Server a u hesla v registraci', () {
    final pole =
        File('lib/presentation/pages/auth/server_pole.dart').readAsStringSync();
    final reg =
        File('lib/presentation/pages/auth/register_page.dart').readAsStringSync();
    expect(pole, contains('helperText: l10n.vsServerNapoveda'));
    expect(reg, contains('helperText: l10n.registerPasswordHelper'));
  });

  test('texty: ⛔ „zkontrolujte údaje", ✅ VPN / Tailscale, tlačítko doslova', () async {
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    final sk = await AppLocalizations.delegate.load(const Locale('sk'));
    for (final t in [cs, en, sk]) {
      expect(t.loginServerNedostupny, contains('Tailscale'));
      expect(t.loginServerNedostupny.toLowerCase(), isNot(contains('údaje')));
      expect(t.vsServerNapoveda, contains(t.vsServerUlozit));
      expect(t.registerPasswordHelper, contains('8'));
    }
  });
}
