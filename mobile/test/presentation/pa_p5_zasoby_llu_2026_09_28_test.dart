// ════════════════════════════════════════════════════════════════════════
// PA-P5 (2026-09-28) — zásoby s klíčem idempotence (V4-9) a formulář LLU
// (V4-15).
//
//   * V4-9: `SuppliesApiClient` / `SuppliesRepository` umí `Idempotency-Key`
//     (server HR07, V4-G). Výměna náplně pera a stránka Zásob posílají klíč
//     a „Zkusit znovu" posílá TENTÝŽ klíč.
//     ⭐ Modelová situace: ťukneš „−1" u Fiaspu, server odečte, odpověď se
//     ztratí ⇒ „nepovedlo se". Dnes ťukneš znovu ⇒ odečte se 2×. Po opravě
//     „Zkusit znovu" ⇒ server pozná stejný klíč ⇒ odečteno jednou.
//   * V4-15: formulář LLU hlídá e-mail a `_isLoading` vrací ve `finally`.
//
// „Dnes" = stav před PA-P5.
//
//     cd mobile && flutter test test/presentation/pa_p5_zasoby_llu_2026_09_28_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/remote/supplies_api_client.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_libre_page.dart';
import 'package:mobile/presentation/pages/supplies/supplies_page.dart';

class _MockDio extends Mock implements Dio {}

class _MockRepo extends Mock implements SuppliesRepository {}

