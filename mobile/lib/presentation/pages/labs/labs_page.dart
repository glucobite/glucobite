// Karta pacienta / Labs (Fáze B foundation).
//
// Dvě záložky:
//  • Hodnoty   — strukturované lab hodnoty seskupené per marker (HbA1c, lipidy,
//                ledviny…). Zadání přes formulář s výběrem markeru z katalogu
//                (předvyplní jednotku + referenční rozmezí ze serveru).
//  • Dokumenty — archiv nahraných zpráv od doktora (foto/PDF). Upload přes
//                fotoaparát/galerii; server je drží ŠIFROVANĚ. Stažení = share.
//
// Data ze serveru (LabsRepository → /api/v1/labs); server-authoritative, žádná
// lokální Drift cache. Consent UI zatím není — u zadávání ukazujeme DISCLAIMER
// (citlivá data, používají se k analýze a se souhlasem k vylepšení; konzultuj
// s lékařem). Stringy zatím většinou hardcoded CZ — přeložená je jen hlavička
// obrazovky (titul, záložky, FAB; klíče `labs…` v ARB).
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
// image_picker i share_plus re-exportují XFile (z cross_file) — hide u
// image_pickeru, ať je XFile jednoznačně ze share_plus (používáme ho jen pro Share).
import 'package:image_picker/image_picker.dart' hide XFile;
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/repositories/labs_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/labs/nejnovejsi_hba1c.dart'; // U14 / E5

/// Disclaimer u citlivých zdravotních dat (plný consent flow přijde později).
const String _kLabsDisclaimer =
    'Citlivá zdravotní data. Používají se k analýze v aplikaci a — s vaším '
    'souhlasem — k vylepšení modelu. Nenahrazují konzultaci s lékařem.';

const Map<String, String> _kDocKindLabels = {
  'lab_report': 'Laboratorní zpráva',
  'discharge': 'Propouštěcí zpráva',
  'imaging': 'Snímek / zobrazení',
  'other': 'Jiný dokument',
};

class LabsPage extends StatefulWidget {
  const LabsPage({super.key});

  @override
  State<LabsPage> createState() => _LabsPageState();
}

