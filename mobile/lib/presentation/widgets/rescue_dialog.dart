// Záznam léčby hypoglykémie — DVĚ KLEPNUTÍ.
//
// AUDIT-FIX 2026-06 v2: offline-first zápis rescue (audit §4.2) — místo
// přímého POST přes RescueService zapisujeme do Drift RescueEventDao
// (sync queue `_pushRescueEvents` záznam doručí, jakmile je síť/server).
//
// 2026-08-05 (gramová doména, migrace 0071): záznam se pořizuje z KATALOGU
// „Čím léčím hypoglykémii" a počítá se v KUSECH. Převod na gramy dělá
// aplikace (resp. server z uživatelova katalogu) — člověk v hypoglykémii
// počítá bonbony, ne gramy.
//
// ⛔ PŘI LÉČBĚ SE NEPOUČUJE. Žádná edukace, žádné varování, žádný text navíc:
// v hypoglykémii je snížená schopnost soustředit se a text nikdo nečte.
// Vysvětlení („proč hroznový cukr") patří do NASTAVENÍ a do reportu.
//
// ⛔ Gramy odsud NEVSTUPUJÍ do výpočtu doporučené dávky ani do COB.
// Viz docs/DESIGN-lecba-hypoglykemie-2026-08-05.md.
//
// 2026-08-06 (REGRESE z přepisu na „dvě klepnutí"): pole poznámky skončilo
// uvnitř sbalené sekce „Mimořádně jiná léčba" → v běžném toku nebylo vidět,
// a protože klepnutí na počet ukládá OKAMŽITĚ, nebylo poznámku kam napsat.
//
// Opraveno na výslovné přání majitele — a JEDNODUŠE:
//   „normálně nad tlačítkem uložit nech pole s poznámkou tak, jak to bylo
//    dříve — prostě buďto tam něco napíšu, nebo nenapíšu, to je celé."
// Pole poznámky je tedy VŽDY VIDITELNÉ nad tlačítky. Žádné rozbalování,
// žádná druhá nabídka po uložení — dvě cesty k jedné poznámce byla zbytečná
// složitost (první pokus o opravu je takhle udělal, majitel to vrátil).
//
// Rychlou cestu to nezdrží: kdo psát nechce, klepne na počet kusů a je hotovo.
// DVĚ KLEPNUTÍ platí dál. Formulář se z toho dělat nesmí.
library;

import 'dart:async';
import 'dart:developer' as dev;

import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// M52 / Q20 A (audit 2026-09-23): čas léčby z voleného času (bez data).
///
/// Dialog nese jen hodinu a minutu. Dřív se k nim vždy přilepilo DNEŠNÍ datum
/// ⇒ ve 00:05 zapsaná léčba z 23:55 skončila v budoucnosti (dnes 23:55).
/// Rozhodnutí majitele Q20 A: čas v budoucnosti (> teď + 2 min) se bez
/// ťukání navíc bere jako **včera**. Tolerance 2 min = hodiny telefonu a
/// zaokrouhlení na minuty. Vrací LOKÁLNÍ čas (volající převede na UTC).
DateTime casLecbyZVolby(DateTime ted, TimeOfDay zvoleno) {
  final dnes = DateTime(
    ted.year, ted.month, ted.day, zvoleno.hour, zvoleno.minute,
  );
  if (!dnes.isAfter(ted.add(const Duration(minutes: 2)))) return dnes;
  // DateTime(…, den − 1, …) správně přejde přes měsíc/rok i změnu času.
  return DateTime(
    ted.year, ted.month, ted.day - 1, zvoleno.hour, zvoleno.minute,
  );
}

/// M53: meze = server `RescueLogRequest` (routers/rescue.py): `amount` 0–100,
/// `carbs_grams` 0–999. Co server odmítne (422), by lokálně „uložené" viselo
/// ve frontě navždy ⇒ odmítá se už tady, s chybou u pole.
const double kRescueMaxKusu = 100;
const double kRescueMaxGramu = 999;

