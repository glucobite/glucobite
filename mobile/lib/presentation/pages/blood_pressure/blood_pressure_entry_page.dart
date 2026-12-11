import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// CUI02 (audit 2026-09-23): meze = server `BPCreate`
/// (backend/routers/blood_pressure.py). Co server odmítne 422, by lokálně
/// „uložené" viselo ve frontě navždy (a ukazovalo barevnou klasifikaci
/// z nesmyslného čísla) ⇒ odmítá se už ve formuláři.
const int kTlakSysMin = 80;
const int kTlakSysMax = 250;
const int kTlakDiaMin = 40;
const int kTlakDiaMax = 150;
const int kTlakPulsMin = 30;
const int kTlakPulsMax = 220;
const int kTlakPoznamkaMax = 500;

/// Chyba měření tlaku (text pro uživatele), nebo `null`, když projde i serverem.
/// Puls a poznámka jsou nepovinné; nečíselný puls ⛔ už NEznamená tiše „bez
/// pulsu", ale chybu.
String? chybaMereniTlaku({
  required AppLocalizations l10n,
  required String systolicky,
  required String diastolicky,
  String puls = '',
  String poznamka = '',
}) {
  final sys = int.tryParse(systolicky.trim());
  final dia = int.tryParse(diastolicky.trim());
  if (sys == null || dia == null) {
    return l10n.bloodPressureErrorBothRequired;
  }
  if (sys < kTlakSysMin || sys > kTlakSysMax) {
    return l10n.bloodPressureErrorSysRange(kTlakSysMin, kTlakSysMax);
  }
  if (dia < kTlakDiaMin || dia > kTlakDiaMax) {
    return l10n.bloodPressureErrorDiaRange(kTlakDiaMin, kTlakDiaMax);
  }
  if (sys <= dia) {
    return l10n.bloodPressureErrorSysNotAboveDia;
  }
  final pulsText = puls.trim();
  if (pulsText.isNotEmpty) {
    final p = int.tryParse(pulsText);
    if (p == null || p < kTlakPulsMin || p > kTlakPulsMax) {
      return l10n.bloodPressureErrorPulseRange(kTlakPulsMin, kTlakPulsMax);
    }
  }
  if (poznamka.trim().length > kTlakPoznamkaMax) {
    return l10n.bloodPressureErrorNoteTooLong(kTlakPoznamkaMax);
  }
  return null;
}

/// M295: Blood pressure entry page.
class BloodPressureEntryPage extends StatefulWidget {
  const BloodPressureEntryPage({super.key});

  @override
  State<BloodPressureEntryPage> createState() => _BPEntryState();
}

class _BPEntryState extends State<BloodPressureEntryPage> {
  final _sysCtrl = TextEditingController();
  final _diaCtrl = TextEditingController();
  final _pulseCtrl = TextEditingController();
  final _noteCtrl = TextEditingController();
  DateTime _time = DateTime.now();

  /// CUI01 (audit 2026-09-23): identita měření platí po celou dobu formuláře.
  /// Dřív vznikalo nové UUID při každém ťuknutí ⇒ dvojí ťuknutí = 2 řádky
  /// (a server je nesloučil, protože klíče byly různé).
  final String _idempotencyKey = const Uuid().v4();

  /// CUI01: latch nastavený SYNCHRONNĚ před prvním `await` — druhé ťuknutí
  /// během ukládání se ignoruje a tlačítko je šedé.
  bool _saving = false;

  String get _classification {
    // CUI02: mimo meze serveru žádná barevná klasifikace (nesmysl ≠ „normální").
    if (chybaMereniTlaku(
          l10n: AppLocalizations.of(context)!,
          systolicky: _sysCtrl.text,
          diastolicky: _diaCtrl.text,
        ) !=
        null) {
      return '';
    }
    final sys = int.tryParse(_sysCtrl.text.trim()) ?? 0;
    final dia = int.tryParse(_diaCtrl.text.trim()) ?? 0;
    if (sys == 0 || dia == 0) return '';
    if (sys >= 140 || dia >= 90) return 'hypertension2';
    if (sys >= 130 || dia >= 80) return 'hypertension1';
    if (sys >= 120) return 'elevated';
    return 'normal';
  }

  Color get _classColor {
    switch (_classification) {
      case 'normal': return SemanticColors.tlakNormalni;
      case 'elevated': return SemanticColors.tlakZvyseny;
      case 'hypertension1': return SemanticColors.tlakHypertenze1;
      case 'hypertension2': return SemanticColors.tlakHypertenze2;
      default: return SemanticColors.tlakNezarazeno;
    }
  }

