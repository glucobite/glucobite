// AUDIT-FIX 2026-06 v2: odstraněny importy nepoužívané po smazání mrtvého kódu
// (dart:async, drift, novopen6_nfc_driver, health_connect_data, uuid,
// pending_sync_indicator).
import 'dart:async';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart'; // PenConfig (I11)
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart'; // T2.1 sync při otevření
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_bez_senzoru.dart'; // U12 / B2
import 'package:mobile/core/services/syai/syai_texty.dart'; // D-6
import 'package:mobile/core/services/data_source_contradiction_notifier.dart'; // rozpor zdroje dat (2026-09)
import 'package:mobile/core/services/health_connect_foreground_sync.dart'; // HC-FG
import 'package:mobile/core/services/oura_foreground_sync.dart'; // U12 / R5 B
import 'package:mobile/core/constants/glucose_display_freshness.dart'; // 10. 9. 2026: strop stáří zobrazené hodnoty
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/services/dashboard_layout_store.dart'; // T2-A
import 'package:mobile/core/services/pen_unknown_dose_store.dart'; // T2-A (IOB varování)
import 'package:mobile/core/theme/accent_palette.dart'; // T2-A (akcent T1-F)
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart'; // WearableSourceIds (M-04)
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/core/services/rescue_service.dart';
import 'package:mobile/core/theme/design_tokens.dart'; // V3 DESIGN
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/data/repositories/supplies_repository.dart'; // hlídání zásob
import 'package:mobile/core/services/supply_monitor_service.dart'; // hlídání zásob
import 'package:mobile/domain/entities/meal_event_entity.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/presentation/widgets/pending_sync_indicator.dart';
import 'package:mobile/presentation/widgets/sync_panel.dart'; // V5-Z1
import 'package:mobile/presentation/widgets/obnova_prehledu.dart'; // obnova po návratu (25. 10. 2026)
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/chart_smoothing_legend.dart'; // T1-24
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_event.dart';
import 'package:mobile/presentation/pages/dashboard/darovani_karta.dart';
import 'package:mobile/presentation/pages/dashboard/vyprseni_prihlaseni_pruh.dart'; // U9
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_layout_editor_page.dart'; // T2-A
import 'package:mobile/presentation/pages/dashboard/garmin_slots_card.dart'; // T2-A
import 'package:mobile/presentation/pages/dashboard/sensor_status_card.dart'; // životnost senzoru
import 'package:mobile/presentation/pages/cgm/cgm_source_priority_section.dart'
    show CgmPriorityServerSync; // V4-D: offline volba priority se neztratí
import 'package:mobile/presentation/widgets/ds/ds.dart'; // V3 DESIGN
import 'package:mobile/presentation/widgets/cgm_value_too_old.dart'; // třetí stav: „nemáme aktuální glykémii"
import 'package:mobile/presentation/widgets/rescue_dialog.dart';
import 'package:mobile/presentation/widgets/pen_unknown_iob_warning.dart'; // T2-A
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart'
    show KarantenaPruh; // O-6
import 'package:mobile/core/utils/upozorneni_korekce.dart'; // B9
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart'; // B9
import 'package:mobile/presentation/pages/korekce/korekce_page.dart'; // B10
import 'package:mobile/presentation/widgets/pizza_davka_dotaz_karta.dart'; // B8.2
import 'package:mobile/presentation/widgets/pripominka_davky_zrusena_radek.dart'; // B11
import 'package:mobile/presentation/widgets/prostriky_ve_vypisu.dart'; // B7 (M1/M2)
import 'package:mobile/presentation/widgets/posledni_bolus_radek.dart'; // RUN6-IOB-BOLUS
import 'package:mobile/presentation/widgets/tab_back_handler.dart'
    show NavratNaZacatek, TabNavigace; // B7 (M4)
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart'; // M-04 záměr u wearables
import 'package:mobile/data/models/consent_info.dart'; // C3: zastavené účely
import 'package:mobile/presentation/pages/consents/appka_nebezi_cela.dart'; // C3 pásek
import 'package:mobile/presentation/pages/consents/consents_page.dart'; // Consent (D-01)
import 'package:mobile/presentation/pages/consents/reconsent_page.dart'; // Re-consent (D-01)
import 'package:mobile/core/utils/mmol_text.dart'; // 1611
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

class DashboardPage extends StatelessWidget {
  const DashboardPage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => DashboardBloc(
        glucoseDao: getIt<GlucoseReadingDao>(),
        insulinDao: getIt<InsulinDoseDao>(),
        mealEventRepo: getIt<MealEventRepository>(),
        syncService: getIt<SyncService>(),
        connectivityService: getIt<ConnectivityService>(),
        lluService: getIt<LibreLinkUpService>(),
        settings: getIt<UserSettingsService>(),
        profileRepository: getIt<ProfileRepository>(),
        dio: getIt<ApiClient>().dio, // M142
      )..add(DashboardStarted()),
      child: const _DashboardView(),
    );
  }
}

class _DashboardView extends StatefulWidget {
  const _DashboardView();

  @override
  State<_DashboardView> createState() => _DashboardViewState();
}

