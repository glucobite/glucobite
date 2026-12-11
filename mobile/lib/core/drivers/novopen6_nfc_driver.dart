import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/core/services/pen_read_log.dart';
import 'package:mobile/core/services/user_settings_service.dart';
// AUD8-024: sdílené maskování sériových čísel (stejná funkce jako redakce
// diagnostického exportu → log a export říkají totéž).
import 'package:mobile/core/utils/log_redaction.dart';

/// M30: NovoPen 6 NFC driver — uses nvplib via Android platform channel.
///
/// All NFC protocol handling is done natively by nvplib (Apache 2.0).
/// This driver just calls the platform channel and parses the JSON result.
class NovoPen6NfcDriver extends InsulinPenDriver {
  NovoPen6NfcDriver({
    UserSettingsService? settingsService,
    this.logSource = 'other',
  }) : _settingsService = settingsService;

  static const _channel = MethodChannel('com.glucobite/novopen');
  static const _uuid = Uuid();

  final UserSettingsService? _settingsService;

  /// 🩺 Balík P: odkud se čte (`sheet` / `wizard` / `other`) — jen pro trvalý
  /// log čtení ([PenReadLog]).
  final String logSource;

  /// 🩺 Balík P: důvod posledního `cancelScan` (`cancel` / `timeout`) — aby log
  /// rozlišil zrušení uživatelem od časového limitu bez přiloženého pera.
  String? _cancelReason;

  /// 🩺 Balík P: posluchač události „pero přiloženo, běží přenos" (Kotlin →
  /// Dart `onNovoPenTransferStarted`). Statický — kanál je jeden.
  static void Function()? _transferStartedListener;

  static void _ensureHandler() {
    _channel.setMethodCallHandler((call) async {
      if (call.method == 'onNovoPenTransferStarted') {
        _transferStartedListener?.call();
      }
      return null;
    });
  }

  /// UUID namespace for deterministic idempotency keys.
  static const _uuidNamespace = '6ba7b811-9dad-11d1-80b4-00c04fd430c8';

  // M91: Removed _minDoseUnits filter — all doses are kept.
  // User can mark priming doses via isPrime toggle in UI.

  /// Last scan result for debug display.
  NovoPenScanResult? _lastScanResult;
  NovoPenScanResult? get lastScanResult => _lastScanResult;

  @override
  PenType get type => PenType.novopen6;

