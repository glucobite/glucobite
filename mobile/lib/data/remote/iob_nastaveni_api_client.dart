import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart' show visibleForTesting;

import 'package:mobile/utils/iob_parametry.dart';

/// ⭐ B7 (medicínský audit 2026-10, B7.4 + B7.5): parametry aktivního inzulinu
/// (DIA / vrchol) uživatele — `GET` / `PUT /api/v1/iob/nastaveni`.
///
/// Zdroj pravdy je SERVER (pravidlo 0.8). Mobil si odpověď drží v cache
/// (`IobParametryService`) a počítá s ní IOB.

/// Jedna položka nastavení (aktuálně platná hodnota subtypu).
class IobPolozka {
  const IobPolozka({
    required this.subtyp,
    required this.diaMin,
    required this.peakMin,
    required this.zdroj,
    required this.predvolba,
    this.platneOd,
    this.poznamka,
  });

  final String subtyp;
  final int diaMin;
  final int peakMin;

  /// `migrace` | `vychozi_v1` | `uzivatel` | `spravce` | `sablona`.
  final String zdroj;

  /// `loop` | `aaps` | `vlastni` | `prevzato`.
  final String predvolba;
  final DateTime? platneOd;
  final String? poznamka;

  static IobPolozka? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final s = raw['insulin_subtype'];
    final d = raw['dia_min'];
    final p = raw['peak_min'];
    if (s is! String || d is! num || p is! num) return null;
    return IobPolozka(
      subtyp: s,
      diaMin: d.toInt(),
      peakMin: p.toInt(),
      zdroj: raw['zdroj'] is String ? raw['zdroj'] as String : '',
      predvolba: raw['predvolba'] is String ? raw['predvolba'] as String : '',
      platneOd: raw['platne_od'] is String
          ? DateTime.tryParse(raw['platne_od'] as String)?.toLocal()
          : null,
      poznamka: raw['poznamka'] is String ? raw['poznamka'] as String : null,
    );
  }
}

/// Varování ze serveru po uložení (např. `dia_pod_5h`).
class IobVarovani {
  const IobVarovani({required this.kod, this.subtyp, required this.zprava});

  final String kod;
  final String? subtyp;
  final String zprava;

  static IobVarovani? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final k = raw['kod'];
    if (k is! String) return null;
    return IobVarovani(
      kod: k,
      subtyp: raw['insulin_subtype'] as String?,
      zprava: raw['zprava'] is String ? raw['zprava'] as String : k,
    );
  }
}

/// Odpověď `GET` / `PUT /iob/nastaveni`.
class IobNastaveni {
  const IobNastaveni({
    required this.verze,
    required this.bezNastaveni,
    required this.parametry,
    required this.polozky,
    this.varovani = const <IobVarovani>[],
  });

  /// Mění se s každou změnou nastavení.
  final String verze;

  /// `true` = server nemá pro uživatele řádky ⇒ vrátil šablonu v1 (Loop).
  final bool bezNastaveni;

  /// Aktuálně platné parametry — VŽDY všech 6 subtypů.
  final IobTabulka parametry;
  final List<IobPolozka> polozky;
  final List<IobVarovani> varovani;

  /// Položka subtypu (null = server ji neposlal).
  IobPolozka? polozka(String subtyp) {
    for (final p in polozky) {
      if (p.subtyp == subtyp) return p;
    }
    return null;
  }

  /// Obranné čtení. Vadná odpověď (chybí verze / některý subtyp / matematicky
  /// nepoužitelné hodnoty) ⇒ [FormatException] — ⛔ nic se nepoužije napůl.
  static IobNastaveni fromJson(Object? raw) {
    if (raw is! Map) {
      throw const FormatException('iob/nastaveni: odpověď není objekt');
    }
    final verze = raw['verze'];
    if (verze == null || '$verze'.isEmpty) {
      throw const FormatException('iob/nastaveni: chybí verze');
    }
    final parametry = iobTabulkaZJson(raw['parametry']);
    if (parametry == null) {
      throw const FormatException('iob/nastaveni: vadné parametry');
    }
    final polozky = raw['polozky'] is List
        ? (raw['polozky'] as List)
            .map(IobPolozka.fromJson)
            .whereType<IobPolozka>()
            .toList()
        : const <IobPolozka>[];
    final varovani = raw['varovani'] is List
        ? (raw['varovani'] as List)
            .map(IobVarovani.fromJson)
            .whereType<IobVarovani>()
            .toList()
        : const <IobVarovani>[];
    return IobNastaveni(
      verze: '$verze',
      bezNastaveni: raw['bez_nastaveni'] == true,
      parametry: parametry,
      polozky: polozky,
      varovani: varovani,
    );
  }
}