/// Chyba počtu kusů (ruční zadání), nebo `null`, když je počet v pořádku.
/// Počet musí být kladný (0 ks nedává smysl) a nejvýš [kRescueMaxKusu].
String? chybaPoctuKusuLecby(AppLocalizations l10n, String? input) {
  final count = parseLocalizedPositive(input);
  if (count == null) return neplatneCisloHlaska;
  if (count > kRescueMaxKusu) {
    return l10n.rescueErrorMaxPieces(kRescueMaxKusu.toInt());
  }
  return null;
}

/// Chyba gramů („Mimořádně jiná léčba"), nebo `null`. Prázdné pole je
/// v pořádku (= gramy neznáme); nečíselný text ⛔ už NEznamená tiše
/// „neznámé gramy", ale chybu u pole.
String? chybaGramuLecby(AppLocalizations l10n, String? input) {
  final text = input?.trim() ?? '';
  if (text.isEmpty) return null;
  final grams = parseLocalizedNumber(text, nulaPovolena: true);
  if (grams == null) return neplatneCisloHlaska;
  if (grams > kRescueMaxGramu) {
    return l10n.rescueErrorMaxGrams(kRescueMaxGramu.toInt());
  }
  return null;
}

/// M193 — RescueDialog: záznam léčby hypoglykémie.
///
/// Otevírá se z:
/// - Notifikace při CGM < 3.9 (TRIGGER A)
/// - Tlačítko „Léčba hypo" na dashboardu (TRIGGER B — vždy viditelné)
///
/// Vše je volitelné: uložit jde i prázdný záznam („jen tak") a doplnit ho
/// později v historii záznamů.
class RescueDialog extends StatefulWidget {
  final double? cgmValue; // aktuální CGM pro zobrazení v titulku

  const RescueDialog({super.key, this.cgmValue});

  /// Otevře dialog a vrátí true pokud bylo uloženo.
  static Future<bool> show(BuildContext context, {double? cgmValue}) async {
    final result = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => RescueDialog(cgmValue: cgmValue),
    );
    return result ?? false;
  }

  @override
  State<RescueDialog> createState() => _RescueDialogState();
}

/// Legacy pseudojednotky. ZŮSTÁVAJÍ platné navěky — nabídnou se, dokud si
/// uživatel katalog nenastaví, aby šlo léčbu zaznamenat i „ze studena".
///
/// ⚠️ `gramsPerUnit` je schválně `null`: gramáž si lokálně NEDOMÝŠLÍME.
/// Odhad (5 g/jednotka dle ADA 15-15) dopočítá server a označí ho jako
/// `estimated` — jedno číslo, jeden zdroj.
const _legacyItems = <RescueItem>[
  RescueItem(
    itemKey: 'kostky',
    name: 'Kostky cukru',
    unitLabel: 'kostky',
    carbType: CarbType.sucrose,
  ),
  RescueItem(
    itemKey: 'lzicky',
    name: 'Lžičky (med/džem)',
    unitLabel: 'lzicky',
    carbType: CarbType.mixed,
  ),
];

class _RescueDialogState extends State<RescueDialog> {
  /// Rychlé počty kusů. Tap = ULOŽIT (druhé klepnutí celého toku).
  static const _quickCounts = <double>[1, 2, 3, 4];

  TimeOfDay _selectedTime = TimeOfDay.now();

  List<RescueItem> _items = const [];
  RescueItem? _selected;

  /// Katalog uživatele je prázdný → nabízíme legacy pseudojednotky.
  bool _usingLegacy = false;

  /// ⭐ N5 / DK11: vlastní položky se ještě nenačetly (prázdná cache, server
  /// zatím neodpověděl / nedostupný) ⇒ u obecných položek to dialog řekne.
  bool _katalogNeznamy = false;

  /// ⭐ N5: člověk už v dialogu něco vybral ⇒ seznam se ⛔ nevymění.
  bool _uzivatelZasahl = false;
  bool _loading = true;
  bool _isSaving = false;

  /// „Mimořádně jiná léčba" — volné gramy + typ cukru (zásoba došla).
  bool _otherOpen = false;
  final _gramsController = TextEditingController();
  CarbType _otherCarbType = CarbType.other;

