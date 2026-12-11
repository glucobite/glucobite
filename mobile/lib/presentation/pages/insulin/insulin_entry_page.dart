import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart'; // I15 PenConfig
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart'; // B11
import 'package:mobile/core/services/pen_unknown_dose_store.dart'; // 🩺 Balík P
import 'package:mobile/core/services/user_settings_service.dart'; // I15
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// M123: Standalone page for entering a manual insulin dose.
/// M252: Insulin subtype dropdown for rapid doses.
/// M253: Date picker (max 7 days back).
///
/// O10 (🗣️ majitel 29. 9. 2026, varianta A): ruční zápis po **0,5 U** pro
/// všechny (formát „1,5"). ⛔ Jde jen o ZÁPIS — výpočet dávky beze změny.
///
/// 🩺 Balík P: [unknownDoseId] + [initialTime] = doplnění „dávky neznámé
/// velikosti" z pera (čas předvyplněný z pera). Po uložení se záznam označí
/// jako vyřešený; dávka se ⛔ neváže na čekající návrh bolusu (je zpětná).
class InsulinEntryPage extends StatefulWidget {
  const InsulinEntryPage({
    super.key,
    this.initialTime,
    this.unknownDoseId,
    this.unknownDoseStore,
    this.initialAmount,
    this.predvyplnenoZKarty = false,
  });

  /// ⭐ U12 / B4: předvyplněné množství (U) — hodnota „Na pero" z karty
  /// dávky (`MealInsightCard`, „Zapsat dávku ručně"). `null` = výchozí 1 U
  /// jako dřív. ⛔ Formulář nic neukládá sám — uživatel potvrdí Uložit.
  final double? initialAmount;

  /// ⭐ U12 / B4: formulář otevřela karta dávky ⇒ nahoře věta „předvyplněno
  /// z karty dávky — zkontrolujte" (DK11: odkud číslo je).
  final bool predvyplnenoZKarty;

  /// Předvyplněný čas aplikace (např. z pera). null = teď.
  final DateTime? initialTime;

  /// 🩺 Balík P: id záznamu v [PenUnknownDoseStore], který tahle dávka doplňuje.
  final String? unknownDoseId;

  /// Pro testy; null = výchozí úložiště.
  final PenUnknownDoseStore? unknownDoseStore;

  /// O10: krok ručního zápisu (U).
  static const double amountStep = 0.5;

  /// Formát množství: „2", „1,5" (cs/sk) / „1.5" (en).
  static String formatUnits(double units, String languageCode) {
    final s = units == units.roundToDouble()
        ? units.toStringAsFixed(0)
        : units.toStringAsFixed(1);
    return languageCode == 'en' ? s : s.replaceAll('.', ',');
  }

  @override
  State<InsulinEntryPage> createState() => _InsulinEntryPageState();
}

class _InsulinEntryPageState extends State<InsulinEntryPage> {
  // O10: po 0,5 U (dřív `int` po 1 U).
  // U12 / B4: z karty dávky předvyplněné „Na pero" (jinak 1 U jako dřív).
  late double _amount = (widget.initialAmount != null &&
          widget.initialAmount! > 0)
      ? widget.initialAmount!
      : 1;
  String _type = 'rapid';
  late DateTime _time = widget.initialTime?.toLocal() ?? DateTime.now();
  final _noteController = TextEditingController();

  /// ⭐ M37 (Q2g ✅, V2a-M4 25. 9. 2026): synchronní zámek „ukládá se“.
  /// Nastaví se PŘED prvním `await` v [_save], takže druhé ťuknutí (i to,
  /// které přijde dřív, než se tlačítko překreslí) nic neuloží.
  bool _saving = false;

  /// Dávka z tohoto formuláře je uložená ⇒ tlačítko zůstane šedé.
  bool _saved = false;

