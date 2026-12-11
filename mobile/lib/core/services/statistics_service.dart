import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import 'package:mobile/data/models/statistics_models.dart';

/// Jak dopadl JEDEN dotaz na statistiky. ⭐ TŘI STAVY, ⛔ ne dva.
///
/// B2-d (2026-09-21): služba do té doby při chybě vracela `null` / `[]`,
/// tedy TOTÉŽ, co při prázdné odpovědi. Obrazovka pak ⛔ neuměla rozlišit
/// „nenačetlo se (offline, 500)" od „načetlo se, ale data nejsou" — a v obou
/// případech tvrdila „nemáte data". Táž třída chyby jako ❔ NEVÍME u záloh.
enum StatsOutcome {
  /// Server odpověděl a data jsou.
  ok,

  /// Server odpověděl, ale za období nic není (prázdný seznam, 0 měření).
  empty,

  /// ❔ Nevíme — offline, 5xx, nečitelná odpověď. ⛔ NENÍ to „nemáte data".
  failed,
}

/// Výsledek jednoho dotazu: stav + data (jen u [StatsOutcome.ok]).
@immutable
class StatsResult<T> {
  const StatsResult.ok(T this.data)
      : outcome = StatsOutcome.ok,
        failure = null;

  /// [data] smí nést i prázdnou odpověď serveru (např. prahy pacienta
  /// u CGM přehledu s 0 měřeními) — sekce se z ní nekreslí, ale popisek
  /// vedlejší sekce ji může potřebovat.
  const StatsResult.empty([this.data])
      : outcome = StatsOutcome.empty,
        failure = null;

  /// [failure] je jen pro log / diagnostiku, ⛔ ne text pro uživatele.
  const StatsResult.failed(String this.failure)
      : outcome = StatsOutcome.failed,
        data = null;

  final StatsOutcome outcome;
  final T? data;
  final String? failure;

  bool get isOk => outcome == StatsOutcome.ok;
  bool get isEmpty => outcome == StatsOutcome.empty;
  bool get isFailed => outcome == StatsOutcome.failed;

  @override
  String toString() =>
      'StatsResult<$T>($outcome${failure == null ? '' : ': $failure'})';
}

/// M148: Service for fetching statistics from backend.
///
/// ⭐ B2-d: každá metoda vrací [StatsResult] se stavem. ⛔ Nikdy nehází —
/// chyba je jeden ze tří stavů, ne výjimka, aby jedna selhaná sekce
/// nestrhla ostatní (`Future.wait` na obrazovce).
class StatisticsService {
  final Dio _dio;

  StatisticsService({required Dio dio}) : _dio = dio;

  /// ⭐ M31 (V3-C, 26. 9. 2026): horní mez `/statistics/iob-cgm-overlay`
  /// na serveru (`routers/statistics.py`: `hours ≤ 168`).
  ///
  /// 🔴 Do 26. 9. se obrazovka ptala na `dny × 24` ⇒ „Měsíc" (720 h)
  /// i „3 měsíce" (2160 h) dostaly vždy 422 a sekce hlásila „nenačetlo se"
  /// jako při výpadku serveru. Server mez vědomě NEZVEDÁ (měření: 90 dní =
  /// 26 tisíc bodů / 2,3 MB, graf vysoký 150 px je nečitelný) ⇒ appka se ptá
  /// nejvýš na 7 dní a obrazovka to ⛔ NEPOTICHU přizná popiskem.
  /// Hlídá `test_statistiky_filtry_2026_09_2x.py::test_meze_ktere_drzi_mobil`.
  static const int maxIobCgmHours = 168;

  /// ⭐ M31: horní mez `/statistics/stress-cgm` (`days ≤ 30`). 90 dní =
  /// ~43 tisíc bodů rozptylového grafu a ~3 s na serveru ⇒ nejvýš 30 dní,
  /// obrazovka píše „posledních 30 dní".
  static const int maxStressDays = 30;