  /// Poznámka. JEDEN controller pro obě umístění (běžný tok i „mimořádně jiná
  /// léčba") — v jednu chvíli je vykreslené vždy jen jedno pole, takže je to
  /// pořád jedna poznámka k jednomu záznamu.
  final _noteController = TextEditingController();

  /// Ruční počet kusů, když nestačí rychlá tlačítka.
  bool _customCountOpen = false;
  final _countController = TextEditingController();

  /// M53: chyby u polí (počet kusů / gramy) — nic se neuloží, dokud platí.
  String? _countError;
  String? _gramsError;

  @override
  void initState() {
    super.initState();
    _loadCatalog();
  }

  @override
  void dispose() {
    _gramsController.dispose();
    _noteController.dispose();
    _countController.dispose();
    super.dispose();
  }

  /// Katalog se čte z LOKÁLNÍ cache (žádné čekání na síť). Refresh ze serveru
  /// běží na pozadí a nikdy neblokuje záznam.
  ///
  /// ⭐ RUN5-NAL N5 (31. 10. 2026): po doběhnutí refreshe se dialog
  /// PŘEKRESLÍ položkami ze serveru. Dřív se po přihlášení / na novém
  /// telefonu (prázdná cache) při prvním otevření ukázaly jen obecné
  /// „Kostky / Lžičky" a vlastní katalog až příště. Prázdná cache ⇒ refresh
  /// se vynutí. ⛔ Dialog na síť NEČEKÁ (obecné položky jsou hned, zápis jde
  /// vždy) a ⛔ seznam se nevymění pod rukama: jakmile člověk sám vybral
  /// položku / otevřel jiné pole, zůstává, co vidí.
  Future<void> _loadCatalog() async {
    var loaded = const <RescueItem>[];
    RescueItem? preselected;
    RescueCatalogService? catalog;
    try {
      if (getIt.isRegistered<RescueCatalogService>()) {
        catalog = getIt<RescueCatalogService>();
        loaded = await catalog.items();
        preselected = await catalog.defaultItem();
      }
    } catch (e) {
      dev.log('RescueDialog catalog load error: $e');
    }
    if (!mounted) return;
    setState(() {
      _usingLegacy = loaded.isEmpty;
      _items = loaded.isNotEmpty ? loaded : _legacyItems;
      _selected = preselected ?? _items.first;
      _loading = false;
      // DK11: prázdná cache = ještě nevíme, jestli má člověk vlastní položky.
      _katalogNeznamy = loaded.isEmpty && catalog != null;
    });
    if (catalog != null) unawaited(_obnovZeServeru(catalog, loaded.isEmpty));
  }

  /// ⭐ N5: refresh katalogu a případné překreslení. ⛔ Nikdy nehází.
  Future<void> _obnovZeServeru(
    RescueCatalogService catalog,
    bool prazdnaCache,
  ) async {
    var odpovedel = false;
    var nove = const <RescueItem>[];
    RescueItem? vychozi;
    try {
      odpovedel = await catalog.refresh(force: prazdnaCache);
      nove = await catalog.items();
      vychozi = await catalog.defaultItem();
    } catch (e) {
      dev.log('RescueDialog catalog refresh error: $e');
    }
    if (!mounted || _isSaving) return;
    setState(() {
      if (nove.isNotEmpty) _katalogNeznamy = false;
      if (nove.isEmpty && odpovedel) _katalogNeznamy = false; // server: nic
      if (_uzivatelZasahl || nove.isEmpty) return;
      String otisk(List<RescueItem> l) => [
            for (final i in l) '${i.itemKey}|${i.name}|${i.gramsPerUnit}',
          ].join(';');
      if (!_usingLegacy && otisk(nove) == otisk(_items)) return;
      final drzeny = _selected?.itemKey;
      _usingLegacy = false;
      _items = nove;
      _selected = nove.firstWhere(
        (i) => i.itemKey == drzeny,
        orElse: () => vychozi ?? nove.first,
      );
    });
  }