  /// M37: STABILNÍ klíč dávky na jedno otevření formuláře (dřív nové UUID při
  /// každém ťuknutí ⇒ 2× 6 U ⇒ IOB 9 U, oběd 60 g za hodinu: 0 U + „sněz
  /// sacharidy“ místo 1,5 U). I kdyby zámek selhal, druhý zápis téhož
  /// klíče se nepovede ([InsulinDoseDao.findByIdempotencyKey]).
  final String _saveId = const Uuid().v4();

  // M252: Insulin subtype for rapid doses
  static const _subtypeOptions = [
    'fiasp',
    'novorapid',
    'humalog',
    'apidra',
    'lyumjev',
    'other',
  ];
  static const _subtypeLabels = {
    'fiasp': 'Fiasp',
    'novorapid': 'NovoRapid',
    'humalog': 'Humalog',
    'apidra': 'Apidra',
    'lyumjev': 'Lyumjev',
    'other': 'Jiný',
  };
  String _subtype = 'fiasp'; // M252: default fallback

  // I15: nepovinný switch „nová jehla". Zobrazí se jen když existuje pero
  // daného typu se zapnutým hlídáním jehly. Default OFF (nízká friction).
  bool _newNeedle = false;
  bool _needlePenAvailable = false;

  @override
  void initState() {
    super.initState();
    _loadLastSubtype();
    _refreshNeedleAvailability();
  }

  /// I15: zjisti, zda existuje pero zvoleného typu s hlídáním jehly
  /// (manuál nezná serial → switch řídíme dostupností jakéhokoli takového
  /// pera). Když typ změníš, přepočítej + případně schovej switch.
  Future<void> _refreshNeedleAvailability() async {
    try {
      final pens =
          await GetIt.instance<UserSettingsService>().getPenConfigs();
      // 2026-06-18: jehla je fyzicky nezávislá na typu inzulínu → switch ukaž,
      // kdykoli existuje pero se zapnutým hlídáním jehly (i pro pomalý inzulín).
      final available = pens.any((PenConfig p) => p.needleTrackingEnabled);
      if (mounted) {
        setState(() {
          _needlePenAvailable = available;
          if (!available) _newNeedle = false;
        });
      }
    } catch (e) {
      debugPrint('[InsulinEntry] Needle availability error: $e');
    }
  }

  /// M252: Load last used subtype from recent doses.
  Future<void> _loadLastSubtype() async {
    try {
      final dao = GetIt.instance<InsulinDoseDao>();
      final recent = await dao.getRecentForIob(hoursBack: 720); // ~30 days
      final lastRapid = recent.where(
        (d) =>
            d.insulinType == 'rapid' &&
            d.insulinSubtype != null &&
            d.insulinSubtype!.isNotEmpty,
      );
      if (lastRapid.isNotEmpty && mounted) {
        final last = lastRapid.first.insulinSubtype!;
        if (_subtypeOptions.contains(last)) {
          setState(() => _subtype = last);
        }
      }
    } catch (e) {
      debugPrint('[InsulinEntry] Load last subtype error: $e');
    }
  }

