// ════════════════════════════════════════════════════════════════════════
// 🧬 F9 „Darování dat" (23. 10. 2026) — DK11: nic nezmizí potichu.
//
// Dnes spadne (stránka ani texty neexistují) → po implementaci projde.
// Hlídá:
//   A. každý `reason_code` ze seznamu spec §7 má ve všech 3 jazycích
//      VLASTNÍ neprázdnou větu (⛔ ne „Nevíme proč (kód …)");
//   B. neznámý kód ⇒ „Nevíme proč" + kód; null ⇒ „Nevíme proč";
//   C. stránka: server vypnutý ⇒ důvod + šedé tlačítko „Zapnout";
//      starší server (404) ⇒ „Váš server darování zatím nezná";
//      server nedostupný ⇒ věta o připojení.
//
//     cd mobile && flutter test test/presentation/darovani/darovani_stav_dk11_2026_10_23_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_cubit.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/presentation/pages/darovani/darovani_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

class _Uloziste extends OdvolaciKodUloziste {
  @override
  Future<bool> uloz(String kod) async => true;
  @override
  Future<bool> jeUlozen() async => false;
  @override
  Future<void> smaz() async {}
}

class _Api extends DonationApiClient {
  _Api(this.stav) : super(dio: Dio());

  final Future<DonationStatus> Function() stav;

  @override
  Future<DonationStatus> getStatus() => stav();

  @override
  Future<List<DonationPackage>> listPackages() async => const [];
}

DioException _http(int status, Object? data) {
  final o = RequestOptions(path: DonationApiClient.statusPath);
  return DioException(
    requestOptions: o,
    type: DioExceptionType.badResponse,
    response: Response<dynamic>(requestOptions: o, statusCode: status, data: data),
  );
}

Widget _app(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: child,
    );

Future<void> _pumpStranku(
  WidgetTester tester,
  Future<DonationStatus> Function() stav,
) async {
  await tester.pumpWidget(
    _app(
      DarovaniPage(
        vytvorCubit: () => DarovaniCubit(api: _Api(stav), uloziste: _Uloziste()),
      ),
    ),
  );
  // ⛔ pumpAndSettle — stránka má spinner.
  for (var i = 0; i < 5; i++) {
    await tester.pump(const Duration(milliseconds: 20));
  }
}