  /// [onTransferStarted] (🩺 Balík P) = pero přiloženo a běží přenos — volající
  /// během něj NESMÍ čtení rušit timeoutem.
  @override
  Future<List<InsulinDose>> readDoses({void Function()? onTransferStarted}) async {
    _lastScanResult = null;
    _cancelReason = null;
    final stopwatch = Stopwatch()..start();
    _ensureHandler();
    _transferStartedListener = onTransferStarted;

    try {
      debugPrint('[NovoPen6] Starting platform channel scan...');

      // NFC-SPEED 2026-07: per-pen watermark (serial → epoch ms of the newest
      // already-imported dose). Handed to the native scanner so the
      // stopCondition aborts the PHD segment transfer once it reaches doses we
      // already have (stream is newest-first) → incremental read instead of the
      // pen's full ~3-month log on every scan. Empty map (no settingsService, or
      // no known pens) → full read, the correct fallback (e.g. first scan of a
      // new pen, or the debug page which builds the driver without settings).
      final watermarks = await _loadDoseWatermarks();

      final resultJson = await _channel.invokeMethod<String>(
        'startNovoPenScan',
        <String, dynamic>{'watermarks': watermarks},
      );

      if (resultJson == null) {
        _lastScanResult = const NovoPenScanResult(
          error: 'Platform channel returned null',
        );
        await PenReadLog.append(
          source: logSource,
          outcome: 'error',
          code: 'NULL_RESULT',
          dartDurationMs: stopwatch.elapsedMilliseconds,
        );
        return [];
      }

      final json = jsonDecode(resultJson) as Map<String, dynamic>;
      final rawModel = json['model'] as String? ?? '';
      final model = rawModel.isEmpty ? 'NovoPen 6' : rawModel;
      final serial = json['serial'] as String? ?? 'unknown';
      final dosesJson = json['doses'] as List<dynamic>? ?? [];
      // 🩺 Balík P: záznamy „bez velikosti" (čas ano, jednotky ne) — DK11.
      final unknownJson = json['unknown_doses'] as List<dynamic>? ?? const [];
      final unknownSize = <PenUnknownRecord>[
        for (final u in unknownJson)
          if (u is Map && u['timestamp_ms'] is num)
            PenUnknownRecord(
              penSerial: u['pen_serial'] as String? ?? serial,
              timestamp: DateTime.fromMillisecondsSinceEpoch(
                (u['timestamp_ms'] as num).toInt(),
                isUtc: true,
              ),
            ),
      ];
      final readLog = json['read_log'];

      // AUD8-024 (2026-07-31): sérii pera NIKDY doslova do logu. Je to trvalé
      // device ID a ve zdravotním kontextu de facto PHI — a logcat i
      // diagnostický export (nově dostupný i v release) jsou sdílené artefakty.
      // V logu zůstává stabilní OTISK, takže „stejné/jiné pero" pořád poznáš.
      debugPrint('[NovoPen6] result: model=$model, '
          'serial=${maskSerial(serial)}, '
          'doses=${dosesJson.length}, unknownSize=${unknownSize.length}');

      // Look up pen config for insulin type.
      // NFC-PEN-FIX 2026-07: _lookupInsulin now returns null when the
      // scanned serial doesn't match any stored PenConfig. Dřív se v tom
      // případě dávky TIŠE označily jako ('rapid','NovoRapid') → dlouhý
      // (bazální) inzulín se importoval jako rychlý. Teď si neshodu
      // zapamatujeme přes serialMatchedConfig a caller (pen_scan_helper)
      // dávky NEIMPORTUJE jako rapid — místo toho pošle uživatele do
      // průvodce přidáním pera.
      final penConfigs = await _loadPenConfigs();
      final matchedInsulin = _lookupInsulin(penConfigs, serial);
      final serialMatchedConfig = matchedInsulin != null;
      // Fallback label jen pro naplnění nenullovatelných polí InsulinDose;
      // při serialMatchedConfig == false NENÍ důvěryhodný (viz caller).
      final ({String type, String name, String? subtype}) insulin =
          matchedInsulin ??
          (type: 'rapid', name: 'NovoRapid', subtype: null);

      // M09 (audit 2026-09-25, rozhodnutí Q7 B / K2-6): nejdřív surové
      // záznamy (pořadí z nvplib = od nejnovějšího), klíče pak pro celý sken
      // naráz — n-tý výskyt téhož pero+minuta+U dostane ROZLIŠENÝ klíč, aby
      // prostřik a dávka se stejným počtem jednotek v jedné minutě
      // nesplynuly (viz [idempotencyKeysForScan]).
      final raw = <({String penSerial, DateTime timestamp, double units})>[];
      for (final d in dosesJson) {
        final doseMap = d as Map<String, dynamic>;
        final timestampMs = (doseMap['timestamp_ms'] as num).toInt();
        final rec = (
          penSerial: doseMap['pen_serial'] as String? ?? serial,
          timestamp: DateTime.fromMillisecondsSinceEpoch(
            timestampMs,
            isUtc: true,
          ),
          units: (doseMap['units'] as num).toDouble(),
        );
        raw.add(rec);
      }
      final keys = idempotencyKeysForScan(raw);

      final allDoses = <InsulinDose>[];
      for (var i = 0; i < raw.length; i++) {
        final r = raw[i];
        allDoses.add(InsulinDose(
          amount: r.units,
          insulinType: insulin.type,
          insulinName: insulin.name,
          insulinSubtype: insulin.subtype,
          timestamp: r.timestamp,
          source: 'novopen6',
          penSerial: r.penSerial,
          idempotencyKey: keys[i],
        ),);
      }

      // M91: No filter — all doses are kept. User marks priming via isPrime.

      // M32: Collect diagnostic data from raw JSON.
      //
      // AUD8-024: tenhle blok je čistá DIAGNOSTIKA (zobrazuje ji debug
      // obrazovka) a obsahoval sérii pera a přesné časy aplikací inzulínu =
      // PHI. V RELEASE se proto staví jen neidentifikující minimum; plné
      // detaily existují výhradně v debug buildu (`kDebugMode` je
      // compile-time konstanta → v release se tahle větev ani nezkompiluje
      // do výsledného kódu, tree-shaking ji odstraní).
      final diagLines = <String>[
        'Platform: NovoPenSession (nvplib 0.2.0)',
        'Model: $model',
        'Serial: ${maskSerial(serial)}',
        'Doses: ${allDoses.length}',
        'Unknown size: ${unknownSize.length}',
      ];
      if (kDebugMode) {
        if (dosesJson.isNotEmpty) {
          final first = dosesJson.first as Map<String, dynamic>;
          final firstTs = (first['timestamp_ms'] as num).toInt();
          final firstDt =
              DateTime.fromMillisecondsSinceEpoch(firstTs, isUtc: true);
          diagLines.add('startTime (pen rel): ${json['start_time']}');
          diagLines.add('First dose raw_time: ${first['raw_dose_time']}');
          diagLines.add('First dose timestamp_ms: $firstTs');
          diagLines
              .add('First dose datetime (UTC): ${firstDt.toIso8601String()}');
        }
        // M34: Oldest/newest dose datetime
        if (allDoses.isNotEmpty) {
          final sorted = [...allDoses]
            ..sort((a, b) => a.timestamp.compareTo(b.timestamp));
          diagLines.add('Oldest dose datetime (UTC): '
              '${sorted.first.timestamp.toIso8601String()}');
          diagLines.add('Newest dose datetime (UTC): '
              '${sorted.last.timestamp.toIso8601String()}');
        }
      }

      _lastScanResult = NovoPenScanResult(
        tagType: 'nvplib ($model)',
        penId: serial,
        dosesFound: allDoses.length,
        doses: allDoses,
        // NFC-PEN-FIX 2026-07: caller pozná neznámé pero podle tohoto flagu.
        serialMatchedConfig: serialMatchedConfig,
        parseResult: allDoses.isNotEmpty
            ? '${allDoses.length} doses parsed'
            : 'No doses found',
        log: diagLines,
        model: rawModel.isEmpty ? null : rawModel,
        unknownSizeDoses: unknownSize,
      );

      await PenReadLog.append(
        source: logSource,
        outcome: 'success',
        serialMask: maskSerial(serial),
        native: readLog is Map ? readLog : null,
        dartDurationMs: stopwatch.elapsedMilliseconds,
      );

      return allDoses;
    } on PlatformException catch (e) {
      final errorMsg = '${e.code}: ${e.message}';
      debugPrint('[NovoPen6] Platform error: $errorMsg');
      _lastScanResult = NovoPenScanResult(
        error: errorMsg,
        errorCode: e.code,
        log: ['Platform channel error: $errorMsg'],
      );
      final details = e.details;
      await PenReadLog.append(
        source: logSource,
        outcome: e.code == 'SCAN_CANCELLED'
            ? (_cancelReason ?? 'cancel')
            : 'error',
        code: e.code,
        native: details is Map ? details : null,
        dartDurationMs: stopwatch.elapsedMilliseconds,
      );
      return [];
    } catch (e) {
      debugPrint('[NovoPen6] Error: $e');
      _lastScanResult = NovoPenScanResult(
        error: '$e',
        log: ['Unexpected error: $e'],
      );
      await PenReadLog.append(
        source: logSource,
        outcome: 'error',
        code: e.runtimeType.toString(),
        dartDurationMs: stopwatch.elapsedMilliseconds,
      );
      return [];
    } finally {
      if (identical(_transferStartedListener, onTransferStarted)) {
        _transferStartedListener = null;
      }
    }
  }

