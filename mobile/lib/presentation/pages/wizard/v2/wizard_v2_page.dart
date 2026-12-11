import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/pen_config_sync_service.dart'; // M3-003 Vlna D
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/appointment_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/battery_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/cgm_connect_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/cgm_source_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/dnd_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/pen_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/profile_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/rescue_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/sensor_lifetime_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/supplies_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/target_range_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/thresholds_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/wearables_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/welcome_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/whats_next_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

/// K4/W0 (severka): nový onboarding wizard (v2). Aktivní JEN za
/// `AppConfig.wizardV2Enabled` (router vybírá v1/v2, dokud v2 nedožene paritu).
///
/// Reuse `WizardCubit` pro DATA (jako starý wizard — settery perzistují okamžitě),
/// navigaci + progres řeší `WizardController` (resumabilita).
///
/// **BRÁNA (od 2026-08-26 změkčená).** Původně platilo „žádné přeskočit celé":
/// wizard se dal dokončit jen dojitím na poslední krok. Pro prvního externího
/// testera je to past — dvacetikrokový formulář odradí dřív, než uvidí první
/// glykémii. Nově proto:
///   • **povinné jsou jen kroky, bez kterých appka nefunguje** — jazyk, zdroj
///     glykémie, připojení CGM, oprávnění pro alarmy, cílové rozmezí,
///   • **od prvního nepovinného kroku dál** se objeví tlačítko „Dokončit teď"
///     ([WizardStep.optional] → [WizardController.canFinishHere]),
///   • zbytek se **nabízí**, nevynucuje; co chybí, ukáže shrnutí a jde doplnit
///     v Nastavení (nebo znovu spustit průvodce).
/// Ven z wizardu se pořád nedá jinak než dokončením (router `wizard_completed`).
///
/// ⭐ 2026-09-22 — **brána KROKU** (`WizardController.duvodZablokovani`).
/// Nepovinnost kroku ⛔ neznamená, že se jím smí projít bez povšimnutí: krok
/// smí říct „tudy zatím ne" a shell to poslechne u „Další" i u „Dokončit teď"
/// (viz `_branaPustiDal` níže). Dnes to používá jediný krok — profil,
/// kvůli ICR. ⚠️ Brána musí jít splnit BEZ sítě a BEZ oprávnění; jinak by
/// z průvodce udělala past.
///
/// Pořadí kroků v registru je součástí té dohody: **napřed všechny povinné,
/// pak teprve nepovinné.** Kdyby se nepovinný krok dostal mezi povinné,
/// „Dokončit teď" by se objevilo předčasně.
class WizardV2Page extends StatelessWidget {
  const WizardV2Page({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => WizardCubit(
        settingsService: getIt<UserSettingsService>(),
        appSettingsNotifier: getIt<AppSettingsNotifier>(),
        lluService: getIt<LibreLinkUpService>(),
        profileRepository: getIt<ProfileRepository>(),
      )
        ..detectLanguage(Localizations.localeOf(context))
        ..restoreFromServerThenLoad(
          getIt<AppSettingsSyncService>(),
          // M3-003 Vlna D: obnova per (stav náplně/jehly) na novém telefonu.
          // Fail-open — když singleton chybí (starší DI), wizard jede bez toho.
          penConfigSync: getIt.isRegistered<PenConfigSyncService>()
              ? getIt<PenConfigSyncService>()
              : null,
        ),
      child: const _WizardV2View(),
    );
  }
}

