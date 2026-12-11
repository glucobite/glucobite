import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/app_build_info.dart';
import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server“
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';
import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/alarm_dokola.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_layout_editor_page.dart'
    show openDashboardLayoutEditor;
import 'package:mobile/presentation/pages/settings/accent_color_tile.dart';
import 'package:mobile/presentation/pages/settings/appearance_mode_tile.dart';
import 'package:mobile/presentation/pages/settings/chatgpt_sekce.dart'; // U5-7
import 'package:mobile/presentation/pages/settings/exact_alarm_status_row.dart';
import 'package:mobile/presentation/pages/settings/id_aplikace_tile.dart'; // RUN9-APP-ID
import 'package:mobile/presentation/pages/settings/iob_nastaveni_page.dart'; // B7 (audit)
import 'package:mobile/presentation/pages/settings/nastaveni_seznam.dart'; // NS-1
import 'package:mobile/presentation/pages/settings/prostrik_pera_tile.dart'; // B7
import 'package:mobile/presentation/pages/settings/rozpis_vypoctu_tile.dart'; // U6-7
import 'package:mobile/presentation/pages/settings/settings_cubit.dart';
import 'package:mobile/presentation/pages/settings/settings_state.dart';
import 'package:mobile/presentation/pages/settings/zkouska_alarmu_tile.dart'; // RUN9c
import 'package:mobile/presentation/widgets/logout_confirm_dialog.dart';
import 'package:mobile/presentation/widgets/newer_version_tile.dart';
import 'package:mobile/presentation/widgets/kontakt_tile.dart'; // U14 / E6
import 'package:mobile/presentation/widgets/settings_restore_status_banner.dart';
import 'package:mobile/presentation/widgets/zasady_ochrany_dat_obsah.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

class SettingsPage extends StatelessWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => SettingsCubit(
        settingsService: getIt<UserSettingsService>(),
        authRepository: getIt<AuthRepository>(),
        appSettingsNotifier: getIt<AppSettingsNotifier>(),
        lluService: getIt<LibreLinkUpService>(),
        profileRepository: getIt<ProfileRepository>(),
      )..loadSettings(),
      child: const _SettingsView(),
    );
  }
}

