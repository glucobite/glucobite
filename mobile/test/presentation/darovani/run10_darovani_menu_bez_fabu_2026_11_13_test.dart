// ════════════════════════════════════════════════════════════════════════
// ⭐ RUN10 (13. 11. 2026) — darování dat: Menu, „+" a slovo „NÁVRH".
//
// 🗣️ Majitel doslova: „darovani dat dal z nastaveni dolu do Menu at je
// rychleji a snadneji nalezitelne -> a pak behem toho prochazeni pruvodce ->
// tlacitka jsou v nekterych krocich zakryta tim plus uprostred -> prosim to
// opravme a smaz vsude to ze jsou to navrhy".
//
// Hlídá:
//   1. Menu má řádek „Darovat data pro výzkum" a ťuknutí vede na /donation.
//   2. Na obrazovkách darování (`/donation…`, i podstránky přes
//      `Navigator.push`) shell plovoucí „+" NEUKAZUJE; jinde ano.
//      Projde se celý průvodce (7 kroků) — tlačítka dole jsou klepnutelná
//      a „+" nikde.
//   3. Router a `MainScaffold` jsou na to napojené (zdroják).
//   4. Texty darování v cs / en / sk bez „NÁVRH" / „DRAFT" / „advokát".
//
// Dnes spadne (Menu řádek nemá, `bezFabuNaCeste` neexistuje, arb má
// „NÁVRH") → po opravě projde.
//
//     cd mobile && flutter test test/presentation/darovani/run10_darovani_menu_bez_fabu_2026_11_13_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/cgm_bez_senzoru.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_pruvodce_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';
import 'package:mobile/presentation/pages/menu/menu_page.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockAuth extends Mock implements AuthRepository {}

const _fabKey = ValueKey<String>('test_fab');

const _stav = DonationStatus(
  available: true,
  reasonCode: 'ok',
  recipients: [DonationRecipient(label: 'hlavni', fingerprint: 'ab12 cd34')],
  catalog: [
    DonationCategory(key: 'glucose', defaultOn: true, risk: DonationRisk.stredni),
    DonationCategory(key: 'insulin', defaultOn: true, risk: DonationRisk.nizke),
  ],
);

class _Api extends DonationApiClient {
  _Api() : super(dio: Dio());

  @override
  Future<DonationStatus> getStatus() async => _stav;

  @override
  Future<DonationPreview> preview({
    Map<String, bool>? categories,
    int? intervalDays,
  }) async =>
      const DonationPreview(counts: {'entries.json': 288}, previewText: 'X');

  @override
  Future<DonationEnableResult> enable({
    required Map<String, bool> categories,
    required int intervalDays,
    required String consentVersion,
  }) async =>
      const DonationEnableResult(
        enabled: true,
        donorId: 'd-1',
        revocationCode: 'ABCD-EFGH-IJKL',
      );
}

class _Souhlasy extends ConsentsRepository {
  _Souhlasy() : super(apiClient: ConsentsApiClient(dio: Dio()));

  @override
  Future<ConsentTexts> getTexts({String locale = 'cs'}) async =>
      const ConsentTexts(
        version: 5,
        locale: 'cs',
        byPurpose: {
          'data_donation': ConsentTextEntry(
            purpose: 'data_donation',
            title: 'Darování dat',
            body: 'TEXT SOUHLASU',
            textHash: 'hash-1',
            version: 5,
          ),
        },
      );

  @override
  Future<void> grant(
    String purpose, {
    required String version,
    String? locale,
    String? textHash,
  }) async {}
}

class _Uloziste extends OdvolaciKodUloziste {
  String? ulozeno;

  @override
  Future<bool> uloz(String kod) async {
    ulozeno = kod;
    return true;
  }

  @override
  Future<bool> jeUlozen() async => ulozeno != null;
  @override
  Future<void> smaz() async {}
}

Future<void> _pumpuj(WidgetTester tester) async {
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 30));
  }
}

