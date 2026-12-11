import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/services/libre_link_up_service.dart'
    show LibreLinkUpService, jeOmezeniLlu;
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart'
    show kConsentVersion;
import 'package:mobile/presentation/pages/cgm/sensor_libre_page.dart'
    show showLluPatientChoiceDialog;
import 'package:mobile/presentation/pages/wizard/v2/wizard_cgm_live_value.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';
import 'package:mobile/presentation/widgets/dexcom_connection_tile.dart';
import 'package:mobile/presentation/widgets/syai_zapnuti_karta.dart';

/// B2 — Připojení CGM (dynamické dle B1). DESIGN-wizard-overhaul §2, kap. B.
///
/// **Připojení se odehrává TADY, uvnitř wizardu.** Do 2026-08-06 vedla Dexcom
/// větev přes `context.push('/sensor-dexcom')`, jenže globální redirect
/// (`app_router.dart`) vrací nedokončený wizard zpátky na `/wizard` — byla to
/// slepá větev a jediná cesta k CGM ve wizardu. Proto se sem vkládá **táž**
/// [DexcomConnectionTile], která je v Nastavení: jedna implementace, jedno
/// místo, kde žije i nápověda (Share + aspoň jeden sledující, Account ID
/// z uam2.dexcom.com). Kdyby se udělala druhá kopie, rozejdou se — přesně jako
/// se to stalo s IOB modelem.
///
/// Libre větev zůstává formulářem nad `WizardCubit.lluLogin` (sdílí
/// `LibreLinkUpService`, žádná duplicitní přihlašovací logika) — ta se z
/// wizardu nikdy neodnavigovala, takže se opravuje jen tiché selhání u
/// prázdných polí.
///
/// Na konci kroku je [WizardCgmLiveValue] — první živá hodnota jako důkaz,
/// že to funguje.
class CgmConnectStep extends WizardStep {
  const CgmConnectStep();

  @override
  String get id => 'cgm_connect';

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2CgmConnectTitle;

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) =>
          prev.sensorType != curr.sensorType ||
          prev.glucoseUnit != curr.glucoseUnit ||
          prev.lluStatus != curr.lluStatus ||
          prev.lluError != curr.lluError,
      builder: (context, state) {
        final l10n = AppLocalizations.of(context)!;
        final textTheme = Theme.of(context).textTheme;
        if (state.sensorType == 'libre2') {
          return _LibreConnect(state: state);
        }
        if (state.sensorType == 'dexcom') {
          return _DexcomConnect(unit: state.glucoseUnit);
        }
        // 🔌 Vlna Syai (S1, 27. 10. 2026): táž karta jako Nastavení → Senzory
        // → Syai (potvrzení + návod + zapnutí), žádná navigace ven.
        if (state.sensorType == SyaiKlice.typSenzoruPruvodce) {
          return const _SyaiConnect();
        }
        // Bez zvoleného senzoru → připojení se řeší později.
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2CgmConnectTitle,
              style: textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            WizardHowItWorksCard(text: l10n.wizardV2CgmConnectSkip),
          ],
        );
      },
    );
  }
}

/// 🔌 Syai větev — **vestavěná** karta ze Nastavení (jedna implementace).
class _SyaiConnect extends StatelessWidget {
  const _SyaiConnect();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2CgmConnectTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2CgmSyaiHow),
        const SizedBox(height: 8),
        const SyaiZapnutiKarta(),
      ],
    );
  }
}

/// Dexcom větev — **vestavěná** dlaždice ze Nastavení, žádná navigace ven.
class _DexcomConnect extends StatelessWidget {
  const _DexcomConnect({required this.unit});

  final String unit;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2CgmConnectTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2CgmDexcomHow),
        const SizedBox(height: 8),
        // Táž dlaždice jako Nastavení → Senzory. Nese i celou nápovědu
        // (Share + sledující, Account ID z uam2.dexcom.com) v dialogu.
        // T1-16 / O8 A: až po souhlasu s propojením (Dexcom Share = třetí
        // strana). ⭐ Živá hodnota níž zůstává mimo zámek.
        const WizardIntegrationConsentGate(child: DexcomConnectionTile()),
        const SizedBox(height: 8),
        WizardCgmLiveValue(unit: unit),
      ],
    );
  }
}

