/// 🔗 Vydané odkazy na zprávu pro lékaře — stav ze serveru + URL z telefonu.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔴 PROČ TENHLE SOUBOR VZNIKL (19. 9. 2026)
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Potvrzení před vytvořením odkazu slibovalo *„kdykoli ho můžete zneplatnit
/// v seznamu vydaných odkazů"*. ⛔ Takový seznam v appce **nebyl** a
/// `POST /export/tokens/{id}/revoke` (existuje od července) appka ⛔ nikdy
/// nevolala — ⛔ ani neměla odkud vzít `id`.
///
/// ⚖️ A je to přitom ta věc, kterou právní rozbor označil za **nejcitlivější
/// větu celého souhlasu**: odvolání souhlasu ⛔ samo nezneplatní odkazy, které
/// už byly vydány — *na to je samostatná akce*. Ta akce ⛔ neměla UI.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔒 PROČ URL DRŽÍ TELEFON A ⛔ NE SERVER
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Plaintext token jde ze serveru ven ⭐ **jen jednou**, při vytvoření.
/// V databázi je od migrace 0053 uložený ⛔ pouze jako **SHA-256 otisk**.
/// ⇒ Server ten odkaz ⛔ **fyzicky nemůže ukázat znovu**, i kdyby chtěl.
///
/// ⭐ Je to **záměr, ⛔ ne nedodělek**: únik databáze tím ⛔ nedá použitelné
/// veřejné odkazy na zdravotní data.
///
/// ⇒ Dělba práce:
///   • **server** = pravda o STAVU (kdy vyprší, kolikrát otevřeno, zrušeno?)
///   • **telefon** = URL, kterou měl v ruce při vytvoření
///
/// ⚠️ ⛔ Po reinstalaci appky URL ⛔ nebude — a to se ⭐ **řekne nahlas**,
/// ⛔ nezamlčí. Zneplatnit takový odkaz jde pořád (to je to důležité).
///
/// 🔐 URL se ukládá do **`flutter_secure_storage`**, ⛔ ne do SharedPreferences:
/// je to odkaz na zdravotní data bez přihlášení — tedy stejná citlivost jako
/// přihlašovací token.
library;

import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'package:mobile/data/remote/api_client.dart';

/// Stav odkazu tak, jak ho spočítal **server**.
/// ⛔ Appka si ho ⛔ neodvozuje sama — jinak by se ty dva výpočty rozešly.
enum StavOdkazu { aktivni, vyprsel, zneplatnen, neznamy }

StavOdkazu _stavZeServeru(String? raw) {
  switch (raw) {
    case 'aktivni':
      return StavOdkazu.aktivni;
    case 'vyprsel':
      return StavOdkazu.vyprsel;
    case 'zneplatnen':
      return StavOdkazu.zneplatnen;
    default:
      // ❔ Novější server, starší appka. ⛔ Netvrdíme „aktivní" — to by
      // vypadalo, že odkaz svítí, i kdyby byl dávno zrušený.
      return StavOdkazu.neznamy;
  }
}

@immutable
class VydanyOdkaz {
  const VydanyOdkaz({
    required this.id,
    required this.periodDays,
    required this.createdAt,
    required this.expiresAt,
    required this.stav,
    required this.accessCount,
    this.revokedAt,
    this.lastAccessedAt,
    this.excludedSources = const [],
    this.url,
  });

  final int id;
  final int periodDays;
  final DateTime? createdAt;
  final DateTime? expiresAt;
  final StavOdkazu stav;

  /// Kolikrát odkaz někdo otevřel. ⭐ `0` je **výsledek** (nikdo), ⛔ ne
  /// „nevíme".
  final int accessCount;

  final DateTime? revokedAt;
  final DateTime? lastAccessedAt;
  final List<String> excludedSources;

  /// URL z telefonu. ❔ `null` = appka ji nemá (jiné zařízení nebo
  /// reinstalace). ⛔ Server ji dodat ⛔ neumí — viz hlavička.
  final String? url;

  bool get jdeSdilet => url != null && stav == StavOdkazu.aktivni;
  bool get jdeZneplatnit =>
      stav == StavOdkazu.aktivni || stav == StavOdkazu.neznamy;

  /// Zbývající čas. ❔ `null`, když se nedá spočítat.
  Duration? get zbyva {
    final e = expiresAt;
    if (e == null) return null;
    final d = e.difference(DateTime.now());
    return d.isNegative ? Duration.zero : d;
  }
}

