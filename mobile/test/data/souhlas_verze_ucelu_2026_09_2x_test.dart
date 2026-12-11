/// ⚖️ UX02 (audit 2026-09-23, vlna V3, balík V3-F) — verze souhlasu PO ÚČELECH.
///
/// 🔴 NÁLEZ: server od 18. 9. 2026 posílá v `/consents/texts` u každého účelu
/// vlastní `version` (rozhodnutí majitele: verze souhlasu je per účel).
/// Appka ji ⛔ nečetla a při udělení posílala **globální** číslo
/// (`texts.version`, resp. `kConsentVersion` natvrdo). Dnes je to latentní
/// (všechny účely dědí 5), ⛔ ale při první změně textu jednoho účelu
/// (účel 6, globál 5) by server potvrzení odmítl jako zastaralé ⇒ souhlas
/// by ⛔ nešel uložit. A „rozhodnuto / zobrazeno" klíčované globální verzí
/// by nové znění účelu rovnou schovalo.
///
/// ⭐ Modelová situace ze STAV: katalog globál 5, účel `care_analytics` 6
/// ⇒ grant posílá 6.
///
/// ⭐ Zpětná kompatibilita: starší server per-účel verzi neposílá ⇒ platí
/// globální; texty nejdou načíst vůbec ⇒ `kConsentVersion` jako dosud.
///
///     cd mobile && flutter test test/data/souhlas_verze_ucelu_2026_09_2x_test.dart
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart';
import 'package:mobile/presentation/pages/consents/reconsent_page.dart';

class _MockRepo extends Mock implements ConsentsRepository {}

/// Odpověď `/consents/texts` serveru s per-účel verzí: globál 5,
/// `care_analytics` 6 (změnilo se jen jeho znění).
Map<String, dynamic> _katalogPoUcelech() => <String, dynamic>{
      'version': 5,
      'locale': 'cs',
      'available': true,
      'purposes': <String, dynamic>{
        'care_analytics': <String, dynamic>{
          'title': 'Analýza dat pro vaši péči',
          'body': 'Nové znění účelu ve verzi 6.',
          'text_hash': 'hash-v6',
          'version': 6,
        },
        'model_training': <String, dynamic>{
          'title': 'Trénink modelu (anonymně)',
          'body': 'Znění beze změny.',
          'text_hash': 'hash-mt',
          'version': 5,
        },
      },
    };

/// Starší server: per-účel `version` ⛔ neposílá (jen globální).
Map<String, dynamic> _katalogStaryServer() => <String, dynamic>{
      'version': 5,
      'locale': 'cs',
      'available': true,
      'purposes': <String, dynamic>{
        'care_analytics': <String, dynamic>{
          'title': 'Analýza dat pro vaši péči',
          'body': 'Znění ve verzi 5.',
          'text_hash': 'hash-v5',
        },
      },
    };