  /// M52: datum se dopočítá v okamžiku uložení (Q20 A — budoucnost ⇒ včera).
  /// ⛔ Mění se jen `timestamp` léčby; `createdAtLocal` (součást klíče
  /// idempotence `SyncService.klicZachrany`, V4-F1) zůstává „teď".
  DateTime _buildTimestamp() =>
      casLecbyZVolby(DateTime.now(), _selectedTime).toUtc();

  // ── ukládání ─────────────────────────────────────────────────────────────
  /// Záznam z katalogové položky: uživatel zadal POČET KUSŮ, gramy dopočítáme.
  Future<void> _saveCount(double count) {
    final item = _selected;
    if (item == null) return _save();
    // M53: dopočtené gramy nad mez serveru (např. 100 × 15 g) by server
    // odmítl ⇒ neukládat, chyba u počtu.
    final grams = _usingLegacy ? null : item.gramsFor(count);
    if (count > kRescueMaxKusu || (grams != null && grams > kRescueMaxGramu)) {
      final l10n = AppLocalizations.of(context)!;
      setState(() {
        _customCountOpen = true;
        _countError = count > kRescueMaxKusu
            ? chybaPoctuKusuLecby(l10n, count.toString())
            : l10n.rescueErrorMaxGramsTotal(kRescueMaxGramu.toInt());
      });
      return Future<void>.value();
    }
    return _save(
      unitType: item.unitLabel,
      amount: count,
      // Legacy pseudojednotku necháme dopočítat server (`estimated`), ať máme
      // jedno číslo na obou stranách.
      carbsGrams: grams,
      carbsSource: _usingLegacy ? null : item.sourceFor(count),
      carbType: _usingLegacy ? null : item.carbType.wire,
      itemKey: _usingLegacy ? null : item.itemKey,
    );
  }

  /// „Mimořádně jiná léčba": uživatel zná gramy → nejvyšší důvěra (`declared`).
  Future<void> _saveOther() {
    // M53: dřív `double.tryParse` bez mezí — −10 g i 1000 g prošly a
    // nečíselný text tiše znamenal „neznámé gramy".
    final error = chybaGramuLecby(
      AppLocalizations.of(context)!,
      _gramsController.text,
    );
    if (error != null) {
      setState(() => _gramsError = error);
      return Future<void>.value();
    }
    final grams =
        parseLocalizedNumber(_gramsController.text, nulaPovolena: true);
    return _save(
      carbsGrams: grams,
      carbsSource: grams != null ? CarbsSource.declared : null,
      carbType: _otherCarbType.wire,
    );
  }

