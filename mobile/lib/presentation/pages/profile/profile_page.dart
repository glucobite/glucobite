// M213: ProfilePage — pacientský profil (váha, výška, HbA1c)
// M217: insulin_type odebrán — IOB čte typ z insulin_doses.insulin_name
// M217: Cílové rozmezí glykémie — slider, sync na backend + SecureStorage
// M236b: rapid_insulin_subtype odstraněn — per-pero správa přes InsulinPensPage
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/services/appointment_reminder_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/profile/pohlavi_tehotenstvi.dart';
import 'package:mobile/presentation/pages/profile/profile_cubit.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // 1611

/// ⭐ B1 (medicínský audit M-013, 2. 10. 2026): posuvník
/// `target_postmeal` je ve skutečnosti KOREKČNÍ CÍL — kalkulačka na něj
/// počítá každou korekci (po jídle, nalačno i v noci), viz
/// `_vyber_korekce` v `backend/services/bolus_calculator_service.py`.
/// Dřív se posuvník jmenoval jako cíl „2–3 h po jídle“ a pod ním byl
/// nedoložený řádek konzervativní / standardní / agresivní hodnoty.
/// Sloupec v DB se NEPŘEJMENOVÁVÁ.
/// Jen text — hodnota ani výpočet se nemění. Česká výchozí podoba
/// (= ARB cs `profileCorrectionTargetTitle`); obrazovka bere text z ARB.
const String kKorekcniCilNadpis = 'Korekční cíl';

/// B1: zdroj hodnoty — místo nedoloženého „Doporučení“. Česká výchozí
/// podoba (= ARB cs `profileCorrectionTargetSource`).
const String kKorekcniCilZdroj =
    'Hodnotu si nastavte podle doporučení svého lékaře.';

/// B1: popis pro BFU. [stredRozmezi] = střed cílového rozmezí
/// `(low + high) / 2` — totéž, co server použije, když korekční cíl
/// není nastavený. Text z ARB `profileCorrectionTargetDesc`; bez [l10n]
/// česky. [jazyk] jen pro desetinnou čárku.
String korekcniCilPopis(
  double stredRozmezi, {
  AppLocalizations? l10n,
  String jazyk = 'cs',
}) =>
    (l10n ?? lookupAppLocalizations(const Locale('cs')))
        .profileCorrectionTargetDesc(mmolText(stredRozmezi, jazyk));

class ProfilePage extends StatelessWidget {
  const ProfilePage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => ProfileCubit(
        repository: getIt<ProfileRepository>(),
      )..load(),
      child: const _ProfileView(),
    );
  }
}

class _ProfileView extends StatefulWidget {
  const _ProfileView();

  @override
  State<_ProfileView> createState() => _ProfileViewState();
}

class _ProfileViewState extends State<_ProfileView> {
  final _formKey = GlobalKey<FormState>();

  // Controllers for text fields
  final _weightCtrl = TextEditingController();
  final _heightCtrl = TextEditingController();
  final _hba1cCtrl = TextEditingController();

  // Date selections
  DateTime? _birthDate;
  DateTime? _diabetesOnsetDate;
  DateTime? _hba1cDate;
  // Termín příští kontroly u lékaře (budoucí datum + čas).
  DateTime? _nextAppointmentAt;

  // M217: Target range
  double _targetLow = 3.9;
  double _targetHigh = 10.0;
  double? _targetPostmeal;  // BUG-004 / B1: korekční cíl (historicky target_postmeal)
  double _eatStart = 6.0;  // FIX4: eating window defaults
  double _eatEnd = 20.0;
  // BUG-005+006: Manual ISF + ICR
  final _isfCtrl = TextEditingController();
  final _icrCtrl = TextEditingController();
  // D2 (task #170): per-user strop sacharidů na jídlo (default 500 g).
  final _carbsMaxCtrl = TextEditingController(text: '500');

  bool _initialized = false;

  // F9-S druhá vlna (25. 10. 2026): volitelné pohlaví / těhotenství — JEN
  // pro darování dat. ⛔ Nic z toho nejde do kalkulačky dávky. Ukáže se
  // jen, když server klíč v profilu vrací (backend ≥ 1.47.x).
  bool _umiPohlavi = false;
  bool _umiTehotenstvi = false;
  String? _pohlavi;
  String? _tehotenstvi;
  // M236b: rapid_insulin_subtype odstraněn — správa per-pero přes InsulinPensPage

  @override
  void dispose() {
    _weightCtrl.dispose();
    _heightCtrl.dispose();
    _hba1cCtrl.dispose();
    _isfCtrl.dispose();
    _icrCtrl.dispose();
    _carbsMaxCtrl.dispose();
    super.dispose();
  }

