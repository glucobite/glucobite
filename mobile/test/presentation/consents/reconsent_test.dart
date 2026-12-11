import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/presentation/pages/consents/reconsent_page.dart';

/// Re-consent (D-01, 2026-08).
///
/// Hlídá čtyři věci, které se u souhlasů NESMÍ pokazit:
///   1. `needs_reconsent = true`  → uživatel se dozví, že se znění změnilo.
///   2. `needs_reconsent = false` → nikdo ho neotravuje.
///   3. odmítnutí (odvolání)      → jde pokračovat a pro tu verzi je klid.
///   4. server nedostupný         → NIC se neblokuje (fail-open).
///
///     cd mobile && flutter test test/presentation/consents/reconsent_test.dart
class MockConsentsRepository extends Mock implements ConsentsRepository {}

ConsentTexts _texts({int version = 3}) => ConsentTexts(
      version: version,
      locale: 'cs',
      byPurpose: const {
        'care_analytics': ConsentTextEntry(
          purpose: 'care_analytics',
          title: 'Zpracování dat pro péči',
          body: 'Nové znění souhlasu ze serveru.',
          textHash: 'hash-care',
        ),
      },
    );

/// 🪤 19. 9. 2026: `ReconsentService.check()` volá `getSnapshot()` místo
/// `getStates()` — přináší i blok `lhuta` ze **stejného volání**.
/// ⇒ Mocky tu vracejí `ConsentSnapshot`, ⛔ ne holý seznam.
ConsentSnapshot _snapshot(
  List<ConsentState> states, {
  LhutaObnoveni lhuta = const LhutaObnoveni(),
}) =>
    ConsentSnapshot(states: states, stopped: const [], lhuta: lhuta);

