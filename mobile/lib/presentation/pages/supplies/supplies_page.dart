// Hlídání zásob (insulin + senzory) — seznam zásob s „vydrží ~X dní" / „zbývá N",
// zvýrazněním když dochází, formulářem přidat/upravit a tlačítkem „−1 / vyměnil jsem".
//
// Data ze serveru (SuppliesRepository → /api/v1/supplies). Po každém úspěšném
// fetchi/mutaci zrcadlíme computed stav do SharedPreferences (SupplyMonitorService
// .saveMirror), aby background loop uměl fírnout low-stock notifikace bez fetchu.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart'; // PenConfig (auto z per)
import 'package:mobile/core/services/libre_link_up_service.dart'; // používaný senzor
import 'package:mobile/core/services/supply_monitor_service.dart';
import 'package:mobile/core/services/user_settings_service.dart'; // pens + CGM zdroj
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';

// ZÁSOBY v3 — podporované senzory (JEN tyto; žádný free-text). Typ se ukládá do
// `label`. Životnost: Libre 2 Plus = 15 dní, Dexcom One+ = 10 dní.
const String _kLibre2Plus = 'Libre 2 Plus';
const String _kDexcomOnePlus = 'Dexcom One+';
// 🔌 Vlna Syai (S1, 27. 10. 2026): Syai Tag = 14 dní.
const String _kSyaiTag = 'Syai Tag';
const List<({String label, int days})> _kSupportedSensors = [
  (label: _kLibre2Plus, days: 15),
  (label: _kDexcomOnePlus, days: 10),
  (label: _kSyaiTag, days: 14),
];

// ZÁSOBY v3 — názvy inzulínů dle typu (jako v pen wizardu; žádný custom label).
// Poslední položka = obecný fallback, ať je vždy platná volba.
const List<String> _kRapidInsulinNames = [
  'Fiasp',
  'NovoRapid',
  'Humalog',
  'Apidra',
  'Lyumjev',
  'Rychlý inzulín',
];
const List<String> _kLongInsulinNames = [
  'Tresiba',
  'Lantus',
  'Levemir',
  'Toujeo',
  'Abasaglar',
  'Bazální inzulín',
];
// Pen subtyp (jen rapid) → zobrazovaný název inzulínu (pro auto-předvyplnění).
const Map<String, String> _kPenSubtypeToName = {
  'fiasp': 'Fiasp',
  'novorapid': 'NovoRapid',
  'humalog': 'Humalog',
  'apidra': 'Apidra',
  'lyumjev': 'Lyumjev',
};

int _sensorDaysFor(String label) {
  for (final s in _kSupportedSensors) {
    if (s.label == label) return s.days;
  }
  return 14;
}

class SuppliesPage extends StatefulWidget {
  const SuppliesPage({super.key});

  @override
  State<SuppliesPage> createState() => _SuppliesPageState();
}

class _SuppliesPageState extends State<SuppliesPage> {
  final SuppliesRepository _repo = getIt<SuppliesRepository>();