/// LibreLinkUp přihlašovací formulář (drží controllery lokálně, stav v cubitu).
class _LibreConnect extends StatefulWidget {
  const _LibreConnect({required this.state});

  final WizardState state;

  @override
  State<_LibreConnect> createState() => _LibreConnectState();
}

class _LibreConnectState extends State<_LibreConnect> {
  late final TextEditingController _email;
  late final TextEditingController _password;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController(text: widget.state.lluEmail);
    _password = TextEditingController();
  }

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final cubit = context.read<WizardCubit>();
    final status = widget.state.lluStatus;
    final loggingIn = status == LluLoginStatus.loggingIn;
    final loggedIn = status == LluLoginStatus.loggedIn;
    // P1-1: prázdné pole dřív znamenalo, že tlačítko mlčky nic neudělalo.
    // Cubit teď vrací tenhle kód a text se doplní až tady (l10n).
    final errorText = widget.state.lluError == WizardCubit.lluMissingCredentials
        ? l10n.wizardV2CgmConnectMissing
        // VINT-01: strojový kód „účet se změnil" ⇒ věta z l10n.
        : widget.state.lluError == LibreLinkUpService.chybaZmenaUctu
            ? l10n.cgmConnectAccountChanged
            // Web 15. kolo 1.2: 429 / 430 ⇒ srozumitelná věta (dřív „HTTP 429“).
            : jeOmezeniLlu(widget.state.lluError)
                ? l10n.lluOmezeniPrihlaseni
            : (widget.state.lluError.isNotEmpty
                ? widget.state.lluError
                : l10n.wizardV2CgmConnectFailed);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2CgmConnectTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2CgmConnectHow),
        const SizedBox(height: 8),
        WizardDoDontCard(dontItems: [l10n.wizardV2CgmConnectWarn]),
        const SizedBox(height: 16),
        // T1-16 / O8 A: přihlášení k LibreLinkUp (cloud Abbott = třetí
        // strana) až po souhlasu s propojením. ⭐ Živá hodnota (i přímé
        // čtení přes Bluetooth) níž zůstává mimo zámek.
        WizardIntegrationConsentGate(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (loggedIn)
                Card(
                  color: Theme.of(context).colorScheme.primaryContainer,
                  elevation: 0,
                  child: ListTile(
                    leading: Icon(
                      Icons.check_circle,
                      color: Theme.of(context).colorScheme.primary,
                    ),
                    title: Text(l10n.wizardV2CgmConnectDone),
                  ),
                )
              else ...[
                TextField(
                  controller: _email,
                  keyboardType: TextInputType.emailAddress,
                  autofillHints: const [AutofillHints.email],
                  decoration: InputDecoration(
                    labelText: l10n.email,
                    prefixIcon: const Icon(Icons.email_outlined),
                  ),
                  onChanged: cubit.setLluEmail,
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _password,
                  obscureText: true,
                  decoration: InputDecoration(
                    labelText: l10n.password,
                    prefixIcon: const Icon(Icons.lock_outlined),
                  ),
                  onChanged: cubit.setLluPassword,
                ),
                if (status == LluLoginStatus.error) ...[
                  const SizedBox(height: 12),
                  Text(
                    errorText,
                    style: TextStyle(color: Theme.of(context).colorScheme.error),
                  ),
                ],
                const SizedBox(height: 16),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    // ⭐ P1 / INT01 (Q16 B, V2a-Z podle V2a-M4 „Předat"): u účtu
                    // s víc lidmi se zeptá „koho sledovat" (jinak nic neuloží).
                    onPressed: loggingIn
                        ? null
                        : () => cubit.lluLogin(
                              choosePatient: (patients, notFound) async {
                                if (!context.mounted) return null;
                                return showLluPatientChoiceDialog(
                                  context,
                                  patients,
                                  notFound: notFound,
                                );
                              },
                            ),
                    child: loggingIn
                        ? const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : Text(l10n.wizardV2CgmConnectLogin),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 16),
        // Libre umí číst i přímo přes BLE (bez LibreLinkUpu), takže živá
        // hodnota má smysl ukázat vždycky, ne jen po přihlášení.
        WizardCgmLiveValue(unit: widget.state.glucoseUnit),
      ],
    );
  }
}