/// Server odmítl hodnoty (422 `iob_parametry_neplatne`) — [zprava] je
/// hláška serveru pro uživatele.
class IobNastaveniOdmitnuto implements Exception {
  const IobNastaveniOdmitnuto(this.zprava, {this.kody = const <String>[]});

  final String zprava;
  final List<String> kody;

  @override
  String toString() => 'IobNastaveniOdmitnuto($kody): $zprava';
}

/// Jedna položka k uložení.
class IobPolozkaUlozit {
  const IobPolozkaUlozit({required this.subtyp, this.diaMin, this.peakMin});

  final String subtyp;

  /// U předvolby `vychozi` smí chybět (server dosadí šablonu).
  final int? diaMin;
  final int? peakMin;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'insulin_subtype': subtyp,
        if (diaMin != null) 'dia_min': diaMin,
        if (peakMin != null) 'peak_min': peakMin,
      };
}

class IobNastaveniApiClient {
  const IobNastaveniApiClient({required this.dio});

  final Dio dio;

  static const String cesta = '/api/v1/iob/nastaveni';

  /// `GET /iob/nastaveni`. Chyba sítě / serveru ⇒ výjimka (volající ji
  /// zpracuje — cache zůstane, nic se nepřepíše).
  Future<IobNastaveni> nacti({Duration? timeout}) async {
    final r = await dio.get<Map<String, dynamic>>(
      cesta,
      options: Options(receiveTimeout: timeout),
    );
    return IobNastaveni.fromJson(r.data);
  }

  /// `PUT /iob/nastaveni`. [predvolba] = `loop` | `aaps` | `vlastni` |
  /// `vychozi`. 422 ⇒ [IobNastaveniOdmitnuto] se zprávou serveru.
  Future<IobNastaveni> uloz({
    required List<IobPolozkaUlozit> polozky,
    required String predvolba,
    String? poznamka,
  }) async {
    try {
      final r = await dio.put<Map<String, dynamic>>(
        cesta,
        data: <String, dynamic>{
          'polozky': polozky.map((p) => p.toJson()).toList(),
          'predvolba': predvolba,
          'poznamka': poznamka,
        },
      );
      return IobNastaveni.fromJson(r.data);
    } on DioException catch (e) {
      if (e.response?.statusCode == 422) {
        throw odmitnutiZOdpovedi(e.response?.data);
      }
      rethrow;
    }
  }

  /// Převede tělo odpovědi 422 na [IobNastaveniOdmitnuto].
  ///
  /// 🪤 OPR-1b (2. 10. 2026, brána G5): globální handler serveru
  /// (`backend/main.py` `http_exception_handler`) balí slovníkový `detail`
  /// do klíče **`error`** (`{"error": {"kod", "zprava", "chyby"},
  /// "status_code": 422}`), ⛔ ne `detail`. Dřív se četlo jen `detail` ⇒
  /// appka při neplatném nastavení ukázala jen obecné
  /// „iob_parametry_neplatne" místo konkrétního důvodu. Teď se bere první
  /// slovník z `error` / `detail`, případně tělo samo (rozbalený tvar).
  @visibleForTesting
  static IobNastaveniOdmitnuto odmitnutiZOdpovedi(Object? data) {
    Object? detail;
    if (data is Map) {
      if (data['error'] is Map) {
        detail = data['error'];
      } else if (data['detail'] is Map) {
        detail = data['detail'];
      } else if (data['chyby'] is List || data['zprava'] is String) {
        detail = data;
      } else {
        detail = data['detail'] ?? data['error'];
      }
    }
    if (detail is Map) {
      final chyby = detail['chyby'];
      final kody = <String>[];
      final zpravy = <String>[];
      if (chyby is List) {
        for (final c in chyby) {
          if (c is Map) {
            if (c['kod'] is String) kody.add(c['kod'] as String);
            if (c['zprava'] is String) zpravy.add(c['zprava'] as String);
          }
        }
      }
      final hlavni = detail['zprava'] is String ? detail['zprava'] as String : '';
      final text = <String>[
        if (hlavni.isNotEmpty) hlavni,
        ...zpravy,
      ].join('\n');
      return IobNastaveniOdmitnuto(
        text.isEmpty ? 'iob_parametry_neplatne' : text,
        kody: kody,
      );
    }
    if (detail is String && detail.isNotEmpty) {
      return IobNastaveniOdmitnuto(detail);
    }
    return const IobNastaveniOdmitnuto('iob_parametry_neplatne');
  }
}