  // AUDIT-FIX 2026-06 v2: offline-first (audit §4.2). Dříve přímý POST na
  // /api/v1/rescue/log → při výpadku sítě/serveru se záznam léčby hypo
  // nenávratně ztratil. Teď VŽDY uložíme lokálně (syncStatus 'pending')
  // a existující sync queue (_pushRescueEvents v SyncService) ho doručí.
  Future<void> _save({
    String? unitType,
    double? amount,
    double? carbsGrams,
    String? carbsSource,
    String? carbType,
    String? itemKey,
  }) async {
    if (_isSaving) return;
    setState(() => _isSaving = true);
    final l10n = AppLocalizations.of(context)!;
    // Poznámku bere JEDEN controller — je jedno, jestli ji uživatel napsal
    // v běžném toku nebo v „mimořádně jiné léčbě".
    final note = _noteController.text.trim();
    try {
      final now = DateTime.now();
      final dao = getIt<RescueEventDao>();
      await dao.insertRescue(
        RescueEventsTableCompanion.insert(
          userId: getIt<AccountScope>().userId, // P-01
          timestamp: _buildTimestamp(),
          unitType: Value(unitType),
          amount: Value(amount),
          carbsGrams: Value(carbsGrams),
          carbsSource: Value(carbsSource),
          carbType: Value(carbType),
          rescueItemKey: Value(itemKey),
          note: Value(note.isEmpty ? null : note),
          syncStatus: const Value('pending'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );

      final isOnline = getIt<ConnectivityService>().isOnline;
      if (isOnline) {
        // Fire-and-forget — okamžitý pokus o push; při selhání zůstane
        // záznam ve frontě a doručí ho další sync.
        unawaited(getIt<SyncService>().sync());
      }

      if (mounted) {
        // Potvrzení PŘEŽIJE zavření dialogu (ScaffoldMessenger je nad
        // navigátorem) — proto se v něm dá poznámka doplnit v klidu.
        // Navigátor si držíme z doby, kdy kontext ještě žil; po `pop` je
        // `this` zahozené, takže akce SnackBaru NESMÍ sáhnout na State.
        // 2026-08-06: nabídka „Přidat poznámku" v potvrzení ZRUŠENA.
        // Pole poznámky je nově vždy vidět přímo v dialogu (viz _noteSection),
        // takže druhá cesta k téže poznámce byla jen složitost navíc.
        final messenger = ScaffoldMessenger.of(context);
        messenger.showSnackBar(
          SnackBar(
            content:
                Text(isOnline ? l10n.rescueSaved : l10n.rescueSavedOffline),
            backgroundColor: isOnline ? SemanticColors.snackUspech : SemanticColors.snackOffline,
            duration: const Duration(seconds: 3),
          ),
        );
        Navigator.of(context).pop(true);
      }
    } catch (e) {
      dev.log('RescueDialog save error: $e');
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(l10n.rescueSaveError(e.toString())),
            backgroundColor: SemanticColors.snackChyba,
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _isSaving = false);
    }
  }

  // ── UI ───────────────────────────────────────────────────────────────────
  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cgm = widget.cgmValue;
    final title = cgm != null
        ? l10n.rescueTitleWithCgm(mmolUi(context, cgm)) // 🔢 N10
        : l10n.rescueTitle;

    // 🟡 K-R5-14 N-3 (3. 11. 2026): prst na dialogu (i jen přiložený, ještě
    // nepuštěný, nebo posouvání) ⇒ seznam se ⛔ už nevymění. Dřív hlídal
    // [_uzivatelZasahl] jen výběr položky / „Jiné množství" — refresh, který
    // dorazil mezi přiložením prstu a puštěním tlačítka počtu, vyměnil
    // vybranou položku a uložily by se kusy JINÉ položky, než člověk viděl.
    // Bez setState (příznak čte jen [_obnovZeServeru]).
    return Listener(
      onPointerDown: (_) => _uzivatelZasahl = true,
      child: _dialog(context, l10n, title),
    );
  }