void main() {
  group('A+B texty důvodů', () {
    for (final jazyk in ['cs', 'en', 'sk']) {
      test('každý reason_code má vlastní větu ($jazyk)_2026_10_23', () {
        final l10n = lookupAppLocalizations(Locale(jazyk));
        final texty = <String>{};
        for (final kod in kDonationReasonCodes) {
          final t = textDuvodu(l10n, kod);
          expect(t.trim(), isNotEmpty, reason: '$jazyk/$kod prázdné');
          expect(
            t,
            isNot(l10n.f9DuvodNeznamy(kod)),
            reason: '$jazyk/$kod padá na „neznámý kód"',
          );
          texty.add(t);
        }
        // Každý kód má JINOU větu (⛔ jedna obecná pro všechno).
        expect(texty.length, kDonationReasonCodes.length);
        // Kódy jen v appce taky.
        expect(
          textDuvodu(l10n, kDonationServerUnsupported),
          l10n.f9ServerNezna,
        );
        expect(textDuvodu(l10n, kDonationConnection), l10n.f9DuvodSpojeni);
      });
    }

    test('neznámý kód ⇒ Nevíme proč + kód; null ⇒ Nevíme proč_2026_10_23', () {
      final l10n = lookupAppLocalizations(const Locale('cs'));
      final t = textDuvodu(l10n, 'novy_kod_z_budoucnosti');
      expect(t, contains('Nevíme proč'));
      expect(t, contains('novy_kod_z_budoucnosti'));
      expect(textDuvodu(l10n, null), l10n.f9DuvodNevime);
      expect(textDuvodu(l10n, ''), l10n.f9DuvodNevime);
    });

    // R6 (RUN9b, majitel 10. 11. 2026 „R6 - ano"): „právní posouzení" po
    // rozhodnutí 9. 11. neplatí ⇒ darování zapíná provozovatel serveru.
    test('server_disabled = zapíná provozovatel serveru, nic se neodesílá_2026_10_23', () {
      final l10n = lookupAppLocalizations(const Locale('cs'));
      final t = textDuvodu(l10n, 'server_disabled');
      expect(t, contains('provozovatel serveru'));
      expect(t, isNot(contains('právní')));
      expect(t, contains('neodesílá'));
    });

    test('desetinná čárka ve velikosti (cs/sk), tečka (en)_2026_10_23', () {
      expect(formatVelikost(2500000, 'cs'), '2,5 MB');
      expect(formatVelikost(2500000, 'sk'), '2,5 MB');
      expect(formatVelikost(2500000, 'en'), '2.5 MB');
      expect(formatDatum(DateTime(2026, 10, 23, 12), 'cs'), '23. 10. 2026');
    });
  });

  group('C stránka stavu', () {
    testWidgets('server vypnutý ⇒ důvod + šedé tlačítko_2026_10_23',
        (tester) async {
      await _pumpStranku(
        tester,
        () async => const DonationStatus(
          available: false,
          reasonCode: 'server_disabled',
        ),
      );
      final l10n = lookupAppLocalizations(const Locale('cs'));
      expect(find.text(l10n.f9StavNedostupne), findsOneWidget);
      expect(
        tester.widget<Text>(find.byKey(const Key('f9_stav_duvod'))).data,
        l10n.f9StavDuvod(l10n.f9DuvodServerDisabled),
      );
      final tlacitko = tester.widget<ButtonStyleButton>(
        find.byKey(const Key('f9_zapnout_darovani')),
      );
      expect(tlacitko.onPressed, isNull, reason: 'nedostupné ⇒ šedé');
      // Nic nezapnutého ⇒ ⛔ odvolání se nenabízí.
      expect(find.byKey(const Key('f9_odvolat')), findsNothing);
    });

    testWidgets('chybí reason_code ⇒ „Nevíme proč" (⛔ prázdno)_2026_10_23',
        (tester) async {
      await _pumpStranku(
        tester,
        () async => const DonationStatus(available: false),
      );
      final l10n = lookupAppLocalizations(const Locale('cs'));
      expect(
        find.text(l10n.f9StavDuvod(l10n.f9DuvodNevime)),
        findsOneWidget,
      );
    });

    testWidgets('starší server (404) ⇒ darování nezná_2026_10_23',
        (tester) async {
      await _pumpStranku(
        tester,
        () async => throw _http(404, {'error': 'Not Found'}),
      );
      final l10n = lookupAppLocalizations(const Locale('cs'));
      expect(find.text(l10n.f9ServerNezna), findsOneWidget);
    });

    testWidgets('server nedostupný ⇒ věta o připojení_2026_10_23',
        (tester) async {
      await _pumpStranku(
        tester,
        () async => throw DioException.connectionError(
          requestOptions: RequestOptions(path: '/x'),
          reason: 'test',
        ),
      );
      final l10n = lookupAppLocalizations(const Locale('cs'));
      expect(find.text(l10n.f9DuvodSpojeni), findsOneWidget);
      expect(find.text(l10n.f9ZkusitZnovu), findsOneWidget);
    });

    testWidgets('zapnuto ⇒ přepínač pauzy + termín dalšího balíčku_2026_10_23',
        (tester) async {
      await _pumpStranku(
        tester,
        () async => DonationStatus(
          available: true,
          reasonCode: 'ok',
          enabled: true,
          identityExists: true,
          nextDueAt: DateTime(2026, 10, 30, 12),
        ),
      );
      final l10n = lookupAppLocalizations(const Locale('cs'));
      expect(find.text(l10n.f9StavZapnuto), findsOneWidget);
      expect(find.byKey(const Key('f9_pauza')), findsOneWidget);
      expect(find.text(l10n.f9DalsiBalicek('30. 10. 2026')), findsOneWidget);
      // „ok" ⇒ žádný řádek „Proč:".
      expect(find.byKey(const Key('f9_stav_duvod')), findsNothing);
    });
  });
}