ConsentSnapshot _ceka(String purpose, {int granted = 5}) => ConsentSnapshot(
      states: [
        ConsentState(
          purpose: purpose,
          granted: true,
          needsReconsent: true,
          version: granted,
        ),
      ],
      stopped: const [],
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═════════════════════════════════════════════════════════════════════════
  // 1 · MODEL — verze účelu se z odpovědi serveru opravdu přečte
  // ═════════════════════════════════════════════════════════════════════════
  group('parseConsentTexts — verze po účelech', () {
    test('globál 5, účel 6 ⇒ účel nese 6, ostatní svou', () {
      final texty = parseConsentTexts(_katalogPoUcelech());

      expect(texty.version, 5);
      expect(texty.byPurpose['care_analytics']!.version, 6);
      expect(texty.verzeUcelu('care_analytics'), 6);
      expect(texty.verzeUcelu('model_training'), 5);
    });

    test('starší server bez per-účel verze ⇒ fallback na globální', () {
      final texty = parseConsentTexts(_katalogStaryServer());

      expect(texty.byPurpose['care_analytics']!.version, isNull);
      expect(texty.verzeUcelu('care_analytics'), 5);
    });

    test('nesmyslná verze účelu ⇒ nevíme (null) ⇒ globální', () {
      for (final spatna in <Object>['abc', 0, -1, true]) {
        final raw = _katalogStaryServer();
        (raw['purposes'] as Map<String, dynamic>)['care_analytics']
            ['version'] = spatna;
        final texty = parseConsentTexts(raw);
        expect(texty.byPurpose['care_analytics']!.version, isNull,
            reason: 'hodnota $spatna nesmí být verze',);
        expect(texty.verzeUcelu('care_analytics'), 5);
      }
    });

    test('texty nenačtené ⇒ nevíme nic (null)', () {
      expect(ConsentTexts.empty.verzeUcelu('care_analytics'), isNull);
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // 2 · SLUŽBA — „rozhodnuto / zobrazeno" per (účel, verze)
  // ═════════════════════════════════════════════════════════════════════════
  group('ReconsentService — klíč (účel, verze)', () {
    late _MockRepo repo;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      repo = _MockRepo();
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _ceka('care_analytics'));
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogPoUcelech()));
    });

    test('dotaz nese verzi ZOBRAZENÉHO účelu (6), ne globální (5)', () async {
      final prompt = await ReconsentService(repository: repo).check();

      expect(prompt, isNotNull);
      expect(prompt!.version, 5);
      expect(prompt.verzePolozky(prompt.items.single), 6);
    });

    test('„rozhodnuto" u globální verze 5 ⛔ neschová nové znění účelu v6',
        () async {
      final svc = ReconsentService(repository: repo);
      await svc.markDecided(5, 'care_analytics');

      expect(await svc.check(), isNotNull,
          reason: '🔴 Rozhodnutí o znění 5 schovalo znění 6, '
              'které člověk ještě neviděl.',);
    });

    test('„rozhodnuto" u verze účelu 6 ⇒ už se neptá', () async {
      final svc = ReconsentService(repository: repo);
      await svc.markDecided(6, 'care_analytics');

      expect(await svc.check(), isNull);
    });

    test('vyčerpaný GLOBÁLNÍ strop (v5) ⛔ neumlčí nové znění účelu v6',
        () async {
      var den = 0;
      DateTime hodiny() => DateTime.utc(2026, 9, 26).add(Duration(days: den));
      final svc = ReconsentService(repository: repo, now: hodiny);
      for (var i = 0; i < ReconsentService.maxPromptsPerVersion; i++) {
        await svc.markShown(5);
        den++;
      }

      expect(await svc.check(), isNotNull);
    });

    test('strop „3× a dost" platí per (účel, verze)', () async {
      var den = 0;
      DateTime hodiny() => DateTime.utc(2026, 9, 26).add(Duration(days: den));
      final svc = ReconsentService(repository: repo, now: hodiny);

      for (var i = 0; i < ReconsentService.maxPromptsPerVersion; i++) {
        final prompt = await svc.check();
        expect(prompt, isNotNull, reason: 'dotaz #${i + 1}');
        await svc.markPromptShown(prompt!);
        den++;
      }
      expect(await svc.check(), isNull);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(
          ReconsentService.shownCountKeyUcelu('care_analytics', 6),
        ),
        ReconsentService.maxPromptsPerVersion,
      );
    });

    test('⭐ zpětná kompatibilita: starý globální čítač platí, když se '
        'verze účelu rovná globální', () async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogStaryServer()));
      var den = 0;
      DateTime hodiny() => DateTime.utc(2026, 9, 26).add(Duration(days: den));
      final svc = ReconsentService(repository: repo, now: hodiny);
      for (var i = 0; i < ReconsentService.maxPromptsPerVersion; i++) {
        await svc.markShown(5);
        den++;
      }

      expect(await svc.check(), isNull);
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // 3 · OBRAZOVKA NOVÉHO ZNĚNÍ — grant posílá verzi i otisk ZOBRAZENÉHO účelu
  // ═════════════════════════════════════════════════════════════════════════
  group('ReconsentPage — grant', () {
    late _MockRepo repo;
    late ReconsentService svc;
    late ReconsentPrompt prompt;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      repo = _MockRepo();
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _ceka('care_analytics'));
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogPoUcelech()));
      when(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),).thenAnswer((_) async {});
      svc = ReconsentService(repository: repo);
      prompt = (await svc.check())!;
    });

    testWidgets('globál 5, účel 6 ⇒ grant posílá 6 a otisk textu v6',
        (tester) async {
      tester.view.physicalSize = const Size(1200, 3000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (ctx) => Center(
              child: ElevatedButton(
                onPressed: () => Navigator.of(ctx).push(
                  MaterialPageRoute<void>(
                    builder: (_) => ReconsentPage(
                      prompt: prompt,
                      repository: repo,
                      service: svc,
                    ),
                  ),
                ),
                child: const Text('dashboard'),
              ),
            ),
          ),
        ),
      ),);
      await tester.tap(find.text('dashboard'));
      await tester.pumpAndSettle();

      // Karta říká verzi TOHO účelu, ⛔ ne globální.
      expect(find.textContaining('nyní platí verze 6'), findsOneWidget);

      await tester.tap(find.text('Souhlasím s novým zněním'));
      await tester.pumpAndSettle();

      final captured = verify(() => repo.grant(
            captureAny(),
            version: captureAny(named: 'version'),
            locale: captureAny(named: 'locale'),
            textHash: captureAny(named: 'textHash'),
          ),).captured;
      expect(captured, ['care_analytics', '6', 'cs', 'hash-v6']);

      // „Rozhodnuto" se zapsalo pod verzi ÚČELU.
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getStringList(ReconsentService.decidedKey(6)),
        contains('care_analytics'),
      );
      await tester.pumpAndSettle(const Duration(seconds: 5));
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // 4 · OBRAZOVKA SOUHLASŮ — přepínač posílá verzi účelu, ⛔ ne konstantu
  // ═════════════════════════════════════════════════════════════════════════
  group('ConsentsPage — grant', () {
    late _MockRepo repo;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      repo = _MockRepo();
      when(() => repo.getSnapshot()).thenAnswer(
        (_) async => const ConsentSnapshot(
          states: [ConsentState(purpose: 'care_analytics', granted: false)],
          stopped: [],
        ),
      );
      when(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),).thenAnswer((_) async {});
      await GetIt.I.reset();
      GetIt.I.registerSingleton<ConsentsRepository>(repo);
    });

    tearDown(() async {
      await GetIt.I.reset();
    });

    Future<List<dynamic>> zapniPeci(WidgetTester t) async {
      await t.pumpWidget(const MaterialApp(home: ConsentsPage()));
      await t.pumpAndSettle();
      final popisek = find.text('Analýza dat pro vaši péči');
      expect(popisek, findsOneWidget);
      await t.tap(find.ancestor(
        of: popisek,
        matching: find.byType(SwitchListTile),
      ),);
      await t.pumpAndSettle();
      return verify(() => repo.grant(
            captureAny(),
            version: captureAny(named: 'version'),
            locale: any(named: 'locale'),
            textHash: captureAny(named: 'textHash'),
          ),).captured;
    }

    testWidgets('server s per-účel verzí ⇒ posílá 6 (bez otisku)', (t) async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogPoUcelech()));

      // ⚠️ Otisk ⛔ ne: obrazovka ukazuje vlastní popisek, ⛔ ne právní text.
      expect(await zapniPeci(t), ['care_analytics', '6', null]);
    });

    testWidgets('starší server bez per-účel verze ⇒ globální 5', (t) async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogStaryServer()));

      expect(await zapniPeci(t), ['care_analytics', '5', null]);
    });

    testWidgets('texty nejdou načíst ⇒ kConsentVersion jako dosud',
        (t) async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenThrow(Exception('offline'));

      expect(await zapniPeci(t), ['care_analytics', kConsentVersion, null]);
    });
  });
}
