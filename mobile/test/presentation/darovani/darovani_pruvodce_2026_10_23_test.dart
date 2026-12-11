// ════════════════════════════════════════════════════════════════════════
// 🧬 F9 „Darování dat" (23. 10. 2026) — průvodce (7 kroků).
//
// Dnes spadne (průvodce neexistuje) → po implementaci projde.
// Hlídá:
//   * volitelné kategorie (Garmin, Oura, makra, návrhy, alarmy, tělo) jsou
//     ve výchozím stavu VYPNUTÉ, i když server tvrdí opak;
//   * náhled se načte a ukáže počty (bez dokončeného náhledu ⛔ dál);
//   * bez OBOU zaškrtnutých políček ⛔ nejde zapnout; souhlas se uděluje
//     k verzi a otisku textu ze serveru;
//   * odvolací kód se ukáže 1× a po „Pokračovat" už ne; podruhé ho server
//     nepošle ⇒ věta „už vám byl ukázán";
//   * chybí text souhlasu ⇒ důvod, ⛔ nejde zapnout; 409 ⇒ důvod.
//
// ⚠️ ⛔ pumpAndSettle (spinnery) ⇒ `pump(Duration)`.
//
//     cd mobile && flutter test test/presentation/darovani/darovani_pruvodce_2026_10_23_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_pruvodce_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

const _katalog = <DonationCategory>[
  DonationCategory(key: 'glucose', defaultOn: true, risk: DonationRisk.stredni),
  DonationCategory(key: 'insulin', defaultOn: true, risk: DonationRisk.nizke),
  DonationCategory(key: 'garmin', defaultOn: true, risk: DonationRisk.vysoke),
  DonationCategory(key: 'oura', defaultOn: true, risk: DonationRisk.vysoke),
  DonationCategory(key: 'macros', defaultOn: true, risk: DonationRisk.nizke),
  DonationCategory(
    key: 'bolus_suggestions',
    defaultOn: true,
    risk: DonationRisk.nizke,
  ),
  DonationCategory(key: 'alerts', defaultOn: true, risk: DonationRisk.nizke),
  DonationCategory(key: 'body', defaultOn: true, risk: DonationRisk.vysoke),
];

const _stav = DonationStatus(
  available: true,
  reasonCode: 'ok',
  recipients: [DonationRecipient(label: 'hlavni', fingerprint: 'ab12 cd34')],
  catalog: _katalog,
);

class _Api extends DonationApiClient {
  _Api({this.kod = 'ABCD-EFGH-IJKL', this.uzUkazan = false, this.enableChyba})
      : super(dio: Dio());

  final String? kod;
  final bool uzUkazan;
  final DioException? enableChyba;
  Map<String, bool>? zapnuteKategorie;
  String? zapnutaVerze;
  int nahledy = 0;

  @override
  Future<DonationStatus> getStatus() async => _stav;

  @override
  Future<DonationPreview> preview({
    Map<String, bool>? categories,
    int? intervalDays,
  }) async {
    nahledy++;
    return const DonationPreview(
      counts: {'entries.json': 288},
      previewText: 'UKAZKA',
    );
  }

  @override
  Future<DonationEnableResult> enable({
    required Map<String, bool> categories,
    required int intervalDays,
    required String consentVersion,
  }) async {
    if (enableChyba != null) throw enableChyba!;
    zapnuteKategorie = categories;
    zapnutaVerze = consentVersion;
    return DonationEnableResult(
      enabled: true,
      donorId: 'd-1',
      revocationCode: kod,
      revocationCodeAlreadyShown: uzUkazan,
    );
  }
}

class _Souhlasy extends ConsentsRepository {
  _Souhlasy({this.sTextem = true})
      : super(apiClient: ConsentsApiClient(dio: Dio()));

  final bool sTextem;
  final List<String> udeleno = [];
  String? verze;
  String? otisk;

  @override
  Future<ConsentTexts> getTexts({String locale = 'cs'}) async => ConsentTexts(
        version: 5,
        locale: 'cs',
        byPurpose: sTextem
            ? const {
                'data_donation': ConsentTextEntry(
                  purpose: 'data_donation',
                  title: 'Darování pseudonymizovaných dat',
                  body: 'PRACOVNI TEXT SOUHLASU',
                  textHash: 'hash-1',
                  version: 5,
                ),
              }
            : const {},
      );

  @override
  Future<void> grant(
    String purpose, {
    required String version,
    String? locale,
    String? textHash,
  }) async {
    udeleno.add(purpose);
    verze = version;
    otisk = textHash;
  }
}

class _Uloziste extends OdvolaciKodUloziste {
  _Uloziste({this.povede = true});

  final bool povede;
  String? ulozeno;

  @override
  Future<bool> uloz(String kod) async {
    if (povede) ulozeno = kod;
    return povede;
  }

  @override
  Future<bool> jeUlozen() async => ulozeno != null;
  @override
  Future<void> smaz() async {}
}

