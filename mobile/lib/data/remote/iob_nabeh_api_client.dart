import 'package:dio/dio.dart';

/// ⭐ B30.2 fáze 1 (medicínský audit 2026-10, O6; 2. 10. 2026): 🔬 odhad
/// doby náběhu (vrcholu účinku) rychlého inzulinu z vlastních korekcí —
/// `GET /api/v1/iob/nabeh-nanecisto`.
///
/// ⛔ NANEČISTO: jen se UKAZUJE v „Aktivní inzulin (pokročilé)". Do výpočtu
/// dávky ani aktivního inzulinu nevstupuje nic odsud; tlačítko „Použít" je až
/// fáze 2. Chybějící hodnota = `null` (DK11: „nevím", ne 0).

/// Jeden odhad (nejnovější pro subtyp).
class IobNabehOdhad {
  const IobNabehOdhad({
    required this.subtyp,
    required this.stav,
    this.duvod,
    required this.diaMin,
    required this.peakAktualniMin,
    required this.nKorekci,
    required this.nDni,
    this.nabehFitMin,
    this.intervalOdMin,
    this.intervalDoMin,
    this.navrhMin,
    this.rucniNastaveni = false,
    this.minKorekci = 15,
    this.minDni = 10,
    this.spocitano,
  });

  final String subtyp;

  /// `malo_dat` | `nevim` | `beze_zmeny` | `navrh`.
  final String stav;
  final String? duvod;
  final int diaMin;
  final int peakAktualniMin;
  final int nKorekci;
  final int nDni;
  final int? nabehFitMin;
  final int? intervalOdMin;
  final int? intervalDoMin;

  /// Co by fáze 2 nabídla (⛔ teď se nepoužije).
  final int? navrhMin;
  final bool rucniNastaveni;
  final int minKorekci;
  final int minDni;
  final DateTime? spocitano;

  static int? _int(Object? v) => v is num ? v.toInt() : null;

  /// Obranné čtení — vadná položka ⇒ `null` (nic se neukáže napůl).
  static IobNabehOdhad? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final s = raw['insulin_subtype'];
    final stav = raw['stav'];
    final dia = _int(raw['dia_min']);
    final peak = _int(raw['peak_aktualni_min']);
    if (s is! String || stav is! String || dia == null || peak == null) {
      return null;
    }
    return IobNabehOdhad(
      subtyp: s,
      stav: stav,
      duvod: raw['duvod'] is String ? raw['duvod'] as String : null,
      diaMin: dia,
      peakAktualniMin: peak,
      nKorekci: _int(raw['n_korekci']) ?? 0,
      nDni: _int(raw['n_dni']) ?? 0,
      nabehFitMin: _int(raw['nabeh_fit_min']),
      intervalOdMin: _int(raw['interval_od_min']),
      intervalDoMin: _int(raw['interval_do_min']),
      navrhMin: _int(raw['navrh_min']),
      rucniNastaveni: raw['rucni_nastaveni'] == true,
      minKorekci: _int(raw['min_korekci']) ?? 15,
      minDni: _int(raw['min_dni']) ?? 10,
      spocitano: raw['spocitano'] is String
          ? DateTime.tryParse(raw['spocitano'] as String)?.toLocal()
          : null,
    );
  }
}

/// Odpověď endpointu.
class IobNabehOdpoved {
  const IobNabehOdpoved({required this.dostupne, required this.odhady});

  /// `false` = server odhady nemá (např. ještě bez migrace) ⇒ „nevím".
  final bool dostupne;
  final List<IobNabehOdhad> odhady;

  IobNabehOdhad? pro(String subtyp) {
    for (final o in odhady) {
      if (o.subtyp == subtyp) return o;
    }
    return null;
  }

  static IobNabehOdpoved fromJson(Object? raw) {
    if (raw is! Map) {
      return const IobNabehOdpoved(dostupne: false, odhady: <IobNabehOdhad>[]);
    }
    final seznam = raw['odhady'] is List
        ? (raw['odhady'] as List)
            .map(IobNabehOdhad.fromJson)
            .whereType<IobNabehOdhad>()
            .toList()
        : const <IobNabehOdhad>[];
    return IobNabehOdpoved(dostupne: raw['dostupne'] == true, odhady: seznam);
  }
}

class IobNabehApiClient {
  const IobNabehApiClient({required this.dio});

  final Dio dio;

  static const String cesta = '/api/v1/iob/nabeh-nanecisto';

  /// Chyba sítě / serveru ⇒ výjimka (volající ukáže „nevím").
  Future<IobNabehOdpoved> nacti({Duration? timeout}) async {
    final r = await dio.get<Map<String, dynamic>>(
      cesta,
      options: Options(receiveTimeout: timeout),
    );
    return IobNabehOdpoved.fromJson(r.data);
  }
}