class _SettingsView extends StatelessWidget {
  const _SettingsView();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return BlocBuilder<SettingsCubit, SettingsState>(
      builder: (context, state) {
        if (state.isLoading) {
          return Scaffold(
            backgroundColor: context.gb.bg,
            appBar: AppBar(
              backgroundColor: context.gb.bg,
              elevation: 0,
              title: Text(l10n.settingsTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
            ),
            body: const Center(child: CircularProgressIndicator()),
          );
        }

        return Scaffold(
          backgroundColor: context.gb.bg,
          appBar: AppBar(
            backgroundColor: context.gb.bg,
            elevation: 0,
            title: Text(l10n.settingsTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
          ),
          body: SafeArea(
            // ⭐ NS-1 (29. 10. 2026): bez efektu roztažení + spodní odsazení
            // nad „+" (M20 inset zůstává uvnitř `NastaveniSeznam`).
            // NS-1 znovu (30. 10.): odsazení jen přesah „+", seznam naráz.
            child: NastaveniSeznam(
              children: [
                // --- Profile ---
                _SectionHeader(title: l10n.settingsProfileSection),
                _LanguageTile(state: state),
                // 🎨 T1-F (O7 C): „Vzhled" = akcentní barva.
                AccentColorTile(notifier: getIt<AppSettingsNotifier>()),
                // 🌗 RUN8 B9 (5. 11. 2026): Tmavý (výchozí) / Světlý / Podle
                // systému — `appearance_mode_tile.dart`.
                AppearanceModeTile(notifier: getIt<AppSettingsNotifier>()),
                // 🧩 T2-A (T1-05): úprava přehledu (pořadí / skrývání karet,
                // Garmin hodnoty). Totéž jako ikona na přehledu.
                ListTile(
                  key: const ValueKey<String>('t2a_settings_edit_dashboard'),
                  leading: const Icon(Icons.dashboard_customize_outlined),
                  title: Text(l10n.t2aSettingsEditDashboard),
                  subtitle: Text(l10n.t2aSettingsEditDashboardSub),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => unawaited(openDashboardLayoutEditor(context)),
                ),
                // I6+ (2026-06-16): Pacientský profil odebrán z Nastavení —
                // jediný zdroj je Menu→Profil.

                // --- Glucose ---
                _SectionHeader(title: l10n.settingsGlucoseSection),
                _GlucoseUnitTile(state: state),
                // C3: přepínač vyhlazování CGM křivky na dashboardu.
                _CgmSmoothingTile(state: state),
                // BUG-014: Target range moved to Profile page (single authority)

                // --- 💉 B7 (M1, 30. 9. 2026): Inzulín a pera ---
                // „Zobrazovat prostřik pera" (výchozí vypnuto) — jen
                // zobrazení v Deníku a v Posledních záznamech.
                _SectionHeader(title: l10n.b7SettingsInsulinSection),
                ZobrazitProstrikPeraTile(
                  notifier: getIt<AppSettingsNotifier>(),
                ),
                // 🧮 U6-7 (13. 10. 2026): rozpis výpočtu na kartě dávky
                // rozbalený hned? (výchozí ne) — jen zobrazení.
                RozpisVypoctuTile(
                  notifier: getIt<AppSettingsNotifier>(),
                ),
                // ⭐ B7.4 (medicínský audit 2026-10): „Aktivní inzulin
                // (pokročilé)" — doba působení a vrchol účinku inzulinu.
                const IobNastaveniTile(),

                // M88 CGM připojení (režim + LibreLinkUp přihlášení) přesunuto
                // do Senzor → FreeStyle Libre (sensor_libre_page.dart).

                // C3/úklid (2026-06-17): sekce „Zařízení" (volba typu senzoru)
                // i quick-link na Notifikace odebrány — typ senzoru je
                // irelevantní (jedeme přes API, detail na sensor page),
                // notifikace jsou v Menu.

                // --- M98: Background Monitoring ---
                _SectionHeader(title: l10n.settingsBackgroundSection),
                const _BackgroundMonitoringTile(),
                // 2026-08-31: hypo alarm vs. režim Nerušit.
                const _DndBypassTile(),
                // ⭐ Web 10. kolo (25. 11. 2026): alarm nízké glykémie dokola.
                const _AlarmDokolaTile(),
                // 🔴 16. 9. 2026: do teď šlo notifikace vyzkoušet JEN přes
                // `/debug`, která je v release zablokovaná (`app_router.dart`).
                // ⇒ Uživatel v ostré appce ⛔ neměl jak zjistit, že mu něco
                // vůbec dorazí. Je to ZA oběma přepínači schválně — testuje
                // se tím celý řetěz, který nastavují.
                const _TestNotificationTile(),
                // 🧪 RUN9c (10. 11. 2026): zkouška SKUTEČNÉ cesty hypo alarmu
                // (kanál, zvuk, CATEGORY_ALARM, přebití Nerušit). ⛔ Nezapisuje alarm.
                const ZkouskaAlarmuTile(),

                // 🗑️ 17. 9. 2026: zde byla sekce „Integrace" se čtyřmi poli
                // (Home Assistant webhook, InfluxDB URL + token, Nightscout URL).
                // 🔴 Ta pole se uložila do trezoru telefonu a ⛔ NIKDO je nikdy
                // nepřečetl — appka je záměrně neposílala na server a server si
                // bral vlastní konfiguraci z `.env`. Uživatel tedy vyplňoval
                // formulář, který nic nedělal.
                // ⭐⭐ Slibovat funkci, která neexistuje, je horší než ji nemít.
                // Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

                // 🗑️ NEW22 (O2, 26. 9. 2026): zde byla sekce „Zdroj CGM —
                // Juggluco bridge". Most odstraněn — 🗣️ „nepoužívám → možná
                // bych to z aplikace kompletně vymazal". Backlog ⏸️
                // „Juggluco most — možná někdy".

                // --- Privacy ---
                _SectionHeader(title: l10n.settingsPrivacySection),
                // 🗑️ M57 / Q19 B (26. 9. 2026): přepínač „Hlášení chyb" tu
                // byl ZRUŠEN. O hlášení pádů rozhoduje jen souhlas „Hlášení
                // chyb a pádů" v Souhlasech (řádek níž) — dva přepínače
                // o sobě nevěděly a odvolání v Souhlasech hlášení nezastavilo.
                _BiometricAuthTile(state: state),
                // Consent (D-01): vstup na obrazovku souhlasů / soukromí dat.
                ListTile(
                  leading: const Icon(Icons.shield_outlined),
                  title: Text(l10n.settingsConsentsTile),
                  subtitle: Text(l10n.settingsConsentsTileSub),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/consents'),
                ),
                // F9 (2026-10-23): darování dat pro výzkum — dobrovolné,
                // jen se souhlasem. ⛔ Nic z alarmové cesty.
                ListTile(
                  key: const Key('settings_donation_tile'),
                  leading: const Icon(Icons.volunteer_activism_outlined),
                  title: Text(l10n.f9DlazdiceNazev),
                  subtitle: Text(l10n.f9DlazdicePodtitul),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/donation'),
                ),
                // D-04 (2026-08-31): export dat + deaktivace + smazání účtu.
                // Server to uměl už dřív, ale v appce na to nevedlo NIC —
                // přitom zásady ochrany dat obojí uživateli slibují.
                ListTile(
                  key: const Key('settings_my_data_tile'),
                  leading: const Icon(Icons.folder_shared_outlined),
                  title: Text(l10n.myDataTitle),
                  subtitle: Text(l10n.settingsMyDataSubtitle),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/my-data'),
                ),

                // --- 🤖 U5-7: ChatGPT (Sign in with ChatGPT) ---
                // Přihlášení / odhlášení AI asistenta katalogu jídel
                // (rozhodnutí majitele 11. 10. 2026: jen tady). ⛔ Alarmů
                // ani výpočtu dávky se netýká.
                const ChatGptSekce(),

                // --- About ---
                _SectionHeader(title: l10n.aboutSection),
                ListTile(
                  leading: const Icon(Icons.info_outline),
                  title: Text(l10n.aboutVersion),
                  // ⭐ Jediný zdroj verze (AppBuildInfo, hlídaný testem proti
                  // pubspec.yaml). Do 2026-09-02 tady stálo „1.0.1" BEZ build
                  // čísla, zatímco do dohledu a do hlášení o pádu šlo
                  // „1.0.1+2" — tester tedy četl jiné číslo, než jaké jsi
                  // viděl ty.
                  subtitle: const Text(AppBuildInfo.display),
                ),
                // RUN9-APP-ID (9. 11. 2026): ID aplikace + otisk podpisu
                // (instalace serveru ho potřebuje do assetlinks.json).
                const IdAplikaceTile(),
                // Neblokující upozornění na novější verzi (N2). ⛔ ŽÁDNÝ
                // dialog, banner ani notifikace — jen řádek, který tu buď je,
                // nebo není. Když se verzi nepodaří zjistit (offline, server
                // mlčí, rozbité číslo), `newerAvailable` zůstane `null`
                // a ⭐ appka se chová PŘESNĚ jako dřív (fail-open).
                const NewerVersionTile(),
                // ⭐ U14 / E6 A (B17): kontakt z konfigurace serveru, ⛔ natvrdo.
                const KontaktTile(),
                // M309b: Nutrition data attribution (ODbL license required)
                // \u2B50 B8 (POTRAVINY-BLS): BLS 4.0 je pod CC BY 4.0 \u21D2 atribuce
                // je povinn\u00E1 (zdroj, licence, \u201Eupraveno, p\u0159elo\u017Eeno").
                ListTile(
                  leading: const Icon(Icons.restaurant_menu_outlined),
                  title: const Text('Nutri\u010Dn\u00ED data'),
                  subtitle: Text(
                    'Open Food Facts (openfoodfacts.org) \u2014 licence ODbL\n'
                    'USDA FoodData Central \u2014 public domain\n${l10n.b8FoodAttributionBls}',
                    key: const Key('settings_nutrition_attribution'),
                  ),
                  isThreeLine: true,
                ),
                // M311f: Method info card
                ListTile(
                  leading: const Icon(Icons.calculate_outlined),
                  title: Text(l10n.settingsBolusMethodTitle),
                  subtitle: Text(l10n.settingsBolusMethodSubtitle),
                  onTap: () {
                    showDialog<void>(
                      context: context,
                      builder: (ctx) => AlertDialog(
                        title: Text(l10n.settingsBolusMethodDialogTitle),
                        content: SingleChildScrollView(
                          child: Text(
                            '${l10n.settingsBolusMethodMidi}\n\n'
                            '${l10n.settingsBolusMethodClassic}\n\n'
                            // ⭐ NEW08 / K5-2 + DK4 (V2c-M): nové pořadí —
                            // dřív tu stálo „1. Ruční" (R3 A). Text je
                            // v ARB pod `settingsBolusMethodIsfPriority`.
                            '${l10n.settingsBolusMethodIsfPriority}\n\n'
                            '${l10n.settingsBolusMethodIcrPriority}',
                          ),
                        ),
                        actions: [
                          TextButton(
                            onPressed: () => Navigator.pop(ctx),
                            child: Text(l10n.settingsBolusMethodOk),
                          ),
                        ],
                      ),
                    );
                  },
                ),
                ListTile(
                  leading: const Icon(Icons.privacy_tip_outlined),
                  title: Text(l10n.aboutPrivacyPolicy),
                  // ⭐ 17. 11. 2026: text zásad ze serveru provozovatele
                  // (`GET /api/v1/app/privacy`), ⛔ natvrdo v appce.
                  onTap: () => ukazZasadyOchranyDat(context),
                ),
                // --- Default chart range ---
                ListTile(
                  leading: const Icon(Icons.show_chart),
                  title: Text(l10n.settingsDefaultChartRange),
                  subtitle: Text('${state.defaultChartRangeHours}h'),
                  onTap: () => _showPicker(
                    context,
                    title: l10n.settingsDefaultChartRange,
                    items: const {
                      '3': '3h',
                      '12': '12h',
                      '24': '24h',
                    },
                    selected: state.defaultChartRangeHours.toString(),
                    onSelected: (v) => context
                        .read<SettingsCubit>()
                        .setDefaultChartRangeHours(int.parse(v)),
                  ),
                ),

                // --- Podpora / diagnostika ---
                // AUD8-M1-003 follow-up (2026-07-31): DIAGNOSTIKA (read-only
                // log + export) je pro podporu nutná i v release buildu —
                // dokud viselo jen v /debug, nešel reálný problém vůbec
                // diagnostikovat. Destruktivní vývojářské nástroje (raw SQL,
                // NFC override, FYZICKÉ mazání dávek) zůstávají výhradně v
                // /debug, které je v release nedostupné (guard v app_router).
                // Stránka /diagnostics je čistě čtecí a citlivé údaje rediguje.
                const _SectionHeader(title: 'Podpora'),
                ListTile(
                  leading: const Icon(Icons.bug_report_outlined),
                  title: const Text('Diagnostika / Export logů'),
                  subtitle: const Text(
                    'Zachycené logy (bez citlivých údajů) — pošlete je při '
                    'řešení problému',
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/diagnostics'),
                ),
                // 🆘 P6 / F6 (RUN9b, majitel 10. 11. 2026 „klidne ANO"):
                // technický balíček s náhledem, uživatel ho odešle sám.
                ListTile(
                  key: const Key('settings_nahlasit_problem'),
                  leading: const Icon(Icons.support_agent_outlined),
                  title: Text(l10n.p6Titulek),
                  subtitle: Text(l10n.p6Popis),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/nahlasit-problem'),
                ),

                const Divider(height: 32),

                // --- Wizard re-run ---
                _RerunWizardTile(l10n: l10n),

                // --- 📱 „Tvůj server" (VV-B1, kontrolní seznam §7.3 bod 6) ---
                _ServerTile(l10n: l10n),

                // --- 📤 Neodeslané záznamy (§3.7 c2 import, c3 karanténa) ---
                // Pruh karantény se ukáže jen, když v ní něco čeká (DK11).
                const KarantenaPruh(),
                _ImportNeodeslanychTile(l10n: l10n),

                // --- Logout ---
                _LogoutTile(l10n: l10n),

                const SizedBox(height: 16),

                // --- Version (7x tap → debug) ---
                const _VersionFooter(),

                const SizedBox(height: 32),
              ],
            ),
          ),
        );
      },
    );
  }
}

// ─── Section header ─────────────────────────────────────────────

class _SectionHeader extends StatelessWidget {
  const _SectionHeader({required this.title});

  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 24, 16, 8),
      child: Text(
        title.toUpperCase(),
        style: DT.font(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          // 🎨 T2-A (PŘEDAT T1-F): akcent z tématu (výchozí měděná).
          color: AccentPalette.of(context).accent,
          letterSpacing: 1.2,
        ),
      ),
    );
  }
}