class _LabsPageState extends State<LabsPage>
    with SingleTickerProviderStateMixin {
  final LabsRepository _repo = getIt<LabsRepository>();

  late final TabController _tabController;

  bool _loading = true;
  String? _error;
  List<Map<String, dynamic>> _catalog = const [];
  List<Map<String, dynamic>> _results = const [];
  List<Map<String, dynamic>> _documents = const [];

  /// ⭐ U14 / E5: nejnovější HbA1c z Pacientského profilu (`hba1c_readings`).
  Hba1cRow? _hba1cProfil;
  bool _hba1cProfilChyba = false;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this)
      ..addListener(() {
        // Přepnutí záložky → překreslit FAB (jiná akce/popisek).
        if (mounted) setState(() {});
      });
    _loadAll();
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------------- loading
  Future<void> _loadAll() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final catalog = await _repo.catalog();
      final results = await _repo.listResults();
      final documents = await _repo.listDocuments();
      await _nactiHba1cZProfilu();
      if (!mounted) return;
      setState(() {
        _catalog = catalog;
        _results = results;
        _documents = documents;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Nepodařilo se načíst data. Zkontrolujte připojení.';
        _loading = false;
      });
    }
  }

  /// ⭐ U14 / E5: HbA1c z profilu (telefon, synchronizovaný s `/api/v1/hba1c/`).
  /// ⛔ Chyba nesmí shodit Kartu pacienta — jen se řekne (DK11).
  Future<void> _nactiHba1cZProfilu() async {
    try {
      final row = getIt.isRegistered<Hba1cDao>()
          ? await getIt<Hba1cDao>().getLatest()
          : null;
      _hba1cProfil = row;
      _hba1cProfilChyba = !getIt.isRegistered<Hba1cDao>();
    } catch (_) {
      _hba1cProfil = null;
      _hba1cProfilChyba = true;
    }
  }

  Future<void> _reloadResults() async {
    try {
      await _nactiHba1cZProfilu();
      final results = await _repo.listResults();
      if (!mounted) return;
      setState(() => _results = results);
    } catch (_) {
      _snack('Nepodařilo se načíst hodnoty.');
    }
  }

  Future<void> _reloadDocuments() async {
    try {
      final docs = await _repo.listDocuments();
      if (!mounted) return;
      setState(() => _documents = docs);
    } catch (_) {
      _snack('Nepodařilo se načíst dokumenty.');
    }
  }

  void _snack(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }

  // ---- catalog lookup ----
  Map<String, dynamic>? _markerFor(String code) {
    for (final m in _catalog) {
      if (m['code'] == code) return m;
    }
    return null;
  }

  String _labelFor(String code) =>
      (_markerFor(code)?['label'] as String?) ?? code;

  // ------------------------------------------------------------------ build
  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.labsTitle),
        bottom: TabBar(
          controller: _tabController,
          tabs: [
            Tab(text: l10n.labsTabValues),
            Tab(text: l10n.labsTabDocuments),
          ],
        ),
      ),
      floatingActionButton: _loading || _error != null
          ? null
          : FloatingActionButton.extended(
              onPressed: _tabController.index == 0
                  ? _openValueForm
                  : _openUploadSheet,
              icon: Icon(
                  _tabController.index == 0 ? Icons.add : Icons.upload_file,),
              label: Text(_tabController.index == 0
                  ? l10n.labsAddValue
                  : l10n.labsUploadDocument,),
            ),
      body: _buildBody(),
    );
  }

  Widget _buildBody() {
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
              onPressed: _loadAll,
              child: const Text('Zkusit znovu'),
            ),
          ),
        ],
      );
    }
    return TabBarView(
      controller: _tabController,
      children: [
        _buildValuesTab(),
        _buildDocumentsTab(),
      ],
    );
  }

  // ------------------------------------------------------------ VALUES tab
  Widget _buildValuesTab() {
    // Seskup hodnoty per marker (test_code), pořadí dle katalogu, neznámé na konec.
    final byCode = <String, List<Map<String, dynamic>>>{};
    for (final r in _results) {
      final code = (r['test_code'] as String?) ?? '';
      byCode.putIfAbsent(code, () => []).add(r);
    }
    final orderedCodes = <String>[
      for (final m in _catalog)
        if (byCode.containsKey(m['code'])) m['code'] as String,
      for (final code in byCode.keys)
        if (_markerFor(code) == null) code,
    ];

    return RefreshIndicator(
      onRefresh: _reloadResults,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 96),
        children: [
          _disclaimerBanner(),
          const SizedBox(height: 8),
          // ⭐ U14 / E5 (B15): nejnovější HbA1c z obou úložišť.
          NejnovejsiHba1cKarta(
            hba1c: nejnovejsiHba1c(labs: _results, profil: _hba1cProfil),
            profilNedostupny: _hba1cProfilChyba,
          ),
          const SizedBox(height: 8),
          if (orderedCodes.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 48),
              child: Text(
                'Zatím žádné hodnoty. Přidejte první přes tlačítko níže.',
                textAlign: TextAlign.center,
                style: TextStyle(color: Theme.of(context).hintColor),
              ),
            )
          else
            for (final code in orderedCodes)
              _MarkerCard(
                label: _labelFor(code),
                values: byCode[code]!,
                onDelete: (id) => _deleteResult(id),
                onEdit: (row) => _openValueForm(existing: row),
              ),
        ],
      ),
    );
  }

  Widget _disclaimerBanner() {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: theme.colorScheme.secondaryContainer.withValues(alpha: 0.5),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline,
              size: 18, color: theme.colorScheme.onSecondaryContainer,),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              _kLabsDisclaimer,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSecondaryContainer,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _deleteResult(int id) async {
    try {
      await _repo.deleteResult(id);
      await _reloadResults();
    } catch (_) {
      _snack('Smazání se nezdařilo.');
    }
  }

  Future<void> _openValueForm({Map<String, dynamic>? existing}) async {
    if (_catalog.isEmpty) {
      _snack('Katalog markerů se nenačetl.');
      return;
    }
    final fields = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _ValueForm(catalog: _catalog, existing: existing),
    );
    if (fields == null) return;
    try {
      if (existing == null) {
        await _repo.createResult(fields);
      } else {
        await _repo.updateResult(existing['id'] as int, fields);
      }
      await _reloadResults();
    } catch (e) {
      // E8 (2026-08): dřív se polykal důvod a uživatel viděl jen „Uložení se
      // nezdařilo." — u odmítnuté hodnoty (mimo rozsah markeru) tak nevěděl,
      // CO opravit. Backend posílá českou hlášku v těle odpovědi.
      _snack(describeApiError(e, fallback: 'Uložení se nezdařilo.'));
    }
  }

  // --------------------------------------------------------- DOCUMENTS tab
  Widget _buildDocumentsTab() {
    return RefreshIndicator(
      onRefresh: _reloadDocuments,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 96),
        children: [
          _disclaimerBanner(),
          const SizedBox(height: 8),
          if (_documents.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 48),
              child: Text(
                'Zatím žádné dokumenty. Nahrajte zprávu od lékaře (foto/PDF).',
                textAlign: TextAlign.center,
                style: TextStyle(color: Theme.of(context).hintColor),
              ),
            )
          else
            for (final d in _documents)
              _DocumentCard(
                data: d,
                onOpen: () => _downloadAndShare(d),
                onDelete: () => _deleteDocument(d['id'] as int),
              ),
        ],
      ),
    );
  }

  Future<void> _deleteDocument(int id) async {
    try {
      await _repo.deleteDocument(id);
      await _reloadDocuments();
    } catch (_) {
      _snack('Smazání se nezdařilo.');
    }
  }

  Future<void> _downloadAndShare(Map<String, dynamic> doc) async {
    final id = doc['id'] as int;
    final name = ((doc['original_name'] as String?) ?? 'dokument').trim();
    try {
      final bytes = await _repo.downloadDocument(id);
      final dir = await getTemporaryDirectory();
      final safe = name.replaceAll(RegExp(r'[^\w.\-]'), '_');
      final path = p.join(dir.path, safe.isEmpty ? 'dokument' : safe);
      await File(path).writeAsBytes(bytes, flush: true);
      await Share.shareXFiles([XFile(path)], subject: name);
    } catch (_) {
      _snack('Nepodařilo se stáhnout dokument.');
    }
  }

  Future<void> _openUploadSheet() async {
    final choice = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      builder: (_) => const _UploadSheet(),
    );
    if (choice == null) return;
    await _pickAndUpload(
      source: choice['source'] as String,
      kind: choice['kind'] as String,
      takenAt: choice['taken_at'] as String?,
    );
  }

  Future<void> _pickAndUpload({
    required String source,
    required String kind,
    String? takenAt,
  }) async {
    try {
      final picker = ImagePicker();
      final picked = await picker.pickImage(
        source: source == 'camera' ? ImageSource.camera : ImageSource.gallery,
        imageQuality: 85,
        maxWidth: 2200,
      );
      if (picked == null) return; // uživatel zrušil
      _snack('Nahrávám dokument…');
      await _repo.uploadDocument(
        filePath: picked.path,
        kind: kind,
        takenAt: takenAt,
      );
      await _reloadDocuments();
      _snack('Dokument nahrán.');
    } catch (e) {
      // E8: důvod odmítnutí (příliš velký soubor, nepodporovaný typ) přijde
      // ze serveru česky — nepolykej ho.
      _snack(describeApiError(e, fallback: 'Nahrání se nezdařilo.'));
    }
  }
}