/// Napodobenina shellu `MainScaffold`: lišta 64 px + FAB 62 px
/// `centerDocked`; FAB se řídí STEJNOU funkcí jako router
/// (`bezFabuNaCeste(state.uri.path)`).
GoRouter _router() => GoRouter(
      initialLocation: '/menu',
      routes: [
        StatefulShellRoute.indexedStack(
          builder: (context, state, shell) => Scaffold(
            body: shell,
            floatingActionButton: bezFabuNaCeste(state.uri.path)
                ? null
                : const SizedBox(key: _fabKey, width: 62, height: 62),
            floatingActionButtonLocation:
                FloatingActionButtonLocation.centerDocked,
            bottomNavigationBar: const SizedBox(height: 64),
          ),
          branches: [
            StatefulShellBranch(
              routes: [
                GoRoute(path: '/menu', builder: (_, __) => const MenuPage()),
                GoRoute(
                  path: '/donation',
                  builder: (context, __) => Scaffold(
                    body: Center(
                      child: TextButton(
                        onPressed: () => context.push('/donation/pruvodce'),
                        child: const Text('DAROVANI_STRANKA'),
                      ),
                    ),
                  ),
                ),
                GoRoute(
                  path: '/donation/pruvodce',
                  builder: (_, __) => DarovaniPruvodcePage(
                    api: _Api(),
                    souhlasy: _Souhlasy(),
                    uloziste: _Uloziste(),
                    sdilejText: (_, __) async {},
                  ),
                ),
              ],
            ),
          ],
        ),
      ],
    );

Widget _app(GoRouter router) => MaterialApp.router(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      routerConfig: router,
    );

