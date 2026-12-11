import 'package:dio/dio.dart';

/// ⭐ B8.2 (medicínský audit 2026-10, M-041; 2. 10. 2026): „Byla to pizza
/// dávka?" — dotazy a odpovědi u dávky na SERVERU (zdroj pravdy, migrace
/// 0097 `insulin_doses.pizza_label`).
///
/// * `ano` = druhá (pizza) dávka, `ne` = korekce (⛔ do pizza detekce ani
///   velikosti druhé dávky), `null` = neoznačeno (počítá se jako dřív, O50).
/// * ⛔ Do IOB, denní dávky ani návrhu první dávky nevstupuje.
class PizzaDotaz {
  /// Serverové id dávky.
  final int doseId;
  final double amount;
  final DateTime timestamp;
  final int mealEventId;
  final String? mealName;
  final DateTime mealTimestamp;

  const PizzaDotaz({
    required this.doseId,
    required this.amount,
    required this.timestamp,
    required this.mealEventId,
    required this.mealName,
    required this.mealTimestamp,
  });

  /// Obranné čtení — vadná položka ⇒ `null` (přeskočí se).
  static PizzaDotaz? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['dose_id'];
    final amount = raw['amount'];
    final ts = DateTime.tryParse('${raw['timestamp']}');
    final me = raw['meal_event_id'];
    final mts = DateTime.tryParse('${raw['meal_timestamp']}');
    if (id is! int || amount is! num || ts == null || me is! int || mts == null) {
      return null;
    }
    return PizzaDotaz(
      doseId: id,
      amount: amount.toDouble(),
      timestamp: ts.toLocal(),
      mealEventId: me,
      mealName: raw['meal_name'] as String?,
      mealTimestamp: mts.toLocal(),
    );
  }
}

class PizzaLabelApiClient {
  final Dio dio;

  const PizzaLabelApiClient({required this.dio});

  static const _base = '/api/v1/insulin';

  /// Otevřené dotazy (neoznačené dávky posledních 6 h). Chyba ⇒ výjimka
  /// (volající ji spolkne — karta se prostě neukáže).
  Future<List<PizzaDotaz>> dotazy({Duration? timeout}) async {
    final r = await dio.get<Map<String, dynamic>>(
      '$_base/pizza-dotazy',
      options: Options(receiveTimeout: timeout),
    );
    final items = r.data?['items'];
    if (items is! List) return const <PizzaDotaz>[];
    return items.map(PizzaDotaz.fromJson).whereType<PizzaDotaz>().toList();
  }

  /// Uložená odpověď u dávky (`ano` / `ne` / `null`).
  Future<String?> label(int serverDoseId) async {
    final r = await dio.get<Map<String, dynamic>>(
      '$_base/doses/$serverDoseId/pizza-label',
    );
    final v = r.data?['pizza_label'];
    return v is String ? v : null;
  }

  /// Uloží / změní odpověď. `null` = vzít zpět (neoznačeno).
  Future<void> nastav(int serverDoseId, String? label) async {
    await dio.patch<Map<String, dynamic>>(
      '$_base/doses/$serverDoseId/pizza-label',
      data: <String, dynamic>{'pizza_label': label},
    );
  }
}