  /// 🩺 Balík P: z čeho poznat model pera. Pero hlásí model textem (MDS), u
  /// NovoPen 6 a Echo Plus ale nemusí být rozlišitelný ⇒ rozhoduje i krok dávek:
  /// **půljednotky umí jen Echo Plus** (NovoPen 6 dávkuje po 1 U).
  /// Vrací [PenModel.echoPlus] / [PenModel.novoPen6], nebo null (nevíme).
  static String? detectModel({String? rawModel, Iterable<double> units = const []}) {
    final raw = (rawModel ?? '').toLowerCase();
    if (raw.contains('echo')) return PenModel.echoPlus;
    for (final u in units) {
      final tenths = (u * 10).round();
      if (tenths % 10 != 0) return PenModel.echoPlus;
    }
    if (RegExp(r'novopen\s*6').hasMatch(raw)) return PenModel.novoPen6;
    return null;
  }

  /// Materiál klíče (bez UUID): `"<pero>:<čas zaokrouhlený DOLŮ na minutu>:<U>"`.
  ///
  /// ⛔ Formát NEMĚNIT — je to identita dávek uložených v DB i na serveru
  /// (`UniqueConstraint(user_id, idempotency_key)`). M91 kdysi zaokrouhlil na
  /// minutu s tvrzením „NovoPen 6 má ~1 min přesnost"; podle bajtkódu nvplib
  /// to ⛔ neplatí (pero ukládá SEKUNDY, mezi skeny se absolutní čas posouvá
  /// o sekundy — R1 bod 2). Minuta tu zůstává kvůli zpětné kompatibilitě.
  /// (M21 — letní čas / `DateTime(...)` z UTC složek — záměrně nechán, Q7.)
  static String _keyMaterial(
    String penSerial,
    DateTime timestamp,
    double units,
  ) {
    final roundedTs = DateTime(
      timestamp.year, timestamp.month, timestamp.day,
      timestamp.hour, timestamp.minute,
    );
    return '$penSerial:${roundedTs.toIso8601String()}:$units';
  }