/// ⭐ Registr kroků wizardu v2 — **jediné** místo, kde je zapsané pořadí.
///
/// Vytaženo z `initState` (2026-09-10), aby test obnovy postupu
/// (`wizard_v2_progress_test.dart`) pracoval s **reálným** pořadím, ⛔ ne
/// s kopií, která by se od něj tiše rozešla.
///
/// 🔴 Postup se ukládá jako `id` kroku (`WizardController.resolveSavedProgress`),
/// takže vložení kroku doprostřed rozdělaného uživatele ⛔ neposune. Podmínky:
/// `id` je stabilní a ⛔ nikdy čistě číselné (viz `WizardStep.id`).
///
/// ⚠️ Než se nainstaluje 1.3.1+6, mají lidé v úložišti ještě **číslo**
/// z ≤ 1.3.0+5 — přeloží se podle tohohle pořadí. ⇒ Do té doby ⛔ neměnit
/// pořadí prvních 16 kroků (test to pinuje s vysvětlením).
List<WizardStep> buildWizardV2Steps(WizardStepContext ctx) => <WizardStep>[
      // ── NUTNÉ HNED: cíl je první glykémie na displeji do pár minut ────────
      const WelcomeStep(), // uvítání + volba jazyka
      const CgmSourceStep(), // odkud se bere glykémie
      const CgmConnectStep(), // připojení + živá první hodnota
      const BatteryStep(), // notifikace + běh na pozadí (Android)
      // ⭐ 2026-09-01: režim „Nerušit". Patří TĚSNĚ za baterii (druhá půlka
      // téhož slibu „vzbudíme vás v noci") a hlavně JEŠTĚ DO POVINNÉHO BLOKU:
      // od prvního `optional` kroku dál se ukazuje „Dokončit teď", takže krok
      // za tou hranicí by šlo legálně nikdy neuvidět. Podrobně `dnd_step.dart`.
      const DndStep(), // hypo alarm přes „Nerušit" (Android)
      const TargetRangeStep(), // cíl → z něj plynou i prahy alarmu
      // ── DOLADÍME POZDĚJI (od sem výš se smí „Dokončit teď") ──────────────
      const ThresholdsStep(),
      const SensorLifetimeStep(),
      const RescueStep(),
      const ProfileStep(), // jméno, váha, výška, diagnóza, ISF + ICR
      const PenStep(),
      const SuppliesStep(),
      const AppointmentStep(),
      // ⭐ 2026-09-09 (M-08): „Máte hodinky nebo prsten?" — záměr u wearables.
      // 🔴 Patří ZA hranici „Dokončit teď": wizard ⛔ nesmí zdržet první
      // glykémii. Kdo si appku instaluje, potřebuje nejdřív vidět cukr;
      // „máte hodinky?" je pohodlí, ⛔ ne bezpečnost. Selhání uložení
      // dokončení neblokuje (fail-open) — viz `wearables_step.dart`.
      const WearablesStep(),
      const SummaryStep(),
      const WhatsNextStep(), // „Co teď?" — poslední, pak Hotovo
    ].where((s) => s.showFor(ctx)).toList();

class _WizardV2View extends StatefulWidget {
  const _WizardV2View();

  @override
  State<_WizardV2View> createState() => _WizardV2ViewState();
}

class _WizardV2ViewState extends State<_WizardV2View> {
  late final WizardController _controller;
  late final PageController _pageController;

  @override
  void initState() {
    super.initState();
    _pageController = PageController();
    final ctx = WizardStepContext(
      isAndroid: Platform.isAndroid,
      hasRescueCatalog: getIt.isRegistered<RescueCatalogService>(),
    );
    final steps = buildWizardV2Steps(ctx);
    _controller = WizardController(
      steps: steps,
      settings: getIt<UserSettingsService>(),
    );
    _controller.addListener(_onControllerChanged);
    _controller.restoreProgress().then((_) {
      if (mounted && _pageController.hasClients) {
        _pageController.jumpToPage(_controller.index);
      }
    });
  }

  void _onControllerChanged() {
    if (_pageController.hasClients) {
      _pageController.animateToPage(
        _controller.index,
        duration: const Duration(milliseconds: 300),
        curve: Curves.easeInOut,
      );
    }
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _controller.removeListener(_onControllerChanged);
    _controller.dispose();
    _pageController.dispose();
    super.dispose();
  }

  Future<void> _onPrimary() async {
    if (!_branaPustiDal()) return;
    if (_controller.isLast) {
      await _finish();
    } else {
      await _controller.next();
    }
  }