  bool _loading = true;
  String? _error;
  List<Map<String, dynamic>> _supplies = const [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await _repo.list();
      // Zrcadlo pro background low-stock monitor.
      await SupplyMonitorService.saveMirror(list);
      if (!mounted) return;
      setState(() {
        _supplies = list;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = AppLocalizations.of(context)!.supplyLoadError;
        _loading = false;
      });
    }
  }

  /// ⭐ PA-P5 / V4-9: klíč idempotence vzniká JEDNOU pro ťuknutí „−1";
  /// „Zkusit znovu" v chybové hlášce pošle TENTÝŽ klíč ⇒ ztracená odpověď
  /// (server už odečetl) neodečte podruhé. Nové ťuknutí = nový klíč.
  Future<void> _consume(int id, {String? klic}) async {
    // l10n se bere PŘED awaitem — po něm už `context` nemusí být živý.
    final l10n = AppLocalizations.of(context)!;
    final idempotencyKey = klic ?? novyKlicZasob('consume');
    try {
      await _repo.consume(id, idempotencyKey: idempotencyKey);
      await _load();
    } catch (_) {
      _snackZnovu(
        l10n.supplyLoadError,
        () => _consume(id, klic: idempotencyKey),
      );
    }
  }

  /// „Doplnil jsem zásoby" (+): zeptej se na množství (default 1) a navyš
  /// quantity server-side přes /restock.
  Future<void> _restock(int id) async {
    final amount = await showDialog<double>(
      context: context,
      builder: (_) => const _RestockDialog(),
    );
    if (amount == null || amount <= 0) return;
    if (!mounted) return;
    await _restockOdeslat(id, amount, novyKlicZasob('restock'));
  }

  /// PA-P5 / V4-9: odeslání doplnění s klíčem; „Zkusit znovu" = stejný klíč
  /// i stejné množství (jiné množství se stejným klíčem by server odmítl 409).
  Future<void> _restockOdeslat(int id, double amount, String klic) async {
    final l10n = AppLocalizations.of(context)!;
    try {
      await _repo.restock(id, amount: amount, idempotencyKey: klic);
      await _load();
    } catch (_) {
      _snackZnovu(
        l10n.supplyLoadError,
        () => _restockOdeslat(id, amount, klic),
      );
    }
  }

  Future<void> _delete(int id) async {
    final l10n = AppLocalizations.of(context)!;
    try {
      await _repo.delete(id);
      await SupplyMonitorService.clearFlag(id);
      await _load();
    } catch (_) {
      _snack(l10n.supplyLoadError);
    }
  }

  void _snack(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }

  /// Chybová hláška s „Zkusit znovu" (PA-P5 / V4-9). Po odchodu ze stránky
  /// se ťuknutí ignoruje (⛔ žádný přístup k mrtvému `context`).
  void _snackZnovu(String msg, Future<void> Function() znovu) {
    if (!mounted) return;
    final l10n = AppLocalizations.of(context)!;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(msg),
        action: SnackBarAction(
          label: l10n.suppliesRetry,
          onPressed: () {
            if (!mounted) return;
            unawaited(znovu());
          },
        ),
      ),
    );
  }

  Future<void> _openForm({Map<String, dynamic>? existing}) async {
    final l10n = AppLocalizations.of(context)!;
    final fields = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _SupplyForm(existing: existing),
    );
    if (fields == null) return;
    try {
      if (existing == null) {
        await _repo.create(fields);
      } else {
        await _repo.update(existing['id'] as int, fields);
      }
      await _load();
    } catch (_) {
      _snack(l10n.supplyLoadError);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.suppliesTitle)),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _openForm(),
        icon: const Icon(Icons.add),
        label: Text(l10n.supplyAdd),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _buildBody(l10n),
      ),
    );
  }

  Widget _buildBody(AppLocalizations l10n) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null) {
      return ListView(
        children: [
          const SizedBox(height: 120),
          Center(child: Text(_error!)),
          const SizedBox(height: 12),
          Center(
            child: OutlinedButton(
              onPressed: _load,
              child: Text(l10n.supplyAdd),
            ),
          ),
        ],
      );
    }
    if (_supplies.isEmpty) {
      // „Den 1": text sice radil, ale tlačítko bylo jinde na obrazovce.
      return Day1EmptyState(
        key: const Key('supplies_empty'),
        icon: Icons.inventory_2_outlined,
        title: l10n.suppliesTitle,
        body: l10n.supplyEmpty,
        primaryLabel: l10n.supplyAdd,
        onPrimary: () => _openForm(),
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 96),
      itemCount: _supplies.length,
      itemBuilder: (context, i) => _SupplyCard(
        data: _supplies[i],
        onConsume: () => _consume(_supplies[i]['id'] as int),
        onRestock: () => _restock(_supplies[i]['id'] as int),
        onEdit: () => _openForm(existing: _supplies[i]),
        onDelete: () => _delete(_supplies[i]['id'] as int),
      ),
    );
  }
}

