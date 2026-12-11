// ════════════════════════════════════════════════════════════════════════
// 🧬 F9 „Darování dat" (23. 10. 2026) — odvolání, pauza, sdílení balíčku.
//
// Dnes spadne (cubit ani stránka neexistují) → po implementaci projde.
// Hlídá:
//   * odvolání jde i když je darování na serveru VYPNUTÉ (available=false);
//   * bez příjemců ⇒ appka ukáže donor_id + kód k ručnímu odeslání (DK11);
//   * s odvolací zprávou ⇒ nabídne ji sdílet; kód v telefonu se smaže;
//   * chyba odvolání ⇒ konkrétní důvod (⛔ obecná věta);
//   * „Stáhnout a sdílet" zapíše přesně stažené bajty a předá je sdílení;
//   * pauza volá jen `/disable`.
//
//     cd mobile && flutter test test/presentation/darovani/darovani_odvolani_2026_10_23_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_cubit.dart';
import 'package:mobile/presentation/pages/darovani/darovani_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

class _Uloziste extends OdvolaciKodUloziste {
  bool ulozen = true;
  int smazano = 0;

  @override
  Future<bool> uloz(String kod) async => ulozen = true;
  @override
  Future<bool> jeUlozen() async => ulozen;
  @override
  Future<String?> nacti() async => ulozen ? 'KOD-Z-TELEFONU' : null;
  @override
  Future<void> smaz() async {
    smazano++;
    ulozen = false;
  }
}

class _Api extends DonationApiClient {
  _Api({
    required this.stav,
    this.odvolani,
    this.odvolaniChyba,
  }) : super(dio: Dio());

  DonationStatus stav;
  final DonationRevokeResult? odvolani;
  final DioException? odvolaniChyba;
  final List<DonationPackage> balicky = const [];
  final List<String> volani = [];

  @override
  Future<DonationStatus> getStatus() async {
    volani.add('status');
    return stav;
  }

  @override
  Future<List<DonationPackage>> listPackages() async => balicky;

  @override
  Future<DonationRevokeResult> revoke() async {
    volani.add('revoke');
    if (odvolaniChyba != null) throw odvolaniChyba!;
    stav = const DonationStatus(available: false, reasonCode: 'revoked');
    return odvolani!;
  }

  @override
  Future<DonationStatus> disable() async {
    volani.add('disable');
    return stav;
  }

  @override
  Future<DonationFile> downloadPackage(DonationPackage p) async {
    volani.add('download:${p.id}');
    return const DonationFile(bytes: [7, 8, 9], fileName: 'uuid-9.gbrevoke');
  }
}

const _vypnutyServerSIdentitou = DonationStatus(
  available: false,
  reasonCode: 'server_disabled',
  identityExists: true,
  consentGranted: true,
);

Widget _app(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: child,
    );

Future<void> _pumpuj(WidgetTester tester) async {
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 20));
  }
}

