import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import 'package:mobile/core/utils/async_cache.dart';

/// M287: Oura Ring API client for Flutter.
class OuraApiClient {
  OuraApiClient({required this.dio});
  final Dio dio;
  static const _base = '/api/v1/oura';

  // AUDIT-FIX 2026-06: dashboard badge widgets volaly tyto 3 endpointy
  // nezávisle (a znovu při každém návratu na tab). TTL cache + in-flight
  // dedup → jeden request místo 2–3 a žádné volání při rychlém přepínání.
  static const _dashTtl = Duration(seconds: 90);

  /// Check connection status.
  Future<OuraStatus> getStatus() async {
    final r = await dio.get<Map<String, dynamic>>('$_base/status');
    return OuraStatus.fromJson(r.data!);
  }

  /// Get login URL (opens browser for OAuth flow).
  String getLoginUrl(String baseUrl) => '$baseUrl$_base/login';

  /// Create Oura authorization URL for external browser OAuth flow.
  Future<String> createLoginUrl() async {
    final r = await dio.post<Map<String, dynamic>>('$_base/login-url');
    return r.data!['authorize_url'] as String;
  }

  /// Trigger sync (last 3 days).
  Future<OuraSyncResult> triggerSync() async {
    final r = await dio.post<Map<String, dynamic>>('$_base/sync');
    return OuraSyncResult.fromJson(r.data!);
  }

  /// ⭐ U12 / R5 B (majitel 18. 10. 2026): „stáhni z Oury, jen když jsou data
  /// na serveru stará" — `POST /api/v1/oura/sync-if-stale` (backend ≥ 1.41.0).
  ///
  /// Odpověď 200 se `status`:
  ///   * `not_connected` — Oura není připojená (nic se nedělá),
  ///   * `fresh` (+ `last_sync_at`) — server stahoval nedávno,
  ///   * `completed` / `partial` / `skipped` … — výsledek jako u `/sync`,
  ///   * `error` (+ `reason`).
  ///
  /// Starší backend endpoint nezná ⇒ **404 ⇒ `null`** (jen debug log,
  /// ⛔ žádná chyba pro uživatele). Jiné chyby se vyhodí — volající
  /// ([OuraForegroundSync]) je spolkne. ⛔ Volá se jen z popředí.
  Future<OuraSyncResult?> syncIfStale() async {
    try {
      final r = await dio.post<Map<String, dynamic>>('$_base/sync-if-stale');
      final data = r.data;
      if (data == null) return null;
      return OuraSyncResult.fromJson(data);
    } on DioException catch (e) {
      if (e.response?.statusCode == 404) {
        debugPrint('[Oura] sync-if-stale: server endpoint nezná (404) — '
            'starší backend, přeskakuji');
        return null;
      }
      rethrow;
    }
  }

  /// ⭐ U12 / R5 B (H2): zahodí cache odznaků Oury na Přehledu (TTL 90 s),
  /// aby se po čerstvém syncu načetla nová data a ne ta z paměti.
  static void invalidateDashboardCache() {
    AsyncTtlCache.invalidate('oura:latest');
    AsyncTtlCache.invalidate('oura:sick-day-check');
    AsyncTtlCache.invalidate('oura:morning-strain');
  }

  /// Disconnect Oura.
  Future<void> disconnect() async {
    await dio.post('$_base/disconnect');
  }

  /// Get latest Oura data (for dashboard badge).
  Future<OuraLatest> getLatest() {
    return AsyncTtlCache.run('oura:latest', _dashTtl, () async {
      final r = await dio.get<Map<String, dynamic>>('$_base/latest');
      return OuraLatest.fromJson(r.data!);
    });
  }

  /// M298: Check sick day indicators from Oura nocturnal biometrics.
  Future<SickDayResult> getSickDayCheck() {
    return AsyncTtlCache.run('oura:sick-day-check', _dashTtl, () async {
      final r = await dio.get<Map<String, dynamic>>('$_base/sick-day-check');
      return SickDayResult.fromJson(r.data!);
    });
  }

  /// M299: Get morning metabolic strain score.
  Future<MorningStrainResult> getMorningStrain() {
    return AsyncTtlCache.run('oura:morning-strain', _dashTtl, () async {
      final r = await dio.get<Map<String, dynamic>>('$_base/morning-strain');
      return MorningStrainResult.fromJson(r.data!);
    });
  }
}

class OuraStatus {
  final bool connected;
  final String? expiresAt;
  final String? scopes;

  /// AUD8-027: konkrétní UDĚLENÉ scopes (backend vrací `granted_scopes`;
  /// u staršího serveru se dopočítají rozpadem `scopes`).
  final List<String> grantedScopes;