class _DashboardViewState extends State<_DashboardView>
    with WidgetsBindingObserver {
  // C3: posloucháme AppSettingsNotifier — když uživatel v Nastavení přepne
  // vyhlazování CGM křivky, notifier pingne a my donutíme bloc načíst novou
  // hodnotu (dashboard tab v IndexedStacku se jinak neremountuje).
  AppSettingsNotifier? _appNotifier;

  /// ⭐ B7 (M4, 30. 9. 2026): ťuknutí na záložku Přehled ⇒ hlavní stránka
  /// nahoře na grafu (i když už na Přehledu je — „tap to top"). Signál
  /// posílá `TabNavigace` (`tab_back_handler.dart`).
  final ScrollController _scroll = ScrollController();
  late final NavratNaZacatek _navrat;

  @override
  void initState() {
    super.initState();
    _navrat = NavratNaZacatek(
      zalozka: TabNavigace.prehledIndex,
      controller: _scroll,
      animovat: true,
    );
    WidgetsBinding.instance.addObserver(this);
    _appNotifier = getIt<AppSettingsNotifier>()..addListener(_onAppSettings);
    // T2-A: rozvržení přehledu (pořadí / skryté karty / Garmin sloty).
    // Do načtení platí výchozí = dnešní pořadí. ⛔ Nikdy nevyhazuje.
    unawaited(DashboardLayoutStore.instance.ensureLoaded());
    // Consent (D-01): informativní first-run prompt (1×) a po něm kontrola
    // re-consentu (změnilo se znění souhlasů?). Post-frame, ať běží až po
    // prvním vykreslení dashboardu (první obrazovka po přihlášení). Gate na
    // SharedPreferences / serveru uvnitř; best-effort, nesmí ovlivnit dashboard
    // ani cokoli v cestě alarmů a CGM.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_runConsentStartupChecks());
    });
    // HC-FG (2026-09-07): studený start NEvyvolá `resumed`, takže Health
    // Connect se musí nakopnout i tady. Fire-and-forget, ⛔ nezdržuje start.
    _healthConnectForeground()?.onForeground();
    // 💍 U12 / R5 B: Oura „stáhni, jestli jsou data stará" — stejný vzor jako
    // HC-FG (studený start + `resumed`), brzda 10 min uvnitř, ⛔ jen popředí.
    unawaited(OuraForegroundSync.instance.naPopredi());
    // Rozpor zdroje dat (2026-09): „data chodí, ale máte je vypnuté" — tichá
    // notifikace, ⭐ vyhodnocuje se JEN v popředí (tady + `resumed` níž),
    // ⛔ ne v background smyčce, kde běží alarmy. Brzda 6 h + jednou za
    // epizodu + strop 30 dní + ne v noci jsou UVNITŘ služby. Post-frame a
    // fire-and-forget: ⛔ nesmí zdržet první vykreslení glykémie; uvnitř
    // try/catch, takže ⛔ nic odsud nedoletí do dashboardu.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(DataSourceContradictionNotifier.checkFromServer());
    });
  }

  /// HC-FG: služba je nepovinná (v testech nemusí být v `getIt`) — ⛔ její
  /// absence nesmí shodit dashboard, na kterém visí zobrazení glykémie.
  HealthConnectForegroundSync? _healthConnectForeground() {
    if (!getIt.isRegistered<HealthConnectForegroundSync>()) return null;
    return getIt<HealthConnectForegroundSync>();
  }

  /// Consent (D-01): first-run intro → teprve pak případný re-consent.
  /// Sekvenčně, ať se uživateli neotevřou dvě okna přes sebe. Obojí je
  /// best-effort a fail-open — když server neodpoví, appka jede beze změny.
  Future<void> _runConsentStartupChecks() async {
    try {
      await maybeShowConsentIntro(context);
    } catch (_) {
      // maybeShowConsentIntro si chyby řeší samo; tohle je jen pojistka, ať
      // se kvůli intru nezruší kontrola re-consentu.
    }
    if (!mounted) return;
    await maybeShowReconsent(context);
    if (!mounted) return;
    // ⚠️ 19. 9. 2026 — ⭐ AŽ PO výzvě k souhlasu.
    //
    // Pořadí je schválně: kdo dostane výzvu a rovnou ji vyřídí, ⛔ nemá
    // hned potom dostat ještě dialog „aplikace neběží celá" o tomtéž.
    // ⭐ `maybeShowAppkaNecela` se ptá serveru znovu ⇒ vidí už nový stav.
    //
    // ⛔ Tohle NEMÁ strop „3×" — je to oznámení o stavu, ⛔ ne připomínka.
    // Dialog ale vyskočí ⭐ jen jednou pro dané znění; dál už jen pásek.
    final zastavene = await maybeShowAppkaNecela(context);
    if (!mounted) return;
    setState(() => _zastaveneUcely = zastavene);
  }

  /// ⛔ Účely, které server zastavil po lhůtě. ⭐ Prázdno = nic se neděje
  /// a pásek se ⛔ vůbec nevykreslí.
  List<ConsentStoppedPurpose> _zastaveneUcely = const [];

  @override
  void dispose() {
    _navrat.dispose(); // B7 (M4)
    _scroll.dispose();
    _appNotifier?.removeListener(_onAppSettings);
    // HC-FG: časovač popředí nesmí přežít obrazovku (logout → nový getIt).
    _healthConnectForeground()?.onBackground();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  // C3: reload nastavení do blocu (vyhlazování + cíle + perioda).
  void _onAppSettings() {
    if (!mounted) return;
    context.read<DashboardBloc>().add(DashboardSettingsUpdated());
  }

  // M133: Reload settings when app resumes (e.g. after changing targets)
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) {
      // T1.5 (baterie): appka na pozadí → zastav síťový Garmin poll dashboardu
      // (sběr dat z hodinek jede nezávisle; alarmy v BackgroundCgmService taky).
      context.read<DashboardBloc>().add(DashboardForegroundPaused());
      // HC-FG: ⛔ Health Connect se z pozadí NEVOLÁ (nativní pád by vzal
      // s sebou proces s hypo alarmem) → zruš periodický časovač.
      _healthConnectForeground()?.onBackground();
      return;
    }
    if (state == AppLifecycleState.resumed) {
      context.read<DashboardBloc>().add(DashboardSettingsUpdated());
      context.read<DashboardBloc>().add(DashboardForegroundResumed()); // T1.5 baterie
      // T2.1 (baterie): sync CGM HNED při otevření/návratu appky — instantní
      // čerstvá data, ať uživatel nikdy nečeká (T2.2 lease brání dvojímu běhu,
      // když poller/FGS zrovna běžel). Fire-and-forget, ať nezdrží UI.
      unawaited(BackgroundCgmService.runBackgroundFetchOnce());
      // HC-FG (2026-09-07): Health Connect → server při KAŽDÉM probuzení do
      // popředí (brzda 20 min uvnitř služby + doplnění zameškaných dnů).
      // Dřív to uměla jen obrazovka Garmin/Zdraví po stažení prstem, takže na
      // dohledu svítilo „Health Connect před 149,8 h". Fire-and-forget uvnitř.
      _healthConnectForeground()?.onForeground();
      // 💍 U12 / R5 B: Oura při návratu do popředí (fire-and-forget, brzda
      // 10 min, ⛔ nezdrží CGM sync výš ani budíky níž).
      unawaited(OuraForegroundSync.instance.naPopredi());
      // N-ALARM2 (2026-08-24): nasazení budíků NESMÍ viset na background
      // smyčce — ta drží single-flight lease (takže `runBackgroundFetchOnce`
      // výš se běžně přeskočí) a v Doze nemusí proběhnout vůbec. Návrat do
      // popředí je naopak místo, o kterém VÍME, že proběhne (majitel appku
      // otevírá denně). Běží to fire-and-forget, ať to nezdrží UI.
      unawaited(_reconcileNotifications());
      // I11: dorovnání pending akcí docházejícího inzulínu (snooze /
      // „vyměnil jsem náplň" zmáčknuté v notifikaci).
      unawaited(
        getIt<InsulinCartridgeReminderService>()
            .checkPendingOnStartup()
            .catchError(
              (Object e) =>
                  debugPrint('[Dashboard] I11 reconcile error: $e'),
            ),
      );
      // Rozpor zdroje dat (2026-09) — viz initState. Návrat do popředí je
      // místo, o kterém VÍME, že proběhne (stejný argument jako N-ALARM2);
      // brzda 6 h uvnitř zajistí, že GET nejde při každém přepnutí okna.
      unawaited(DataSourceContradictionNotifier.checkFromServer());
    }
  }

  /// N-ALARM2: nejdřív dorovnat DORUČENÍ + dedup markery a nasadit budíky,
  /// teprve pak pending akce připomínky dávky. Obrácené pořadí by přepsalo
  /// stopu „budík už vystřelil" a připomínka by přišla podruhé.
  Future<void> _reconcileNotifications() async {
    try {
      await BackgroundCgmService.reconcileScheduledNotifications();
    } catch (e) {
      debugPrint('[Dashboard] N-ALARM2 reconcile error: $e');
    }
    await _reconcileDoseReminder();
  }

  /// M17 / K3-4 (V4-D, 26. 9. 2026): jen dorovnání budíků a úklid starých
  /// příznaků z notifikace. ⛔ Nikdy nevkládá dávku a ⛔ neotvírá NFC sken —
  /// `checkPendingOnStartup()` vrací od V4-A vždy `false` a klepnutí na
  /// připomínku (zápis dávky / NFC sken) teď směruje `MainScaffold`
  /// (`NotifTapTarget`). Dřívější větev „openNfc ⇒ showPenScanSheet" byla
  /// mrtvá, proto je pryč.
  Future<void> _reconcileDoseReminder() async {
    try {
      await getIt<InsulinDoseReminderService>().checkPendingOnStartup();
    } catch (e) {
      debugPrint('[Dashboard] N7 reconcile error: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return Scaffold(
      // AUDIT-FIX 2026-06: starý Drawer („burger menu") odstraněn — V3 navigace
      // jde přes Menu tab. Avatar vlevo nahoře nově otevírá Profil.
      appBar: AppBar(
        // V3 DESIGN: topbar — avatar vlevo (otevírá profil), titul, sync badge.
        leading: Builder(
          builder: (ctx) => Center(
            child: GestureDetector(
              onTap: () => ctx.push('/profile'),
              child: Container(
                width: 38,
                height: 38,
                margin: const EdgeInsets.only(left: 14),
                // 🎨 T2-A (PŘEDAT T1-F): akcent z tématu (výchozí měděná).
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: LinearGradient(
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                    colors: [
                      AccentPalette.of(ctx).accentStrong,
                      AccentPalette.of(ctx).accentPress,
                    ],
                  ),
                ),
                alignment: Alignment.center,
                child: Icon(Icons.person,
                    size: 20, color: AccentPalette.of(ctx).onAccent,),
              ),
            ),
          ),
        ),
        leadingWidth: 56,
        // ⭐ U12 / B8: nadpis = popisek záložky dole („Přehled" / „Overview");
        // dřív v EN „Dashboard" × lišta „Overview".
        title: Text(l10n.navOverview),
        actions: [
          // 🧩 T2-A (T1-05): úprava přehledu — pořadí a skrývání karet.
          IconButton(
            key: const ValueKey<String>('t2a_dash_edit_button'),
            tooltip: l10n.t2aDashEditTitle,
            icon: const Icon(Icons.tune, size: 20),
            onPressed: () => unawaited(openDashboardLayoutEditor(context)),
          ),
          // ⭐ V2b-8 + O-V4O-2 (V5-Z1): „vyžaduje pozornost" — blokované
          // položky (katalog / historie) a ⚠ „nejde odeslat" > 7 dní. Při 0
          // položkách nekreslí nic.
          const SyncPozornostIkona(),
          // M129: Single sync time badge (replaces separate Libre API chip + sync text)
          StreamBuilder<DateTime?>(
            stream: getIt<SyncService>().lastSyncStream,
            builder: (context, snapshot) {
              final lastSync =
                  snapshot.data ?? getIt<SyncService>().lastSyncTime;
              final String text;
              final bool stale;
              if (lastSync == null) {
                text = l10n.cgmAgo(0);
                stale = false;
              } else {
                final ago = DateTime.now().difference(lastSync);
                // ⭐ U12 / B8: stáří syncu přes l10n (dřív česky i v EN).
                if (ago.inMinutes < 1) {
                  text = '< 1 min';
                } else if (ago.inMinutes < 60) {
                  text = l10n.cgmAgo(ago.inMinutes);
                } else if (ago.inHours < 24) {
                  text = l10n.u12AgoHours(ago.inHours);
                } else {
                  text = l10n.u12AgoDays(ago.inDays);
                }
                stale = ago.inMinutes > 15;
              }
              // AUD7-010: tento badge = ČERSTVOST SYNCU (stáří posledního
              // DOKONČENÉHO syncu), NE stáří CGM hodnoty — to je zvlášť přímo u
              // readoutu (AUD7-016). Umí i „partial" stav: sync doběhl, ale ≥1
              // doména (vč. klinické) selhala → varovná oranžová + jiná ikona.
              final bool partial = getIt<SyncService>().lastCompletedWasPartial;
              final Color fg;
              final Color bg;
              final IconData icon;
              if (stale) {
                // Sync neproběhl > 15 min — nejnaléhavější (červená).
                fg = context.gb.bad;
                bg = context.gb.gluLowTint;
                icon = Icons.access_time;
              } else if (partial) {
                // Sync doběhl, ale část dat neprošla — varovná oranžová.
                fg = context.gb.warn;
                bg = context.gb.gluHighTint;
                icon = Icons.sync_problem;
              } else {
                fg = context.gb.text2;
                bg = context.gb.surface3;
                icon = Icons.access_time;
              }
              return Padding(
                padding: const EdgeInsets.only(right: 14),
                // M131: Tap to trigger sync.
                // ⭐ Web 10. kolo (25. 11. 2026, majitel R2): klepnutí otevře
                // panel „Synchronizace“ (co čeká + „Zkusit odeslat znovu“).
                child: GestureDetector(
                  key: const ValueKey<String>('dash_sync_odznak'),
                  onTap: () => unawaited(otevriSyncPanel(context)),
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: bg,
                      borderRadius: BorderRadius.circular(DT.rPill),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(icon, color: fg, size: 13),
                        const SizedBox(width: 5),
                        Text(
                          text,
                          style: TextStyle(
                            fontSize: 11.5,
                            color: fg,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ],
      ),
      // M120: Bottom action buttons removed — replaced by MainScaffold BottomNavigationBar.
      body: SafeArea(
        child: Column(
          children: [
            // M129: Period selector — full width, custom dark styling
            BlocSelector<DashboardBloc, DashboardState, int>(
              selector: (state) => state.selectedHours,
              builder: (context, selectedHours) {
                // V3 DESIGN: segmented control dle CSS `.seg`
                // (surface + border, pill, aktivní = surface3).
                return Padding(
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
                  child: Container(
                    width: double.infinity,
                    decoration: BoxDecoration(
                      color: context.gb.surface,
                      border: Border.all(color: context.gb.border),
                      borderRadius: BorderRadius.circular(DT.rPill),
                    ),
                    padding: const EdgeInsets.all(4),
                    child: Row(
                      children: [3, 12, 24].map((hours) {
                        final isSelected = selectedHours == hours;
                        return Expanded(
                          child: GestureDetector(
                            onTap: () => context
                                .read<DashboardBloc>()
                                .add(DashboardPeriodChanged(hours)),
                            child: Container(
                              padding: const EdgeInsets.symmetric(vertical: 9),
                              decoration: BoxDecoration(
                                color: isSelected
                                    ? context.gb.surface3
                                    : Colors.transparent,
                                borderRadius: BorderRadius.circular(DT.rPill),
                              ),
                              child: Text(
                                '$hours h',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  fontSize: 14,
                                  fontWeight: FontWeight.w600,
                                  color: isSelected ? context.gb.text : context.gb.text2,
                                ),
                              ),
                            ),
                          ),
                        );
                      }).toList(),
                    ),
                  ),
                );
              },
            ),
            Expanded(
              child: BlocBuilder<DashboardBloc, DashboardState>(
                builder: (context, state) {
                  if (state.status == DashboardStatus.loading) {
                    return const Center(child: CircularProgressIndicator());
                  }
                  if (state.status == DashboardStatus.error) {
                    return Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.error_outline, size: 48),
                          const SizedBox(height: 8),
                          Text(state.errorMessage ?? l10n.noData),
                        ],
                      ),
                    );
                  }
                  // T2-A: rozvržení se mění z editoru ⇒ poslouchat, ať se
                  // přehled překreslí hned (bez restartu).
                  return ValueListenableBuilder<DashboardLayout>(
                    valueListenable: DashboardLayoutStore.instance.layout,
                    builder: (context, layout, _) => _DashboardContent(
                      state: state,
                      zastaveneUcely: _zastaveneUcely,
                      layout: layout,
                      scrollController: _scroll, // B7 (M4)
                    ),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _DashboardContent extends StatelessWidget {
  final DashboardState state;

  /// ⛔ Účely, které server zastavil po lhůtě (varianta C3).
  ///
  /// 🪤 19. 9. 2026: pole ⛔ **nesmí být ve stavu téhle třídy** — ta je
  /// `StatelessWidget` a stav drží `_DashboardViewState` o kus výš.
  /// Předává se sem **parametrem**; poprvé jsem ho omylem deklaroval
  /// v `_DashboardViewState` a četl tady ⇒ `Undefined name`.
  /// ⭐ Odchytil to `flutter analyze`, ⛔ ne testy — ⭐ proto je v povinném
  /// bloku a ⛔ proto se ⛔ nikdy neobchází.
  ///
  /// ⭐ Prázdný seznam = nic se nezastavuje ⇒ pásek se ⛔ vůbec nevykreslí.
  final List<ConsentStoppedPurpose> zastaveneUcely;

  /// T2-A: pořadí a viditelnost přesouvatelných karet (výchozí = dnešní).
  final DashboardLayout layout;

  /// ⭐ B7 (M4): controller hlavního seznamu (drží ho `_DashboardViewState`,
  /// ať ho „tap to top" najde i po přestavbě obsahu).
  final ScrollController? scrollController;

  const _DashboardContent({
    required this.state,
    this.zastaveneUcely = const [],
    this.layout = DashboardLayout.defaults,
    this.scrollController,
  });

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    // M20: Bottom inset fix — combine viewInsets (keyboard), viewPadding (notch),
    // systemGestureInsets (gesture nav) + extra padding for safety.
    final mq = MediaQuery.of(context);
    final safeBottom = [
      mq.viewInsets.bottom,
      mq.viewPadding.bottom,
      mq.systemGestureInsets.bottom,
    ].reduce((a, b) => a > b ? a : b);

    // M88: Empty state — no CGM data at all
    if (!state.hasAnyData && state.currentGlucose == null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.sensors_off,
                size: 64,
                color: theme.colorScheme.onSurface.withValues(alpha: 0.3),
              ),
              const SizedBox(height: 16),
              Text(
                l10n.dashboardEmptyTitle,
                style: theme.textTheme.headlineSmall,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              Text(
                l10n.dashboardEmptySubtitle,
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              FilledButton.icon(
                onPressed: () => context.pushNamed('settings'),
                icon: const Icon(Icons.settings),
                label: Text(l10n.dashboardEmptySetupLlu),
              ),
            ],
          ),
        ),
      );
    }

    return ListView(
      controller: scrollController, // B7 (M4)
      padding: EdgeInsets.only(
        left: 16,
        right: 16,
        top: 8,
        bottom: 96 + safeBottom + 16,
      ),
      children: [
        // ═══════════════════════════════════════════════════════════════
        // 🔒 T2-A / O2 A — PEVNÝ HORNÍ BLOK. ⛔ Nejde skrýt ani přesunout
        // (editor „Upravit přehled" ho nenabízí). Pořadí: glykémie (vč.
        // bannerů) → výzva k prioritě senzoru → pruh „aplikace neběží
        // naplno" → léčba hypa → nemoc. Léčba hypa a nemoc byly dřív níž
        // (pod IOB, resp. pod Ourou) — rozhodnutí majitele je dává nahoru.
        // ⭐ Bez hypa a bez nemoci je pořadí na obrazovce 1:1 jako dřív.
        // ═══════════════════════════════════════════════════════════════

        // 1. CGM combined card (value + chart + source)
        CgmCombinedCard(state: state),
        // 🔬 Majitel 13. 11. 2026: jednorázová nabídka darování dat
        // (24 h po prvním Přehledu, „Teď ne“ = za 30 dní, pak nikdy).
        // 16. 11. 2026: ⛔ NE uvnitř CgmCombinedCard — ta má pevnou výšku 312
        // a karta v ní přetékala (Zkušebna: „BOTTOM OVERFLOWED BY 27 PIXELS“,
        // v release by uřízla tlačítka i graf). Proto samostatně pod ní.
        const DarovaniKarta(),
        const SizedBox(height: 12),

        // ⭐ B9 (NOC-OTAZKY B12): karta aktivního inzulinu je skrytá ⇒ box
        // upozornění při korekci i tak, hned pod CGM. Jinak je pod kartou
        // aktivního inzulinu (viz `_movableCard`).
        // ⭐ UX 2026-10-02 (majitel): tlačítko „Korekce" je v kartě
        // aktivního inzulinu ⇒ se skrytou kartou na Přehledu NENÍ (mění
        // B10 / NOC-OTAZKY B12). Kalkulačka korekce je vždy i pod
        // prostředním „+" (`main_scaffold.dart`).
        if (layout.renderOf(DashboardCardIds.iob) !=
            DashboardCardRender.normal)
          UpozorneniKorekceBox(
            upozorneni: upozorneniKorekceProDashboard(state, DateTime.now()),
            margin: const EdgeInsets.only(bottom: 12),
            zavritelny: true,
          ),

        // ⭐ B8.2 (NOC-OTAZKY B26): „Byla to pizza dávka?" — karta jen když
        // server najde neoznačenou dávku > 30 min po jídle s první dávkou
        // (do 6 h). Offline / nic ⇒ nic. ⛔ Výpočet ani alarmy nemění.
        const PizzaDavkaDotazKarta(
          key: ValueKey<String>('b8_pizza_davka_dotaz'),
          margin: EdgeInsets.only(bottom: 12),
        ),

        // ⭐ B11 (M-089): „✔ Dávka X U zapsána v HH:MM — dnešní připomínka
        // (HH:MM) zrušena." do konce dne (DK11). Jinak nic. ⛔ Výpočet ani
        // alarmy nemění.
        const PripominkaDavkyZrusenaRadek(
          key: ValueKey<String>('b11_pripominka_zrusena'),
          margin: EdgeInsets.only(bottom: 12),
        ),

        // 🆕 O1 → c (25. 9. 2026): dva čerstvé senzory a priorita NENÍ
        // nastavená ⇒ alarmy hlídají oba a appka se JEDNOU zeptá, který je
        // hlavní. Hned pod glykémií (v popředí), ale ⛔ ne nad ní. Mimo
        // `CgmCombinedCard` (ta má pevnou výšku). Když se výzva netýká,
        // widget je `SizedBox.shrink()`.
        CgmPriorityPromptCard(
          freshSourceIds: <String>[
            for (final s in state.freshSourceReadings) s.source,
          ],
          onChosen: () =>
              unawaited(context.read<DashboardBloc>().reloadCgmPreference()),
        ),

        // ⚠️ 19. 9. 2026 — TRVALÝ pásek „aplikace neběží celá".
        //
        // ⭐ POZICE JE ROZHODNUTÍ, ⛔ ne náhoda: **hned pod glykémií**.
        //   • ⛔ NAD CGM kartu ne — glykémie musí zůstat první věcí na
        //     obrazovce. ⭐⭐ *Administrativa ⛔ nikdy nesmí odsunout číslo,
        //     kvůli kterému člověk appku otevírá.*
        //   • ⛔ Na konec seznamu taky ne — tam by ho nikdo nenašel a
        //     z „informujeme pořád" by bylo „schovali jsme to".
        //
        // ⛔ Prázdný seznam ⇒ `SizedBox.shrink()` ⇒ koho se to netýká,
        // ⛔ ani nepozná, že tahle funkce existuje.
        if (zastaveneUcely.isNotEmpty) ...[
          PasekAppkaNebeziCela(zastavene: zastaveneUcely),
          const SizedBox(height: 12),
        ],

        // M193 → 2026-06-16: Léčba hypo na dashboardu jen při nízké glykémii
        // (< 4 mmol/L); jinak je dostupná pod „+" akčním sheetem.
        //
        // 🔴 10. 9. 2026: karta uměla napsat „Glykémie 3.5 mmol/L — zaznamenat
        // léčbu" ze 14 dní staré hodnoty. Druhé místo na Přehledu, kde se
        // kreslila „aktuální glykémie" jako číslo.
        //   • ⛔ číslo se nad hodinu NEPŘEDÁVÁ (cgmValue: null → titulek
        //     zůstane obecný „Zaznamenat léčbu hypoglykémie"),
        //   • ⭐ ale karta se NESKRÝVÁ. Schovat zkratku k léčbě hypo kvůli
        //     stáří dat by byla výměna „matoucí číslo" za „chybějící pomoc" —
        //     a to je horší směr chyby. Fail-open k bezpečí pacienta.
        // 🔒 T2-A (O2 A): pevně nahoře — ⛔ nejde skrýt ani přesunout.
        if ((state.currentGlucose?.value ?? 99) < 4.0) ...[
          _RescueButton(
            cgmValue:
                GlucoseDisplayGate.isDisplayable(state.currentGlucose?.timestamp)
                    ? state.currentGlucose?.value
                    : null,
          ),
          const SizedBox(height: 8),
        ],

        // 📤 O-6 (§3.7 c3 bod 4–5): záznamy z jiného serveru v karanténě ⇒
        // pruh (u dávek „IOB je nemusí obsahovat"), dokud se nerozhodne. DK11 —
        // karanténa nikdy nezmizí potichu. 🔒 Pevně nahoře, ⛔ nejde skrýt.
        // Bez karantény nic. ⛔ Jen text — IOB ani výpočet se nemění.
        const KarantenaPruh(),

        // 2e. M298: Sick Day banner (if detected).
        // 🔒 T2-A (O2 A): pevně nahoře — ⛔ nejde skrýt ani přesunout.
        const _SickDayBanner(),

        // ═══════════════════════════════════════════════════════════════
        // 🧩 T2-A (T1-05): PŘESOUVATELNÉ / SKRÝVATELNÉ karty v pořadí
        // z `layout` (výchozí = dnešní). Skrytá karta s varováním se
        // dočasně ukáže (O2b A), ostatní skryté počítá patička.
        // ═══════════════════════════════════════════════════════════════
        // Klíč = ID karty ⇒ po přesunu si karty ⛔ nevymění stav (např.
        // dvě `WearableIntentGate` Garmin/Oura na prohozených místech).
        for (final id in layout.order)
          for (final (i, w)
              in _movableCard(context, l10n, id, layout.renderOf(id)).indexed)
            KeyedSubtree(key: ValueKey<String>('t2a_card_${id}_$i'), child: w),

        // DK11: nic nezmizí potichu — „Skryté karty: N · Upravit".
        if (layout.hiddenCount > 0)
          DashboardHiddenFooter(
            count: layout.hiddenCount,
            onEdit: () => unawaited(openDashboardLayoutEditor(context)),
          ),
      ],
    );
  }

  /// T2-A: widgety jedné přesouvatelné karty (včetně mezer — 1:1 jako dřív).
  List<Widget> _movableCard(
    BuildContext context,
    AppLocalizations l10n,
    String id,
    DashboardCardRender render,
  ) {
    if (render == DashboardCardRender.none) return const <Widget>[];
    final warningOnly = render == DashboardCardRender.onlyWhenWarning;
    switch (id) {
      case DashboardCardIds.iob:
        // 2. IOB card (Insulin On Board).
        if (warningOnly) return <Widget>[_IobHiddenWarningSlot(iob: state.iob)];
        return <Widget>[
          _IobCard(
            iob: state.iob,
            parametryNenactene: state.iobParametryNenactene, // B7
          ),
          // 🩺 T2-A (PŘEDAT balíku P č. 4): dávka pera „bez velikosti"
          // (Echo Plus) ⇒ IOB může být podhodnocené. ⛔ Jen zobrazení —
          // výpočet IOB se nemění. Bez takové dávky se nekreslí nic.
          const PenUnknownIobWarning(),
          const SizedBox(height: 8),
          // ⭐ B9: upozornění při korekci — pod CGM a aktivním inzulinem.
          // Jen text, ⛔ žádná notifikace, ⛔ nic neblokuje.
          UpozorneniKorekceBox(
            upozorneni: upozorneniKorekceProDashboard(state, DateTime.now()),
            zavritelny: true, // UX 2026-10-02: křížek jen na Přehledu
          ),
        ];
      case DashboardCardIds.cartridge:
        // I11: kompaktní přehled docházejícího inzulínu v náplních pera.
        return <Widget>[CartridgeStatusCard(onlyWhenWarning: warningOnly)];
      case DashboardCardIds.sensor:
        // Životnost CGM senzoru („kolik dní zbývá"). Zobrazí se JEN když má
        // uživatel zadanou výměnu; po přetečení životnosti NEZMIZÍ, jen
        // zežloutne s „možná jste zapomněl(a) zaznamenat výměnu" — s jedinou
        // výjimkou: senzor, který je po životnosti A NEHLÁSÍ DATA, zatímco měří
        // JINÝ, se vypustí (viz hlavička `sensor_status_card.dart`). Když
        // neměří NIC, řádek i výzva zůstávají.
        return <Widget>[SensorStatusCard(onlyWhenWarning: warningOnly)];
      case DashboardCardIds.supplies:
        // Hlídání zásob: upozornění „Dochází" pro senzory/inzulín (skryje se,
        // když nic nedochází). Data ze serveru + zrcadlo pro background monitor.
        return <Widget>[_SupplyStatusCard(onlyWhenWarning: warningOnly)];
      case DashboardCardIds.garmin:
        // M146-docs: HR chart removed from dashboard.
        // TF timeline available on "Zdraví & Aktivita" page.
        //
        // 2c. M142: Garmin CIQ card (watch data).
        // ⭐ 2026-09-09 (M-04): respektuje ZÁMĚR uživatele u Garminu:
        //   • `dont_use` → karta se ⛔ nekreslí vůbec („nemám to" není věc
        //     k řešení),
        //   • `pause`    → karta zůstane, ale bez červené a bez varování,
        //   • `use` / `null` (cache ještě není: čerstvá instalace, offline)
        //     → 🔴 PŘESNĚ jako dnes. Fail-open: nikdo nesmí přijít o kartu
        //     jen proto, že se nestihl načíst záměr.
        // ⛔ Záměr se týká JEN zobrazení wearables — alarmy glykémie, IOB ani
        // CGM sync se tudy neřídí (viz `wearable_intent_gate.dart`).
        // 🧩 T2-A (O3 A): 4 sloty podle volby (výchozí = dnešní 4).
        final garmin = state.garminCIQ;
        if (garmin == null) return const <Widget>[];
        return <Widget>[
          WearableIntentGate(
            sourceKey: WearableSourceIds.garmin,
            builder: (context, intent) {
              if (intent == WearableIntent.dontUse) {
                return const SizedBox.shrink();
              }
              return Column(
                children: [
                  ValueListenableBuilder<List<String>>(
                    valueListenable: DashboardLayoutStore.instance.garminSlots,
                    builder: (context, slots, _) => GarminCiqDashboardCard(
                      data: garmin,
                      paused: intent == WearableIntent.pause,
                      slots: slots,
                      onLongPress: () =>
                          unawaited(openDashboardLayoutEditor(context)),
                    ),
                  ),
                  const SizedBox(height: 8),
                ],
              );
            },
          ),
        ];
      case DashboardCardIds.oura:
        // 2d. M287: Oura Readiness badge (if connected).
        // ⭐ N-4 (audit 2026-09): STEJNÁ brána záměru jako u Garminu výše —
        // dřív se Oura kreslila i při `dont_use` (nekonzistence; Garmin a
        // Health Connect bránu měly).
        //   • `dont_use` → ⛔ nekreslí se (a badge se ani nesestaví, takže
        //     neběží jeho GET na Oura API),
        //   • `pause` → jako dnes: badge nemá žádné varování „data nechodí",
        //     které by bylo co ztišit (readiness/teplota jsou zdravotní
        //     hodnoty, ne dohled nad zdrojem),
        //   • `use` / `null` (cache není) → 🔴 PŘESNĚ jako dnes (fail-open).
        // ⛔ Popisná vrstva — alarmy, IOB ani CGM sync se tudy neřídí.
        return <Widget>[
          WearableIntentGate(
            sourceKey: WearableSourceIds.oura,
            builder: (context, intent) => intent == WearableIntent.dontUse
                ? const SizedBox.shrink()
                : const _OuraReadinessBadge(),
          ),
        ];
      case DashboardCardIds.morningStrain:
        // 2f. M299: Morning Strain badge (if available).
        return const <Widget>[_MorningStrainBadge()];
      case DashboardCardIds.tir:
        // 3. V3 DESIGN: TIR sekce — TirBar + stat dlaždice (Prům/Min/Max).
        //
        // 4. ⛔ ODSTRANĚNO 11. 9. 2026 — řádek s dlaždicí „Δ/min".
        //    Byl to poslední pozůstatek bloku „Quick stats" (M102).
        //    ⭐ NA VÝSLOVNÝ POKYN MAJITELE: „tam je pozůstatek a zůstalo tam
        //    zobrazené rozdíl nějakých dvou hodnot měření — smaž to prosím
        //    celý ten blok."
        //    ⚠️ 7. 9. se u téhle dlaždice rozhodlo, že ZŮSTANE (je naměřená,
        //    ne předpovězená). ⭐ Rozhodnutí z 11. 9. to PŘEBÍJÍ — důvod už
        //    není správnost čísla, ale to, že ho majitel nepoužívá.
        //    🔒 Hlídá `test/presentation/dashboard/cgm_prediction_card_removed_test.dart`.
        return <Widget>[
          SectionLabel(
            l10n.dashboardTirSection(state.selectedHours),
            padding: const EdgeInsets.fromLTRB(2, 10, 2, 10),
          ),
          _TirCard(tir: state.tir, stats: state.stats),
          const SizedBox(height: 12),
        ];
      case DashboardCardIds.appointment:
        // 4a. Odpočet k příští kontrole u lékaře — přesunuto sem (pod kartu TIR,
        // nad sekci „Poslední záznamy") dle zpětné vazby uživatele. Skryje se,
        // když není naplánovaný termín (self-hiding SizedBox.shrink).
        // U5: vlastni sekcni label -> karta "Pristi kontrola" je vizualne
        // oddelena od bloku "Cas v rozmezi" (TIR) a nesplyva s jeho statistikami.
        // Label se ukaze jen kdyz je naplanovany termin (karta nize je jinak
        // self-hiding pres SizedBox.shrink), takze pri prazdnem terminu nevznikne
        // osamocena hlavicka.
        return <Widget>[
          if (state.nextAppointmentAt != null)
            SectionLabel(
              l10n.dashboardAppointmentSection,
              padding: const EdgeInsets.fromLTRB(2, 18, 2, 10),
            ),
          _AppointmentCountdownCard(appointmentAt: state.nextAppointmentAt),
        ];
      case DashboardCardIds.recent:
        // 5. M122: Combined chronological feed (insulin + meals mixed).
        // V3 DESIGN: sekce s labelem.
        return <Widget>[
          SectionLabel(
            l10n.recentRecords,
            padding: const EdgeInsets.fromLTRB(2, 18, 2, 10),
          ),
          _CombinedRecentFeed(recentMeals: state.recentMeals),
        ];
      default:
        // Neznámé ID (nemělo by nastat — `DashboardLayout` je filtruje).
        return const <Widget>[];
    }
  }
}

/// ⭐ B9 (medicínský audit 2026-10): upozornění při korekci pro hlavní
/// obrazovku — volá sdílenou čistou funkci [upozorneniKorekce] při každém
/// překreslení (obnovení dat).
///
/// * CGM jen ČERSTVÁ (≤ 15 min, stejný práh jako „data nejsou stará");
///   stará / žádná ⇒ nic (korekce bez aktuální glykémie se neposuzuje).
/// * Korekční cíl = profil (`target_postmeal`), jinak střed rozmezí.
/// * Rychlost = `trendRateForAlarm` nad řadou vybraného senzoru (bloc).
/// * Poslední nesmazané jídlo z `recentMeals`.
/// * Aktivní inzulin = [DashboardState.iob] (tentýž `IobCalculator` jako
///   karta aktivního inzulinu).
/// ⛔ Jen zobrazení — výpočet dávky, IOB ani alarmy se nemění.
List<UpozorneniKorekce> upozorneniKorekceProDashboard(
  DashboardState state,
  DateTime now,
) {
  final g = state.currentGlucose;
  double? cgm;
  if (g != null &&
      !state.isDataStale &&
      now.difference(g.timestamp).inSeconds <= 15 * 60) {
    cgm = g.value;
  }
  return upozorneniKorekce(
    cgm: cgm,
    korekcniCil: korekcniCilProUpozorneni(
      korekcniCilProfil: state.korekcniCilProfil,
      targetLow: state.targetLow,
      targetHigh: state.targetHigh,
    ),
    rychlost: state.rychlostProUpozorneni,
    posledniJidlo: posledniJidloDo(
      [
        for (final m in state.recentMeals)
          if (!m.isDeleted) m.eventTime,
      ],
      now,
    ),
    iob: state.iob,
    now: now,
  );
}

// ---------------------------------------------------------------------------
// M94: Combined CGM Card (value + spark line + source)
// ---------------------------------------------------------------------------

/// ⭐ VEŘEJNÁ schválně (10. 9. 2026): tuhle kartu musí jít vykreslit v testu.
///
/// Pravidlo „hodnota starší než hodinu se nekreslí" se ⛔ nedá doložit na
/// modelu — model může být správně a obrazovka přesto ukáže číslo. Test proto
/// pumpuje TUHLE kartu a hledá `4.7` na VYKRESLENÉ obrazovce.
/// Viz `test/presentation/dashboard/cgm_value_too_old_test.dart`.
/// ⭐ 1.51.0: o kolik je karta glykémie vyšší, když místo čísla ukazuje panel
/// „Nemáme aktuální glykémii“ (přetečení o 1 px + rezerva na pruhy a větší písmo).
const double _rezervaKartyBezHodnoty = 40;

class CgmCombinedCard extends StatelessWidget {
  final DashboardState state;
  const CgmCombinedCard({super.key, required this.state});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final reading = state.currentGlucose;

    if (reading == null) {
      return AppCard(
        padding: const EdgeInsets.all(24),
        child: Center(child: Text(l10n.noCgmData)),
      );
    }

    // V3 DESIGN: barva dle TIR semaforu (jednotné tokeny).
    final gluColor = context.gb.forGlucose(
      reading.value,
      low: state.targetLow,
      high: state.targetHigh,
    );
    final sourceText = _sourceAndTime(context, reading, state.cgmSource);

    // AUD7-016: stáří AKTUÁLNÍ CGM hodnoty (NE stáří syncu — to je badge v
    // topbaru). Když je hodnota stará (>15 min, isDataStale), readout se ZŠEDNE
    // (ne semaforová barva → nevypadá jako živá terapeutická hodnota), skryje se
    // trend a ukáže se výrazný „stará data" banner.
    // (Do 2026-09-07 se tím potlačovala i karta „~X za 30 min" — ta je smazaná,
    //  viz poznámka u odstraněného `_CgmPredictionText` níž v souboru.)
    final bool stale = state.isDataStale;
    final int staleMinutes =
        DateTime.now().difference(reading.timestamp).inMinutes;

    // 🔴 10. 9. 2026 — TŘETÍ STAV: hodnota starší než hodinu se ⛔ NEKRESLÍ.
    //
    // PROČ: po výpadku Dexcom Share spadla appka na Libre, který neměřil
    // 14 dní, a na Přehledu svítilo velké zelené `4.7 →`. Stáří i zdroj byly
    // napsané drobným písmem vedle — ⭐ appka nelhala, ⚠️ ale hierarchie
    // říkala opak. Rozhodnutí majitele: nad hodinu
    // ⛔ žádné číslo, ⛔ žádná šipka trendu, ⛔ žádná barva „v pásmu".
    // Práh a fail-safe: `core/constants/glucose_display_freshness.dart`.
    //
    // ⛔⛔ JEN ZOBRAZENÍ. Alarmy dál vyhodnocují KAŽDÉ čtení per zdroj
    // (`BackgroundCgmService.checkGlucoseAlarm`, volá ho každý poller sám),
    // IOB a bolus kalkulačka mají vlastní 15min freshness bránu. Nic z toho
    // tímhle příznakem neprochází.
    final bool tooOldToShow =
        !GlucoseDisplayGate.isDisplayable(reading.timestamp);

    // #188 (2026-07): duální CGM — ukaž OBĚ hodnoty jen když právě chodí ≥2
    // rodiny čidel (Libre + Dexcom). freshSourceReadings plní bloc (jen zdroje
    // se čtením ≤15 min); jeden/žádný zdroj → beze změny. Zobrazení nemá vliv na
    // newer-wins/IOB/alarmy — ty dál jedou z currentGlucose (jedno číslo).
    //
    // ⭐ 10. 9. 2026: i tyhle dvě mini-hodnoty projdou stejnou branou. Bloc je
    // sice už filtruje na ≤15 min (tedy vždy pod hodinou), ⛔ ale spoléhat na
    // to, že „jinde je to ošetřené", je přesně ten vzor, který 10. 9. selhal.
    // Brána je jedna a platí pro KAŽDÉ číslo glykémie na téhle kartě.
    final List<CgmSourceReading> dualSources = state.freshSourceReadings
        .where((s) => GlucoseDisplayGate.isDisplayable(s.timestamp))
        .toList();
    final bool dual = dualSources.length >= 2;

    // M132: 300px for CGM card (saved ~60px from TIR+stats compression).
    // ⭐ 1.51.0 (Zkušebna 1. 12. 2026: „BOTTOM OVERFLOWED BY 1.00 PIXELS“):
    // panel „Nemáme aktuální glykémii“ je vyšší než velké číslo ⇒ s pruhem
    // „Není přihlášený žádný senzor“ se karta nevešla a uřízla legendu. Jen
    // v tomhle stavu karta dostane rezervu; běžný stav (číslo) beze změny.
    return SizedBox(
      height: tooOldToShow ? 312 + _rezervaKartyBezHodnoty : 312,
      child: AppCard(
        // T2-A: spodní okraj 10 je teď `SizedBox` uvnitř sloupce (pod
        // legendou), ať do něj může sahat 48dp plocha dotyku ⓘ. Rozvržení
        // i výška grafu 1:1 jako dřív.
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
        child: Column(
          children: [
            // V3 DESIGN: velký readout 58px/800 tnum + trend + zdroj.
            // (M127: šipka trendu jako text — Icon se kreslil jako šedý box.)
            // AUD7-016: u staré hodnoty přebij semaforovou barvu šedou a skryj
            // trend (šipka z neaktuálních dat je zavádějící).
            // #188: když chodí OBĚ čidla, ukaž dvě mini-hodnoty (Libre / Dexcom)
            // místo jedné newer-wins hodnoty, která „blikala" a mátla.
            if (dual)
              _DualCgmReadout(
                sources: dualSources,
                targetLow: state.targetLow,
                targetHigh: state.targetHigh,
              )
            else if (tooOldToShow)
              // ⛔ Nad hodinu: místo čísla prázdný stav s FAKTEM (kdy byla
              // poslední hodnota, proč tam číslo není, co s tím). Zabírá
              // stejné místo jako velký readout — třetí stav musí být vidět
              // stejně silně jako ty dva ostatní, jinak neexistuje.
              CgmValueTooOldPanel(
                lastTimestamp: reading.timestamp,
                sourceLabel: _sourceLabel(context, state.cgmSource),
              )
            else
              BigGlucoseReadout(
                value: reading.value,
                trendText: stale ? null : _trendText(state.trend),
                sourceLine: sourceText,
                targetLow: state.targetLow,
                targetHigh: state.targetHigh,
                color: stale ? context.gb.text3 : null,
              ),
            // AUD7-016: výrazný indikátor staré CGM hodnoty PŘÍMO u readoutu
            // (odlišuje „stará CGM hodnota" od „starý sync" v topbar badge).
            // ⭐ 10. 9. 2026: nad hodinou už tohle říká `CgmValueTooOldPanel`
            // sám a mnohem důrazněji → banner by byl jen druhý hlas o tomtéž.
            if (stale && !tooOldToShow) ...[
              const SizedBox(height: 8),
              _StaleCgmBanner(minutes: staleMinutes),
            ],
            // 2026-07-29: ŽIVÝ CGM zdroj odpojen (Dexcom odhlášen / reset
            // úložiště) — data vozí jen server (zpoždění) a hlavně chybí
            // real-time cesta. Zobrazuje se I KDYŽ data NEJSOU stará — přesně
            // tenhle stav byl dřív úplně neviditelný.
            if (state.cgmSourceWarning != null) ...[
              const SizedBox(height: 8),
              _CgmSourceWarningBanner(message: state.cgmSourceWarning!),
            ],
            // 🔴 U9 (16. 10. 2026): přihlášení k serveru brzy vyprší
            // (< 14 dní) ⇒ žlutý pruh s tlačítkem na přihlášení. Neznámé
            // datum (starý server) ⇒ nic.
            const VyprseniPrihlaseniPruh(),
            // 2026-08-25: SENZORY SI ODPORUJÍ. Dřív appka druhý názor tiše
            // schovala a uživatel netušil, že druhé čidlo tvrdí něco jiného —
            // a to i v okamžiku, kdy se z té hodnoty počítá dávka.
            // Práh je schválně vysoko (viz `cgm_source_priority.dart`): dva CGM
            // se legitimně liší o desetiny a mají proti sobě zpoždění, takže
            // hláška na běžný rozdíl by naučila uživatele ignorovat i tu pravou.
            if (state.cgmDiscrepancy != null) ...[
              const SizedBox(height: 8),
              _CgmDiscrepancyBanner(discrepancy: state.cgmDiscrepancy!),
            ],
            // Preferovaný zdroj přestal měřit → ukazujeme ten druhý. Uživatel
            // musí vědět, že nekouká na to, co si nastavil.
            if (state.cgmPreferenceFellBack &&
                state.cgmPreferenceFellBackFrom != null) ...[
              const SizedBox(height: 6),
              Text(
                l10n.cgmSourceFellBack(state.cgmPreferenceFellBackFrom!),
                textAlign: TextAlign.center,
                style: DT.font(fontSize: 11.5, color: context.gb.text3),
              ),
              // NEW04 / K3-1 (25. 9. 2026): alarmy jdou přes TENTÝŽ výběr
              // jako tahle hodnota (`CgmSourceSelector.selectForAlarm`), takže
              // při výpadku prioritního hlídají podle druhého senzoru — a
              // uživatel to má vědět. Samo zmizí, jakmile prioritní měří.
              Text(
                l10n.dashboardAlarmsFollowThisSensor,
                textAlign: TextAlign.center,
                style: DT.font(fontSize: 11.5, color: context.gb.text3),
              ),
            ],
            // ⛔ SMAZÁNO 2026-09-07: karta „~X za 30 min" (M283). Odstraněno
            // NA VÝSLOVNÝ POKYN MAJITELE, ⛔ ne z vlastní
            // iniciativy — viz CHANGELOG-APK.md, kde je jeho vyjádření doslova.
            // Číslo se počítalo ze DVOU bodů a ořezávalo se na rozsah 1,5–25,
            // takže při prudkém pádu tiše ukázalo uvěřitelných „~1.5".
            // ⭐ Notifikace „predikce hypo" (id 31, `hypo_prediction_alert.dart`)
            // je JINÁ VĚC a ZŮSTÁVÁ.
            const SizedBox(height: 4),
            // Chart takes remaining space
            Expanded(
              child: _CgmZoneChart(
                readings: state.chartReadings,
                color: gluColor,
                displayHours: state.selectedHours,
                targetLow: state.targetLow,
                targetHigh: state.targetHigh,
                smoothingEnabled: state.cgmSmoothingEnabled,
                insulinDoses: state.recentDoses,
                mealEvents: state.recentMeals,
              ),
            ),
            // M130: Legend under chart — V3 tokeny.
            // T2-A (T1-A otázka 5): ⓘ „Vyhlazeno" má 48dp plochu dotyku
            // (`ExpandedHitArea`: nahoru přes popisky osy X, dolů do okraje
            // karty) — ⛔ bez změny výšky grafu. Legenda inzulínu a jídla je
            // `IgnorePointer`, ať rozšířený pás nad ní nebere dotyk.
            // ⛔ Barva inzulínu v legendě = barva markerů dávek v grafu
            // (data) ⇒ zůstává pevná `DT.accent`, nemění se s akcentem.
            const SizedBox(height: 4),
            ExpandedHitArea(
              extendBelow: 10,
              child: Row(
                children: [
                  IgnorePointer(
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        _legendDash(context, context.gb.copper.accent, l10n.dashboardLegendInsulin),
                        const SizedBox(width: 10),
                        _legendDash(context, context.gb.gluIn, l10n.dashboardLegendMeal),
                      ],
                    ),
                  ),
                  const Spacer(),
                  // T1-24 (29. 9. 2026): popisek s vysvětlením „Vyhlazeno"
                  // po ťuknutí (ⓘ). Text beze změny.
                  ChartSmoothingLegend(
                    // C3: dynamický popisek dle přepínače vyhlazování.
                    text: l10n.dashboardChartTarget(
                      mmolUi(context, state.targetLow),
                      mmolUi(context, state.targetHigh),
                      state.cgmSmoothingEnabled
                          ? l10n.dashboardChartSmoothed
                          : l10n.dashboardChartRaw,
                    ),
                    style: DT.font(fontSize: 11, color: context.gb.text3),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 10),
          ],
        ),
      ),
    );
  }

  // M127: Trend direction as text string.
  // Using MockCgmService.trendArrow() which returns Unicode arrows.
  String _trendText(GlucoseTrend trend) {
    return MockCgmService.trendArrow(trend);
  }

  // M130: Legend item — dashed line + label
  Widget _legendDash(BuildContext context, Color color, String label) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          SizedBox(
            width: 14,
            height: 8,
            child: Row(
              children: [
                Container(width: 5, height: 1.5, color: color),
                const SizedBox(width: 2),
                Container(width: 5, height: 1.5, color: color),
              ],
            ),
          ),
          const SizedBox(width: 3),
          Text(label, style: DT.font(fontSize: 11, color: context.gb.text3)),
        ],
      );

  String _sourceAndTime(
    BuildContext context,
    GlucoseReading reading,
    String source,
  ) {
    final l10n = AppLocalizations.of(context)!;
    final minutes = DateTime.now().difference(reading.timestamp).inMinutes;
    final sourceLabel = _sourceLabel(context, source);
    final ago = l10n.cgmAgo(minutes);
    return sourceLabel.isNotEmpty ? '$sourceLabel • $ago' : ago;
  }

  /// Popisek zdroje bez stáří. Vytaženo z [_sourceAndTime] 10. 9. 2026 —
  /// prázdný stav „nemáme aktuální glykémii" potřebuje ŘÍCT ZDROJ, ⛔ ale
  /// nesmí lepit „před X min" k číslu, které se nekreslí.
  String _sourceLabel(BuildContext context, String source) {
    final l10n = AppLocalizations.of(context)!;
    return source == 'libre_api'
        ? l10n.cgmSourceLibreApi
        : source == 'ble'
            ? l10n.cgmSourceBle
            : source == 'nfc'
                ? l10n.cgmSourceNfc
                // AUDIT-FIX 2026-06: indikace Juggluco bridge zdroje.
                // (PA-P3a: „Juggluco" / „Dexcom" = vlastní jména, nepřekládají se.)
                // NEW22 (O2, 26. 9. 2026): most odstraněn, štítek ZŮSTÁVÁ pro
                // historické řádky v lokální DB (⛔ nemazat).
                : source == 'juggluco_bridge'
                    ? 'Juggluco'
                    // #188: Dexcom Share jako druhý CGM zdroj (dřív bez popisku
                    // → Dexcom-only uživatel neviděl u hodnoty žádný zdroj).
                    : source == 'dexcom_share'
                        ? 'Dexcom'
                        // 🔌 Vlna Syai (S1, 27. 10. 2026, DK11): ostatní
                        // zdroje (Syai, budoucí) podle REGISTRU — dřív `''`,
                        // tj. zdroj u hodnoty potichu zmizel.
                        : CgmSourceRegistry.forSourceValue(source)?.label ??
                            '';
  }
}

// ---------------------------------------------------------------------------
// #188 (2026-07): Du\u00e1ln\u00ed CGM readout \u2014 dv\u011b mini-hodnoty (Libre / Dexcom), kdy\u017e
// pr\u00e1v\u011b chod\u00ed OB\u011a \u010didla. Nahrazuje jeden \u201enewer-wins" velk\u00fd readout, kter\u00fd mezi
// zdroji BLIKAL a m\u00e1tl (nap\u0159. Libre 4.5 vs Dexcom 9.5 b\u011bhem zah\u0159\u00edv\u00e1n\u00ed Dexcomu).
// JEN ZOBRAZEN\u00cd \u2014 resolver / IOB / alarmy d\u00e1l pracuj\u00ed s jedn\u00edm \u010d\u00edslem
// (currentGlucose). Nasko\u010d\u00ed jen kdy\u017e bloc dod\u00e1 \u22652 \u010cERSTV\u00c9 rodiny zdroj\u016f.
// ---------------------------------------------------------------------------

class _DualCgmReadout extends StatelessWidget {
  const _DualCgmReadout({
    required this.sources,
    required this.targetLow,
    required this.targetHigh,
  });

  final List<CgmSourceReading> sources;
  final double targetLow;
  final double targetHigh;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // Pro\u010d jsou vid\u011bt dv\u011b hodnoty.
        Row(
          children: [
            Icon(Icons.sensors, size: 13, color: context.gb.text3),
            const SizedBox(width: 5),
            Text(
              l10n.dashboardBothSensorsActive,
              style: DT.font(
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
                color: context.gb.text3,
              ),
            ),
          ],
        ),
        const SizedBox(height: 6),
        for (var i = 0; i < sources.length; i++) ...[
          if (i > 0) const SizedBox(height: 6),
          _DualCgmRow(
            reading: sources[i],
            targetLow: targetLow,
            targetHigh: targetHigh,
          ),
        ],
      ],
    );
  }
}

class _DualCgmRow extends StatelessWidget {
  const _DualCgmRow({
    required this.reading,
    required this.targetLow,
    required this.targetHigh,
  });

  final CgmSourceReading reading;
  final double targetLow;
  final double targetHigh;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final color =
        context.gb.forGlucose(reading.value, low: targetLow, high: targetHigh);
    final minutes = DateTime.now().difference(reading.timestamp).inMinutes;
    return Row(
      children: [
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 9),
        // N\u00e1zev zdroje + st\u00e1\u0159\u00ed (vlevo, pru\u017en\u00e9).
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                _dualSourceLabel(reading.source),
                style: DT.font(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                  color: context.gb.text,
                ),
              ),
              Text(
                l10n.cgmAgo(minutes),
                style: DT.font(fontSize: 11, color: context.gb.text3),
              ),
            ],
          ),
        ),
        // Hodnota + trend + jednotka (vpravo).
        Text(
          mmolUi(context, reading.value),
          style: DT.numStyle(
            fontSize: 34,
            color: color,
            letterSpacing: -1,
            height: 1.0,
          ),
        ),
        if (reading.trend != GlucoseTrend.unknown) ...[
          const SizedBox(width: 6),
          Text(
            MockCgmService.trendArrow(reading.trend),
            style: DT.font(
              fontSize: 20,
              fontWeight: FontWeight.w700,
              color: color,
            ),
          ),
        ],
        const SizedBox(width: 6),
        Text(
          'mmol/L',
          style: DT.font(
            fontSize: 11.5,
            fontWeight: FontWeight.w600,
            color: context.gb.text2,
          ),
        ),
      ],
    );
  }

  // #188: rodina zdroje \u2192 \u010diteln\u00fd popisek (jm\u00e9no senzoru z registru,
  // PA-P3a: vlastn\u00ed jm\u00e9na, nep\u0159ekl\u00e1daj\u00ed se).
  /// 2026-08-25: popisek se bere z registru (`CgmSourceRegistry`), ne z kopie
  /// natvrdo — nový senzor se tak pojmenuje sám.
  static String _dualSourceLabel(String sourceId) =>
      CgmSourceRegistry.byId(sourceId)?.label ?? sourceId;
}

