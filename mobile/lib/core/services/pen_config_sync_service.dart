import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart' show PenConfig;
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/pen_configs_api_client.dart';

/// M3-003 Vlna D (2026-07-30): serverová ZÁLOHA konfigurace per.
///
/// PROBLÉM: kanonický `PenConfig` (název, typ inzulínu, **stav náplně**,
/// počítadlo jehly) žije jen ve `FlutterSecureStorage` (`pen_configs`). Ta se
/// NEPŘENÁŠÍ na nový telefon (Keystore je per-zařízení + `data_extraction_rules`
/// vylučuje sharedpref z backupu) → uživatel nevratně ztratí „zbývá 120 U,
/// jehla 3. vpich, náplň vyměněna 25. 7.".
///
/// ŘEŠENÍ: push aktuálního stavu na `PUT /api/v1/pens/configs` po každé lokální
/// změně + pull z `GET /api/v1/pens/configs` při obnově.
///
/// ⚠️ KONFLIKTNÍ PRAVIDLO — LOKÁL VŽDY VYHRÁVÁ:
/// odečet náplně běží OFFLINE z NFC, takže lokální `cartridgeRemainingU` je
/// vždycky „živější" než serverová kopie. [pullIfEmpty] proto stahuje **jen
/// když lokálně NENÍ ani jedno pero** (fresh install / nový telefon). Jinak se
/// pouze pushuje. Serverová hodnota tedy NIKDY nepřepíše lokální stav náplně
/// ani počítadlo jehly.
///
/// Fail-open: offline / 401 / 5xx nesmí zablokovat práci s perem — všechno je
/// obalené try/catch a nikdy to nevyhazuje.
///
/// NESAHÁ na NFC čtení ani na `InsulinCartridgeService` — jen čte VÝSLEDEK
/// (`UserSettingsService.getPenConfigs`) a posílá ho na server.
class PenConfigSyncService {
  PenConfigSyncService({
    required PenConfigsApiClient api,
    required UserSettingsService settings,
    AccountScope? accountScope,
  })  : _api = api,
        _settings = settings,
        _accountScope = accountScope;

  final PenConfigsApiClient _api;
  final UserSettingsService _settings;

  /// P-01: `pen_configs` v secure storage NEJSOU account-scoped a wipe-on-switch
  /// je (zatím) nemaže. Bez guardu by po přepnutí účtu na sdíleném telefonu
  /// push nahrál pera účtu A do účtu B. Držíme si proto „vlastníka" lokální
  /// sady per a při neshodě NEPUSHUJEME (server zůstane čistý).
  final AccountScope? _accountScope;

  /// SharedPreferences klíč: id účtu, kterému patří lokální `pen_configs`.
  static const _ownerKey = 'pen_configs_owner_user_id';

  /// Sloučení rychlé série změn (NFC import → odečet náplně → inkrement jehly)
  /// do jednoho PUTu.
  static const _debounceDelay = Duration(seconds: 3);

  /// Throttle pro NEvynucené pushe (periodický reconcile ze sync cyklu).
  static const _minInterval = Duration(minutes: 5);

  /// Jak dlouho po „prázdném" pullu (server nic nemá / uživatel pero nepoužívá)
  /// nezkoušet znovu — ať sync cyklus nedělá zbytečný GET každou minutu.
  static const _emptyPullBackoff = Duration(hours: 6);

  Timer? _debounce;
  DateTime? _lastPush;
  DateTime? _lastEmptyPull;
  bool _pushInFlight = false;

  /// Guard: během aplikace pullu voláme `setPenConfigs`, což spustí hook
  /// [onLocalChange] → bez guardu bychom hned pushovali zpět to, co jsme právě
  /// stáhli.
  bool _applyingPull = false;

  // ─────────────────────────────────────────────────────────── hooks z settings
  /// Zavolá se z [UserSettingsService.setPenConfigs] (= JEDINÉ místo, kde se
  /// `pen_configs` zapisují — pokrývá NFC import, výměnu náplně/jehly, ruční
  /// korekci, přidání i smazání pera).
  void onLocalChange() {
    if (_applyingPull) return;
    _debounce?.cancel();
    _debounce = Timer(_debounceDelay, () {
      unawaited(push(force: true));
    });
  }