ConsentSnapshot _statesNeedingReconsent({
  LhutaObnoveni lhuta = const LhutaObnoveni(),
}) =>
    _snapshot(
      const [
        ConsentState(
          purpose: 'care_analytics',
          granted: true,
          needsReconsent: true,
          version: 2,
        ),
        ConsentState(purpose: 'model_training', granted: false),
      ],
      lhuta: lhuta,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockConsentsRepository repo;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    repo = MockConsentsRepository();
    when(() => repo.grant(
          any(),
          version: any(named: 'version'),
          locale: any(named: 'locale'),
          textHash: any(named: 'textHash'),
        ),).thenAnswer((_) async {});
    when(() => repo.revoke(any())).thenAnswer((_) async {});
  });

  ReconsentService service({DateTime Function()? now}) =>
      ReconsentService(repository: repo, now: now);

  group('ReconsentService.check', () {
    test('needs_reconsent=true → vrátí dotaz s textem ze SERVERU', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());

      final prompt = await service().check();

      expect(prompt, isNotNull);
      expect(prompt!.version, 3);
      expect(prompt.items, hasLength(1));
      expect(prompt.items.single.purpose, 'care_analytics');
      // Text musí být ten serverový, ne kopie z appky.
      expect(prompt.items.single.text.body, 'Nové znění souhlasu ze serveru.');
      expect(prompt.items.single.grantedVersion, 2);
    });

    test('needs_reconsent=false → nic (a texty se ani netahají)', () async {
      when(() => repo.getSnapshot()).thenAnswer((_) async => _snapshot(const [
            ConsentState(
                purpose: 'care_analytics', granted: true, version: 3,),
            ConsentState(purpose: 'model_training', granted: false),
          ],),);
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());

      expect(await service().check(), isNull);
      verifyNever(() => repo.getTexts(locale: any(named: 'locale')));
    });

    test('server nedostupný → null a NIC se neblokuje', () async {
      when(() => repo.getSnapshot()).thenThrow(Exception('offline'));

      expect(await service().check(), isNull);
      verifyNever(() => repo.getTexts(locale: any(named: 'locale')));
    });

    test('texty ze serveru nedostupné → radši se neptáme', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenThrow(Exception('offline'));

      expect(await service().check(), isNull);
    });

    test('server texty nemá (available=false) → neptáme se', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => ConsentTexts.empty);

      expect(await service().check(), isNull);
    });

    test('už rozhodnutý účel se pro tu verzi znovu nenabídne', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());

      final svc = service();
      await svc.markDecided(3, 'care_analytics');

      expect(await svc.check(), isNull);
    });

    test('frekvenční strop: po 3 zobrazeních už mlčí', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());

      // Čas se posouvá o den, ať nepřekáží minimální odstup mezi dotazy.
      var day = 0;
      DateTime clock() => DateTime.utc(2026, 8, 4).add(Duration(days: day));
      final svc = service(now: clock);

      for (var i = 0; i < ReconsentService.maxPromptsPerVersion; i++) {
        expect(await svc.check(), isNotNull, reason: 'dotaz #${i + 1}');
        await svc.markShown(3);
        day++;
      }
      expect(await svc.check(), isNull);
    });

    test('userInitiated ignoruje strop i „už rozhodnuto"', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());

      final svc = service(now: () => DateTime.utc(2026, 8, 4, 12));
      await svc.markDecided(3, 'care_analytics');
      for (var i = 0; i < ReconsentService.maxPromptsPerVersion; i++) {
        await svc.markShown(3);
      }

      expect(await svc.check(), isNull);
      expect(await svc.check(userInitiated: true), isNotNull);
    });

    test('krátce po zobrazení se neptá znovu (odstup)', () async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());

      final svc = service(now: () => DateTime.utc(2026, 8, 4, 12));
      expect(await svc.check(), isNotNull);
      await svc.markShown(3);
      expect(await svc.check(), isNull);
    });
  });

  group('ReconsentPage', () {
    late ReconsentService svc;
    late ReconsentPrompt prompt;

    setUp(() async {
      when(() => repo.getSnapshot())
          .thenAnswer((_) async => _statesNeedingReconsent());
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => _texts());
      svc = service();
      prompt = (await svc.check())!;
    });

    Future<void> open(WidgetTester tester) async {
      // Velké plátno — obrazovka je textová a na 600px by se tlačítka nevešla.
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
                    builder: (_) =>
                        ReconsentPage(prompt: prompt, repository: repo, service: svc),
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
    }

    testWidgets('ukáže nové znění ze serveru', (tester) async {
      await open(tester);

      expect(find.text('Souhlasy se změnily'), findsOneWidget);
      expect(find.text('Zpracování dat pro péči'), findsOneWidget);
      expect(find.text('Nové znění souhlasu ze serveru.'), findsOneWidget);
      expect(find.text('Souhlasím s novým zněním'), findsOneWidget);
      expect(find.text('Odvolat souhlas'), findsOneWidget);
      expect(find.text('Rozhodnu se později'), findsOneWidget);
    });

    testWidgets('souhlas pošle verzi i otisk textu ze serveru', (tester) async {
      await open(tester);
      await tester.tap(find.text('Souhlasím s novým zněním'));
      await tester.pumpAndSettle();

      final captured = verify(() => repo.grant(
            captureAny(),
            version: captureAny(named: 'version'),
            locale: captureAny(named: 'locale'),
            textHash: captureAny(named: 'textHash'),
          ),).captured;
      expect(captured, ['care_analytics', '3', 'cs', 'hash-care']);
      // Vyřízeno → obrazovka se zavře, uživatel je zpátky v appce.
      expect(find.text('dashboard'), findsOneWidget);
      // Nech dojet SnackBar (jinak zůstane viset timer po konci testu).
      await tester.pumpAndSettle(const Duration(seconds: 5));
    });

    testWidgets('ODMÍTNUTÍ: odvolá souhlas, jde pokračovat a už se neptá',
        (tester) async {
      await open(tester);
      await tester.tap(find.text('Odvolat souhlas'));
      await tester.pumpAndSettle();

      // ⚖️ 19. 9. 2026 — PŘIBYL KROK, A JE TO ZÁMĚR.
      //
      // Odvolání teď u KAŽDÉHO účelu nejdřív ukáže, co tím člověk vypne
      // (`zeptejSeNaOdvolani`). Do dneška se dialog objevil ⛔ jen
      // u senzorů a zbylých pět přepínačů se vypínalo **tiše**.
      //
      // ⭐⭐ *Souhlas jde odvolat jedním klepnutím. ⇒ Aspoň jednou větou
      // musí být vidět, co to klepnutí udělá.*
      //
      // 🪤 A hlavně: dialog je i TADY, na obrazovce nového znění. Přesně
      // kvůli tomu vznikl 15. 9. `odvolani_s_potvrzenim.dart` —
      // ⭐⭐ *novou kontrolu dáváš tam, kde věc VZNIKÁ*, ⛔ ne jen na jedné
      // z obrazovek, které ji volají.
      //
      // ⛔ Tenhle blok ⛔ nemazat kvůli „zjednodušení testu": bez něj by
      // šlo dialog odstranit a test by pořád svítil zeleně.
      expect(
        find.byKey(const Key('odvolani_obecny_dialog')),
        findsOneWidget,
        reason: '⛔ Odvolání proběhlo TIŠE — člověk se nedozvěděl, co ztratí.',
      );
      verifyNever(() => repo.revoke(any()));
      await tester.tap(find.byKey(const Key('odvolani_obecny_potvrdit')));
      await tester.pumpAndSettle();

      verify(() => repo.revoke('care_analytics')).called(1);
      verifyNever(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),);
      // Appka pokračuje dál (obrazovka se zavřela, nic není zablokované).
      expect(find.text('dashboard'), findsOneWidget);

      // A pro tuhle verzi je klid — i kdyby server pořád tvrdil opak.
      expect(await svc.check(), isNull);
      await tester.pumpAndSettle(const Duration(seconds: 5));
    });

    testWidgets('neúspěšné uložení nechá volbu otevřenou', (tester) async {
      when(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),).thenThrow(Exception('offline'));

      await open(tester);
      await tester.tap(find.text('Souhlasím s novým zněním'));
      await tester.pumpAndSettle();

      // Karta zůstává, obrazovka se nezavřela, nic se netváří jako uložené.
      expect(find.text('Souhlasím s novým zněním'), findsOneWidget);
      expect(find.textContaining('nepodařilo uložit'), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 5));
      expect(await svc.check(), isNotNull);
    });

    testWidgets('„Rozhodnu se později" zavře obrazovku bez zápisu',
        (tester) async {
      await open(tester);
      await tester.tap(find.text('Rozhodnu se později'));
      await tester.pumpAndSettle();

      expect(find.text('dashboard'), findsOneWidget);
      verifyNever(() => repo.revoke(any()));
      verifyNever(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),);
    });
  });
}