// ─── Profile tiles ──────────────────────────────────────────────

class _LanguageTile extends StatelessWidget {
  const _LanguageTile({required this.state});

  final SettingsState state;

  static const _labels = {'cs': 'Čeština', 'en': 'English', 'sk': 'Slovenčina'};

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<SettingsCubit>();

    return ListTile(
      leading: const Icon(Icons.language),
      title: Text(l10n.language),
      subtitle: Text(_labels[state.language] ?? state.language),
      onTap: () => _showPicker(
        context,
        title: l10n.language,
        items: _labels,
        selected: state.language,
        onSelected: cubit.setLanguage,
      ),
    );
  }
}

// 🗑️ T1-F (O7b = B, 30. 9. 2026): zde byla `_ThemeModeTile` (Systém /
// Světlý / Tmavý). Světlé téma bylo z velké části nefunkční (obsah bere
// barvy natvrdo z tmavých `DT.*`) ⇒ volba skrytá, místo ní akcentní barva
// (`AccentColorTile`). Uložená hodnota `theme_mode` zůstává v telefonu,
// ale vždy se použije tmavý režim (`AppSettingsNotifier.effectiveThemeMode`).
// 🌗 RUN8 B9 (5. 11. 2026): skutečný světlý režim je hotový ⇒ nová volba
// `AppearanceModeTile` (vlastní klíč `app_vzhled_rezim`, výchozí tmavý).

// ─── Glucose tiles ──────────────────────────────────────────────

class _GlucoseUnitTile extends StatelessWidget {
  const _GlucoseUnitTile({required this.state});

  final SettingsState state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<SettingsCubit>();

    return ListTile(
      leading: const Icon(Icons.straighten),
      title: Text(l10n.wizardUnitLabel),
      // Web 14. kolo 1.4 (majitel 25. 11.): volba mění jen zadání cílů a prahů.
      subtitle: Text('${state.glucoseUnit}\n${l10n.jednotkyJenCileAPrahy}'),
      isThreeLine: true,
      onTap: () => _showPicker(
        context,
        title: l10n.wizardUnitLabel,
        items: const {'mmol/L': 'mmol/L', 'mg/dL': 'mg/dL'},
        selected: state.glucoseUnit,
        onSelected: cubit.setGlucoseUnit,
      ),
    );
  }
}

// ─── C3: CGM smoothing tile ─────────────────────

class _CgmSmoothingTile extends StatelessWidget {
  const _CgmSmoothingTile({required this.state});

  final SettingsState state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<SettingsCubit>();

    return SwitchListTile(
      secondary: const Icon(Icons.show_chart),
      title: Text(l10n.settingsCgmSmoothingTitle),
      subtitle: Text(l10n.settingsCgmSmoothingSubtitle),
      value: state.cgmSmoothingEnabled,
      onChanged: cubit.setCgmSmoothingEnabled,
    );
  }
}

// 🗑️ 2026-09-17: `_IntegrationTile` smazán — používala ho POUZE sekce
// „Integrace" (HA / InfluxDB / Nightscout), která je taky pryč.
// Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

// ─── Privacy tiles ──────────────────────────────────────────────

class _BiometricAuthTile extends StatelessWidget {
  const _BiometricAuthTile({required this.state});

  final SettingsState state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<SettingsCubit>();

    return SwitchListTile(
      secondary: const Icon(Icons.fingerprint),
      title: Text(l10n.settingsBiometricAuth),
      subtitle: Text(l10n.settingsBiometricAuthDesc),
      value: state.biometricAuthEnabled,
      onChanged: cubit.setBiometricAuthEnabled,
    );
  }
}

// ─── Wizard re-run ──────────────────────────────────────────────

class _RerunWizardTile extends StatelessWidget {
  const _RerunWizardTile({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    final cubit = context.read<SettingsCubit>();

    return ListTile(
      leading: const Icon(Icons.restart_alt),
      title: Text(l10n.settingsRerunWizard),
      onTap: () async {
        await cubit.resetWizard();
        if (context.mounted) context.go('/wizard');
      },
    );
  }
}

// ─── 📱 Tvůj server (vlna 27. 10. 2026) ─────────────────────────

/// Ke kterému serveru appka patří (jen zobrazení — mění se na přihlašovací
/// obrazovce). ⭐ A6: pozadí bez adresy (`no_server_configured`) ⇒ pruh
/// DK11 „alarmy z Libre běží, data se neodesílají". ⛔ Nic z alarmů.
class _ServerTile extends StatefulWidget {
  const _ServerTile({required this.l10n});

  final AppLocalizations l10n;

  @override
  State<_ServerTile> createState() => _ServerTileState();
}

class _ServerTileState extends State<_ServerTile> {
  bool _pozadiBezAdresy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_nacti());
  }

  Future<void> _nacti() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final bez = prefs.getString(PrefKeys.bgBackendTokenFaultCode) ==
          'no_server_configured';
      if (mounted && bez != _pozadiBezAdresy) {
        setState(() => _pozadiBezAdresy = bez);
      }
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final l10n = widget.l10n;
    final origin = ServerConfig.origin;
    final error = Theme.of(context).colorScheme.error;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ListTile(
          key: const ValueKey('settings-server'),
          leading: const Icon(Icons.dns_outlined),
          title: Text(l10n.vsNastaveniServer),
          subtitle: Text(
            origin == null
                ? l10n.vsNastaveniServerNeznamy
                : '$origin\n${l10n.vsNastaveniServerZmena}',
          ),
        ),
        if (_pozadiBezAdresy || origin == null)
          Padding(
            key: const ValueKey('settings-pozadi-bez-adresy'),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
            child: Text(
              l10n.vsPozadiBezAdresy,
              style: TextStyle(color: error),
            ),
          ),
      ],
    );
  }
}

