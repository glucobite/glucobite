/// ⭐ VV-R1 B (29. 10. 2026) — pozvánky „člen domácnosti" (jen správce).
///
///   POST   /api/v1/household/invites       {note?} → 201 {id, code, invite_link, …}
///   GET    /api/v1/household/invites       → [{id, note, status, …}] (⛔ bez kódů)
///   DELETE /api/v1/household/invites/{id}  → 204 / 404 / 409 (použitá)
///
/// Kód + odkaz vrací server JEDINKRÁT (v DB je jen otisk). ⛔ Kód ani odkaz
/// se nelogují, neukládají ani neposílají do diagnostiky — žijí jen v paměti
/// stránky, dokud je člověk nezavře.
/// Návrh: `docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md`.
library;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

/// Cesta API pozvánek domácnosti.
const String kHouseholdInvitesPath = '/api/v1/household/invites';

/// Stav pozvánky ze serveru.
enum StavPozvanky {
  aktivni,
  pouzita,
  prosla,
  zrusena,

  /// Server poslal stav, který appka nezná (⛔ hádat).
  neznamy;

  static StavPozvanky zJson(Object? v) => switch (v) {
        'active' => aktivni,
        'used' => pouzita,
        'expired' => prosla,
        'revoked' => zrusena,
        _ => neznamy,
      };
}

DateTime? _cas(Object? v) => v is String ? DateTime.tryParse(v) : null;

/// Nově vytvořená pozvánka — ⭐ jediné místo, kde je kód vidět.
@immutable
class NovaPozvanka {
  const NovaPozvanka({
    required this.id,
    required this.kod,
    required this.odkaz,
    this.poznamka,
    this.platiDo,
  });

  final int id;
  final String kod;
  final String odkaz;
  final String? poznamka;
  final DateTime? platiDo;

  static NovaPozvanka zJson(Map<String, dynamic> j) => NovaPozvanka(
        id: (j['id'] as num).toInt(),
        kod: j['code'] as String,
        odkaz: (j['invite_link'] as String?) ?? '',
        poznamka: j['note'] as String?,
        platiDo: _cas(j['expires_at']),
      );

  /// ⛔ Kód do logu nepatří ani omylem (`debugPrint('$pozvanka')`).
  @override
  String toString() => 'NovaPozvanka(id: $id)';
}

/// Řádek seznamu pozvánek (⛔ bez kódu).
@immutable
class PolozkaPozvanky {
  const PolozkaPozvanky({
    required this.id,
    required this.stav,
    this.poznamka,
    this.platiDo,
    this.vytvoreno,
    this.pouzito,
    this.zruseno,
  });

  final int id;
  final StavPozvanky stav;
  final String? poznamka;
  final DateTime? platiDo;
  final DateTime? vytvoreno;
  final DateTime? pouzito;
  final DateTime? zruseno;

  static PolozkaPozvanky zJson(Map<String, dynamic> j) => PolozkaPozvanky(
        id: (j['id'] as num).toInt(),
        stav: StavPozvanky.zJson(j['status']),
        poznamka: j['note'] as String?,
        platiDo: _cas(j['expires_at']),
        vytvoreno: _cas(j['created_at']),
        pouzito: _cas(j['used_at']),
        zruseno: _cas(j['revoked_at']),
      );
}

/// Klient pozvánek (autentizované Dio s JWT).
class HouseholdInvitesApi {
  HouseholdInvitesApi({required this.dio});

  final Dio dio;

  Future<NovaPozvanka> vytvor({String? poznamka}) async {
    final p = poznamka?.trim();
    final r = await dio.post<dynamic>(
      kHouseholdInvitesPath,
      data: <String, dynamic>{
        if (p != null && p.isNotEmpty) 'note': p,
      },
    );
    return NovaPozvanka.zJson(Map<String, dynamic>.from(r.data as Map));
  }

  Future<List<PolozkaPozvanky>> seznam() async {
    final r = await dio.get<dynamic>(kHouseholdInvitesPath);
    final data = r.data;
    if (data is! List) return const <PolozkaPozvanky>[];
    return [
      for (final e in data)
        if (e is Map) PolozkaPozvanky.zJson(Map<String, dynamic>.from(e)),
    ];
  }

  Future<void> zrus(int id) async {
    await dio.delete<dynamic>('$kHouseholdInvitesPath/$id');
  }
}
