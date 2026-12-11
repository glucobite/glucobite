import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart'
    show kConsentVersion;
import 'package:mobile/presentation/pages/wizard/v2/steps/pen_step.dart'
    show kPenTypeEchoPlus;
import 'package:mobile/presentation/pages/wizard/v2/shrnuti_dalsi_udaje.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_setup_status.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// Pero ve shrnutí průvodce.
///
/// 🩺 T2-A (PŘEDAT balíku P č. 2): Echo Plus se dřív ve shrnutí ukázal jako
/// „ručně". Názvy per = vlastní jména (nepřekládají se).
String wizardV2SummaryPenLabel(AppLocalizations l10n, String penType) =>
    switch (penType) {
      'novopen6' => 'NovoPen 6',
      kPenTypeEchoPlus => 'NovoPen Echo Plus',
      _ => l10n.wizardV2SummaryManual,
    };

/// D5 — Shrnutí (poslední krok wizardu). DESIGN-wizard-overhaul §2, kap. D.
///
/// Dvě části:
///   1. **Checklist ✅/⚠️** — co OPRAVDU funguje (viz [WizardSetupStatus]).
///      Do 2026-08 shrnutí lhalo: hlásilo „Senzor: Dexcom" jen podle volby ze
///      druhého kroku, i když se uživatel nikdy nepřipojil. Tohle je poslední
///      pojistka celého návrhu — když jde všechno přeskočit, musí být na konci
///      vidět, co nefunguje, a musí se to dát jedním klepnutím dodělat.
///   2. **Read-only recap** ostatních voleb z `WizardCubit`.
///
/// Tlačítko „Hotovo" je ve spodní liště (`isLast` → `completeWizard`) → tvrdá
/// brána pustí do appky teprve odsud. Checklist NIC neblokuje: dokončit jde i
/// s varováními, jen o nich uživatel ví. Vše je editovatelné v Nastavení.
class SummaryStep extends WizardStep {
  const SummaryStep({this.statusLoader, this.dalsiLoader});

  /// Podstrčitelné zjišťování stavu (widget testy). `null` = produkční cesta.
  final WizardSetupStatusLoader? statusLoader;

  /// ⭐ N16: podstrčitelné čtení dalších kroků (ISF, hypo, zásoby, termín,
  /// hodinky). `null` = produkční cesta.
  final DalsiUdajeLoader? dalsiLoader;

  @override
  String get id => 'summary';

  /// Nepovinný v tom smyslu, že si nic nevyžádá — je to jen kontrolní přehled.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2SummaryTitle;

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final l10n = AppLocalizations.of(context)!;
        final textTheme = Theme.of(context).textTheme;
        final decimals = state.glucoseUnit == 'mg/dL' ? 0 : 1;
        final pen = wizardV2SummaryPenLabel(l10n, state.penType);
        final target =
            // 🔢 N10 (31. 10. 2026): desetinná čárka podle jazyka (jen
            // zobrazení, hodnoty beze změny).
            '${mmolUi(context, state.glucoseTargetLow, mista: decimals)}–'
            '${mmolUi(context, state.glucoseTargetHigh, mista: decimals)} '
            '${state.glucoseUnit}';
        // Prahy trendu jsou v `WizardState` KANONICKY mmol/L (viz
        // `thresholds_step.dart`) — do shrnutí je proto převedeme do jednotky,
        // kterou uživatel zvolil. Dřív tu bylo natvrdo „mmol/L" a mg/dL
        // uživateli tady shrnutí ukázalo číslo v cizí jednotce.
        String trend(double mmol) => state.glucoseUnit == 'mg/dL'
            ? UserSettingsService.mmolToMgdl(mmol).toStringAsFixed(0)
            : mmolUi(context, mmol);
        final thresholds = '↑ ${trend(state.alertRisingThreshold)} · '
            '↓ ${trend(state.alertFallingThreshold)} ${state.glucoseUnit}';

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2SummaryTitle,
              style: textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            WizardHowItWorksCard(text: l10n.wizardV2SummaryHow),
            const SizedBox(height: 12),
            Text(l10n.wizardV2SummaryChecklist, style: textTheme.titleSmall),
            const SizedBox(height: 4),
            _SummaryChecklist(
              sensorType: state.sensorType,
              loader: statusLoader ?? loadWizardSetupStatus,
            ),
            const SizedBox(height: 12),
            Text(l10n.wizardV2SummarySettings, style: textTheme.titleSmall),
            _row(
              context,
              Icons.track_changes,
              l10n.wizardV2SummaryTarget,
              target,
            ),
            _row(
              context,
              Icons.trending_up,
              l10n.wizardV2SummaryThresholds,
              thresholds,
            ),
            _row(context, Icons.edit_note, l10n.wizardV2SummaryPen, pen),
            // ⭐ RUN5-NAL N16 (31. 10. 2026): ISF, léčba hypo, zásoby,
            // termín kontroly a hodinky — dřív ve Shrnutí chyběly.
            _DalsiUdajeRadky(
              loader: dalsiLoader ?? nactiDalsiUdajeShrnuti,
              mgdl: state.glucoseUnit == 'mg/dL',
            ),
            const SizedBox(height: 8),
            const _DiagnosticsOptInCard(),
          ],
        );
      },
    );
  }

  Widget _row(
    BuildContext context,
    IconData icon,
    String label,
    String value,
  ) {
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(icon),
      title: Text(label),
      subtitle: Text(value),
    );
  }
}