// ---------------------------------------------------------------------------
// AUD7-016: Stale CGM banner \u2014 v\u00fdrazn\u00fd indik\u00e1tor STAR\u00c9 CGM hodnoty (>15 min)
// p\u0159\u00edmo u readoutu. Odli\u0161uje \u201estar\u00e1 CGM hodnota" (tady) od \u201estar\u00fd sync"
// (badge v topbaru) \u2014 dv\u011b r\u016fzn\u00e9 v\u011bci. Predikce/trend jsou u star\u00e9 hodnoty
// potlačeny (viz CgmCombinedCard), a\u0165 appka nenab\u00edz\u00ed terapeutick\u00fd n\u00e1znak z
// neaktu\u00e1ln\u00edch dat.
// ---------------------------------------------------------------------------

class _StaleCgmBanner extends StatelessWidget {
  final int minutes;
  const _StaleCgmBanner({required this.minutes});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final String text;
    if (minutes < 60) {
      text = l10n.dashboardStaleDataMinutes(minutes);
    } else if (minutes < 1440) {
      text = l10n.dashboardStaleDataHours(minutes ~/ 60);
    } else {
      text = l10n.dashboardStaleDataDays(minutes ~/ 1440);
    }
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
      decoration: BoxDecoration(
        color: context.gb.gluHighTint,
        borderRadius: BorderRadius.circular(DT.rChip),
        border: Border.all(color: context.gb.warn.withValues(alpha: 0.5)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.warning_amber_rounded, color: context.gb.warn, size: 15),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              text,
              style: DT.font(
                fontSize: 11.5,
                fontWeight: FontWeight.w700,
                color: context.gb.warn,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// 2026-07-29: ČERVENÉ varování „živý CGM zdroj odpojen". Na rozdíl od
/// [_StaleCgmBanner] se ukazuje i když data NEJSOU stará — protože při
/// odhlášeném Dexcomu je server dál dodává (čerstvá do 15 min), takže dřív
/// nebylo VŮBEC vidět, že telefonní (real-time) cesta je mrtvá. Klepnutím
/// rovnou na Senzory (přihlášení).
// ---------------------------------------------------------------------------
// 🆕 O1 → c (25. 9. 2026) — „KTERÝ SENZOR JE PRO TEBE HLAVNÍ?"
//
// Majitel, doslova *„jednoznačně C"*: vidí-li appka dva
// (nebo víc) známé senzory s čerstvými daty (≤ 15 min) a priorita NENÍ
// nastavená ⇒
//   1. alarmy hlídají VŠECHNY čerstvé senzory (`CgmAlarmSelection.
//      evaluatesAll`) — ⛔ nic se neztiší,
//   2. appka se JEDNOU zeptá, který je prioritní (tahle karta). Volba se
//      uloží STEJNĚ jako v Nastavení (`CgmSourcePreference.save` + best-effort
//      zrcadlo na server) a pak platí K2-1,
//   3. „Později" ⇒ znovu nejdřív za 24 h, mezitím jen nenápadný řádek.
// Rozhodování (kdy ukázat co) je čistá funkce `CgmPriorityPrompt.decide`.
// ---------------------------------------------------------------------------

/// Text otázky (PA-P3a: texty v ARB `cgmPriorityPrompt…`). Doplňující věta
/// pod otázkou = `cgmPriorityPromptInterim`, tlačítko „Později" =
/// `cgmPriorityPromptLater`, nenápadný řádek po „Později" =
/// `cgmPriorityPromptReminder`.
String cgmPriorityPromptQuestion(AppLocalizations l10n, List<String> labels) {
  final seznam = labels.join(', ');
  return labels.length == 2
      ? l10n.cgmPriorityPromptQuestionTwo(seznam)
      : l10n.cgmPriorityPromptQuestionMany(seznam);
}

class CgmPriorityPromptCard extends StatefulWidget {
  const CgmPriorityPromptCard({
    super.key,
    required this.freshSourceIds,
    this.onChosen,
    this.clock,
    this.mirrorToServer,
  });

  /// ID zdrojů (z registru) s čerstvými daty — `DashboardState.
  /// freshSourceReadings`. Neznámé zdroje se nepočítají.
  final List<String> freshSourceIds;

  /// Po uložení volby (dashboard si znovu načte prioritu).
  final VoidCallback? onChosen;

  /// Hodiny (testy „Později ⇒ 24 h klid").
  final DateTime Function()? clock;

  /// Zrcadlení volby na server. Výchozí = `ProfileRepository.updateProfile`
  /// jako v Nastavení; při selhání lokální volba platí a zůstane příznak
  /// „čeká na odeslání" (`CgmPriorityServerSync`, V4-D).
  final Future<void> Function(CgmSourcePreference next)? mirrorToServer;

  @override
  State<CgmPriorityPromptCard> createState() => _CgmPriorityPromptCardState();
}

class _CgmPriorityPromptCardState extends State<CgmPriorityPromptCard> {
  /// `null` = ještě nenačteno ⇒ nic neukazovat (žádné bliknutí karty).
  CgmSourcePreference? _pref;
  DateTime? _snoozedUntil;
  bool _busy = false;

  DateTime _now() => (widget.clock ?? DateTime.now)();

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void didUpdateWidget(covariant CgmPriorityPromptCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Prioritu mohl uživatel mezitím změnit v Nastavení ⇒ při změně sady
    // čerstvých zdrojů ji načti znovu.
    if (oldWidget.freshSourceIds.join(',') != widget.freshSourceIds.join(',')) {
      unawaited(_load());
    }
  }

  Future<void> _load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final pref = await CgmSourcePreference.load(prefs);
      final until = CgmPriorityPrompt.loadSnoozedUntil(prefs);
      if (!mounted) return;
      setState(() {
        _pref = pref;
        _snoozedUntil = until;
      });
    } catch (_) {
      // Výzva je jen doplněk — alarmy na ní nezávisí (hlídají oba senzory).
    }
  }

  static Future<void> _mirrorDefault(CgmSourcePreference next) async {
    if (!getIt.isRegistered<ProfileRepository>()) return;
    await getIt<ProfileRepository>().updateProfile(
      <String, dynamic>{
        'data_source_preferences': <String, dynamic>{'cgm': next.toJson()},
      },
    );
  }

  Future<void> _choose(String sourceId) async {
    if (_busy) return;
    setState(() => _busy = true);
    // Zachyť PŘED prvním `await` (po odmontování už `widget` nejde číst).
    final mirror = widget.mirrorToServer ?? _mirrorDefault;
    try {
      final prefs = await SharedPreferences.getInstance();
      final next = await CgmPriorityPrompt.choose(prefs, sourceId);
      // ⭐ V4-F2 Předat 1 (V4-D, 26. 9. 2026): zrcadlo na server jde přes
      // `CgmPriorityServerSync.saveAndPush` jako v Nastavení → Senzory.
      // Ten PŘED odesláním zapíše příznak „čeká na odeslání" a při chybě ho
      // nechá ⇒ příští otevření Senzorů (`hydrate`) starší serverovou volbou
      // volbu z výzvy ⛔ NEPŘEPÍŠE (dřív `catch (_) {}` bez příznaku ⇒
      // offline volba se ztratila a alarmy by se vrátily k jinému senzoru).
      // Spouští se HNED (ne až po kontrole `mounted`), aby se příznak zapsal
      // i když obrazovka mezitím zmizí. Uložení je idempotentní (`choose`
      // už uložil totéž). Při chybě sítě nehází.
      final odeslani = CgmPriorityServerSync.saveAndPush(
        prefs,
        next,
        put: (_) => mirror(next),
      );
      if (mounted) {
        setState(() {
          _pref = next;
          _snoozedUntil = null;
        });
        widget.onChosen?.call();
      }
      await odeslani;
    } catch (_) {
      // Uložení selhalo ⇒ priorita zůstává nenastavená ⇒ alarmy dál hlídají
      // všechny senzory (fail-safe) a výzva zůstane vidět.
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _later() async {
    final now = _now();
    try {
      final prefs = await SharedPreferences.getInstance();
      await CgmPriorityPrompt.snooze(prefs, now: now);
    } catch (_) {
      // Nepodařilo se uložit ⇒ aspoň do restartu obrazovky nech klid.
    }
    if (!mounted) return;
    setState(() => _snoozedUntil = now.add(CgmPriorityPrompt.snoozeFor));
  }

  @override
  Widget build(BuildContext context) {
    final pref = _pref;
    if (pref == null) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final sources = CgmPriorityPrompt.knownSources(widget.freshSourceIds);
    final mode = CgmPriorityPrompt.decide(
      preference: pref,
      freshSourceIds: sources,
      snoozedUntil: _snoozedUntil,
      now: _now(),
    );
    if (mode == CgmPriorityPromptMode.hidden) return const SizedBox.shrink();
    if (mode == CgmPriorityPromptMode.reminder) {
      // Nenápadný řádek; klepnutí otázku znovu otevře.
      return Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: InkWell(
          onTap: () => setState(() => _snoozedUntil = null),
          borderRadius: BorderRadius.circular(DT.rChip),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 4),
            child: Row(
              children: [
                Icon(Icons.sensors, size: 14, color: context.gb.text3),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.cgmPriorityPromptReminder,
                    style: DT.font(fontSize: 11.5, color: context.gb.text3),
                  ),
                ),
                Icon(
                  Icons.chevron_right_rounded,
                  size: 16,
                  color: context.gb.text3,
                ),
              ],
            ),
          ),
        ),
      );
    }

    // CgmPriorityPromptMode.ask — výrazná karta s otázkou.
    final labels = <String>[
      for (final id in sources) CgmSourceRegistry.byId(id)?.label ?? id,
    ];
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: AppCard(
        // 🎨 T2-A (PŘEDAT T1-F): akcent z tématu.
        borderColor: AccentPalette.of(context).accent,
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  Icons.sensors,
                  size: 18,
                  color: AccentPalette.of(context).accent,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    cgmPriorityPromptQuestion(l10n, labels),
                    style: DT.font(
                      color: context.gb.text, fontSize: 13.5,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              l10n.cgmPriorityPromptInterim,
              style: DT.font(fontSize: 11.5, color: context.gb.text3),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                for (var i = 0; i < sources.length; i++)
                  FilledButton(
                    key: ValueKey<String>('cgm_priority_${sources[i]}'),
                    onPressed:
                        _busy ? null : () => unawaited(_choose(sources[i])),
                    child: Text(labels[i]),
                  ),
                TextButton(
                  key: const ValueKey<String>('cgm_priority_later'),
                  onPressed: _busy ? null : () => unawaited(_later()),
                  child: Text(l10n.cgmPriorityPromptLater),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _CgmSourceWarningBanner extends StatelessWidget {
  final String message;
  const _CgmSourceWarningBanner({required this.message});

  Future<void> _otevrit(BuildContext context) async {
    final bloc = context.read<DashboardBloc>();
    await context.push(cgmVarovaniCil(message));
    if (!bloc.isClosed) bloc.add(DashboardCgmSourceCheckRequested());
  }

  @override
  Widget build(BuildContext context) {
    // ⭐ U12 / B2: „senzor jen v telefonu chybí, hodnoty i alarmy jdou ze
    // serveru" je INFORMACE ⇒ žlutě; červená zůstává stavům, kdy alarmy
    // opravdu neběží.
    // 🔌 D-6 (27. 10. 2026): varování Syai „odesílatel" (hodnoty se berou
    // dál) a mlčící Syai při chodících ostatních hodnotách = taky INFORMACE.
    final barva = jePruhBezSenzoruInformativni(message) ||
            jeSyaiPruhInformativni(message)
        ? context.gb.warn
        : context.gb.bad;
    return GestureDetector(
      key: const Key('cgm_source_warning_banner'),
      // 🔴 U9 (incident 16. 10. 2026): „není přihlášená k serveru" vede na
      // PŘIHLÁŠENÍ (dřív na senzor, kde nebylo co opravit). Po návratu hned
      // přepočítat — pruh zmizí bez restartu appky.
      onTap: () => unawaited(_otevrit(context)),
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
        decoration: BoxDecoration(
          color: barva.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(DT.rChip),
          border: Border.all(color: barva.withValues(alpha: 0.6)),
        ),
        child: Row(
          children: [
            Icon(Icons.link_off_rounded, color: barva, size: 15),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                // TODO l10n (PA-P3a: ponecháno — text skládá DashboardBloc
                // bez BuildContextu, viz záznam PA-P3a)
                message,
                style: DT.font(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w700,
                  color: barva,
                ),
              ),
            ),
            Icon(Icons.chevron_right_rounded, color: barva, size: 16),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 2026-08-25: SENZORY SI ODPORUJÍ.
//
// ZÁMĚRNĚ „warn" (žlutá), ne „bad" (červená): tohle NENÍ porucha ani hypo, je
// to informace, že druhé čidlo tvrdí něco jiného. Červená by konkurovala
// alarmům a znecitlivěla by uživatele na ně.
//
// Text ukazuje OBĚ hodnoty i s názvy senzorů — jen „senzory se neshodují" by
// bylo k ničemu; člověk potřebuje vědět, co tvrdí ten druhý, aby se rozhodl.
// Práh viz `core/services/cgm_source_priority.dart` (max 1,7 mmol/L / 15 %).
// ---------------------------------------------------------------------------

class _CgmDiscrepancyBanner extends StatelessWidget {
  const _CgmDiscrepancyBanner({required this.discrepancy});

  final CgmDiscrepancy discrepancy;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
      decoration: BoxDecoration(
        color: context.gb.warn.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(DT.rChip),
        border: Border.all(color: context.gb.warn.withValues(alpha: 0.6)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.compare_arrows_rounded, color: context.gb.warn, size: 15),
          const SizedBox(width: 6),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  l10n.cgmSourceDisagreement(
                    discrepancy.lower.label,
                    mmolUi(context, discrepancy.lower.value),
                    discrepancy.higher.label,
                    mmolUi(context, discrepancy.higher.value),
                  ),
                  style: DT.font(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: context.gb.warn,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  l10n.cgmSourceDisagreementHint,
                  style: DT.font(fontSize: 11, color: context.gb.text3),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// M95: CGM chart with colored glucose zones + threshold lines.
/// M114: Dynamic Y axis, dynamic thresholds, respects selectedHours.
class _CgmZoneChart extends StatelessWidget {
  const _CgmZoneChart({
    required this.readings,
    required this.color,
    this.displayHours = 3,
    this.targetLow = 3.9,
    this.targetHigh = 10.0,
    this.smoothingEnabled = true,
    this.insulinDoses = const [],
    this.mealEvents = const [],
  });

  final List<GlucoseReading> readings;
  final Color color;
  final int displayHours;
  final double targetLow;
  final double targetHigh;
  final bool smoothingEnabled; // C3: vyhlazovat křivku?
  final List<InsulinDoseRow> insulinDoses; // M130
  final List<MealEventEntity> mealEvents; // M130

  @override
  Widget build(BuildContext context) {
    if (readings.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;

    final spots = <FlSpot>[];
    final now = DateTime.now();
    // M114: Use displayHours (was hardcoded 8h — caused 24h to show nothing).
    final cutoff = now.subtract(Duration(hours: displayHours));
    for (int i = 0; i < readings.length; i++) {
      if (readings[i].timestamp.isAfter(cutoff)) {
        final minutesAgo =
            now.difference(readings[i].timestamp).inMinutes.toDouble();
        spots.add(FlSpot(-minutesAgo, readings[i].value));
      }
    }
    spots.sort((a, b) => a.x.compareTo(b.x));

    // AUDIT-FIX 2026-06 v2: 3-bodový klouzavý průměr před vykreslením
    // (audit §4.4 „chlupatá křivka") — nativní Libre app křivku vyhlazuje,
    // my jsme kreslili raw body 1:1. Vyhlazení je čistě vizuální, raw
    // hodnoty v DB i metriky zůstávají nedotčené. Kraje se nechávají raw.
    // C3: vyhlazení jen když je přepínač zapnutý; jinak surové body.
    final smoothed = smoothingEnabled ? _movingAverage3(spots) : spots;

    // BUG-011: Downsample for 24h to max ~144 points (every 10min)
    List<FlSpot> displaySpots = smoothed;
    if (displayHours >= 24 && smoothed.length > 150) {
      displaySpots = [];
      for (int i = 0; i < smoothed.length; i++) {
        if (i % 2 == 0 || i == smoothed.length - 1) {
          displaySpots.add(smoothed[i]);
        }
      }
    }

    if (displaySpots.isEmpty) return const SizedBox.shrink();

    // M114+M116: Dynamic Y axis based on data range.
    // Padding: 1.0 mmol/L around data extremes and threshold lines.
    final dataValues = displaySpots.map((s) => s.y);
    final dataMin = dataValues.reduce((a, b) => a < b ? a : b);
    final dataMax = dataValues.reduce((a, b) => a > b ? a : b);
    double chartMinY = ((dataMin - 1.0) * 2).floorToDouble() / 2;
    double chartMaxY = ((dataMax + 1.0) * 2).ceilToDouble() / 2;
    // Ensure thresholds are visible with padding
    if (chartMinY > targetLow - 1.0) {
      chartMinY = ((targetLow - 1.0) * 2).floorToDouble() / 2;
    }
    if (chartMaxY < targetHigh + 1.0) {
      chartMaxY = ((targetHigh + 1.0) * 2).ceilToDouble() / 2;
    }
    chartMinY = chartMinY.clamp(2.0, 20.0);
    chartMaxY = chartMaxY.clamp(4.0, 22.0);
    if (chartMaxY - chartMinY < 4.0) chartMaxY = chartMinY + 4.0;

    // Time axis interval: fewer labels for longer periods
    final timeInterval =
        displayHours <= 3 ? 60.0 : (displayHours <= 12 ? 120.0 : 240.0);

    return LineChart(
      LineChartData(
        // M114: Dynamic Y range
        minY: chartMinY,
        maxY: chartMaxY,
        // AUDIT-FIX 2026-06: PEVNÉ okno osy X = celé zvolené období (3/12/24 h).
        // Dřív se osa X dopočítávala jen z rozsahu dat → při řídkých datech
        // vypadaly 3 h, 12 h i 24 h stejně a přepínání „nic nedělalo".
        // x = záporné minuty od teď (0 = teď, -displayHours*60 = začátek okna).
        minX: -displayHours * 60.0,
        maxX: 0,
        // V3 DESIGN: mřížka a prahy v tokenech (border / TIR semafor).
        gridData: FlGridData(
          show: true,
          drawVerticalLine: true,
          verticalInterval: timeInterval,
          getDrawingVerticalLine: (value) => FlLine(
            color: context.gb.border.withValues(alpha: 0.6),
            strokeWidth: 0.8,
            dashArray: [3, 5],
          ),
          drawHorizontalLine: true,
          horizontalInterval: 1.0,
          getDrawingHorizontalLine: (value) {
            // M114: Threshold lines from user settings
            if ((value - targetLow).abs() < 0.01 ||
                (value - targetHigh).abs() < 0.01) {
              return FlLine(
                color: value < (targetLow + targetHigh) / 2
                    ? context.gb.gluLow.withValues(alpha: 0.5)
                    : context.gb.gluHigh.withValues(alpha: 0.5),
                strokeWidth: 1.5,
                dashArray: [5, 3],
              );
            }
            return FlLine(
              color: context.gb.border.withValues(alpha: 0.8),
              strokeWidth: 0.8,
              dashArray: [3, 5],
            );
          },
        ),
        borderData: FlBorderData(show: false),
        lineTouchData: const LineTouchData(enabled: false),
        // M96: Y axis labels every 1 mmol/L
        titlesData: FlTitlesData(
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 32,
              interval: 1.0,
              getTitlesWidget: (value, _) {
                // M114: Skip boundary values (dynamic range)
                if (value <= chartMinY || value >= chartMaxY) {
                  return const SizedBox.shrink();
                }
                // Show only whole numbers
                if (value == value.roundToDouble()) {
                  return Text(
                    value.toInt().toString(),
                    // V3 DESIGN: popisky os v text3
                    style: TextStyle(fontSize: 10, color: context.gb.text3),
                  );
                }
                return const SizedBox.shrink();
              },
            ),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 22,
              interval: timeInterval,
              getTitlesWidget: (value, _) {
                final minutesAgo = -value.round();
                if (minutesAgo > 0 && minutesAgo % timeInterval.round() == 0) {
                  return Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text(
                      dashboardChartTimeLabel(now, minutesAgo),
                      // V3 DESIGN: popisky os v text3
                      style: TextStyle(
                        fontSize: 9,
                        color: context.gb.text3,
                      ),
                    ),
                  );
                }
                return const SizedBox.shrink();
              },
            ),
          ),
          topTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          rightTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
        ),
        // M114: Zones from user settings — V3 DESIGN: TIR semafor tokeny.
        rangeAnnotations: RangeAnnotations(
          horizontalRangeAnnotations: [
            HorizontalRangeAnnotation(
              y1: chartMinY,
              y2: targetLow,
              color: context.gb.gluLow.withValues(alpha: 0.06),
            ),
            HorizontalRangeAnnotation(
              y1: targetLow,
              y2: targetHigh,
              color: context.gb.gluIn.withValues(alpha: 0.05),
            ),
            HorizontalRangeAnnotation(
              y1: targetHigh,
              y2: chartMaxY,
              color: context.gb.gluHigh.withValues(alpha: 0.06),
            ),
          ],
        ),
        // M130: Vertical markers for insulin (orange) and meals (green)
        extraLinesData: ExtraLinesData(
          verticalLines: _buildEventMarkers(context, displaySpots, l10n),
        ),
        // M130: Multicolor line — segments colored by glucose zone
        lineBarsData: _buildColoredSegments(context, displaySpots, smoothingEnabled),
      ),
    );
  }

  // AUDIT-FIX 2026-06 v2 / C3 (2026-06-17): vážený 5-bodový klouzavý průměr
  // [1,2,3,2,1]/9 (uprostřed), s 3-bodovým [1,2,1]/4 u krajů. Silnější než
  // původní rovnoměrný 3-bodový průměr, takže rozdíl ZAPNUTO↔VYPNUTO je na
  // 5min CGM datech jasně viditelný (uživatel hlásil, že vyhlazení skoro nic
  // nedělalo). X-ové souřadnice (čas) se nemění; KRAJNÍ body zůstávají raw
  // (aktuální/nejstarší hodnota se nesmí posunout). Čistě vizuální — raw
  // hodnoty v DB i metriky zůstávají nedotčené.
  static List<FlSpot> _movingAverage3(List<FlSpot> input) {
    if (input.length < 3) return input;
    // 2026-06-17: DVOJITÝ průchod váženého 5-bodového průměru → výrazně
    // hladší křivka (blíž nativní Libre appce). Tvar zachován, krajní body
    // (nejnovější/nejstarší) se nehýbou. Čistě vizuální — raw data v DB beze změny.
    var data = input;
    // 2026-06-18: 4× průchod (postupně 2→3→4 dle zpětné vazby) → hladší
    // křivka i u řídkých denních dat (mezery z 15min WorkManager fallbacku).
    for (var pass = 0; pass < 4; pass++) {
      data = _smoothPass(data);
    }
    return data;
  }

  static List<FlSpot> _smoothPass(List<FlSpot> input) {
    if (input.length < 3) return input;
    final out = List<FlSpot>.of(input);
    final n = input.length;
    for (int i = 1; i < n - 1; i++) {
      if (i >= 2 && i < n - 2) {
        final avg = (input[i - 2].y +
                2 * input[i - 1].y +
                3 * input[i].y +
                2 * input[i + 1].y +
                input[i + 2].y) /
            9.0;
        out[i] = FlSpot(input[i].x, avg);
      } else {
        final avg =
            (input[i - 1].y + 2 * input[i].y + input[i + 1].y) / 4.0;
        out[i] = FlSpot(input[i].x, avg);
      }
    }
    return out;
  }

  // M130: Build multicolor line segments based on glucose zone.
  List<LineChartBarData> _buildColoredSegments(
    BuildContext context, List<FlSpot> allSpots,
    bool smoothed,
  ) {
    if (allSpots.isEmpty) return [];

    // V3 DESIGN: jednotný TIR semafor (tokeny).
    final colorLow = context.gb.gluLow; // red — below target
    final colorOk = context.gb.gluIn; // green — in range
    final colorHigh = context.gb.gluHigh; // amber — above target

    Color zoneColor(double v) {
      if (v < targetLow) return colorLow;
      if (v > targetHigh) return colorHigh;
      return colorOk;
    }

    final bars = <LineChartBarData>[];
    var segment = <FlSpot>[allSpots.first];
    var segColor = zoneColor(allSpots.first.y);

    void flushSegment() {
      if (segment.isEmpty) return;
      // M150d: Single-point segments → show as dot instead of invisible line
      bars.add(
        LineChartBarData(
          spots: segment,
          // C3 (2026-06-17): křivku zaobli JEN když je vyhlazení ZAPNUTÉ.
          // Při VYPNUTÉM vyhlazení kresli rovné úsečky = skutečná „surová"
          // (zubatá) křivka, aby rozdíl odpovídal přepínači i popisku.
          isCurved: smoothed && segment.length > 2,
          // C3 (2026-06-18): vyšší smoothness = oblejší bezier u vyhlazené
          // křivky (řeší zbylé „kinky" mezi vzdálenějšími body).
          curveSmoothness: smoothed ? 0.5 : 0.35,
          // AUDIT-FIX 2026-06: bez tohoto Bezier křivka „přestřelovala" a dělala
          // smyčky zpět v čase (vizuální záseky na CGM křivce).
          preventCurveOverShooting: true,
          color: segColor,
          barWidth: 2.5,
          dotData: FlDotData(show: segment.length == 1),
          belowBarData: BarAreaData(
            show: true,
            color: segColor.withValues(alpha: 0.08),
          ),
        ),
      );
    }

    for (int i = 1; i < allSpots.length; i++) {
      final c = zoneColor(allSpots[i].y);
      if (c == segColor) {
        segment.add(allSpots[i]);
      } else {
        flushSegment();
        segment = [allSpots[i]];
        segColor = c;
      }
    }
    flushSegment();
    return bars;
  }

  // M130: Build vertical markers for insulin doses and meal events.
  // X axis = negative minutes from now (same as spots).
  List<VerticalLine> _buildEventMarkers(
    BuildContext context, List<FlSpot> spots,
    AppLocalizations l10n,
  ) {
    if (spots.isEmpty) return [];

    final now = DateTime.now();
    final cutoff = now.subtract(Duration(hours: displayHours));
    final lines = <VerticalLine>[];

    // Insulin markers — orange dashed with dose label
    // 💉 B7 (M6, 30. 9. 2026): prostřik pera („test průtoku") se v grafu
    // ⛔ NEKRESLÍ — majitel: „to tam nepatří, nevypadá to dobře". Skutečné
    // dávky beze změny. (Do 1.20.0 šedá čára s popiskem, M38 / Q21 B.)
    for (final dose in dashboardChartDoses(insulinDoses)) {
      final t = dose.timestamp;
      if (t.isBefore(cutoff) || t.isAfter(now)) continue;
      final x = -now.difference(t).inMinutes.toDouble();
      // V3 DESIGN: marker inzulínu v accent (copper).
      final markerColor = dashboardDoseMarkerColor(dose, context.gb);
      lines.add(
        VerticalLine(
          x: x,
          color: markerColor.withValues(alpha: 0.7),
          strokeWidth: 1.2,
          dashArray: [4, 4],
          label: VerticalLineLabel(
            show: true,
            alignment: Alignment.topRight,
            padding: const EdgeInsets.only(left: 2, bottom: 2),
            style: TextStyle(
              fontSize: 8,
              color: markerColor,
              fontWeight: FontWeight.w600,
            ),
            labelResolver: (_) => dashboardDoseMarkerLabel(l10n, dose),
          ),
        ),
      );
    }

    // Meal markers — green dashed (no label to avoid clutter)
    for (final meal in mealEvents) {
      final t = meal.eventTime;
      if (t.isBefore(cutoff) || t.isAfter(now)) continue;
      final x = -now.difference(t).inMinutes.toDouble();
      // V3 DESIGN: marker jídla v gluIn.
      lines.add(
        VerticalLine(
          x: x,
          color: context.gb.gluIn.withValues(alpha: 0.5),
          strokeWidth: 1.0,
          dashArray: [4, 4],
        ),
      );
    }

    return lines;
  }
}

// ---------------------------------------------------------------------------
// \u26D4 2026-09-07: `_CgmPredictionText` (M283 \u2014 karta \u201E~X za 30 min" nad grafem)
// SMAZ\u00C1NA NA V\u00DDSLOVN\u00DD POKYN MAJITELE, \u26D4 ne z vlastn\u00ED iniciativy. Jeho
// vyj\u00E1d\u0159en\u00ED doslova je v `docs/changelog/CHANGELOG-APK.md`.
//
// PRO\u010C to bylo nebezpe\u010Dn\u00E9: trend se po\u010D\u00EDtal ze DVOU bod\u016F (posledn\u00ED vs. t\u0159et\u00ED
// od konce) a v\u00FDsledek se o\u0159ez\u00E1val na rozsah 1,5\u201325 \u2014 p\u0159i prudk\u00E9m p\u00E1du tedy
// m\u00EDsto \u201Emimo rozsah" ti\u0161e uk\u00E1zal uv\u011B\u0159iteln\u00FDch \u201E~1.5".
//
// \u26D4 NEVRACET bez pokynu majitele. Hl\u00EDd\u00E1 to
//    `test/presentation/dashboard/cgm_prediction_card_removed_test.dart`.
// \u2B50 Predik\u010Dn\u00ED NOTIFIKACE \u201Ehroz\u00ED hypo" (id 31) je JIN\u00C1 V\u011AC, \u017Eije
//    v `core/services/hypo_prediction_alert.dart` a Z\u016EST\u00C1V\u00C1.
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// M287: Oura Readiness badge (lightweight — fetches from API)
// ---------------------------------------------------------------------------

class _OuraReadinessBadge extends StatefulWidget {
  const _OuraReadinessBadge();

  @override
  State<_OuraReadinessBadge> createState() => _OuraReadinessBadgeState();
}

class _OuraReadinessBadgeState extends State<_OuraReadinessBadge>
    with ObnovaPrehleduMixin<_OuraReadinessBadge> {
  OuraLatest? _data;

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst (server Ouru stahuje
  /// i sám — dřív se nová data ukázala jen po syncu z telefonu).
  @override
  void naObnovuPrehledu() => unawaited(_load());

  @override
  void initState() {
    super.initState();
    _load();
    // ⭐ U12 / R5 B (H2): po syncu při otevření appky (nová data) přenačíst —
    // dřív se odznak načetl jen jednou a zůstal starý, dokud se stránka
    // nepostavila znovu.
    OuraForegroundSync.instance.obnovaOdznaku.addListener(_load);
  }

  @override
  void dispose() {
    OuraForegroundSync.instance.obnovaOdznaku.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final api = getIt<OuraApiClient>();
      final data = await api.getLatest();
      if (mounted && data.available) {
        setState(() => _data = data);
      }
    } catch (_) {
      // Oura not connected or error — silently skip
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_data == null) return const SizedBox.shrink();

    final temp = _data!.temperatureDeviation;
    final tempWarn = temp != null && temp > 0.5;
    final readiness = _data!.readinessScore;

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: Row(
            children: [
              const Text(
                '\uD83D\uDFE3',
                style: TextStyle(fontSize: 16),
              ),
              const SizedBox(width: 8),
              if (readiness != null) ...[
                Text(
                  'Readiness: $readiness',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w500,
                    color: readiness >= 70
                        ? SemanticColors.ouraGood
                        : readiness >= 50
                            ? SemanticColors.ouraElevated
                            : SemanticColors.ouraHigh,
                  ),
                ),
                const SizedBox(width: 12),
              ],
              if (temp != null)
                Text(
                  '${tempWarn ? '\u26A0\uFE0F ' : ''}Temp: ${temp >= 0 ? '+' : ''}${mmolUi(context, temp)}\u00B0C'
                  '${tempWarn ? ' (zv\u00FD\u0161en\u00E1!)' : ''}',
                  style: TextStyle(
                    fontSize: 11,
                    color: tempWarn
                        ? SemanticColors.ouraHigh
                        : context.gb.text3,
                    fontWeight: tempWarn ? FontWeight.w600 : FontWeight.normal,
                  ),
                ),
              const Spacer(),
              if (_data!.lastDate != null)
                Text(
                  _data!.lastDate!.substring(5),
                  style: TextStyle(
                    fontSize: 10,
                    color: context.gb.text3,
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// M298: Sick Day Banner — shows when Oura detects illness/strain
// ---------------------------------------------------------------------------

class _SickDayBanner extends StatefulWidget {
  const _SickDayBanner();

  @override
  State<_SickDayBanner> createState() => _SickDayBannerState();
}

class _SickDayBannerState extends State<_SickDayBanner>
    with ObnovaPrehleduMixin<_SickDayBanner> {
  SickDayResult? _data;
  bool _dismissed = false;

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst.
  @override
  void naObnovuPrehledu() => unawaited(_load());

  @override
  void initState() {
    super.initState();
    _load();
    // ⭐ U12 / R5 B: nová data z Oury ⇒ přenačíst (jako odznak Oury).
    OuraForegroundSync.instance.obnovaOdznaku.addListener(_load);
  }

  @override
  void dispose() {
    OuraForegroundSync.instance.obnovaOdznaku.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final api = getIt<OuraApiClient>();
      final data = await api.getSickDayCheck();
      if (!mounted) return;
      // 🔄 25. 10. 2026: server ODPOVĚDĚL „nemoc už ne" ⇒ banner pryč
      // (dřív visel až do zavření appky). Chyba / offline ⇒ catch níž,
      // poslední stav zůstává (DK11, nic nemizí potichu).
      if (data.detected) {
        setState(() => _data = data);
      } else if (_data != null) {
        setState(() => _data = null);
      }
    } catch (_) {
      // Oura not connected or error — silently skip
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_data == null || _dismissed) return const SizedBox.shrink();

    final severity = _data!.severity ?? 'warning';
    final Color bgColor;
    final Color borderColor;
    final String icon;
    switch (severity) {
      case 'urgent':
        bgColor = SemanticColors.sickDayUrgentBg;
        borderColor = SemanticColors.ouraHigh;
        icon = '\uD83D\uDD34';
      case 'alert':
        bgColor = SemanticColors.sickDayAlertBg;
        borderColor = SemanticColors.ouraElevated;
        icon = '\uD83D\uDFE0';
      default:
        bgColor = SemanticColors.sickDayWarningBg;
        borderColor = SemanticColors.ouraMild;
        icon = '\uD83C\uDF21\uFE0F';
    }

    // ⭐ B27.2 (M-098, 3. 10. 2026): nadpis i text JEN ze serveru
    // (`SickDayResult.nadpis` / `.text`, záloha `kSickDayTextZaloha`).
    // Stupeň mění jen barvu a nadpis, ne radu. Ukazatele (teplota / HRV) jsou
    // v serverovém textu; samostatný řádek jen u staršího serveru bez textu.
    final temp = _data!.tempDeviation;
    final hrvDrop = _data!.hrvDropPct;
    final details = <String>[];
    if (_data!.textServer == null) {
      if (temp != null) {
        // U15 (29. 10. 2026): jen zobrazení desetinné čárky.
        details.add('Teplota +${mmolUi(context, temp)}\u00B0C');
      }
      if (hrvDrop != null && hrvDrop > 5) {
        details.add('HRV \u2193${hrvDrop.toStringAsFixed(0)}%');
      }
    }

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: bgColor,
          border: Border.all(color: borderColor),
          borderRadius: BorderRadius.circular(10),
        ),
        child: Row(
          children: [
            Text(icon, style: const TextStyle(fontSize: 20)),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    _data!.nadpis,
                    key: const Key('sick_day_nadpis'),
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                      color: borderColor,
                    ),
                  ),
                  if (details.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(
                      details.join(' | '),
                      style: const TextStyle(
                        fontSize: 11,
                        color: SemanticColors.onSickDayMuted,
                      ),
                    ),
                  ],
                  const SizedBox(height: 2),
                  Text(
                    _data!.text,
                    key: const Key('sick_day_text'),
                    style: TextStyle(fontSize: 11, color: borderColor),
                  ),
                ],
              ),
            ),
            GestureDetector(
              onTap: () => setState(() => _dismissed = true),
              child:
                  const Icon(Icons.close, size: 18, color: SemanticColors.onSickDayMuted),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// V4-D (26. 9. 2026) — M39 časy osy grafu, M38 prostřik šedě
// ---------------------------------------------------------------------------

/// M39: popisek osy X grafu glykémie. Ticky jsou relativní k „teď"
/// (`minutesAgo` minut zpět), ne na celé hodiny ⇒ popisek musí nést i minuty.
/// Dřív `'HH:00'` ⇒ v 15:47 stálo „14:00" u bodu, který je ze 14:47.
String dashboardChartTimeLabel(DateTime now, int minutesAgo) {
  final dt = now.subtract(Duration(minutes: minutesAgo));
  return '${dt.hour.toString().padLeft(2, '0')}:'
      '${dt.minute.toString().padLeft(2, '0')}';
}

// M38 / Q21 B: popisek prostřiku (test průtoku pera) je v ARB
// `dashboardPrimeDoseLabel` (PA-P3a).

/// M38 / Q21 B: prostřik je na hlavní obrazovce ŠEDĚ (marker i řádek).
/// 🌗 RUN8 B9: TMAVÁ hodnota; v widgetech se bere `context.gb.text3`.
const Color kPrimeDoseColor = DT.text3;

/// Průhlednost celého řádku prostřiku v přehledu (šedě, ale čitelně).
const double kPrimeDoseRowOpacity = 0.6;

/// M38: barva markeru dávky v grafu — prostřik šedě, dávka accent.
/// ⛔ Jen zobrazení: IOB prostřik dál vynechává (`watchRecentForIob`, DK3).
/// 🌗 RUN8 B9: [barvy] z tématu (výchozí tmavé = dnešní hodnoty).
Color dashboardDoseMarkerColor(
  InsulinDoseRow dose, [
  GbColors barvy = GbColors.dark,
]) =>
    dose.isPrime ? barvy.text3 : barvy.copper.accent;

/// 💉 B7 (M6): dávky, které se v grafu glykémie na Přehledu kreslí jako
/// svislé čáry — prostřik pera (`isPrime`) ⛔ ne. ⛔ Jen zobrazení (IOB ani
/// výpočet dávky tohle nečtou).
Iterable<InsulinDoseRow> dashboardChartDoses(Iterable<InsulinDoseRow> doses) =>
    doses.where((d) => !d.isPrime);

/// M38: popisek markeru v grafu. Jednotky podle skutečné přesnosti
/// (7,5 → „7,5U", dřív „8U"); prostřik navíc „test průtoku".
String dashboardDoseMarkerLabel(AppLocalizations l10n, InsulinDoseRow dose) {
  final units = InsulinDoseReminderService.formatUnits(dose.amount);
  return dose.isPrime
      ? '${units}U ${l10n.dashboardPrimeDoseLabel}'
      : '${units}U';
}

/// M38: titulek řádku dávky v přehledu („6 U" / „2 U · test průtoku").
String dashboardDoseRowTitle(AppLocalizations l10n, InsulinDoseRow dose) {
  final units = InsulinDoseReminderService.formatUnits(dose.amount);
  return dose.isPrime
      ? '$units U · ${l10n.dashboardPrimeDoseLabel}'
      : '$units U';
}

/// 💉 B7 (M2): meta řádku jídla v „Posledních záznamech" — porce jako dřív
/// a za ní součet přiřazených dávek („150 g · 2 U"). Bez přiřazené dávky
/// ([soucetDavekU] `null`) jen porce (⛔ žádné „0 U" — neznámo ≠ 0).
///
/// 🔢 RUN5-NAL N10 (31. 10. 2026): [jazyk] jen pro desetinnou čárku porce
/// (cs / sk „150,0 g"); výchozí 'en' = beze změny.
String dashboardMealRowMeta(
  MealEventEntity event,
  double? soucetDavekU, {
  String jazyk = 'en',
}) {
  final porce = '${desetinnaCarkaVTextu('${event.portionValue}', jazyk)} '
      '${event.portionUnit}';
  if (soucetDavekU == null) return porce;
  return '$porce · '
      '${InsulinDoseReminderService.formatUnits(soucetDavekU)} U';
}

/// M125+M258 + M38 (V4-D): řádek dávky v přehledu na hlavní obrazovce.
/// Prostřik (`isPrime`) je šedý s popiskem „test průtoku", aby se na první
/// pohled nepletl se skutečnou dávkou. ⛔ Jen zobrazení (DK3).
class DashboardInsulinDoseRow extends StatelessWidget {
  const DashboardInsulinDoseRow({
    super.key,
    required this.dose,
    this.time,
    this.time2,
  });

  final InsulinDoseRow dose;
  final String? time;
  final String? time2;

  String _typeLabel(AppLocalizations l10n) {
    // M258: Show subtype for rapid doses
    final sub = dose.insulinSubtype;
    if (dose.insulinType == 'rapid' && sub != null && sub.isNotEmpty) {
      if (sub == 'novorapid') return 'NovoRapid';
      if (sub == 'other') return l10n.dashboardDoseRapid;
      return '${sub[0].toUpperCase()}${sub.substring(1)}';
    }
    return dose.insulinType == 'rapid'
        ? l10n.dashboardDoseRapid
        : l10n.dashboardDoseLong;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    // V3 DESIGN: DsListRow (ikona v dlaždici, title/meta, čas vpravo).
    final metaParts = <String>[
      _typeLabel(l10n),
      if (dose.penSerial != null) 'NovoPen · ${dose.penSerial}',
    ];
    final row = DsListRow(
      icon: Icons.vaccines_outlined,
      iconColor: dose.isPrime ? context.gb.text3 : context.gb.copper.accent,
      title: dashboardDoseRowTitle(l10n, dose),
      meta: metaParts.join(' · '),
      time: time,
      time2: time2,
    );
    if (!dose.isPrime) return row;
    return Opacity(opacity: kPrimeDoseRowOpacity, child: row);
  }
}

// ---------------------------------------------------------------------------
// M299: Morning Strain Score badge
// INT10 (V4-D, 26. 9. 2026): badge ukazuje, ze které noci data jsou.
//   * dnešní noc ⇒ barevně jako dřív,
//   * včerejší / neznámá ⇒ ZEŠEDLÉ + věta, odkud data jsou,
//   * starší ⇒ vůbec (predikce „na dnešek" z dávné noci nic neříká),
//   * skóre chybí ⇒ vůbec (⛔ ne „0/100", neznámo ≠ 0 — DK11),
//   * chybějící složky ⇒ „Chybí: …" (dřív nebylo vidět, že skóre stojí
//     na neúplných datech).
// ---------------------------------------------------------------------------

/// ⭐ O110 → C (V4-20, rozhodnutí majitele 26. 9. 2026): kolik složek ranní
/// predikce smí chybět, aby se badge ještě ukázal. Server (od V4-20) při víc
/// chybějících vrací `available: false` + `too_many_unknown_components`;
/// tohle je pojistka pro starší server, který skóre z půlky dat ještě pošle
/// (DK11 — informativní skóre z půlky dat klame víc, než pomáhá).
const int kMorningStrainMaxUnknown = 1;

/// Popisek složky ranní predikce.
String morningStrainComponentLabel(AppLocalizations l10n, String component) {
  switch (component) {
    case 'temperature':
      return l10n.morningStrainComponentTemperature;
    case 'hrv':
      return 'HRV';
    case 'sleep':
      return l10n.morningStrainComponentSleep;
    case 'rhr':
      return l10n.morningStrainComponentRestingHr;
    case 'readiness':
      return l10n.morningStrainComponentReadiness;
    default:
      return component;
  }
}

/// Věta o stáří dat pod zešedlým badge (`null` = dnešní noc, nic navíc).
String? morningStrainAgeNote(
  AppLocalizations l10n,
  MorningStrainResult data,
  DateTime now,
) {
  final night = data.nightDate;
  switch (data.freshnessAt(now)) {
    case MorningStrainFreshness.dnes:
      return null;
    case MorningStrainFreshness.vcera:
    case MorningStrainFreshness.stara:
      return l10n.morningStrainDataFrom(night!.day, night.month);
    case MorningStrainFreshness.neznama:
      return l10n.morningStrainNightUnknown;
  }
}

/// INT10: samotné vykreslení badge (bez sítě a `getIt` ⇒ testovatelné).
class MorningStrainBadgeView extends StatelessWidget {
  const MorningStrainBadgeView({
    super.key,
    required this.data,
    required this.now,
  });

  final MorningStrainResult data;
  final DateTime now;

  @override
  Widget build(BuildContext context) {
    final score = data.score;
    // ⛔ Neznámé skóre NENÍ „0/100 — nízké riziko" (DK11).
    if (!data.available || score == null) return const SizedBox.shrink();
    // ⭐ O110 → C: víc než jedna chybějící složka ⇒ skóre vůbec neukázat.
    if (data.unknownComponents.length > kMorningStrainMaxUnknown) {
      return const SizedBox.shrink();
    }
    final freshness = data.freshnessAt(now);
    if (freshness == MorningStrainFreshness.stara) {
      return const SizedBox.shrink();
    }
    final dnesni = freshness == MorningStrainFreshness.dnes;
    final risk = data.riskLevel ?? 'low';
    final l10n = AppLocalizations.of(context)!;

    final grey = context.gb.text3;
    Color color;
    String emoji;
    switch (risk) {
      case 'high':
        color = SemanticColors.ouraHigh;
        emoji = '🔴';
      case 'elevated':
        color = SemanticColors.ouraElevated;
        emoji = '🟠';
      case 'mild':
        color = SemanticColors.ouraMild;
        emoji = '🟡';
      default:
        color = SemanticColors.ouraGood;
        emoji = '🟢';
    }
    if (!dnesni) {
      // INT10: stará / neznámá noc ⇒ zešedlé, ať to nevypadá jako dnešek.
      color = grey;
      emoji = '⚪';
    }

    final label = risk == 'high'
        ? l10n.morningStrainRiskHigh
        : risk == 'elevated'
            ? l10n.morningStrainRiskElevated
            : risk == 'mild'
                ? l10n.morningStrainRiskMild
                : l10n.morningStrainRiskLow;

    final ageNote = morningStrainAgeNote(l10n, data, now);
    final missing = data.unknownComponents;

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        key: ValueKey<String>(
          dnesni ? 'morning-strain-dnes' : 'morning-strain-zesedle',
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Text(emoji, style: const TextStyle(fontSize: 14)),
                  const SizedBox(width: 8),
                  Text(
                    l10n.morningStrainTitle(score),
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: color,
                    ),
                  ),
                  const SizedBox(width: 6),
                  Flexible(
                    child: Text(
                      '— $label',
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 11, color: grey),
                    ),
                  ),
                  const Spacer(),
                  if (data.tip != null)
                    Tooltip(
                      message: data.tip,
                      child: Icon(
                        Icons.info_outline,
                        size: 16,
                        color: context.gb.text3,
                      ),
                    ),
                ],
              ),
              if (ageNote != null)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    ageNote,
                    style: TextStyle(fontSize: 11, color: grey),
                  ),
                ),
              if (missing.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    l10n.morningStrainMissing(
                      missing
                          .map((c) => morningStrainComponentLabel(l10n, c))
                          .join(', '),
                    ),
                    style: TextStyle(fontSize: 11, color: grey),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _MorningStrainBadge extends StatefulWidget {
  const _MorningStrainBadge();

  @override
  State<_MorningStrainBadge> createState() => _MorningStrainBadgeState();
}

class _MorningStrainBadgeState extends State<_MorningStrainBadge>
    with ObnovaPrehleduMixin<_MorningStrainBadge> {
  MorningStrainResult? _data;

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst.
  @override
  void naObnovuPrehledu() => unawaited(_load());

  @override
  void initState() {
    super.initState();
    _load();
    // ⭐ U12 / R5 B: nová data z Oury ⇒ přenačíst (jako odznak Oury).
    OuraForegroundSync.instance.obnovaOdznaku.addListener(_load);
  }

  @override
  void dispose() {
    OuraForegroundSync.instance.obnovaOdznaku.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final api = getIt<OuraApiClient>();
      final data = await api.getMorningStrain();
      if (mounted && data.available) {
        setState(() => _data = data);
      }
    } catch (_) {
      // Oura not connected or error — silently skip
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    if (data == null) return const SizedBox.shrink();
    return MorningStrainBadgeView(data: data, now: DateTime.now());
  }
}

// AUDIT-FIX 2026-06 v2: odstraněn mrtvý widget _HRChart (M139) — nikde
// neinstancovaný (audit §5.2 bod 2).

// ---------------------------------------------------------------------------
// M97: TIR Card (Time in Range)
// ---------------------------------------------------------------------------

// V3 DESIGN: TIR karta — sdílený TirBar (jednotný semafor) + legenda
// + stat dlaždice Prům/Min/Max (dle V3 dashboard layoutu).
class _TirCard extends StatelessWidget {
  final TirResult tir;
  final QuickStats stats;
  const _TirCard({required this.tir, required this.stats});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final hasData = tir.inRange > 0 || tir.belowRange > 0 || tir.aboveRange > 0;

    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (!hasData)
            Text(
              l10n.noData,
              style: DT.font(fontSize: 12.5, color: context.gb.text3),
            )
          else
            TirBar(
              inPct: tir.inRange,
              lowPct: tir.belowRange,
              highPct: tir.aboveRange,
              // 4.1: TITR vedle TIR — stejná CGM data (windowReadings),
              // fixní úzký cíl 3,9–7,8 mmol/L, počítáno client-side.
              titrPct: tir.tightRange,
              labelIn: l10n.tirInRange,
              labelLow: l10n.tirBelow,
              labelHigh: l10n.tirAbove,
            ),
          if (stats.count > 0) ...[
            const SizedBox(height: 14),
            StatTilesRow(
              tiles: [
                StatTile(
                  label: l10n.dashboardStatAvg,
                  value: mmolUi(context, stats.average),
                ),
                StatTile(
                  label: 'Min',
                  value: mmolUi(context, stats.min),
                  valueColor: stats.min < 3.9 ? context.gb.gluLow : context.gb.text,
                ),
                StatTile(
                  label: 'Max',
                  value: mmolUi(context, stats.max),
                  valueColor: stats.max > 10.0 ? context.gb.gluHigh : context.gb.text,
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

// M94: Compact Stats Row (single line: avg | TIR | min | max)
// ---------------------------------------------------------------------------

// ⛔⛔ ODSTRANĚNO — blok „Quick stats" (`_CompactStatsRow`, M102) UŽ NEEXISTUJE.
//
// ⭐ Historie ve dvou krocích, protože každý měl JINÝ důvod:
//
// ── 7. 9. 2026 — pryč dlaždice „~10 min" / „~15 min" (+ `_predict`, `_predColor`)
// ⭐ NA VÝSLOVNÝ POKYN MAJITELE, doslova:
//   „ty karty co říkáš na dashboardu → prosím smaž to taky, absolutně to
//    nepoužívám a je to extra nepřesné → nějak to pak vrátíme, až bude
//    Model A funkční."
//
// 🪤 PROČ TO BYLO ŠPATNĚ: `_predict` byla `current + rate * minutes` s ořezem
// `clamp(2.0, 22.0)` — a `rate` se počítala ze **dvou** sousedních měření.
// ⇒ Šum ±0,3 mmol/L mezi body posunul patnáctiminutovou předpověď o ±4,5.
// ⛔ Ořez navíc dělal z nesmyslu **uvěřitelný** nesmysl: místo záporného čísla
// se ukázalo „2.0", což vypadá jako měření.
// ⚠️ Byla to TŘETÍ podlaha pro tutéž veličinu (2,0 tady · 1,5 na kartě nad
// grafem · 2,2 v notifikaci) — ⛔ tři různá čísla pro jednu otázku.
// 📌 7. 9. přišla majiteli notifikace „predikce hypo −0.2 za ~30 min"
// s doporučením 14 g cukru **při glykémii 10,0 mmol/L**. Jeho komentář:
// „podle toho čísla bych byl několikrát denně už pod drnem."
//
// ── 11. 9. 2026 — pryč i poslední dlaždice „Δ/min" (+ `_calculateRate`)
// ⭐ NA VÝSLOVNÝ POKYN MAJITELE: „tam je pozůstatek a zůstalo tam zobrazené
// rozdíl nějakých dvou hodnot měření — smaž to prosím celý ten blok."
//
// ⚠️⚠️ **DŮVOD JE JINÝ NEŽ 7. 9. — a to je ta podstatná věc.** `Δ/min` bylo
// číslo **naměřené**, ⛔ ne předpověď; 7. 9. se proto vědomě NECHALO. 11. 9.
// padlo rozhodnutí ho smazat ⛔ ne proto, že by lhalo, ale proto, že ho
// majitel **nepoužívá** a zůstávalo tam jako osiřelý zbytek po bloku.
// ⭐⭐ PRAVIDLO: *prvek, který nikdo nečte, není neutrální — zabírá místo
// a učí oko přehlížet.* Na obrazovce pro DM1 je to draho placené místo.
//
// ⭐ AŽ SE PREDIKCE VRÁTÍ (Model A), musí platit totéž co u notifikace:
// ⛔ **radši žádné číslo než vymyšlené.** ⛔ Nevracet `clamp`.
// ⭐ Notifikace to řeší správně už dnes: pod podlahou ⛔ NEUKÁŽE ŽÁDNÉ ČÍSLO
// (`core/services/hypo_prediction_alert.dart`) — ⛔ tudy se nesahalo ani
// jednou z těch dvou úprav.
//
// 🔒 Hlídá `test/presentation/dashboard/cgm_prediction_card_removed_test.dart`.

// AUDIT-FIX 2026-06 v2: odstraněny mrtvé widgety _CgmMiniChart, _QuickStatsCard
// a jejich pomocný _StatItem — nikde neinstancované (audit §5.2 bod 2).

// ---------------------------------------------------------------------------
// M119: IOB Card (Insulin On Board)
// ---------------------------------------------------------------------------

// M124: IOB card with precise color coding per value range.
// V3 DESIGN: restyle na V3 řádek (ikona v dlaždici, hodnota 24/800 tnum).
class _IobCard extends StatelessWidget {
  final double iob;

  /// ⭐ B7: parametry aktivního inzulinu nikdy nebyly načtené ze serveru ⇒
  /// počítá se dnešní tabulkou a karta to řekne (nic potichu, ⛔ ne alarm).
  final bool parametryNenactene;
  const _IobCard({required this.iob, this.parametryNenactene = false});

  /// ⭐ U14 / E7 C (UX4): běžné IOB NEUTRÁLNĚ (`DT.text`, 15,3 : 1) — dřív
  /// měď (= barva značky, splývala s „vysoko") a 0 U zeleně („v cíli" bez
  /// důvodu). Hranice > 2 U / > 5 U (M124) beze změny.
  Color _valueColor(BuildContext context) {
    if (iob > 5.0) return context.gb.bad;
    if (iob > 2.0) return context.gb.warn;
    return context.gb.text;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    const tlacitko = KorekceTlacitko();
    final hodnota = Text(
      '${mmolUi(context, iob)} U', // U15 (29. 10. 2026): jen zobrazení
      style: DT.numStyle(
        fontSize: 24,
        fontWeight: FontWeight.w800,
        color: _valueColor(context),
      ),
    );

    return AppCard(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      // ⭐ UX 2026-10-02 (majitel): tlačítko „Korekce" VEDLE hodnoty v jednom
      // řádku — Přehled má být nízký („co nejvíc na první pohled"). Na užším
      // displeji nejdřív zmizí ikona kapky, až v nouzi jde tlačítko pod
      // hodnotu ([iobKartaRozlozeni]).
      child: LayoutBuilder(
        builder: (context, constraints) {
          final rozlozeni = iobKartaRozlozeni(constraints.maxWidth);
          // 💡 RUN6-IOB-BOLUS: pod řádkem s číslem IOB „poslední bolus před
          // X h Y min" (jako ciferník hodinek). ⛔ Jen zobrazení.
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              _iobRadek(context, l10n, rozlozeni, hodnota, tlacitko),
              const SizedBox(height: 4),
              const Align(
                alignment: Alignment.centerRight,
                child: PosledniBolusRadek(zarovnani: TextAlign.end),
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _iobRadek(
    BuildContext context, AppLocalizations l10n,
    IobKartaRozlozeni rozlozeni,
    Widget hodnota,
    Widget tlacitko,
  ) {
    return Row(
      children: [
        if (rozlozeni == IobKartaRozlozeni.sIkonou) ...[
          Container(
            width: 38,
            height: 38,
            decoration: BoxDecoration(
              color: context.gb.surface2,
              borderRadius: BorderRadius.circular(DT.rChip),
            ),
            child: Icon(
              Icons.water_drop_outlined,
              size: 20,
              color: context.gb.copper.accent,
            ),
          ),
          const SizedBox(width: 12),
        ],
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                l10n.iobTitle,
                style:
                    DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 2),
              Text(
                l10n.iobDisclaimer,
                style: DT.font(fontSize: 11.5, color: context.gb.text3),
              ),
              if (parametryNenactene) ...[
                const SizedBox(height: 2),
                Row(
                  key: const ValueKey<String>(
                    'b7_iob_parametry_nenactene',
                  ),
                  children: [
                    Icon(
                      Icons.cloud_off_outlined,
                      size: 13,
                      color: context.gb.warn,
                    ),
                    const SizedBox(width: 4),
                    Expanded(
                      child: Text(
                        l10n.iobParametryNenactene,
                        style: DT.font(fontSize: 11.5, color: context.gb.warn),
                      ),
                    ),
                  ],
                ),
              ],
            ],
          ),
        ),
        const SizedBox(width: 8),
        if (rozlozeni == IobKartaRozlozeni.tlacitkoPod)
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            mainAxisSize: MainAxisSize.min,
            children: [hodnota, const SizedBox(height: 4), tlacitko],
          )
        else ...[
          hodnota,
          const SizedBox(width: 8),
          tlacitko,
        ],
      ],
    );
  }
}

/// ⭐ UX 2026-10-02 (majitel): rozložení karty aktivního inzulinu podle šířky.
enum IobKartaRozlozeni {
  /// Ikona kapky · text · hodnota · tlačítko Korekce (vše v řádku).
  sIkonou,

  /// Užší displej: bez ikony kapky, hodnota a tlačítko dál vedle sebe.
  bezIkony,

  /// Nouze (velmi úzko / velké písmo): tlačítko pod hodnotou.
  tlacitkoPod,
}

/// Šířka obsahu karty (bez vnitřního odsazení) → rozložení. Text vlevo má
/// mít aspoň ~140 px; hodnota + tlačítko zaberou ~180 px, ikona ~50 px.
IobKartaRozlozeni iobKartaRozlozeni(double sirka) {
  if (sirka >= 370) return IobKartaRozlozeni.sIkonou;
  if (sirka >= 290) return IobKartaRozlozeni.bezIkony;
  return IobKartaRozlozeni.tlacitkoPod;
}

/// T2-A (O2b A): karta IOB je v rozvržení SKRYTÁ. Ukáže se jen tehdy, když
/// je v posledních [kIobWarningWindow] dávka pera „bez velikosti" (IOB může
/// být podhodnocené) — s poznámkou „skrytá karta" a s tím varováním.
/// ⛔ Jen zobrazení, výpočet IOB se nemění.
class _IobHiddenWarningSlot extends StatefulWidget {
  const _IobHiddenWarningSlot({required this.iob});

  final double iob;

  @override
  State<_IobHiddenWarningSlot> createState() => _IobHiddenWarningSlotState();
}

class _IobHiddenWarningSlotState extends State<_IobHiddenWarningSlot>
    with ObnovaPrehleduMixin<_IobHiddenWarningSlot> {
  bool _warn = false;

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst. ⛔ Jen zobrazení.
  @override
  void naObnovuPrehledu() => unawaited(_load());

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final open = await PenUnknownDoseStore().openWithin(kIobWarningWindow);
      if (mounted) setState(() => _warn = open.isNotEmpty);
    } catch (_) {
      // Tichá chyba ⇒ karta zůstane skrytá (uživatel ji skryl vědomě).
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!_warn) return const SizedBox.shrink();
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const DashboardHiddenWarningNote(),
        _IobCard(iob: widget.iob),
        const PenUnknownIobWarning(),
        const SizedBox(height: 8),
      ],
    );
  }
}

// AUDIT-FIX 2026-06 v2: odstraněny mrtvé widgety _InsulinDosesCard a
// _RecentMealsCard — nikde neinstancované, nahrazeny _CombinedRecentFeed
// (audit §5.2 bod 2).

// ---------------------------------------------------------------------------
// M122: Combined chronological feed (insulin + meals)
// ---------------------------------------------------------------------------

/// Displays recent insulin doses and meal events in a single chronological
/// list, sorted by timestamp descending. Shows the last 7 entries.
class _CombinedRecentFeed extends StatefulWidget {
  final List<MealEventEntity> recentMeals;
  const _CombinedRecentFeed({required this.recentMeals});

  @override
  State<_CombinedRecentFeed> createState() => _CombinedRecentFeedState();
}

class _CombinedRecentFeedState extends State<_CombinedRecentFeed>
    with ObnovaPrehleduMixin<_CombinedRecentFeed> {
  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst záchranné sacharidy
  /// (dávky a jídla jdou streamem z Driftu — ty se obnovují samy).
  @override
  void naObnovuPrehledu() => unawaited(_loadRescueEvents());

  // M254: Rescue events cache
  List<RescueResponse> _rescueEvents = [];

  /// Kolik posledních záznamů karta ukazuje (beze změny: 7).
  static const int _pocetRadku = 7;

  /// 💉 B7: kolik posledních dávek se načte. Dřív 7 (= kolik řádků), teď
  /// víc — skryté prostřiky a dávky pod jídlem se do 7 řádků nepočítají,
  /// takže by jinak karta ukázala méně záznamů, než má.
  static const int _limitDavek = 30;

  /// 💉 B7 (M1): volba „Zobrazovat prostřik pera" (Nastavení, živě).
  final ValueNotifier<bool> _zobrazitProstrik =
      zobrazitProstrikPeraListenable();

  /// 💉 B7 (M1): „zobrazit" v šedém řádku — do opuštění obrazovky.
  bool _prostrikyDocasne = false;

  /// 💉 B7 (M2): stream dávek přiřazených k jídlům ve výpisu (součet u řádku
  /// jídla). Drží se, dokud se nezmění sada jídel — ať se při každém
  /// překreslení znovu nepřihlašuje.
  Stream<List<InsulinDoseRow>>? _vazaneStream;
  String _vazaneKlic = '';

  late final Stream<List<InsulinDoseRow>> _davkyStream =
      getIt<InsulinDoseDao>().watchRecent(limit: _limitDavek);

  @override
  void initState() {
    super.initState();
    _loadRescueEvents();
    TabNavigace.zmenaZalozky.addListener(_poOdchodu);
  }

  @override
  void dispose() {
    TabNavigace.zmenaZalozky.removeListener(_poOdchodu);
    super.dispose();
  }

  void _poOdchodu() {
    if (_prostrikyDocasne && mounted) {
      setState(() => _prostrikyDocasne = false);
    }
  }

  Stream<List<InsulinDoseRow>> _vazaneDavky(List<int> serverIdJidel) {
    final klic = serverIdJidel.join(',');
    final stream = _vazaneStream;
    if (stream != null && klic == _vazaneKlic) return stream;
    _vazaneKlic = klic;
    return _vazaneStream =
        getIt<InsulinDoseDao>().watchByMealEventIds(serverIdJidel);
  }

  /// M254: Fetch rescue events from API (last 3 days).
  Future<void> _loadRescueEvents() async {
    try {
      final rescueService = RescueService(dio: getIt<ApiClient>().dio);
      final now = DateTime.now();
      final events = await rescueService.listRescue(
        startDate: now.subtract(const Duration(days: 3)),
        endDate: now,
      );
      if (mounted) setState(() => _rescueEvents = events);
    } catch (e) {
      debugPrint('[Feed] Rescue events fetch error: $e');
    }
  }

  // M123: Use toLocal() to ensure correct relative time regardless
  // of whether the timestamp is stored as UTC or local.
  static String _relativeTime(DateTime timestamp) {
    final local = timestamp.isUtc ? timestamp.toLocal() : timestamp;
    final diff = DateTime.now().difference(local);
    if (diff.isNegative) return 'právě teď';
    if (diff.inMinutes < 1) return 'před < 1 min';
    if (diff.inMinutes < 60) return 'před ${diff.inMinutes} min';
    if (diff.inHours < 24) return 'před ${diff.inHours}h';
    if (diff.inDays < 7) return 'před ${diff.inDays}d';
    return '${local.day}.${local.month}.';
  }

  // M259a: Ensure local time display (rescue API returns UTC)
  static String _timeStr(DateTime t) {
    final local = t.isUtc ? t.toLocal() : t;
    return '${local.hour.toString().padLeft(2, '0')}:${local.minute.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return StreamBuilder<List<InsulinDoseRow>>(
      stream: _davkyStream,
      builder: (context, snapshot) {
        final doses = snapshot.data ?? [];
        final meals = widget.recentMeals;

        // Build unified list of (timestamp, isInsulin, data)
        final items = <_FeedItem>[];
        for (final d in doses) {
          items.add(
            _FeedItem(
              timestamp: d.timestamp,
              isInsulin: true,
              insulinDose: d,
            ),
          );
        }
        for (final m in meals) {
          items.add(
            _FeedItem(
              timestamp: m.eventTime,
              isInsulin: false,
              mealEvent: m,
            ),
          );
        }
        // M254: Add rescue events to feed
        for (final r in _rescueEvents) {
          final ts = DateTime.tryParse(r.timestamp);
          if (ts != null) {
            items.add(
              _FeedItem(
                timestamp: ts,
                isInsulin: false,
                isRescue: true,
                rescueEvent: r,
              ),
            );
          }
        }
        // Sort descending by time, take first 7
        items.sort((a, b) => b.timestamp.compareTo(a.timestamp));

        // 💉 B7 (M1 + M2): posledních 7 SAMOSTATNÝCH záznamů — prostřiky
        // podle volby (jinak šedý řádek), dávky přiřazené k jídlu ve výpisu
        // jen jako součet u jídla. ⛔ Jen zobrazení.
        return ValueListenableBuilder<bool>(
          valueListenable: _zobrazitProstrik,
          builder: (context, zobrazitProstrik, _) {
            final vyrez = _vyrezPoslednichZaznamu(
              items,
              zobrazitProstriky: zobrazitProstrik || _prostrikyDocasne,
              limit: _pocetRadku,
            );
            final display = vyrez.radky;
            final jidlaSeServerId = <int>[
              for (final it in display)
                if (it.mealEvent?.serverId != null) it.mealEvent!.serverId!,
            ];
            return StreamBuilder<List<InsulinDoseRow>>(
              stream: _vazaneDavky(jidlaSeServerId),
              builder: (context, vazaneSnap) {
                final vazane =
                    vazaneSnap.data ?? const <InsulinDoseRow>[];
                return _karta(
                  l10n: l10n,
                  theme: theme,
                  display: display,
                  vazane: vazane,
                  skrytychProstriku: vyrez.skrytychProstriku,
                );
              },
            );
          },
        );
      },
    );
  }

  /// 💉 B7 (M1 + M2): řádky „Posledních záznamů" (viz [vyrezVypisu]).
  /// ⭐ `vazanyProstrikPodJidlem: false` — pod jídlem je tu jen SOUČET
  /// skutečných dávek, takže přiřazený prostřik se chová jako každý jiný
  /// prostřik (⛔ nesmí zmizet v součtu). Přiřazená dávka, jejíž jídlo se do
  /// posledních 7 nevejde, zůstane samostatně (DK11).
  static VyrezVypisu<_FeedItem> _vyrezPoslednichZaznamu(
    List<_FeedItem> items, {
    required bool zobrazitProstriky,
    required int limit,
  }) =>
      vyrezVypisu<_FeedItem>(
        polozky: items,
        davka: (it) => it.isInsulin ? it.insulinDose : null,
        serverIdJidla: (it) =>
            (!it.isInsulin && !it.isRescue) ? it.mealEvent?.serverId : null,
        zobrazitProstriky: zobrazitProstriky,
        vazanyProstrikPodJidlem: false,
        limit: limit,
      );

  /// V3 DESIGN: karta seznamu s DsListRow (titulek řeší SectionLabel
  /// nad kartou; oddělovače v barvě border).
  Widget _karta({
    required AppLocalizations l10n,
    required ThemeData theme,
    required List<_FeedItem> display,
    required List<InsulinDoseRow> vazane,
    required int skrytychProstriku,
  }) {
    return AppCard(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (display.isEmpty && skrytychProstriku == 0)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 14),
              child: Text(
                l10n.noHistory,
                style: DT.font(fontSize: 13, color: context.gb.text3),
              ),
            )
          else
            // M125: Items with dividers between them
            for (int i = 0; i < display.length; i++) ...[
              if (i > 0) Divider(height: 1, color: context.gb.border),
              if (display[i].isRescue && display[i].rescueEvent != null)
                _buildRescueRow(
                  theme,
                  display[i].rescueEvent!,
                  display[i].timestamp,
                )
              else if (display[i].isInsulin && display[i].insulinDose != null)
                _buildInsulinRow(theme, display[i].insulinDose!)
              else if (display[i].mealEvent != null)
                _buildMealRow(
                  theme,
                  display[i].mealEvent!,
                  soucetDavekJidla(vazane, display[i].mealEvent!.serverId),
                ),
            ],
          // 💉 B7 (M1): „N prostřiků skryto · zobrazit" pod záznamy
          // (0 ⇒ nic). Ťuknutí je ukáže do opuštění obrazovky.
          if (skrytychProstriku > 0) ...[
            if (display.isNotEmpty) Divider(height: 1, color: context.gb.border),
            SkryteProstrikyRadek(
              pocet: skrytychProstriku,
              onZobrazit: () => setState(() => _prostrikyDocasne = true),
            ),
          ],
        ],
      ),
    );
  }

  // M125+M258: Precise styling for insulin row with type badge + subtype
  // M38 (V4-D): vykreslení je ve veřejném [DashboardInsulinDoseRow]
  // (testovatelné bez `getIt`); prostřik šedě s popiskem „test průtoku".
  Widget _buildInsulinRow(ThemeData theme, InsulinDoseRow dose) {
    return DashboardInsulinDoseRow(
      dose: dose,
      time: _timeStr(dose.timestamp),
      time2: _relativeTime(dose.timestamp),
    );
  }

  // M254: Rescue event row in feed
  Widget _buildRescueRow(
    ThemeData theme,
    RescueResponse rescue,
    DateTime ts,
  ) {
    final unitLabel = rescue.unitType == 'kostky'
        ? 'kostky cukru'
        : rescue.unitType == 'lzicky'
            ? 'lžičky medu'
            : '';
    final amountStr = rescue.amount != null
        ? '${mmolUi(context, rescue.amount!)} $unitLabel' // U15: zobrazení
        : '';
    // V3 DESIGN: DsListRow s hypo barvami (gluLow).
    return DsListRow(
      icon: Icons.healing_outlined,
      iconColor: context.gb.gluLow,
      title:
          'L\u00E9\u010Dba hypo${amountStr.isNotEmpty ? ': $amountStr' : ''}',
      meta:
          (rescue.note != null && rescue.note!.isNotEmpty) ? rescue.note : null,
      time: _timeStr(ts),
      time2: _relativeTime(ts),
    );
  }

  // M125: Precise styling for meal row
  // V3 DESIGN: DsListRow s gluIn ikonou j\u00EDdla.
  // 💉 B7 (M2): + součet přiřazených dávek („150 g · 2 U").
  Widget _buildMealRow(
    ThemeData theme,
    MealEventEntity event,
    double? soucetDavekU,
  ) {
    return DsListRow(
      icon: Icons.restaurant_outlined,
      iconColor: context.gb.gluIn,
      title: event.mealNameSnapshot,
      meta: dashboardMealRowMeta(
        event,
        soucetDavekU,
        jazyk: Localizations.maybeLocaleOf(context)?.languageCode ?? 'en',
      ),
      time: _relativeTime(event.eventTime),
    );
  }
}

class _FeedItem {
  final DateTime timestamp;
  final bool isInsulin;
  final bool isRescue; // M254
  final InsulinDoseRow? insulinDose;
  final MealEventEntity? mealEvent;
  final RescueResponse? rescueEvent; // M254

  const _FeedItem({
    required this.timestamp,
    required this.isInsulin,
    this.isRescue = false,
    this.insulinDose,
    this.mealEvent,
    this.rescueEvent,
  });
}

// AUDIT-FIX 2026-06 v2: odstraněny mrtvé widgety _ActionButtonsBar (M89/M93)
// a _ActionButton — nikde neinstancované (audit §5.2 bod 2).

// AUDIT-FIX 2026-06 v2: odstraněn mrtvý _NfcScanSheet (M89/M90) — volaný jen
// ze smazaného _ActionButtonsBar (audit §5.2 bod 2).

// AUDIT-FIX 2026-06 v2: odstraněn mrtvý _ManualGlucoseSheet (M89) — volaný jen
// ze smazaného _ActionButtonsBar; produkční vstup je ManualGlucoseEntryPage
// (audit §5.2 bod 2).

// AUDIT-FIX 2026-06 v2: odstraněn mrtvý _ManualInsulinSheet (M92) — volaný jen
// ze smazaného _ActionButtonsBar; produkční vstup je InsulinEntryPage
// (audit §5.2 bod 2).

// ---------------------------------------------------------------------------
// M142: Garmin CIQ Card — 🧩 T2-A (30. 9. 2026) přesunuto do
// `garmin_slots_card.dart` (`GarminCiqDashboardCard`, 4 volitelné sloty,
// O3 A). Výchozí sloty = dnešní TF, Body Battery, stres, kroky.
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// M193: Rescue Button — VŽDY viditelné na dashboardu
// Pacient může zaznamenat léčbu hypo zpětně i hodinu po příhodě.
// Při aktivní hypo (CGM < 3.9) zvýrazněno červeně.
// ---------------------------------------------------------------------------

// V3 DESIGN: restyle na V3 hypo kartu (gluLow tint gradient + dlaždice ikony)
// — viz screens.js scrDashboard „Léčba hypo". Logika (RescueDialog) beze změny.
class _RescueButton extends StatelessWidget {
  final double? cgmValue;
  const _RescueButton({this.cgmValue});

  bool get _isActiveHypo => cgmValue != null && cgmValue! < 3.9;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      onTap: () async {
        await RescueDialog.show(context, cgmValue: cgmValue);
      },
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
      borderColor:
          _isActiveHypo ? context.gb.gluLow : context.gb.gluLow.withValues(alpha: 0.35),
      gradient: LinearGradient(
        begin: Alignment.centerLeft,
        end: Alignment.centerRight,
        colors: [context.gb.gluLowTint, context.gb.surface],
      ),
      child: Row(
        children: [
          Container(
            width: 38,
            height: 38,
            decoration: BoxDecoration(
              color: context.gb.gluLowTint,
              borderRadius: BorderRadius.circular(DT.rChip),
            ),
            child: Icon(
              Icons.healing_outlined,
              size: 20,
              color: context.gb.gluLow,
            ),
          ),
          const SizedBox(width: 13),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Léčba hypo',
                  style: DT.font(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: context.gb.gluLow,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  _isActiveHypo
                      ? 'Glykémie ${mmolUi(context, cgmValue!)} mmol/L — zaznamenat léčbu'
                      : 'Zaznamenat léčbu hypoglykémie',
                  style: DT.font(fontSize: 12.5, color: context.gb.text2),
                ),
              ],
            ),
          ),
          Icon(Icons.chevron_right, size: 20, color: context.gb.text3),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// I11: Kompaktní karta docházejícího inzulínu (jen pera s trackingEnabled).
// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// Odpočet k příští kontrole u lékaře (skryje se, když není termín)
// ---------------------------------------------------------------------------

/// Zobrazí odpočet do příští kontroly u lékaře. Když [appointmentAt] je null,
/// karta se skryje ([SizedBox.shrink]). Tap → otevře profil (změna/zrušení
/// termínu). Design: řádková karta ve stylu [_IobCard] (ikona + titul + odpočet).
class _AppointmentCountdownCard extends StatelessWidget {
  final DateTime? appointmentAt;
  const _AppointmentCountdownCard({required this.appointmentAt});

  @override
  Widget build(BuildContext context) {
    final appt = appointmentAt;
    if (appt == null) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;

    // Odpočet v CELÝCH dnech — kalendářní rozdíl (porovnáváme půlnoci), ať
    // „za 1 den" neskáče podle hodin.
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final apptDay = DateTime(appt.year, appt.month, appt.day);
    final days = apptDay.difference(today).inDays;

    // 🎨 T2-A (PŘEDAT T1-F): akcent z tématu (termín není glykémie).
    final accent = AccentPalette.of(context);
    final String countdown;
    final Color countdownColor;
    if (days < 0) {
      countdown = l10n.appointmentPast;
      countdownColor = context.gb.text3;
    } else if (days == 0) {
      countdown = l10n.appointmentToday;
      countdownColor = accent.accentStrong;
    } else if (days == 1) {
      countdown = l10n.appointmentTomorrow;
      countdownColor = accent.accentStrong;
    } else {
      countdown = l10n.appointmentInDays(days);
      countdownColor = days <= 14 ? accent.accent : context.gb.text2;
    }

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: AppCard(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        onTap: () => context.push('/profile'),
        child: Row(
          children: [
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                color: context.gb.surface2,
                borderRadius: BorderRadius.circular(DT.rChip),
              ),
              child: Icon(
                Icons.event_available_outlined,
                size: 20,
                color: accent.accent,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    l10n.appointmentCardTitle,
                    style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    _fmtDateTime(appt),
                    style: DT.font(fontSize: 11.5, color: context.gb.text3),
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            Text(
              countdown,
              style: DT.numStyle(
                fontSize: 16,
                fontWeight: FontWeight.w800,
                color: countdownColor,
              ),
            ),
          ],
        ),
      ),
    );
  }

  static String _fmtDateTime(DateTime d) {
    String two(int n) => n.toString().padLeft(2, '0');
    return '${d.day}.${d.month}.${d.year} ${two(d.hour)}:${two(d.minute)}';
  }
}

/// I11: kompaktní karta docházejícího inzulínu (jen pera s trackingEnabled).
///
/// 🧩 T2-A: veřejná kvůli testu „skrytá karta s varováním se ukáže"
/// (O2b A). [onlyWhenWarning] = karta je v rozvržení skrytá ⇒ kreslí se
/// jen tehdy, když některé pero má náplň na / pod prahem
/// ([cartridgeNeedsAttention]), a to s poznámkou „Skrytá karta — ukazuje se
/// kvůli varování".
class CartridgeStatusCard extends StatefulWidget {
  const CartridgeStatusCard({
    super.key,
    this.onlyWhenWarning = false,
    this.loadPens,
  });

  final bool onlyWhenWarning;

  /// Testy: zdroj per (výchozí `UserSettingsService.getPenConfigs`).
  final Future<List<PenConfig>> Function()? loadPens;

  @override
  State<CartridgeStatusCard> createState() => _CartridgeStatusCardState();
}

/// T2-A (O2b A): varování náplně = stejná hranice jako oranžová / červená
/// barva řádku (zbývá ≤ práh).
bool cartridgeNeedsAttention(PenConfig p) {
  final remaining = p.cartridgeRemainingU;
  if (!p.trackingEnabled || remaining == null) return false;
  final threshold =
      p.lowThresholdU ?? InsulinCartridgeService.defaultThresholdU;
  return remaining <= threshold;
}

class _CartridgeStatusCardState extends State<CartridgeStatusCard>
    with ObnovaPrehleduMixin<CartridgeStatusCard> {
  List<PenConfig> _tracked = const [];

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst (dávka zapsaná z pozadí
  /// / jiné obrazovky odečte náplň). Chyba ⇒ zůstává poslední stav.
  @override
  void naObnovuPrehledu() => unawaited(_load());

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final load =
          widget.loadPens ?? getIt<UserSettingsService>().getPenConfigs;
      final pens = await load();
      final tracked = pens
          .where((p) =>
              p.trackingEnabled && p.cartridgeRemainingU != null,)
          .toList();
      if (mounted) setState(() => _tracked = tracked);
    } catch (_) {
      // tichá chyba — karta se prostě nezobrazí.
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_tracked.isEmpty) return const SizedBox.shrink();
    // T2-A (O2b A): skrytá karta jen při varování.
    if (widget.onlyWhenWarning && !_tracked.any(cartridgeNeedsAttention)) {
      return const SizedBox.shrink();
    }
    // 2026-06-16: kompaktní — bez titulku, tenké řádky, ať nebere místo TIR.
    final card = Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: _tracked.map(_buildRow).toList(),
          ),
        ),
      ),
    );
    if (!widget.onlyWhenWarning) return card;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [const DashboardHiddenWarningNote(), card],
    );
  }

  Widget _buildRow(PenConfig p) {
    final theme = Theme.of(context);
    final full = p.cartridgeFullU ?? InsulinCartridgeService.defaultCartridgeU;
    final remaining = p.cartridgeRemainingU ?? 0;
    final threshold =
        p.lowThresholdU ?? InsulinCartridgeService.defaultThresholdU;
    final ratio = full > 0 ? (remaining / full).clamp(0.0, 1.0) : 0.0;
    final color = remaining <= threshold / 2
        ? context.gb.bad
        : remaining <= threshold
            ? context.gb.warn
            : context.gb.good;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: [
          Icon(Icons.local_drink, size: 14, color: color),
          const SizedBox(width: 6),
          SizedBox(
            width: 76,
            child: Text(
              p.name,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.bodySmall,
            ),
          ),
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: ratio,
                minHeight: 6,
                backgroundColor: theme.colorScheme.surfaceContainerHighest,
                valueColor: AlwaysStoppedAnimation<Color>(color),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Text(
            '${remaining.toStringAsFixed(0)} U',
            style: theme.textTheme.bodySmall?.copyWith(
              color: color,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

/// Hlídání zásob: dashboard upozornění „Dochází" pro docházející senzory/inzulín.
/// Vzor = [CartridgeStatusCard]: fetch v initState, `SizedBox.shrink()` když
/// není co ukázat. Data ze serveru (/api/v1/supplies) + zrcadlo do
/// SharedPreferences pro background low-stock monitor.
class _SupplyStatusCard extends StatefulWidget {
  const _SupplyStatusCard({this.onlyWhenWarning = false});

  /// T2-A (O2b A): karta je skrytá. Protože se kreslí JEN když něco dochází
  /// (= vždy varování), ukáže se stejně — jen s poznámkou „skrytá karta".
  final bool onlyWhenWarning;

  @override
  State<_SupplyStatusCard> createState() => _SupplyStatusCardState();
}

class _SupplyStatusCardState extends State<_SupplyStatusCard>
    with ObnovaPrehleduMixin<_SupplyStatusCard> {
  List<Map<String, dynamic>> _low = const [];

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst ze serveru. Offline /
  /// chyba ⇒ zůstává poslední stav (DK11).
  @override
  void naObnovuPrehledu() => unawaited(_load());

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final list = await getIt<SuppliesRepository>().list();
      // Zrcadlo pro background low-stock monitor (i když teď nic nedochází —
      // ať background zná aktuální stav a umí flag vyresetovat).
      await SupplyMonitorService.saveMirror(list);
      final low = list.where((s) => s['is_low'] == true).toList();
      if (mounted) setState(() => _low = low);
    } catch (_) {
      // tichá chyba — karta se prostě nezobrazí.
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_low.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final card = Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        child: InkWell(
          onTap: () => context.push('/supplies'),
          borderRadius: BorderRadius.circular(12),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(Icons.inventory_2_outlined,
                        size: 18, color: theme.colorScheme.error,),
                    const SizedBox(width: 8),
                    Text(
                      l10n.supplyDashboardTitle,
                      style: theme.textTheme.titleSmall?.copyWith(
                        color: theme.colorScheme.error,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const Spacer(),
                    Icon(Icons.chevron_right,
                        size: 18, color: theme.colorScheme.outline,),
                  ],
                ),
                const SizedBox(height: 4),
                ..._low.map((s) => _buildRow(l10n, theme, s)),
              ],
            ),
          ),
        ),
      ),
    );
    if (!widget.onlyWhenWarning) return card;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [const DashboardHiddenWarningNote(), card],
    );
  }

  Widget _buildRow(
      AppLocalizations l10n, ThemeData theme, Map<String, dynamic> s,) {
    final isSensor = (s['kind'] as String?) == 'sensor';
    final rawLabel = (s['label'] as String?)?.trim();
    final label = (rawLabel != null && rawLabel.isNotEmpty)
        ? rawLabel
        : (isSensor ? l10n.supplySensor : l10n.supplyInsulin);
    String amount;
    if (isSensor) {
      final qty = ((s['quantity'] as num?)?.toDouble() ?? 0).round();
      amount = l10n.supplySensorsCount(qty);
    } else {
      final dl = (s['days_left'] as num?)?.toDouble();
      amount = dl != null ? l10n.supplyLastsApprox(dl.floor()) : '';
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Expanded(
            child: Text('$label — $amount', style: theme.textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}