class VydaneOdkazyRepository {
  /// ⭐ Bere rovnou `Dio` z `ApiClient` — ⛔ ne celý `ApiClient`. Je to ten
  /// **stejný** objekt i s přihlašovacími interceptory, ⭐ ale jde napodobit
  /// v testu bez platform channels (cookie jar sahá na disk).
  VydaneOdkazyRepository({required this.dio, FlutterSecureStorage? uloziste})
      : _uloziste = uloziste ?? const FlutterSecureStorage();

  /// Pohodlný konstruktor pro appku.
  factory VydaneOdkazyRepository.zApiClienta(ApiClient api) =>
      VydaneOdkazyRepository(dio: api.dio);

  final Dio dio;
  final FlutterSecureStorage _uloziste;

  /// 🔐 Klíč v trezoru. ⛔ Nepřejmenovávat — po přejmenování by appka
  /// ztratila odkazy, které už vydala, a ⛔ neřekla by proč.
  static const String klicUloziste = 'report_odkazy_v1';

  static const String _cesta = '/api/v1/export/tokens';

  /// Zapamatuje si URL k odkazu, který právě vznikl.
  ///
  /// 🔴 Volá se ⭐ hned po `POST /export/generate` — je to **jediný okamžik**,
  /// kdy appka plaintext odkaz vůbec vidí.
  ///
  /// ⭐ Fail-open: když se uložení nepovede, ⛔ NEHÁZÍ. Report je to, kvůli
  /// čemu člověk jde k lékaři — ⛔ nesmí spadnout kvůli poznámce.
  Future<void> zapamatujUrl(int id, String url) async {
    if (id <= 0 || url.isEmpty) return;
    try {
      final mapa = await _nactiUrl();
      mapa['$id'] = url;
      await _uloziste.write(
        key: klicUloziste,
        value: jsonEncode(mapa),
      );
    } catch (e) {
      debugPrint('[Odkazy] URL se nepodařilo uložit: $e');
    }
  }

  Future<Map<String, String>> _nactiUrl() async {
    try {
      final raw = await _uloziste.read(key: klicUloziste);
      if (raw == null || raw.isEmpty) return <String, String>{};
      final dynamic dek = jsonDecode(raw);
      if (dek is! Map) return <String, String>{};
      return <String, String>{
        for (final e in dek.entries)
          if (e.value is String) '${e.key}': e.value as String,
      };
    } catch (e) {
      // 🪤 Rozbité úložiště ⛔ NESMÍ shodit obrazovku. Seznam se ukáže
      // bez URL — ⭐ a zneplatnit půjde pořád, což je to podstatné.
      debugPrint('[Odkazy] uložené URL nejdou přečíst: $e');
      return <String, String>{};
    }
  }

  /// Seznam ze serveru, doplněný o URL z telefonu.
  Future<List<VydanyOdkaz>> nacti() async {
    final resp = await dio.get<Map<String, dynamic>>(_cesta);
    final urlMapa = await _nactiUrl();
    final raw = resp.data?['odkazy'];
    if (raw is! List) return const [];
    final out = <VydanyOdkaz>[];
    for (final item in raw) {
      if (item is! Map) continue;
      final id = item['id'];
      if (id is! int) continue;
      out.add(VydanyOdkaz(
        id: id,
        periodDays: item['period_days'] is int ? item['period_days'] as int : 0,
        createdAt: DateTime.tryParse('${item['created_at'] ?? ''}')?.toLocal(),
        expiresAt: DateTime.tryParse('${item['expires_at'] ?? ''}')?.toLocal(),
        revokedAt: DateTime.tryParse('${item['revoked_at'] ?? ''}')?.toLocal(),
        lastAccessedAt:
            DateTime.tryParse('${item['last_accessed_at'] ?? ''}')?.toLocal(),
        accessCount:
            item['access_count'] is int ? item['access_count'] as int : 0,
        excludedSources: <String>[
          if (item['excluded_sources'] is List)
            for (final s in item['excluded_sources'] as List) '$s',
        ],
        stav: _stavZeServeru(item['stav'] as String?),
        url: urlMapa['$id'],
      ),);
    }
    return List.unmodifiable(out);
  }

  /// Zneplatní odkaz. ⚠️ Vyhazuje — volající musí říct, že to selhalo.
  ///
  /// ⛔ Tady ⛔ NENÍ fail-open: tohle je úkon, o kterém člověk musí vědět,
  /// jestli proběhl. ⭐⭐ *Tiché selhání zrušení odkazu je horší než chyba.*
  Future<void> zneplatni(int id) async {
    await dio.post<dynamic>('$_cesta/$id/revoke');
  }
}
