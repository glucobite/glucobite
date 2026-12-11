import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/data/repositories/profile_repository.dart'; // N17
import 'package:mobile/injection.dart'; // N17

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// A0 — Uvítání + volba jazyka + „jak app funguje / co NEDĚLÁ"
/// (DESIGN-wizard-overhaul §2, kap. A).
///
/// **Volba jazyka přibyla 2026-08-26.** Wizard v2 jazyk dosud jen DETEKOVAL ze
/// systémového locale (`WizardCubit.detectLanguage`) — kdo měl telefon v jiném
/// jazyce, neměl jak přepnout a viděl míchanici. Starý wizard volbu měl.
/// Používá se týž setter jako v Nastavení (`WizardCubit.setLanguage` →
/// `AppSettingsNotifier.setLocale`), takže se aplikace přepne okamžitě.
///
/// Krok je povinný (`optional == false`) — je to úvod + bezpečnostní rámec
/// (co app NEDĚLÁ), který musí každý tester vidět. Vyplňovat ale nemusí nic.
class WelcomeStep extends WizardStep {
  const WelcomeStep();

  @override
  String get id => 'welcome';

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2WelcomeTitle;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Icon(
          Icons.favorite_outline,
          size: 56,
          color: Theme.of(context).colorScheme.primary,
        ),
        const SizedBox(height: 16),
        Text(
          l10n.wizardV2WelcomeTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        // ⭐ RUN5-NAL N17 (31. 10. 2026): účet už nastavený ⇒ řekni, že
        // stačí povinné kroky a pak „Dokončit teď" (⛔ celý průvodce znovu).
        const NavratUctuBanner(),
        const SizedBox(height: 20),
        // Volba jazyka co nejdřív — od dalšího klepnutí je celý průvodce
        // v jazyce, kterému uživatel rozumí.
        const _LanguagePicker(),
        const SizedBox(height: 20),
        WizardHowItWorksCard(text: l10n.wizardV2WelcomeHow),
        const SizedBox(height: 12),
        WizardDoDontCard(
          dontItems: [
            l10n.wizardV2WelcomeDont1,
            l10n.wizardV2WelcomeDont2,
          ],
        ),
        const SizedBox(height: 16),
        Text(
          l10n.wizardV2WelcomeIntro,
          style: textTheme.bodyMedium,
          textAlign: TextAlign.center,
        ),
      ],
    );
  }
}

/// ⭐ RUN5-NAL N17 (31. 10. 2026): má účet na serveru už vyplněné nastavení
/// z dřívějšího průvodce? (cílové rozmezí + aspoň jedna z hodnot ICR / ISF /
/// jméno). Rozhoduje jen o TEXTU na uvítání, ⛔ nic nepřeskakuje.
///
/// ⭐ Proč jen text a ne přeskočení průvodce: přepnutí účtu uvádí telefon do
/// stavu „čerstvého telefonu" (AUD-02) — přihlášení k senzoru je smazané
/// a oprávnění pro alarmy (upozornění, baterie, Nerušit) patří telefonu.
/// Povinný blok průvodce (do „Dokončit teď") je právě kontrola, že alarmy
/// na TOMHLE telefonu poběží ⇒ ⛔ přeskočit ho nejde bez rizika. Zbytek
/// (prahy, profil, pero, zásoby, …) je předvyplněný ze serveru a dá se
/// přeskočit tlačítkem „Dokončit teď".
@visibleForTesting
bool jeUcetUzNastaveny(Map<String, dynamic>? profil) {
  if (profil == null) return false;
  final low = profil['target_low'];
  final high = profil['target_high'];
  if (low is! num || high is! num || high <= low) return false;
  bool vyplneno(Object? v) =>
      v is num ? v > 0 : (v is String && v.trim().isNotEmpty);
  return vyplneno(profil['icr']) ||
      vyplneno(profil['isf_manual']) ||
      vyplneno(profil['first_name']);
}

/// ⭐ N17: pruh na uvítání pro účet, který už průvodcem prošel.
class NavratUctuBanner extends StatefulWidget {
  const NavratUctuBanner({super.key});

  /// Načtení profilu (v testech podstrčitelné).
  @visibleForTesting
  static Future<Map<String, dynamic>?> Function()? nactiProfil;

  @override
  State<NavratUctuBanner> createState() => _NavratUctuBannerState();
}

class _NavratUctuBannerState extends State<NavratUctuBanner> {
  bool _ukazat = false;

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  Future<void> _nacti() async {
    Map<String, dynamic>? profil;
    try {
      final nacti = NavratUctuBanner.nactiProfil;
      if (nacti != null) {
        profil = await nacti();
      } else if (getIt.isRegistered<ProfileRepository>()) {
        profil = await getIt<ProfileRepository>()
            .getProfile()
            .timeout(const Duration(seconds: 8));
      }
    } catch (e) {
      debugPrint('[wizard] návrat účtu: profil nenačten: $e');
    }
    if (mounted && jeUcetUzNastaveny(profil)) {
      setState(() => _ukazat = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!_ukazat) return const SizedBox.shrink();
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.only(top: 16),
      child: Container(
        key: const Key('wizard_navrat_uctu'),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: scheme.primaryContainer,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Text(
          AppLocalizations.of(context)!.run5WizardNavratUctu,
          style: TextStyle(color: scheme.onPrimaryContainer),
        ),
      ),
    );
  }
}

/// Přepínač jazyka aplikace (cs / en / sk — přesně to, co appka má v l10n).
///
/// Názvy jazyků jsou schválně v JEJICH VLASTNÍM jazyce („English", ne
/// „Angličtina") — kdo appku otevře v jazyce, kterému nerozumí, musí svou
/// volbu poznat.
class _LanguagePicker extends StatelessWidget {
  const _LanguagePicker();

  static const List<({String code, String label})> _languages = [
    (code: 'cs', label: 'Čeština'),
    (code: 'sk', label: 'Slovenčina'),
    (code: 'en', label: 'English'),
  ];

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) => prev.language != curr.language,
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(l10n.wizardLanguageLabel, style: textTheme.titleSmall),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              segments: [
                for (final lang in _languages)
                  ButtonSegment(value: lang.code, label: Text(lang.label)),
              ],
              selected: {
                // Neznámý kód (např. detekce vrátila něco jiného) → nespadnout
                // na prázdný výběr, ale ukázat češtinu jako výchozí.
                _languages.any((l) => l.code == state.language)
                    ? state.language
                    : 'cs',
              },
              showSelectedIcon: false,
              onSelectionChanged: (sel) => cubit.setLanguage(sel.first),
            ),
            const SizedBox(height: 6),
            Text(l10n.wizardV2LanguageHow, style: textTheme.bodySmall),
          ],
        );
      },
    );
  }
}
