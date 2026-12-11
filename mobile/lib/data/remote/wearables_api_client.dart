// Klient sjednoceného endpointu denních dat z náramků (2026-08).
//
// ⭐ JEDEN ENDPOINT MÍSTO TŘÍ. Do 8/2026 si obrazovka „Přehled dat" skládala
// hodnoty ze tří zdrojů zvlášť (`/garmin-ciq/latest`, `/oura/latest`, lokální
// Health Connect) a sama si rozhodovala, čemu věřit. Server to teď rozhoduje
// na jednom místě a vrací hodnoty už rozhodnuté, každou se zdrojem.
//
// ⛔ NEDOTÝKÁ SE ALARMŮ ANI CGM. Je to čtení pro zobrazení; hypo/hyper cesta
// jede úplně jinudy a preferencí zdroje se záměrně neřídí.
import 'package:dio/dio.dart';

import 'package:mobile/core/utils/async_cache.dart';
import 'package:mobile/data/models/wearable_daily.dart';

class WearablesApiClient {
  WearablesApiClient({required this.dio});

  final Dio dio;

  static const String _base = '/api/v1/wearables';

  /// Krátká TTL: obrazovku lze otevřít a hned zavřít/otevřít znovu, a graf
  /// i seznam čtou tatáž data. Ruční „Aktualizovat" cache obchází.
  static const Duration _ttl = Duration(seconds: 60);

  /// Denní metriky za posledních [days] dnů (server strop je 90).
  ///
  /// [force] = obejít cache (tažení dolů / tlačítko Aktualizovat).
  Future<WearableDailyResponse> getDaily({
    int days = 14,
    bool force = false,
  }) {
    Future<WearableDailyResponse> fetch() async {
      final r = await dio.get<Map<String, dynamic>>(
        '$_base/daily',
        queryParameters: <String, dynamic>{'days': days},
      );
      return WearableDailyResponse.fromJson(r.data ?? const <String, dynamic>{});
    }

    final key = 'wearables:daily:$days';
    if (force) AsyncTtlCache.invalidate(key);
    return AsyncTtlCache.run(key, _ttl, fetch);
  }
}
