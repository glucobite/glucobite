import 'dart:async';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:flutter_zxing/flutter_zxing.dart';
import 'package:get_it/get_it.dart';
import 'package:permission_handler/permission_handler.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/food_cache_dao.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// ⭐ FOOD06 / Q10 A (V2b-M2): výsledek hledání potraviny podle čárového kódu.
class PotravinaPodleKodu {
  const PotravinaPodleKodu({
    required this.food,
    this.ulozenoDne,
    this.serverNenasel = false,
    this.offline = false,
    this.pretizeno = false,
  });

  /// Nalezená potravina, `null` = nenalezeno.
  final PublicFood? food;

  /// Hodnota je z lokální cache telefonu ⇒ datum uložení (karta ukáže
  /// „uloženo dne …"). `null` = čerstvá odpověď serveru.
  final DateTime? ulozenoDne;

  /// Telefon byl online, server ale výrobek nenašel (404) ⇒ [food] je
  /// z telefonu (když tam je).
  final bool serverNenasel;

  /// Server se nedal zeptat (bez signálu nebo chyba sítě).
  final bool offline;

  /// ⭐ U7-1 (15. 10. 2026): server odpověděl 503 `off_rate_limited` —
  /// databáze výrobků (Open Food Facts) je teď přetížená. ⛔ To NENÍ
  /// „nenalezeno". Zároveň platí [offline] (server výrobek neověřil), aby se
  /// ostatní volající chovali jako u výpadku sítě; skener ale ukáže vlastní
  /// větu „zkuste za minutu, nebo zadejte ručně".
  final bool pretizeno;
}

/// Řádek lokální cache → [PublicFood].
PublicFood potravinaZCache(PublicFoodCacheRow r) => PublicFood(
      id: r.serverId,
      barcode: r.barcode,
      name: r.name,
      nameCz: r.nameCz,
      brand: r.brand,
      carbsPer100g: r.carbsPer100g,
      fatPer100g: r.fatPer100g,
      proteinPer100g: r.proteinPer100g,
      energyKcalPer100g: r.energyKcalPer100g,
      fiberPer100g: r.fiberPer100g, // T2-C (T1-11)
      servingSizeG: r.servingSizeG,
      servingDescription: r.servingDescription,
      source: r.source,
      confidence: r.confidence,
      category: r.category,
    );

/// [PublicFood] → řádek lokální cache. `cachedAt` = teď, aby „uloženo dne"
/// odpovídalo poslední odpovědi serveru (i při přepisu existujícího řádku).
PublicFoodsCacheTableCompanion potravinaDoCache(
  PublicFood food, {
  DateTime? ted,
}) =>
    PublicFoodsCacheTableCompanion.insert(
      serverId: Value(food.id),
      barcode: Value(food.barcode),
      name: food.name,
      nameCz: Value(food.nameCz),
      brand: Value(food.brand),
      carbsPer100g: Value(food.carbsPer100g),
      fatPer100g: Value(food.fatPer100g),
      proteinPer100g: Value(food.proteinPer100g),
      energyKcalPer100g: Value(food.energyKcalPer100g),
      // T2-C (T1-11): vláknina se dřív do cache nezapsala (sloupec chyběl).
      fiberPer100g: Value(food.fiberPer100g),
      servingSizeG: Value(food.servingSizeG),
      servingDescription: Value(food.servingDescription),
      source: food.source,
      confidence: Value(food.confidence),
      category: Value(food.category),
      cachedAt: Value(ted ?? DateTime.now()),
    );

