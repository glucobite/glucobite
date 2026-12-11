import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/utils/mmol_text.dart'; // U15
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// M123: Manual glucose entry page.
/// User can enter a blood glucose value manually (e.g. from fingerstick meter).
class ManualGlucoseEntryPage extends StatefulWidget {
  const ManualGlucoseEntryPage({super.key});

  @override
  State<ManualGlucoseEntryPage> createState() => _ManualGlucoseEntryPageState();
}

class _ManualGlucoseEntryPageState extends State<ManualGlucoseEntryPage> {
  double _value = 5.5;
  DateTime _time = DateTime.now();

  static const _quickValues = [3.9, 5.0, 5.5, 7.0, 8.0, 10.0];

  Future<void> _save() async {
    final dao = GetIt.instance<GlucoseReadingDao>();
    final uuid = const Uuid().v4();
    await dao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: uuid,
        userId: GetIt.instance<AccountScope>().userId, // P-01
        value: _value,
        timestamp: _time,
        source: 'manual',
        syncStatus: const Value('pending'),
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      ),
    );
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(
          AppLocalizations.of(context)?.manualGlucoseSaved ?? 'Hodnota uložena',
        ),),
      );
      Navigator.pop(context);
    }
  }

  /// 📅 Výběr DATA i ČASU ručního měření (D1-6, opraveno 11. 9. 2026).
  ///
  /// 🪤 **Do 11. 9. tahle dlaždice datum UKAZOVALA, ⛔ ale klepnutí otevřelo
  /// jen `showTimePicker`.** ⇒ Na obrazovce stálo „11.9.2026" jako součást
  /// ovládacího prvku, který datum ⛔ neuměl změnit.
  /// ⭐⭐ To je horší než datum vůbec neukazovat: **údaj, který vypadá
  /// editovatelně a není, je slib, který obrazovka nedrží.**
  /// ⇒ Kdo si chtěl doplnit píchnutí z včerejška, uložil ho na dnešek —
  /// ⛔ a nic mu to neřeklo.
  ///
  /// ⛔ **Budoucnost se nepřijímá.** Glykémie naměřená „za dvě hodiny"
  /// ⛔ neexistuje a v grafu i ve statistikách by dělala nepořádek.
  /// ⚠️ Týká se to i dneška: vybrat dnešní datum a čas o hodinu dopředu
  /// je **taky** budoucnost — ⭐ proto se kontroluje výsledný okamžik,
  /// ⛔ ne jen datum.
  ///
  /// ⭐ Dolní mez **30 dní** je záměrná: doplnit zapomenuté měření dává smysl
  /// v řádu dní, ⛔ ne měsíců. ⚠️ Není to bezpečnostní hranice, ⭐ jen
  /// ochrana před překlepem v roce.
  Future<void> _vyberDatumACas() async {
    final ted = DateTime.now();
    // ⭐ U3-5 (8. 10. 2026): texty z ARB (cs vyká, en / sk podle jazyka).
    final l10n = AppLocalizations.of(context)!;

    final datum = await showDatePicker(
      context: context,
      initialDate: _time.isAfter(ted) ? ted : _time,
      firstDate: ted.subtract(const Duration(days: 30)),
      lastDate: ted,
      helpText: l10n.manualGlucoseWhenMeasured,
    );
    if (datum == null || !mounted) return;

    final cas = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_time),
      helpText: l10n.manualGlucoseAtWhatTime,
    );
    if (cas == null || !mounted) return;

    final vysledek = DateTime(
      datum.year, datum.month, datum.day, cas.hour, cas.minute,
    );

    if (vysledek.isAfter(DateTime.now())) {
      // ⭐ Říct CO je špatně a CO S TÍM — ⛔ ne jen „neplatné".
      // ⚠️ `mounted` je ověřené výš, ale SnackBar přežije obrazovku
      // (past z 10. 9., `barcode_scanner_page.dart`), takže žádná akce
      // v něm ⛔ nesahá na `context`.
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.manualGlucoseFutureTime)),
      );
      return;
    }

    setState(() => _time = vysledek);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: Text(l10n.drawerManualGlucose)),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Large value display
            Center(
              child: Text(
                // U15 (29. 10. 2026): jen ZOBRAZENÍ desetinné čárky.
                '${mmolUi(context, _value)} mmol/L',
                style: theme.textTheme.displayMedium?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: _glucoseColor(),
                ),
              ),
            ),
            const SizedBox(height: 16),

            // Slider
            Slider(
              value: _value,
              min: 1.0,
              max: 25.0,
              divisions: 240,
              label: mmolUi(context, _value), // 🔢 RUN5-NAL N10
              onChanged: (v) => setState(() => _value = double.parse(v.toStringAsFixed(1))),
            ),
            const SizedBox(height: 16),

            // Quick value buttons
            Wrap(
              spacing: 8,
              runSpacing: 8,
              alignment: WrapAlignment.center,
              children: _quickValues.map((v) {
                final isSelected = (_value - v).abs() < 0.05;
                return ChoiceChip(
                  // 🔢 RUN5-NAL N10 (31. 10. 2026, viděno ve Zkušebně):
                  // „7.0" ⇒ „7,0" v cs / sk (jen zobrazení).
                  label: Text(mmolUi(context, v)),
                  selected: isSelected,
                  onSelected: (_) => setState(() => _value = v),
                );
              }).toList(),
            ),
            const SizedBox(height: 24),

            // Time picker
            ListTile(
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
                side: BorderSide(color: theme.colorScheme.outline),
              ),
              // ⭐ `edit_calendar`, ⛔ ne `access_time`: dlaždice od 11. 9.
              // mění datum I čas. Ikona hodin by pořád slibovala jen čas.
              leading: const Icon(Icons.edit_calendar),
              title: Text(
                '${_time.hour.toString().padLeft(2, '0')}:'
                '${_time.minute.toString().padLeft(2, '0')}',
                style: theme.textTheme.titleMedium,
              ),
              subtitle: Text(
                l10n.manualGlucoseDate(_time.day, _time.month, _time.year),
              ),
              onTap: _vyberDatumACas,
            ),
            const SizedBox(height: 32),

            // Save
            FilledButton.icon(
              onPressed: _save,
              icon: const Icon(Icons.check),
              label: Text(l10n.save),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(48),
              ),
            ),
          ],
        ),
      ),
    );
  }

  // R8-C2 (KONTROLA-RUN8, 6. 11. 2026): barva glykémie z tématu (světlý i tmavý
  // režim, stejný semafor jako zbytek appky); prahy beze změny.
  Color _glucoseColor() {
    return context.gb.forGlucose(_value, low: 3.9, high: 10.0);
  }
}
