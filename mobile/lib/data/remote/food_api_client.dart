import 'package:dio/dio.dart';

/// ⭐ U7-1 (15. 10. 2026): strojový kód, kterým server u `GET /foods/barcode`
/// říká „vlastní omezovač Open Food Facts je plný, zkuste za minutu" (503).
/// Kontrakt s `backend/services/food_lookup_service.py` (`OFF_RATE_LIMITED`)
/// hlídá `backend/tests/test_u7_omezovac_skenu_2026_10_15.py`.
const String kKodPretizeniDatabazeVyrobku = 'off_rate_limited';

/// ⭐ U7-1b (majitel 15. 10. 2026): Open Food Facts SÁM neodpověděl
/// (přetížení / výpadek) ⇒ 503 `off_unavailable`. Pro člověka totéž jako
/// [kKodPretizeniDatabazeVyrobku] — výrobek může existovat, jen se teď nedá
/// ověřit (DK11: ⛔ ne „nenalezeno").
const String kKodNedostupnostiDatabazeVyrobku = 'off_unavailable';

bool _jeKodPretizeni(Object? kod) =>
    kod == kKodPretizeniDatabazeVyrobku ||
    kod == kKodNedostupnostiDatabazeVyrobku;

/// ⭐ U7-1: je chyba skenu „databáze výrobků je teď přetížená"?
///
/// Po drátě jde `{"error": "off_rate_limited", …, "status_code": 503}`
/// (globální handler `backend/main.py` rozbalí dict s `error`). Pro jistotu
/// i holý FastAPI tvar `{"detail": {"error": …}}`. Jiná 503 (restart,
/// nginx) ⛔ není přetížení databáze ⇒ `false` (chová se jako dřív).
bool jePretizeniDatabazeVyrobku(DioException e) {
  final odpoved = e.response;
  if (odpoved?.statusCode != 503) return false;
  final data = odpoved?.data;
  if (data is! Map) return false;
  if (_jeKodPretizeni(data['error'])) return true;
  final detail = data['detail'];
  return detail is Map && _jeKodPretizeni(detail['error']);
}

/// M306a: Food database API client (OFF/USDA proxy + local cache).
class FoodApiClient {
  FoodApiClient({required this.dio});
  final Dio dio;
  static const _base = '/api/v1/foods';

  /// Lookup food by EAN/UPC barcode.
  ///
  /// `null` = 404 (výrobek nenalezen). 503 `off_rate_limited` (U7-1) a jiné
  /// chyby se propouštějí jako [DioException] — rozliší je
  /// [jePretizeniDatabazeVyrobku].
  Future<PublicFood?> lookupBarcode(String barcode) async {
    try {
      final r = await dio.get<Map<String, dynamic>>(
        '$_base/barcode/$barcode',
        options: Options(receiveTimeout: const Duration(seconds: 15)),
      );
      return PublicFood.fromJson(r.data!);
    } on DioException catch (e) {
      if (e.response?.statusCode == 404) return null;
      rethrow;
    }
  }

  /// Search foods by name (hybrid: cache + OFF API).
  Future<FoodSearchResult> searchFoods(String query, {int limit = 20}) async {
    final r = await dio.get<Map<String, dynamic>>(
      '$_base/search',
      queryParameters: {'q': query, 'limit': limit},
      options: Options(receiveTimeout: const Duration(seconds: 15)),
    );
    return FoodSearchResult.fromJson(r.data!);
  }

  /// Get food detail by ID.
  Future<PublicFood> getFoodDetail(int id) async {
    final r = await dio.get<Map<String, dynamic>>('$_base/$id');
    return PublicFood.fromJson(r.data!);
  }
}

/// A food item from the public food database.
class PublicFood {
  final int? id;
  final String? barcode;
  final String name;
  final String? nameCz;
  final String? brand;
  final double? carbsPer100g;
  final double? fatPer100g;
  final double? proteinPer100g;
  final double? energyKcalPer100g;
  final double? fiberPer100g;
  final double? sugarPer100g;
  final double? servingSizeG;
  final String? servingDescription;
  final String source;
  final String? sourceId;
  final String confidence;
  final String? category;

  /// ⭐ NUT01 / D005 (kontrakt V2b-B, `carbs_include_fiber`): `true` =
  /// sacharidy VČETNĚ vlákniny (USDA). `null` = nevíme (OFF, seed, starší
  /// server, lokální cache) — ⛔ neznamená „bez vlákniny".
  final bool? carbsIncludeFiber;

  /// Hotový český text upozornění ze serveru (`carbs_note`), nebo `null`.
  final String? carbsNote;

  /// ⭐ C17 / FOOD06 (kontrakt V2b-B, `needs_refresh`): řádek je podezřelý ze
  /// slití nebo označený k novému stažení ⇒ ⛔ nepřebírat jeho sacharidy do
  /// lokální cache; ověřit přes `GET /foods/barcode/{barcode}`.
  final bool needsRefresh;