/// ⭐ FOOD06 / Q10 A (V2b-M2): najdi potravinu podle čárového kódu.
///
/// Rozhodnutí majitele Q10 A: **se signálem se telefon VŽDY zeptá serveru**
/// (a přepíše lokální cache), **bez signálu** použije uloženou hodnotu
/// s datem „uloženo dne …". Dřív se při nálezu v cache server vůbec
/// nevolal — i online, i když byl řádek slitý s jiným výrobkem (C17).
/// Server (V2b-B) přes `GET /foods/barcode` slitý řádek nikdy nevrátí
/// (stáhne ho znovu), takže odpověď serveru je vždy ta správná.
///
/// - online + server našel ⇒ serverová hodnota, cache se přepíše;
/// - online + server 404 ⇒ hodnota z telefonu s datem (a vysvětlením),
///   jinak nenalezeno;
/// - online + chyba sítě ⇒ jako offline;
/// - offline ⇒ hodnota z telefonu s datem, jinak nenalezeno.
///
/// Závislosti jsou funkce, aby šlo testovat bez GetIt / Dio / Drift.
Future<PotravinaPodleKodu> najdiPotravinuPodleKodu({
  required String barcode,
  required bool online,
  required Future<PublicFood?> Function(String barcode) zeServeru,
  required Future<PublicFoodCacheRow?> Function(String barcode) zTelefonu,
  required Future<void> Function(PublicFood food) ulozDoTelefonu,
}) async {
  Future<PotravinaPodleKodu> zCache({
    required bool serverNenasel,
    required bool offline,
    bool pretizeno = false,
  }) async {
    final row = await zTelefonu(barcode);
    return PotravinaPodleKodu(
      food: row == null ? null : potravinaZCache(row),
      ulozenoDne: row?.cachedAt,
      serverNenasel: serverNenasel && row != null,
      offline: offline,
      pretizeno: pretizeno,
    );
  }

  if (!online) return zCache(serverNenasel: false, offline: true);

  final PublicFood? zeSite;
  try {
    zeSite = await zeServeru(barcode);
  } on DioException catch (e) {
    if (jePretizeniDatabazeVyrobku(e)) {
      // ⭐ U7-1: databáze výrobků je přetížená (503) ⇒ hodnota z telefonu,
      // když tam je; jinak skener řekne „zkuste za minutu / zadejte ručně".
      debugPrint('[U7-1] databáze výrobků přetížená ($barcode)');
      return zCache(serverNenasel: false, offline: true, pretizeno: true);
    }
    debugPrint('[FOOD06] server nedostupný ($barcode): ${e.type}');
    return zCache(serverNenasel: false, offline: true);
  }

  if (zeSite == null) return zCache(serverNenasel: true, offline: false);

  // V2b-Z2 (C17, pojistka): `GET /foods/barcode` slitý řádek podle kontraktu
  // V2b-B nevrací. Kdyby přesto přišel s `needs_refresh: true`, ⛔ nepřebírat
  // ho do cache ani na kartu — jako by ho server nenašel.
  if (zeSite.needsRefresh) {
    return zCache(serverNenasel: true, offline: false);
  }

  try {
    await ulozDoTelefonu(zeSite);
  } catch (e) {
    // Cache je jen záloha pro offline — chyba zápisu nesmí schovat
    // čerstvou odpověď serveru.
    debugPrint('[FOOD06] cache se neuložila ($barcode): $e');
  }
  return PotravinaPodleKodu(food: zeSite);
}

/// ⭐ U7-1 (15. 10. 2026): věta pro sken, který nevrátil potravinu.
/// Pořadí: přetížená databáze výrobků (503) → bez spojení → nenalezeno.
String textNenalezenehoKodu(
  AppLocalizations l10n,
  PotravinaPodleKodu vysledek,
  String barcode,
) {
  if (vysledek.pretizeno) return l10n.barcodeDatabaseBusy;
  if (vysledek.offline) return l10n.barcodeOfflineNotCached(barcode);
  return l10n.barcodeNotFound(barcode);
}

/// ⭐ RUN4-ZX (E5, 31. 10. 2026): kód ze skeneru ZXing → řetězec, který jde
/// dál do hledání potraviny.
///
/// ⛔ Kód se předává **DOSLOVA** — žádné ořezání mezer, doplnění / ubrání
/// úvodních nul ani jiná normalizace. Přesně tak to dělal dřívější skener
/// (`mobile_scanner` / ML Kit: `capture.barcodes.firstOrNull?.rawValue`).
/// Sken EAN je vstup dávky (EAN → potravina → sacharidy) ⇒ tichá změna
/// řetězce = změna vstupu (pravidlo majitele). Neplatné čtení nebo chybějící
/// text = `null` (jako dřív `rawValue == null`).
String? kodZeSkenu({required bool platny, required String? text}) {
  if (!platny) return null;
  return text;
}

/// ⭐ RUN4-ZX / DK11: je chyba startu kamery odepřený přístup (oprávnění)?
///
/// Plugin `camera` hlásí `CameraException` s kódem `CameraAccessDenied`,
/// `CameraAccessDeniedWithoutPrompt`, `CameraAccessRestricted` (iOS) apod.
/// Typ se tu nekontroluje (nepřímá závislost) — stačí text výjimky.
bool jeOdeprenaKamera(Object? chyba) {
  if (chyba == null) return false;
  final t = chyba.toString().toLowerCase();
  return t.contains('cameraaccessdenied') ||
      t.contains('cameraaccessrestricted') ||
      t.contains('permission');
}