// ─── 📤 Import neodeslaných záznamů (§3.7 c2) ────────────────────

/// Nastavení → „Importovat neodeslané záznamy": soubor ⇒ náhled (vč.
/// možných duplicit ±5 min) ⇒ potvrzení ⇒ fronta na AKTUÁLNÍ server a účet.
class _ImportNeodeslanychTile extends StatelessWidget {
  const _ImportNeodeslanychTile({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      key: const ValueKey('settings-import-neodeslanych'),
      leading: const Icon(Icons.upload_file_outlined),
      title: Text(l10n.vs2ImportTile),
      subtitle: Text(l10n.vs2ImportTileSub),
      onTap: () async {
        final messenger = ScaffoldMessenger.of(context);
        final veta = await importovatNeodeslaneZeSouboru(context);
        if (veta != null) {
          messenger.showSnackBar(SnackBar(content: Text(veta)));
        }
      },
    );
  }
}

// ─── Logout ─────────────────────────────────────────────────────

class _LogoutTile extends StatelessWidget {
  const _LogoutTile({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    final cubit = context.read<SettingsCubit>();

    return ListTile(
      leading: Icon(Icons.logout, color: Theme.of(context).colorScheme.error),
      title: Text(
        l10n.logoutButton,
        style: TextStyle(color: Theme.of(context).colorScheme.error),
      ),
      onTap: () async {
        // 2026-08-26: odhlášení zastaví alarmy na hypo/hyper → nikdy bez
        // potvrzení. Logika odhlášení je beze změny, jen předřazený dialog.
        if (!await showLogoutConfirmDialog(context)) return;
        if (!context.mounted) return;
        await cubit.logout();
        if (context.mounted) context.go('/login');
      },
    );
  }
}

// ─── Version footer (7x tap → debug) ───────────────────────────

class _VersionFooter extends StatefulWidget {
  const _VersionFooter();

  @override
  State<_VersionFooter> createState() => _VersionFooterState();
}

class _VersionFooterState extends State<_VersionFooter> {
  int _tapCount = 0;
  static const _tapsNeeded = 7;

  @override
  Widget build(BuildContext context) {
    const version = AppBuildInfo.display;

    return GestureDetector(
      // REGRESE (2026-07-31): odpočet „3× / 2× / 1×" běžel i v release, ale
      // navigace byla zaguardovaná (AUD8-M1-003) → po sedmém klepnutí se
      // NESTALO NIC. Tiché selhání je horší než chybějící funkce: uživatel
      // neví, jestli je rozbitá appka, nebo on. Buď odpočet vede někam, nebo
      // vůbec nezačne — v release proto neběží (`onTap == null`) a podpora má
      // místo něj řádnou položku „Diagnostika / Export logů" v Nastavení.
      onTap: !kDebugMode
          ? null
          : () {
              _tapCount++;
              if (_tapCount >= _tapsNeeded) {
                _tapCount = 0;
                // Developer /debug = raw SQL, NFC override, FYZICKÉ mazání
                // dávek → jen debug build (route má vlastní guard navíc).
                context.push('/debug');
              } else if (_tapCount >= 4) {
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(
                    content: Text(
                      '${_tapsNeeded - _tapCount} taps to developer mode',
                    ),
                    duration: const Duration(seconds: 1),
                  ),
                );
              }
            },
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Text(
            'GlucoBite v$version',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.outline,
                ),
          ),
        ),
      ),
    );
  }
}

// ─── Help icon helper ─────────────────────────────────────────

// ─── M88: CGM Connection tiles → přesunuty do sensor_libre_page.dart ──────
// _ConnectionModeTile / _LluCredentialsTile / _LluLoginForm nyní žijí na
// stránce Senzor → FreeStyle Libre. _showPicker níže zůstává (používají ho
// tiles jazyka/motivu/jednotek/rozsahu grafu).

// ─── Shared picker ──────────────────────────────────────────────

Future<void> _showPicker(
  BuildContext context, {
  required String title,
  required Map<String, String> items,
  required String selected,
  required Future<void> Function(String) onSelected,
}) {
  return showModalBottomSheet<void>(
    context: context,
    builder: (_) => Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Padding(
          padding: const EdgeInsets.all(16),
          child: Text(title, style: Theme.of(context).textTheme.titleMedium),
        ),
        ...items.entries.map(
          (e) => ListTile(
            leading: Icon(
              e.key == selected
                  ? Icons.radio_button_checked
                  : Icons.radio_button_unchecked,
            ),
            title: Text(e.value),
            onTap: () {
              onSelected(e.key);
              Navigator.pop(context);
            },
          ),
        ),
        const SizedBox(height: 16),
      ],
    ),
  );
}

// ─── M98: Background Monitoring Tile ────────────────────────────

/// O-04: strojový kód chyby background smyčky → čitelný text pro uživatele.
///
/// ⭐ Vytaženo z privátního `State` ven (2026-09-01), aby šlo OTESTOVAT, že
/// Dexcom-only uživateli hláška neukazuje na senzor Libre, který nikdy neměl.
String bgMonitorErrorLabel(String? code) {
  if (code == null) return '';
  switch (code) {
    case 'no_llu_creds':
      return 'chybí přihlášení k LibreLinkUp';
    case 'no_backend_token':
      return 'odhlášeno (chybí token serveru)';
    case 'llu_relogin_failed':
      return 'přihlášení k LibreLinkUp selhalo';
    // ⚠️ 2026-09-01: `llu_no_data` i `no_readings` mluví VÝHRADNĚ o přímé
    // LibreLinkUp cestě — do té se smyčka pustí jen tehdy, když má telefon
    // LLU přihlášení. U Dexcom-only uživatele je takový kód zbytek po staré
    // konfiguraci (viz `_bgClearStaleLluMirror`), ne porucha senzoru; hláška
    // to proto říká rovnou, ať se to nehledá jako závada CGM.
    case 'llu_no_data':
    case 'no_readings':
      return 'LibreLinkUp nevrací data '
          '(Libre nepoužíváte? pak jde o zbytek po starém nastavení)';
    case 'exception':
      return 'výpadek sítě';
    // 2026-08-30: Dexcom-only uživatel nemá LLU creds → smyčka na pozadí
    // tahá CGM ZE SERVERU. Tyhle kódy proto znamenají „serverová cesta
    // nedodává" (mrtvý serverový poller / síť), NE „senzor je odpojený" —
    // bez rozlišení se to hledá strašně blbě.
    case 'server_pull_exception':
      return 'server neodpovídá (data ze serveru)';
    // 2026-09-01: tenhle stav dřív sdílel kód `no_readings` s Libre větví,
    // takže se Dexcom-only uživateli hlásila porucha senzoru, který nemá.
    case 'server_no_readings':
      return 'server zatím nemá čerstvá data (poller ~5 min)';
    // 🔴 R1-C (run6, 3. 11. 2026): přímé čtení Dexcom Share z telefonu.
    // DK11: řekni PROČ (⛔ jen „chyba"); záloha přes server běží dál.
    case 'dexcom_odmitnuto':
      return 'Dexcom odmítl jméno nebo heslo — zkontrolujte přihlášení '
          '(Menu → Senzor)';
    case 'dexcom_zamek':
      return 'Dexcom dočasně zablokoval přihlašování — telefon chvíli počká';
    // ⭐ RUN8 A17 / K6-5: 429 ⛔ není špatné heslo (dřív „zablokoval“).
    case 'dexcom_429':
      return 'Dexcom teď odmítá příliš mnoho dotazů — telefon chvíli počká';
    case 'dexcom_odklad':
      return 'Dexcom nedávno odmítl přihlášení — telefon čeká, než to '
          'zkusí znovu';
    case 'dexcom_sit':
      return 'Dexcom neodpovídá (síť) — zkusí se za 5 min';
    case 'dexcom_no_data':
      return 'Dexcom nemá za poslední hodinu žádné měření';
    case 'dexcom_relace':
      return 'přihlášení k Dexcomu hned vypršelo — zkusí se za 5 min';
    case 'dexcom_parse':
    case 'dexcom_exception':
      return 'nečekaná odpověď Dexcomu — zkusí se za 5 min';
    case 'dexcom_ucet_zmenen':
      return 'účet se během čtení změnil — Dexcom se nečetl';
    default:
      if (code.startsWith('dexcom_http_')) {
        return 'chyba Dexcom Share (${code.substring(12)})';
      }
      if (code.startsWith('server_http_')) {
        return 'server odmítl dotaz (${code.substring(12)})';
      }
      if (code == 'llu_http_429' || code == 'llu_http_430') {
        return 'LibreLinkUp dočasně omezil přihlašování (moc pokusů) — appka to zkusí sama';
      }
      if (code.startsWith('llu_http_')) {
        return 'chyba LibreLinkUp (${code.substring(9)})';
      }
      if (code.startsWith('push_http_')) {
        return 'server odmítl data (${code.substring(10)})';
      }
      return code;
  }
}