  Widget _dialog(BuildContext context, AppLocalizations l10n, String title) {
    return AlertDialog(
      title: Row(
        children: [
          const Text('🩹', style: TextStyle(fontSize: 22)),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              title,
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
            ),
          ),
        ],
      ),
      content: SizedBox(
        width: 340,
        child: _loading
            ? const Padding(
                padding: EdgeInsets.symmetric(vertical: 28),
                child: Center(child: CircularProgressIndicator()),
              )
            : SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    _itemPicker(l10n),
                    const SizedBox(height: 14),
                    Text(
                      l10n.rescueHowMany,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    const SizedBox(height: 8),
                    _countButtons(l10n),
                    if (_customCountOpen) ...[
                      const SizedBox(height: 10),
                      _customCountRow(l10n),
                    ],
                    const SizedBox(height: 12),
                    _timeRow(l10n),
                    // Poznámka v BĚŽNÉM toku — sbalená na jeden řádek, ať se
                    // z rychlé cesty nestane formulář. Když je otevřená sekce
                    // „mimořádně jiná léčba", pole je vykreslené tam (jeden
                    // controller = jedna poznámka, nikdy dvě pole naráz).
                    if (!_otherOpen) ...[
                      const SizedBox(height: 6),
                      _noteSection(l10n),
                    ],
                    const Divider(height: 22),
                    _otherTreatment(l10n),
                    const SizedBox(height: 4),
                    TextButton(
                      onPressed: _isSaving ? null : () => _save(),
                      style: TextButton.styleFrom(
                        padding: EdgeInsets.zero,
                        minimumSize: const Size(0, 34),
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      child: Text(l10n.rescueJustRecord),
                    ),
                  ],
                ),
              ),
      ),
      actions: [
        TextButton(
          onPressed: _isSaving ? null : () => Navigator.of(context).pop(false),
          child: Text(l10n.rescueCancel),
        ),
      ],
    );
  }

  /// Výběr položky. Výchozí je PŘEDVYBRANÁ → uživatel obvykle jen ťukne počet.
  Widget _itemPicker(AppLocalizations l10n) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final item in _items)
              _chip(
                label: item.name.isEmpty ? item.unitLabel : item.name,
                selected: _selected?.itemKey == item.itemKey,
                onTap: () => setState(() {
                  _selected = item;
                  _uzivatelZasahl = true;
                }),
              ),
          ],
        ),
        // ⭐ N5 / DK11: obecné položky, protože vlastní ještě neznáme —
        // ⛔ ne tiše (zápis funguje, gramy pak odhadne server).
        if (_usingLegacy && _katalogNeznamy) ...[
          const SizedBox(height: 6),
          Text(
            l10n.run5RescueKatalogNenacten,
            key: const Key('rescue_katalog_nenacten'),
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
        if (_usingLegacy) ...[
          const SizedBox(height: 6),
          TextButton.icon(
            onPressed: _isSaving
                ? null
                : () {
                    Navigator.of(context).pop(false);
                    context.push('/rescue-items');
                  },
            icon: const Icon(Icons.tune, size: 16),
            style: TextButton.styleFrom(
              padding: EdgeInsets.zero,
              minimumSize: const Size(0, 32),
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            label: Text(l10n.rescueSetupPrompt),
          ),
        ],
      ],
    );
  }

  /// Velká tlačítka počtu kusů. **Klepnutí ULOŽÍ** — to je celé „dvě klepnutí".
  Widget _countButtons(AppLocalizations l10n) {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final count in _quickCounts)
          SizedBox(
            width: 62,
            height: 52,
            child: ElevatedButton(
              onPressed: _isSaving ? null : () => _saveCount(count),
              style: ElevatedButton.styleFrom(
                padding: EdgeInsets.zero,
                backgroundColor: SemanticColors.hypoLecbaCervena.shade700,
                foregroundColor: Colors.white,
              ),
              child: Text(
                count.toInt().toString(),
                style: const TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ),
          ),
        SizedBox(
          height: 52,
          child: OutlinedButton(
            onPressed: _isSaving
                ? null
                : () => setState(() {
                    _customCountOpen = !_customCountOpen;
                    _uzivatelZasahl = true;
                  }),
            child: Text(l10n.rescueOtherAmount),
          ),
        ),
      ],
    );
  }

  Widget _customCountRow(AppLocalizations l10n) {
    return Row(
      children: [
        Expanded(
          child: TextField(
            controller: _countController,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            onChanged: (_) {
              if (_countError != null) setState(() => _countError = null);
            },
            decoration: InputDecoration(
              labelText: l10n.rescueHowMany,
              border: const OutlineInputBorder(),
              isDense: true,
              errorText: _countError,
              errorMaxLines: 3,
            ),
          ),
        ),
        const SizedBox(width: 8),
        ElevatedButton(
          onPressed: _isSaving
              ? null
              : () {
                  // M53: stejné meze jako server; chyba u pole, nic se neuloží.
                  final error =
                      chybaPoctuKusuLecby(l10n, _countController.text);
                  if (error != null) {
                    setState(() => _countError = error);
                    return;
                  }
                  final count = parseLocalizedPositive(_countController.text);
                  if (count == null) return;
                  _saveCount(count);
                },
          child: Text(l10n.rescueSave),
        ),
      ],
    );
  }

  Widget _timeRow(AppLocalizations l10n) {
    return InkWell(
      onTap: () async {
        final picked = await showTimePicker(
          context: context,
          initialTime: _selectedTime,
        );
        if (picked != null) setState(() => _selectedTime = picked);
      },
      child: Row(
        children: [
          const Icon(Icons.access_time, size: 16),
          const SizedBox(width: 6),
          Text(
            '${l10n.rescueTimeLabel}: ${_selectedTime.format(context)}'
            // M52: čas v budoucnosti se uloží jako včera — ať to je vidět.
            '${_jeVcera() ? ' (${l10n.rescueTimeYesterday})' : ''}',
            style: const TextStyle(fontSize: 13),
          ),
          const Icon(Icons.arrow_drop_down, size: 18),
        ],
      ),
    );
  }

  /// M52: uloží se zvolený čas se včerejším datem?
  bool _jeVcera() {
    final ted = DateTime.now();
    return casLecbyZVolby(ted, _selectedTime).day != ted.day;
  }

  /// „Mimořádně jiná léčba" — volné množství v gramech + typ cukru.
  /// Sbalené, aby hlavní cesta zůstala dvě klepnutí.
  Widget _otherTreatment(AppLocalizations l10n) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        InkWell(
          onTap: () => setState(() {
            _otherOpen = !_otherOpen;
            _uzivatelZasahl = true;
          }),
          child: Row(
            children: [
              Icon(
                _otherOpen ? Icons.expand_less : Icons.expand_more,
                size: 18,
              ),
              const SizedBox(width: 4),
              Expanded(
                child: Text(
                  l10n.rescueOtherTreatment,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
        if (_otherOpen) ...[
          const SizedBox(height: 8),
          TextField(
            controller: _gramsController,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            onChanged: (_) {
              if (_gramsError != null) setState(() => _gramsError = null);
            },
            decoration: InputDecoration(
              labelText: l10n.rescueGramsTotal,
              border: const OutlineInputBorder(),
              isDense: true,
              errorText: _gramsError,
            ),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final type in CarbType.values)
                _chip(
                  label: carbTypeLabel(l10n, type),
                  selected: _otherCarbType == type,
                  onTap: () => setState(() => _otherCarbType = type),
                ),
            ],
          ),
          const SizedBox(height: 8),
          _noteField(l10n),
          const SizedBox(height: 8),
          Align(
            alignment: Alignment.centerRight,
            child: ElevatedButton(
              onPressed: _isSaving ? null : _saveOther,
              child: Text(l10n.rescueSave),
            ),
          ),
        ],
      ],
    );
  }

  /// Poznámka — VŽDY VIDITELNÉ pole nad tlačítky.
  ///
  /// 2026-08-06: dřív to byl sbalený odkaz „Přidat poznámku" a k tomu nabídka
  /// v potvrzení po uložení. Majitel to vrátil na prosté pole:
  ///   „normálně nad tlačítkem uložit nech pole s poznámkou tak, jak to bylo
  ///    dříve — prostě buďto tam něco napíšu, nebo nenapíšu, to je celé."
  /// Dvě cesty k jedné poznámce = zbytečná složitost. Pole nic nezdržuje:
  /// kdo psát nechce, prostě klepne na počet kusů a je hotovo (2 klepnutí).
  Widget _noteSection(AppLocalizations l10n) {
    return Padding(
      padding: const EdgeInsets.only(top: 4),
      child: _noteField(l10n),
    );
  }

  /// Samotné pole poznámky. Sdílí ho běžný tok i „mimořádně jiná léčba".
  Widget _noteField(AppLocalizations l10n) {
    return TextField(
      controller: _noteController,
      maxLength: 200,
      textInputAction: TextInputAction.done,
      decoration: InputDecoration(
        labelText: l10n.rescueNoteLabel,
        hintText: l10n.rescueNoteHint,
        hintStyle: const TextStyle(fontSize: 11),
        border: const OutlineInputBorder(),
        isDense: true,
        counterText: '',
      ),
    );
  }

  Widget _chip({
    required String label,
    required bool selected,
    required VoidCallback onTap,
  }) {
    return GestureDetector(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(
          color: selected ? SemanticColors.hypoLecbaCervena.shade700 : context.gb.surface2,
          border: Border.all(
            color: selected ? SemanticColors.hypoLecbaCervena.shade700 : context.gb.border2,
          ),
          borderRadius: BorderRadius.circular(16),
        ),
        child: Text(
          label,
          style: TextStyle(
            color: selected ? Colors.white : context.gb.text,
            fontWeight: selected ? FontWeight.bold : FontWeight.normal,
            fontSize: 13,
          ),
        ),
      ),
    );
  }
}