// ─────────────────────────────────────────────────────────────── VALUE card
/// Karta jednoho markeru se seznamem jeho hodnot v čase (nejnovější první).
class _MarkerCard extends StatelessWidget {
  const _MarkerCard({
    required this.label,
    required this.values,
    required this.onDelete,
    required this.onEdit,
  });

  final String label;
  final List<Map<String, dynamic>> values;
  final void Function(int id) onDelete;
  final void Function(Map<String, dynamic> row) onEdit;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      shape:
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 10, 6, 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              label,
              style: theme.textTheme.titleMedium
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            for (final v in values) _valueRow(context, v),
          ],
        ),
      ),
    );
  }

  Widget _valueRow(BuildContext context, Map<String, dynamic> v) {
    final theme = Theme.of(context);
    final value = (v['value'] as num?)?.toDouble();
    final unit = (v['unit'] as String?) ?? '';
    final refLow = (v['ref_low'] as num?)?.toDouble();
    final refHigh = (v['ref_high'] as num?)?.toDouble();
    final date = _fmtDate(v['taken_at'] as String?);
    final note = (v['note'] as String?)?.trim();

    final outOfRange = value != null &&
        ((refLow != null && value < refLow) ||
            (refHigh != null && value > refHigh));
    final valueColor =
        outOfRange ? theme.colorScheme.error : theme.colorScheme.onSurface;

    // 🔢 N10 dotažení: desetinná čárka podle jazyka (jen zobrazení).
    final refTextRaw = _refText(refLow, refHigh, unit);
    final refText =
        refTextRaw == null ? null : desetinnaCarkaVTextuUi(context, refTextRaw);

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Text(
                      value == null ? '—' : desetinnaCarkaVTextuUi(context, _fmtNum(value)),
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                        color: valueColor,
                      ),
                    ),
                    const SizedBox(width: 4),
                    Text(unit, style: theme.textTheme.bodySmall),
                    if (outOfRange) ...[
                      const SizedBox(width: 6),
                      Icon(Icons.warning_amber_rounded,
                          size: 15, color: theme.colorScheme.error,),
                    ],
                  ],
                ),
                Text(
                  refText == null ? date : '$date · ref $refText',
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.hintColor),
                ),
                if (note != null && note.isNotEmpty)
                  Text(note,
                      style: theme.textTheme.bodySmall
                          ?.copyWith(fontStyle: FontStyle.italic),),
              ],
            ),
          ),
          IconButton(
            visualDensity: VisualDensity.compact,
            onPressed: () => onEdit(v),
            icon: const Icon(Icons.edit_outlined, size: 18),
            tooltip: 'Upravit',
          ),
          IconButton(
            visualDensity: VisualDensity.compact,
            onPressed: () => onDelete(v['id'] as int),
            icon: const Icon(Icons.delete_outline, size: 18),
            tooltip: 'Smazat',
          ),
        ],
      ),
    );
  }

  static String? _refText(double? low, double? high, String unit) {
    if (low != null && high != null) return '${_fmtNum(low)}–${_fmtNum(high)}';
    if (high != null) return '≤ ${_fmtNum(high)}';
    if (low != null) return '≥ ${_fmtNum(low)}';
    return null;
  }
}