  /// Idempotency klíč jedné dávky z pera.
  ///
  /// [occurrence] = pořadí (od nejstarší, od 1) mezi záznamy TÉHOŽ skenu se
  /// stejným pero+minuta+U. M09 (Q7 B): 1. výskyt má ⭐ STARÝ klíč (dávky
  /// naskenované před opravou se nezdvojí), 2. a další výskyt dostanou
  /// rozlišený klíč (`…#2`, `…#3`) ⇒ prostřik 2 U a dávka 2 U v jedné minutě
  /// jsou dva řádky, ne jeden.
  static String idempotencyKeyFor({
    required String penSerial,
    required DateTime timestamp,
    required double units,
    int occurrence = 1,
  }) {
    final base = _keyMaterial(penSerial, timestamp, units);
    return _uuid.v5(
      _uuidNamespace,
      occurrence <= 1 ? base : '$base#$occurrence',
    );
  }

  /// M09 (Q7 B / K2-6): klíče pro CELÝ sken naráz, ve stejném pořadí jako
  /// [doses]. Pořadí výskytu se počítá od nejstaršího záznamu, takže
  /// opakovaný sken téže paměti (všechny časy posunuté o tentýž jitter)
  /// dá stejné klíče. Deduplikace proti dřívějším skenům (včetně jitteru přes
  /// hranici minuty a přírůstkového čtení) je v `importPenScanDoses`
  /// (`pen_scan_helper.dart`) — klíč sám o sobě nerozhoduje.
  static List<String> idempotencyKeysForScan(
    List<({String penSerial, DateTime timestamp, double units})> doses,
  ) {
    final order = List<int>.generate(doses.length, (i) => i)
      ..sort((a, b) {
        final byTime = doses[a].timestamp.compareTo(doses[b].timestamp);
        return byTime != 0 ? byTime : a.compareTo(b);
      });
    final seen = <String, int>{};
    final keys = List<String>.filled(doses.length, '');
    for (final i in order) {
      final d = doses[i];
      final group = _keyMaterial(d.penSerial, d.timestamp, d.units);
      final n = (seen[group] ?? 0) + 1;
      seen[group] = n;
      keys[i] = idempotencyKeyFor(
        penSerial: d.penSerial,
        timestamp: d.timestamp,
        units: d.units,
        occurrence: n,
      );
    }
    return keys;
  }

