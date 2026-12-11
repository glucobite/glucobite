import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// C4 — „Aby vás vzbudilo i přes Nerušit": přístup k politice Nerušit (Android).
///
/// ## Proč to má vlastní krok a proč PRÁVĚ TADY
///
/// Do 2026-09-01 wizard o režimu Nerušit **mlčel**. Tester si na noc zapnul
/// „Nerušit" (nebo mu ho zapnul režim spánku) a Android hypo alarm umlčel —
/// aplikace přitom vypadala nastavená a zdravá. Naklikat se to dalo jedině
/// v Nastavení, což cizí člověk neudělá.
///
/// Krok je zařazený **hned za [BatteryStep] a před cílovým rozmezím**, tedy
/// pořád v povinném bloku. Tři důvody:
///   1. Je to **druhá půlka téhož slibu** („aplikace vás v noci vzbudí").
///      Uživatel je v tu chvíli v režimu udělování oprávnění a chápe kontext;
///      o pět kroků dál už řeší ICR a tohle mu přijde jako otravný detail.
///   2. **Musí to být před prvním nepovinným krokem.** Od něj dál se ukazuje
///      „Dokončit teď" ([WizardStep.optional]) — kdyby Nerušit leželo za tou
///      hranicí, tester by průvodce legálně ukončil, aniž by tuhle obrazovku
///      kdy uviděl.
///   3. Do kroku baterie se to **nesloučilo schválně**: tohle jediné oprávnění
///      se uděluje **odchodem z aplikace do systémového nastavení**. Smíchané
///      se dvěma in-app dialogy by se ztratilo, a hlavně by nebylo kam poslat
///      tlačítko „Dodělat" ze shrnutí.
///
/// ## ⛔ Pořadí, které se nesmí obrátit: OPRÁVNĚNÍ → TEPRVE POTOM KANÁL
///
/// Notifikační kanál má na Androidu **neměnné vlastnosti**. Kanál, který jednou
/// vznikne s `bypassDnd=false`, ho už nikdy nezíská — nepomůže smazání ani nové
/// APK, jen nové ID. Proto:
///   * tenhle krok **nikdy nevolá `ensureBypassChannel()` přímo**; jediné, co
///     dělá, je [AlarmDndService.refresh] a [AlarmDndService.openPolicySettings],
///   * `refresh()` sáhne na zakládání jen tehdy, když je oprávnění
///     **prokazatelně udělené** (kontrola je v Dartu i nativně, viz
///     `alarm_dnd_service.dart` a `AlarmDndChannel.kt`),
///   * na testerově telefonu je to **jednorázová šance** — proto radši krok,
///     který ho pustí dál bez oprávnění, než krok, který cokoli založí dřív.
///
/// ## Krok nesmí být slepá ulička
///
/// Nic neblokuje: „Další" je aktivní vždy. Kdo nepovolí, jde dál — ale
/// aplikace to **říká nahlas** (červený řádek se konkrétní větou o nočním
/// buzení, ⛔ ne tichá zelená) a stav se zopakuje ve shrnutí s tlačítkem
/// „Dodělat", které sem umí vrátit.
///
/// ## Návrat ze systémového nastavení
///
/// Oprávnění se uděluje **mimo aplikaci**, takže se stav nedá zjistit jinak než
/// po návratu. `WidgetsBindingObserver` → `resumed` → [_load] → `refresh()`,
/// který teprve teď (s uděleným oprávněním) kanál založí a **přečte zpátky**,
/// jestli opravdu přebíjí Nerušit. ⛔ Nikdy se nepředpokládá, že to uživatel
/// v nastavení udělal. Kdo se nevrátí, nechá za sebou stav „nepovoleno" —
/// tedy pravdu.
class DndStep extends WizardStep {
  const DndStep({this.platform});

  /// Podstrčitelná nativní strana (widget testy). `null` = produkční cesta.
  final AlarmDndPlatform? platform;

  @override
  String get id => 'dnd';

  /// Android-only: `ACCESS_NOTIFICATION_POLICY` je androidí pojem.
  @override
  bool showFor(WizardStepContext ctx) => ctx.isAndroid;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2DndTitle;

  @override
  Widget build(BuildContext context) => _DndBody(platform: platform);
}

class _DndBody extends StatefulWidget {
  const _DndBody({this.platform});

  final AlarmDndPlatform? platform;

  @override
  State<_DndBody> createState() => _DndBodyState();
}