  const PublicFood({
    this.id,
    this.barcode,
    required this.name,
    this.nameCz,
    this.brand,
    this.carbsPer100g,
    this.fatPer100g,
    this.proteinPer100g,
    this.energyKcalPer100g,
    this.fiberPer100g,
    this.sugarPer100g,
    this.servingSizeG,
    this.servingDescription,
    this.source = 'off',
    this.sourceId,
    this.confidence = 'C',
    this.category,
    this.carbsIncludeFiber,
    this.carbsNote,
    this.needsRefresh = false,
  });

  /// Calculate carbs for a given portion in grams.
  double? carbsForPortion(double grams) =>
      carbsPer100g != null ? (carbsPer100g! * grams / 100) : null;

  /// Calculate all macros for a given portion.
  Map<String, double?> macrosForPortion(double grams) => {
        'carbs': carbsPer100g != null ? carbsPer100g! * grams / 100 : null,
        'fat': fatPer100g != null ? fatPer100g! * grams / 100 : null,
        'protein': proteinPer100g != null ? proteinPer100g! * grams / 100 : null,
        'energy': energyKcalPer100g != null ? energyKcalPer100g! * grams / 100 : null,
        // T2-C (T1-11): vláknina se dřív zahodila (server ji posílá).
        'fiber': fiberPer100g != null ? fiberPer100g! * grams / 100 : null,
      };

  /// Display name: name_cs if available, otherwise name.
  String get displayName => nameCz ?? name;

  factory PublicFood.fromJson(Map<String, dynamic> json) => PublicFood(
        id: json['id'] as int?,
        barcode: json['barcode'] as String?,
        name: json['name'] as String? ?? '?',
        nameCz: json['name_cs'] as String?,
        brand: json['brand'] as String?,
        carbsPer100g: (json['carbs_per_100g'] as num?)?.toDouble(),
        fatPer100g: (json['fat_per_100g'] as num?)?.toDouble(),
        proteinPer100g: (json['protein_per_100g'] as num?)?.toDouble(),
        energyKcalPer100g: (json['energy_kcal_per_100g'] as num?)?.toDouble(),
        fiberPer100g: (json['fiber_per_100g'] as num?)?.toDouble(),
        sugarPer100g: (json['sugar_per_100g'] as num?)?.toDouble(),
        servingSizeG: (json['serving_size_g'] as num?)?.toDouble(),
        servingDescription: json['serving_description'] as String?,
        source: json['source'] as String? ?? 'off',
        sourceId: json['source_id'] as String?,
        confidence: json['confidence'] as String? ?? 'C',
        category: json['category'] as String?,
        // V2b-Z2: příznaky katalogu (V2b-B). Jiný typ než bool/String
        // (poškozená odpověď) = nevíme, ⛔ ne pád parsování.
        carbsIncludeFiber: json['carbs_include_fiber'] is bool
            ? json['carbs_include_fiber'] as bool
            : null,
        carbsNote: json['carbs_note'] is String
            ? json['carbs_note'] as String
            : null,
        needsRefresh: json['needs_refresh'] == true,
      );
}

/// Search result with metadata about sources used.
class FoodSearchResult {
  final List<PublicFood> results;
  final int total;
  final List<String> sources;

  /// ⭐ U12 / B3 (zkušebna U11): server neměl odkud hledat — Open Food Facts
  /// selhalo / vypršel čas (aditivní klíč `source_unavailable`, backend
  /// ≥ 1.41.0). `false` = klíč chybí (starší backend) nebo zdroj odpověděl.
  /// Prázdný seznam s `true` ⛔ NENÍ „nic se nenašlo" (DK11: chybějící ≠ 0).
  final bool sourceUnavailable;

  /// ⭐ U14 / B3: proč zdroj nebyl k dispozici (aditivní `reason` vedle
  /// `source_unavailable`): `off_unavailable` (výpadek / timeout) nebo
  /// `off_rate_limited` (omezovač hledání). `null` = klíč chybí.
  final String? sourceUnavailableReason;

  const FoodSearchResult({
    this.results = const [],
    this.total = 0,
    this.sources = const [],
    this.sourceUnavailable = false,
    this.sourceUnavailableReason,
  });

  factory FoodSearchResult.fromJson(Map<String, dynamic> json) =>
      FoodSearchResult(
        results: (json['results'] as List<dynamic>?)
                ?.map((e) => PublicFood.fromJson(e as Map<String, dynamic>))
                .toList() ??
            const [],
        total: json['total'] as int? ?? 0,
        sources: (json['sources'] as List<dynamic>?)
                ?.map((e) => e.toString())
                .toList() ??
            const [],
        sourceUnavailable: json['source_unavailable'] == true,
        sourceUnavailableReason:
            json['reason'] is String ? json['reason'] as String : null,
      );
}

/// ⭐ U14 / B3: `reason` omezovače hledání (backend U14).
const String kDuvodOmezovacHledani = 'off_rate_limited';
