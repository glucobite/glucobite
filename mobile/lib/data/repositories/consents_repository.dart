/// Consent (D-01) — repozitář nad ConsentsApiClient. Vzor: ProfileRepository.
/// Navíc normalizuje různé možné tvary odpovědi serveru na mapu purpose→granted,
/// aby obrazovka nemusela řešit tvar JSON.
library;
import 'package:flutter/foundation.dart';

import 'package:mobile/core/services/crash_reporter.dart';
import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/remote/consents_api_client.dart';

class ConsentsRepository {
  ConsentsRepository({
    required this.apiClient,
    Future<void> Function(bool granted)? crashConsentMirror,
  }) : _crashConsentMirror = crashConsentMirror;

  final ConsentsApiClient apiClient;

  /// ⭐ M57 / Q19 B: kam se zrcadlí stav účelu [crashReportsPurpose].
  /// `null` = [CrashReporter.instance] (`updateConsent`). Test sem dává
  /// vlastní instanci `CrashReporter`.
  final Future<void> Function(bool granted)? _crashConsentMirror;

  /// Účel „Hlášení chyb a pádů" (kontrakt s `backend/models/consent_purpose.py`).
  static const String crashReportsPurpose = 'crash_reports';

  /// Načti PLNÝ stav souhlasů (včetně `needs_reconsent` a udělené verze).
  ///
  /// [getGrantedMap] je zúžení tohohle na mapu purpose→granted; kdo potřebuje
  /// vědět, že se změnilo znění textu, sáhne sem.
  Future<List<ConsentState>> getStates() async => (await getSnapshot()).states;

  /// ⭐ Stav souhlasů **i se seznamem zastavených účelů** — ⭐ JEDNÍM dotazem.
  ///
  /// ⚖️ Varianta C3 (18. 9. 2026): server u účelů po lhůtě zastaví zpracování
  /// a v odpovědi to **řekne**. ⛔ Kdyby se na to appka musela ptát druhým
  /// voláním, jedno z nich by se dřív nebo později vynechalo a obrazovka by
  /// ukazovala zastaralý stav. ⭐⭐ *Dva seznamy téhož se vždycky rozejdou.*
  ///
  /// ⚠️ Starší backend pole `zastavene_ucely` neposílá ⇒ prázdný seznam
  /// = ⭐ „nic se nezastavuje". To je **správně**: dokud server neumí
  /// zastavovat, ⛔ není co hlásit.
  Future<ConsentSnapshot> getSnapshot() async {
    final raw = await apiClient.getStates();
    final states = _normalizeFull(raw);
    await _syncDiagnosticsConsent(
      states.any((s) => s.purpose == ErrorTelemetry.consentPurpose && s.granted),
    );
    // ⭐ M57 / Q19 B: stejně i hlášení pádů. Účel v odpovědi chybí ⇒
    // „neudělen" ⇒ nic se neposílá (fail-closed, soukromí má přednost).
    await _syncCrashConsent(
      states.any((s) => s.purpose == crashReportsPurpose && s.granted),
    );
    return ConsentSnapshot(
      states: states,
      stopped: _normalizeStopped(raw),
      lhuta: _normalizeLhuta(raw),
    );
  }

  /// Aktuální TEXTY souhlasů ze serveru (znění + verze + hash).
  /// Nikdy se nepoužívají texty natvrdo z appky — viz [ConsentTexts].
  Future<ConsentTexts> getTexts({String locale = 'cs'}) async {
    final raw = await apiClient.getTexts(locale: locale);
    return parseConsentTexts(raw, fallbackLocale: locale);
  }

  /// Načti stav všech souhlasů jako mapu purpose→granted (true = udělen).
  /// Chybějící účely v mapě prostě nejsou → obrazovka je bere jako false.
  ///
  /// VEDLEJŠÍ EFEKT (2026-08): zrcadlí stav účelu `analytics_diagnostics` do
  /// SharedPreferences cache, ze které si ho čte [ErrorTelemetry] — i
  /// z BACKGROUND isolátu, kde se na server zeptat nejde. Tohle je JEDINÉ
  /// místo v appce, které stav souhlasů zná, takže je to jediné správné
  /// místo pro naplnění cache. Když účel v odpovědi CHYBÍ, bere se to jako
  /// „neudělen" ⇒ fail-closed (neodesílá se nic).
  Future<Map<String, bool>> getGrantedMap() async {
    // Jedna cesta parsování pro celou appku — [getStates] uvnitř zrcadlí i
    // diagnostickou cache, takže se tady nesmí obcházet.
    final states = await getStates();
    return <String, bool>{for (final s in states) s.purpose: s.granted};
  }