class _BackgroundMonitoringTile extends StatefulWidget {
  const _BackgroundMonitoringTile();

  @override
  State<_BackgroundMonitoringTile> createState() =>
      _BackgroundMonitoringTileState();
}

class _BackgroundMonitoringTileState extends State<_BackgroundMonitoringTile> {
  bool _running = false;
  /// Kanonický stav (`bgcgm_enabled`) — podle něj běží alarmy i provozní tep.
  bool _enabled = false;
  // O-04 (Codex audit 2026-07): health snímek (poslední CGM/push/chyba) ze
  // SharedPreferences, který zapisuje background isolate. null = ještě nenačteno.
  BgMonitorHealth? _health;
  // O-04 fix (2026-07): background isolate zapisuje health až ASYNCHRONNĚ po
  // zapnutí monitoringu. Bez periodického reloadu by „čekám na první data"
  // nikdy nepřeskočilo na reálná data (a časy „před X min" by zamrzly), protože
  // _loadStatus() se volal jen v initState + po přepnutí. Tiká, jen když jsme
  // mounted; zrušen v dispose.
  Timer? _healthTimer;

  @override
  void initState() {
    super.initState();
    _loadStatus();
    _healthTimer = Timer.periodic(
      const Duration(seconds: 15),
      (_) => _loadStatus(),
    );
  }

  @override
  void dispose() {
    _healthTimer?.cancel();
    super.dispose();
  }

  Future<void> _loadStatus() async {
    final running = await BackgroundCgmService.isRunning();
    // ⭐ 2026-09-01: KANONICKÝ stav monitoringu (`bgcgm_enabled`) — tentýž,
    // podle kterého se řídí runtime brány i provozní tep. Přepínač do teď
    // ukazoval jen `isRunning()`; když se ty dva rozešly, obrazovka tvrdila
    // „✅ Běží" a dohled současně „⛔ VYPNUTO uživatelem" — a uživatel neměl
    // šanci ten rozdíl uvidět, natož spravit.
    final enabled = await BackgroundCgmService.isEnabled();
    // O-04: heartbeat/health stav — poslední pokus/úspěch/chyba background sync.
    final health = await BackgroundCgmService.getHealthSnapshot();
    if (mounted) {
      setState(() {
        _running = running;
        _enabled = enabled;
        _health = health;
      });
    }
  }

  /// O-04: „před X min/h/d" z lokálního času (null → pomlčka).
  String _ago(AppLocalizations l10n, DateTime? t) {
    if (t == null) return '—';
    final d = DateTime.now().difference(t);
    if (d.isNegative || d.inMinutes < 1) return l10n.settingsAgoJustNow;
    if (d.inMinutes < 60) return l10n.cgmAgo(d.inMinutes);
    if (d.inHours < 24) return l10n.settingsAgoHours(d.inHours);
    return l10n.settingsAgoDays(d.inDays);
  }

  /// AUD8-005: je poslední MĚŘENÍ zastaralé? Práh záměrně o něco volnější než
  /// signal-loss (15 min default), ať to nebliká při běžném 5min intervalu
  /// a jednom vynechaném bodu. `null` = ještě nic nedorazilo → NEoznačovat
  /// červeně (to řeší vlastní text „zatím žádné").
  bool _cgmStale(BgMonitorHealth h) {
    final t = h.lastReadingAt;
    if (t == null) return false;
    return DateTime.now().difference(t) > const Duration(minutes: 20);
  }