/// T1-16 / O8 A (29. 9. 2026): souhlas s propojením se službami třetích stran
/// (`third_party_integrations`) **přímo v kroku „Připojení senzoru"**.
///
/// 🗣️ Tester hned po průvodci viděl „Souhlasy se změnily": průvodce uděloval
/// jen `analytics_diagnostics`, server pak u aktivního Dexcomu bez souhlasu
/// (`consent_service._doplnit_obnoveni_sberu`) nastavil `needs_reconsent`.
///
/// Pravidla:
///  * ⭐ **Výslovné zaškrtnutí**, ⛔ nikdy předzaškrtnuté; celé právní znění
///    **ze serveru** (`GET /consents/texts`) je k rozbalení a udělení nese
///    jeho verzi i otisk (`text_hash`) ⇒ audit sedí na to, co člověk viděl.
///  * Bez souhlasu se **v průvodci** senzor nepřipojí ([child] se neukáže),
///    ⭐ ale průvodce jde dokončit a appka funguje dál („Další" je vždy aktivní).
///  * ⛔ Nic tu nesahá na alarmovou cestu: zámek skrývá jen připojovací
///    ovládání v průvodci. Připojení v Nastavení, sběr na pozadí a alarmy
///    se nemění.
///  * Odvolání ⛔ tady ne — jde jen přes Nastavení → Souhlasy (s varováním
///    `odvolejSPotvrzenim`).
///  * Starší DI bez [ConsentsRepository] ⇒ [child] rovnou (jako dřív).
class WizardIntegrationConsentGate extends StatefulWidget {
  const WizardIntegrationConsentGate({
    super.key,
    required this.child,
    this.repository,
  });

  /// Účel souhlasu (klíč v `consent_texts.json` / `CONSENT_PURPOSES`).
  static const String purpose = 'third_party_integrations';

  final Widget child;

  /// Injektovatelné kvůli testům; jinak z DI.
  final ConsentsRepository? repository;

  @override
  State<WizardIntegrationConsentGate> createState() =>
      _WizardIntegrationConsentGateState();
}

enum _StavSouhlasu { nacitam, chyba, neudeleno, udeleno }