  /// Uděl souhlas (POST). [version]/[locale] jde do těla dle backend kontraktu.
  /// [textHash] posílá re-consent obrazovka (otisk textu, který uživatel viděl).
  Future<void> grant(
    String purpose, {
    required String version,
    String? locale,
    String? textHash,
  }) async {
    await apiClient.grant(
      purpose: purpose,
      version: version,
      locale: locale,
      textHash: textHash,
    );
    if (purpose == ErrorTelemetry.consentPurpose) {
      await _syncDiagnosticsConsent(true);
    }
    if (purpose == crashReportsPurpose) {
      await _syncCrashConsent(true);
    }
  }

  /// Odvolej souhlas (POST /{purpose}/revoke).
  ///
  /// U `analytics_diagnostics` se navíc OKAMŽITĚ zahodí lokální fronta chyb —
  /// odvolání souhlasu musí zabrat hned, ne až po dalším startu appky.
  Future<void> revoke(
    String purpose, {
    bool potvrzujiVypnutiSberu = false,
  }) async {
    await apiClient.revoke(
      purpose,
      potvrzujiVypnutiSberu: potvrzujiVypnutiSberu,
    );
    if (purpose == ErrorTelemetry.consentPurpose) {
      await _syncDiagnosticsConsent(false);
      // …a smaž i to, co už na serveru leží. Bez tohohle by odvolání
      // znamenalo jen „nic dalšího nepřibude" a nasbíraná diagnostika by
      // ležela až do konce retence. Best-effort (offline → smaže retence).
      try {
        await ErrorTelemetry.instance.purgeServerSide();
      } catch (e) {
        debugPrint('[ConsentsRepository] diag purge failed: $e');
      }
    }
    // ⭐ M57 / Q19 B: odvolání „Hlášení chyb a pádů" zabere HNED — lokální
    // kopie souhlasu na false a offline fronta hlášení se zahodí.
    if (purpose == crashReportsPurpose) {
      await _syncCrashConsent(false);
    }
  }

  /// Best-effort zrcadlo souhlasu `crash_reports` do `CrashReporter`.
  /// ⛔ Selhání nesmí shodit obrazovku souhlasů (bez zápisu zůstane
  /// předchozí stav; výchozí je „neposílat").
  ///
  /// ⭐ Strop 3 s (26. 9. 2026, V4-TESTY-OPRAVA): zápis jde do Keystore
  /// (`FlutterSecureStorage`) a ten na některých telefonech umí viset.
  /// Bez stropu by se obrazovka Souhlasů točila na kolečku navždy —
  /// přesně to se stalo ve widget testech. Po stropu zápis doběhne
  /// (nebo nedoběhne) na pozadí; do té doby platí předchozí stav.
  static const Duration _stropZrcadla = Duration(seconds: 3);

  Future<void> _syncCrashConsent(bool granted) async {
    try {
      final mirror = _crashConsentMirror;
      if (mirror != null) {
        await mirror(granted).timeout(_stropZrcadla);
      } else {
        await CrashReporter.instance
            .updateConsent(granted)
            .timeout(_stropZrcadla);
      }
    } catch (e) {
      debugPrint('[ConsentsRepository] crash consent mirror failed: $e');
    }
  }

  /// Best-effort zápis do cache — selhání NIKDY nesmí shodit consent
  /// obrazovku (cache je jen optimalizace; bez ní je stav „neznámý" a
  /// telemetrie fail-closed mlčí).
  Future<void> _syncDiagnosticsConsent(bool granted) async {
    try {
      await ErrorTelemetry.instance.updateConsentCache(granted);
    } catch (e) {
      debugPrint('[ConsentsRepository] diag consent cache failed: $e');
    }
  }
}