// ──────────────────────────────────────────────────────────── DOCUMENT card
class _DocumentCard extends StatelessWidget {
  const _DocumentCard({
    required this.data,
    required this.onOpen,
    required this.onDelete,
  });

  final Map<String, dynamic> data;
  final VoidCallback onOpen;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final name = (data['original_name'] as String?) ?? 'dokument';
    final kind = (data['kind'] as String?) ?? 'other';
    final ctype = (data['content_type'] as String?) ?? '';
    final date = _fmtDateOnly(data['taken_at'] as String?) ??
        _fmtDate(data['uploaded_at'] as String?);
    final size = (data['size_bytes'] as num?)?.toInt();

    final isPdf = ctype.contains('pdf') || name.toLowerCase().endsWith('.pdf');
    final icon = isPdf ? Icons.picture_as_pdf_outlined : Icons.image_outlined;

    final subParts = <String>[
      _kDocKindLabels[kind] ?? kind,
      date,
      if (size != null) desetinnaCarkaVTextuUi(context, _fmtBytes(size)),
    ];

    return Card(
      shape:
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: ListTile(
        leading: Icon(icon, color: theme.colorScheme.primary),
        title: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis),
        subtitle: Text(subParts.join(' · ')),
        trailing: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            IconButton(
              onPressed: onOpen,
              icon: const Icon(Icons.download_outlined),
              tooltip: 'Otevřít / stáhnout',
            ),
            IconButton(
              onPressed: onDelete,
              icon: const Icon(Icons.delete_outline),
              tooltip: 'Smazat',
            ),
          ],
        ),
        onTap: onOpen,
      ),
    );
  }
}

