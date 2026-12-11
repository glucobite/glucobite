import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// C3 — „Aby vás aplikace v noci vzbudila": oprávnění pro alarmy (Android).
/// DESIGN §2 kap. C.
///
/// **PRIORITA severka.** Alarm potřebuje DVĚ věci a do 2026-08 se řešila jen
/// jedna:
///   1. **povolení notifikací** (Android 13+, `POST_NOTIFICATIONS`) — o to si
///      aplikace nikdy neřekla; `requestNotificationPermission()` volala jen
///      ladicí obrazovka. Tester tedy dojel wizard a nepřišel mu žádný alarm.
///   2. **výjimka z optimalizace baterie** — bez ní Android appku uspí.
///
/// Obojí je teď na jednom místě se stavem zeleně/červeně. **Nic to neblokuje**
/// — kdo odmítne, jde dál; ve shrnutí se to objeví jako varování (`summary_step`).
///
/// `id` zůstává `battery` schválně: shrnutí na něj odkazuje tlačítkem
/// „Dodělat" a přejmenování by jen rozbilo odkazy bez užitku.
/// iOS krok skrytý (`showFor`) — tam je běh na pozadí jiná disciplína
/// a aplikace na iOS zatím necílí.
class BatteryStep extends WizardStep {
  const BatteryStep();

  @override
  String get id => 'battery';

  @override
  bool showFor(WizardStepContext ctx) => ctx.isAndroid;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2PermTitle;

  @override
  Widget build(BuildContext context) => const _PermissionsBody();
}

class _PermissionsBody extends StatefulWidget {
  const _PermissionsBody();

  @override
  State<_PermissionsBody> createState() => _PermissionsBodyState();
}

class _PermissionsBodyState extends State<_PermissionsBody> {
  /// `null` = nevíme (plugin nedostupný) → nic netvrdíme, jen nabídneme akci.
  bool? _notifications;
  bool? _batteryExempt;
  bool _workingNotifications = false;
  bool _workingBattery = false;

  @override
  void initState() {
    super.initState();
    unawaited(_refresh());
  }

  /// Čte stav obou oprávnění. Čtení NIKDY nevyvolá systémový dialog — ten
  /// smí vyskočit jen po klepnutí uživatele.
  Future<void> _refresh() async {
    bool? notif;
    bool? battery;
    try {
      notif = await BackgroundCgmService.isNotificationPermissionGranted();
    } catch (e) {
      debugPrint('[wizard] stav notifikací nezjištěn: $e');
    }
    try {
      battery = await BackgroundCgmService.isBatteryOptimizationIgnored();
    } catch (e) {
      debugPrint('[wizard] stav baterie nezjištěn: $e');
    }
    if (!mounted) return;
    setState(() {
      _notifications = notif;
      _batteryExempt = battery;
    });
  }

  Future<void> _requestNotifications() async {
    setState(() => _workingNotifications = true);
    try {
      await BackgroundCgmService.requestNotificationPermission();
    } catch (e) {
      debugPrint('[wizard] žádost o notifikace selhala: $e');
    } finally {
      await _refresh();
      if (mounted) setState(() => _workingNotifications = false);
    }
  }

  Future<void> _requestBattery() async {
    setState(() => _workingBattery = true);
    try {
      await BackgroundCgmService.requestBatteryOptimization();
    } catch (e) {
      debugPrint('[wizard] žádost o výjimku z baterie selhala: $e');
    } finally {
      await _refresh();
      if (mounted) setState(() => _workingBattery = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final allGranted = _notifications == true && _batteryExempt == true;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Icon(
          allGranted ? Icons.notifications_active : Icons.notifications_off,
          size: 48,
          color: allGranted ? scheme.primary : scheme.error,
        ),
        const SizedBox(height: 12),
        Text(
          l10n.wizardV2PermTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2PermHow),
        const SizedBox(height: 12),
        WizardPermissionRow(
          icon: Icons.notifications_outlined,
          label: l10n.wizardV2PermNotifLabel,
          granted: _notifications,
          grantedText: l10n.wizardV2PermNotifGranted,
          missingText: l10n.wizardV2PermNotifMissing,
          unknownText: l10n.wizardV2PermUnknown,
          actionLabel: l10n.wizardV2PermNotifAllow,
          busy: _workingNotifications,
          onPressed: _requestNotifications,
        ),
        const SizedBox(height: 8),
        WizardPermissionRow(
          icon: Icons.battery_saver,
          label: l10n.wizardV2PermBatteryLabel,
          granted: _batteryExempt,
          grantedText: l10n.wizardV2BatteryGranted,
          missingText: l10n.wizardV2BatteryWarn,
          unknownText: l10n.wizardV2PermUnknown,
          actionLabel: l10n.wizardV2BatteryAllow,
          busy: _workingBattery,
          onPressed: _requestBattery,
        ),
        const SizedBox(height: 12),
        WizardLearnMore(
          title: l10n.wizardV2BatteryTipsTitle,
          body: l10n.wizardV2BatteryTips,
        ),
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