Future<void> _odvolatPresUi(WidgetTester tester) async {
  final b = find.byKey(const Key('f9_odvolat'));
  // 25. 10. 2026 (F9-S): stránka je delší (schránka, delší texty) ⇒ tlačítko
  // může ležet mimo líně postavenou část ListView. `scrollUntilVisible`
  // posouvá, dokud se nepostaví a není vidět (`ensureVisible` umí jen
  // už postavený prvek).
  await tester.scrollUntilVisible(
    b,
    200,
    scrollable: find.byType(Scrollable).first,
  );
  await tester.pump();
  await tester.tap(b);
  await _pumpuj(tester);
  await tester.tap(find.byKey(const Key('f9_odvolat_potvrdit')));
  await _pumpuj(tester);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final l10n = lookupAppLocalizations(const Locale('cs'));

  testWidgets('odvolání jde i při vypnutém serveru; bez příjemců ruční kód'
      '_2026_10_23', (tester) async {
    final api = _Api(
      stav: _vypnutyServerSIdentitou,
      odvolani: const DonationRevokeResult(
        revoked: true,
        deletedPackages: 0,
        reasonCodeIfNull: 'no_recipients',
        donorId: 'donor-uuid',
        revocationCode: 'WXYZ-1234',
      ),
    );
    final uloziste = _Uloziste();
    await tester.pumpWidget(
      _app(
        DarovaniPage(
          vytvorCubit: () => DarovaniCubit(api: api, uloziste: uloziste),
        ),
      ),
    );
    await _pumpuj(tester);

    expect(find.byKey(const Key('f9_odvolat')), findsOneWidget);
    await _odvolatPresUi(tester);

    expect(api.volani, contains('revoke'));
    expect(find.byKey(const Key('f9_odvolano_dialog')), findsOneWidget);
    expect(find.byKey(const Key('f9_odvolani_rucne')), findsOneWidget);
    expect(find.text(l10n.f9OdvolaniKod('WXYZ-1234')), findsOneWidget);
    expect(find.text(l10n.f9OdvolaniDonorId('donor-uuid')), findsOneWidget);
    expect(
      find.text(l10n.f9StavDuvod(l10n.f9DuvodNoRecipients)),
      findsOneWidget,
    );
    expect(find.byKey(const Key('f9_odvolani_sdilet')), findsNothing);
    expect(uloziste.smazano, 1, reason: 'kód v telefonu po odvolání pryč');
  });

  testWidgets('s odvolací zprávou ⇒ nabídne sdílení_2026_10_23',
      (tester) async {
    final api = _Api(
      stav: const DonationStatus(available: true, reasonCode: 'ok', enabled: true),
      odvolani: const DonationRevokeResult(
        revoked: true,
        deletedPackages: 3,
        revocationPackage: DonationPackage(
          id: 9,
          kind: 'revocation',
          status: 'ready',
        ),
        donorId: 'donor-uuid',
        revocationCode: 'WXYZ-1234',
      ),
    );
    await tester.pumpWidget(
      _app(
        DarovaniPage(
          vytvorCubit: () => DarovaniCubit(api: api, uloziste: _Uloziste()),
        ),
      ),
    );
    await _pumpuj(tester);
    await _odvolatPresUi(tester);
    expect(find.text(l10n.f9OdvolanoHotovo(3)), findsOneWidget);
    expect(find.byKey(const Key('f9_odvolani_sdilet')), findsOneWidget);
    expect(find.byKey(const Key('f9_odvolani_rucne')), findsNothing);
  });

  testWidgets('chyba odvolání ⇒ konkrétní důvod_2026_10_23', (tester) async {
    final o = RequestOptions(path: DonationApiClient.revokePath);
    final api = _Api(
      stav: _vypnutyServerSIdentitou,
      odvolaniChyba: DioException(
        requestOptions: o,
        type: DioExceptionType.badResponse,
        response: Response<dynamic>(
          requestOptions: o,
          statusCode: 500,
          data: {
            'error': {'code': 'outbox_unwritable'},
          },
        ),
      ),
    );
    await tester.pumpWidget(
      _app(
        DarovaniPage(
          vytvorCubit: () => DarovaniCubit(api: api, uloziste: _Uloziste()),
        ),
      ),
    );
    await _pumpuj(tester);
    await _odvolatPresUi(tester);
    expect(
      find.text(l10n.f9ChybaAkce(l10n.f9DuvodOutboxUnwritable)),
      findsOneWidget,
    );
    expect(find.byKey(const Key('f9_odvolano_dialog')), findsNothing);
  });

  test('stáhnout a sdílet: zapíše bajty a předá cestu_2026_10_23', () async {
    final tmp = await Directory.systemTemp.createTemp('f9_test_');
    addTearDown(() => tmp.delete(recursive: true));
    final sdileno = <String>[];
    final api = _Api(
      stav: const DonationStatus(available: true, enabled: true),
    );
    final cubit = DarovaniCubit(
      api: api,
      uloziste: _Uloziste(),
      adresar: () async => tmp,
      sdilej: (cesta) async => sdileno.add(cesta),
    );
    addTearDown(cubit.close);
    final v = await cubit.stahnoutASdilet(
      const DonationPackage(id: 9, kind: 'revocation', status: 'ready'),
    );
    expect(v.jeOk, isTrue);
    expect(api.volani, contains('download:9'));
    expect(sdileno.single.endsWith('uuid-9.gbrevoke'), isTrue);
    expect(await File(sdileno.single).readAsBytes(), [7, 8, 9]);
  });

  test('balíček bez id ⇒ nic se nestahuje, důvod nevime_2026_10_23', () async {
    final api = _Api(stav: const DonationStatus(available: true));
    final cubit = DarovaniCubit(api: api, uloziste: _Uloziste());
    addTearDown(cubit.close);
    final v = await cubit.stahnoutASdilet(const DonationPackage(id: null));
    expect(v.jeOk, isFalse);
    expect(v.kodChyby, 'nevime');
    expect(api.volani.where((c) => c.startsWith('download')), isEmpty);
  });

  test('klíč kódu se maže při přepnutí účtu_2026_10_23', () {
    expect(
      AccountSwitchCleanup.trezorOsobni,
      contains(OdvolaciKodUloziste.klic),
    );
  });

  testWidgets('stav: kód uložený v telefonu jde zobrazit_2026_10_23',
      (tester) async {
    final api = _Api(
      stav: const DonationStatus(available: true, reasonCode: 'ok', enabled: true),
    );
    await tester.pumpWidget(
      _app(
        DarovaniPage(
          vytvorCubit: () => DarovaniCubit(api: api, uloziste: _Uloziste()),
        ),
      ),
    );
    await _pumpuj(tester);
    expect(find.text(l10n.f9KodVTelefonu), findsOneWidget);
    await tester.tap(find.byKey(const Key('f9_kod_zobrazit')));
    await _pumpuj(tester);
    expect(find.text('KOD-Z-TELEFONU'), findsOneWidget);
  });

  test('pauza volá jen /disable (⛔ revoke)_2026_10_23', () async {
    final api = _Api(
      stav: const DonationStatus(available: true, enabled: true),
    );
    final cubit = DarovaniCubit(api: api, uloziste: _Uloziste());
    addTearDown(cubit.close);
    final v = await cubit.pozastavit();
    expect(v.jeOk, isTrue);
    expect(api.volani, contains('disable'));
    expect(api.volani, isNot(contains('revoke')));
  });
}
