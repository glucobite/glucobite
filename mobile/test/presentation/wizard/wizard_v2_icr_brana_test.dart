// 🔴 KONEC TICHÉHO PRŮCHODU U ICR — vědomé potvrzení + brána kroku.
//
// ## Co se 22. 9. 2026 napravuje
//
// 1. 9. 2026 se zrušila předvybraná volba („počítat automaticky z dat"),
// takže výchozí stav je `undecided` a následek je napsaný na obrazovce.
// ⛔ **Jenže se jím dalo projít.** „Další" fungovalo i ve stavu, kdy si
// člověk nevybral vůbec nic, a text o následku byl jen poznámka —
// ⛔ **nic, co by se dalo odklepnout, a tedy nic, co by se dalo tvrdit.**
//
// ⭐⭐ *Přečíst si následek a potvrdit ho jsou dvě různé věci. Jen to druhé
// je rozhodnutí.*
//
// ## Co tenhle test zamyká
//
//   1. **Pravidlo** ([vyhodnotIcrBranu]) — kdy je člověk „rozhodnutý".
//      ⭐ Čistá funkce, měří se bez plátna, takže pojistka drží PRAVIDLO,
//      ⛔ ne polohu klikátek.
//   2. **Zaškrtnutí** se ukáže u „teď ji nemám" a ⛔ nikde jinde.
//   3. **Brána v shellu** — „Další" ANI „Dokončit teď" nepustí dál, dokud
//      si člověk nevybere. ⚠️ Tohle je ta část, kterou by komentář
//      neuspokojil: měří se skutečný průchod wizardem.
//   4. ⭐ **Brána jde splnit dvěma klepnutími** — jinak by to nebyla brána,
//      ale past. ⛔ Nic k tomu netřeba: žádná síť, žádné oprávnění.
//
// ⚠️ ICR ZŮSTÁVÁ NEPOVINNÉ — krok je dál `optional` a hodnotu nikdo
// vyplnit nemusí. Vynucuje se ROZHODNUTÍ, ⛔ ne hodnota.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_icr_brana_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/profile_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_v2_page.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

class _MockAppSettingsSyncService extends Mock
    implements AppSettingsSyncService {}

