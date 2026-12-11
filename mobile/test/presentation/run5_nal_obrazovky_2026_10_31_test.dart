/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL (31. 10. 2026) — obrazovky: N5 (Léčba hypo ukáže katalog ze
/// serveru), N8 (karta dávky nad lištou a „+"), N9 (Menu: pod „+" žádný
/// řádek), N10 (TIR „65,7 %"), N16 (Shrnutí ukáže ISF, hypo, zásoby, termín,
/// hodinky).
///
/// Dnes spadne (kód HEAD 066e2c39): dialog zůstane na „Kostky cukru",
/// list karty je ve vnořeném navigátoru, seznam Menu sahá pod „+", TIR má
/// tečku, Shrnutí ty řádky nemá (parametr `dalsiLoader` neexistuje).
/// Po opravě projde. ⛔ Výpočet dávky beze změny (karta se tu jen otevírá).
///
///     cd mobile && flutter test test/presentation/run5_nal_obrazovky_2026_10_31_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/manual_glucose_entry_page.dart';
import 'package:mobile/presentation/pages/menu/menu_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/shrnuti_dalsi_udaje.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_setup_status.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/widgets/ds/tir_bar.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart';

import '../helpers/mock_sync_service.dart';
import '../helpers/mock_user_settings_service.dart';

class _MockConnectivity extends Mock implements ConnectivityService {}

class _MockRescueApi extends Mock implements RescueItemsApiClient {}

class _MockAuth extends Mock implements AuthRepository {}

class _MockNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfile extends Mock implements ProfileRepository {}

const _fabKey = ValueKey<String>('test_fab');

Widget _lokalizovane(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ══════════════════════════════════════════════════════════════════ N5
  group('⭐ N5 — Léčba hypo po přihlášení ukáže položky ze serveru', () {
    late AppDatabase db;
    late _MockRescueApi api;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = _MockRescueApi();
      when(() => api.putAll(any())).thenAnswer(
        (_) async => const <Map<String, dynamic>>[],
      );
      final connectivity = _MockConnectivity();
      when(() => connectivity.isOnline).thenReturn(false);
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);
      GetIt.instance.registerSingleton<AccountScope>(AccountScope());
      GetIt.instance.registerSingleton<ConnectivityService>(connectivity);
      GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
      GetIt.instance.registerSingleton<RescueCatalogService>(
        RescueCatalogService(api: api),
      );
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    testWidgets('prazdna_cache_dialog_se_prekresli_katalogem_2026_10_31',
        (tester) async {
      when(api.list).thenAnswer(
        (_) async => (
          items: <Map<String, dynamic>>[
            <String, dynamic>{
              'item_key': 'glucose_tablet',
              'name': 'Glukózové tablety',
              'unit_label': 'tableta',
              'grams_per_unit': 4,
              'carb_type': 'glucose',
              'is_default': true,
            },
          ],
          suggestions: const <Map<String, dynamic>>[],
        ),
      );
      await tester.pumpWidget(
        _lokalizovane(const Scaffold(body: RescueDialog(cgmValue: 3.2))),
      );
      await tester.pumpAndSettle();
      // Dnes: „Kostky cukru / Lžičky" (cache prázdná, dialog se po
      // refreshi nepřekreslí).
      expect(find.text('Glukózové tablety'), findsOneWidget);
      expect(find.text('Kostky cukru'), findsNothing);
      expect(find.byKey(const Key('rescue_katalog_nenacten')), findsNothing);
    });

    testWidgets('server_nedostupny_obecne_polozky_rekne_proc_dk11_2026_10_31',
        (tester) async {
      when(api.list).thenThrow(Exception('offline'));
      await tester.pumpWidget(
        _lokalizovane(const Scaffold(body: RescueDialog(cgmValue: 3.2))),
      );
      await tester.pumpAndSettle();
      // Zápis jde dál (obecné položky), ⛔ ale ne potichu.
      expect(find.text('Kostky cukru'), findsOneWidget);
      expect(find.byKey(const Key('rescue_katalog_nenacten')), findsOneWidget);
    });
  });

  // ══════════════════════════════════════════════════════════════════ N8
  testWidgets('N8 — karta dávky v kořenovém navigátoru (nad lištou a „+")_2026_10_31',
      (tester) async {
    final koren = GlobalKey<NavigatorState>();
    BuildContext? kontextListu;
    await tester.pumpWidget(
      MaterialApp(
        navigatorKey: koren,
        home: Scaffold(
          // Vnořený navigátor jako větev shellu (StatefulShellRoute).
          body: Navigator(
            onGenerateRoute: (_) => MaterialPageRoute<void>(
              builder: (vnitrni) => Center(
                child: ElevatedButton(
                  onPressed: () => MealInsightCard.otevritList<void>(
                    vnitrni,
                    (ctx) {
                      kontextListu = ctx;
                      return const SizedBox(height: 100, child: Text('LIST'));
                    },
                  ),
                  child: const Text('OTEVRIT'),
                ),
              ),
            ),
          ),
          floatingActionButton: const SizedBox(key: _fabKey, width: 62),
          bottomNavigationBar: const SizedBox(height: 64),
        ),
      ),
    );
    await tester.tap(find.text('OTEVRIT'));
    await tester.pumpAndSettle();
    expect(find.text('LIST'), findsOneWidget);
    expect(Navigator.of(kontextListu!), same(koren.currentState));
  });

  // ══════════════════════════════════════════════════════════════════ N9
  group('N9 — Menu: pod „+" v klidu žádný řádek', () {
    setUp(() async {
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AuthRepository>(_MockAuth());
      GetIt.instance.registerSingleton<UserSettingsService>(
        createMockUserSettingsService(),
      );
    });
    tearDown(() => GetIt.instance.reset());

    testWidgets('menu_seznam_konci_nad_fab_2026_10_31', (tester) async {
      await tester.binding.setSurfaceSize(const Size(400, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final router = GoRouter(
        initialLocation: '/menu',
        routes: [
          GoRoute(
            path: '/menu',
            builder: (_, __) => const Scaffold(
              body: MenuPage(),
              floatingActionButton:
                  SizedBox(key: _fabKey, width: 62, height: 62),
              floatingActionButtonLocation:
                  FloatingActionButtonLocation.centerDocked,
              bottomNavigationBar: SizedBox(height: 64),
            ),
          ),
        ],
      );
      await tester.pumpWidget(
        MaterialApp.router(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      );
      await tester.pumpAndSettle();
      final fabTop = tester.getRect(find.byKey(_fabKey)).top;
      final seznam = tester.getRect(find.byType(ListView));
      // Dnes: seznam končí až na spodku těla ⇒ 31 px pod „+".
      expect(seznam.bottom, lessThanOrEqualTo(fabTop));
    });
  });

  // ═════════════════════════════════════════════════════════════════ N10
  testWidgets('N10 — TIR v cs s desetinnou čárkou_2026_10_31', (tester) async {
    await tester.pumpWidget(
      _lokalizovane(
        const Scaffold(
          body: TirBar(inPct: 65.7, lowPct: 4.3, highPct: 30),
        ),
      ),
    );
    expect(find.textContaining('65,7%'), findsOneWidget);
    expect(find.textContaining('65.7'), findsNothing);
  });

  testWidgets('N10 — ruční glykémie: rychlé volby s čárkou_2026_10_31',
      (tester) async {
    await tester.pumpWidget(_lokalizovane(const ManualGlucoseEntryPage()));
    await tester.pump();
    // Dnes (viděno ve Zkušebně): „3.9 · 5.0 · 7.0 …".
    expect(find.widgetWithText(ChoiceChip, '7,0'), findsOneWidget);
    expect(find.widgetWithText(ChoiceChip, '7.0'), findsNothing);
  });

  // ═════════════════════════════════════════════════════════════════ N16
  group('N16 — Shrnutí ukáže i další kroky průvodce', () {
    testWidgets('shrnuti_isf_hypo_zasoby_termin_hodinky_2026_10_31',
        (tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final settings = createMockUserSettingsService();
      final notifier = _MockNotifier();
      final profil = _MockProfile();
      when(() => profil.getProfile()).thenAnswer((_) async => null);
      final cubit = WizardCubit(
        settingsService: settings,
        appSettingsNotifier: notifier,
        lluService: LibreLinkUpService(),
        profileRepository: profil,
      );
      Future<WizardSetupStatus> stav(String typ) async => WizardSetupStatus(
            sensorType: typ,
            cgmConnected: true,
            notificationsGranted: true,
            batteryExempt: true,
            icrSet: true,
            dndBypassActive: true,
          );
      Future<DalsiUdajeShrnuti> dalsi() async => DalsiUdajeShrnuti(
            isfMmol: const UdajShrnuti<double>.znamo(2.5),
            polozkyHypo: const UdajShrnuti<List<String>>.znamo(
              <String>['Glukózové tablety'],
            ),
            pocetZasob: const UdajShrnuti<int>.znamo(3),
            terminKontroly: UdajShrnuti<DateTime>.znamo(DateTime(2027, 1, 14)),
            nositelne: const UdajShrnuti<List<String>>.nezjisteno(),
          );
      await tester.pumpWidget(
        _lokalizovane(
          BlocProvider<WizardCubit>.value(
            value: cubit,
            child: Scaffold(
              body: SingleChildScrollView(
                child: Builder(
                  builder: (context) =>
                      SummaryStep(statusLoader: stav, dalsiLoader: dalsi)
                          .build(context),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('2,5 mmol/L / 1 U'), findsOneWidget);
      expect(find.text('Glukózové tablety'), findsOneWidget);
      expect(find.text('Položek: 3'), findsOneWidget);
      expect(find.text('14. 1. 2027'), findsOneWidget);
      // DK11: nezjištěné ≠ nevyplněné
      expect(
        find.descendant(
          of: find.byKey(const Key('shrnuti_hodinky')),
          matching: find.textContaining('nezjištěno'),
        ),
        findsOneWidget,
      );
      await cubit.close();
    });
  });
}
