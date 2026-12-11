/// 🔌 SYAI — B-2 (KONTROLA vlny Syai, 27. 10. 2026): smí se měření Syai
/// poslat na TENTO server?
///
/// ## Problém
/// Server starší než 1.48.0 (nebo „Tvůj server" se starší verzí) zdroj
/// `syai_app` nezná: vrátí 201, ale položky odmítne (`rejected_items`, kód
/// `unknown_source`). Push z pozadí přitom kurzor posunul po JAKÉMKOLI
/// 200/201 ⇒ po upgradu serveru se hodnoty už nikdy neodeslaly.
///
/// ## Pravidlo (⛔ alarm na tomhle NIKDY nezávisí — alarm čte frontu přímo)
///   * Syai se posílá a kurzor posouvá JEN když server ve
///     `GET /api/v1/version-info` hlásí `modules.cgm_syai: true`.
///   * Bez `modules` (starý server) nebo `cgm_syai` ≠ true ⇒ ⛔ posílat,
///     kurzor stojí — data zůstávají ve frontě (V-1) i v lokální DB.
///   * Odpověď 200/201, kde server položku odmítl s `unknown_source` ⇒
///     kurzor stojí a appka řekne proč (DK11, stránka Syai).
///
/// ⛔ Čisté funkce + prefs; síť dělá volající (`background_cgm_service`).
library;

import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_klice.dart';

/// Kód odmítnutí položky, kterou server nezná (backend `schemas/glucose.py`
/// `REJECT_CODE_UNKNOWN_SOURCE`).
const String kSyaiKodNeznamyZdroj = 'unknown_source';

/// Název modulu ve `version-info` `modules` (backend `server_modules()`).
const String kSyaiModulServeru = 'cgm_syai';

/// Uložená podpora Syai pro jeden server.
class SyaiServerPodpora {
  const SyaiServerPodpora({
    required this.origin,
    required this.podporuje,
    required this.overenoMs,
  });

  final String origin;
  final bool podporuje;
  final int overenoMs;

  /// Platí ještě (ano 6 h, ne 1 h — po upgradu serveru se to brzy zjistí)?
  bool platiK(DateTime ted) {
    final platnost = podporuje
        ? SyaiKlice.platnostPodporyAno
        : SyaiKlice.platnostPodporyNe;
    final stari = ted.millisecondsSinceEpoch - overenoMs;
    return stari >= 0 && stari < platnost.inMilliseconds;
  }

  String zakoduj() => '$origin|${podporuje ? 1 : 0}|$overenoMs';

  static SyaiServerPodpora? dekoduj(String? s) {
    if (s == null) return null;
    final i = s.lastIndexOf('|');
    if (i <= 0) return null;
    final j = s.lastIndexOf('|', i - 1);
    if (j <= 0) return null;
    final ms = int.tryParse(s.substring(i + 1));
    final b = s.substring(j + 1, i);
    if (ms == null || (b != '0' && b != '1')) return null;
    return SyaiServerPodpora(
      origin: s.substring(0, j),
      podporuje: b == '1',
      overenoMs: ms,
    );
  }

  /// Uložená podpora pro [origin] (jiný server ⇒ `null`).
  static SyaiServerPodpora? zPrefs(SharedPreferences prefs, String origin) {
    final p = dekoduj(prefs.getString(SyaiKlice.prefServerPodpora));
    return p != null && p.origin == origin ? p : null;
  }

  static Future<void> uloz(
    SharedPreferences prefs, {
    required String origin,
    required bool podporuje,
    required DateTime ted,
  }) =>
      prefs.setString(
        SyaiKlice.prefServerPodpora,
        SyaiServerPodpora(
          origin: origin,
          podporuje: podporuje,
          overenoMs: ted.millisecondsSinceEpoch,
        ).zakoduj(),
      );
}

/// Podpora Syai z těla `version-info`: `true` jen při `modules.cgm_syai ==
/// true`; tělo GlucoBite serveru bez `modules` / bez klíče ⇒ `false` (starý
/// server ⇒ ⛔ posílat). Tělo, které není odpověď GlucoBite serveru ⇒ `null`
/// (nevíme).
bool? syaiPodporaZVersionInfo(Object? telo) {
  Object? data = telo;
  if (data is String) {
    try {
      data = jsonDecode(data);
    } on FormatException {
      return null;
    }
  }
  if (data is! Map || data['min_supported_version'] is! String) return null;
  final m = data['modules'];
  if (m is! Map) return false;
  return m[kSyaiModulServeru] == true;
}

/// Odmítl server v odpovědi na push nějakou položku jako neznámý zdroj?
/// (⭐ stačí jedna — kurzor by ji jinak přeskočil; zbytek server dedupuje
/// podle `idempotency_key`, takže opakované odeslání nic nezdvojí.)
bool syaiOdmitnutNeznamyZdroj(Object? telo) {
  Object? data = telo;
  if (data is String) {
    if (data.isEmpty) return false;
    try {
      data = jsonDecode(data);
    } on FormatException {
      return false;
    }
  }
  if (data is! Map) return false;
  final pocet = data['rejected_unknown_source_count'];
  if (pocet is num && pocet > 0) return true;
  final r = data['rejected_items'];
  if (r is! List) return false;
  for (final x in r) {
    if (x is Map && x['code'] == kSyaiKodNeznamyZdroj) return true;
  }
  return false;
}

/// Zapíše / smaže důvod, proč push Syai stojí (DK11 — stránka Syai).
Future<void> syaiZapisStavPushe(SharedPreferences prefs, String? stav) async {
  if (stav == null) {
    if (prefs.containsKey(SyaiKlice.prefStavPushe)) {
      await prefs.remove(SyaiKlice.prefStavPushe);
    }
    return;
  }
  if (prefs.getString(SyaiKlice.prefStavPushe) != stav) {
    await prefs.setString(SyaiKlice.prefStavPushe, stav);
  }
}
