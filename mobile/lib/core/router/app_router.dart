import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/config/app_config.dart';
import 'package:mobile/core/services/auth_state_notifier.dart';
import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart'; // U9
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/router/prichozi_odkaz.dart'; // VV-R1 B
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/pages/auth/register_page.dart';
import 'package:mobile/presentation/pages/auth/reset_password_page.dart';
import 'package:mobile/presentation/pages/cgm/manual_glucose_entry_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_hub_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_libre_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_dexcom_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_syai_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/export/export_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_pens_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/pages/korekce/korekce_page.dart'; // B10
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/pages/menu/menu_page.dart'; // V3 DESIGN
import 'package:mobile/presentation/pages/notifications/notification_history_page.dart';
import 'package:mobile/presentation/pages/notifications/notifications_page.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/jidlo_bez_katalogu_page.dart'; // U8-0
import 'package:mobile/presentation/pages/rychle_jidlo/jidlo_s_ai_page.dart'; // U8-1
import 'package:mobile/presentation/pages/debug/debug_page.dart';
import 'package:mobile/presentation/pages/diagnostics/diagnostics_page.dart';
import 'package:mobile/presentation/pages/diagnostics/nahlasit_problem_page.dart';
import 'package:mobile/presentation/pages/settings/rescue_items_page.dart';
import 'package:mobile/presentation/pages/settings/settings_page.dart';
import 'package:mobile/presentation/pages/body_stats/body_stats_placeholder_page.dart';
import 'package:mobile/presentation/pages/garmin/garmin_setup_page.dart';
import 'package:mobile/presentation/pages/garmin/garmin_dashboard_page.dart';
import 'package:mobile/presentation/pages/garmin/garmin_ciq_settings_page.dart';
import 'package:mobile/presentation/pages/garmin/garmin_pair_page.dart';
import 'package:mobile/presentation/pages/health/health_hub_page.dart';
import 'package:mobile/presentation/pages/health/wearable_source_priority_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_v2_page.dart';
import 'package:mobile/presentation/pages/wizard/wizard_page.dart';
import 'package:mobile/presentation/widgets/main_scaffold.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart'
    show bezFabuNaCeste; // RUN10
import 'package:mobile/presentation/pages/profile/profile_page.dart'; // M213
import 'package:mobile/presentation/pages/account/account_page.dart'; // U4/D1 účet/identita
import 'package:mobile/presentation/pages/account/pozvanky_domacnosti_page.dart'; // VV-R1 B
import 'package:mobile/presentation/pages/supplies/supplies_page.dart'; // hlídání zásob
import 'package:mobile/presentation/pages/labs/labs_page.dart'; // karta pacienta (Fáze B)
import 'package:mobile/presentation/pages/consents/consents_page.dart'; // Consent (D-01)
import 'package:mobile/presentation/pages/settings/my_data_page.dart'; // D-04 export/výmaz
import 'package:mobile/presentation/pages/darovani/darovani_page.dart'; // F9 darování dat
import 'package:mobile/presentation/pages/darovani/darovani_pruvodce_page.dart'; // F9
import 'package:mobile/presentation/pages/blood_pressure/blood_pressure_entry_page.dart'; // M295
import 'package:mobile/presentation/pages/body_stats/hba1c_weight_trend_page.dart'; // PHASE 2
import 'package:mobile/presentation/pages/record_history/record_history_page.dart'; // M257
import 'package:mobile/presentation/pages/meal_detail/meal_detail_page.dart'; // H5
import 'package:mobile/data/local/app_database.dart'; // H5: MealEventRow

/// 🍽️ U8-1: cesta „+ → Jídlo s AI".
const String kJidloSAiRoute = '/meal-ai';

/// 🍽️ U8-0: cesta „+ → Jídlo bez katalogu".
const String kJidloBezKataloguRoute = '/meal-manual';

class AppRouter {
  AppRouter._();