/// ⭐ RUN4-ZX / DK11: věta, proč skener nejede. `chyba == null` = telefon
/// kameru nenabídl / nespustila se včas (plugin v tom případě nic nehlásí).
String popisChybyKamery(AppLocalizations l10n, Object? chyba) {
  if (chyba == null) return l10n.barcodeCameraUnavailable;
  if (jeOdeprenaKamera(chyba)) return l10n.barcodeCameraDenied;
  return l10n.barcodeCameraError('$chyba');
}

/// M306b: Barcode scanner page — scan EAN/UPC → lookup food → NutritionCard.
class BarcodeScannerPage extends StatefulWidget {
  const BarcodeScannerPage({super.key});

  @override
  State<BarcodeScannerPage> createState() => _BarcodeScannerPageState();
}

class _BarcodeScannerPageState extends State<BarcodeScannerPage> {
  /// ⭐ RUN4-ZX / DK11: jak dlouho se čeká na start kamery. `ReaderWidget`
  /// při telefonu bez kamery nic nehlásí (jen se točí „načítání") ⇒ po
  /// téhle době řekneme proč. Když kamera naskočí později (třeba uživatel
  /// dlouho odpovídal na dotaz na oprávnění), hláška zase zmizí.
  static const _limitStartuKamery = Duration(seconds: 15);

  bool _processing = false;
  String? _lastBarcode;

  /// Kamera ohlásila start (úspěch i chybu) přes `onControllerCreated`.
  bool _kameraOhlasena = false;

  /// Kamera nejede ⇒ text pro uživatele (DK11), `null` = vše v pořádku.
  String? _chybaKamery;
  bool _kameraOdeprena = false;
  Timer? _hlidacStartu;

  @override
  void initState() {
    super.initState();
    _hlidacStartu = Timer(_limitStartuKamery, () {
      if (!mounted || _kameraOhlasena) return;
      final l10n = AppLocalizations.of(context)!;
      debugPrint('[RUN4-ZX] kamera se do ${_limitStartuKamery.inSeconds} s '
          'nespustila');
      setState(() => _chybaKamery = popisChybyKamery(l10n, null));
    });
  }

  @override
  void dispose() {
    _hlidacStartu?.cancel();
    super.dispose();
  }

  /// `ReaderWidget.onControllerCreated(controller, chyba)`: úspěch =
  /// controller != null, chyba startu = controller == null + výjimka.
  void _onKamera(Object? controller, Exception? chyba) {
    if (!mounted) return;
    final l10n = AppLocalizations.of(context)!;
    _kameraOhlasena = true;
    _hlidacStartu?.cancel();
    if (controller != null && chyba == null) {
      if (_chybaKamery != null) setState(() => _chybaKamery = null);
      return;
    }
    debugPrint('[RUN4-ZX] kamera se nespustila: $chyba');
    setState(() {
      _kameraOdeprena = jeOdeprenaKamera(chyba);
      _chybaKamery = popisChybyKamery(l10n, chyba);
    });
  }

