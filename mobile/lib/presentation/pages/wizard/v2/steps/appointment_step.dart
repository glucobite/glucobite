import 'package:flutter/material.dart';

import 'package:mobile/core/services/appointment_reminder_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// D3 — Termín příští kontroly u lékaře. DESIGN-wizard-overhaul §2, kap. D.
///
/// Zrcadlí uložení z `profile_page`: `updateProfile('next_appointment_at')`
/// (server, fire-and-forget) + `setNextAppointmentAt` (lokální mirror) +
/// `AppointmentReminderService().checkAndReschedule()` (připomínky −14 a −2 dny).
/// Samostatný `StatefulWidget`, **nesahá na `WizardCubit`**. Nepovinné.
class AppointmentStep extends WizardStep {
  const AppointmentStep();

  @override
  String get id => 'appointment';

  /// Nepovinný — termín u lékaře s během aplikace nesouvisí.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2ApptTitle;

  @override
  Widget build(BuildContext context) => const _AppointmentStepBody();
}

class _AppointmentStepBody extends StatefulWidget {
  const _AppointmentStepBody();

  @override
  State<_AppointmentStepBody> createState() => _AppointmentStepBodyState();
}

class _AppointmentStepBodyState extends State<_AppointmentStepBody> {
  DateTime? _appt;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      var v = await getIt<UserSettingsService>().getNextAppointmentAt();
      // Nový telefon: lokální mirror je prázdný (sync ho neplní), ale termín
      // může existovat na serveru v profilu. Fallback z profilu, ať wizard
      // nezobrazí „nenastaveno", když už termín máš. Naplní i lokální mirror,
      // aby ho viděl i dashboard a připomínky.
      if (v == null) {
        try {
          final profile = await getIt<ProfileRepository>().getProfile();
          final raw = profile?['next_appointment_at'] as String?;
          if (raw != null && raw.isNotEmpty) {
            final parsed = DateTime.tryParse(raw)?.toLocal();
            if (parsed != null) {
              v = parsed;
              await getIt<UserSettingsService>().setNextAppointmentAt(parsed);
              await AppointmentReminderService().checkAndReschedule();
            }
          }
        } catch (e) {
          debugPrint('[WizardTermin] fallback z profilu selhal: $e');
        }
      }
      if (mounted) {
        setState(() {
          _appt = v;
          _loading = false;
        });
      }
    } catch (e) {
      debugPrint('[WizardTermin] prefill selhal: $e');
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _save(DateTime? value) async {
    setState(() => _appt = value);
    final settings = getIt<UserSettingsService>();
    await settings.setNextAppointmentAt(value);
    await AppointmentReminderService().checkAndReschedule();
    // Server mirror (fire-and-forget jako completeWizard u cílů).
    getIt<ProfileRepository>().updateProfile({
      'next_appointment_at': value?.toUtc().toIso8601String(),
    }).catchError((Object e) {
      debugPrint('[WizardTermin] sync termínu selhal: $e');
      return <String, dynamic>{};
    });
  }

  Future<void> _pick() async {
    final now = DateTime.now();
    final lastDate = now.add(const Duration(days: 365 * 3));
    var initial = (_appt != null && _appt!.isAfter(now))
        ? _appt!
        : now.add(const Duration(days: 90));
    if (initial.isAfter(lastDate)) initial = lastDate;
    final picked = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: now,
      lastDate: lastDate,
    );
    if (picked != null) await _save(picked);
  }

  String _fmt(DateTime d) => '${d.day}. ${d.month}. ${d.year}';

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final appt = _appt;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2ApptTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2ApptHow),
        const SizedBox(height: 20),
        if (_loading)
          const Center(
            child: Padding(
              padding: EdgeInsets.all(16),
              child: CircularProgressIndicator(),
            ),
          )
        else ...[
          Card(
            child: ListTile(
              leading: const Icon(Icons.event_available),
              title: Text(appt == null ? l10n.wizardV2ApptNone : _fmt(appt)),
              subtitle:
                  appt == null ? null : Text(l10n.wizardV2ApptReminders),
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: FilledButton.tonalIcon(
                  onPressed: _pick,
                  icon: const Icon(Icons.edit_calendar),
                  label: Text(
                    appt == null
                        ? l10n.wizardV2ApptPick
                        : l10n.wizardV2ApptChange,
                  ),
                ),
              ),
              if (appt != null) ...[
                const SizedBox(width: 8),
                IconButton(
                  onPressed: () => _save(null),
                  icon: const Icon(Icons.clear),
                  tooltip: l10n.wizardV2ApptClear,
                ),
              ],
            ],
          ),
        ],
      ],
    );
  }
}