  void _populateFromData(Map<String, dynamic>? data) {
    if (data == null) return;
    // 🔢 N10 dotažení: předvyplněné číslo s čárkou podle jazyka (jen
    // zobrazení; ukládání čte čárku i tečku — `replaceAll(',', '.')`).
    _weightCtrl.text = _ui(data['weight_kg']?.toString() ?? '');
    _heightCtrl.text = _ui(data['height_cm']?.toString() ?? '');
    _hba1cCtrl.text = _ui(data['lab_hba1c']?.toString() ?? '');
    if (data['birth_date'] != null) {
      _birthDate = DateTime.tryParse(data['birth_date'] as String);
    }
    if (data['diabetes_onset_date'] != null) {
      _diabetesOnsetDate =
          DateTime.tryParse(data['diabetes_onset_date'] as String);
    }
    // F9-S druhá vlna: klíč chybí = starší server ⇒ pole skrýt.
    _umiPohlavi = data.containsKey('sex');
    _umiTehotenstvi = data.containsKey('pregnancy_status');
    final sex = data['sex'];
    _pohlavi = sex is String ? sex : null;
    final preg = data['pregnancy_status'];
    _tehotenstvi = preg is String ? preg : null;
    if (data['lab_hba1c_date'] != null) {
      _hba1cDate = DateTime.tryParse(data['lab_hba1c_date'] as String);
    }
    // Termín příští kontroly — ISO 8601 aware string → lokální DateTime.
    if (data['next_appointment_at'] != null) {
      _nextAppointmentAt =
          DateTime.tryParse(data['next_appointment_at'] as String)?.toLocal();
    }
    // M217: Load target range from backend profile
    if (data['target_low'] != null) {
      _targetLow = (data['target_low'] as num).toDouble();
    }
    if (data['target_high'] != null) {
      _targetHigh = (data['target_high'] as num).toDouble();
    }
    // BUG-004 / B1: korekční cíl (historicky target_postmeal)
    if (data['target_postmeal'] != null) {
      _targetPostmeal = (data['target_postmeal'] as num).toDouble();
    }
    // BUG-005+006: ISF + ICR
    if (data['isf_manual'] != null) {
      _isfCtrl.text = _ui((data['isf_manual'] as num).toStringAsFixed(1));
    }
    if (data['icr'] != null) {
      _icrCtrl.text = _ui((data['icr'] as num).toStringAsFixed(1));
    }
    // FIX4: Eating window
    if (data['eating_window_start'] != null) {
      _eatStart = (data['eating_window_start'] as num).toDouble();
    }
    if (data['eating_window_end'] != null) {
      _eatEnd = (data['eating_window_end'] as num).toDouble();
    }
    // D2: max sacharidy na jídlo (per-user strop; default 500 když nevyplněno).
    if (data['carbs_max_g'] != null) {
      _carbsMaxCtrl.text = (data['carbs_max_g'] as num).toInt().toString();
    }
  }

  /// PHASE 2: prefer the latest local dated reading over the server profile
  /// cache for weight + HbA1c, so the field shows the most recent historical
  /// point the user logged (offline-first source of truth).
  Future<void> _loadLatestReadings() async {
    try {
      final wLatest = await getIt<WeightDao>().getLatest();
      final hLatest = await getIt<Hba1cDao>().getLatest();
      if (!mounted) return;
      setState(() {
        if (wLatest != null) {
          _weightCtrl.text = _ui(_fmtNum(wLatest.value));
        }
        if (hLatest != null) {
          _hba1cCtrl.text = _ui(_fmtNum(hLatest.value));
          _hba1cDate = hLatest.measuredAt;
        }
      });
    } catch (_) {
      // best-effort — server profile values already populated the fields.
    }
  }

  /// 🔢 N10 dotažení: tečka mezi číslicemi ⇒ čárka (cs / sk), en beze změny.
  /// ⛔ Jen zobrazení — hodnota se nemění, ukládání bere čárku i tečku.
  String _ui(String text) => desetinnaCarkaVTextuUi(context, text);

  /// Trim trailing ".0" so 75.0 shows as "75" but 7.2 stays "7.2".
  static String _fmtNum(double v) =>
      v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toString();

  Future<void> _pickDate(BuildContext context,
      {required DateTime? current,
      required void Function(DateTime) onPicked,}) async {
    final picked = await showDatePicker(
      context: context,
      initialDate: current ?? DateTime(1990),
      firstDate: DateTime(1900),
      lastDate: DateTime.now().subtract(const Duration(days: 1)),
    );
    if (picked != null) onPicked(picked);
  }