Future<void> _pumpuj(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.pump(const Duration(milliseconds: 20));
  }
}

Future<void> _otevri(
  WidgetTester tester,
  _Api api,
  _Souhlasy souhlasy, {
  _Uloziste? uloziste,
}) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: DarovaniPruvodcePage(
        api: api,
        souhlasy: souhlasy,
        uloziste: uloziste ?? _Uloziste(),
        sdilejText: (_, __) async {},
      ),
    ),
  );
  await _pumpuj(tester);
}

Future<void> _dale(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('f9_dale')));
  await _pumpuj(tester);
}

bool _prepinac(WidgetTester tester, String klic) => tester
    .widget<SwitchListTile>(find.byKey(Key('f9_kategorie_$klic')))
    .value;

/// Projde kroky 1–4 až na souhlas.
Future<void> _naSouhlas(WidgetTester tester) async {
  await _dale(tester); // → kategorie
  await _dale(tester); // → interval
  await _dale(tester); // → náhled
  await _dale(tester); // → souhlas
}

Future<void> _zaskrtni(WidgetTester tester, String klic) async {
  final f = find.byKey(Key(klic));
  await tester.ensureVisible(f);
  await tester.tap(f);
  await _pumpuj(tester);
}

bool _lzeZapnout(WidgetTester tester) =>
    tester.widget<FilledButton>(find.byKey(const Key('f9_zapnout'))).onPressed !=
    null;