// ──────────────────────────────────────────────────────────── VALUE form
/// HR03 (audit 2026-09-23, minimum bez migrace): referenční meze platí jen
/// pro jednotku, ke které byly zadané (katalog / uložený záznam / ručně).
/// Změní-li uživatel jednotku (HbA1c 48 mmol/mol → 6,5 %), staré meze 20–42
/// by u „6,5 %" ukázaly „pod normou" ⇒ meze se vyprázdní. Vrací `true`, když
/// je třeba meze smazat. Porovnání bez ohledu na velikost písmen a mezery.
bool mezeNeplatiProJednotku(String? jednotkaMezi, String novaJednotka) {
  if (jednotkaMezi == null) return false; // meze nejsou / nevíme k čemu patří
  String norm(String u) => u.trim().toLowerCase().replaceAll(' ', '');
  return norm(jednotkaMezi) != norm(novaJednotka);
}

/// Formulář přidat/upravit lab hodnotu — vrací field mapu pro API.
class _ValueForm extends StatefulWidget {
  const _ValueForm({required this.catalog, this.existing});

  final List<Map<String, dynamic>> catalog;
  final Map<String, dynamic>? existing;

  @override
  State<_ValueForm> createState() => _ValueFormState();
}

class _ValueFormState extends State<_ValueForm> {
  final _formKey = GlobalKey<FormState>();
  String? _code;
  final _valueCtrl = TextEditingController();
  final _unitCtrl = TextEditingController();
  final _refLowCtrl = TextEditingController();
  final _refHighCtrl = TextEditingController();
  final _noteCtrl = TextEditingController();
  DateTime _takenAt = DateTime.now();

  /// HR03: jednotka, ke které patří aktuálně vyplněné meze (`null` = žádné).
  String? _jednotkaMezi;

  /// 🔢 N10 kolo 2: předvyplněná čísla už převedená na čárku (cs / sk)?
  bool _lokalizovano = false;

