// ════════════════════════════════════════════════════════════════════════
// 🧍 F9-S druhá vlna (25. 10. 2026) — metadata dárce, interval, nové kódy.
//
// Dnes spadne (kategorie `cycle`, věty nových kódů, stav `sent`, nový tvar
// `/revocation/send`, schovaný interval ani pole Pohlaví / Těhotenství
// neexistují) → po implementaci projde. Hlídá:
//   * nové kategorie `body` / `cycle` výchozí VYPNUTÉ; náhled říká, že jádro
//     nese věkové pásmo, pásmo délky diabetu a pohlaví;
//   * průvodce ⛔ nabízí 1 / 7 / 30 dní, nový dárce posílá 1, uložený
//     interval stávajícího se nemění;
//   * `/revocation/send` nový tvar + počty (chybí ⇒ „?", ⛔ 0);
//   * Pohlaví / Těhotenství: starší server ⇒ skryté; „muž" ⇒ těhotenství
//     skryté a posílá se null;
//   * ⛔ kalkulačka dávky pohlaví ani těhotenství nečte (kontrola zdrojáku).
//
//     ověření jen přes .\scripts\gb.ps1 mobil
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/presentation/pages/darovani/darovani_pruvodce_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';
import 'package:mobile/presentation/pages/darovani/souhlas_cyklus_page.dart';
import 'package:mobile/presentation/pages/profile/pohlavi_tehotenstvi.dart';

const _katalog = <DonationCategory>[
  DonationCategory(key: 'glucose', defaultOn: true, risk: DonationRisk.stredni),
  DonationCategory(key: 'body', defaultOn: true, risk: DonationRisk.stredni),
  DonationCategory(key: 'cycle', defaultOn: true, risk: DonationRisk.vysoke),
];

class _Api extends DonationApiClient {
  _Api({this.ulozenyInterval}) : super(dio: Dio());

  final int? ulozenyInterval;
  int? zapnutyInterval;
  Map<String, bool>? zapnuteKategorie;

  @override
  Future<DonationStatus> getStatus() async => DonationStatus(
        available: true,
        reasonCode: 'ok',
        recipients: const [DonationRecipient(label: 'h', fingerprint: 'ab')],
        catalog: _katalog,
        settings: DonationSettings(intervalDays: ulozenyInterval),
      );

  @override
  Future<DonationPreview> preview({
    Map<String, bool>? categories,
    int? intervalDays,
  }) async =>
      const DonationPreview(counts: {'entries.json': 1});

  @override
  Future<DonationEnableResult> enable({
    required Map<String, bool> categories,
    required int intervalDays,
    required String consentVersion,
  }) async {
    zapnutyInterval = intervalDays;
    zapnuteKategorie = categories;
    return const DonationEnableResult(enabled: true, revocationCode: 'K');
  }
}

class _Souhlasy extends ConsentsRepository {
  _Souhlasy({this.sCyklem = true})
      : super(apiClient: ConsentsApiClient(dio: Dio()));

  final bool sCyklem;
  final List<String> udeleno = [];

  @override
  Future<ConsentTexts> getTexts({String locale = 'cs'}) async => ConsentTexts(
        version: 5,
        locale: 'cs',
        byPurpose: {
          'data_donation': const ConsentTextEntry(
            purpose: 'data_donation',
            title: 'T',
            body: 'TEXT',
            textHash: 'h',
            version: 5,
          ),
          if (sCyklem)
            'data_donation_cycle': const ConsentTextEntry(
              purpose: 'data_donation_cycle',
              title: 'Cyklus',
              body: 'TEXT CYKLU',
              textHash: 'hc',
              version: 1,
            ),
        },
      );

  @override
  Future<void> grant(
    String purpose, {
    required String version,
    String? locale,
    String? textHash,
  }) async {
    udeleno.add('$purpose:$version:$textHash');
  }
}

class _Uloziste extends OdvolaciKodUloziste {
  @override
  Future<bool> uloz(String kod) async => true;
  @override
  Future<bool> jeUlozen() async => true;
  @override
  Future<void> smaz() async {}
}