/// Jedna karta zásoby: ikona, štítek, computed status + akce (−1 / edit / smazat).
class _SupplyCard extends StatelessWidget {
  const _SupplyCard({
    required this.data,
    required this.onConsume,
    required this.onRestock,
    required this.onEdit,
    required this.onDelete,
  });

  final Map<String, dynamic> data;
  final VoidCallback onConsume;
  final VoidCallback onRestock;
  final VoidCallback onEdit;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final kind = (data['kind'] as String?) ?? '';
    final isSensor = kind == 'sensor';
    final isLow = data['is_low'] == true;
    final rawLabel = (data['label'] as String?)?.trim();
    final title = (rawLabel != null && rawLabel.isNotEmpty)
        ? rawLabel
        : (isSensor ? l10n.supplySensor : l10n.supplyInsulin);

    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: isLow
            ? BorderSide(color: theme.colorScheme.error, width: 1.5)
            : BorderSide.none,
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 8, 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  isSensor ? Icons.sensors : Icons.vaccines,
                  color: isLow ? theme.colorScheme.error : theme.colorScheme.primary,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: theme.textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w600),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        _statusLine(l10n, isSensor),
                        style: theme.textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
                if (isLow)
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    decoration: BoxDecoration(
                      color: theme.colorScheme.error.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      l10n.supplyRunningLow,
                      style: TextStyle(
                        color: theme.colorScheme.error,
                        fontWeight: FontWeight.w700,
                        fontSize: 12,
                      ),
                    ),
                  ),
              ],
            ),
            Wrap(
              alignment: WrapAlignment.end,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                TextButton.icon(
                  onPressed: onRestock,
                  icon: const Icon(Icons.add_circle_outline, size: 18),
                  // „Doplnil jsem zásoby" (+).
                  label: Text(l10n.suppliesRestockButton),
                ),
                TextButton.icon(
                  onPressed: onConsume,
                  icon: const Icon(Icons.remove_circle_outline, size: 18),
                  label: Text(l10n.supplyUsedOne),
                ),
                IconButton(
                  onPressed: onEdit,
                  icon: const Icon(Icons.edit_outlined),
                  tooltip: l10n.supplyEditTitle,
                ),
                IconButton(
                  onPressed: onDelete,
                  icon: const Icon(Icons.delete_outline),
                  tooltip: l10n.supplyDelete,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  String _statusLine(AppLocalizations l10n, bool isSensor) {
    final qty = ((data['quantity'] as num?)?.toDouble() ?? 0);
    if (isSensor) {
      final daysLeft = (data['days_left'] as num?)?.toDouble();
      final parts = <String>[
        '${l10n.supplyRemaining}: ${l10n.supplySensorsCount(qty.round())}',
      ];
      if (daysLeft != null) {
        parts.add(l10n.supplyLastsApprox(daysLeft.round()));
      }
      return parts.join(' · ');
    }
    // insulin — rozliš krátký/dlouhý + ukaž denní spotřebu daného typu.
    final parts = <String>[];
    final typeLabel = _insulinTypeLabel(l10n, data['insulin_type'] as String?);
    if (typeLabel != null) parts.add(typeLabel);
    final daysLeft = (data['days_left'] as num?)?.toDouble();
    if (daysLeft == null) {
      // Starý řádek bez typu / daný typ zatím nemá dost dávek → jako dnes.
      parts.add(l10n.supplyReserveUnknown);
    } else {
      parts.add(l10n.supplyLastsApprox(daysLeft.floor()));
      final avgUse = (data['avg_daily_use'] as num?)?.toDouble();
      if (avgUse != null && avgUse > 0) {
        parts.add(l10n.suppliesDailyUse(
          desetinnaCarkaVTextu(_fmtUse(avgUse), l10n.localeName.split('_').first),
        ),);
      }
    }
    return parts.join(' · ');
  }

  /// Krátký/dlouhý štítek pro inzulín. null (starý řádek bez typu) → nic
  /// (zpětná kompatibilita — položka se zobrazí jako dnes).
  static String? _insulinTypeLabel(AppLocalizations l10n, String? t) {
    switch (t) {
      case 'rapid':
        return l10n.suppliesTypeRapid;
      case 'long':
        return l10n.suppliesTypeLong;
      default:
        return null;
    }
  }

  /// Denní spotřeba: 1 desetinné místo pod 10 j, jinak celé číslo.
  static String _fmtUse(double v) =>
      v >= 10 ? v.toStringAsFixed(0) : v.toStringAsFixed(1);
}

/// Formulář přidat/upravit zásobu — modal bottom sheet vracející field mapu.
class _SupplyForm extends StatefulWidget {
  const _SupplyForm({this.existing});

  final Map<String, dynamic>? existing;

  @override
  State<_SupplyForm> createState() => _SupplyFormState();
}

class _SupplyFormState extends State<_SupplyForm> {
  final _formKey = GlobalKey<FormState>();
  late String _kind;
  final _quantityCtrl = TextEditingController();
  final _paramCtrl = TextEditingController(); // days_per_item / units_per_item
  final _thresholdCtrl = TextEditingController();

  // sensor: vybraný podporovaný senzor (Libre 2 Plus / Dexcom One+). Ukládá se
  // do `label`. Pro edit staré zásoby s neznámým labelem ho přidáme jako extra.
  String? _sensorLabel;
  final List<String> _sensorOptions = [
    for (final s in _kSupportedSensors) s.label,
  ];

  // insulin: typ (rapid/long) + název inzulínu (Fiasp/Tresiba…). Název se
  // ukládá do `label`; žádný custom free-text.
  String? _insulinType;
  String? _insulinName;

  // „Auto z per": předvyplnění inzulínu z existujících per uživatele.
  List<PenConfig> _pens = const [];
  String? _fromPenId;

  bool get _isEdit => widget.existing != null;
  bool get _isSensor => _kind == 'sensor';

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    _kind = (e?['kind'] as String?) ?? 'sensor';
    if (e != null) {
      _quantityCtrl.text = _fmt((e['quantity'] as num?)?.toDouble());
      _thresholdCtrl.text = _fmt((e['low_threshold'] as num?)?.toDouble());
      final label = (e['label'] as String?)?.trim();
      if (_isSensor) {
        _paramCtrl.text = _fmt((e['days_per_item'] as num?)?.toDouble());
        if (label != null && label.isNotEmpty) {
          _sensorLabel = label;
          // Starý label mimo podporované → zachovej ho jako extra položku,
          // ať edit neztratí data (nové adds jsou vždy z podporovaných).
          if (!_sensorOptions.contains(label)) _sensorOptions.insert(0, label);
        }
      } else {
        _paramCtrl.text = _fmt((e['units_per_item'] as num?)?.toDouble());
        if (label != null && label.isNotEmpty) _insulinName = label;
        // Krátký/dlouhý: platný typ použij; starý řádek bez typu → odhadni
        // z názvu (např. „Tresiba" → long), jinak default rapid.
        final rawType = e['insulin_type'] as String?;
        final looksLong = label != null &&
            _kLongInsulinNames.any(
              (n) => label.toLowerCase().contains(n.toLowerCase()),
            );
        _insulinType = (rawType == 'rapid' || rawType == 'long')
            ? rawType
            : (looksLong ? 'long' : 'rapid');
      }
    } else {
      _applyKindDefaults();
    }
    _loadContext();
  }

  void _applyKindDefaults() {
    if (_isSensor) {
      _sensorLabel ??= _kLibre2Plus;
      _paramCtrl.text = '${_sensorDaysFor(_sensorLabel!)}';
      _thresholdCtrl.text = '2';
    } else {
      _paramCtrl.text = '300';
      _thresholdCtrl.text = '14';
      // Nová inzulínová zásoba → default krátký (nejčastěji doplňovaný bolus).
      _insulinType ??= 'rapid';
    }
  }

  /// Předvyplnění z prostředí: (senzor) používaný CGM zdroj → typ senzoru;
  /// (inzulín) načtení per pro „auto z per".
  Future<void> _loadContext() async {
    if (_isSensor) {
      if (_isEdit) return; // edit needálej — zachovej vybraný typ
      try {
        final libre = getIt<LibreLinkUpService>().isLoggedIn;
        final dexcom = await getIt<UserSettingsService>().isDexcomConnected();
        // Přednastav dle používaného senzoru; když je jen Dexcom → Dexcom One+,
        // jinak default Libre 2 Plus (nejběžnější).
        final def = (dexcom && !libre) ? _kDexcomOnePlus : _kLibre2Plus;
        if (!mounted) return;
        setState(() {
          _sensorLabel = def;
          _paramCtrl.text = '${_sensorDaysFor(def)}';
        });
      } catch (_) {
        // best-effort — zůstane default Libre 2 Plus.
      }
    } else {
      try {
        final pens = await getIt<UserSettingsService>().getPenConfigs();
        if (!mounted) return;
        setState(() => _pens = pens);
        // „Primárně naplnit automaticky z per": když má uživatel právě jedno
        // pero (jednoznačné), předvyplň zásobu rovnou z něj (typ + název +
        // objem náplně). Vše zůstává editovatelné. U víc per volí uživatel.
        if (!_isEdit && pens.length == 1) {
          _applyPen(pens.first.penId);
        }
      } catch (_) {
        // bez per → jen manuální výběr typu/názvu.
      }
    }
  }

  /// „Auto z per": předvyplní typ, název inzulínu a objem náplně (IU/pero) z
  /// vybraného pera. Uživatel to pak může ručně upravit.
  void _applyPen(String? penId) {
    PenConfig? found;
    for (final p in _pens) {
      if (p.penId == penId) {
        found = p;
        break;
      }
    }
    // Effectively-final lokál → čisté null-promotion uvnitř setState closure.
    final pen = found;
    setState(() {
      _fromPenId = penId;
      if (pen == null) return;
      _insulinType = pen.insulinType == 'long' ? 'long' : 'rapid';
      if (_insulinType == 'rapid') {
        _insulinName = _kPenSubtypeToName[pen.insulinSubtype] ?? 'Rychlý inzulín';
      } else {
        _insulinName = _matchLongName(pen.name);
      }
      final full = pen.cartridgeFullU;
      if (full != null && full > 0) _paramCtrl.text = _fmt(full);
    });
  }

  /// Zkus namapovat název pera na známý bazální inzulín; jinak obecný.
  static String _matchLongName(String penName) {
    final n = penName.toLowerCase();
    for (final name in _kLongInsulinNames) {
      if (n.contains(name.toLowerCase())) return name;
    }
    return 'Bazální inzulín';
  }

  /// Položky dropdownu názvu inzulínu dle typu (+ zachovaný starý custom label).
  List<String> _insulinNameOptions() {
    final names = List<String>.from(
      _insulinType == 'long' ? _kLongInsulinNames : _kRapidInsulinNames,
    );
    if (_insulinName != null && !names.contains(_insulinName)) {
      names.insert(0, _insulinName!);
    }
    return names;
  }

  static String _fmt(double? v) {
    if (v == null) return '';
    return v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toString();
  }

  @override
  void dispose() {
    _quantityCtrl.dispose();
    _paramCtrl.dispose();
    _thresholdCtrl.dispose();
    super.dispose();
  }

  double? _parse(TextEditingController c) =>
      double.tryParse(c.text.replaceAll(',', '.'));

  void _submit() {
    // Validace formuláře (vč. dropdownů typu senzoru / názvu inzulínu).
    if (!_formKey.currentState!.validate()) return;
    final fields = <String, dynamic>{
      // Typ senzoru / název inzulínu → label (žádný free-text).
      'label': _isSensor ? _sensorLabel : _insulinName,
      'quantity': _parse(_quantityCtrl) ?? 0,
      'low_threshold': _parse(_thresholdCtrl),
    };
    if (!_isEdit) {
      fields['kind'] = _kind;
    }
    final param = _parse(_paramCtrl);
    if (_isSensor) {
      fields['days_per_item'] = param?.round();
    } else {
      fields['units_per_item'] = param;
      // Krátký/dlouhý — napojí „vydrží X dní" na spotřebu daného typu.
      fields['insulin_type'] = _insulinType;
    }
    Navigator.of(context).pop(fields);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 16, 16, 16 + bottomInset),
      child: Form(
        key: _formKey,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                _isEdit ? l10n.supplyEditTitle : l10n.supplyNewTitle,
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 16),
              // Druh — jen při vytváření (kind je po vytvoření neměnný).
              if (!_isEdit) ...[
                SegmentedButton<String>(
                  segments: [
                    ButtonSegment(
                      value: 'sensor',
                      label: Text(l10n.supplySensor),
                      icon: const Icon(Icons.sensors),
                    ),
                    ButtonSegment(
                      value: 'insulin',
                      label: Text(l10n.supplyInsulin),
                      icon: const Icon(Icons.vaccines),
                    ),
                  ],
                  selected: {_kind},
                  onSelectionChanged: (s) => setState(() {
                    _kind = s.first;
                    _applyKindDefaults();
                    _loadContext();
                  }),
                ),
                const SizedBox(height: 16),
              ],

              // ── SENZOR: výběr JEN z podporovaných (Libre 2 Plus / Dexcom
              // One+). Žádný free-text. Přednastaveno dle používaného senzoru.
              if (_isSensor) ...[
                DropdownButtonFormField<String>(
                  key: ValueKey('sensor-$_sensorLabel'),
                  initialValue:
                      _sensorOptions.contains(_sensorLabel) ? _sensorLabel : null,
                  isExpanded: true,
                  decoration: InputDecoration(
                    labelText: l10n.suppliesSensorType,
                    border: const OutlineInputBorder(),
                  ),
                  items: _sensorOptions
                      .map((s) => DropdownMenuItem(
                            value: s,
                            child: Text(s, overflow: TextOverflow.ellipsis),
                          ),)
                      .toList(),
                  onChanged: (v) => setState(() {
                    _sensorLabel = v;
                    if (v != null) _paramCtrl.text = '${_sensorDaysFor(v)}';
                  }),
                  validator: (v) =>
                      (v == null || v.isEmpty) ? l10n.suppliesSelectSensor : null,
                ),
                const SizedBox(height: 12),
              ],

              // ── INZULÍN: auto z per + typ (rapid/long) + název inzulínu.
              // Žádný custom label — název se vybírá jako v pen wizardu.
              if (!_isSensor) ...[
                // „Auto z per" — předvyplnění z existujícího pera (jen create).
                if (!_isEdit && _pens.isNotEmpty) ...[
                  DropdownButtonFormField<String>(
                    key: ValueKey('pen-$_fromPenId'),
                    initialValue: _fromPenId,
                    isExpanded: true,
                    decoration: InputDecoration(
                      labelText: l10n.suppliesPrefillFromPen,
                      border: const OutlineInputBorder(),
                      prefixIcon: const Icon(Icons.medication_outlined),
                    ),
                    items: _pens
                        .map((p) => DropdownMenuItem(
                              value: p.penId,
                              child: Text(
                                '${p.name} · '
                                '${p.insulinType == 'long' ? l10n.suppliesTypeLong : l10n.suppliesTypeRapid}',
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),)
                        .toList(),
                    onChanged: _applyPen,
                  ),
                  const SizedBox(height: 12),
                ],
                Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    l10n.insulinTypeLabel,
                    style: Theme.of(context).textTheme.labelLarge,
                  ),
                ),
                const SizedBox(height: 6),
                SegmentedButton<String>(
                  segments: [
                    ButtonSegment(
                      value: 'rapid',
                      label: Text(l10n.supplyStockTypeRapid),
                      icon: const Icon(Icons.bolt),
                    ),
                    ButtonSegment(
                      value: 'long',
                      label: Text(l10n.supplyStockTypeLong),
                      icon: const Icon(Icons.nightlight_round),
                    ),
                  ],
                  selected: {_insulinType ?? 'rapid'},
                  onSelectionChanged: (s) => setState(() {
                    _insulinType = s.first;
                    // Přepnutí typu → zahoď název, když nepatří do nového seznamu.
                    final names = _insulinType == 'long'
                        ? _kLongInsulinNames
                        : _kRapidInsulinNames;
                    if (_insulinName != null && !names.contains(_insulinName)) {
                      _insulinName = null;
                    }
                  }),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  key: ValueKey('ins-$_insulinType-$_insulinName'),
                  initialValue: _insulinName,
                  isExpanded: true,
                  decoration: InputDecoration(
                    labelText: l10n.supplyInsulin,
                    border: const OutlineInputBorder(),
                  ),
                  items: _insulinNameOptions()
                      .map((n) => DropdownMenuItem(
                            value: n,
                            child: Text(n, overflow: TextOverflow.ellipsis),
                          ),)
                      .toList(),
                  onChanged: (v) => setState(() => _insulinName = v),
                  validator: (v) =>
                      (v == null || v.isEmpty) ? l10n.suppliesSelectInsulin : null,
                ),
                const SizedBox(height: 12),
              ],

              // Počet v zásobě.
              TextFormField(
                controller: _quantityCtrl,
                decoration: InputDecoration(
                  labelText: l10n.supplyQuantity,
                  border: const OutlineInputBorder(),
                ),
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                inputFormatters: [
                  FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                ],
                validator: (v) {
                  final n = double.tryParse((v ?? '').replaceAll(',', '.'));
                  if (n == null || n < 0) return '≥ 0';
                  return null;
                },
              ),
              const SizedBox(height: 12),
              // Dní na senzor / IU na pero.
              TextFormField(
                controller: _paramCtrl,
                decoration: InputDecoration(
                  labelText: _isSensor
                      ? l10n.supplyDaysPerSensor
                      : l10n.supplyUnitsPerPen,
                  border: const OutlineInputBorder(),
                ),
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                inputFormatters: [
                  FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                ],
              ),
              const SizedBox(height: 12),
              // Práh upozornění.
              TextFormField(
                controller: _thresholdCtrl,
                decoration: InputDecoration(
                  labelText: _isSensor
                      ? l10n.supplyThresholdSensor
                      : l10n.supplyThresholdInsulinDays,
                  border: const OutlineInputBorder(),
                ),
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                inputFormatters: [
                  FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                ],
              ),
              const SizedBox(height: 20),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => Navigator.of(context).pop(),
                      child: Text(l10n.supplyCancel),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton(
                      onPressed: _submit,
                      child: Text(l10n.supplySave),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// „Doplnil jsem zásoby" (+) — kolik kusů/per uživatel přidal (default 1).
/// Vlastní StatefulWidget kvůli TextEditingController + dispose.
class _RestockDialog extends StatefulWidget {
  const _RestockDialog();

  @override
  State<_RestockDialog> createState() => _RestockDialogState();
}

class _RestockDialogState extends State<_RestockDialog> {
  final _ctrl = TextEditingController(text: '1');

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      title: Text(l10n.suppliesRestockTitle),
      content: TextField(
        controller: _ctrl,
        autofocus: true,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        inputFormatters: [
          FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
        ],
        decoration: InputDecoration(
          labelText: l10n.suppliesRestockQuestion,
          border: const OutlineInputBorder(),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(MaterialLocalizations.of(context).cancelButtonLabel),
        ),
        FilledButton(
          onPressed: () {
            final v = double.tryParse(_ctrl.text.replaceAll(',', '.'));
            Navigator.pop(context, v);
          },
          child: Text(l10n.suppliesRestockConfirm),
        ),
      ],
    );
  }
}