  /// Picker termínu příští kontroly — BUDOUCÍ datum + čas (na rozdíl od
  /// [_pickDate], které povoluje jen minulost). Čas je volitelný (default 9:00).
  Future<void> _pickAppointment(BuildContext context) async {
    final now = DateTime.now();
    final base = _nextAppointmentAt ?? now.add(const Duration(days: 30));
    final initial = base.isBefore(now) ? now : base;
    final date = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(now.year, now.month, now.day),
      lastDate: DateTime(now.year + 5),
    );
    // Guard MUSÍ sedět na TOMTO contextu (přichází z BlocConsumer.builder,
    // řádek 372) — `mounted` Statu o životě builder-elementu nic neříká.
    if (date == null || !context.mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(initial),
    );
    if (!mounted) return;
    setState(() {
      _nextAppointmentAt = DateTime(
        date.year,
        date.month,
        date.day,
        time?.hour ?? 9,
        time?.minute ?? 0,
      );
    });
  }

  void _showHelpDialog(BuildContext context, String title, String content) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: SingleChildScrollView(child: Text(content)),
        actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('OK'))],
      ),
    );
  }

  void _save(BuildContext context) {
    // ⭐ M24 (Q2d ✅): bez NAČTENÉHO profilu ⛔ nic neukládat — ani na server,
    // ani lokálně (cíle, termín, váha). Formulář by nesl výchozí hodnoty.
    final cubit = context.read<ProfileCubit>();
    if (!cubit.state.canSave || !_initialized) return;
    if (!_formKey.currentState!.validate()) return;
    final fields = <String, dynamic>{};
    final w = double.tryParse(_weightCtrl.text.replaceAll(',', '.'));
    if (w != null) fields['weight_kg'] = w;
    final h = double.tryParse(_heightCtrl.text.replaceAll(',', '.'));
    if (h != null) fields['height_cm'] = h;
    if (_birthDate != null) {
      fields['birth_date'] = DateFormat('yyyy-MM-dd').format(_birthDate!);
    }
    if (_diabetesOnsetDate != null) {
      fields['diabetes_onset_date'] =
          DateFormat('yyyy-MM-dd').format(_diabetesOnsetDate!);
    }
    // F9-S druhá vlna: posílá se jen serveru, který pole zná (null =
    // neuvedeno). U „muže" se těhotenství posílá jako null (pole skryté).
    if (_umiPohlavi) fields['sex'] = _pohlavi;
    if (_umiTehotenstvi) {
      fields['pregnancy_status'] =
          tehotenstviKOdeslani(_pohlavi, _tehotenstvi);
    }
    final hba1c = double.tryParse(_hba1cCtrl.text.replaceAll(',', '.'));
    if (hba1c != null) fields['lab_hba1c'] = hba1c;
    if (_hba1cDate != null) {
      fields['lab_hba1c_date'] = DateFormat('yyyy-MM-dd').format(_hba1cDate!);
    }
    // Termín příští kontroly — ISO 8601 v UTC (Z) = AwareDatetime na backendu.
    // Vždy posíláme (i null): partial-update (exclude_unset) tak umí termín
    // nastavit i vyčistit (null → sloupec se vynuluje).
    fields['next_appointment_at'] = _nextAppointmentAt?.toUtc().toIso8601String();
    // M217: Always include target range (user may have changed slider)
    fields['target_low'] = _targetLow;
    fields['target_high'] = _targetHigh;
    // BUG-004 / B1: korekční cíl (historicky target_postmeal)
    if (_targetPostmeal != null) {
      fields['target_postmeal'] = _targetPostmeal;
    }
    // BUG-005+006: ISF + ICR (null clears manual override)
    final isfVal = double.tryParse(_isfCtrl.text.replaceAll(',', '.'));
    fields['isf_manual'] = isfVal; // null = auto
    final icrVal = double.tryParse(_icrCtrl.text.replaceAll(',', '.'));
    fields['icr'] = icrVal; // null = auto
    // M217: Sync to SecureStorage so Dashboard reads the latest values offline
    final settings = getIt<UserSettingsService>();
    settings.setGlucoseTargetLow(_targetLow);
    settings.setGlucoseTargetHigh(_targetHigh);
    // Termín příští kontroly — mirror do UserSettings (offline fallback +
    // zdroj připomínek), pak přeplánuj notifikace (−14 d / −2 d). Sekvenčně:
    // zápis MUSÍ proběhnout před reschedule (ten čte z UserSettings).
    unawaited(() async {
      await settings.setNextAppointmentAt(_nextAppointmentAt);
      await AppointmentReminderService().checkAndReschedule();
    }());
    // FIX4: Eating window
    fields['eating_window_start'] = _eatStart;
    fields['eating_window_end'] = _eatEnd;
    // D2 (task #170): max sacharidy na jídlo — per-user strop (default 500).
    // Prázdné/nevalidní → 500 (bezpečný default shodný se serverem).
    final carbsMax = int.tryParse(_carbsMaxCtrl.text.trim());
    fields['carbs_max_g'] =
        (carbsMax != null && carbsMax >= 50 && carbsMax <= 2000)
            ? carbsMax
            : 500;
    // M236b: rapid_insulin_subtype odstraněn — správa přes /api/v1/pens/subtypes
    cubit.save(fields);

    // PHASE 2: "current value = a new historical point". When the user saves
    // weight / HbA1c in the profile, ALSO insert a dated reading via the new
    // Drift DAOs so it shows in the Deník history + trend chart. The server
    // profile PUT above keeps its own "latest cache" (lab_hba1c / weight_kg).
    _insertReadings(w: w, hba1c: hba1c);
  }

  /// PHASE 2: insert dated weight / HbA1c readings (offline-first) + sync.
  /// Weight uses "now" (no dedicated date field in profile); HbA1c uses the
  /// picked sample date if set, otherwise now.
  Future<void> _insertReadings({double? w, double? hba1c}) async {
    final now = DateTime.now();
    var wrote = false;
    try {
      if (w != null && w >= 20 && w <= 300) {
        // Skip if unchanged vs the latest reading (avoids duplicate points
        // when the user re-saves the profile without touching the weight).
        final last = await getIt<WeightDao>().getLatest();
        if (last == null || (last.value - w).abs() > 0.001) {
          await getIt<WeightDao>().insertReading(
            WeightTableCompanion.insert(
              userId: getIt<AccountScope>().userId, // P-01
              measuredAt: now,
              value: w,
              idempotencyKey: const Uuid().v4(),
              createdAtLocal: now,
              updatedAtLocal: now,
            ),
          );
          wrote = true;
        }
      }
      if (hba1c != null && hba1c >= 3.0 && hba1c <= 20.0) {
        final last = await getIt<Hba1cDao>().getLatest();
        final measuredAt = _hba1cDate ?? now;
        // Skip only if both value AND date match the latest reading.
        final dup = last != null &&
            (last.value - hba1c).abs() <= 0.001 &&
            last.measuredAt == measuredAt;
        if (!dup) {
          await getIt<Hba1cDao>().insertReading(
            Hba1cTableCompanion.insert(
              userId: getIt<AccountScope>().userId, // P-01
              measuredAt: measuredAt,
              value: hba1c,
              idempotencyKey: const Uuid().v4(),
              createdAtLocal: now,
              updatedAtLocal: now,
            ),
          );
          wrote = true;
        }
      }
    } catch (_) {
      // best-effort local write; profile PUT still succeeded.
    }
    if (wrote) {
      unawaited(getIt<SyncService>().sync().then((_) {}, onError: (_) {}));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Pacientský profil'),
      ),
      body: BlocConsumer<ProfileCubit, ProfileState>(
        listener: (context, state) {
          if (state.status == ProfileStatus.loaded && !_initialized) {
            setState(() {
              _populateFromData(state.data);
              _initialized = true;
            });
            // PHASE 2: override weight/HbA1c fields with the latest local
            // dated reading if one exists (async, fire-and-forget).
            unawaited(_loadLatestReadings());
          }
          if (state.status == ProfileStatus.saved) {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text('Profil uložen'),
                backgroundColor: SemanticColors.snackUspechTmavy,
              ),
            );
          }
          if (state.status == ProfileStatus.error &&
              state.errorMessage != null) {
            // E8 (2026-08): odmítnutou hodnotu musí uživatel STIHNOUT přečíst —
            // serverová hláška je celá věta (co je špatně + co s tím), na
            // výchozí 4 s se nedá. Rozdělaná pole zůstávají (nic se
            // nepřepisuje z odpovědi), takže může rovnou opravit a uložit znovu.
            final messenger = ScaffoldMessenger.of(context)
              ..hideCurrentSnackBar();
            messenger.showSnackBar(
              SnackBar(
                content: Text(state.errorMessage!),
                backgroundColor: SemanticColors.snackChyba,
                duration: const Duration(seconds: 10),
                action: SnackBarAction(
                  label: 'Zavřít',
                  textColor: Colors.white,
                  onPressed: messenger.hideCurrentSnackBar,
                ),
              ),
            );
          }
        },
        builder: (context, state) {
          if (state.status == ProfileStatus.loading ||
              state.status == ProfileStatus.initial) {
            return const Center(child: CircularProgressIndicator());
          }
          // ⭐ M24 (Q2d ✅, V2a-M4 25. 9. 2026): profil se nenačetl ⇒ ⛔ žádný
          // formulář s výchozími hodnotami (Uložit by přepsal cíl, ruční ICR
          // i strop sacharidů). Jen „Nepodařilo se načíst — Zkusit znovu“.
          if (!state.hasLoaded || !_initialized) {
            return ProfileLoadErrorView(
              message: state.errorMessage,
              onRetry: () => context.read<ProfileCubit>().load(),
            );
          }

          final isSaving = state.status == ProfileStatus.saving;
          final fmt = DateFormat('d.M.yyyy');
          final l10n = AppLocalizations.of(context)!;

          return Form(
            key: _formKey,
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                // ─── Fyzické údaje ───────────────────────────────────
                const _SectionHeader('Fyzické údaje'),
                TextFormField(
                  controller: _weightCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Váha (kg)',
                    hintText: 'např. 75',
                    suffixText: 'kg',
                    border: OutlineInputBorder(),
                  ),
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  inputFormatters: [
                    FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                  ],
                  validator: (v) {
                    if (v == null || v.isEmpty) return null;
                    final n = double.tryParse(v.replaceAll(',', '.'));
                    if (n == null || n < 20 || n > 300) {
                      return 'Váha musí být 20–300 kg';
                    }
                    return null;
                  },
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _heightCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Výška (cm)',
                    hintText: 'např. 175',
                    suffixText: 'cm',
                    border: OutlineInputBorder(),
                  ),
                  keyboardType: TextInputType.number,
                  inputFormatters: [
                    FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                  ],
                  validator: (v) {
                    if (v == null || v.isEmpty) return null;
                    final n = double.tryParse(v.replaceAll(',', '.'));
                    if (n == null || n < 50 || n > 250) {
                      return 'Výška musí být 50–250 cm';
                    }
                    return null;
                  },
                ),
                const SizedBox(height: 12),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Datum narození'),
                  subtitle: Text(
                    _birthDate != null ? fmt.format(_birthDate!) : 'Nevyplněno',
                    style: TextStyle(
                      color: _birthDate != null
                          ? Theme.of(context).colorScheme.primary
                          : context.gb.text3,
                    ),
                  ),
                  trailing: const Icon(Icons.calendar_today_outlined),
                  onTap: () => _pickDate(
                    context,
                    current: _birthDate,
                    onPicked: (d) => setState(() => _birthDate = d),
                  ),
                ),
                // F9-S druhá vlna: volitelné, jen pro darování dat.
                PohlaviTehotenstviPole(
                  ukazPohlavi: _umiPohlavi,
                  ukazTehotenstvi: _umiTehotenstvi,
                  pohlavi: _pohlavi,
                  tehotenstvi: _tehotenstvi,
                  onPohlavi: (v) => setState(() => _pohlavi = v),
                  onTehotenstvi: (v) => setState(() => _tehotenstvi = v),
                ),
                const Divider(),

                // ─── Diabetes ────────────────────────────────────────
                const _SectionHeader('Diabetes'),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Datum diagnózy DM1'),
                  subtitle: Text(
                    _diabetesOnsetDate != null
                        ? fmt.format(_diabetesOnsetDate!)
                        : 'Nevyplněno',
                    style: TextStyle(
                      color: _diabetesOnsetDate != null
                          ? Theme.of(context).colorScheme.primary
                          : context.gb.text3,
                    ),
                  ),
                  trailing: const Icon(Icons.calendar_today_outlined),
                  onTap: () => _pickDate(
                    context,
                    current: _diabetesOnsetDate,
                    onPicked: (d) => setState(() => _diabetesOnsetDate = d),
                  ),
                ),
                const Divider(),

                // ─── Kontrola u lékaře ───────────────────────────────
                const _SectionHeader('Kontrola u lékaře'),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(l10n.appointmentSetLabel),
                  subtitle: Text(
                    _nextAppointmentAt != null
                        ? DateFormat('d.M.yyyy HH:mm')
                            .format(_nextAppointmentAt!)
                        : 'Nevyplněno',
                    style: TextStyle(
                      color: _nextAppointmentAt != null
                          ? Theme.of(context).colorScheme.primary
                          : context.gb.text3,
                    ),
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (_nextAppointmentAt != null)
                        IconButton(
                          icon: const Icon(Icons.clear),
                          tooltip: l10n.appointmentClear,
                          onPressed: () =>
                              setState(() => _nextAppointmentAt = null),
                        ),
                      const Icon(Icons.event_outlined),
                    ],
                  ),
                  onTap: () => _pickAppointment(context),
                ),
                const Divider(),

                // ─── Lab hodnoty ─────────────────────────────────────
                const _SectionHeader('Lab hodnoty (volitelné)'),
                TextFormField(
                  controller: _hba1cCtrl,
                  decoration: const InputDecoration(
                    labelText: 'HbA1c (%)',
                    hintText: 'např. 7.2',
                    suffixText: '%',
                    border: OutlineInputBorder(),
                  ),
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  inputFormatters: [
                    FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                  ],
                  validator: (v) {
                    if (v == null || v.isEmpty) return null;
                    final n = double.tryParse(v.replaceAll(',', '.'));
                    if (n == null || n < 3.0 || n > 20.0) {
                      return 'HbA1c musí být 3–20 %';
                    }
                    return null;
                  },
                ),
                const SizedBox(height: 12),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Datum odběru HbA1c'),
                  subtitle: Text(
                    _hba1cDate != null ? fmt.format(_hba1cDate!) : 'Nevyplněno',
                    style: TextStyle(
                      color: _hba1cDate != null
                          ? Theme.of(context).colorScheme.primary
                          : context.gb.text3,
                    ),
                  ),
                  trailing: const Icon(Icons.calendar_today_outlined),
                  onTap: () => _pickDate(
                    context,
                    current: _hba1cDate,
                    onPicked: (d) => setState(() => _hba1cDate = d),
                  ),
                ),
                const SizedBox(height: 8),
                // PHASE 2: entry point to the HbA1c & weight trend charts.
                OutlinedButton.icon(
                  onPressed: () => context.push('/hba1c-weight-trend'),
                  icon: const Icon(Icons.show_chart),
                  label: const Text('HbA1c & váha — vývoj'),
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size.fromHeight(44),
                  ),
                ),
                const SizedBox(height: 20),

                // ─── Cílové rozmezí glykémie ─────────────────────────
                const _SectionHeader('Cílové rozmezí glykémie'),
                _TargetRangeSlider(
                  targetLow: _targetLow,
                  targetHigh: _targetHigh,
                  onLowChanged: (v) => setState(() => _targetLow = v),
                  onHighChanged: (v) => setState(() => _targetHigh = v),
                  onReset: () => setState(() {
                    _targetLow = 3.9;
                    _targetHigh = 10.0;
                  }),
                ),
                const SizedBox(height: 16),

                // ─── BUG-004 / B1: Korekční cíl (historicky target_postmeal) ───
                const Divider(),
                const SizedBox(height: 8),
                Text('${AppLocalizations.of(context)!.profileCorrectionTargetTitle}:',
                    style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),),
                const SizedBox(height: 4),
                Text(
                    korekcniCilPopis(
                      (_targetLow + _targetHigh) / 2,
                      l10n: AppLocalizations.of(context),
                      jazyk: Localizations.localeOf(context).languageCode,
                    ),
                    style: TextStyle(fontSize: 12, color: context.gb.text3),),
                const SizedBox(height: 8),
                Slider(
                  value: _targetPostmeal ?? ((_targetLow + _targetHigh) / 2),
                  min: _targetLow,
                  max: _targetHigh,
                  divisions: ((_targetHigh - _targetLow) * 10).round().clamp(1, 200),
                  label: '${mmolUi(context, _targetPostmeal ?? ((_targetLow + _targetHigh) / 2))} mmol/L',
                  onChanged: (v) => setState(() => _targetPostmeal = double.parse(v.toStringAsFixed(1))),
                ),
                Center(
                  child: Text(
                    '${mmolUi(context, _targetPostmeal ?? ((_targetLow + _targetHigh) / 2))} mmol/L',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                ),
                const SizedBox(height: 4),
                Text(AppLocalizations.of(context)!.profileCorrectionTargetSource,
                    style: TextStyle(fontSize: 11, color: context.gb.text3),
                    textAlign: TextAlign.center,),

                const SizedBox(height: 24),

                // ─── BUG-005+006: ISF + ICR ────────────────────────
                const _SectionHeader('\uD83D\uDC89 Inzul\u00EDnov\u00E9 parametry'),
                const SizedBox(height: 4),
                Text('Od l\u00E9ka\u0159e — nechte pr\u00E1zdn\u00E9 pro automatick\u00FD odhad.',
                    style: TextStyle(fontSize: 12, color: context.gb.text3),),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _isfCtrl,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(
                    labelText: 'ISF \u2014 citlivost na inzul\u00EDn (mmol/L/U)',
                    hintText: 'Nap\u0159. 2.5',
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.help_outline, size: 20),
                      onPressed: () => _showHelpDialog(context,
                          'ISF (Insulin Sensitivity Factor)',
                          // ⭐ NEW08 / K5-2 + DK4 (V2c-M): dřív
                          // „Ruční > Z historie > Rule of 100". Text je
                          // v ARB pod `profileIsfHelpBody`.
                          l10n.profileIsfHelpBody,),
                    ),
                  ),
                  // E8 (2026-08): pole dosud NEM\u011ALO valid\u00E1tor \u2014 nesmysl (0,
                  // 999, \u201Eabc") ode\u0161el na server, ten ho odm\u00EDtl a u\u017Eivateli
                  // zbyla technick\u00E1 hl\u00E1\u0161ka. Meze = shodn\u00E9 se serverem
                  // (routers/profile.py: isf_manual ge=0.5 le=10.0).
                  validator: (v) {
                    if (v == null || v.trim().isEmpty) return null; // = auto
                    final n = double.tryParse(v.replaceAll(',', '.'));
                    if (n == null || n < 0.5 || n > 10.0) {
                      return 'ISF mus\u00ED b\u00FDt 0,5\u201310 mmol/L/U '
                          '(nebo nechte pr\u00E1zdn\u00E9 pro automatick\u00FD odhad)';
                    }
                    return null;
                  },
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _icrCtrl,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(
                    labelText: 'ICR \u2014 pom\u011Br inzul\u00EDn:sacharidy (g/U)',
                    hintText: 'Nap\u0159. 10',
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.help_outline, size: 20),
                      onPressed: () => _showHelpDialog(context,
                          'ICR (Insulin-to-Carb Ratio)',
                          'Ur\u010Duje kolik gram\u016F sacharid\u016F pokryje 1 U inzul\u00EDnu.\n\n'
                          'Kde zjistit:\n'
                          '\u2022 Od diabetologa (nejp\u0159esn\u011Bj\u0161\u00ED)\n'
                          '\u2022 Nebo Rule of 500: ICR = 500 / TDD\n\n'
                          'Priorita: Ru\u010Dn\u00ED > Rule of 500\n'
                          'Typick\u00E9 hodnoty: 8 \u2013 15 g/U'),
                    ),
                  ),
                  // E8 (2026-08): stejn\u00E1 d\u00EDra jako u ISF. Meze dle serveru
                  // (routers/profile.py: icr ge=0.1 le=50.0).
                  validator: (v) {
                    if (v == null || v.trim().isEmpty) return null; // = auto
                    final n = double.tryParse(v.replaceAll(',', '.'));
                    if (n == null || n < 0.1 || n > 50.0) {
                      return 'ICR mus\u00ED b\u00FDt 0,1\u201350 g/U '
                          '(nebo nechte pr\u00E1zdn\u00E9 pro automatick\u00FD odhad)';
                    }
                    return null;
                  },
                ),

                const SizedBox(height: 20),

                // ─── FIX4: Stravovací okno ──────────────────────────
                const _SectionHeader('Stravovac\u00ED okno'),
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('Za\u010D\u00E1tek', style: TextStyle(fontSize: 12)),
                          DropdownButton<double>(
                            value: _eatStart,
                            isExpanded: true,
                            items: List.generate(19, (i) => i + 5).map((h) =>
                              DropdownMenuItem(value: h.toDouble(),
                                child: Text('${h.toString().padLeft(2, '0')}:00'),),
                            ).toList(),
                            onChanged: (v) { if (v != null) setState(() => _eatStart = v); },
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 16),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('Konec', style: TextStyle(fontSize: 12)),
                          DropdownButton<double>(
                            value: _eatEnd,
                            isExpanded: true,
                            items: List.generate(19, (i) => i + 5).map((h) =>
                              DropdownMenuItem(value: h.toDouble(),
                                child: Text('${h.toString().padLeft(2, '0')}:00'),),
                            ).toList(),
                            onChanged: (v) { if (v != null) setState(() => _eatEnd = v); },
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                Text(
                  'Nastaven\u00ED ovlivn\u00ED vyhodnocen\u00ED stravovac\u00EDho okna v reportu.',
                  style: TextStyle(fontSize: 11, color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.5)),
                ),
                const SizedBox(height: 20),

                // D2 (task #170): Bezpecnostni limity \u2014 per-user strop sacharidu.
                const _SectionHeader('Bezpe\u010Dnostn\u00ED limity'),
                TextFormField(
                  controller: _carbsMaxCtrl,
                  keyboardType: TextInputType.number,
                  inputFormatters: [
                    FilteringTextInputFormatter.digitsOnly,
                  ],
                  decoration: InputDecoration(
                    labelText: 'Max. sacharidy na j\u00EDdlo (g)',
                    hintText: '500',
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.help_outline, size: 20),
                      onPressed: () => _showHelpDialog(
                        context,
                        'Max. sacharidy na j\u00EDdlo',
                        'Bezpe\u010Dnostn\u00ED strop proti p\u0159eklepu \u2014 j\u00EDdla nad tuto '
                        'hodnotu appka odm\u00EDtne. Upravte, jen pokud j\u00EDte opravdu '
                        'v\u00EDc.\n\nV\u00FDchoz\u00ED hodnota je 500 g. Rozsah 50\u20132000 g.',
                      ),
                    ),
                  ),
                  validator: (v) {
                    if (v == null || v.trim().isEmpty) return null; // -> default 500
                    final n = int.tryParse(v.trim());
                    if (n == null || n < 50 || n > 2000) {
                      return 'Zadejte 50\u20132000 g';
                    }
                    return null;
                  },
                ),
                const SizedBox(height: 4),
                Text(
                  'Ochrana proti p\u0159eklepu: j\u00EDdlo se sacharidy nad tento strop '
                  'appka odm\u00EDtne. Upravte, jen pokud j\u00EDte opravdu v\u00EDc.',
                  style: TextStyle(
                    fontSize: 11,
                    color: Theme.of(context)
                        .colorScheme
                        .onSurface
                        .withValues(alpha: 0.5),
                  ),
                ),
                const SizedBox(height: 20),

                // ─── Privacy info ────────────────────────────────────
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: context.gb.infoBg,
                    borderRadius: BorderRadius.circular(8),
                    border: Border(
                        left: BorderSide(color: context.gb.infoLine, width: 3),),
                  ),
                  child: Text(
                    '🔒 Údaje jsou uloženy pouze na vašem serveru. '
                    'Nejsou sdíleny s třetími stranami.',
                    style: TextStyle(fontSize: 12, color: context.gb.infoText),
                  ),
                ),
                const SizedBox(height: 20),

                // ─── Save button ─────────────────────────────────────
                ElevatedButton.icon(
                  key: const ValueKey<String>('profile_save_button'),
                  onPressed: state.canSave ? () => _save(context) : null,
                  icon: isSaving
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.save_outlined),
                  label: Text(isSaving ? 'Ukládám…' : 'Uložit profil'),
                  style: ElevatedButton.styleFrom(
                    minimumSize: const Size.fromHeight(48),
                  ),
                ),
                const SizedBox(height: 32),
              ],
            ),
          );
        },
      ),
    );
  }
}