  // AUDIT-FIX 2026-06 v4: explicitní navigator key pro každou tab-branch, ať
  // umí MainScaffold ověřit/popnout VNOŘENOU stránku dané branche (a ne root,
  // jehož pop by zavřel appku). Pořadí = pořadí branchí níže.
  static final branchNavigatorKeys = <GlobalKey<NavigatorState>>[
    GlobalKey<NavigatorState>(debugLabel: 'branch-prehled'),
    GlobalKey<NavigatorState>(debugLabel: 'branch-denik'),
    GlobalKey<NavigatorState>(debugLabel: 'branch-statistiky'),
    GlobalKey<NavigatorState>(debugLabel: 'branch-menu'),
  ];

  static final router = GoRouter(
    initialLocation: '/login',
    // AUDIT-FIX 2026-06 #5: redirect se přehodnotí při KAŽDÉ změně auth
    // stavu (ne jen při navigaci). Po vypršení tokenu a selhání refreshe
    // nastaví AuthRepositoryImpl._forceCleanup() notifier na false →
    // GoRouter okamžitě vyhodnotí redirect → uživatel skončí na /login
    // místo zamrzlého dashboardu.
    refreshListenable: getIt<AuthStateNotifier>(),
    redirect: (context, state) async {
      // Diagnostická telemetrie (2026-08): zapamatuj si, KDE uživatel je —
      // bez toho by se chyby nedaly agregovat podle obrazovky. Ukládá se jen
      // normalizovaný slug cesty BEZ konkrétních ID (`/meal-detail/8123` →
      // `meal_detail_id`), takže to není identifikátor záznamu ani PHI.
      // Čistě synchronní přiřazení do statické proměnné — navigaci to nezdrží.
      ErrorTelemetry.setCurrentScreen(state.matchedLocation);

      // 🔗 VV-R1 B (29. 10. 2026): appka spuštěná odkazem pozvánky
      // `glucobite://register?…` (studený start) ⇒ registrace s kódem.
      // go_router host odkazu zahodí, proto se čte jednou z platformy.
      final odkazPozvanky = vyzvednoutPocatecniCestu();
      if (odkazPozvanky != null) return odkazPozvanky;

      final authRepo = getIt<AuthRepository>();
      final isAuth = await authRepo.isAuthenticated;
      final isOnLogin = state.matchedLocation == '/login';
      final isOnWizard = state.matchedLocation == '/wizard';
      final isOnReset = state.matchedLocation == '/reset-password';
      final isOnRegister = state.matchedLocation == '/register';
      // 🔴 U9: znovu přihlášení funguje PŘIHLÁŠENÝ i nepřihlášený (pruh na
      // Přehledu „přihlášení vyprší" / „není přihlášená k serveru",
      // notifikace z pozadí) ⇒ ⛔ nepřesměrovávat na Přehled ani /login.
      final isOnRelogin = state.matchedLocation == kZnovuPrihlaseniRoute;

      // Allow reset-password + register (K3) pages without auth.
      if (isOnReset || isOnRegister || isOnRelogin) return null;

      // Not authenticated → must login.
      if (!isAuth && !isOnLogin) return '/login';

      // Authenticated but on login → check wizard.
      if (isAuth && isOnLogin) {
        final settings = getIt<UserSettingsService>();
        final wizardDone = await settings.isWizardCompleted();
        return wizardDone ? '/dashboard' : '/wizard';
      }

      // Authenticated, trying to reach app pages → check wizard first.
      if (isAuth && !isOnWizard && !isOnLogin) {
        final settings = getIt<UserSettingsService>();
        final wizardDone = await settings.isWizardCompleted();
        if (!wizardDone) return '/wizard';
      }

      return null;
    },
    routes: [
      // Pre-auth routes (no bottom nav)
      GoRoute(
        path: '/login',
        name: 'login',
        builder: (context, state) => const LoginPage(),
      ),
      // 🔴 U9 (incident 16. 10. 2026): znovu přihlášení „na jeden klik" —
      // ⛔ bez automatického přihlášení (to by jen obnovilo starý token),
      // po přihlášení zpět, odkud člověk přišel. Data zůstávají (stejný účet
      // ⇒ `_reconcileAccount` nic nemaže).
      GoRoute(
        path: kZnovuPrihlaseniRoute,
        name: 'relogin',
        builder: (context, state) => const LoginPage(znovuPrihlaseni: true),
      ),
      GoRoute(
        path: '/wizard',
        name: 'wizard',
        // K4/W0: za flagem nový wizard v2 (jinak starý — parita/bezpečnost).
        builder: (context, state) => AppConfig.wizardV2Enabled
            ? const WizardV2Page()
            : const WizardPage(),
      ),
      GoRoute(
        path: '/reset-password',
        name: 'reset-password',
        builder: (context, state) => ResetPasswordPage(
          token: state.uri.queryParameters['token'],
        ),
      ),
      // K3 severka: self-service registrace (vstup z loginu za
      // AppConfig.enableRegistration; whitelist v redirect výše).
      GoRoute(
        path: '/register',
        name: 'register',
        // VV-R1 B: kód pozvánky (a případně server) z odkazu pozvánky.
        builder: (context, state) => RegisterPage(
          kodPozvanky: state.uri.queryParameters['invite_code'],
          serverZOdkazu: state.uri.queryParameters['server'],
        ),
      ),

      // M120/BATCH2-C: StatefulShellRoute keeps the four tabs alive.
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) => MainScaffold(
          navigationShell: navigationShell,
          // ⭐ RUN10: darování dat bez „+" (zakrýval tlačítka průvodce).
          bezFabu: bezFabuNaCeste(state.uri.path),
        ),
        branches: [
          StatefulShellBranch(
            navigatorKey: branchNavigatorKeys[0],
            routes: [
              GoRoute(
                path: '/dashboard',
                name: 'dashboard',
                builder: (context, state) => const DashboardPage(),
              ),
              GoRoute(
                path: '/manual-glucose',
                name: 'manual-glucose',
                builder: (context, state) => const ManualGlucoseEntryPage(),
              ),
              GoRoute(
                path: '/insulin-entry',
                name: 'insulin-entry',
                builder: (context, state) => const InsulinEntryPage(),
              ),
              GoRoute(
                path: '/quick-add',
                name: 'quick-add',
                builder: (context, state) => const QuickAddPage(),
              ),
              // 🍽️ U8 (16. 10. 2026): „+ → Jídlo s AI" a „+ → Jídlo bez
              // katalogu" (sacharidy ručně).
              GoRoute(
                path: kJidloSAiRoute,
                name: 'meal-ai',
                builder: (context, state) => const JidloSAiPage(),
              ),
              GoRoute(
                path: kJidloBezKataloguRoute,
                name: 'meal-manual',
                builder: (context, state) => const JidloBezKataloguPage(),
              ),
              // ⭐ B10 (medicínský audit 2026-10): kalkulačka korekce bez
              // jídla — tlačítko „Korekce" na hlavní obrazovce.
              GoRoute(
                path: '/korekce',
                name: kKorekceRoute,
                builder: (context, state) => const KorekcePage(),
              ),
            ],
          ),
          StatefulShellBranch(
            navigatorKey: branchNavigatorKeys[1],
            routes: [
              GoRoute(
                path: '/record-history',
                name: 'record-history',
                builder: (context, state) => const RecordHistoryPage(),
              ),
              // H5 (2026-06): detail jídla s průběhem CGM+IOB. MealEventRow
              // se předává přes `extra`; pokud chybí (např. deep-link),
              // vrátíme uživatele zpět na Deník.
              GoRoute(
                path: '/meal-detail',
                name: 'meal-detail',
                builder: (context, state) {
                  final meal = state.extra;
                  if (meal is! MealEventRow) {
                    return const RecordHistoryPage();
                  }
                  return MealDetailPage(meal: meal);
                },
              ),
            ],
          ),
          StatefulShellBranch(
            navigatorKey: branchNavigatorKeys[2],
            routes: [
              GoRoute(
                path: '/insulin-statistics',
                name: 'insulin-statistics',
                builder: (context, state) => const InsulinStatisticsPage(),
              ),
            ],
          ),
          StatefulShellBranch(
            navigatorKey: branchNavigatorKeys[3],
            routes: [
              GoRoute(
                path: '/menu',
                name: 'menu',
                builder: (context, state) => const MenuPage(),
              ),
              GoRoute(
                path: '/settings',
                name: 'settings',
                builder: (context, state) => const SettingsPage(),
              ),
              GoRoute(
                path: '/sensor',
                name: 'sensor',
                builder: (context, state) => const SensorHubPage(),
              ),
              // Podstránky Senzor hubu: detail + připojení jednotlivých CGM.
              GoRoute(
                path: '/sensor-libre',
                name: 'sensor-libre',
                builder: (context, state) => const SensorLibrePage(),
              ),
              GoRoute(
                path: '/sensor-dexcom',
                name: 'sensor-dexcom',
                builder: (context, state) => const SensorDexcomPage(),
              ),
              // 🔌 Vlna 2026-10: Syai (broadcast z oficiální appky Syai).
              GoRoute(
                path: '/sensor-syai',
                name: 'sensor-syai',
                builder: (context, state) => const SensorSyaiPage(),
              ),
              GoRoute(
                path: '/blood-pressure',
                name: 'blood-pressure',
                builder: (context, state) => const BloodPressureEntryPage(),
              ),
              GoRoute(
                path: '/hba1c-weight-trend',
                name: 'hba1c-weight-trend',
                builder: (context, state) => const Hba1cWeightTrendPage(),
              ),
              GoRoute(
                path: '/debug',
                name: 'debug',
                // AUD8-M1-003: v RELEASE buildu /debug nedostupná (ani deep-linkem)
                // — raw SQL / NFC override / mazání jen pro vývoj.
                redirect: (context, state) => kDebugMode ? null : '/',
                builder: (context, state) => const DebugPage(),
              ),
              GoRoute(
                path: '/diagnostics',
                name: 'diagnostics',
                builder: (context, state) => const DiagnosticsPage(),
              ),
              // 🆘 P6 / F6 „Nahlásit problém" (RUN9b) — Nastavení › Podpora.
              GoRoute(
                path: '/nahlasit-problem',
                name: 'nahlasit-problem',
                builder: (context, state) => const NahlasitProblemPage(),
              ),
              GoRoute(
                path: '/meals-catalog',
                name: 'meals-catalog',
                builder: (context, state) => const MealsCatalogPage(),
              ),
              GoRoute(
                path: '/insulin-pens',
                name: 'insulin-pens',
                builder: (context, state) => const InsulinPensPage(),
              ),
              // Katalog „Čím léčím hypoglykémii" (gramová doména 2026-08).
              GoRoute(
                path: '/rescue-items',
                name: 'rescue-items',
                builder: (context, state) => const RescueItemsPage(),
              ),
              GoRoute(
                path: '/notifications',
                name: 'notifications',
                builder: (context, state) => const NotificationsPage(),
              ),
              // N-READ (2026-08): archiv notifikací s plným textem.
              GoRoute(
                path: '/notification-history',
                name: 'notification-history',
                builder: (context, state) => const NotificationHistoryPage(),
              ),
              GoRoute(
                path: '/body-stats/stress',
                name: 'body-stats-stress',
                builder: (context, state) =>
                    const BodyStatsPlaceholderPage(title: 'Stres'),
              ),
              GoRoute(
                path: '/body-stats/steps',
                name: 'body-stats-steps',
                builder: (context, state) =>
                    const BodyStatsPlaceholderPage(title: 'Kroky'),
              ),
              GoRoute(
                path: '/body-stats/sleep',
                name: 'body-stats-sleep',
                builder: (context, state) =>
                    const BodyStatsPlaceholderPage(title: 'Spánek'),
              ),
              GoRoute(
                path: '/health-hub',
                name: 'health-hub',
                builder: (context, state) => const HealthHubPage(),
              ),
              // 2026-08: „Zdroje dat – priorita" dostala vlastní routu.
              // Dřív to byla rozbalovací dlaždice uvnitř Health hubu, jenže
              // rodin metrik je osm a u každé je potřeba napsat, PROČ je
              // výchozí pořadí takové — do dlaždice se to nevejde.
              GoRoute(
                path: '/wearable-source-priority',
                name: 'wearable-source-priority',
                builder: (context, state) => const WearableSourcePriorityPage(),
              ),
              GoRoute(
                path: '/garmin-setup',
                name: 'garmin-setup',
                builder: (context, state) => const GarminSetupPage(),
              ),
              GoRoute(
                path: '/garmin-dashboard',
                name: 'garmin-dashboard',
                builder: (context, state) => const GarminDashboardPage(),
              ),
              GoRoute(
                path: '/garmin-ciq',
                name: 'garmin-ciq',
                builder: (context, state) => const GarminCIQSettingsPage(),
              ),
              // Widget v2 (2026-08): párování hodinek jednorázovým kódem.
              // Nahrazuje ruční vkládání device tokenu do zdrojáku (M146);
              // `/garmin-ciq` zůstává kvůli hodinkám na staré verzi widgetu.
              // ⭐ 2026-08-27: kód se na téhle obrazovce OPISUJE z displeje
              // hodinek (dřív ho vydávala appka) — routa i jméno beze změny.
              GoRoute(
                path: '/garmin-pair',
                name: 'garmin-pair',
                builder: (context, state) => const GarminPairPage(),
              ),
              GoRoute(
                path: '/export',
                name: 'export',
                builder: (context, state) => const ExportPage(),
              ),
              GoRoute(
                path: '/profile',
                name: 'profile',
                builder: (context, state) => const ProfilePage(),
              ),
              // U4/D1 (2026-07): ÚČET/IDENTITA — oddělené od klinického profilu.
              // Sem vede jméno uživatele nahoře v menu (klinický profil zůstává
              // na první položce menu → /profile).
              GoRoute(
                path: '/account',
                name: 'account',
                builder: (context, state) => const AccountPage(),
              ),
              // ⭐ VV-R1 B (29. 10. 2026): pozvánky členů domácnosti (správce).
              GoRoute(
                path: kPozvankyDomacnostiRoute,
                name: 'household-invites',
                builder: (context, state) => const PozvankyDomacnostiPage(),
              ),
              GoRoute(
                path: '/supplies',
                name: 'supplies',
                builder: (context, state) => const SuppliesPage(),
              ),
              GoRoute(
                path: '/labs',
                name: 'labs',
                builder: (context, state) => const LabsPage(),
              ),
              GoRoute(
                path: '/consents',
                name: 'consents',
                builder: (context, state) => const ConsentsPage(),
              ),
              // D-04 (2026-08-31): práva subjektu údajů — export dat,
              // deaktivace a nevratné smazání účtu (Nastavení → Soukromí).
              GoRoute(
                path: '/my-data',
                name: 'my-data',
                builder: (context, state) => const MyDataPage(),
              ),
              // F9 (2026-10-23): darování dat pro výzkum — stav + průvodce
              // (Menu › Záznamy a data — RUN10; i Nastavení → Soukromí).
              // Bez plovoucího „+" (bezFabuNaCeste). ⛔ Nic z alarmové cesty.
              GoRoute(
                path: '/donation',
                name: 'donation',
                builder: (context, state) => const DarovaniPage(),
              ),
              GoRoute(
                path: DarovaniPage.cestaPruvodce,
                name: 'donation-pruvodce',
                builder: (context, state) => const DarovaniPruvodcePage(),
              ),
            ],
          ),
        ],
      ),
    ],
  );
}