  @override
  void dispose() {
    _noteController.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    // ⭐ M37: zámek PŘED prvním await (synchronně) — dvojí ťuknutí = 1 dávka.
    if (_saving || _saved) return;
    setState(() => _saving = true);
    // l10n PŘED prvním awaitem — po něm už `context` nemusí být živý.
    final l10n = AppLocalizations.of(context)!;
    // Hodnoty se zachytí hned (formulář se mezitím může měnit).
    final amount = _amount;
    // 🩺 Balík P: doplnění dávky bez velikosti = zpětný zápis ⇒ ⛔ nevázat
    // na čekající návrh bolusu (patří k jiné, nové dávce).
    final unknownDoseId = widget.unknownDoseId;
    final isBackfill = unknownDoseId != null;
    final type = _type;
    final subtype = _subtype;
    final timestamp = _time;
    // ⭐ M40: poznámka se ukládá (dřív se pole vyplnilo a zahodilo).
    final note = _noteController.text.trim();
    final uuid = _saveId;
    // 🟡 V2a-OPRAVY (revize V2a, nález 8): „neuloženo" smí říct JEN chyba
    // samotného zápisu. Dřív byl v jednom `try` i sync, odečet a hláška ⇒
    // výjimka PO úspěšném insertu ukázala „nepodařilo se uložit", uživatel
    // otevřel nový formulář (nový klíč) a vznikla DRUHÁ dávka.
    var ulozenoDriv = false;
    try {
      final dao = GetIt.instance<InsulinDoseDao>();
      // F1: propoj dávku s bolus doporučením, které appka nabídla (jen rapid).
      // Peek (bez konzumace) — token dál konzumuje _confirmPendingSuggestion
      // (ten nastaví actual_dose na serveru); tady jen uložíme id na řádek,
      // aby ho _pushInsulinDoses poslal a server nastavil FK.
      final bolusSuggestionId = type == 'rapid' && !isBackfill
          ? await _peekPendingSuggestionId()
          : null;
      // M37: tatáž dávka (stejný klíč) už v DB je ⇒ nic dalšího (ani odečet
      // z náplně, ani potvrzení návrhu) — proběhlo to u prvního zápisu.
      final alreadyStored = await dao.findByIdempotencyKey(uuid);
      ulozenoDriv = alreadyStored != null;
      if (alreadyStored == null) {
        await dao.insertDose(
          InsulinDosesTableCompanion.insert(
            localUuid: uuid,
            userId: GetIt.instance<AccountScope>().userId, // P-01
            amount: amount,
            insulinType: type,
            insulinName: type == 'rapid'
                ? (_subtypeLabels[subtype] ?? 'Rychlý')
                : 'Pomalý',
            timestamp: timestamp,
            source: 'manual',
            note: Value(note.isEmpty ? null : note),
            idempotencyKey: uuid,
            syncStatus: const Value('pending'),
            createdAtLocal: DateTime.now(),
            updatedAtLocal: DateTime.now(),
            // M252: Save insulin subtype for rapid doses
            insulinSubtype:
                type == 'rapid' ? Value(subtype) : const Value(null),
            // F1: server nastaví FK insulin_doses.bolus_suggestion_id při ingestu.
            bolusSuggestionId: Value(bolusSuggestionId),
          ),
        );
      }
    } catch (e) {
      debugPrint('[InsulinEntry] Uložení dávky selhalo: $e');
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(l10n.insulinEntrySaveFailed),
          ),
        );
      }
      return;
    }

    // ⭐ Od téhle chvíle je dávka ULOŽENÁ (lokálně, ve frontě na sync).
    // Následné kroky jsou best-effort: jejich chyba se jen zaloguje a
    // ⛔ nesmí tvrdit „neuloženo" ani odemknout formulář (dvojitá dávka).
    _saved = true;
    // ⭐ B11 (M-089): dávka stejného typu do 3 h před připomínkou ⇒ dnešní
    // připomínka se zruší. Ruční zápis pero nemá. Best-effort, ⛔ nehází.
    if (!ulozenoDriv) {
      unawaited(
        InsulinDoseReminderService.poUlozeniDavkyBezpecne(
          typ: type,
          cas: timestamp,
          jednotky: amount,
          idDavky: uuid, // OPR-1 bod 2: = idempotencyKey řádku
        ),
      );
    }
    // 🩺 Balík P: „dávka neznámé velikosti" je doplněná ⇒ vyřešeno (DK11).
    if (unknownDoseId != null) {
      try {
        await (widget.unknownDoseStore ?? PenUnknownDoseStore())
            .markResolved(unknownDoseId);
      } catch (e) {
        debugPrint('[InsulinEntry] Označení doplněné dávky selhalo: $e');
      }
    }
    var odeslaniPozdeji = false;
    try {
      // M133: Trigger background sync after saving dose
      unawaited(GetIt.instance<SyncService>().sync().then((_) {},
          onError: (Object e) =>
              debugPrint('[InsulinEntry] Background sync error: $e'),),);
    } catch (e) {
      odeslaniPozdeji = true;
      debugPrint('[InsulinEntry] Spuštění syncu selhalo (dávka uložena): $e');
    }

    if (!ulozenoDriv) {
      try {
        // I11: odečet z náplně pera (manuál → bez séria, vybere se pero
        // daného typu se zapnutým hlídáním) + vyhodnocení prahu.
        unawaited(_deductCartridge(amount, type));

        // M264b: Override tracking — confirm pending bolus suggestion
        if (type == 'rapid' && !isBackfill) {
          unawaited(_confirmPendingSuggestion(amount));
        }
      } catch (e) {
        debugPrint('[InsulinEntry] Krok po uložení selhal (dávka uložena): $e');
      }
    }

    if (!mounted) return;
    try {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            odeslaniPozdeji
                ? l10n.insulinEntrySavedSyncLater
                : l10n.insulinDoseSaved,
          ),
        ),
      );
    } catch (e) {
      debugPrint('[InsulinEntry] Hláška po uložení selhala: $e');
    }
    try {
      Navigator.pop(context);
    } catch (e) {
      debugPrint('[InsulinEntry] Zavření formuláře selhalo: $e');
    }
  }

  // M253: Combined date+time picker
  Future<void> _pickDateTime() async {
    // l10n PŘED awaitem — po něm už `context` nemusí být živý.
    final l10n = AppLocalizations.of(context)!;
    // Step 1: pick date (max 7 days back)
    final now = DateTime.now();
    // REVIZE 30. 9.: „Doplnit" dávku bez velikosti může nést čas až 14 dní
    // zpět (kUnknownMaxAge) ⇒ initialDate < firstDate = assert showDatePicker.
    final earliest = now.subtract(const Duration(days: 7));
    final pickedDate = await showDatePicker(
      context: context,
      initialDate: _time,
      firstDate: _time.isBefore(earliest) ? _time : earliest,
      lastDate: now,
    );
    if (pickedDate == null || !mounted) return;

    // Step 2: pick time
    final pickedTime = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_time),
    );
    if (pickedTime == null || !mounted) return;

    // Validate: not in the future
    final combined = DateTime(
      pickedDate.year,
      pickedDate.month,
      pickedDate.day,
      pickedTime.hour,
      pickedTime.minute,
    );
    if (combined.isAfter(now)) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.insulinEntryDateInFuture)),
      );
      return;
    }
    setState(() => _time = combined);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final languageCode = Localizations.localeOf(context).languageCode;

    return Scaffold(
      appBar: AppBar(title: Text(l10n.insulinAddDose)),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // ⭐ U12 / B4: odkud je předvyplněné číslo.
            if (widget.predvyplnenoZKarty) ...[
              Text(
                l10n.u12InsulinEntryPrefilledFromCard,
                key: const ValueKey<String>('insulin_entry_z_karty'),
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: theme.colorScheme.primary,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 16),
            ],
            // Type selector
            Text(l10n.insulinType, style: theme.textTheme.labelLarge),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              segments: [
                ButtonSegment(
                  value: 'rapid',
                  label: Text(l10n.insulinTypeRapid),
                  icon: const Icon(Icons.flash_on),
                ),
                ButtonSegment(
                  value: 'long',
                  label: Text(l10n.insulinTypeLong),
                  icon: const Icon(Icons.nights_stay),
                ),
              ],
              selected: {_type},
              onSelectionChanged: (v) {
                setState(() => _type = v.first);
                _refreshNeedleAvailability(); // I15
              },
            ),

            // M252: Subtype dropdown — only for rapid
            if (_type == 'rapid') ...[
              const SizedBox(height: 16),
              Text(
                l10n.insulinTypeLabel,
                style: theme.textTheme.labelLarge,
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _subtype,
                decoration: const InputDecoration(
                  border: OutlineInputBorder(),
                  contentPadding:
                      EdgeInsets.symmetric(horizontal: 12, vertical: 12),
                ),
                items: _subtypeOptions
                    .map(
                      (s) => DropdownMenuItem(
                        value: s,
                        child: Text(_subtypeLabels[s] ?? s),
                      ),
                    )
                    .toList(),
                onChanged: (v) {
                  if (v != null) setState(() => _subtype = v);
                },
              ),
            ],
            const SizedBox(height: 24),

            // Amount stepper
            Text(l10n.insulinAmount, style: theme.textTheme.labelLarge),
            const SizedBox(height: 8),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                IconButton.filled(
                  key: const ValueKey<String>('insulin_entry_minus'),
                  // O10: nejméně 0,5 U.
                  onPressed: _amount > InsulinEntryPage.amountStep
                      ? () => setState(
                            () => _amount -= InsulinEntryPage.amountStep,
                          )
                      : null,
                  icon: const Icon(Icons.remove),
                  iconSize: 28,
                ),
                const SizedBox(width: 24),
                Text(
                  '${InsulinEntryPage.formatUnits(_amount, languageCode)} U',
                  key: const ValueKey<String>('insulin_entry_amount'),
                  style: theme.textTheme.displaySmall?.copyWith(
                    fontWeight: FontWeight.bold,
                  ),
                ),
                const SizedBox(width: 24),
                IconButton.filled(
                  key: const ValueKey<String>('insulin_entry_plus'),
                  onPressed: () => setState(
                    () => _amount += InsulinEntryPage.amountStep,
                  ),
                  icon: const Icon(Icons.add),
                  iconSize: 28,
                ),
              ],
            ),
            const SizedBox(height: 24),

            // M253: Date + time picker (combined)
            Text(l10n.insulinApplicationTime, style: theme.textTheme.labelLarge),
            const SizedBox(height: 8),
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
                style: theme.textTheme.titleMedium,
              ),
              subtitle: _isToday(_time)
                  ? Text(l10n.insulinHistoryToday)
                  : Text(_daysAgoText(l10n, _time)),
              onTap: _pickDateTime,
            ),
            const SizedBox(height: 24),

            // I15: nepovinný switch „nová jehla" (jen když existuje pero
            // daného typu s hlídáním jehly). Zaškrtnutí → tato dávka je
            // 1. vpich novou jehlou (reset počítadla).
            if (_needlePenAvailable) ...[
              Card(
                margin: EdgeInsets.zero,
                child: SwitchListTile(
                  contentPadding:
                      const EdgeInsets.symmetric(horizontal: 12),
                  secondary: const Text(
                    '🪡',
                    style: TextStyle(fontSize: 20),
                  ),
                  title: Text(l10n.insulinEntryNewNeedle),
                  subtitle: Text(
                    l10n.insulinEntryNewNeedleDesc,
                  ),
                  value: _newNeedle,
                  onChanged: (v) => setState(() => _newNeedle = v),
                ),
              ),
              const SizedBox(height: 24),
            ],

            // Note
            TextField(
              controller: _noteController,
              decoration: InputDecoration(
                labelText: l10n.note,
                border: const OutlineInputBorder(),
                hintText: l10n.noteOptional,
              ),
            ),
            const SizedBox(height: 32),

            // Save button
            FilledButton.icon(
              key: const ValueKey<String>('insulin_entry_save'),
              // M37: po prvním ťuknutí zešedne (zámek je i v [_save]).
              onPressed: _saving || _saved ? null : _save,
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

  static bool _isToday(DateTime dt) {
    final now = DateTime.now();
    return dt.year == now.year && dt.month == now.month && dt.day == now.day;
  }

  static String _daysAgoText(AppLocalizations l10n, DateTime dt) {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final target = DateTime(dt.year, dt.month, dt.day);
    final diff = today.difference(target).inDays;
    if (diff == 1) return l10n.insulinHistoryYesterday;
    if (diff > 1) return l10n.insulinEntryDaysAgo(diff);
    return '';
  }

  /// I11: odečti dávku z náplně pera a vyhodnoť práh docházejícího
  /// inzulínu. Manuál nezná penSerial → služba vybere pero podle typu.
  Future<void> _deductCartridge(double amountU, String type) async {
    try {
      final updated =
          await GetIt.instance<InsulinCartridgeService>().onDoseRecorded(
        penSerial: null,
        amountU: amountU,
        insulinType: type,
        // I15: switch „nová jehla" → reset počítadla před inkrementem.
        resetNeedle: _newNeedle,
      );
      if (updated != null) {
        final reminder = GetIt.instance<InsulinCartridgeReminderService>();
        await reminder.evaluateAfterDose(updated);
        // I15: vyhodnoť i limit jehly (po inkrementu/resetu).
        await reminder.evaluateNeedleAfterDose(updated);
        // I15: po výměně jehly v rámci dávky zruš pending notifikaci jehly.
        if (_newNeedle) {
          await reminder.resetNeedleForPen(updated.penId);
        }
      } else if (_newNeedle) {
        // 2026-06-18: manuál bez pera daného typu (typicky pomalý inzulín) —
        // „nová jehla" přesto zaznamenej na první pero se zapnutým hlídáním
        // jehly, ať switch funguje i pro pomalý inzulín.
        try {
          final pens =
              await GetIt.instance<UserSettingsService>().getPenConfigs();
          PenConfig? needlePen;
          for (final p in pens) {
            if (p.needleTrackingEnabled) {
              needlePen = p;
              break;
            }
          }
          if (needlePen != null) {
            await GetIt.instance<InsulinCartridgeService>()
                .changeNeedle(needlePen.penId);
            await GetIt.instance<InsulinCartridgeReminderService>()
                .resetNeedleForPen(needlePen.penId);
          }
        } catch (e) {
          debugPrint('[InsulinEntry] Needle fallback error: $e');
        }
      }
    } catch (e) {
      debugPrint('[InsulinEntry] Cartridge deduct error: $e');
    }
  }

  /// F1: přečti (bez konzumace) pending bolus_suggestion_id v 30min TTL,
  /// aby ho šlo uložit na dávku a poslat serveru pro FK link. Konzumaci
  /// (remove) dělá až _confirmPendingSuggestion.
  Future<int?> _peekPendingSuggestionId() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final sid = prefs.getInt('pending_bolus_suggestion_id');
      final ts = prefs.getInt('pending_bolus_suggestion_ts') ?? 0;
      if (sid == null) return null;
      if (DateTime.now().millisecondsSinceEpoch - ts > 30 * 60 * 1000) {
        return null;
      }
      return sid;
    } catch (_) {
      return null;
    }
  }

  /// M264b: Confirm pending bolus suggestion with actual dose.
  Future<void> _confirmPendingSuggestion(double actualDose) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final sid = prefs.getInt('pending_bolus_suggestion_id');
      final ts = prefs.getInt('pending_bolus_suggestion_ts') ?? 0;
      if (sid == null) return;
      if (DateTime.now().millisecondsSinceEpoch - ts > 30 * 60 * 1000) {
        await prefs.remove('pending_bolus_suggestion_id');
        await prefs.remove('pending_bolus_suggestion_ts');
        return;
      }
      final api = GetIt.instance<BolusCalculatorApiClient>();
      await api.confirmSuggestion(suggestionId: sid, actualDose: actualDose);
      await prefs.remove('pending_bolus_suggestion_id');
      await prefs.remove('pending_bolus_suggestion_ts');
    } catch (e) {
      debugPrint('[M264b] Confirm error: $e');
    }
  }
}