/// Nabídne doplnění poznámky k UŽ ULOŽENÉMU záznamu (akce v potvrzení).
///
/// Běží AŽ PO zavření [RescueDialog], takže je to schválně funkce mimo State:
/// `this` už v tu chvíli neexistuje. Kontext si bere z overlaye navigátoru
/// (`navigator.context` by `Navigator.of` vyhodil o patro výš).
Future<void> promptRescueNote(
  NavigatorState navigator,
  ScaffoldMessengerState messenger,
  int localId,
) async {
  final ctx = navigator.overlay?.context;
  if (ctx == null || !ctx.mounted) return;
  final l10n = AppLocalizations.of(ctx);
  if (l10n == null) return;
  try {
    final note = await showDialog<String>(
      context: ctx,
      builder: (_) => const _RescueNoteDialog(),
    );
    final trimmed = note?.trim() ?? '';
    if (trimmed.isEmpty) return;
    await attachRescueNote(localId, trimmed);
    messenger.showSnackBar(
      SnackBar(
        content: Text(l10n.rescueNoteSaved),
        duration: const Duration(seconds: 2),
      ),
    );
  } catch (e) {
    dev.log('RescueDialog note error: $e');
    messenger.showSnackBar(
      SnackBar(
        content: Text(l10n.rescueSaveError(e.toString())),
        backgroundColor: SemanticColors.snackChyba,
      ),
    );
  }
}