void main() {
  final l10n = lookupAppLocalizations(const Locale('cs'));

  setUp(() async {
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AuthRepository>(_MockAuth());
    GetIt.instance
        .registerSingleton<UserSettingsService>(createMockUserSettingsService());
  });
  tearDown(() => GetIt.instance.reset());

  test('run10_cesty_bez_fabu_jen_darovani_2026_11_13', () {
    expect(bezFabuNaCeste('/donation'), isTrue);
    expect(bezFabuNaCeste('/donation/pruvodce'), isTrue);
    for (final c in ['/menu', '/settings', '/dashboard', '/donations', '/']) {
      expect(bezFabuNaCeste(c), isFalse, reason: c);
    }
  });

  testWidgets('run10_menu_ma_darovani_a_vede_na_donation_2026_11_13',
      (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 2400));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(_app(_router()));
    await tester.pumpAndSettle();

    // Na Menu „+" je (kontrola, že napodobenina shellu FAB vůbec ukazuje).
    expect(find.byKey(_fabKey), findsOneWidget);
    final radek = find.byKey(const ValueKey<String>('menu_donation'));
    expect(radek, findsOneWidget);
    expect(
      find.descendant(of: radek, matching: find.text(l10n.f9DlazdiceNazev)),
      findsOneWidget,
    );
    await tester.tap(radek);
    await tester.pumpAndSettle();
    expect(find.text('DAROVANI_STRANKA'), findsOneWidget);
    expect(find.byKey(_fabKey), findsNothing, reason: 'darování bez „+"');
  });

  testWidgets('run10_pruvodce_vsechny_kroky_bez_fabu_2026_11_13',
      (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.reset);
    final router = _router();
    await tester.pumpWidget(_app(router));
    await _pumpuj(tester);
    router.push('/donation');
    await _pumpuj(tester);
    await tester.tap(find.text('DAROVANI_STRANKA'));
    await _pumpuj(tester);

    Future<void> klepni(String klic) async {
      final f = find.byKey(Key(klic));
      expect(f.hitTestable(), findsOneWidget, reason: '$klic klepnutelné');
      expect(find.byKey(_fabKey), findsNothing, reason: 'krok s $klic');
      await tester.tap(f);
      await _pumpuj(tester);
    }

    // Kroky 1–4: Pokračovat (a od kroku 2 i Zpět).
    await klepni('f9_dale'); // → kategorie
    expect(find.byKey(const Key('f9_zpet')).hitTestable(), findsOneWidget);
    await klepni('f9_dale'); // → interval
    await klepni('f9_dale'); // → náhled
    await klepni('f9_dale'); // → souhlas
    for (final k in ['f9_chk_souhlas', 'f9_chk_dospely']) {
      final f = find.byKey(Key(k));
      await tester.ensureVisible(f);
      await tester.tap(f);
      await _pumpuj(tester);
    }
    await klepni('f9_zapnout'); // → odvolací kód
    await klepni('f9_dale'); // → hotovo
    expect(find.byKey(const Key('f9_zavrit')).hitTestable(), findsOneWidget);
    expect(
      find.byKey(const Key('f9_vytvorit_hned')).hitTestable(),
      findsOneWidget,
    );
    expect(find.byKey(_fabKey), findsNothing);
  });

  test('run10_router_a_shell_napojene_na_bez_fabu_2026_11_13', () {
    final router =
        File('lib/core/router/app_router.dart').readAsStringSync();
    expect(router.contains('bezFabu: bezFabuNaCeste(state.uri.path)'), isTrue);
    final shell =
        File('lib/presentation/widgets/main_scaffold.dart').readAsStringSync();
    expect(shell.contains('floatingActionButton: widget.bezFabu'), isTrue);
    // Odkaz v Nastavení zůstává.
    final nastaveni = File('lib/presentation/pages/settings/settings_page.dart')
        .readAsStringSync();
    expect(nastaveni.contains("context.push('/donation')"), isTrue);
  });

  // ⭐ RUN10 (13. 11. 2026, koordinátor): pruh „není přihlášený žádný
  // senzor" radil „Nastavení → Senzory", v Nastavení ale senzor není —
  // skutečná cesta je Menu → Senzor.
  test('run10_cesta_k_senzoru_menu_senzor_2026_11_13', () {
    for (final nedavna in [true, false]) {
      final t = textPruhuBezSenzoru(
        zdroje: 'Libre ani Dexcom',
        nedavnaData: nedavna,
      );
      expect(t, contains('Menu → Senzor'));
      expect(t, isNot(contains('Nastavení → Senzory')));
    }
    for (final f in [
      'lib/l10n/app_cs.arb',
      'lib/l10n/app_en.arb',
      'lib/l10n/app_sk.arb',
      'lib/presentation/pages/dashboard/dashboard_bloc.dart',
    ]) {
      // Jen texty (komentáře v kódu mohou zmiňovat starou cestu).
      final src = File(f)
          .readAsLinesSync()
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');
      for (final spatne in [
        "'Nastavení → Senzory",
        'v Nastavení → Senzory',
        'Settings → Sensors',
        'Nastaveniach → Senzory',
        'se: Nastavení → Senzory',
        '(Nastavení → Senzory)\'',
      ]) {
        expect(src.contains(spatne), isFalse, reason: '$f: $spatne');
      }
    }
  });

  test('run10_texty_darovani_bez_navrh_2026_11_13', () {
    for (final jazyk in ['cs', 'en', 'sk']) {
      final arb = jsonDecode(
        File('lib/l10n/app_$jazyk.arb').readAsStringSync(),
      ) as Map<String, dynamic>;
      // Cesty v textech = skutečná místa v appce (Menu).
      expect(arb['f9HotovoText'] as String, contains('Menu →'), reason: jazyk);
      expect(arb['dashboardEmptySubtitle'] as String, contains('Menu →'),
          reason: jazyk,);
      for (final e in arb.entries) {
        if (!e.key.startsWith('f9') || e.value is! String) continue;
        final t = e.value as String;
        for (final slovo in ['NÁVRH', 'DRAFT', 'Draft', 'advokát', 'lawyer']) {
          expect(t.contains(slovo), isFalse, reason: '$jazyk ${e.key}: $t');
        }
      }
    }
  });
}