/// ⭐ N16: řádky dalších kroků průvodce (jen čtení, fail-safe, DK11).
class _DalsiUdajeRadky extends StatefulWidget {
  const _DalsiUdajeRadky({required this.loader, required this.mgdl});

  final DalsiUdajeLoader loader;
  final bool mgdl;

  @override
  State<_DalsiUdajeRadky> createState() => _DalsiUdajeRadkyState();
}

class _DalsiUdajeRadkyState extends State<_DalsiUdajeRadky> {
  DalsiUdajeShrnuti? _udaje;

  @override
  void initState() {
    super.initState();
    unawaited(_nacti());
  }

  Future<void> _nacti() async {
    DalsiUdajeShrnuti? u;
    try {
      u = await widget.loader();
    } catch (e) {
      debugPrint('[wizard] shrnutí: další údaje se nenačetly: $e');
    }
    if (mounted && u != null) setState(() => _udaje = u);
  }

  String _text<T>(
    AppLocalizations l10n,
    UdajShrnuti<T> u,
    String Function(T v) hodnota,
  ) {
    if (!u.znamo) return l10n.run5ShrnutiNezjisteno;
    final v = u.hodnota;
    return v == null ? l10n.run5ShrnutiNevyplneno : hodnota(v);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final u = _udaje;
    if (u == null) return const SizedBox.shrink();
    Widget radek(Key key, IconData ikona, String popis, String hodnota) =>
        ListTile(
          key: key,
          contentPadding: EdgeInsets.zero,
          leading: Icon(ikona),
          title: Text(popis),
          subtitle: Text(hodnota),
        );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        radek(
          const Key('shrnuti_isf'),
          Icons.tune,
          l10n.run5ShrnutiIsf,
          _text<double>(
            l10n,
            u.isfMmol,
            (v) => widget.mgdl
                ? '${UserSettingsService.mmolToMgdl(v).toStringAsFixed(0)} '
                    'mg/dL / 1 U'
                : '${mmolUi(context, v)} mmol/L / 1 U',
          ),
        ),
        radek(
          const Key('shrnuti_hypo'),
          Icons.healing_outlined,
          l10n.run5ShrnutiLecbaHypo,
          _text<List<String>>(l10n, u.polozkyHypo, (v) => v.join(', ')),
        ),
        radek(
          const Key('shrnuti_zasoby'),
          Icons.inventory_2_outlined,
          l10n.run5ShrnutiZasoby,
          _text<int>(
            l10n,
            u.pocetZasob,
            (v) => l10n.run5ShrnutiZasobyPocet(v),
          ),
        ),
        radek(
          const Key('shrnuti_termin'),
          Icons.event_outlined,
          l10n.run5ShrnutiTermin,
          _text<DateTime>(
            l10n,
            u.terminKontroly,
            (v) {
              final m = v.toLocal();
              return '${m.day}. ${m.month}. ${m.year}';
            },
          ),
        ),
        radek(
          const Key('shrnuti_hodinky'),
          Icons.watch_outlined,
          l10n.run5ShrnutiHodinky,
          _text<List<String>>(l10n, u.nositelne, (v) => v.join(', ')),
        ),
      ],
    );
  }
}