  /// AUD8-027: je udělený SpO2 scope? Bez něj server SpO2 tiše přeskakuje
  /// (sync přesto hlásí `completed`) → appka to MUSÍ ukázat.
  /// `null` = server to neumí říct (starý backend, `scopes` chybí) — pak
  /// NEtvrdíme, že je vše v pořádku.
  final bool? spo2Authorized;

  /// 🔴 2026-09-11: SPOJENÍ JE MRTVÉ a jediná náprava je odpojit + připojit.
  ///
  /// Server to hlásí od 4. 9. (`routers/oura.py:282` `needs_reconnect`,
  /// `:284` `connection_state`) — ⛔ ale mobil to do 11. 9. VŮBEC NEČETL
  /// a dlaždice v Nastavení mohla klidně dál tvrdit „✅ Připojeno".
  ///
  /// ⚠️ TŘI STAVY, ⛔ NE DVA:
  ///   `false` = ✅ spojení platí (nebo se samo obnoví)
  ///   `true`  = 🔴 mrtvé, uživatel MUSÍ znovu připojit
  ///   `null`  = ❔ starý backend to neumí říct ⇒ ⛔ NETVRDIT, že je vše OK
  ///
  /// ⛔ Výchozí hodnota je ZÁMĚRNĚ `null`, ⛔ ne `false`: kdyby chyběl klíč
  /// a my dosadili `false`, appka by tvrdila „připojeno" nad stavem,
  /// o kterém ⛔ nic neví. To je přesně ten druh uklidnění, kterému se
  /// v tomhle projektu říká lež.
  final bool? needsReconnect;

  const OuraStatus({
    this.connected = false,
    this.expiresAt,
    this.scopes,
    this.grantedScopes = const [],
    this.spo2Authorized,
    this.needsReconnect,
  });

  factory OuraStatus.fromJson(Map<String, dynamic> json) {
    final scopesStr = json['scopes'] as String?;
    final granted = (json['granted_scopes'] as List<dynamic>?)
            ?.map((e) => e.toString())
            .toList() ??
        (scopesStr == null || scopesStr.trim().isEmpty
            ? const <String>[]
            : scopesStr.split(RegExp(r'[\s,]+'))
                .where((s) => s.isNotEmpty)
                .toList());
    final rawSpo2 = json['spo2_authorized'] as bool?;
    return OuraStatus(
      connected: json['connected'] as bool? ?? false,
      expiresAt: json['expires_at'] as String?,
      scopes: scopesStr,
      grantedScopes: granted,
      // Fallback pro starší backend: odvoď z názvů scopes (stejné pravidlo,
      // jaké používá server — hledá podřetězec „spo2", tedy i `extapi:spo2`).
      spo2Authorized: rawSpo2 ??
          (granted.isEmpty
              ? null
              : granted.any((s) => s.toLowerCase().contains('spo2'))),
      // ⭐ Dvě pole na totéž, protože server posílá obě (`:282` a `:284`).
      // Bere se `needs_reconnect`; `connection_state` je záloha pro případ,
      // že by se to na serveru někdy rozešlo. ⛔ Když nepřijde ANI JEDNO,
      // zůstává `null` = ❔ nevíme.
      needsReconnect: json['needs_reconnect'] as bool? ??
          (json['connection_state'] == null
              ? null
              : json['connection_state'] == 'needs_reconnect'),
    );
  }

  /// AUD8-027: víme vůbec, co je povoleno? `false` ⇒ UI nesmí hlásit „vše OK".
  bool get scopesKnown => grantedScopes.isNotEmpty;
}

class OuraSyncResult {
  final String status;
  final int sleep;
  final int readiness;
  final int heartrate;
  final int spo2;

  /// AUD8-027: mapa `kategorie → chyba` z backendu (`errors`). Backend při
  /// dílčím selhání vrací `status="partial"` + tuhle mapu; mobil ji dřív
  /// zahazoval a hlásil úspěch.
  final Map<String, String> errors;

  /// AUD8-027: důvod přeskočení (`status="skipped"` → `reason`), resp. text
  /// chyby u `status="error"` (`message`).
  final String? message;

  const OuraSyncResult({
    this.status = '',
    this.sleep = 0,
    this.readiness = 0,
    this.heartrate = 0,
    this.spo2 = 0,
    this.errors = const {},
    this.message,
  });