  /// Zavolá se z [UserSettingsService.removePenConfig] — samotný push server
  /// záměrně NEMAŽE (chybějící pero v PUTu ≠ smazané), takže tombstone musíme
  /// poslat explicitně, jinak by se smazané pero vrátilo při obnově.
  void onLocalRemove(String penId) {
    if (_applyingPull || penId.isEmpty) return;
    unawaited(_deleteRemote(penId));
  }

  // ──────────────────────────────────────────────────────────────────── push
  /// Pošli aktuální lokální sadu per na server. [force] = ignoruj throttle.
  /// Prázdný lokální seznam se NEPOSÍLÁ (nemá co zálohovat a server by beztak
  /// nic nesmazal).
  Future<void> push({bool force = false}) async {
    if (_pushInFlight) return;
    try {
      if (!force &&
          _lastPush != null &&
          DateTime.now().difference(_lastPush!) < _minInterval) {
        return;
      }
      final pens = await _settings.getPenConfigs();
      if (pens.isEmpty) return;
      if (!await _ownsLocalPens()) {
        debugPrint('[PenConfigSync] push přeskočen — pera patří jinému účtu');
        return;
      }
      _pushInFlight = true;
      await _api.putAll(pens.map(toWire).toList());
      _lastPush = DateTime.now();
      debugPrint('[PenConfigSync] push OK (${pens.length} per)');
    } catch (e) {
      // Fail-open — offline/401 nesmí ovlivnit UI. Další změna / sync cyklus
      // pushne znovu (PUT je idempotentní upsert).
      debugPrint('[PenConfigSync] push error: $e');
    } finally {
      _pushInFlight = false;
    }
  }

  // ──────────────────────────────────────────────────────────────────── pull
  /// Obnova na novém telefonu: stáhni pera ze serveru, ale **JEN když lokálně
  /// žádné není**. Vrací počet obnovených per (0 = nic se nedělo).
  ///
  /// NIKDY nepřepíše existující lokální konfiguraci — viz konfliktní pravidlo
  /// v docstringu třídy.
  ///
  /// [force] = ignoruj backoff po prázdném pullu (používá wizard, kde uživatel
  /// aktivně čeká na předvyplnění).
  Future<int> pullIfEmpty({bool force = false}) async {
    try {
      final local = await _settings.getPenConfigs();
      if (local.isNotEmpty) {
        // Lokál je zdroj pravdy (živý odečet náplně) → jen zálohuj.
        return 0;
      }
      if (!force &&
          _lastEmptyPull != null &&
          DateTime.now().difference(_lastEmptyPull!) < _emptyPullBackoff) {
        return 0;
      }
      final rows = await _api.list();
      if (rows.isEmpty) {
        _lastEmptyPull = DateTime.now();
        return 0;
      }
      final restored = <PenConfig>[];
      for (final row in rows) {
        final pen = fromWire(row);
        if (pen != null) restored.add(pen);
      }
      if (restored.isEmpty) return 0;

      // Double-check pod guardem: mezi čtením a zápisem mohl NFC sken vytvořit
      // pero → v tom případě lokál vyhrává a NEPŘEPISUJEME.
      final recheck = await _settings.getPenConfigs();
      if (recheck.isNotEmpty) return 0;

      _applyingPull = true;
      try {
        await _settings.setPenConfigs(restored);
        // Obnovená sada patří TOMUTO účtu.
        await _setOwner();
      } finally {
        _applyingPull = false;
      }
      debugPrint('[PenConfigSync] obnoveno ${restored.length} per ze serveru');
      return restored.length;
    } catch (e) {
      // Fail-open: offline/chyba = „bez obnovy", uživatel si pero přidá skenem.
      debugPrint('[PenConfigSync] pull error: $e');
      return 0;
    }
  }

  // ───────────────────────────────────────────── P-01 guard (vlastník per)
  /// true = lokální `pen_configs` patří právě přihlášenému účtu (nebo to
  /// nemůžeme rozhodnout → fail-open jako dřív).
  ///
  /// Chování: vlastník neuložen → „adoptuj" současný účet (upgrade stávajícího
  /// jediného uživatele); shoda → OK; NEshoda → false (push se přeskočí).
  Future<bool> _ownsLocalPens() async {
    try {
      final scope = _accountScope;
      if (scope == null) return true; // bez scope neřešíme (unit testy)
      final current = await scope.getStoredAccountUserId();
      if (current == null) return true; // id účtu neznámé → jako dřív
      final prefs = await SharedPreferences.getInstance();
      final owner = prefs.getInt(_ownerKey);
      if (owner == null) {
        await prefs.setInt(_ownerKey, current);
        return true;
      }
      return owner == current;
    } catch (e) {
      debugPrint('[PenConfigSync] owner check failed (fail-open): $e');
      return true;
    }
  }