  /// Společný obal: HTTP / parse chyba ⇒ [StatsOutcome.failed] s důvodem,
  /// jinak [toResult] rozhodne mezi `ok` a `empty`.
  Future<StatsResult<T>> _query<T>(
    String label,
    Future<StatsResult<T>> Function() body,
  ) async {
    try {
      return await body();
    } on DioException catch (e) {
      final code = e.response?.statusCode;
      debugPrint('[STATS] $label: ${code ?? e.type} ${e.message ?? ''}');
      return StatsResult<T>.failed(
        code != null ? 'http_$code' : e.type.name,
      );
    } catch (e) {
      debugPrint('[STATS] $label: $e');
      return StatsResult<T>.failed('parse: $e');
    }
  }

  /// Seznamy: prázdný seznam = server odpověděl, dat není ⇒ `empty`.
  Future<StatsResult<List<T>>> _list<T>(
    String label,
    String path,
    T Function(Map<String, dynamic>) fromJson, {
    Map<String, dynamic>? query,
  }) =>
      _query<List<T>>(label, () async {
        final r = await _dio.get<List<dynamic>>(path, queryParameters: query);
        final items = (r.data ?? const <dynamic>[])
            .map((j) => fromJson(j as Map<String, dynamic>))
            .toList();
        return items.isEmpty
            ? StatsResult<List<T>>.empty()
            : StatsResult<List<T>>.ok(items);
      });

  /// CGM přehled. Backend při 0 měřeních vrací samé nuly (`total_readings:
  /// 0`) s prahy pacienta — to je `empty`, ⛔ ne karta plná nul. Odpověď se
  /// i tak přibalí do `data` (prahy `tir_low`/`tir_high` pro popisek TIR
  /// trendu), jen se z ní nekreslí přehled.
  Future<StatsResult<CGMStats>> getCGMStats({int days = 14}) =>
      _query<CGMStats>('CGM stats', () async {
        final r = await _dio.get<Map<String, dynamic>>(
          '/api/v1/statistics/cgm-stats',
          queryParameters: {'days': days},
        );
        final stats = CGMStats.fromJson(r.data!);
        return stats.totalReadings > 0
            ? StatsResult<CGMStats>.ok(stats)
            : StatsResult<CGMStats>.empty(stats);
      });

  Future<StatsResult<List<DailyTIR>>> getDailyTIR({int days = 14}) =>
      _list<DailyTIR>(
        'Daily TIR',
        '/api/v1/statistics/daily-tir',
        DailyTIR.fromJson,
        query: {'days': days},
      );

  /// ⚠️ M31: [hours] se ořízne na [maxIobCgmHours] — ⛔ nikdy 422 za mezí
  /// serveru. Kdo volá s delším obdobím, MUSÍ to uživateli říct (obrazovka
  /// Statistiky píše „posledních 7 dní").
  Future<StatsResult<List<IOBCGMPoint>>> getIOBCGMOverlay({int hours = 24}) =>
      _list<IOBCGMPoint>(
        'IOB/CGM',
        '/api/v1/statistics/iob-cgm-overlay',
        IOBCGMPoint.fromJson,
        query: {'hours': hours.clamp(1, maxIobCgmHours)},
      );

  /// ⚠️ M31: [days] se ořízne na [maxStressDays] (viz [getIOBCGMOverlay]).
  Future<StatsResult<List<StressCGMPoint>>> getStressCGM({int days = 7}) =>
      _list<StressCGMPoint>(
        'Stress/CGM',
        '/api/v1/statistics/stress-cgm',
        StressCGMPoint.fromJson,
        query: {'days': days.clamp(1, maxStressDays)},
      );

  /// Sprint 12: average rapid dose per meal category.
  /// Bez kategorií = server odpověděl, spárované dávky nejsou ⇒ `empty`.
  Future<StatsResult<MealDoseStats>> getMealDoseStats({int days = 30}) =>
      _query<MealDoseStats>('Meal dose stats', () async {
        final r = await _dio.get<Map<String, dynamic>>(
          '/api/v1/statistics/meal-dose-stats',
          queryParameters: {'days': days},
        );
        final stats = MealDoseStats.fromJson(r.data!);
        return stats.categories.isEmpty
            ? const StatsResult<MealDoseStats>.empty()
            : StatsResult<MealDoseStats>.ok(stats);
      });

  /// M153: Get ISF estimates per time block.
  Future<StatsResult<List<Map<String, dynamic>>>> getISFEstimates() =>
      _list<Map<String, dynamic>>(
        'ISF',
        '/api/v1/statistics/isf-estimates',
        (j) => j,
      );
}