/// ⭐ M24 (Q2d ✅): místo formuláře, když se profil nenačetl. Uložit tu
/// není — nic se nepřepíše.
class ProfileLoadErrorView extends StatelessWidget {
  const ProfileLoadErrorView({
    super.key,
    required this.onRetry,
    this.message,
  });

  final VoidCallback onRetry;
  final String? message;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.cloud_off_outlined, size: 48),
            const SizedBox(height: 12),
            Text(
              l10n.profileLoadErrorTitle,
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              '${message ?? l10n.profileLoadErrorCheckConnection}\n'
              '${l10n.profileLoadErrorNothingSaved}',
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              key: const ValueKey<String>('profile_retry_button'),
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: Text(l10n.profileRetry),
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionHeader extends StatelessWidget {
  const _SectionHeader(this.title);
  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 16, bottom: 8),
      child: Text(
        title,
        style: Theme.of(context).textTheme.titleSmall?.copyWith(
              color: Theme.of(context).colorScheme.primary,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.5,
            ),
      ),
    );
  }
}

/// M217: Slider pro cílové rozmezí — zapisuje na backend i do SecureStorage.
class _TargetRangeSlider extends StatelessWidget {
  const _TargetRangeSlider({
    required this.targetLow,
    required this.targetHigh,
    required this.onLowChanged,
    required this.onHighChanged,
    required this.onReset,
  });