  Future<void> _setOwner() async {
    try {
      final current = await _accountScope?.getStoredAccountUserId();
      if (current == null) return;
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(_ownerKey, current);
    } catch (e) {
      debugPrint('[PenConfigSync] owner write failed: $e');
    }
  }

  Future<void> _deleteRemote(String penId) async {
    try {
      if (!await _ownsLocalPens()) return;
      await _api.delete(penId);
      debugPrint('[PenConfigSync] tombstone pro $penId');
    } catch (e) {
      debugPrint('[PenConfigSync] delete error: $e');
    }
  }

  void dispose() {
    _debounce?.cancel();
  }

  // ───────────────────────────────────────────────────── mapování PenConfig ⇄ JSON
  /// PenConfig → serverový snake_case tvar. Časy posíláme v **UTC**
  /// (`toUtc()`), aby se při obnově daly bezpečně vrátit na lokální čas
  /// (naive lokální ISO by se po přenosu rozjelo o offset).
  @visibleForTesting
  static Map<String, dynamic> toWire(PenConfig p) => <String, dynamic>{
        'pen_id': p.penId,
        'name': p.name,
        'insulin_type': p.insulinType,
        'color': p.color,
        'insulin_subtype': p.insulinSubtype,
        'cartridge_full_u': p.cartridgeFullU,
        'cartridge_remaining_u': p.cartridgeRemainingU,
        'low_threshold_u': p.lowThresholdU,
        'cartridge_changed_at':
            p.cartridgeChangedAt?.toUtc().toIso8601String(),
        'tracking_enabled': p.trackingEnabled,
        'needle_tracking_enabled': p.needleTrackingEnabled,
        'needle_injection_count': p.needleInjectionCount,
        'needle_changed_at': p.needleChangedAt?.toUtc().toIso8601String(),
        'needle_max_injections': p.needleMaxInjections,
        // ⭐ B6: krok pera — jen když je nastavený (server bez pole ho
        // nepřepíše; starý server pole ignoruje).
        if (p.doseStepU != null) 'dose_step_u': p.doseStepU,
      };

  /// Serverový tvar → PenConfig. null = nepoužitelný řádek (chybí sérové číslo).
  @visibleForTesting
  static PenConfig? fromWire(Map<String, dynamic> j) {
    final penId = (j['pen_id'] as String?)?.trim() ?? '';
    if (penId.isEmpty) return null;
    DateTime? parseTs(Object? v) {
      if (v is! String || v.isEmpty) return null;
      return DateTime.tryParse(v)?.toLocal();
    }

    // Typ bereme, jak přišel (mobil zná i 'mixed') — jen fallback při chybějícím.
    final type = (j['insulin_type'] as String?) ?? 'rapid';
    return PenConfig(
      penId: penId,
      name: (j['name'] as String?) ?? '',
      insulinType: type.isEmpty ? 'rapid' : type,
      color: (j['color'] as String?) ?? 'none',
      insulinSubtype: j['insulin_subtype'] as String?,
      cartridgeFullU: (j['cartridge_full_u'] as num?)?.toDouble(),
      cartridgeRemainingU: (j['cartridge_remaining_u'] as num?)?.toDouble(),
      lowThresholdU: (j['low_threshold_u'] as num?)?.toDouble(),
      cartridgeChangedAt: parseTs(j['cartridge_changed_at']),
      trackingEnabled: (j['tracking_enabled'] as bool?) ?? false,
      needleInjectionCount: (j['needle_injection_count'] as num?)?.toInt() ?? 0,
      needleChangedAt: parseTs(j['needle_changed_at']),
      needleMaxInjections: (j['needle_max_injections'] as num?)?.toInt(),
      needleTrackingEnabled: (j['needle_tracking_enabled'] as bool?) ?? false,
      doseStepU: (j['dose_step_u'] as num?)?.toDouble(), // ⭐ B6
    );
  }
}
