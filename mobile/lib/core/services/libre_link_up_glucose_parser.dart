import 'package:timezone/data/latest.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;
import 'package:mobile/core/constants/glukoza_jednotky.dart'; // jedna konstanta (27. 10.)

enum LibreGlucoseUnit { mmolPerL, mgPerDl }

class ParsedLibreGlucoseValue {
  const ParsedLibreGlucoseValue({
    required this.unit,
    required this.valueMmol,
    required this.valueMgdl,
  });

  final LibreGlucoseUnit unit;
  final double valueMmol;
  final double valueMgdl;
}

/// Canonical LibreLinkUp glucose value parser shared by foreground and
/// background polling (GB-005). Unit metadata and its matching value field are
/// mandatory; ambiguous payloads fail closed.
abstract final class LibreLinkUpGlucoseParser {
  // Dřív 18,0182 — jedna konstanta (majitel 27. 10. 2026).
  static const mgdlPerMmol = kMgdlNaMmol;
  static const minMmol = 0.5;
  static const maxMmol = 40.0;

  static ParsedLibreGlucoseValue? parse(Map<String, dynamic> measurement) {
    final rawUnit = measurement['GlucoseUnits'];
    if (rawUnit is! num) return null;

    final unitCode = rawUnit.toInt();
    if (rawUnit.toDouble() != unitCode.toDouble()) return null;

    late final LibreGlucoseUnit unit;
    late final double valueMmol;
    late final double valueMgdl;

    if (unitCode == 0) {
      final rawMmol = (measurement['Value'] as num?)?.toDouble();
      if (rawMmol == null) return null;
      unit = LibreGlucoseUnit.mmolPerL;
      // ⭐ Jedna konstanta (majitel 27. 10. 2026, parita s backendem
      // `libre_link_up_poller._parse_glucose_value`): poslal-li Abbott i
      // číselné mg/dL, mmol = mg/dL / 18,0 (stejně jako účet v mg/dL a jako
      // Dexcom / Syai); jinak Abbottův `Value`.
      final mgdlZAbbottu = measurement['ValueInMgPerDl'];
      if (mgdlZAbbottu is num && mgdlZAbbottu.toDouble().isFinite) {
        valueMgdl = mgdlZAbbottu.toDouble();
        valueMmol = valueMgdl / mgdlPerMmol;
      } else {
        valueMmol = rawMmol;
        valueMgdl = rawMmol * mgdlPerMmol;
      }
    } else if (unitCode == 1) {
      final rawMgdl = (measurement['ValueInMgPerDl'] as num?)?.toDouble();
      if (rawMgdl == null) return null;
      unit = LibreGlucoseUnit.mgPerDl;
      valueMgdl = rawMgdl;
      valueMmol = rawMgdl / mgdlPerMmol;
    } else {
      return null;
    }

    if (!valueMmol.isFinite ||
        !valueMgdl.isFinite ||
        valueMmol < minMmol ||
        valueMmol > maxMmol) {
      return null;
    }

    return ParsedLibreGlucoseValue(
      unit: unit,
      valueMmol: valueMmol,
      valueMgdl: valueMgdl,
    );
  }
}

/// AUD8-006 (2026-07-31): KANONICKÝ parser Abbott timestampu, sdílený
/// popředím (`LibreLinkUpService`) i background isolátem
/// (`BackgroundCgmService`) — přesně jako [LibreLinkUpGlucoseParser].
/// Záměrně bez závislostí na GetIt/Dio/Drift, aby šel použít v obou isolátech.
///
/// ## Problém, který řeší
/// Abbott vrací `Timestamp` jako **naivní nástěnný čas účtu** ve formátu
/// `M/d/yyyy h:mm:ss a` — BEZ offsetu. Server ho lokalizuje **per-user IANA
/// zónou z profilu** (`services/libre_link_up_poller._user_tz`), mobil ho dřív
/// lokalizoval **zónou zařízení**. Při cestování / nesouladu zón tak z TÉHOŽ
/// bodu vznikly dva různé epochy → dva různé `idempotency_key`
/// (`libre_api_<epoch>`) → posunutý nebo zdvojený bod v grafu.
///
/// ## Jak je ošetřena idempotence existujících záznamů
/// [zoneName] `null`/prázdné/neznámé ⇒ **fallback na zónu zařízení**, tedy
/// bit-přesně dosavadní chování (`DateTime(y, m, d, …)`). Zóna se navíc plní
/// jen z hodnoty **potvrzené serverem**, a u uživatele, jehož profilová zóna se
/// rovná zóně zařízení (běžný případ), vychází **identický epoch jako dosud** →
/// klíče se nemění a nic se nezduplikuje. Rozdíl nastane jen tam, kde se zóny
/// reálně liší — a tam byl dosavadní výsledek *chybný*.
abstract final class LibreAbbottTimestamp {
  static String? _cachedZoneName;
  static tz.Location? _cachedLocation;
  static bool _cacheValid = false;