  /// Cancel an in-progress scan.
  ///
  /// 🩺 Balík P: když už běží přenos, nativní strana NEvypne pole uprostřed —
  /// relace se zastaví mezi výměnami, korektně ukončí asociaci (RLRQ) a
  /// `readDoses` pak skončí `SCAN_CANCELLED`. [reason] = `cancel` / `timeout`
  /// (jen pro log čtení).
  Future<void> cancelScan({String reason = 'cancel'}) async {
    _cancelReason = reason;
    try {
      await _channel.invokeMethod<void>('stopNovoPenScan');
    } catch (e) {
      debugPrint('[NovoPen6] Cancel error: $e');
    }
  }

  /// Load pen configurations from UserSettingsService.
  Future<List<PenConfig>> _loadPenConfigs() async {
    if (_settingsService == null) return [];
    try {
      return await _settingsService.getPenConfigs();
    } catch (_) {
      return [];
    }
  }

  /// NFC-SPEED 2026-07: load per-pen dose watermarks (serial → epoch ms) for the
  /// incremental read. Returns an empty map when there is no settings service or
  /// on any error → the native side then does a full read (safe fallback).
  Future<Map<String, int>> _loadDoseWatermarks() async {
    final svc = _settingsService;
    if (svc == null) return const {};
    try {
      return await svc.getPenDoseWatermarks();
    } catch (_) {
      return const {};
    }
  }

  /// Look up insulin type and name for a given pen serial.
  ///
  /// NFC-PEN-FIX 2026-07: vrací `null`, když serial neodpovídá žádnému
  /// uloženému [PenConfig] (dřív se vracelo natvrdo `('rapid','NovoRapid')`,
  /// což tiše přeznačilo dlouhý/bazální inzulín na rychlý). `null` je jasný
  /// signál „neznámé pero" — caller pak dávky neimportuje jako rapid.
  ({String type, String name, String? subtype})? _lookupInsulin(
    List<PenConfig> configs,
    String? serial,
  ) {
    if (serial != null) {
      for (final c in configs) {
        if (c.penId == serial) {
          return (
            type: c.insulinType,
            name: c.name,
            subtype: c.insulinSubtype,
          );
        }
      }
    }
    return null;
  }
}

/// Pen configuration (insulin type per pen serial).
class PenConfig {
  const PenConfig({
    required this.penId,
    required this.name,
    required this.insulinType,
    this.color = 'none',
    this.insulinSubtype,
    // I11: hlídání zbývajícího inzulínu v náplni (vše lokální).
    this.cartridgeFullU,
    this.cartridgeRemainingU,
    this.lowThresholdU,
    this.cartridgeChangedAt,
    this.trackingEnabled = false,
    // I15: hlídání výměny jehly (počítadlo vpichů, vše lokální).
    this.needleInjectionCount = 0,
    this.needleChangedAt,
    this.needleMaxInjections,
    this.needleTrackingEnabled = false,
    // 🩺 Balík P: model pera (NovoPen 6 × Echo Plus), bez migrace Drift.
    this.model,
    this.modelRaw,
    // ⭐ B6: krok pera (U) — 1,0 / 0,5. null = nenastaveno (viz [krokPeraU]).
    this.doseStepU,
  });

  /// Pen serial number from NFC scan.
  final String penId;

  /// User-defined name (e.g. "Ranní bazál").
  final String name;

  /// Insulin type: 'rapid' or 'long'.
  final String insulinType;

  /// M31: Pen color: 'blue' | 'grey' | 'none'. User choice, no convention enforced.
  final String color;

  /// Sprint 6 FIX-1: Insulin subtype for IOB model parameters.
  /// 'fiasp' (DIA=240, peak=55) | 'novorapid'/'humalog'/'apidra' (DIA=300, peak=75) | 'other'
  /// Only relevant for insulinType == 'rapid'.
  final String? insulinSubtype;