  Future<void> _onScan(Code code) async {
    if (_processing) return;
    final barcode = kodZeSkenu(platny: code.isValid, text: code.text);
    if (barcode == null || barcode == _lastBarcode) return;
    final l10n = AppLocalizations.of(context)!;

    setState(() {
      _processing = true;
      _lastBarcode = barcode;
    });

    try {
      // ⭐ FOOD06 / Q10 A: se signálem vždy server (+ přepis cache),
      // bez signálu cache s datem „uloženo dne …".
      final cacheDao = GetIt.instance<FoodCacheDao>();
      final api = GetIt.instance<FoodApiClient>();
      final vysledek = await najdiPotravinuPodleKodu(
        barcode: barcode,
        online: GetIt.instance<ConnectivityService>().isOnline,
        zeServeru: api.lookupBarcode,
        zTelefonu: cacheDao.getByBarcode,
        ulozDoTelefonu: (f) => cacheDao.upsert(potravinaDoCache(f)),
      );
      final food = vysledek.food;

      if (!mounted) return;

      if (food != null) {
        // RUN4-ZX: ZXing kameru při kartě nezastavuje (dřív
        // `_controller.stop()`); další čtení zahodí `_processing`, které
        // drží `true`, dokud je karta otevřená.
        // 2026-09-23: karta vrací [NutritionCardResult] (co se zapsalo).
        // Skener ho jen pošle nahoru — dávku nabídne QuickAdd
        // (`offerBolusAfterFoodDbRecord`), který má ŽIVÝ context. Dřív tu
        // bylo `Navigator.pop(context, food)` ve chvíli, kdy karta s dávkou
        // právě vznikala → pop zavřel JI, ne skener, a dávka zmizela.
        final result = await NutritionCard.show(
          context,
          food,
          ulozenoDne: vysledek.ulozenoDne,
          serverNenasel: vysledek.serverNenasel,
        );
        if (mounted) {
          if (result != null) {
            Navigator.pop(context, result);
          } else {
            // Resume scanning
            _lastBarcode = null;
          }
        }
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            // FOOD06: bez signálu říct, že se hledalo jen v telefonu.
            // U7-1: přetížená databáze výrobků ⛔ není „nenalezeno".
            content: Text(textNenalezenehoKodu(l10n, vysledek, barcode)),
            duration: vysledek.pretizeno
                ? const Duration(seconds: 8)
                : const Duration(milliseconds: 4000),
            action: SnackBarAction(
              label: l10n.barcodeEnterManually,
              // PAD 10. 9. 2026 (app_error_log #330, 1.3.1+6, samsung SM-S948B):
              // `_TypeError: Null check operator used on a null value`
              //   #0 State.context (framework.dart:959)
              //   #1 _BarcodeScannerPageState._onDetect.<anonymous closure>
              //
              // SnackBar PREZIJE obrazovku, ktera ho ukazala. Kdyz uzivatel
              // mezitim odejde (zpet / Navigator.pop vys), je State uz
              // disposed -> getter `State.context` dela `_element!` na null
              // a spadne to DRIV, nez se vubec dojde k `Navigator.pop`.
              //
              // Proto se tady NESMI sahnout na `context` bez `mounted`.
              // ZAMERNE se nic nedela misto toho: SnackBar uz je nerelevantni,
              // uzivatel tu obrazovku opustil sam.
              onPressed: () {
                if (!mounted) return;
                Navigator.pop(context);
              },
            ),
          ),
        );
        // Allow scanning a different barcode after 2s
        await Future.delayed(const Duration(seconds: 2));
        _lastBarcode = null;
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.nutritionError('$e'))),
        );
      }
    } finally {
      if (mounted) setState(() => _processing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final chybaKamery = _chybaKamery;
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.barcodeTitle),
      ),
      body: Stack(
        children: [
          // ⭐ RUN4-ZX: ZXing (zxing-cpp). Stejně jako dřív ML Kit: zadní
          // kamera, všechny formáty (`Format.any`), celý snímek
          // (`cropPercent: 0`). Svítilna = vestavěné tlačítko widgetu (dřív
          // ikona v liště). Galerie / přepnutí kamery ⛔ (dřív nebyly).
          ReaderWidget(
            onScan: _onScan,
            onControllerCreated: _onKamera,
            codeFormat: Format.any,
            // lensDirection: výchozí = zadní kamera (jako dřív).
            cropPercent: 0,
            tryHarder: true,
            showScannerOverlay: false,
            showGallery: false,
            showToggleCamera: false,
            showFlashlight: true,
            actionButtonsAlignment: Alignment.topCenter,
            actionButtonsPadding: const EdgeInsets.all(16),
          ),
          // Overlay frame
          Center(
            child: IgnorePointer(
              child: Container(
                width: 260,
                height: 160,
                decoration: BoxDecoration(
                  border: Border.all(color: SemanticColors.naKamereRamecek, width: 2),
                  borderRadius: BorderRadius.circular(12),
                ),
              ),
            ),
          ),
          // Loading indicator
          if (_processing)
            Center(
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(20),
                  child: Column(mainAxisSize: MainAxisSize.min, children: [
                    const CircularProgressIndicator(),
                    const SizedBox(height: 12),
                    Text(l10n.barcodeSearching),
                  ],),
                ),
              ),
            ),
          // Bottom hint
          Positioned(
            bottom: 40,
            left: 0,
            right: 0,
            child: IgnorePointer(
              child: Text(
                l10n.barcodeHint,
                textAlign: TextAlign.center,
                style: TextStyle(color: SemanticColors.naKamere.withValues(alpha: 0.8), fontSize: 14),
              ),
            ),
          ),
          // ⭐ RUN4-ZX / DK11: kamera nejede ⇒ říct proč a nabídnout ruční
          // zadání (stejná akce jako „Zadat ručně" u nenalezeného kódu).
          if (chybaKamery != null)
            Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.no_photography_outlined, size: 40),
                        const SizedBox(height: 12),
                        Text(chybaKamery, textAlign: TextAlign.center),
                        const SizedBox(height: 16),
                        Wrap(
                          alignment: WrapAlignment.center,
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            if (_kameraOdeprena)
                              OutlinedButton(
                                onPressed: () => openAppSettings(),
                                child: Text(l10n.barcodeOpenSettings),
                              ),
                            FilledButton(
                              onPressed: () {
                                if (!mounted) return;
                                Navigator.pop(context);
                              },
                              child: Text(l10n.barcodeEnterManually),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