  /// Lokace pro [zoneName] s cache (i NEGATIVNÍ — neznámou zónu nehledáme
  /// znovu každých 5 minut). Nikdy nehází.
  static tz.Location? _location(String? zoneName) {
    if (zoneName == null || zoneName.isEmpty) return null;
    if (_cacheValid && _cachedZoneName == zoneName) return _cachedLocation;
    tz.Location? loc;
    try {
      // Background isolate NEMÁ inicializovanou tz databázi (dělá to
      // `main._initLocalTimeZone`, které v jeho isolátu neproběhne).
      // `locations.isEmpty` je levná a bezpečná kontrola proti dvojí inicializaci.
      if (tz.timeZoneDatabase.locations.isEmpty) {
        tzdata.initializeTimeZones();
      }
      loc = tz.getLocation(zoneName);
    } catch (_) {
      loc = null; // neznámá zóna / init selhal → fallback na zónu zařízení
    }
    _cachedZoneName = zoneName;
    _cachedLocation = loc;
    _cacheValid = true;
    return loc;
  }

  /// Nástěnný čas → absolutní okamžik. Vrací **obyčejný** [DateTime] v lokálním
  /// čase zařízení (ne `TZDateTime`), aby se downstream (Drift, idempotency
  /// klíč, porovnání) choval identicky jako dosud.
  static DateTime _fromWallClock(
    int year,
    int month,
    int day,
    int hour,
    int minute,
    int second,
    String? zoneName,
  ) {
    final loc = _location(zoneName);
    if (loc == null) {
      return DateTime(year, month, day, hour, minute, second);
    }
    try {
      final zoned =
          tz.TZDateTime(loc, year, month, day, hour, minute, second);
      return DateTime.fromMillisecondsSinceEpoch(zoned.millisecondsSinceEpoch);
    } catch (_) {
      return DateTime(year, month, day, hour, minute, second);
    }
  }

  /// Parsuje Abbott `Timestamp`. [zoneName] = kanonická IANA zóna
  /// (`PrefKeys.cgmLibreTimezone`); `null` ⇒ zóna zařízení (dosavadní chování).
  /// Vrací `null`, když se řetězec nedá rozparsovat.
  static DateTime? parse(String ts, {String? zoneName}) {
    // ISO 8601 (některé odpovědi). S 'Z'/offsetem vrací Dart UTC DateTime —
    // to je ABSOLUTNÍ okamžik, na ten se žádná zóna neaplikuje.
    final iso = DateTime.tryParse(ts);
    if (iso != null) {
      if (iso.isUtc) return iso;
      // Naivní ISO bez offsetu = zase jen nástěnný čas → lokalizuj stejně.
      return _fromWallClock(
        iso.year, iso.month, iso.day, iso.hour, iso.minute, iso.second,
        zoneName,
      );
    }
    try {
      final parts = ts.split(' ');
      if (parts.length >= 2) {
        final dateParts = parts[0].split('/');
        final timeParts = parts[1].split(':');
        final ampm = parts.length > 2 ? parts[2].toUpperCase() : '';
        if (dateParts.length == 3 && timeParts.length == 3) {
          final month = int.parse(dateParts[0]);
          final day = int.parse(dateParts[1]);
          final year = int.parse(dateParts[2]);
          var hour = int.parse(timeParts[0]);
          final minute = int.parse(timeParts[1]);
          final second = int.parse(timeParts[2]);
          if (ampm == 'PM' && hour < 12) hour += 12;
          if (ampm == 'AM' && hour == 12) hour = 0;
          return _fromWallClock(
              year, month, day, hour, minute, second, zoneName,);
        }
      }
    } catch (_) {
      // fall through → null
    }
    return null;
  }
}