  /// I11: Objem plné náplně v U (typicky 300 Penfill). null = nezadáno.
  final double? cartridgeFullU;

  /// I11: Aktuálně zbývající inzulín v U. Snižuje se po každé dávce.
  final double? cartridgeRemainingU;

  /// I11: Práh (U), pod kterým přijde upozornění (default 50 U při zapnutí).
  final double? lowThresholdU;

  /// I11: Čas poslední výměny náplně.
  final DateTime? cartridgeChangedAt;

  /// I11: true = hlídání zbývajícího inzulínu pro tohle pero zapnuto.
  final bool trackingEnabled;

  /// I15: Počet vpichů aktuální jehlou. Inkrementuje se po každé dávce.
  final int needleInjectionCount;

  /// I15: Čas poslední výměny jehly.
  final DateTime? needleChangedAt;

  /// I15: Po kolika vpiších doporučit výměnu. null → konstanta
  /// [InsulinCartridgeService.defaultNeedleMaxInjections] (4).
  final int? needleMaxInjections;

  /// I15: true = hlídání výměny jehly pro tohle pero zapnuto.
  final bool needleTrackingEnabled;

  /// 🩺 Balík P: model pera — [PenModel.novoPen6] / [PenModel.echoPlus] /
  /// null (nevíme). Nastaví průvodce / seznam per nebo sken (Echo Plus pozná
  /// podle půljednotek). ⚠️ Serverová záloha per (`PenConfigSyncService.toWire`)
  /// ho nenese — po obnově se určí znovu při dalším skenu.
  final String? model;

  /// 🩺 Balík P: model tak, jak ho pero nahlásilo (MDS), jen pro diagnostiku.
  final String? modelRaw;

  bool get isEchoPlus => model == PenModel.echoPlus;

  /// ⭐ B6 (medicínský audit 2026-10): krok pera v U, jak ho nastavil
  /// uživatel (fyzická vlastnost pera, ⛔ ne klinický parametr). `null` =
  /// nenastaveno ⇒ [krokPeraU] doplní výchozí podle modelu.
  final double? doseStepU;

  /// ⭐ B6 (NOC-OTAZKY B18): krok, který se pošle v `/suggest`
  /// (`pen_step_u`) pro řádek „Na pero". Echo Plus předvyplněno 0,5,
  /// jinak 1,0 (NovoPen 6 i neznámé pero). Uživatel ho smí změnit.
  /// ⛔ Do výpočtu dávky nevstupuje — jen zaokrouhlení ZOBRAZENÍ na serveru.
  double get krokPeraU {
    final k = doseStepU;
    if (k != null && k > 0 && k.isFinite) return k;
    return isEchoPlus ? kKrokPeraEchoPlusU : kKrokPeraVychoziU;
  }

  Map<String, dynamic> toJson() => {
        'penId': penId,
        'name': name,
        'insulinType': insulinType,
        'color': color,
        if (insulinSubtype != null) 'insulinSubtype': insulinSubtype,
        if (cartridgeFullU != null) 'cartridgeFullU': cartridgeFullU,
        if (cartridgeRemainingU != null)
          'cartridgeRemainingU': cartridgeRemainingU,
        if (lowThresholdU != null) 'lowThresholdU': lowThresholdU,
        if (cartridgeChangedAt != null)
          'cartridgeChangedAt': cartridgeChangedAt!.toIso8601String(),
        'trackingEnabled': trackingEnabled,
        'needleInjectionCount': needleInjectionCount,
        if (needleChangedAt != null)
          'needleChangedAt': needleChangedAt!.toIso8601String(),
        if (needleMaxInjections != null)
          'needleMaxInjections': needleMaxInjections,
        'needleTrackingEnabled': needleTrackingEnabled,
        if (model != null) 'model': model,
        if (modelRaw != null) 'modelRaw': modelRaw,
        if (doseStepU != null) 'doseStepU': doseStepU,
      };

