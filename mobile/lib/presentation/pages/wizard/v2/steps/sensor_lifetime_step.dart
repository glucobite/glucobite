import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// B4 — Životnost senzoru (přidáno 2026-08-26).
///
/// PROČ: odpočet „kolik dní zbývá do konce senzoru" je ručně udržovaný údaj —
/// aplikace nemá spolehlivý hák „uživatel právě nasadil senzor". Tester si G7
/// nalepí zrovna teď, takže je to jediný okamžik, kdy tu informaci máme
/// zadarmo. Bez ní odpočet nezačne a připomínka výměny nepřijde.
///
/// Délku ŽIVOTNOSTI předvyplníme podle zvoleného zdroje
/// ([SensorSessionService.defaultDurationFor] — Dexcom 10 dní, Libre 14),
/// ale uživatel ji **potvrzuje**, protože výrobci hodnoty mění.
///
/// ⚠️ Používá [SensorSessionService.addSensor], NE `replaceSensor`: přidání
/// nic neukončuje. Kdyby už nějaký senzor běžel (obnova ze serveru na novém
/// telefonu), `replaceSensor` by ho tiše zavřel. Fail-safe směr je „nesahat".
///
/// ⚠️ Zásoby tenhle krok NEODEČÍTÁ — odečet se vždycky ptá v UI karty senzoru.
class SensorLifetimeStep extends WizardStep {
  const SensorLifetimeStep();

  @override
  String get id => 'sensor_lifetime';

  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2SensorLifeTitle;

  @override
  Widget build(BuildContext context) {
    // Bez zvoleného zdroje glykémie nemá krok co říct — ale schovat ho přes
    // `showFor` nejde: registr se sestavuje dřív, než cubit načte `sensorType`,
    // a mizející krok by rozházel uložený index progresu.
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) => prev.sensorType != curr.sensorType,
      builder: (context, state) {
        if (state.sensorType.isEmpty || state.sensorType == 'none') {
          return _NoSensorNote(sensorType: state.sensorType);
        }
        return _SensorLifetimeBody(sensorType: state.sensorType);
      },
    );
  }
}

class _NoSensorNote extends StatelessWidget {
  const _NoSensorNote({required this.sensorType});

  final String sensorType;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2SensorLifeTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2CgmConnectSkip),
        const SizedBox(height: 12),
        Text(l10n.wizardV2SensorLifeOptional, style: textTheme.bodySmall),
      ],
    );
  }
}

class _SensorLifetimeBody extends StatefulWidget {
  const _SensorLifetimeBody({required this.sensorType});

  final String sensorType;

  @override
  State<_SensorLifetimeBody> createState() => _SensorLifetimeBodyState();
}

class _SensorLifetimeBodyState extends State<_SensorLifetimeBody> {
  DateTime _startedAt = DateTime.now();
  late int _days;
  bool _busy = false;
  bool _saved = false;
  bool _failed = false;

  /// Už běžící session pro tenhle zdroj (např. obnovená ze serveru).
  SensorSession? _existing;
  bool _loading = true;

  SensorSessionService? get _service =>
      getIt.isRegistered<SensorSessionService>()
          ? getIt<SensorSessionService>()
          : null;

  @override
  void initState() {
    super.initState();
    _days = SensorSessionService.defaultDurationFor(widget.sensorType);
    unawaited(_load());
  }