  factory OuraSyncResult.fromJson(Map<String, dynamic> json) {
    final rawErrors = json['errors'];
    return OuraSyncResult(
      status: json['status'] as String? ?? '',
      sleep: json['sleep'] as int? ?? 0,
      readiness: json['readiness'] as int? ?? 0,
      heartrate: json['heartrate'] as int? ?? 0,
      spo2: json['spo2'] as int? ?? 0,
      errors: rawErrors is Map
          ? rawErrors.map((k, v) => MapEntry(k.toString(), v.toString()))
          : const {},
      message: (json['reason'] ?? json['message']) as String?,
    );
  }

  /// AUD8-027: doběhlo to úplně? (Ne jen „HTTP 200".)
  bool get isFullSuccess =>
      status == 'completed' && errors.isEmpty;

  bool get isPartial => status == 'partial' || errors.isNotEmpty;

  bool get isSkipped => status == 'skipped';

  bool get isError => status == 'error';

  /// ⭐ U12 / R5 B: sync stáhl nová data (úplně nebo zčásti) ⇒ odznaky na
  /// Přehledu přenačíst. `fresh` / `not_connected` / `skipped` / `error` ne.
  bool get stahlNovaData => status == 'completed' || status == 'partial';
}

class OuraLatest {
  final bool available;
  final int? readinessScore;
  final int? sleepScore;
  final double? temperatureDeviation;
  final double? averageHrv;
  final String? lastDate;

  const OuraLatest({
    this.available = false,
    this.readinessScore,
    this.sleepScore,
    this.temperatureDeviation,
    this.averageHrv,
    this.lastDate,
  });

  factory OuraLatest.fromJson(Map<String, dynamic> json) => OuraLatest(
        available: json['available'] as bool? ?? false,
        readinessScore: json['readiness_score'] as int?,
        sleepScore: json['sleep_score'] as int?,
        temperatureDeviation:
            (json['temperature_deviation'] as num?)?.toDouble(),
        averageHrv: (json['average_hrv'] as num?)?.toDouble(),
        lastDate: json['last_date'] as String?,
      );
}

/// ⭐ B27.2 (M-098, 3. 10. 2026): ZÁLOŽNÍ text nemoci — jen když server
/// text nepošle (starší server bez pole `text`). Je to TATÁŽ věta jako na
/// serveru (`backend/services/sick_day_service.py` → `SICK_DAY_TEXT_SABLONA`),
/// jen bez hodnot ukazatelů v závorce. ⛔ Bez směru dávky, práh ketonů 11,1.
/// ⛔ Žádné další natvrdo psané věty o nemoci v mobilu — měnit obě místa naráz.
const String kSickDayTextZaloha =
    '🤒 Možná nemoc (Oura). Inzulin nevysazujte — při nemoci potřeba inzulinu '
    'často roste. Měřte častěji glykémii a ketony (hlavně nad 11,1 mmol/l). '
    'Postup při nemoci proberte s lékařem.';

/// M298: Sick day detection result.
class SickDayResult {
  final bool detected;
  final String? severity; // "warning" | "alert" | "urgent"
  final double? tempDeviation;
  final double? hrvDropPct;
  final double? rhrRisePct;
  final int? sleepScore;
  final int? readinessScore;
  final List<String> recommendedActions;

  /// ⭐ B27.2: nadpis ze serveru („Tělo pod zátěží" / „Možná nemoc");
  /// `null` = starší server.
  final String? nadpisServer;

  /// ⭐ B27.2: jediný text nemoci ze serveru; `null` = starší server.
  final String? textServer;

  const SickDayResult({
    this.detected = false,
    this.severity,
    this.tempDeviation,
    this.hrvDropPct,
    this.rhrRisePct,
    this.sleepScore,
    this.readinessScore,
    this.recommendedActions = const [],
    this.nadpisServer,
    this.textServer,
  });

  /// ⭐ B27.2: text k zobrazení (dashboard i kalkulačka). Server, jinak
  /// záložní konstanta [kSickDayTextZaloha]. ⛔ Staré `recommended_actions`
  /// ze staršího serveru se NEZOBRAZUJÍ (obsahovaly „opatrnější dávkování").
  String get text {
    final t = textServer?.trim();
    return (t == null || t.isEmpty) ? kSickDayTextZaloha : t;
  }

  /// ⭐ B27.2: nadpis — mění se jen se stupněm (upozornění / výrazné).
  String get nadpis {
    final n = nadpisServer?.trim();
    if (n != null && n.isNotEmpty) return n;
    return (severity == 'alert' || severity == 'urgent')
        ? 'Možná nemoc'
        : 'Tělo pod zátěží';
  }