/// Normalizuje odpověď /consents na seznam [ConsentState]. Odolné vůči tvaru:
///   • `[{"purpose":"x","granted":true,"needs_reconsent":false,...}, ...]`
///   • `{"consents":[...]}` / `{"items":[...]}` / `{"data":[...]}`  ← dnešní server
///   • `{"x":{"granted":true}, "y":true, ...}` (keyed by purpose)
///
/// `needs_reconsent` chybí ⇒ `false` (starší server / jiný tvar) — tzn. appka
/// se NEZEPTÁ. Fail-open je tady záměr: raději se nezeptat než otravovat na
/// základě neznámého tvaru odpovědi.
/// Stav souhlasů + co server zastavil — ⭐ z JEDNOHO volání.
class ConsentSnapshot {
  const ConsentSnapshot({
    required this.states,
    required this.stopped,
    this.lhuta = const LhutaObnoveni(),
  });

  final List<ConsentState> states;

  /// ⛔ Účely, u kterých server zastavil zpracování po lhůtě (varianta C3).
  /// ⭐ Prázdný seznam = nic se nezastavuje (⛔ ne „nevíme").
  final List<ConsentStoppedPurpose> stopped;

  /// ⏱️ Kolik zbývá a co se stane — ⭐ **ze serveru**.
  /// ⛔ Výchozí hodnota je **vypnuto** ⇒ starší backend ⇒ appka o lhůtě mlčí.
  final LhutaObnoveni lhuta;
}

/// ⭐ Parsuje blok `lhuta` z `GET /api/v1/consents`.
///
/// ⛔ **Tolerantně.** Starší backend blok neposílá vůbec ⇒ vrací se
/// „vypnuto" a appka o lhůtě ⛔ nepromluví — ⭐ což je **správně**: server,
/// který lhůtu neumí, ji ani neuplatní.
///
/// 🪤 `zapnuto` se bere ⛔ JEN jako doslovné `true`. Jakýkoli jiný tvar
/// (`"true"`, `1`, chybí) ⇒ **vypnuto**. ⭐ U věty, která někoho straší
/// zastavením, je jediné bezpečné výchozí chování **mlčet**.
/// ⭐ Testovací vstup do [_normalizeLhuta].
///
/// 🪤 Parser je privátní schválně — ⛔ nikdo mimo tenhle soubor ho volat
/// nemá. ⭐ Ale otestovat ho **musíme**, a to nad skutečnou funkcí, ⛔ ne
/// nad její kopií v testu. ⭐⭐ *Test, který měří kopii, netvrdí o kódu nic.*
@visibleForTesting
LhutaObnoveni parseLhutaProTest(dynamic raw) => _normalizeLhuta(raw);

LhutaObnoveni _normalizeLhuta(dynamic raw) {
  if (raw is! Map) return const LhutaObnoveni();
  final blok = raw['lhuta'];
  if (blok is! Map) return const LhutaObnoveni();
  if (blok['zapnuto'] != true) return const LhutaObnoveni();

  final lhutaDnu = blok['lhuta_dnu'];
  final zbyva = <String, int>{};
  final rawZbyva = blok['zbyva_dnu'];
  if (rawZbyva is Map) {
    for (final e in rawZbyva.entries) {
      final v = e.value;
      if (v is int) {
        // ⭐ Záporné číslo by znamenalo „už je po lhůtě" — to ⛔ NENÍ odpočet,
        // na to je `zastavene_ucely`. Podlaha na 0.
        zbyva['${e.key}'] = v < 0 ? 0 : v;
      } else if (v is num) {
        final i = v.toInt();
        zbyva['${e.key}'] = i < 0 ? 0 : i;
      }
    }
  }
  List<String> seznam(dynamic x) => <String>[
        if (x is List)
          for (final s in x)
            if (s is String && s.isNotEmpty) s,
      ];
  return LhutaObnoveni(
    zapnuto: true,
    lhutaDnu: lhutaDnu is int
        ? lhutaDnu
        : (lhutaDnu is num ? lhutaDnu.toInt() : null),
    zastavitelne: List.unmodifiable(seznam(blok['zastavitelne'])),
    nikdyNezastavime: List.unmodifiable(seznam(blok['nikdy_nezastavime'])),
    zbyvaDnu: Map.unmodifiable(zbyva),
  );
}