  final double targetLow;
  final double targetHigh;
  final ValueChanged<double> onLowChanged;
  final ValueChanged<double> onHighChanged;
  final VoidCallback onReset;

  @override
  Widget build(BuildContext context) {
    final primary = Theme.of(context).colorScheme.primary;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(
              'Dolní mez: ${mmolUi(context, targetLow)} mmol/L',
              style: const TextStyle(fontSize: 14),
            ),
            TextButton(
              onPressed: onReset,
              child: const Text('Reset ADA'),
            ),
          ],
        ),
        Slider(
          value: targetLow,
          min: 3.5,
          max: 5.0,
          divisions: 15,
          label: mmolUi(context, targetLow),
          onChanged: (v) {
            if (v < targetHigh - 1.0) onLowChanged(v);
          },
        ),
        Text(
          'Horní mez: ${mmolUi(context, targetHigh)} mmol/L',
          style: const TextStyle(fontSize: 14),
        ),
        Slider(
          value: targetHigh,
          min: 7.0,
          max: 15.0,
          divisions: 80,
          label: mmolUi(context, targetHigh),
          onChanged: (v) {
            if (v > targetLow + 1.0) onHighChanged(v);
          },
        ),
        Container(
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: context.gb.gluInTint,
            borderRadius: BorderRadius.circular(6),
            border: Border(left: BorderSide(color: primary, width: 3)),
          ),
          child: Text(
            'ADA 2024 standard: 3,9–10,0 mmol/L (TIR ≥ 70 %). '
            'TITR (těsná kompenzace 3,9–7,8) je pevné klinické měřítko.',
            style: TextStyle(fontSize: 11, color: primary),
          ),
        ),
      ],
    );
  }
}