  String _classLabel(AppLocalizations l10n) {
    switch (_classification) {
      case 'normal': return l10n.bloodPressureClassNormal;
      case 'elevated': return l10n.bloodPressureClassElevated;
      case 'hypertension1': return l10n.bloodPressureClassHyper1;
      case 'hypertension2': return l10n.bloodPressureClassHyper2;
      default: return '';
    }
  }

  Future<void> _save() async {
    if (_saving) return; // CUI01: druhé ťuknutí během ukládání
    final l10n = AppLocalizations.of(context)!;
    final chyba = chybaMereniTlaku(
      l10n: l10n,
      systolicky: _sysCtrl.text,
      diastolicky: _diaCtrl.text,
      puls: _pulseCtrl.text,
      poznamka: _noteCtrl.text,
    );
    if (chyba != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(chyba)),
      );
      return;
    }
    final sys = int.parse(_sysCtrl.text.trim());
    final dia = int.parse(_diaCtrl.text.trim());
    final pulseText = _pulseCtrl.text.trim();
    final pulse = pulseText.isEmpty ? null : int.parse(pulseText);
    final note = _noteCtrl.text.trim();
    setState(() => _saving = true);
    final dao = GetIt.instance<BloodPressureDao>();
    try {
      await dao.insertReading(BloodPressureTableCompanion.insert(
        userId: GetIt.instance<AccountScope>().userId, // P-01
        timestamp: _time,
        systolic: sys,
        diastolic: dia,
        pulse: Value(pulse),
        note: Value(note.isEmpty ? null : note),
        idempotencyKey: _idempotencyKey,
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      ),);
    } catch (e) {
      // Zápis selhal ⇒ tlačítko zase povolit (klíč zůstává stejný).
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.bloodPressureSaveFailed('$e'))),
        );
      }
      return;
    }
    // Background sync
    unawaited(GetIt.instance<SyncService>().sync().then(
        (_) {}, onError: (e) {},),);
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.bloodPressureSaved)),
      );
      Navigator.pop(context);
    }
  }

  @override
  void dispose() {
    _sysCtrl.dispose();
    _diaCtrl.dispose();
    _pulseCtrl.dispose();
    _noteCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.bloodPressureTitle)),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _sysCtrl,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                      labelText: l10n.bloodPressureSystolicLabel,
                      border: const OutlineInputBorder(),
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextField(
                    controller: _diaCtrl,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                      labelText: l10n.bloodPressureDiastolicLabel,
                      border: const OutlineInputBorder(),
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _pulseCtrl,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(
                labelText: l10n.bloodPressurePulseLabel,
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            // Classification badge
            if (_classification.isNotEmpty)
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: _classColor.withValues(alpha: 0.1),
                  border: Border.all(color: _classColor.withValues(alpha: 0.3)),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  _classLabel(l10n),
                  style: TextStyle(
                    fontWeight: FontWeight.w600,
                    color: _classColor,
                  ),
                ),
              ),
            const SizedBox(height: 12),
            ListTile(
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
                side: BorderSide(color: theme.colorScheme.outline),
              ),
              leading: const Icon(Icons.calendar_today),
              title: Text(
                '${_time.day}.${_time.month}.${_time.year}  '
                '${_time.hour.toString().padLeft(2, '0')}:'
                '${_time.minute.toString().padLeft(2, '0')}',
              ),
              onTap: () async {
                final d = await showDatePicker(
                  context: context,
                  initialDate: _time,
                  firstDate: DateTime.now().subtract(const Duration(days: 30)),
                  lastDate: DateTime.now(),
                );
                if (d == null || !context.mounted) return;
                final t = await showTimePicker(
                  context: context,
                  initialTime: TimeOfDay.fromDateTime(_time),
                );
                if (t == null || !mounted) return;
                setState(() => _time = DateTime(d.year, d.month, d.day, t.hour, t.minute));
              },
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _noteCtrl,
              decoration: InputDecoration(
                labelText: l10n.bloodPressureNoteLabel,
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 8),
            // Reference table
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: theme.colorScheme.surfaceContainerHighest.withValues(alpha: 0.3),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                l10n.bloodPressureReference,
                style: const TextStyle(fontSize: 11, height: 1.5),
              ),
            ),
            const SizedBox(height: 24),
            FilledButton.icon(
              onPressed: _saving ? null : _save,
              icon: const Icon(Icons.check),
              label: Text(l10n.bloodPressureSave),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(48),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