Future<void> _pumpuj(WidgetTester tester) async {
  for (var i = 0; i < 8; i++) {
    await tester.pump(const Duration(milliseconds: 30));
  }
}

Future<void> _otevri(
  WidgetTester tester,
  _Api api, {
  _Souhlasy? souhlasy,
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
        souhlasy: souhlasy ?? _Souhlasy(),
        uloziste: _Uloziste(),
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

Future<void> _zapni(WidgetTester tester) async {
  for (final k in ['f9_chk_souhlas', 'f9_chk_dospely']) {
    final f = find.byKey(Key(k));
    await tester.ensureVisible(f);
    await tester.tap(f);
    await _pumpuj(tester);
  }
  await tester.tap(find.byKey(const Key('f9_zapnout')));
  await _pumpuj(tester);
}

void main() {
  final l10n = lookupAppLocalizations(const Locale('cs'));

  group('A kódy, stavy, kategorie', () {
    test('cycle je volitelná, má název; nové kódy mají větu_2026_10_25', () {
      expect(kDonationOptionalCategories, containsAll(['body', 'cycle']));
      expect(nazevKategorie(l10n, 'cycle'), l10n.f9KatCycle);
      for (final k in [
        'not_revoked',
        'no_identity',
        'documents_unavailable',
        'cycle_data_not_collected',
        'user_disabled',
        'consent_missing',
        'revoked',
        'identity_secret_unreadable',
      ]) {
        expect(kDonationReasonCodes, contains(k));
        expect(textDuvodu(l10n, k), isNot(l10n.f9DuvodNeznamy(k)), reason: k);
      }
      expect(textStavuBalicku(l10n, 'sent'), l10n.f9BalicekStavSent);
      expect(
        textStavuBalicku(l10n, 'deleted_revoked'),
        l10n.f9BalicekStavDeletedRevoked,
      );
    });

    // 🔁 13. 11. 2026: server odeslaný balíček smaže ⇒ ⛔ ke stažení.
    test('balíček „sent" je odeslaný, ⛔ ke stažení, ⛔ „Odeslat teď"'
        '_2026_10_25', () {
      const p = DonationPackage(id: 1, status: 'sent');
      expect(p.jeKeStazeni, isFalse);
      expect(p.jeOdeslan, isTrue);
      expect(p.jePripraven, isFalse);
    });
  });

  group('B /revocation/send', () {
    test('nový tvar s počty_2026_10_25', () {
      final r = DonationRevocationSendResult.fromJson(<String, dynamic>{
        'revocation': {'status': 'sent', 'sent_at': '2026-10-25T10:00:00Z'},
        'reason_code_if_null': null,
        'drops_deleted': 2,
        'drops_not_found': 1,
        'drops_failed': 0,
      });
      expect(r.odeslano, isTrue);
      expect(r.dropsDeleted, 2);
      final t = textOdeslaniOdvolani(l10n, r);
      expect(t, contains(l10n.f9OdvolaniOdeslano));
      expect(t, contains(l10n.f9OdvolaniDropy('2', '1', '0')));
    });

    test('revocation null ⇒ důvod; chybějící počet = „?" (⛔ 0)_2026_10_25',
        () {
      final r = DonationRevocationSendResult.fromJson(<String, dynamic>{
        'revocation': null,
        'reason_code_if_null': 'not_revoked',
        'drops_deleted': 1,
      });
      expect(r.odeslano, isFalse);
      final t = textOdeslaniOdvolani(l10n, r);
      expect(
        t,
        contains(l10n.f9OdvolaniOdeslaniChyba(l10n.f9DuvodNotRevoked)),
      );
      expect(t, contains(l10n.f9OdvolaniDropy('1', '?', '?')));
    });

    test('starší plochý tvar {status} se čte taky_2026_10_25', () {
      final r = DonationRevocationSendResult.fromJson(
        <String, dynamic>{'status': 'already_sent'},
      );
      expect(r.odeslano, isTrue);
      expect(r.revocation!.uzDrive, isTrue);
      expect(r.maPocty, isFalse);
      expect(textOdeslaniOdvolani(l10n, r), l10n.f9SchrankaUzOdeslano);
    });
  });

  group('C průvodce', () {
    testWidgets('⛔ volba intervalu; nový dárce posílá 1; jádro v náhledu'
        '_2026_10_25', (tester) async {
      final api = _Api();
      await _otevri(tester, api);
      await _dale(tester); // → kategorie
      for (final k in ['body', 'cycle']) {
        final s = tester.widget<SwitchListTile>(
          find.byKey(Key('f9_kategorie_$k')),
        );
        expect(s.value, isFalse, reason: '$k výchozí vypnuto');
      }
      await _dale(tester); // → interval
      expect(find.byKey(const Key('f9_interval_denne')), findsOneWidget);
      expect(find.byType(ChoiceChip), findsNothing);
      await _dale(tester); // → náhled
      expect(find.byKey(const Key('f9_nahled_zakladni_udaje')), findsOneWidget);
      await _dale(tester); // → souhlas
      await _zapni(tester);
      expect(api.zapnutyInterval, kDonationWizardInterval);
      expect(kDonationWizardInterval, 1);
    });

    testWidgets('stávající uložený interval 7 se nemění_2026_10_25',
        (tester) async {
      final api = _Api(ulozenyInterval: 7);
      await _otevri(tester, api);
      await _dale(tester);
      await _dale(tester);
      await _dale(tester);
      await _dale(tester);
      await _zapni(tester);
      expect(api.zapnutyInterval, 7);
    });
  });

  group('E samostatný souhlas pro cyklus', () {
    Future<void> zapniCyklus(WidgetTester tester) async {
      final f = find.byKey(const Key('f9_kategorie_cycle'));
      await tester.ensureVisible(f);
      await tester.tap(f);
      await _pumpuj(tester);
    }

    testWidgets('server bez účelu ⇒ kategorie cyklus skrytá_2026_10_25',
        (tester) async {
      await _otevri(tester, _Api(), souhlasy: _Souhlasy(sCyklem: false));
      await _dale(tester);
      expect(find.byKey(const Key('f9_kategorie_cycle')), findsNothing);
      expect(find.byKey(const Key('f9_kategorie_body')), findsOneWidget);
    });

    testWidgets('zapnutí cyklu ⇒ obrazovka souhlasu; bez zaškrtnutí ⛔; '
        'po souhlasu se udělí i data_donation_cycle_2026_10_25',
        (tester) async {
      final api = _Api();
      final souhlasy = _Souhlasy();
      await _otevri(tester, api, souhlasy: souhlasy);
      await _dale(tester);
      await zapniCyklus(tester);
      expect(find.text('TEXT CYKLU'), findsOneWidget);
      final b = find.byKey(const Key('f9_cyklus_souhlasim'));
      expect(tester.widget<FilledButton>(b).onPressed, isNull);
      await tester.tap(find.byKey(const Key('f9_cyklus_chk')));
      await _pumpuj(tester);
      await tester.tap(b);
      await _pumpuj(tester);
      // Animace zavření obrazovky souhlasu (jinak „Pokračovat" pod ní).
      await tester.pump(const Duration(milliseconds: 600));
      expect(
        tester
            .widget<SwitchListTile>(find.byKey(const Key('f9_kategorie_cycle')))
            .value,
        isTrue,
      );
      await _dale(tester);
      await _dale(tester);
      await _dale(tester);
      await _zapni(tester);
      expect(souhlasy.udeleno, contains('data_donation_cycle:1:hc'));
      expect(api.zapnuteKategorie!['cycle'], isTrue);
    });

    testWidgets('„Zpět" ze souhlasu ⇒ cyklus zůstane vypnutý_2026_10_25',
        (tester) async {
      final api = _Api();
      final souhlasy = _Souhlasy();
      await _otevri(tester, api, souhlasy: souhlasy);
      await _dale(tester);
      await zapniCyklus(tester);
      await tester.tap(find.byKey(const Key('f9_cyklus_zpet')));
      await _pumpuj(tester);
      await tester.pump(const Duration(milliseconds: 600));
      expect(
        tester
            .widget<SwitchListTile>(find.byKey(const Key('f9_kategorie_cycle')))
            .value,
        isFalse,
      );
      await _dale(tester);
      await _dale(tester);
      await _dale(tester);
      await _zapni(tester);
      expect(
        souhlasy.udeleno.where((s) => s.startsWith('data_donation_cycle')),
        isEmpty,
      );
      expect(api.zapnuteKategorie!['cycle'], isFalse);
    });

    testWidgets('text souhlasu chybí ⇒ věta, tlačítko zašedlé_2026_10_25',
        (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: SouhlasCyklusPage(text: null),
        ),
      );
      await _pumpuj(tester);
      expect(find.text(l10n.f9CyklusSouhlasChybi), findsOneWidget);
      expect(
        tester
            .widget<FilledButton>(find.byKey(const Key('f9_cyklus_souhlasim')))
            .onPressed,
        isNull,
      );
      expect(
        textDuvodu(l10n, 'cycle_consent_missing'),
        l10n.f9DuvodCycleConsentMissing,
      );
    });
  });

  group('D profil: pohlaví a těhotenství', () {
    Widget pole({
      required bool ukaz,
      required String? pohlavi,
      String? tehotenstvi,
    }) =>
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: PohlaviTehotenstviPole(
              ukazPohlavi: ukaz,
              ukazTehotenstvi: ukaz,
              pohlavi: pohlavi,
              tehotenstvi: tehotenstvi,
              onPohlavi: (_) {},
              onTehotenstvi: (_) {},
            ),
          ),
        );

    testWidgets('starší server ⇒ nic; jinak volitelné s vysvětlením'
        '_2026_10_25', (tester) async {
      await tester.pumpWidget(pole(ukaz: false, pohlavi: null));
      expect(find.byKey(const Key('profil_pohlavi_tehotenstvi')), findsNothing);
      await tester.pumpWidget(pole(ukaz: true, pohlavi: null));
      await _pumpuj(tester);
      expect(find.byKey(const Key('profil_pohlavi')), findsOneWidget);
      expect(find.byKey(const Key('profil_tehotenstvi')), findsOneWidget);
      expect(find.text(l10n.f9ProfilVysvetleni), findsOneWidget);
    });

    testWidgets('„muž" ⇒ těhotenství skryté a posílá se null_2026_10_25',
        (tester) async {
      await tester.pumpWidget(pole(ukaz: true, pohlavi: 'male'));
      await _pumpuj(tester);
      expect(find.byKey(const Key('profil_tehotenstvi')), findsNothing);
      expect(tehotenstviKOdeslani('male', 'pregnant'), isNull);
      expect(tehotenstviKOdeslani('female', 'pregnant'), 'pregnant');
      expect(tehotenstviKOdeslani(null, 'undisclosed'), 'undisclosed');
    });

    testWidgets('neznámá hodnota ze serveru ⇒ „Neuvedeno", ⛔ pád'
        '_2026_10_25', (tester) async {
      await tester.pumpWidget(
        pole(ukaz: true, pohlavi: 'novy_kod', tehotenstvi: 'jiny'),
      );
      await _pumpuj(tester);
      expect(find.text(l10n.f9ProfilNeuvedeno), findsNWidgets(2));
    });

    test('⛔ kalkulačka dávky pohlaví ani těhotenství nečte_2026_10_25', () {
      final nalezy = <String>[];
      final dir = Directory('lib');
      for (final f in dir.listSync(recursive: true).whereType<File>()) {
        final cesta = f.path.replaceAll(r'\', '/').toLowerCase();
        if (!cesta.endsWith('.dart')) continue;
        final davka = cesta.contains('bolus') ||
            cesta.contains('kalkula') ||
            cesta.contains('calculator') ||
            cesta.contains('iob');
        if (!davka) continue;
        final t = f.readAsStringSync();
        if (t.contains('pregnancy') ||
            t.contains("'sex'") ||
            t.contains('pohlavi')) {
          nalezy.add(f.path);
        }
      }
      expect(nalezy, isEmpty, reason: nalezy.join('\n'));
    });
  });
}