/// Checklist „co funguje / co chybí" + tlačítka „Dodělat".
class _SummaryChecklist extends StatefulWidget {
  const _SummaryChecklist({required this.sensorType, required this.loader});

  final String sensorType;
  final WizardSetupStatusLoader loader;

  @override
  State<_SummaryChecklist> createState() => _SummaryChecklistState();
}

class _SummaryChecklistState extends State<_SummaryChecklist> {
  WizardSetupStatus? _status;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void didUpdateWidget(_SummaryChecklist oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.sensorType != widget.sensorType) unawaited(_load());
  }

  Future<void> _load() async {
    WizardSetupStatus? s;
    try {
      s = await widget.loader(widget.sensorType);
    } catch (e) {
      debugPrint('[wizard] checklist se nenačetl: $e');
    }
    if (mounted && s != null) setState(() => _status = s);
  }

  /// Skok na konkrétní krok. Mimo wizard (widget test kroku) prostě nic.
  Future<void> _goTo(String stepId) async {
    final controller = WizardScope.maybeOf(context);
    if (controller == null) return;
    await controller.goToId(stepId);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final status = _status;
    if (status == null) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 12),
        child: LinearProgressIndicator(),
      );
    }

    final sensorName = status.sensorType == 'libre2'
        ? 'FreeStyle Libre' // Z2 web 24. 11. 2026: stejně jako volba v kroku senzoru
        : status.sensorType == 'dexcom'
            ? 'Dexcom'
            // 🔌 Vlna Syai (S1, 27. 10. 2026, DK11): ⛔ spadnout do „Manuální".
            : status.sensorType == 'syai'
                ? 'Syai'
                : l10n.wizardV2SummaryManual;

    final rows = <Widget>[
      if (!status.cgmChosen)
        _ChecklistRow(
          ok: null,
          text: l10n.wizardV2SummaryCgmNone,
          fixLabel: l10n.wizardV2SummaryFix,
          onFix: () => _goTo('cgm_source'),
        )
      else
        _ChecklistRow(
          ok: status.cgmConnected,
          text: status.cgmConnected == true
              ? l10n.wizardV2SummaryCgmOk(sensorName)
              : status.cgmConnected == false
                  ? l10n.wizardV2SummaryCgmChosenOnly(sensorName)
                  : l10n.wizardV2SummaryUnknown,
          fixLabel: l10n.wizardV2SummaryFix,
          onFix: status.cgmConnected == true ? null : () => _goTo('cgm_connect'),
        ),
      _ChecklistRow(
        ok: status.notificationsGranted,
        text: status.notificationsGranted == true
            ? l10n.wizardV2SummaryNotifOk
            : status.notificationsGranted == false
                ? l10n.wizardV2SummaryNotifMissing
                : l10n.wizardV2SummaryUnknown,
        fixLabel: l10n.wizardV2SummaryFix,
        onFix: status.notificationsGranted == true
            ? null
            : () => _goTo('battery'),
      ),
      _ChecklistRow(
        ok: status.batteryExempt,
        text: status.batteryExempt == true
            ? l10n.wizardV2SummaryBatteryOk
            : status.batteryExempt == false
                ? l10n.wizardV2SummaryBatteryMissing
                : l10n.wizardV2SummaryUnknown,
        fixLabel: l10n.wizardV2SummaryFix,
        onFix: status.batteryExempt == true ? null : () => _goTo('battery'),
      ),
      // ⭐ 2026-09-01: režim „Nerušit". Bez výjimky telefon noční hypo alarm
      // umlčí — a do téhle změny o tom shrnutí mlčelo, takže tester odcházel
      // s dojmem, že je hotovo. Tři stavy jako všude jinde: funguje /
      // nefunguje / nevíme (⛔ „nevíme" nestraší a nenabízí nápravu jako fakt).
      _ChecklistRow(
        ok: status.dndBypassActive,
        text: status.dndBypassActive == true
            ? l10n.wizardV2SummaryDndOk
            : status.dndBypassActive == false
                ? l10n.wizardV2SummaryDndMissing
                : l10n.wizardV2SummaryUnknown,
        fixLabel: l10n.wizardV2SummaryFix,
        onFix: status.dndBypassActive == true ? null : () => _goTo('dnd'),
      ),
      // ⭐ 2026-09-01: ICR. Bez něj kalkulačka nespočítá dávku na jídlo — a to
      // se člověk do téhle změny dozvěděl až u prvního jídla. Shrnutí je
      // poslední místo, kde to jde říct dřív, než na tom bude záležet.
      // ⛔ Nic to nepočítá a nic nedosazuje; jen se ptá „je / není / nevím".
      _ChecklistRow(
        ok: status.icrSet,
        text: status.icrSet == true
            ? l10n.wizardV2SummaryIcrOk
            : status.icrSet == false
                ? l10n.wizardV2SummaryIcrMissing
                : l10n.wizardV2SummaryUnknown,
        fixLabel: l10n.wizardV2SummaryFix,
        onFix: status.icrSet == true ? null : () => _goTo('profile'),
      ),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ...rows,
        if (status.hasWarnings) ...[
          const SizedBox(height: 4),
          Text(
            l10n.wizardV2SummaryWarnHint,
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
      ],
    );
  }
}