  /// ⛔ Brána kroku: smí se z aktuálního kroku vůbec ven?
  ///
  /// 🔴 22. 9. 2026 — konec tichého průchodu u ICR. Krok si sám řekne,
  /// že je nerozhodnutý (`WizardController.registrujBranu`), a tohle je
  /// JEDINÉ místo, které ho poslouchá. ⭐ Důvod se **řekne nahlas**; brána
  /// bez vysvětlení je porucha, ⛔ ne ochrana.
  ///
  /// ⚠️ Platí i pro „Dokončit teď": kdo už na kroku stojí, projde branou
  /// dvěma klepnutími a ⛔ nic k tomu nepotřebuje (žádnou síť, žádné
  /// oprávnění). Únikový východ z průvodce zůstává na krocích PŘED ním.
  bool _branaPustiDal() {
    final duvod = _controller.duvodZablokovani;
    if (duvod == null) return true;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          key: const Key('wizard_brana_kroku'),
          content: Text(duvod),
          duration: const Duration(seconds: 5),
          behavior: SnackBarBehavior.floating,
        ),
      );
    return false;
  }

  /// Dokončení průvodce → `wizard_completed` → router pustí na přehled.
  ///
  /// Volá se ze dvou míst: „Hotovo" na posledním kroku a „Dokončit teď" na
  /// nepovinných krocích. Obě cesty musí projít `completeWizard()` — ten kromě
  /// příznaku zapisuje i výchozí prahy notifikací z cílového rozmezí, takže
  /// zkratka mimo něj by testera pustila do appky bez alarmů.
  Future<void> _finish() async {
    // ⛔ I zkratka „Dokončit teď" prochází branou kroku — jinak by byla
    // obcházkou přesně toho rozhodnutí, které brána vynucuje.
    if (!_branaPustiDal()) return;
    await context.read<WizardCubit>().completeWizard();
    if (mounted) context.goNamed('dashboard');
  }

  /// Android tlačítko Zpět.
  ///
  /// PROČ `PopScope` a NE `BackButtonListener` (gotcha z `docs/CLAUDE-KNOWLEDGE-
  /// GOTCHAS.md`): to pravidlo platí pro **`StatefulShellRoute`** — go_router
  /// 13.x tam `PopScope` umístěný v shellu nad `indexedStack` nezavolá
  /// (Flutter issue #153672), proto `main_scaffold`/`tab_back_handler` používají
  /// `BackButtonListener`. Wizard ale v shellu NENÍ: `/wizard` je samostatná
  /// top-level `GoRoute` s vlastní stránkou (jako `/force-update`, kde `PopScope`
  /// prokazatelně funguje). Pro běžnou stránku je `PopScope` správný nástroj —
  /// registruje se u kořenového navigátoru, který tuhle route drží.
  ///
  /// Chování: uvnitř wizardu = krok zpět. Na prvním kroku aplikaci NEZAVÍRÁ
  /// (do 2026-08 zavírala) — wizard je tvrdá brána, ven se jde jen dokončením,
  /// takže se jen řekne proč.
  void _onSystemBack() {
    if (!_controller.isFirst) {
      unawaited(_controller.back());
      return;
    }
    final l10n = AppLocalizations.of(context)!;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(l10n.wizardV2BackBlocked),
          duration: const Duration(seconds: 3),
          behavior: SnackBarBehavior.floating,
        ),
      );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final steps = _controller.steps;
    // „Dokončit teď" jen tam, kde už je všechno další nepovinné — a ne na
    // posledním kroku, kde stejnou práci dělá „Hotovo".
    final canFinishEarly = _controller.canFinishHere && !_controller.isLast;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (didPop) return;
        _onSystemBack();
      },
      child: WizardScope(
        controller: _controller,
        child: Scaffold(
          body: SafeArea(
            child: Column(
              children: [
                LinearProgressIndicator(value: _controller.progress),
                // „Krok 3 z 14" — do 2026-08 tu byl jen bezejmenný proužek a
                // uživatel neměl jak odhadnout, co ho ještě čeká.
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(
                    l10n.wizardV2StepCounter(
                      _controller.index + 1,
                      _controller.stepCount,
                    ),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
                Expanded(
                  child: PageView(
                    controller: _pageController,
                    physics: const NeverScrollableScrollPhysics(),
                    children: [
                      for (final step in steps)
                        SingleChildScrollView(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 24,
                            vertical: 16,
                          ),
                          child: step.build(context),
                        ),
                    ],
                  ),
                ),
                WizardDisclaimerFooter(text: l10n.wizardV2Disclaimer),
                if (canFinishEarly)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    child: Text(
                      l10n.wizardV2FinishEarlyHint,
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
                  child: Row(
                    children: [
                      if (!_controller.isFirst)
                        TextButton(
                          onPressed: _controller.back,
                          child: Text(l10n.wizardBack),
                        ),
                      const Spacer(),
                      if (canFinishEarly)
                        TextButton(
                          onPressed: () => unawaited(_finish()),
                          child: Text(l10n.wizardV2FinishEarly),
                        ),
                      const SizedBox(width: 8),
                      FilledButton(
                        onPressed: _onPrimary,
                        child: Text(
                          _controller.isLast
                              ? l10n.wizardFinish
                              : l10n.wizardNext,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
