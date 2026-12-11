import 'dart:convert';

import 'package:dio/dio.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/nutrition_values.dart';

/// Výsledek `POST /meals/import` (i `dry_run`).
class VysledekImportu {
  const VysledekImportu({required this.dryRun, required this.polozky});

  factory VysledekImportu.zeServeru(Object? raw) {
    if (raw is! Map) {
      throw const ChybaSouboruKatalogu('server_invalid');
    }
    final items = raw['items'];
    if (items is! List) throw const ChybaSouboruKatalogu('server_invalid');
    return VysledekImportu(
      dryRun: raw['dry_run'] == true,
      polozky: items
          .whereType<Map>()
          .map((m) => VysledekPolozky.zeServeru(Map<String, dynamic>.from(m)))
          .toList(),
    );
  }

  final bool dryRun;
  final List<VysledekPolozky> polozky;
}

/// ⭐ T2-C (T1-34, O5 A): klient pro import / export katalogu a denní
/// výživu. Kontrakt: `docs/tester1/zaznamy/T2-B.md`.
///
/// Chyby celého požadavku převádí na [ChybaSouboruKatalogu] s kódem serveru
/// (`payload_too_large`, `json_invalid`, `format_invalid`, `unknown_field`,
/// `version_unsupported`, `too_many_items`) nebo telefonním
/// (`rate_limited`, `offline`, `server_old` = server endpoint nezná,
/// `server_error`). ⛔ Nic se nepolyká jako „hotovo".
/// ⭐ U5-2: `source` importu — soubor / schránka (výchozí).
const String kZdrojImportu = 'import';

/// ⭐ U5-2: `source` importu — návrh AI asistenta (`?source=ai`).
const String kZdrojImportuAi = 'ai';

class MealCatalogApiClient {
  MealCatalogApiClient({required Dio dio}) : _dio = dio;

  final Dio _dio;

  static const String importPath = '/api/v1/meals/import';
  static const String exportPath = '/api/v1/meals/export';
  static const String vyzivaDnePath = '/api/v1/statistics/nutrition/day';

  /// Import (nebo jen kontrola při [dryRun]). [doplnit] = indexy položek
  /// v [soubor], u kterých se u duplicity doplní jen prázdná pole.
  ///
  /// ⭐ U5-2: [zdroj] = původ položek (`import` = soubor / schránka, `ai` =
  /// návrh AI asistenta ⇒ server U5-1 uloží `meals.source='ai'`). Query
  /// `source` se posílá JEN když není `import` (server bez U5-1 ho ignoruje
  /// ⇒ uloží `import`).
  Future<VysledekImportu> importovat(
    Map<String, Object?> soubor, {
    required bool dryRun,
    List<int> doplnit = const [],
    String zdroj = kZdrojImportu,
  }) async {
    final telo = jsonEncode(soubor);
    if (utf8.encode(telo).length > kMaxBajtu) {
      throw const ChybaSouboruKatalogu('payload_too_large');
    }
    try {
      final r = await _dio.post<Object?>(
        importPath,
        data: telo,
        queryParameters: <String, Object?>{
          'dry_run': dryRun ? 'true' : 'false',
          if (doplnit.isNotEmpty) 'fill_empty': doplnit,
          if (zdroj != kZdrojImportu) 'source': zdroj,
        },
        options: Options(
          contentType: Headers.jsonContentType,
          listFormat: ListFormat.multi,
        ),
      );
      return VysledekImportu.zeServeru(r.data);
    } on DioException catch (e) {
      throw _chyba(e);
    }
  }

  /// Export katalogu (formát v1) jako JSON text připravený k uložení.
  Future<String> exportovat() async {
    try {
      final r = await _dio.get<Object?>(exportPath);
      final data = r.data;
      if (data is! Map || data['format'] != kFormatKatalogu) {
        throw const ChybaSouboruKatalogu('server_invalid');
      }
      return const JsonEncoder.withIndent('  ').convert(data);
    } on DioException catch (e) {
      throw _chyba(e);
    }
  }

  /// Denní souhrn výživy (den v zóně pacienta). Hodí výjimku při chybě —
  /// volající pak dopočítá z lokálních snímků (⛔ ne nuly).
  Future<VyzivaDne> vyzivaDne(DateTime den) async {
    final r = await _dio.get<Object?>(
      vyzivaDnePath,
      queryParameters: <String, Object?>{'date': datumProServer(den)},
    );
    return VyzivaDne.zeServeru(r.data, den);
  }

  static ChybaSouboruKatalogu _chyba(DioException e) {
    final kod = e.response?.statusCode;
    if (kod == null) return const ChybaSouboruKatalogu('offline');
    if (kod == 413) return const ChybaSouboruKatalogu('payload_too_large');
    if (kod == 429) return const ChybaSouboruKatalogu('rate_limited');
    if (kod == 404 || kod == 405) {
      return const ChybaSouboruKatalogu('server_old');
    }
    if (kod == 422) {
      final data = e.response?.data;
      final serverKod = data is Map && data['error'] is String
          ? data['error'] as String
          : 'format_invalid';
      return ChybaSouboruKatalogu(serverKod);
    }
    return ChybaSouboruKatalogu('server_error', detail: '$kod');
  }
}