/// Jeden řádek checklistu. `ok == null` = nevíme → neutrální, nestraší.
class _ChecklistRow extends StatelessWidget {
  const _ChecklistRow({
    required this.ok,
    required this.text,
    required this.fixLabel,
    required this.onFix,
  });

  final bool? ok;
  final String text;
  final String fixLabel;
  final VoidCallback? onFix;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (icon, color) = switch (ok) {
      true => (Icons.check_circle, scheme.primary),
      false => (Icons.warning_amber_rounded, scheme.error),
      _ => (Icons.help_outline, scheme.onSurfaceVariant),
    };
    return ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Icon(icon, color: color),
      title: Text(text, style: Theme.of(context).textTheme.bodyMedium),
      trailing: onFix == null
          ? null
          : TextButton(onPressed: onFix, child: Text(fixLabel)),
    );
  }
}

/// Nabídka souhlasu `analytics_diagnostics` na konci wizardu (2026-08).
///
/// PROČ TADY a ne jako vlastní krok: je to JEDINÝ nepovinný souhlas, který nic
/// v appce neodemyká — vlastní krok by z něj udělal překážku, kterou lidi
/// odklikají, aby se dostali dál. Na shrnutí je vidět, nikoho nezdržuje a dá
/// se ignorovat.
///
/// PRAVIDLA (nesahat bez rozmyslu):
///   • **NIKDY předzaškrtnuté.** Výchozí stav je vypnuto; `true` se ukáže jen
///     tehdy, když souhlas UŽ dřív udělil sám uživatel (načteno ze serveru).
///   • **Nesmí blokovat dokončení wizardu.** Selhání sítě = přepínač se vrátí
///     zpět a jede se dál; souhlas jde kdykoli zapnout v Nastavení.
///   • Zápis jde přes `ConsentsRepository`, protože ten navíc zrcadlí stav do
///     cache pro `ErrorTelemetry` (background isolát) a při odvolání maže i
///     serverovou stranu. Přímé volání API klienta by tohle obešlo.
/// ⚖️ UX02 (V3-F → V3-Z, 26. 9. 2026): verze, kterou průvodce u [purpose]
/// potvrzuje.
///
/// ⭐ Stejné pořadí jako obrazovka souhlasů (`ConsentsPage._verzeProGrant`):
/// verze **účelu** ze serveru → globální verze serveru (starší backend bez
/// per-účel verze) → [kConsentVersion] (texty nejdou načíst vůbec ⇒ ⛔ přesně
/// jako dosud). ⛔ Nikdy nehází — průvodce se kvůli verzi nesmí zaseknout.
///
/// 🔴 Proč: do 26. 9. 2026 posílal průvodce `kConsentVersion` natvrdo. Až se
/// změní znění jednoho účelu (účel 6, globál 5), server by udělení odmítl
/// (409 `stale_or_unknown_version`) a přepínač by v průvodci jen cvakl zpět.
///
/// ⚠️ `text_hash` se ⛔ neposílá: průvodce ukazuje vlastní krátký popisek,
/// ⛔ ne právní text ze serveru (stejně jako obrazovka souhlasů).
Future<String> verzeSouhlasuVPruvodci(
  ConsentsRepository repo,
  String purpose, {
  required String locale,
}) async {
  int? verze;
  try {
    verze = (await repo.getTexts(locale: locale)).verzeUcelu(purpose);
  } catch (e) {
    debugPrint('[wizard] texty pro verzi účelu nejdou načíst: $e');
  }
  return verze?.toString() ?? kConsentVersion;
}