/// Krok připojení CGM točí spinner „čekáme na první hodnotu", takže
/// `pumpAndSettle` by nikdy nedosedl.
Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 350));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ───────────────────────────────────────────── 1) PRAVIDLO (bez plátna)

  group('⭐ pravidlo: kdy je člověk u ICR ROZHODNUTÝ', () {
    test('⛔ nevybráno ⇒ nepouštět', () {
      expect(
        vyhodnotIcrBranu(volba: 'undecided', hodnota: '', potvrzeno: false),
        IcrBrana.vyberteMoznost,
      );
      // 🪤 Zaškrtnuté potvrzení samo o sobě volbu ⛔ NENAHRAZUJE.
      expect(
        vyhodnotIcrBranu(volba: 'undecided', hodnota: '', potvrzeno: true),
        IcrBrana.vyberteMoznost,
        reason: '⛔ Potvrzení bez volby není volba.',
      );
    });

    test('⛔ neznámá volba se chová jako NEVÍME, ⛔ ne jako v pořádku', () {
      expect(
        vyhodnotIcrBranu(volba: 'automaticky', hodnota: '', potvrzeno: true),
        IcrBrana.vyberteMoznost,
        reason: '🪤 Kdyby někdo přidal čtvrtý stav, ⛔ nesmí projít tiše.',
      );
    });

    test('„mám od lékaře" + prázdné pole ⇒ ⛔ nepouštět', () {
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: '', potvrzeno: false),
        IcrBrana.zadejteHodnotu,
        reason: '🔴 Tohle je druhý tichý průchod: volba vybraná, '
            'hodnota nikde ⇒ na server jde `icr: null` úplně stejně.',
      );
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: '   ', potvrzeno: true),
        IcrBrana.zadejteHodnotu,
      );
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: 'deset',
            potvrzeno: false,),
        IcrBrana.zadejteHodnotu,
      );
    });

    test('⛔ nula a záporné ICR ⛔ neprojdou', () {
      // „0 g sacharidů na jednotku" není hodnota, je to překlep — a dělit
      // nulou se v kalkulačce nikomu nechce.
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: '0', potvrzeno: false),
        IcrBrana.zadejteHodnotu,
      );
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: '-8', potvrzeno: false),
        IcrBrana.zadejteHodnotu,
      );
    });

    test('✅ vyplněná hodnota pustí — i s ČESKOU desetinnou čárkou', () {
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: '10', potvrzeno: false),
        IcrBrana.pustit,
      );
      expect(
        vyhodnotIcrBranu(volba: 'fromDoctor', hodnota: '12,5',
            potvrzeno: false,),
        IcrBrana.pustit,
        reason: '🪤 Česká klávesnice dává čárku. Kdo ji nepřeloží, '
            'zablokuje člověka nad správně vyplněným polem.',
      );
    });

    test('🔴 „teď ji nemám" pustí AŽ po vědomém potvrzení', () {
      expect(
        vyhodnotIcrBranu(volba: 'notNow', hodnota: '', potvrzeno: false),
        IcrBrana.potvrdteRozumim,
        reason: '🔴🔴 TOHLE je celá změna: samo vybrání „nemám" ⛔ nestačí, '
            'protože to člověk může udělat, aniž by četl, co to znamená.',
      );
      expect(
        vyhodnotIcrBranu(volba: 'notNow', hodnota: '', potvrzeno: true),
        IcrBrana.pustit,
      );
    });
  });

  // ───────────────────────────────────────── 2) + 3) + 4) SKUTEČNÝ WIZARD

  final getIt = GetIt.instance;
  late MockUserSettingsService settings;

  void put<T extends Object>(T instance) {
    if (getIt.isRegistered<T>()) getIt.unregister<T>();
    getIt.registerSingleton<T>(instance);
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    settings = createMockUserSettingsService();

    final notifier = _MockAppSettingsNotifier();
    when(() => notifier.setLocale(any())).thenAnswer((_) async {});
    final profile = _MockProfileRepository();
    when(() => profile.getProfile()).thenAnswer((_) async => null);
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
    final sync = _MockAppSettingsSyncService();
    when(() => sync.pull(onlyMissing: any(named: 'onlyMissing')))
        .thenAnswer((_) async => 0);

    put<UserSettingsService>(settings);
    put<AppSettingsNotifier>(notifier);
    put<ProfileRepository>(profile);
    put<AppSettingsSyncService>(sync);
    put<LibreLinkUpService>(LibreLinkUpService());
  });

  setUpAll(() => registerFallbackValue(<String, dynamic>{}));

  tearDown(() {
    for (final unregister in <void Function()>[
      () => getIt.unregister<UserSettingsService>(),
      () => getIt.unregister<AppSettingsNotifier>(),
      () => getIt.unregister<ProfileRepository>(),
      () => getIt.unregister<AppSettingsSyncService>(),
      () => getIt.unregister<LibreLinkUpService>(),
    ]) {
      unregister();
    }
  });

  /// Minimální router — `_finish()` bez něj spadne na „No GoRouter found".
  /// ⭐ Cíl `dashboard` je tu proto, aby šlo poznat PROPUŠTĚNÍ od zablokování.
  Widget app() {
    final router = GoRouter(
      routes: [
        GoRoute(path: '/', builder: (_, __) => const WizardV2Page()),
        GoRoute(
          path: '/dashboard',
          name: 'dashboard',
          builder: (_, __) => const Scaffold(body: Text('PŘEHLED')),
        ),
      ],
    );
    return MaterialApp.router(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      routerConfig: router,
    );
  }

  /// Doklepe se na krok Profil. ⚠️ Kroky baterie/Nerušit se v testu
  /// neukazují (nejsme na Androidu), Čím léčím hypo taky ne
  /// (`RescueCatalogService` není registrovaná).
  Future<void> dojdiNaProfil(WidgetTester tester) async {
    await tester.pumpWidget(app());
    await _settle(tester);
    for (var i = 0; i < 20; i++) {
      if (find.text('Váš profil').evaluate().isNotEmpty) return;
      await tester.tap(find.text('Další'));
      await _settle(tester);
    }
    fail('⛔ Krok Profil se v průvodci vůbec neobjevil.');
  }

  Future<void> klepni(WidgetTester tester, Finder finder) async {
    await tester.ensureVisible(finder);
    await _settle(tester);
    await tester.tap(finder);
    await _settle(tester);
  }

  /// 🪤 Hláška brány je plovoucí `SnackBar` DOLE — přesně tam, kde jsou
  /// „Další" a „Dokončit teď". Kdyby se nenechala zmizet, další klepnutí
  /// by trefilo ji a test by prošel z úplně jiného důvodu, než tvrdí.
  Future<void> pockejNezHlaskaZmizi(WidgetTester tester) async {
    await tester.pump(const Duration(seconds: 6));
    await _settle(tester);
    expect(find.byKey(const Key('wizard_brana_kroku')), findsNothing);
  }

  testWidgets('🔴 nerozhodnuté ICR ⛔ NEPUSTÍ „Další"', (tester) async {
    await dojdiNaProfil(tester);

    // ⭐ Výchozí stav: ani jedna volba. Zaškrtnutí tu JEŠTĚ být nesmí —
    // potvrzovat se dá jen to, co je nad tím napsané.
    expect(find.byKey(const Key('wizard_profile_icr_choose')), findsOneWidget);
    expect(find.byKey(const Key('wizard_profile_icr_ack')), findsNothing);

    await tester.tap(find.text('Další'));
    await _settle(tester);

    expect(
      find.text('Váš profil'),
      findsWidgets,
      reason: '🔴 Tohle je ten tichý průchod, který měl zmizet.',
    );
    expect(
      find.byKey(const Key('wizard_brana_kroku')),
      findsOneWidget,
      reason: '⭐ Brána bez vysvětlení je porucha, ⛔ ne ochrana.',
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('🔴 nerozhodnuté ICR ⛔ NEPUSTÍ ani „Dokončit teď"',
      (tester) async {
    // ⚠️ Vlastní test, ⛔ ne pokračování předchozího: zkratka se musí
    // zkusit jako PRVNÍ klepnutí, dokud dole nevisí hláška od „Další".
    await dojdiNaProfil(tester);

    await tester.tap(find.text('Dokončit teď'));
    await _settle(tester);

    expect(
      find.text('PŘEHLED'),
      findsNothing,
      reason: '🔴 Zkratka mimo bránu je obcházka brány.',
    );
    verifyNever(() => settings.setWizardCompleted(true));
    expect(find.byKey(const Key('wizard_brana_kroku')), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('🔴 „teď ji nemám" BEZ zaškrtnutí ⛔ pořád nepustí',
      (tester) async {
    await dojdiNaProfil(tester);
    await klepni(tester, find.byKey(const Key('wizard_profile_icr_not_now')));

    // Teď už je co potvrdit — a je to vidět.
    expect(find.byKey(const Key('wizard_profile_icr_ack')), findsOneWidget);
    expect(
      find.text('Rozumím, že mi aplikace dávku na jídlo nespočítá.'),
      findsOneWidget,
    );

    await tester.tap(find.text('Další'));
    await _settle(tester);
    expect(
      find.text('Váš profil'),
      findsWidgets,
      reason: '🔴🔴 Vybrat „nemám" umí i ten, kdo to nečetl. '
          'Potvrzení je to jediné, co se dá tvrdit.',
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('⭐ po zaškrtnutí brána PUSTÍ — dvě klepnutí, ⛔ nic víc',
      (tester) async {
    await dojdiNaProfil(tester);
    await klepni(tester, find.byKey(const Key('wizard_profile_icr_not_now')));
    await klepni(tester, find.byKey(const Key('wizard_profile_icr_ack')));

    await tester.tap(find.text('Další'));
    await _settle(tester);

    expect(
      find.text('Váš profil'),
      findsNothing,
      reason: '⭐ Brána, kterou nejde splnit, ⛔ není brána, ale past. '
          'Splní se offline, bez oprávnění, dvěma klepnutími.',
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('⭐ vyplněné ICR pustí taky (hodnotu nikdo vynutit nemusí)',
      (tester) async {
    await dojdiNaProfil(tester);
    await klepni(tester, find.byKey(const Key('wizard_profile_icr_have')));

    // Volba vybraná, pole prázdné ⇒ ⛔ pořád nerozhodnuto.
    await tester.tap(find.text('Další'));
    await _settle(tester);
    expect(find.text('Váš profil'), findsWidgets);
    await pockejNezHlaskaZmizi(tester);

    final pole = find.byKey(const Key('wizard_profile_icr'));
    await tester.ensureVisible(pole);
    await tester.enterText(pole, '12');
    await _settle(tester);

    await tester.tap(find.text('Další'));
    await _settle(tester);
    expect(find.text('Váš profil'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('⚠️ ICR zůstává NEPOVINNÉ — únikový východ PŘED profilem drží',
      (tester) async {
    // 🪤 Kdyby se brána omylem vztáhla na celý průvodce, zablokovala by
    // i „Dokončit teď" na krocích, které s ICR nemají nic společného.
    await tester.pumpWidget(app());
    await _settle(tester);
    for (var i = 0; i < 20; i++) {
      if (find.text('Dokončit teď').evaluate().isNotEmpty) break;
      await tester.tap(find.text('Další'));
      await _settle(tester);
    }
    expect(find.text('Váš profil'), findsNothing,
        reason: '⛔ Test musí skončit PŘED profilem, jinak neměří nic.',);

    await tester.tap(find.text('Dokončit teď'));
    await _settle(tester);
    verify(() => settings.setWizardCompleted(true)).called(1);
    expect(find.text('PŘEHLED'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('⚠️ krok je DÁL nepovinný — brána vynucuje volbu, ⛔ ne hodnotu', () {
    expect(const ProfileStep().optional, isTrue);
  });
}