/// Dopíše poznámku k už uloženému záznamu léčby a postrčí sync.
///
/// ⚠️ Stav fronty se NEPŘEPÍNÁ naslepo na `pending_update`: push posílá PATCH
/// jen když řádek má `serverId`. Kdyby se `pending_update` nastavilo řádku,
/// který se ještě neodeslal (`serverId == null`), neodpovídala by mu žádná
/// větev v `_pushRescueEvents` a záznam léčby by ve frontě uvízl NAVŽDY.
/// Dokud serverId není, zůstává `pending` — POST poznámku ponese s sebou.
Future<void> attachRescueNote(int localId, String note) async {
  final dao = getIt<RescueEventDao>();
  final row = await dao.findByLocalId(localId);
  if (row == null || row.syncStatus == 'deleted') return;
  await dao.updateByLocalId(
    localId,
    RescueEventsTableCompanion(
      note: Value(note),
      syncStatus:
          Value(row.serverId != null ? 'pending_update' : row.syncStatus),
      updatedAtLocal: Value(DateTime.now()),
    ),
  );
  if (getIt<ConnectivityService>().isOnline) {
    unawaited(getIt<SyncService>().sync());
  }
}

/// Malé okno „napiš poznámku". Vrací text přes `Navigator.pop`.
class _RescueNoteDialog extends StatefulWidget {
  const _RescueNoteDialog();

  @override
  State<_RescueNoteDialog> createState() => _RescueNoteDialogState();
}

class _RescueNoteDialogState extends State<_RescueNoteDialog> {
  final _controller = TextEditingController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      title: Text(
        l10n.rescueNoteDialogTitle,
        style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
      ),
      content: TextField(
        controller: _controller,
        maxLength: 200,
        maxLines: 3,
        autofocus: true,
        decoration: InputDecoration(
          hintText: l10n.rescueNoteHint,
          hintStyle: const TextStyle(fontSize: 11),
          border: const OutlineInputBorder(),
          counterText: '',
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.rescueCancel),
        ),
        ElevatedButton(
          onPressed: () => Navigator.of(context).pop(_controller.text),
          child: Text(l10n.rescueSave),
        ),
      ],
    );
  }
}

/// Lidský popisek typu sacharidu (sdílí dialog i nastavení).
String carbTypeLabel(AppLocalizations l10n, CarbType type) {
  return switch (type) {
    CarbType.glucose => l10n.rescueCarbGlucose,
    CarbType.sucrose => l10n.rescueCarbSucrose,
    CarbType.mixed => l10n.rescueCarbMixed,
    CarbType.other => l10n.rescueCarbOther,
  };
}