class _DiagnosticsOptInCard extends StatefulWidget {
  const _DiagnosticsOptInCard();

  @override
  State<_DiagnosticsOptInCard> createState() => _DiagnosticsOptInCardState();
}

class _DiagnosticsOptInCardState extends State<_DiagnosticsOptInCard> {
  static const String _purpose = 'analytics_diagnostics';

  bool _granted = false; // opt-in: výchozí = vypnuto
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _loadCurrentState();
  }

  /// Best-effort načtení stávajícího stavu (re-run wizardu na dalším telefonu).
  /// Selhání = zůstane vypnuto, což je bezpečná strana.
  Future<void> _loadCurrentState() async {
    if (!getIt.isRegistered<ConsentsRepository>()) return;
    try {
      final map = await getIt<ConsentsRepository>().getGrantedMap();
      if (!mounted) return;
      setState(() => _granted = map[_purpose] == true);
    } catch (e) {
      debugPrint('[wizard] diag consent load failed (non-critical): $e');
    }
  }

  Future<void> _toggle(bool value) async {
    if (_busy || !getIt.isRegistered<ConsentsRepository>()) return;
    final previous = _granted;
    // ⭐ Jazyk se čte PŘED prvním `await` (kontext po něm už nemusí platit).
    final locale = Localizations.maybeLocaleOf(context)?.languageCode ?? 'cs';
    setState(() {
      _granted = value;
      _busy = true;
    });
    final repo = getIt<ConsentsRepository>();
    try {
      if (value) {
        await repo.grant(
          _purpose,
          // ⚖️ UX02: verze účelu ze serveru (⛔ ne konstanta natvrdo).
          version: await verzeSouhlasuVPruvodci(repo, _purpose, locale: locale),
          locale: locale,
        );
      } else {
        await repo.revoke(_purpose);
      }
    } catch (e) {
      debugPrint('[wizard] diag consent toggle failed: $e');
      if (mounted) {
        setState(() => _granted = previous);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Nastavení se nepodařilo uložit. Zkuste to později '
              'v Nastavení → Souhlasy a soukromí dat.',
            ),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!getIt.isRegistered<ConsentsRepository>()) {
      return const SizedBox.shrink();
    }
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 8, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              secondary: const Icon(Icons.construction),
              title: const Text('Pomoct s laděním aplikace'),
              subtitle: const Text(
                'Když se něco pokazí, pošle se sama technická informace '
                'o chybě (druh chyby, obrazovka, verze aplikace a telefonu). '
                'Žádné glykémie, jídla, dávky ani poznámky.',
              ),
              isThreeLine: true,
              value: _granted,
              onChanged: _busy ? null : _toggle,
            ),
            Text(
              'Dobrovolné. Kdykoli změníte v Nastavení → Souhlasy a soukromí dat.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.hintColor,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