  /// O-04: strojový kód chyby → čitelný text pro uživatele.
  String _errorLabel(String? code) => bgMonitorErrorLabel(code);

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return Column(
      children: [
        SwitchListTile(
          secondary: Icon(
            _enabled ? Icons.sync : Icons.sync_disabled,
            color: _enabled
                ? (_running ? context.gb.good : context.gb.warn)
                : context.gb.text3,
          ),
          title: Text(l10n.backgroundMonitoring),
          // ⭐ 2026-09-01: přepínač ukazuje KANONICKÝ stav, podtitulek k tomu
          // dodává, jestli služba fakticky běží. Rozpor „zapnuto, ale služba
          // neběží" je informace, ne chyba zobrazení — a musí být vidět tady,
          // ne až v dohledu.
          subtitle: Text(
            !_enabled
                ? l10n.notifBgServiceStopped
                : _running
                    ? l10n.notifBgServiceRunning
                    : 'Zapnuto, ale služba neběží — vypněte a znovu zapněte',
          ),
          value: _enabled,
          onChanged: (v) async {
            if (v) {
              await BackgroundCgmService.startService();

              // Check actual system battery optimization state:
              final isIgnoring =
                  await Permission.ignoreBatteryOptimizations.isGranted;

              if (!isIgnoring && context.mounted) {
                await showDialog<void>(
                  context: context,
                  barrierDismissible: false,
                  builder: (ctx) => AlertDialog(
                    title: const Text('🔋 Důležité nastavení'),
                    content: const Text(
                      'Pro spolehlivé měření glykémie '
                      'i se zamčeným displejem musíte '
                      'vypnout optimalizaci baterie '
                      'pro GlucoBite.\n\n'
                      'Bez tohoto nastavení Android '
                      'ukončí sledování v noci '
                      'i při nabíjení.\n\n'
                      'V dalším kroku vyberte '
                      '"Neomezeno" nebo '
                      '"Neoptimalizovat".',
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(ctx),
                        child: const Text('Později'),
                      ),
                      FilledButton(
                        onPressed: () async {
                          Navigator.pop(ctx);
                          await openAppSettings();
                        },
                        style: FilledButton.styleFrom(
                          backgroundColor: context.gb.copper.accentPress,
                        ),
                        child: const Text('Otevřít nastavení'),
                      ),
                    ],
                  ),
                );
              }
            } else {
              // ⭐ AUD-03: tady to vypnul ČLOVĚK v Nastavení ⇒ pojistka mrtvého
              // muže se smí sundat (jinak by za 45 min hlásila jeho vlastní volbu).
              await BackgroundCgmService.stopService(vypnulUzivatel: true);
            }
            await _loadStatus();
            // ⭐ 2026-09-01: řekni to serveru HNED.
            //
            // Tep se jinak veze na background cyklu — jenže VYPNUTÍM
            // monitoringu ten cyklus zaniká, takže by se dohled o změně
            // nedozvěděl nikdy a hlásil by dál starý stav. A po ZAPNUTÍ by
            // ještě půl hodiny svítilo „VYPNUTO uživatelem".
            // Best-effort, nikdy nehází.
            await BackgroundCgmService.sendHeartbeatNow();
          },
        ),
        // 2026-08-31: „běží, ale NEDORUČÍ". Bez POST_NOTIFICATIONS se
        // vyhodnocený hypo alarm zobrazí nikomu — a POJISTKA MRTVÉHO MUŽE
        // tenhle případ ze své podstaty CHYTIT NEMŮŽE: hlásí se taky
        // notifikací. Proto pozitivní kontrola stavu přímo tady, hned
        // u přepínače, který monitoring zapíná.
        FutureBuilder<PermissionStatus>(
          future: Permission.notification.status,
          builder: (ctx, snap) {
            if (!_running) return const SizedBox();
            final granted = snap.data?.isGranted ?? false;
            if (granted) return const SizedBox();
            return Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Row(
                children: [
                  const Icon(
                    Icons.notifications_off,
                    size: 14,
                    color: SemanticColors.alarmRisk,
                  ),
                  const SizedBox(width: 6),
                  const Expanded(
                    child: Text(
                      '⛔ Aplikace nemá povolené notifikace — monitoring '
                      'sice běží, ale ŽÁDNÝ alarm (ani hypo) se nezobrazí',
                      style: TextStyle(
                        fontSize: 11,
                        color: SemanticColors.alarmRisk,
                      ),
                    ),
                  ),
                  TextButton(
                    onPressed: () async {
                      await BackgroundCgmService
                          .requestNotificationPermission();
                      setState(() {});
                    },
                    child: Text(
                      'Povolit',
                      style: TextStyle(
                        fontSize: 11,
                        color: context.gb.copper.accentPress,
                      ),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
        // ⭐ 2026-09-02: „prahy alarmů se možná nikdy nestáhly ze serveru".
        // Patří sem, mezi ostatní POZITIVNÍ kontroly stavu — monitoring může
        // vesele běžet a přitom vyhodnocovat výchozí prahy místo uživatelových.
        // Když je vše ověřené, řádek se nezobrazí.
        const SettingsRestoreStatusBanner(dense: true),
        // M155: Battery optimization status indicator
        FutureBuilder<PermissionStatus>(
          future: Permission.ignoreBatteryOptimizations.status,
          builder: (ctx, snap) {
            final granted = snap.data?.isGranted ?? false;
            if (!_running) return const SizedBox();
            return Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Row(
                children: [
                  Icon(
                    granted ? Icons.battery_saver : Icons.battery_alert,
                    size: 14,
                    color: granted
                        ? SemanticColors.alarmOk
                        : SemanticColors.alarmRisk,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      granted
                          ? '✅ Optimalizace baterie vypnuta — '
                              'sledování bude spolehlivé'
                          : '⚠️ Optimalizace baterie je aktivní '
                              '— může způsobit výpadky v noci',
                      style: TextStyle(
                        fontSize: 11,
                        color: granted
                            ? SemanticColors.alarmOk
                            : SemanticColors.alarmRisk,
                      ),
                    ),
                  ),
                  if (!granted)
                    TextButton(
                      onPressed: () async {
                        await openAppSettings();
                        setState(() {});
                      },
                      child: Text(
                        'Opravit',
                        style: TextStyle(
                          fontSize: 11,
                          color: context.gb.copper.accentPress,
                        ),
                      ),
                    ),
                ],
              ),
            );
          },
        ),
        // T4 (2026-09-21): přesné budíky. ⛔ Záměrně BEZ podmínky `_running`
        // — připomínky dávky a pizza efektu jedou přes přesné budíky i bez
        // monitoringu na pozadí. Ukáže se jen, když oprávnění PROKAZATELNĚ
        // chybí (viz `ExactAlarmStatusRow.needsAttention`).
        const ExactAlarmStatusRow(),
        // O-04 (Codex audit 2026-07): heartbeat/health stav pod přepínačem —
        // „poslední CGM/odeslání před X min" + případná poslední chyba. Zdroj:
        // BackgroundCgmService.getHealthSnapshot() (SharedPreferences,
        // zapisuje background isolate).
        //
        // O-04 fix (2026-07): dřív zavěšeno na `_health?.hasActivity` → hned po
        // zapnutí (bg isolate ještě nic nezapsal) i po celou dobu, než dorazil
        // první snímek, se blok NEZOBRAZIL a uživatel v Nastavení nic neviděl.
        // Teď se ukáže VŽDY, když monitoring běží; než dorazí první data,
        // _buildHealthInfo() vykreslí „čekám na první data".
        if (_running) _buildHealthInfo(l10n),
      ],
    );
  }

  /// O-04: řádky s posledním úspěšným CGM/pushem a poslední chybou monitoringu.
  /// Když ještě nedorazila žádná aktivita (čerstvě zapnuto / bg isolate zatím
  /// nic nezapsal), ukáže aspoň „monitoring běží, čekám na první data".
  Widget _buildHealthInfo(AppLocalizations l10n) {
    final h = _health;
    final infoStyle = TextStyle(fontSize: 11, color: context.gb.text3);
    const errStyle = TextStyle(fontSize: 11, color: SemanticColors.alarmRisk);

    // Čerstvě zapnuto / žádný snímek ještě nedorazil → potvrď aspoň běh.
    if (h == null || !h.hasActivity) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
        child: Row(
          children: [
            const SizedBox(
              width: 12,
              height: 12,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                l10n.settingsBgWaitingFirstData,
                style: infoStyle,
              ),
            ),
          ],
        ),
      );
    }

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // AUD8-005: „Poslední CGM" = čas MĚŘENÍ, ne čas úspěšné HTTP
          // odpovědi. Dřív tu svítilo „právě teď", zatímco graf hlásil stará
          // data — server totiž vrátí 200 i na hodiny staré měření.
          Row(
            children: [
              Icon(Icons.download_done,
                  size: 14, color: _cgmStale(h) ? errStyle.color : infoStyle.color,),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  h.lastReadingAt == null
                      ? l10n.settingsBgLastCgmNone
                      : _cgmStale(h)
                          ? l10n.settingsBgLastCgmStale(
                              _ago(l10n, h.lastReadingAt),
                            )
                          : l10n.settingsBgLastCgm(
                              _ago(l10n, h.lastReadingAt),
                            ),
                  style: _cgmStale(h) ? errStyle : infoStyle,
                ),
              ),
            ],
          ),
          const SizedBox(height: 2),
          // AUD8-005: oddělené značky per cestě — jedna značka pro tři různé
          // věci byla přesně příčina té lži. Tady je vidět, KTERÁ cesta žije.
          Row(
            children: [
              Icon(Icons.timeline, size: 14, color: context.gb.text3),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  l10n.settingsBgCycles(
                    _ago(l10n, h.lastCycleFgsAt),
                    _ago(l10n, h.lastCycleWmAt),
                    _ago(l10n, h.lastCycleFgAt),
                  ),
                  style: infoStyle,
                ),
              ),
            ],
          ),
          const SizedBox(height: 2),
          Row(
            children: [
              Icon(Icons.cloud_done,
                  size: 14, color: context.gb.text3,),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  l10n.settingsBgLastPush(_ago(l10n, h.lastPushSuccessAt)),
                  style: infoStyle,
                ),
              ),
            ],
          ),
          if (h.hasError) ...[
            const SizedBox(height: 2),
            Row(
              children: [
                const Icon(Icons.error_outline,
                    size: 14, color: SemanticColors.alarmRisk,),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.settingsBgLastError(
                      _errorLabel(h.lastErrorCode),
                      _ago(l10n, h.lastErrorAt),
                    ),
                    style: errStyle,
                  ),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

// \u2500\u2500\u2500 16. 9. 2026: \u201eVyzkou\u0161et notifikaci" \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
//
// \ud83d\udd34 PRO\u010c VZNIKLO: `sendTestNotification()` existovalo, \u26d4 ale volalo ho
// jedin\u00e9 m\u00edsto \u2014 `/debug`, kter\u00e1 je v release zablokovan\u00e1. \u21d2 U\u017eivatel
// v ostr\u00e9 appce \u26d4 nem\u011bl jak ov\u011b\u0159it, \u017ee mu v\u016fbec n\u011bco doraz\u00ed.
//
// \u26a0\ufe0f\u26a0\ufe0f PRO\u010c SE TO JMENUJE \u201eVyzkou\u0161et notifikaci" A \u26d4 NE \u201eTest alarmu":
// jde to kan\u00e1lem `cgm_alarm_high` \u2014 \u26d4 jin\u00fdm, ne\u017e jde hypo alarm
// (`cgm_alarm_low` / `cgm_alarm_low_dnd`, `Importance.max`, `CATEGORY_ALARM`,
// p\u0159eb\u00edj\u00ed Neru\u0161it). \u21d2 U\u017eivatel m\u016f\u017ee m\u00edt n\u00edzk\u00fd kan\u00e1l ztlumen\u00fd a tenhle test
// mu p\u0159esto projde ZELEN\u011a.
// \u2b50\u2b50 PRAVIDLO: *Zkou\u0161ka, kter\u00e1 jde jinou cestou ne\u017e to zkou\u0161en\u00e9, \u26d4 nen\u00ed
// zkou\u0161ka \u2014 je to uji\u0161t\u011bn\u00ed. A fale\u0161n\u00e9 uji\u0161t\u011bn\u00ed na alarmov\u00e9 cest\u011b je hor\u0161\u00ed
// ne\u017e p\u0159iznan\u00e1 mezera.*
// \u21d2 Text tla\u010d\u00edtka i podtitulek jsou proto Z\u00c1M\u011aRN\u011a opatrn\u00e9. \u26d4 Kdo je
// p\u0159ep\u00ed\u0161e na \u201ealarm", mus\u00ed nejd\u0159\u00edv zm\u011bnit kan\u00e1l \u2014 a p\u0159e\u010d\u00edst si varov\u00e1n\u00ed
// o nevratn\u00e9m zalo\u017een\u00ed bypass kan\u00e1lu v `sendTestNotification()`.
class _TestNotificationTile extends StatelessWidget {
  const _TestNotificationTile();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ListTile(
      key: const Key('settings_test_notification_tile'),
      leading: const Icon(Icons.notifications_active),
      title: Text(l10n.settingsTestNotificationTitle),
      subtitle: Text(l10n.settingsTestNotificationSubtitle),
      onTap: () async {
        final messenger = ScaffoldMessenger.of(context);
        try {
          await BackgroundCgmService.sendTestNotification();
          messenger.showSnackBar(
            SnackBar(
              content: Text(l10n.settingsTestNotificationSent),
            ),
          );
        } catch (e) {
          // \u26d4 Selh\u00e1n\u00ed testu \u26d4 NESM\u00cd shodit obrazovku Nastaven\u00ed.
          debugPrint('[Settings] testovaci notifikace selhala: $e');
          messenger.showSnackBar(
            SnackBar(
              content: Text(l10n.settingsTestNotificationFailed('$e')),
            ),
          );
        }
      },
    );
  }
}

// \u2500\u2500\u2500 2026-08-31: Hypo alarm \u00d7 re\u017eim Neru\u0161it \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
//
// P\u0159ep\u00edna\u010d NEm\u011bn\u00ed vlastnost notifika\u010dn\u00edho kan\u00e1lu \u2014 to Android neumo\u017e\u0148uje
// (vlastnosti jsou po vytvo\u0159en\u00ed nem\u011bnn\u00e9 a smaz\u00e1n\u00ed + znovuzalo\u017een\u00ed obnov\u00ed
// P\u016eVODN\u00cd nastaven\u00ed). P\u0159ep\u00edn\u00e1 se tedy to, KTER\u00dd kan\u00e1l hypo alarm pou\u017eije:
// zapnuto \u2192 kan\u00e1l s `setBypassDnd(true)`, vypnuto \u2192 p\u016fvodn\u00ed kan\u00e1l.
// Detailn\u00ed zd\u016fvodn\u011bn\u00ed i odkazy na dokumentaci: `alarm_dnd_service.dart`.
//
// Texty jsou v ARB pod prefixem `settingsDnd…`.
// ⭐ Web 10. kolo (25. 11. 2026, majitel: „ano … defaultne ale vypnute“, R1 5 min):
// alarm nízké glykémie volitelně hraje dokola. Logika: `alarm_dokola.dart`.
// ⛔ Výchozí vypnuto; funguje jen s kanálem přes Nerušit (přepínač nad tímto).
class _AlarmDokolaTile extends StatefulWidget {
  const _AlarmDokolaTile();

  @override
  State<_AlarmDokolaTile> createState() => _AlarmDokolaTileState();
}

class _AlarmDokolaTileState extends State<_AlarmDokolaTile> {
  bool _zapnuto = AlarmDokola.vychozi;
  bool _dnd = AlarmDndService.defaultEnabled;

  @override
  void initState() {
    super.initState();
    unawaited(_nacti());
  }

  Future<void> _nacti() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!mounted) return;
      setState(() {
        _zapnuto = AlarmDokola.zapnuto(prefs);
        _dnd = AlarmDndService.wantsBypass(prefs);
      });
    } catch (_) {}
  }

  Future<void> _prepni(bool v) async {
    setState(() => _zapnuto = v);
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(AlarmDokola.prefKey, v);
    } catch (_) {}
    await _nacti();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Column(
      children: [
        SwitchListTile(
          key: const ValueKey<String>('alarm_dokola_prepinac'),
          secondary: Icon(
            Icons.repeat,
            color: _zapnuto ? SemanticColors.alarmOk : context.gb.text3,
          ),
          title: Text(l10n.alarmDokolaTitle),
          subtitle: Text(
            l10n.alarmDokolaDesc(AlarmDokola.mezMinut),
            style: const TextStyle(fontSize: 12),
          ),
          value: _zapnuto,
          onChanged: (v) => unawaited(_prepni(v)),
        ),
        if (_zapnuto && !_dnd)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
            child: Row(
              children: [
                const Icon(
                  Icons.error_outline,
                  size: 14,
                  color: SemanticColors.alarmRisk,
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.alarmDokolaPotrebujeNerusit,
                    style: const TextStyle(
                      fontSize: 11,
                      color: SemanticColors.alarmRisk,
                    ),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class _DndBypassTile extends StatefulWidget {
  const _DndBypassTile();

  @override
  State<_DndBypassTile> createState() => _DndBypassTileState();
}

class _DndBypassTileState extends State<_DndBypassTile>
    with WidgetsBindingObserver {
  AlarmDndStatus? _status;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_load());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Opr\u00e1vn\u011bn\u00ed se ud\u011bluje v SYST\u00c9MOV\u00c9M nastaven\u00ed, tak\u017ee se zm\u011bna projev\u00ed a\u017e
    // po n\u00e1vratu do aplikace. Bez tohohle by tu sv\u00edtilo star\u00e9 \u201echyb\u00ed
    // povolen\u00ed" i pot\u00e9, co ho u\u017eivatel pr\u00e1v\u011b ud\u011blil.
    if (state == AppLifecycleState.resumed) unawaited(_load());
  }

  Future<void> _load() async {
    final s = await AlarmDndService.refresh();
    if (mounted) setState(() => _status = s);
  }

  Future<void> _toggle(bool value) async {
    setState(() => _busy = true);
    final s = await AlarmDndService.setEnabled(value);
    // ⭐ 2026-09-01: `setEnabled` → `refresh()` už dorovnal most do provozního
    // tepu (`mh_dnd_*`); tady se to jen pošle, ať dohled nečeká na příští
    // background cyklus. Do 8/2026 se most neaktualizoval vůbec a server
    // dostával hodnotu z posledního STARTU aplikace.
    unawaited(BackgroundCgmService.sendHeartbeatNow());
    if (!mounted) return;
    setState(() {
      _status = s;
      _busy = false;
    });
    // Zapnuto, ale bez opr\u00e1vn\u011bn\u00ed = nic to neud\u011bl\u00e1 \u2192 rovnou nab\u00eddni cestu ven.
    if (value && !s.policyGranted && mounted) {
      await _askForPermission();
    }
  }

  Future<void> _askForPermission() async {
    final l10n = AppLocalizations.of(context)!;
    final go = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.settingsDndDialogTitle),
        content: Text(l10n.settingsDndDialogBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.settingsLater),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.openSettings),
          ),
        ],
      ),
    );
    if (go ?? false) {
      await AlarmDndService.openPolicySettings();
      // Stav se dorovn\u00e1 s\u00e1m po n\u00e1vratu (didChangeAppLifecycleState).
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final s = _status;
    final wanted = s?.wanted ?? AlarmDndService.defaultEnabled;
    // M45 (2026-09-25): ztlumený kanál = alarm nezazní ani s bypassem →
    // nesvítit zeleně „zazní i v režimu Nerušit".
    final muted = s?.channelMuted ?? false;
    final active = (s?.active ?? false) && !muted;
    const warnColor = SemanticColors.alarmRisk;
    const okColor = SemanticColors.alarmOk;

    // \u26d4 Vypnut\u00ed je legitimn\u00ed volba, ale u\u017eivatel mus\u00ed v\u011bd\u011bt, co riskuje.
    final subtitle = !wanted
        ? l10n.settingsDndOff
        : muted
            ? l10n.alarmChannelMutedTitle
            : active
            ? l10n.settingsDndActive
            : s == null
                ? l10n.settingsDndChecking
                : l10n.settingsDndMissingPermission;

    return Column(
      children: [
        SwitchListTile(
          secondary: Icon(
            active ? Icons.notifications_active : Icons.do_not_disturb_on,
            color: active
                ? okColor
                : (wanted ? warnColor : context.gb.text3),
          ),
          title: Text(l10n.settingsDndTitle),
          subtitle: Text(
            subtitle,
            style: TextStyle(
              fontSize: 12,
              color: active ? null : warnColor,
            ),
          ),
          value: wanted,
          onChanged: _busy ? null : (v) => unawaited(_toggle(v)),
        ),
        // Vysv\u011btlen\u00ed rozsahu \u2014 a\u0165 je jasn\u00e9, \u017ee to neza\u010dne budit kv\u016fli v\u0161emu.
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 4),
          child: Text(
            l10n.settingsDndScope,
            style: TextStyle(fontSize: 11, color: context.gb.text3),
          ),
        ),
        if (wanted && s != null && !s.policyGranted)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
            child: Row(
              children: [
                const Icon(Icons.error_outline, size: 14, color: warnColor),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.settingsDndNoAccessWarn,
                    style: const TextStyle(fontSize: 11, color: warnColor),
                  ),
                ),
                TextButton(
                  onPressed: () => unawaited(_askForPermission()),
                  child: Text(
                    l10n.settingsAllow,
                    style: TextStyle(
                      fontSize: 11,
                      color: context.gb.copper.accentPress,
                    ),
                  ),
                ),
              ],
            ),
          ),
        // M45 (2026-09-25): kanál hypo alarmu je v systému ztlumený (Tichý /
        // bez zvuku / vypnutá oznámení). ⛔ Jen UKÁZAT a nabídnout odkaz do
        // systému — nastavení kanálu za uživatele nikdy neměníme (Q0 A).
        if (s != null && s.channelMuted)
          AlarmChannelMutedWarning(
            notificationsDisabled: s.notificationsEnabled == false,
            onOpenSettings: () => unawaited(
              AlarmDndService.openLowChannelSettings(s.lowChannelId),
            ),
          ),
      ],
    );
  }
}