/// ⭐ Parsuje `zastavene_ucely` z odpovědi `GET /api/v1/consents`.
///
/// ⛔ **Tolerantně, a to schválně.** Starší backend pole neposílá, novější
/// může přidat další klíče. ⚠️ Kdyby tenhle parser byl přísný, rozbila by se
/// celá obrazovka Souhlasy kvůli poli, které je jen **doplňkové**.
/// ⭐ Položka bez `purpose` nebo bez `duvod` se **přeskočí** — ⛔ raději o ni
/// přijít než ukázat prázdný řádek „něco se zastavilo, ale nevíme co".
List<ConsentStoppedPurpose> _normalizeStopped(dynamic raw) {
  if (raw is! Map) return const [];
  final list = raw['zastavene_ucely'];
  if (list is! List) return const [];
  final out = <ConsentStoppedPurpose>[];
  for (final item in list) {
    if (item is! Map) continue;
    final purpose = item['purpose'];
    final duvod = item['duvod'];
    if (purpose is! String || purpose.isEmpty) continue;
    if (duvod is! String || duvod.trim().isEmpty) continue;
    final dnu = item['dnu_po_lhute'];
    out.add(
      ConsentStoppedPurpose(
        purpose: purpose,
        duvod: duvod.trim(),
        dnuPoLhute: dnu is int ? dnu : (dnu is num ? dnu.toInt() : null),
      ),
    );
  }
  return List.unmodifiable(out);
}

List<ConsentState> _normalizeFull(dynamic raw) {
  final out = <ConsentState>[];
  if (raw == null) return out;

  List<dynamic>? asList;
  if (raw is List) {
    asList = raw;
  } else if (raw is Map) {
    final nested =
        raw['consents'] ?? raw['items'] ?? raw['data'] ?? raw['results'];
    if (nested is List) {
      asList = nested;
    } else {
      // Mapa keyed by purpose (hodnota = bool nebo objekt se stavem).
      raw.forEach((key, value) {
        if (key is String && key.isNotEmpty) {
          out.add(ConsentState(
            purpose: key,
            granted: _isGranted(value),
            needsReconsent: _needsReconsent(value),
            version: _consentVersion(value),
          ),);
        }
      });
      return out;
    }
  }

  if (asList != null) {
    for (final item in asList) {
      if (item is Map) {
        final purpose =
            (item['purpose'] ?? item['key'] ?? item['name'])?.toString();
        if (purpose != null && purpose.isNotEmpty) {
          out.add(ConsentState(
            purpose: purpose,
            granted: _isGranted(item),
            needsReconsent: _needsReconsent(item),
            version: _consentVersion(item),
          ),);
        }
      }
    }
  }
  return out;
}

/// Přečte příznak `needs_reconsent` (server ho posílá jen u granted účelů).
bool _needsReconsent(dynamic value) {
  if (value is! Map) return false;
  final flag = value['needs_reconsent'] ?? value['needsReconsent'];
  if (flag is bool) return flag;
  if (flag is String) return flag.toLowerCase() == 'true';
  return false;
}

/// Verze textu, na kterou uživatel kýval (int / „3" / „3.0" / null).
int? _consentVersion(dynamic value) {
  if (value is! Map) return null;
  final v = value['version'] ?? value['consent_version'];
  if (v is int) return v;
  if (v is double) return v.round();
  if (v is String) {
    final direct = int.tryParse(v.trim());
    if (direct != null) return direct;
    final asDouble = double.tryParse(v.trim());
    if (asDouble != null) return asDouble.round();
  }
  return null;
}

/// Vyhodnotí „je souhlas udělen?" z různých reprezentací hodnoty.
bool _isGranted(dynamic value) {
  if (value is bool) return value;
  if (value is String) {
    final s = value.toLowerCase();
    return s == 'granted' || s == 'active' || s == 'accepted' || s == 'true';
  }
  if (value is Map) {
    final flag = value['granted'] ??
        value['is_granted'] ??
        value['active'] ??
        value['enabled'];
    if (flag is bool) return flag;
    final status =
        (value['status'] ?? value['state'])?.toString().toLowerCase();
    if (status != null && status.isNotEmpty) {
      return status == 'granted' ||
          status == 'active' ||
          status == 'accepted' ||
          status == 'true';
    }
    // Časové značky: udělen, když existuje granted_at a chybí revoked_at.
    final grantedAt = value['granted_at'];
    final revokedAt = value['revoked_at'];
    if (grantedAt != null) return revokedAt == null;
  }
  return false;
}