/// Zdroják bez řádkových komentářů (test nechytá zmínku v komentáři).
String _bezKomentaru(String cesta) => File(cesta)
    .readAsLinesSync()
    .where((r) => !r.trimLeft().startsWith('//'))
    .join('\n');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() {
    registerFallbackValue(Options());
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V4-9 — klient zásob posílá Idempotency-Key', () {
    late _MockDio dio;
    late List<({String cesta, Object? data, Options? options})> posty;

    setUp(() {
      dio = _MockDio();
      posty = [];
      when(
        () => dio.post<dynamic>(
          any(),
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      ).thenAnswer((inv) async {
        final cesta = inv.positionalArguments.first as String;
        posty.add(
          (
            cesta: cesta,
            data: inv.namedArguments[#data],
            options: inv.namedArguments[#options] as Options?,
          ),
        );
        return Response<dynamic>(
          requestOptions: RequestOptions(path: cesta),
          statusCode: 200,
          data: <String, dynamic>{'id': 7, 'quantity': 2},
        );
      });
    });

    test('⭐ consume s klíčem ⇒ hlavička (dnes parametr neexistuje)', () async {
      final repo = SuppliesRepository(apiClient: SuppliesApiClient(dio: dio));

      final r = await repo.consume(7, idempotencyKey: 'supply-consume:abc');

      expect(r['quantity'], 2);
      expect(posty.single.cesta, '/api/v1/supplies/7/consume');
      expect(
        posty.single.options?.headers?['Idempotency-Key'],
        'supply-consume:abc',
      );
    });

    test('⭐ restock s klíčem ⇒ hlavička + množství', () async {
      final repo = SuppliesRepository(apiClient: SuppliesApiClient(dio: dio));

      await repo.restock(7, amount: 3, idempotencyKey: 'supply-restock:x');

      expect(posty.single.cesta, '/api/v1/supplies/7/restock');
      expect(posty.single.data, <String, dynamic>{'amount': 3.0});
      expect(
        posty.single.options?.headers?['Idempotency-Key'],
        'supply-restock:x',
      );
    });

    test('bez klíče ⇒ žádná hlavička (chování jako dřív)', () async {
      final repo = SuppliesRepository(apiClient: SuppliesApiClient(dio: dio));

      await repo.consume(7);

      expect(posty.single.options, isNull);
    });

    test('klíč: jiný pro každou operaci, ≤ 100 znaků (strop serveru)', () {
      final a = novyKlicZasob('consume');
      final b = novyKlicZasob('consume');
      expect(a, isNot(b));
      expect(a, startsWith('supply-consume:'));
      expect(a.length, lessThanOrEqualTo(100));
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V4-9 — stránka Zásob: „Zkusit znovu" = stejný klíč', () {
    late _MockRepo repo;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      repo = _MockRepo();
      final getIt = GetIt.instance;
      if (getIt.isRegistered<SuppliesRepository>()) {
        getIt.unregister<SuppliesRepository>();
      }
      getIt.registerSingleton<SuppliesRepository>(repo);
      when(() => repo.list()).thenAnswer(
        (_) async => <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 1,
            'kind': 'insulin',
            'label': 'Fiasp',
            'quantity': 2,
            'is_low': false,
          },
        ],
      );
    });

    tearDown(() {
      final getIt = GetIt.instance;
      if (getIt.isRegistered<SuppliesRepository>()) {
        getIt.unregister<SuppliesRepository>();
      }
    });

    testWidgets(
        '⭐ ztracená odpověď na „−1" ⇒ „Zkusit znovu" pošle TENTÝŽ klíč; '
        'nové ťuknutí nový', (tester) async {
      final klice = <Object?>[];
      var pokus = 0;
      when(
        () => repo.consume(
          any(),
          idempotencyKey: any(named: 'idempotencyKey'),
        ),
      ).thenAnswer((inv) async {
        klice.add(inv.namedArguments[#idempotencyKey]);
        pokus++;
        if (pokus == 1) throw Exception('odpověď se ztratila');
        return <String, dynamic>{'id': 1, 'quantity': 1};
      });

      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: SuppliesPage(),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byIcon(Icons.remove_circle_outline));
      await tester.pumpAndSettle();
      // Dnes: jen SnackBar bez akce ⇒ uživatel ťukne „−1" znovu (nový
      // požadavek bez klíče ⇒ server odečte podruhé).
      await tester.tap(find.text('Zkusit znovu'));
      await tester.pumpAndSettle();

      await tester.tap(find.byIcon(Icons.remove_circle_outline));
      await tester.pumpAndSettle(const Duration(seconds: 5));

      expect(klice, hasLength(3));
      expect(klice[0], isA<String>());
      expect(klice[1], klice[0], reason: '„Zkusit znovu" = stejná operace');
      expect(klice[2], isNot(klice[0]), reason: 'nové ťuknutí = nová operace');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V4-9 — výměna pera a senzor používají klíč přes repozitář', () {
    test('⭐ výměna náplně: odečet s klíčem, „Zkusit znovu" se stejným', () {
      final zdroj = _bezKomentaru(
        'lib/presentation/pages/insulin/insulin_pens_page.dart',
      );
      expect(
        zdroj,
        contains('repo.consume(id, idempotencyKey: idempotencyKey)'),
      );
      // U7-3 / PA-4 (15. 10. 2026): retry nese i `supplyId` (stejná zásoba).
      expect(zdroj, contains('klic: idempotencyKey,'));
      expect(zdroj, contains('supplyId: odecitanaZasoba,'));
    });

    test('senzor: už ne přímo přes Dio, ale přes repozitář', () {
      final zdroj = _bezKomentaru(
        'lib/presentation/pages/cgm/sensor_session_card.dart',
      );
      expect(zdroj, isNot(contains('apiClient.dio')));
      expect(zdroj, contains('idempotencyKey: klicOdectuSenzoru(sessionId)'));
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V4-15 — formulář LibreLinkUp', () {
    test('⭐ e-mail: překlepy odmítnuté (dnes funkce neexistuje)', () {
      expect(jePlatnyLluEmail('jana@example.org'), isTrue);
      expect(jePlatnyLluEmail('  jana+libre@example.com '), isTrue);
      expect(jePlatnyLluEmail(''), isFalse);
      expect(jePlatnyLluEmail('   '), isFalse);
      expect(jePlatnyLluEmail('jana.example.cz'), isFalse);
      expect(jePlatnyLluEmail('@example.org'), isFalse);
      expect(jePlatnyLluEmail('jana@seznam'), isFalse);
      expect(jePlatnyLluEmail('jana@@example.org'), isFalse);
      expect(jePlatnyLluEmail('ja na@example.org'), isFalse);
      expect(jePlatnyLluEmail('jana@.cz'), isFalse);
    });

    test('⭐ `_isLoading = false` ve `finally` a kontrola e-mailu před '
        'odesláním', () {
      final zdroj =
          _bezKomentaru('lib/presentation/pages/cgm/sensor_libre_page.dart');
      expect(
        RegExp(
          r'finally\s*\{\s*if \(mounted\) setState\(\(\) => _isLoading = false\);',
        ).hasMatch(zdroj),
        isTrue,
        reason: 'dnes výjimka z lluLogin nechá tlačítko navždy zašedlé',
      );
      expect(zdroj, contains('if (!jePlatnyLluEmail(email))'));
      expect(zdroj, contains('onPressed: _isLoading ? null : _prihlasit'));
    });
  });
}