  factory PenConfig.fromJson(Map<String, dynamic> json) => PenConfig(
        penId: json['penId'] as String? ?? '',
        name: json['name'] as String? ?? '',
        insulinType: json['insulinType'] as String? ?? 'rapid',
        color: json['color'] as String? ?? 'none',
        insulinSubtype: json['insulinSubtype'] as String?,
        cartridgeFullU: (json['cartridgeFullU'] as num?)?.toDouble(),
        cartridgeRemainingU: (json['cartridgeRemainingU'] as num?)?.toDouble(),
        lowThresholdU: (json['lowThresholdU'] as num?)?.toDouble(),
        cartridgeChangedAt: json['cartridgeChangedAt'] != null
            ? DateTime.tryParse(json['cartridgeChangedAt'] as String)
            : null,
        trackingEnabled: json['trackingEnabled'] as bool? ?? false,
        needleInjectionCount:
            (json['needleInjectionCount'] as num?)?.toInt() ?? 0,
        needleChangedAt: json['needleChangedAt'] != null
            ? DateTime.tryParse(json['needleChangedAt'] as String)
            : null,
        needleMaxInjections: (json['needleMaxInjections'] as num?)?.toInt(),
        needleTrackingEnabled:
            json['needleTrackingEnabled'] as bool? ?? false,
        model: PenModel.normalize(json['model'] as String?),
        modelRaw: json['modelRaw'] as String?,
        doseStepU: (json['doseStepU'] as num?)?.toDouble(),
      );

  PenConfig copyWith({
    String? penId,
    String? name,
    String? insulinType,
    String? color,
    String? insulinSubtype,
    double? cartridgeFullU,
    double? cartridgeRemainingU,
    double? lowThresholdU,
    DateTime? cartridgeChangedAt,
    bool? trackingEnabled,
    int? needleInjectionCount,
    DateTime? needleChangedAt,
    int? needleMaxInjections,
    bool? needleTrackingEnabled,
    String? model,
    String? modelRaw,
    double? doseStepU,
  }) =>
      PenConfig(
        penId: penId ?? this.penId,
        name: name ?? this.name,
        insulinType: insulinType ?? this.insulinType,
        color: color ?? this.color,
        insulinSubtype: insulinSubtype ?? this.insulinSubtype,
        cartridgeFullU: cartridgeFullU ?? this.cartridgeFullU,
        cartridgeRemainingU: cartridgeRemainingU ?? this.cartridgeRemainingU,
        lowThresholdU: lowThresholdU ?? this.lowThresholdU,
        cartridgeChangedAt: cartridgeChangedAt ?? this.cartridgeChangedAt,
        trackingEnabled: trackingEnabled ?? this.trackingEnabled,
        needleInjectionCount:
            needleInjectionCount ?? this.needleInjectionCount,
        needleChangedAt: needleChangedAt ?? this.needleChangedAt,
        needleMaxInjections: needleMaxInjections ?? this.needleMaxInjections,
        needleTrackingEnabled:
            needleTrackingEnabled ?? this.needleTrackingEnabled,
        model: model ?? this.model,
        modelRaw: modelRaw ?? this.modelRaw,
        doseStepU: doseStepU ?? this.doseStepU,
      );

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is PenConfig &&
          penId == other.penId &&
          name == other.name &&
          insulinType == other.insulinType &&
          color == other.color &&
          insulinSubtype == other.insulinSubtype &&
          cartridgeFullU == other.cartridgeFullU &&
          cartridgeRemainingU == other.cartridgeRemainingU &&
          lowThresholdU == other.lowThresholdU &&
          cartridgeChangedAt == other.cartridgeChangedAt &&
          trackingEnabled == other.trackingEnabled &&
          needleInjectionCount == other.needleInjectionCount &&
          needleChangedAt == other.needleChangedAt &&
          needleMaxInjections == other.needleMaxInjections &&
          needleTrackingEnabled == other.needleTrackingEnabled &&
          model == other.model &&
          modelRaw == other.modelRaw &&
          doseStepU == other.doseStepU;

  @override
  int get hashCode => Object.hashAll([
        penId,
        name,
        insulinType,
        color,
        insulinSubtype,
        cartridgeFullU,
        cartridgeRemainingU,
        lowThresholdU,
        cartridgeChangedAt,
        trackingEnabled,
        needleInjectionCount,
        needleChangedAt,
        needleMaxInjections,
        needleTrackingEnabled,
        model,
        modelRaw,
        doseStepU,
      ]);
}