class _DndBodyState extends State<_DndBody> with WidgetsBindingObserver {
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
    // Oprávnění se uděluje v SYSTÉMOVÉM nastavení, takže se změna projeví až
    // po návratu. Bez tohohle by tu svítilo „nepovoleno" i poté, co ho
    // uživatel právě udělil — a naopak by tu mohla zůstat zelená, kdyby ho
    // v nastavení odebral.
    if (state == AppLifecycleState.resumed) unawaited(_load());
  }

  /// Zjisti SKUTEČNÝ stav. ⛔ Nic se nepředpokládá — `refresh()` se nativní
  /// strany zeptá a výsledek si přečte zpátky (a zároveň dorovná most do
  /// provozního tepu pro dohled).
  Future<void> _load() async {
    AlarmDndStatus? s;
    try {
      s = await AlarmDndService.refresh(platform: widget.platform);
    } catch (e) {
      // `refresh()` sám nehází, tohle je jen poslední pojistka: krok
      // s oprávněními nesmí shodit průvodce.
      debugPrint('[wizard] stav Nerušit nezjištěn: $e');
    }
    if (mounted && s != null) setState(() => _status = s);
  }

  /// Pošli uživatele do systémového nastavení.
  ///
  /// Když obrazovka na zařízení neexistuje (dokumentace to výslovně připouští),
  /// nesmí se jen tiše nic nestat — to by byla slepá ulička. Řekne se to a
  /// napíše se, kde ji najít ručně.
  Future<void> _openSettings() async {
    setState(() => _busy = true);
    var opened = false;
    try {
      opened = await AlarmDndService.openPolicySettings(
        platform: widget.platform,
      );
    } catch (e) {
      debugPrint('[wizard] otevření nastavení Nerušit selhalo: $e');
    }
    if (!mounted) return;
    if (!opened) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(
            content: Text(AppLocalizations.of(context)!.wizardV2DndNoScreen),
            duration: const Duration(seconds: 8),
          ),
        );
    }
    // Stav se dorovná i sám po návratu (didChangeAppLifecycleState) — tohle je
    // jen pro případ, že se obrazovka vůbec neotevřela.
    await _load();
    if (mounted) setState(() => _busy = false);
  }

  /// Uživatel má přebíjení vypnuté (vědomě, z Nastavení) a teď ho tady zapíná.
  /// ⛔ Nikde jinde se za něj tenhle přepínač nepřepíná — jen na jeho klepnutí.
  Future<void> _enable() async {
    setState(() => _busy = true);
    AlarmDndStatus? s;
    try {
      s = await AlarmDndService.setEnabled(true, platform: widget.platform);
    } catch (e) {
      debugPrint('[wizard] zapnutí přebíjení Nerušit selhalo: $e');
    }
    if (!mounted) return;
    setState(() {
      if (s != null) _status = s;
      _busy = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;

    final s = _status;
    // ⛔ Uživatel si přebíjení vypnul → to není „nepovoleno", to je jiný
    // problém a jiné tlačítko. Zaměnit ta dvě by znamenalo posílat ho do
    // systémového nastavení kvůli něčemu, co je vypnuté v aplikaci.
    final switchedOff = s != null && !s.wanted;
    // funguje / nefunguje / nevíme — jedna hodnota, žádný čtvrtý stav.
    final bool? works = switchedOff ? false : s?.activeOrUnknown;
    final ok = works == true;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Icon(
          ok ? Icons.notifications_active : Icons.bedtime_off_outlined,
          size: 48,
          color: ok ? scheme.primary : scheme.error,
        ),
        const SizedBox(height: 12),
        Text(
          l10n.wizardV2DndTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2DndHow),
        const SizedBox(height: 12),
        WizardPermissionRow(
          icon: Icons.bedtime_outlined,
          label: l10n.wizardV2DndLabel,
          granted: works,
          grantedText: l10n.wizardV2DndGranted,
          missingText:
              switchedOff ? l10n.wizardV2DndOff : l10n.wizardV2DndMissing,
          unknownText: l10n.wizardV2PermUnknown,
          actionLabel:
              switchedOff ? l10n.wizardV2DndEnable : l10n.wizardV2DndAllow,
          busy: _busy,
          onPressed: switchedOff ? _enable : _openSettings,
        ),
        const SizedBox(height: 12),
        WizardLearnMore(
          title: l10n.wizardV2DndStepsTitle,
          body: l10n.wizardV2DndSteps,
        ),
        // ⛔ Rozsah je součástí slibu: budí VÝHRADNĚ nízká glykémie. Kdyby přes
        // Nerušit chodily i připomínky, uživatel si vypne všechno.
        Text(l10n.wizardV2DndOnlyLow, style: textTheme.bodySmall),
        if (!ok) ...[
          const SizedBox(height: 8),
          Text(
            l10n.wizardV2DndTimingWarn,
            style: textTheme.bodySmall?.copyWith(color: scheme.error),
          ),
        ],
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2PermOptional,
          style: textTheme.bodySmall,
          textAlign: TextAlign.center,
        ),
      ],
    );
  }
}