void main() {
  final l10n = lookupAppLocalizations(const Locale('cs'));

  testWidgets('volitelné kategorie výchozí VYPNUTÉ, jádro zapnuté_2026_10_23',
      (tester) async {
    await _otevri(tester, _Api(), _Souhlasy());
    expect(find.byKey(const Key('f9_ucel_pseudonym')), findsOneWidget);
    await _dale(tester);
    expect(_prepinac(tester, 'glucose'), isTrue);
    expect(_prepinac(tester, 'insulin'), isTrue);
    for (final k in [
      'garmin',
      'oura',
      'macros',
      'bolus_suggestions',
      'alerts',
      'body',
    ]) {
      expect(_prepinac(tester, k), isFalse, reason: '$k má být vypnuto');
    }
    expect(find.byKey(const Key('f9_nikdy_neodchazi')), findsOneWidget);
    // ⭐ Názvy jídel jdou vždy (varianta C) — průvodce to řekne.
    expect(find.byKey(const Key('f9_nazvy_jidel')), findsOneWidget);
  });

  testWidgets('jádro je zamčené zapnuté + vysvětlení proč_2026_10_23',
      (tester) async {
    await _otevri(tester, _Api(), _Souhlasy());
    expect(find.byKey(const Key('f9_nazvy_jidel_ucel')), findsOneWidget);
    await _dale(tester);
    expect(find.byKey(const Key('f9_jadro_vysvetleni')), findsOneWidget);
    for (final k in ['glucose', 'insulin']) {
      final s = tester.widget<SwitchListTile>(find.byKey(Key('f9_kategorie_$k')));
      expect(s.value, isTrue);
      expect(s.onChanged, isNull, reason: '$k je povinné ⇒ zamčené');
    }
    final g = tester.widget<SwitchListTile>(
      find.byKey(const Key('f9_kategorie_garmin')),
    );
    expect(g.onChanged, isNotNull, reason: 'volitelné jde zapnout');
  });

  testWidgets('bez obou políček nejde zapnout; souhlas k textu serveru'
      '_2026_10_23', (tester) async {
    final api = _Api();
    final souhlasy = _Souhlasy();
    await _otevri(tester, api, souhlasy);
    await _naSouhlas(tester);
    expect(api.nahledy, 1, reason: 'náhled se načetl');
    expect(find.text('PRACOVNI TEXT SOUHLASU'), findsOneWidget);
    expect(_lzeZapnout(tester), isFalse);

    await _zaskrtni(tester, 'f9_chk_souhlas');
    expect(_lzeZapnout(tester), isFalse, reason: 'chybí 18+ / vlastní data');

    await _zaskrtni(tester, 'f9_chk_dospely');
    expect(_lzeZapnout(tester), isTrue);

    await tester.tap(find.byKey(const Key('f9_zapnout')));
    await _pumpuj(tester);

    expect(souhlasy.udeleno, ['data_donation']);
    expect(souhlasy.verze, '5');
    expect(souhlasy.otisk, 'hash-1');
    expect(api.zapnutaVerze, '5');
    expect(api.zapnuteKategorie!['garmin'], isFalse);
    expect(api.zapnuteKategorie!['glucose'], isTrue);
  });

  testWidgets('odvolací kód se ukáže 1× a po Pokračovat už ne_2026_10_23',
      (tester) async {
    final uloziste = _Uloziste();
    await _otevri(tester, _Api(), _Souhlasy(), uloziste: uloziste);
    await _naSouhlas(tester);
    await _zaskrtni(tester, 'f9_chk_souhlas');
    await _zaskrtni(tester, 'f9_chk_dospely');
    await tester.tap(find.byKey(const Key('f9_zapnout')));
    await _pumpuj(tester);

    expect(find.text('ABCD-EFGH-IJKL'), findsOneWidget);
    // ⭐ Uloženo AUTOMATICKY (majitel 23. 10.) ⇒ tlačítko „Uložit" není.
    expect(uloziste.ulozeno, 'ABCD-EFGH-IJKL');
    expect(find.byKey(const Key('f9_kod_ulozit')), findsNothing);
    expect(find.text(l10n.f9KodUlozen), findsOneWidget);

    await _dale(tester); // → hotovo
    expect(find.text('ABCD-EFGH-IJKL'), findsNothing);
    expect(find.text(l10n.f9HotovoNadpis), findsOneWidget);
    // ⛔ Zpět do kroku s kódem nevede žádné tlačítko.
    expect(find.byKey(const Key('f9_zpet')), findsNothing);
  });

  testWidgets('uložení do telefonu selže ⇒ řekne to a nabídne pokus'
      '_2026_10_23', (tester) async {
    await _otevri(
      tester,
      _Api(),
      _Souhlasy(),
      uloziste: _Uloziste(povede: false),
    );
    await _naSouhlas(tester);
    await _zaskrtni(tester, 'f9_chk_souhlas');
    await _zaskrtni(tester, 'f9_chk_dospely');
    await tester.tap(find.byKey(const Key('f9_zapnout')));
    await _pumpuj(tester);
    expect(find.text('ABCD-EFGH-IJKL'), findsOneWidget);
    expect(find.text(l10n.f9KodUlozitChyba), findsOneWidget);
    expect(find.byKey(const Key('f9_kod_ulozit')), findsOneWidget);
  });

  testWidgets('kód už byl ukázán ⇒ věta, žádný kód_2026_10_23', (tester) async {
    await _otevri(tester, _Api(kod: null, uzUkazan: true), _Souhlasy());
    await _naSouhlas(tester);
    await _zaskrtni(tester, 'f9_chk_souhlas');
    await _zaskrtni(tester, 'f9_chk_dospely');
    await tester.tap(find.byKey(const Key('f9_zapnout')));
    await _pumpuj(tester);
    expect(find.text(l10n.f9KodUzUkazan), findsOneWidget);
    expect(find.byKey(const Key('f9_odvolaci_kod')), findsNothing);
  });

  testWidgets('chybí text souhlasu ⇒ důvod a nejde zapnout_2026_10_23',
      (tester) async {
    await _otevri(tester, _Api(), _Souhlasy(sTextem: false));
    await _naSouhlas(tester);
    expect(find.byKey(const Key('f9_souhlas_chybi')), findsOneWidget);
    expect(find.byKey(const Key('f9_chk_souhlas')), findsNothing);
    expect(_lzeZapnout(tester), isFalse);
  });

  testWidgets('409 při zapnutí ⇒ konkrétní důvod (DK11)_2026_10_23',
      (tester) async {
    final o = RequestOptions(path: DonationApiClient.enablePath);
    final chyba = DioException(
      requestOptions: o,
      type: DioExceptionType.badResponse,
      response: Response<dynamic>(
        requestOptions: o,
        statusCode: 409,
        data: {
          'error': {
            'code': 'donation_unavailable',
            'reason_code': 'no_recipients',
          },
        },
      ),
    );
    await _otevri(tester, _Api(enableChyba: chyba), _Souhlasy());
    await _naSouhlas(tester);
    await _zaskrtni(tester, 'f9_chk_souhlas');
    await _zaskrtni(tester, 'f9_chk_dospely');
    await tester.tap(find.byKey(const Key('f9_zapnout')));
    await _pumpuj(tester);
    expect(
      find.text(l10n.f9SouhlasChyba(l10n.f9DuvodNoRecipients)),
      findsOneWidget,
    );
    // Zůstává na kroku souhlasu, kód se ⛔ neukázal.
    expect(find.byKey(const Key('f9_odvolaci_kod')), findsNothing);
  });

  testWidgets('server nedostupný ⇒ průvodce řekne proč_2026_10_23',
      (tester) async {
    final api = _ApiNedostupne();
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: DarovaniPruvodcePage(api: api, souhlasy: _Souhlasy()),
      ),
    );
    await _pumpuj(tester);
    expect(
      tester.widget<Text>(find.byKey(const Key('f9_pruvodce_duvod'))).data,
      l10n.f9DuvodServerDisabled,
    );
    expect(find.byKey(const Key('f9_dale')), findsNothing);
  });
}

class _ApiNedostupne extends DonationApiClient {
  _ApiNedostupne() : super(dio: Dio());

  @override
  Future<DonationStatus> getStatus() async => const DonationStatus(
        available: false,
        reasonCode: 'server_disabled',
      );
}