  @override
  void didUpdateWidget(_SensorLifetimeBody oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.sensorType != widget.sensorType) {
      // Uživatel se vrátil a přepnul zdroj → jiná výchozí životnost.
      _days = SensorSessionService.defaultDurationFor(widget.sensorType);
      unawaited(_load());
    }
  }

  Future<void> _load() async {
    final service = _service;
    if (service == null) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    SensorSession? existing;
    try {
      final family = SensorSessionService.familyOf(widget.sensorType);
      existing = family == null
          ? await service.getCurrent()
          : await service.activeForFamily(family);
    } catch (e) {
      debugPrint('[WizardSenzor] načtení session selhalo: $e');
    }
    if (!mounted) return;
    setState(() {
      _existing = existing;
      _loading = false;
    });
  }

  Future<void> _pickStart() async {
    final now = DateTime.now();
    final date = await showDatePicker(
      context: context,
      initialDate: _startedAt,
      // Senzor nasazený před víc než měsícem už dávno neběží.
      firstDate: now.subtract(const Duration(days: 30)),
      lastDate: now,
    );
    if (date == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_startedAt),
    );
    if (!mounted) return;
    final picked = DateTime(
      date.year,
      date.month,
      date.day,
      time?.hour ?? _startedAt.hour,
      time?.minute ?? _startedAt.minute,
    );
    // Budoucí nasazení nedává smysl — odpočet by běžel pozpátku.
    setState(() => _startedAt = picked.isAfter(now) ? now : picked);
  }

  Future<void> _save() async {
    final service = _service;
    if (service == null) return;
    setState(() {
      _busy = true;
      _failed = false;
    });
    try {
      await service.addSensor(
        startedAt: _startedAt,
        durationDays: _days,
        sensorType: widget.sensorType,
      );
      if (!mounted) return;
      setState(() => _saved = true);
      await _load();
    } catch (e) {
      debugPrint('[WizardSenzor] uložení session selhalo: $e');
      if (mounted) setState(() => _failed = true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final existing = _existing;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2SensorLifeTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2SensorLifeHow),
        const SizedBox(height: 16),
        if (_loading)
          const LinearProgressIndicator()
        else if (existing != null) ...[
          // Senzor už evidujeme — NEnabízíme založit druhý. To by uživateli
          // rozdvojilo odpočet i připomínku výměny.
          Card(
            elevation: 0,
            color: scheme.primaryContainer,
            child: ListTile(
              leading: Icon(Icons.check_circle, color: scheme.primary),
              title: Text(_saved
                  ? l10n.wizardV2SensorLifeSaved
                  : l10n.wizardV2SensorLifeExisting,),
              subtitle: Text(
                SensorSessionService.endsText(
                  SensorSessionService.evaluate(existing),
                  l10n: l10n,
                ),
              ),
            ),
          ),
        ] else ...[
          OutlinedButton.icon(
            onPressed: _busy ? null : () => unawaited(_pickStart()),
            icon: const Icon(Icons.event),
            label: Text(
              '${l10n.wizardV2SensorLifeStart}: ${_fmtDateTime(_startedAt)}',
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: Text(
                  l10n.wizardV2SensorLifeDays,
                  style: textTheme.titleSmall,
                ),
              ),
              Text('$_days', style: textTheme.titleMedium),
            ],
          ),
          Slider(
            value: _days.toDouble().clamp(
                  SensorSessionService.minDurationDays.toDouble(),
                  SensorSessionService.maxDurationDays.toDouble(),
                ),
            min: SensorSessionService.minDurationDays.toDouble(),
            max: SensorSessionService.maxDurationDays.toDouble(),
            divisions: SensorSessionService.maxDurationDays -
                SensorSessionService.minDurationDays,
            label: '$_days',
            onChanged: _busy
                ? null
                : (v) => setState(() => _days = v.round()),
          ),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: _busy ? null : () => unawaited(_save()),
            icon: _busy
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.sensors),
            label: Text(l10n.wizardV2SensorLifeSave),
          ),
          if (_failed) ...[
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2SensorLifeFailed,
              style: textTheme.bodySmall?.copyWith(color: scheme.error),
            ),
          ],
        ],
        const SizedBox(height: 12),
        Text(l10n.wizardV2SensorLifeOptional, style: textTheme.bodySmall),
      ],
    );
  }
}

String _fmtDateTime(DateTime dt) {
  final d = dt.toLocal();
  final hh = d.hour.toString().padLeft(2, '0');
  final mm = d.minute.toString().padLeft(2, '0');
  return '${d.day}. ${d.month}. $hh:$mm';
}
