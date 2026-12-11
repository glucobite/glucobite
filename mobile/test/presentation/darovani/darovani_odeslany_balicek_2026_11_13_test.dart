// Majitel 13. 11. 2026 (telefon): u odeslaného balíčku Náhled i Stáhnout
// hlásily „Nevíme proč. Server důvod neuvedl." Server balíček po odeslání do
// schránky SMAŽE ⇒ appka tlačítka neukáže a řekne proč; období jen datem.
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_cubit.dart';
import 'package:mobile/presentation/pages/darovani/darovani_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

class _Uloziste extends OdvolaciKodUloziste {
  @override
  Future<bool> uloz(String kod) async => true;
  @override
  Future<bool> jeUlozen() async => true;
  @override
  Future<String?> nacti() async => null;
  @override
  Future<void> smaz() async {}
}

class _Api extends DonationApiClient {
  _Api(this.balicky) : super(dio: Dio());
  final List<DonationPackage> balicky;

  @override
  Future<DonationStatus> getStatus() async => const DonationStatus(
        available: true,
        enabled: true,
        consentGranted: true,
        identityExists: true,
        dropboxConfigured: true,
      );

  @override
  Future<List<DonationPackage>> listPackages() async => balicky;
}

Future<void> _stranka(WidgetTester tester, List<DonationPackage> b) async {
  tester.view.physicalSize = const Size(800, 3000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: DarovaniPage(
        vytvorCubit: () =>
            DarovaniCubit(api: _Api(b), uloziste: _Uloziste()),
      ),
    ),
  );
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

void main() {
  final l10n = lookupAppLocalizations(const Locale('cs'));

  testWidgets('odeslaný balíček: bez Náhledu / Stáhnout / Smazat, s vysvětlením'
      '_2026_11_13', (tester) async {
    await _stranka(tester, [
      DonationPackage(
        id: 7,
        kind: 'data',
        status: 'sent',
        sentAt: DateTime(2026, 11, 13, 14),
        periodFrom: '2017-02-24T17:00:00.000+00:00',
        periodTo: '2018-01-26T06:31:28.000+00:00',
      ),
    ]);
    final karta = find.byKey(const Key('f9_balicek_7'));
    expect(karta, findsOneWidget);
    Finder v(String t) => find.descendant(of: karta, matching: find.text(t));
    expect(v(l10n.f9BalicekOdeslanNaServeruNeni), findsOneWidget);
    expect(v(l10n.f9BalicekNahled), findsNothing);
    expect(v(l10n.f9BalicekSdilet), findsNothing);
    expect(v(l10n.f9BalicekSmazat), findsNothing);
    // období bez ISO času
    expect(
      find.descendant(
        of: karta,
        matching: find.textContaining('T17:00:00'),
      ),
      findsNothing,
    );
    expect(
      find.descendant(of: karta, matching: find.textContaining('2017')),
      findsOneWidget,
    );
  });

  testWidgets('připravený balíček má Náhled, Stáhnout i Smazat_2026_11_13',
      (tester) async {
    await _stranka(tester, [
      const DonationPackage(id: 8, kind: 'data', status: 'ready'),
    ]);
    final karta = find.byKey(const Key('f9_balicek_8'));
    Finder v(String t) => find.descendant(of: karta, matching: find.text(t));
    expect(v(l10n.f9BalicekNahled), findsOneWidget);
    expect(v(l10n.f9BalicekSdilet), findsOneWidget);
    expect(v(l10n.f9BalicekSmazat), findsOneWidget);
    expect(v(l10n.f9BalicekOdeslanNaServeruNeni), findsNothing);
  });
}