/// M45 (2026-09-25): červené varování „Kanál hypo alarmu je v systému
/// ztlumený" + odkaz do systémového nastavení kanálu.
///
/// ⛔ Widget NIC nemění — jen ukáže stav a otevře systémovou obrazovku, kde
/// si uživatel zvuk/důležitost zapne sám. Stav se po návratu dorovná přes
/// `didChangeAppLifecycleState` v [_DndBypassTile].
class AlarmChannelMutedWarning extends StatelessWidget {
  const AlarmChannelMutedWarning({
    super.key,
    required this.notificationsDisabled,
    required this.onOpenSettings,
  });

  /// `true` = vypnutá jsou oznámení CELÉ aplikace (ne jen kanál).
  final bool notificationsDisabled;

  final VoidCallback onOpenSettings;

  static const Color _red = SemanticColors.alarmRisk;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Container(
      key: const ValueKey<String>('alarm-channel-muted-warning'),
      margin: const EdgeInsets.fromLTRB(16, 0, 16, 10),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: _red.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: _red),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Icon(Icons.volume_off, size: 16, color: _red),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  notificationsDisabled
                      ? l10n.alarmNotificationsDisabledTitle
                      : l10n.alarmChannelMutedTitle,
                  style: const TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                    color: _red,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            l10n.alarmChannelMutedBody,
            style: const TextStyle(fontSize: 11, color: _red),
          ),
          Align(
            alignment: Alignment.centerRight,
            child: TextButton(
              onPressed: onOpenSettings,
              child: Text(l10n.alarmChannelMutedOpen),
            ),
          ),
        ],
      ),
    );
  }
}