  String _ui(String text) =>
      _lokalizovano ? desetinnaCarkaVTextuUi(context, text) : text;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // 🔢 N10 kolo 2: předvyplněné číslo s čárkou podle jazyka (cs / sk). V
    // `initState` jazyk z kontextu číst nejde ⇒ jednou tady. ⛔ Jen zobrazení —
    // ukládání čte čárku i tečku (`replaceAll(',', '.')`), hodnota stejná.
    if (_lokalizovano) return;
    _lokalizovano = true;
    for (final c in [_valueCtrl, _refLowCtrl, _refHighCtrl]) {
      c.text = _ui(c.text);
    }
  }

  bool get _isEdit => widget.existing != null;

  /// HR03: změna jednotky ⇒ meze z jiné jednotky pryč (uživatel je může
  /// zadat znovu, pak patří k nové jednotce).
  void _onUnitChanged(String unit) {
    if (_refLowCtrl.text.isEmpty && _refHighCtrl.text.isEmpty) {
      _jednotkaMezi = null;
      return;
    }
    if (!mezeNeplatiProJednotku(_jednotkaMezi, unit)) return;
    setState(() {
      _refLowCtrl.clear();
      _refHighCtrl.clear();
      _jednotkaMezi = null;
    });
  }

  /// HR03: ručně zadané meze patří k jednotce, která je právě vyplněná.
  void _onRefChanged(String _) {
    _jednotkaMezi = _unitCtrl.text.trim();
  }

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    if (e != null) {
      _code = e['test_code'] as String?;
      _valueCtrl.text = _fmtNumOrEmpty((e['value'] as num?)?.toDouble());
      _unitCtrl.text = (e['unit'] as String?) ?? '';
      _refLowCtrl.text = _fmtNumOrEmpty((e['ref_low'] as num?)?.toDouble());
      _refHighCtrl.text = _fmtNumOrEmpty((e['ref_high'] as num?)?.toDouble());
      _jednotkaMezi = _unitCtrl.text.trim();
      _noteCtrl.text = (e['note'] as String?) ?? '';
      final parsed = DateTime.tryParse((e['taken_at'] as String?) ?? '');
      if (parsed != null) _takenAt = parsed.toLocal();
    } else if (widget.catalog.isNotEmpty) {
      _applyMarker(widget.catalog.first['code'] as String);
    }
  }

  void _applyMarker(String code) {
    _code = code;
    final m = widget.catalog.firstWhere(
      (e) => e['code'] == code,
      orElse: () => const {},
    );
    _unitCtrl.text = (m['unit'] as String?) ?? '';
    _refLowCtrl.text = _ui(_fmtNumOrEmpty((m['ref_low'] as num?)?.toDouble()));
    _refHighCtrl.text = _ui(_fmtNumOrEmpty((m['ref_high'] as num?)?.toDouble()));
    // HR03: meze z katalogu patří k jednotce z katalogu (změna markeru tedy
    // vždy nahradí jednotku I meze najednou — nikdy nezůstanou cizí meze).
    _jednotkaMezi = _unitCtrl.text.trim();
  }

  @override
  void dispose() {
    _valueCtrl.dispose();
    _unitCtrl.dispose();
    _refLowCtrl.dispose();
    _refHighCtrl.dispose();
    _noteCtrl.dispose();
    super.dispose();
  }

  double? _parse(TextEditingController c) {
    final t = c.text.trim();
    if (t.isEmpty) return null;
    return double.tryParse(t.replaceAll(',', '.'));
  }

  Future<void> _pickDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _takenAt,
      firstDate: DateTime(2000),
      lastDate: DateTime.now(),
    );
    if (picked != null) setState(() => _takenAt = picked);
  }

  void _submit() {
    if (!_formKey.currentState!.validate()) return;
    if (_code == null || _code!.isEmpty) return;
    // taken_at jako tz-aware ISO (poledne UTC → nezmění kalendářní datum napříč
    // časovými pásmy). Server vyžaduje AwareDatetime.
    final takenIso =
        DateTime.utc(_takenAt.year, _takenAt.month, _takenAt.day, 12)
            .toIso8601String();
    final fields = <String, dynamic>{
      'test_code': _code,
      'value': _parse(_valueCtrl),
      'unit': _unitCtrl.text.trim(),
      'ref_low': _parse(_refLowCtrl),
      'ref_high': _parse(_refHighCtrl),
      'taken_at': takenIso,
      'note': _noteCtrl.text.trim().isEmpty ? null : _noteCtrl.text.trim(),
      if (!_isEdit) 'source': 'manual',
    };
    Navigator.of(context).pop(fields);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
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
                _isEdit ? 'Upravit hodnotu' : 'Nová lab hodnota',
                style: theme.textTheme.titleLarge,
              ),
              const SizedBox(height: 8),
              // Disclaimer u zadávání citlivých dat.
              Text(
                _kLabsDisclaimer,
                style: theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
              ),
              const SizedBox(height: 16),
              DropdownButtonFormField<String>(
                initialValue: _code,
                isExpanded: true,
                decoration: const InputDecoration(
                  labelText: 'Marker',
                  border: OutlineInputBorder(),
                ),
                items: [
                  for (final m in widget.catalog)
                    DropdownMenuItem<String>(
                      value: m['code'] as String,
                      child: Text(
                        (m['label'] as String?) ?? (m['code'] as String),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  // Editace hodnoty s markerem MIMO katalog (rozšiřitelný
                  // test_code) — přidej jeho položku, ať dropdown neselže na
                  // „value nemá právě jednu položku".
                  if (_code != null &&
                      !widget.catalog.any((m) => m['code'] == _code))
                    DropdownMenuItem<String>(
                      value: _code,
                      child: Text(_code!, overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: _isEdit
                    ? null // marker u editace neměníme (drž historii konzistentní)
                    : (v) {
                        if (v != null) setState(() => _applyMarker(v));
                      },
                validator: (v) =>
                    (v == null || v.isEmpty) ? 'Vyberte marker' : null,
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    flex: 2,
                    child: TextFormField(
                      controller: _valueCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Hodnota',
                        border: OutlineInputBorder(),
                      ),
                      keyboardType:
                          const TextInputType.numberWithOptions(decimal: true),
                      inputFormatters: [
                        FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                      ],
                      validator: (v) {
                        final n =
                            double.tryParse((v ?? '').replaceAll(',', '.'));
                        if (n == null) return 'Zadejte číslo';
                        return null;
                      },
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: TextFormField(
                      controller: _unitCtrl,
                      onChanged: _onUnitChanged,
                      decoration: const InputDecoration(
                        labelText: 'Jednotka',
                        border: OutlineInputBorder(),
                      ),
                      validator: (v) =>
                          (v == null || v.trim().isEmpty) ? '—' : null,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: TextFormField(
                      controller: _refLowCtrl,
                      onChanged: _onRefChanged,
                      decoration: const InputDecoration(
                        labelText: 'Ref. dolní',
                        border: OutlineInputBorder(),
                      ),
                      keyboardType:
                          const TextInputType.numberWithOptions(decimal: true),
                      inputFormatters: [
                        FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                      ],
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: TextFormField(
                      controller: _refHighCtrl,
                      onChanged: _onRefChanged,
                      decoration: const InputDecoration(
                        labelText: 'Ref. horní',
                        border: OutlineInputBorder(),
                      ),
                      keyboardType:
                          const TextInputType.numberWithOptions(decimal: true),
                      inputFormatters: [
                        FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              InkWell(
                onTap: _pickDate,
                child: InputDecorator(
                  decoration: const InputDecoration(
                    labelText: 'Datum odběru',
                    border: OutlineInputBorder(),
                  ),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(_fmtDateOnlyFromDate(_takenAt)),
                      const Icon(Icons.calendar_today_outlined, size: 18),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _noteCtrl,
                decoration: const InputDecoration(
                  labelText: 'Poznámka (volitelné)',
                  border: OutlineInputBorder(),
                ),
                maxLines: 2,
              ),
              const SizedBox(height: 20),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => Navigator.of(context).pop(),
                      child: const Text('Zrušit'),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton(
                      onPressed: _submit,
                      child: const Text('Uložit'),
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

// ──────────────────────────────────────────────────────────── UPLOAD sheet
/// Sběr voleb pro upload dokumentu (druh + datum + zdroj foto). Vrací mapu
/// {source: 'camera'|'gallery', kind, taken_at?}; samotný picker + upload
/// běží v [_LabsPageState._pickAndUpload].
class _UploadSheet extends StatefulWidget {
  const _UploadSheet();

  @override
  State<_UploadSheet> createState() => _UploadSheetState();
}

class _UploadSheetState extends State<_UploadSheet> {
  String _kind = 'lab_report';
  DateTime? _takenAt;

  Future<void> _pickDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _takenAt ?? DateTime.now(),
      firstDate: DateTime(2000),
      lastDate: DateTime.now(),
    );
    if (picked != null) setState(() => _takenAt = picked);
  }

  void _pop(String source) {
    Navigator.of(context).pop(<String, dynamic>{
      'source': source,
      'kind': _kind,
      'taken_at': _takenAt == null ? null : _fmtDateOnlyFromDate(_takenAt!, iso: true),
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 16, 16, 16 + bottomInset),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Nahrát dokument', style: theme.textTheme.titleLarge),
          const SizedBox(height: 8),
          Text(
            _kLabsDisclaimer,
            style: theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            initialValue: _kind,
            decoration: const InputDecoration(
              labelText: 'Druh dokumentu',
              border: OutlineInputBorder(),
            ),
            items: [
              for (final e in _kDocKindLabels.entries)
                DropdownMenuItem<String>(value: e.key, child: Text(e.value)),
            ],
            onChanged: (v) => setState(() => _kind = v ?? 'other'),
          ),
          const SizedBox(height: 12),
          InkWell(
            onTap: _pickDate,
            child: InputDecorator(
              decoration: const InputDecoration(
                labelText: 'Datum dokumentu (volitelné)',
                border: OutlineInputBorder(),
              ),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(_takenAt == null
                      ? 'Nezadáno'
                      : _fmtDateOnlyFromDate(_takenAt!),),
                  const Icon(Icons.calendar_today_outlined, size: 18),
                ],
              ),
            ),
          ),
          const SizedBox(height: 20),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => _pop('camera'),
                  icon: const Icon(Icons.photo_camera_outlined),
                  label: const Text('Vyfotit'),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: FilledButton.icon(
                  onPressed: () => _pop('gallery'),
                  icon: const Icon(Icons.photo_library_outlined),
                  label: const Text('Z galerie'),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            'PDF lze nahrát přes výběr z galerie (podporuje-li ji zařízení).',
            style: theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
          ),
        ],
      ),
    );
  }
}

// ────────────────────────────────────────────────────────────── formatters
String _fmtNum(double v) {
  if (v == v.roundToDouble()) return v.toStringAsFixed(0);
  final s = v.toStringAsFixed(2);
  return s.endsWith('0') ? s.substring(0, s.length - 1) : s;
}

String _fmtNumOrEmpty(double? v) => v == null ? '' : _fmtNum(v);

/// ISO datetime string → 'd.M.yyyy' (lokální čas). Prázdné → '—'.
String _fmtDate(String? iso) {
  if (iso == null || iso.isEmpty) return '—';
  final d = DateTime.tryParse(iso);
  if (d == null) return '—';
  final l = d.toLocal();
  return '${l.day}.${l.month}.${l.year}';
}

/// 'YYYY-MM-DD' (nebo ISO) → 'd.M.yyyy'; null/prázdné → null.
String? _fmtDateOnly(String? raw) {
  if (raw == null || raw.isEmpty) return null;
  final d = DateTime.tryParse(raw);
  if (d == null) return null;
  return '${d.day}.${d.month}.${d.year}';
}

/// DateTime → 'd.M.yyyy' (default) nebo ISO 'YYYY-MM-DD' (iso:true).
String _fmtDateOnlyFromDate(DateTime d, {bool iso = false}) {
  if (iso) {
    final mm = d.month.toString().padLeft(2, '0');
    final dd = d.day.toString().padLeft(2, '0');
    return '${d.year}-$mm-$dd';
  }
  return '${d.day}.${d.month}.${d.year}';
}

String _fmtBytes(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(0)} kB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}