class _WizardIntegrationConsentGateState
    extends State<WizardIntegrationConsentGate> {
  ConsentsRepository? _repo;
  _StavSouhlasu _stav = _StavSouhlasu.nacitam;
  ConsentTextEntry? _text;
  String? _verze;
  String _textLocale = 'cs';
  String _locale = 'cs';
  bool _nacteno = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _repo = widget.repository ??
        (getIt.isRegistered<ConsentsRepository>()
            ? getIt<ConsentsRepository>()
            : null);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_nacteno) return;
    _nacteno = true;
    _locale = Localizations.maybeLocaleOf(context)?.languageCode ?? 'cs';
    if (_repo != null) unawaited(_nacist());
  }

  Future<void> _nacist() async {
    // ⛔ Tady žádný synchronní setState — volá se i z didChangeDependencies.
    final repo = _repo!;
    try {
      final udeleno = await repo.getGrantedMap();
      if (udeleno[WizardIntegrationConsentGate.purpose] == true) {
        if (mounted) setState(() => _stav = _StavSouhlasu.udeleno);
        return;
      }
      final texty = await repo.getTexts(locale: _locale);
      final text = texty.byPurpose[WizardIntegrationConsentGate.purpose];
      if (!mounted) return;
      if (text == null || text.body.trim().isEmpty) {
        // ⛔ Bez textu se o souhlas nežádá — nebylo by co odsouhlasit.
        setState(() => _stav = _StavSouhlasu.chyba);
        return;
      }
      setState(() {
        _text = text;
        _verze = texty
            .verzeUcelu(WizardIntegrationConsentGate.purpose)
            ?.toString();
        _textLocale = texty.locale;
        _stav = _StavSouhlasu.neudeleno;
      });
    } catch (e) {
      debugPrint('[wizard] souhlas s propojením nejde načíst: $e');
      if (mounted) setState(() => _stav = _StavSouhlasu.chyba);
    }
  }

  Future<void> _udelit() async {
    final repo = _repo;
    final text = _text;
    if (_busy || repo == null || text == null) return;
    final l10n = AppLocalizations.of(context)!;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    try {
      await repo.grant(
        WizardIntegrationConsentGate.purpose,
        version: _verze ?? kConsentVersion,
        locale: _textLocale,
        textHash: text.textHash,
      );
      if (!mounted) return;
      setState(() => _stav = _StavSouhlasu.udeleno);
    } catch (e) {
      debugPrint('[wizard] udělení souhlasu s propojením selhalo: $e');
      messenger.showSnackBar(
        SnackBar(
          content: Text(
            describeApiError(e, fallback: l10n.t1aCgmConsentSaveFailed),
          ),
        ),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_repo == null) return widget.child;
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    switch (_stav) {
      case _StavSouhlasu.udeleno:
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(
                  Icons.check_circle_outline,
                  size: 18,
                  color: theme.colorScheme.primary,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.t1aCgmConsentGranted,
                    style: theme.textTheme.bodySmall,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            widget.child,
          ],
        );
      case _StavSouhlasu.nacitam:
        return const Padding(
          padding: EdgeInsets.all(16),
          child: Center(
            child: SizedBox(
              width: 24,
              height: 24,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          ),
        );
      case _StavSouhlasu.chyba:
        return Card(
          key: const Key('t1a_cgm_souhlas_chyba'),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  l10n.t1aCgmConsentTitle,
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 8),
                Text(l10n.t1aCgmConsentLoadFailed),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: () {
                    setState(() => _stav = _StavSouhlasu.nacitam);
                    unawaited(_nacist());
                  },
                  child: Text(l10n.t1aCgmConsentRetry),
                ),
              ],
            ),
          ),
        );
      case _StavSouhlasu.neudeleno:
        final text = _text!;
        return Card(
          key: const Key('t1a_cgm_souhlas'),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Icon(Icons.link, color: theme.colorScheme.primary),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        l10n.t1aCgmConsentTitle,
                        style: theme.textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Text(l10n.t1aCgmConsentWhy, style: theme.textTheme.bodyMedium),
                const SizedBox(height: 8),
                Text(
                  l10n.t1aCgmConsentWithout,
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.hintColor),
                ),
                // PRÁVNÍ TEXT ZE SERVERU — nikdy ne kopie zamrzlá v appce.
                ExpansionTile(
                  tilePadding: EdgeInsets.zero,
                  title: Text(l10n.t1aCgmConsentShowText),
                  children: [
                    Align(
                      alignment: Alignment.centerLeft,
                      child: Text(
                        text.title,
                        style: theme.textTheme.titleSmall
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(text.body, style: theme.textTheme.bodySmall),
                    const SizedBox(height: 8),
                  ],
                ),
                // ⭐ Výslovné zaškrtnutí, ⛔ nikdy předzaškrtnuté.
                CheckboxListTile(
                  key: const Key('t1a_cgm_souhlas_zaskrtnout'),
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: false,
                  onChanged: _busy ? null : (_) => unawaited(_udelit()),
                  title: Text(l10n.t1aCgmConsentCheckbox),
                  secondary: _busy
                      ? const SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : null,
                ),
              ],
            ),
          ),
        );
    }
  }
}