/// ⭐ B6: výchozí krok pera bez nastavení (NovoPen 6 a neznámé pero).
const double kKrokPeraVychoziU = 1.0;

/// ⭐ B6: předvyplněný krok NovoPen Echo Plus (půljednotky).
const double kKrokPeraEchoPlusU = 0.5;

/// ⭐ B6 (NOC-OTAZKY B18): krok „výchozího pera" pro `/suggest`.
///
/// Výchozí pero = naposledy použité pero RYCHLÉHO inzulinu
/// ([posledniRychlePeroSerial] z poslední dávky), jinak první rychlé pero
/// v seznamu, jinak krok 1,0 U. ⛔ Jen výběr kroku — žádný výpočet dávky
/// (ten je na serveru, pravidlo 0.8).
double krokVychozihoPera(
  List<PenConfig> pera,
  String? posledniRychlePeroSerial,
) {
  final rychla = pera.where((p) => p.insulinType == 'rapid').toList();
  if (posledniRychlePeroSerial != null) {
    for (final p in rychla) {
      if (p.penId == posledniRychlePeroSerial) return p.krokPeraU;
    }
  }
  if (rychla.isNotEmpty) return rychla.first.krokPeraU;
  return kKrokPeraVychoziU;
}

/// 🩺 Balík P: model pera uložený v [PenConfig.model].
abstract final class PenModel {
  static const String novoPen6 = 'novopen6';
  static const String echoPlus = 'echo_plus';

  /// Jen známé hodnoty, jinak null (nevíme).
  static String? normalize(String? v) =>
      v == novoPen6 || v == echoPlus ? v : null;

  static String displayName(String? v) => switch (v) {
        echoPlus => 'NovoPen Echo Plus',
        novoPen6 => 'NovoPen 6',
        _ => 'NovoPen',
      };
}

/// 🩺 Balík P: záznam z pera S ČASEM, ale BEZ velikosti dávky (pero ji
/// nezměřilo). ⛔ Není to dávka 0 U — viz `PenUnknownDoseStore`.
class PenUnknownRecord {
  const PenUnknownRecord({required this.penSerial, required this.timestamp});

  final String penSerial;

  /// Čas záznamu (UTC).
  final DateTime timestamp;
}

/// Result of a NovoPen 6 NFC scan (for debug display).
class NovoPenScanResult {
  final String? tagType;
  final String? tagId;
  final String? penId;
  final int dosesFound;
  final List<InsulinDose> doses;
  final String? parseResult;
  final String? error;
  final String? rawFirstPacketHex;
  final List<String> log;

  /// NFC-PEN-FIX 2026-07: true = scanned serial matched a stored PenConfig,
  /// takže [doses] mají důvěryhodný insulinType/insulinName. false = neznámé
  /// pero → dávky NEIMPORTOVAT jako rapid, poslat uživatele do průvodce.
  /// null = neznámo (chybová/prázdná cesta), caller ať se chová opatrně.
  final bool? serialMatchedConfig;

  /// 🩺 Balík P: kód chyby z nativní strany (`SCAN_ERROR`, `PEN_ENDED`,
  /// `SCAN_CANCELLED`, …), null při úspěchu.
  final String? errorCode;

  /// 🩺 Balík P: model, jak ho pero nahlásilo (MDS). null = neznámý.
  final String? model;

  /// 🩺 Balík P: záznamy „bez velikosti" (DK11 — nesmí zmizet potichu).
  final List<PenUnknownRecord> unknownSizeDoses;

  const NovoPenScanResult({
    this.tagType,
    this.tagId,
    this.penId,
    this.dosesFound = 0,
    this.doses = const [],
    this.parseResult,
    this.error,
    this.rawFirstPacketHex,
    this.log = const [],
    this.serialMatchedConfig,
    this.errorCode,
    this.model,
    this.unknownSizeDoses = const [],
  });
}