  factory SickDayResult.fromJson(Map<String, dynamic> json) => SickDayResult(
        detected: json['detected'] as bool? ?? false,
        severity: json['severity'] as String?,
        tempDeviation: (json['temp_deviation'] as num?)?.toDouble(),
        hrvDropPct: (json['hrv_drop_pct'] as num?)?.toDouble(),
        rhrRisePct: (json['rhr_rise_pct'] as num?)?.toDouble(),
        sleepScore: json['sleep_score'] as int?,
        readinessScore: json['readiness_score'] as int?,
        recommendedActions: (json['recommended_actions'] as List<dynamic>?)
                ?.map((e) => e.toString())
                .toList() ??
            const [],
        nadpisServer: json['nadpis'] as String?,
        textServer: json['text'] as String?,
      );
}

/// INT10 (V4-D, 26. 9. 2026): ze které noci je ranní predikce, vztaženo
/// k dnešku v telefonu.
enum MorningStrainFreshness {
  /// Noc s datem dneška (Oura datuje noc dnem probuzení).
  dnes,

  /// Včerejší noc — dnešní ještě nedorazila.
  vcera,

  /// Starší než včera (server ji od V4-H nevrací; pojistka pro starší server).
  stara,

  /// Server datum neposlal / nejde přečíst ⇒ nevíme (DK11, ⛔ ne „dnes").
  neznama,
}

/// M299: Morning metabolic strain score result.
///
/// INT10 (V4-D, kontrakt V4-H): čte i `date` (noc, ze které skóre je),
/// `reason` + `last_date` (u `available: false`), `unknown_components` a
/// `components.*.value`. ⛔ Chybějící hodnota zůstává `null` (neznámo ≠ 0).
class MorningStrainResult {
  final bool available;
  final int? score;
  final String? riskLevel; // "low" | "mild" | "elevated" | "high"
  final String? prediction;
  final String? tip;

  /// ISO datum noci, ze které skóre je (`YYYY-MM-DD`), nebo `null`.
  final String? date;

  /// Proč predikce není (`no_recent_night` | `insufficient_data` |
  /// `too_many_unknown_components` — O110 C, V4-20), jinak `null`.
  final String? reason;

  /// U `no_recent_night`: datum poslední noci, kterou server má.
  final String? lastDate;

  /// Složky, které chybí (`temperature|hrv|sleep|rhr|readiness`).
  final List<String> unknownComponents;

  /// `components.<složka>.value`; ⛔ `null` = nevíme, ne 0.
  final Map<String, double?> componentValues;

  const MorningStrainResult({
    this.available = false,
    this.score,
    this.riskLevel,
    this.prediction,
    this.tip,
    this.date,
    this.reason,
    this.lastDate,
    this.unknownComponents = const [],
    this.componentValues = const {},
  });

  factory MorningStrainResult.fromJson(Map<String, dynamic> json) =>
      MorningStrainResult(
        available: json['available'] as bool? ?? false,
        score: (json['score'] as num?)?.round(),
        riskLevel: json['risk_level'] as String?,
        prediction: json['prediction'] as String?,
        tip: json['tip'] as String?,
        date: json['date'] as String?,
        reason: json['reason'] as String?,
        lastDate: json['last_date'] as String?,
        unknownComponents: _parseUnknown(json['unknown_components']),
        componentValues: _parseComponents(json['components']),
      );

  static List<String> _parseUnknown(Object? raw) {
    if (raw is! List) return const [];
    return raw.map((e) => e.toString()).toList();
  }

  static Map<String, double?> _parseComponents(Object? raw) {
    if (raw is! Map) return const {};
    final out = <String, double?>{};
    raw.forEach((key, value) {
      final v = value is Map ? value['value'] : null;
      out[key.toString()] = v is num ? v.toDouble() : null;
    });
    return out;
  }

  /// Datum noci (lokální půlnoc), nebo `null`, když ho nevíme.
  DateTime? get nightDate {
    final d = date;
    if (d == null) return null;
    return DateTime.tryParse(d);
  }

  /// Ze které noci data jsou vzhledem k [now] (kalendářní dny, bez vlivu
  /// letního času). Datum „v budoucnu" (jiná zóna serveru) = dnes.
  MorningStrainFreshness freshnessAt(DateTime now) {
    final night = nightDate;
    if (night == null) return MorningStrainFreshness.neznama;
    final days = DateTime.utc(now.year, now.month, now.day)
        .difference(DateTime.utc(night.year, night.month, night.day))
        .inDays;
    if (days <= 0) return MorningStrainFreshness.dnes;
    if (days == 1) return MorningStrainFreshness.vcera;
    return MorningStrainFreshness.stara;
  }
}
