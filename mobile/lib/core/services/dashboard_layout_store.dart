// ════════════════════════════════════════════════════════════════════════
// T2-A (T1-05 + T1-06, 29.–30. 9. 2026) — ÚPRAVA PŘEHLEDU (dashboardu).
//
// Rozhodnutí majitele (`docs/tester1/PLAN-VLN.md`):
//   • O2 A — PEVNĚ NAHOŘE (nejde skrýt ani přesunout): karta aktuální
//     glykémie včetně bannerů, tlačítko léčby hypa, pruh „aplikace neběží
//     naplno", banner nemoci. Zbytek karet volně (skrýt / přesunout).
//   • O2b A — skrytá karta se DOČASNĚ SAMA UKÁŽE, dokud nese varování
//     (senzor končí, náplň / zásoby docházejí, dávka pera bez velikosti).
//   • O3 A — Garmin karta má 4 sloty s výběrem z 11 metrik, výchozí = dnešní 4.
//
// ⭐ Výchozí stav = DNEŠNÍ pořadí karet ⇒ stávající uživatel nic nepozná.
// ⭐ DK11: nic nezmizí potichu — skrytá karta je v editoru vidět jako
//    „skryto", pod přehledem je patička „Skryté karty: N · Upravit" a karta
//    přidaná v budoucí verzi se objeví (neznámé ID v uloženém JSON se
//    ignoruje, chybějící známé ID se doplní na výchozí místo).
// 💾 Jen LOKÁLNĚ (trezor přes `UserSettingsService`, jako ostatní volby
//    zobrazení). Při přepnutí účtu uklízí `AccountSwitchCleanup`.
// ⛔ Alarmová cesta, IOB ani bolus se tudy neřídí — jen pořadí zobrazení.
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';

import 'package:flutter/foundation.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';

/// ID karet přehledu.
abstract final class DashboardCardIds {
  // ── přesouvatelné / skrývatelné (výchozí = dnešní pořadí) ──
  static const String iob = 'iob';
  static const String cartridge = 'cartridge';
  static const String sensor = 'sensor';
  static const String supplies = 'supplies';
  static const String garmin = 'garmin';
  static const String oura = 'oura';
  static const String morningStrain = 'morning_strain';
  static const String tir = 'tir';
  static const String appointment = 'appointment';
  static const String recent = 'recent';

  /// ⭐ Dnešní pořadí (`dashboard_page.dart` před T2-A) — beze změny.
  static const List<String> defaultOrder = <String>[
    iob,
    cartridge,
    sensor,
    supplies,
    garmin,
    oura,
    morningStrain,
    tir,
    appointment,
    recent,
  ];

  // ── pevný horní blok (O2 A) — ⛔ nejde skrýt ani přesunout ──
  static const String cgm = 'cgm';
  static const String appNotRunning = 'app_not_running';
  static const String rescue = 'rescue';
  static const String sickDay = 'sick_day';

  static const List<String> fixedTop = <String>[
    cgm,
    appNotRunning,
    rescue,
    sickDay,
  ];

  /// O2b A: karty, které umí nést VAROVÁNÍ ⇒ skryté se dočasně ukážou.
  ///   • `iob` — dávka z pera bez velikosti (IOB může být podhodnocené),
  ///   • `cartridge` — náplň pera pod prahem,
  ///   • `sensor` — senzor končí / je po životnosti,
  ///   • `supplies` — zásoby docházejí (karta se jinak vůbec nekreslí).
  /// Ostatní (Garmin, Oura, ranní zátěž, TIR, kontrola, záznamy) varování
  /// o léčbě / pomůckách nenesou.
  static const Set<String> warningCapable = <String>{
    iob,
    cartridge,
    sensor,
    supplies,
  };
}

/// Jak kartu vykreslit podle rozvržení.
enum DashboardCardRender {
  /// Viditelná — jako dnes.
  normal,

  /// Skrytá, ale nese-li varování, ukáže se (s poznámkou „skrytá karta").
  onlyWhenWarning,

  /// Skrytá — nekreslí se (počítá se do patičky).
  none,
}

/// Rozvržení přehledu: pořadí přesouvatelných karet + skryté.
@immutable
class DashboardLayout {
  const DashboardLayout._(this.order, this.hidden);

  /// ⭐ Výchozí = dnešní pořadí, nic skryté.
  static const DashboardLayout defaults =
      DashboardLayout._(DashboardCardIds.defaultOrder, <String>{});

  /// Pořadí přesouvatelných karet (každé známé ID právě jednou).
  final List<String> order;

  /// Skryté karty (jen přesouvatelné).
  final Set<String> hidden;

  bool isHidden(String id) => hidden.contains(id);

  /// ⛔ Pevné karty (a neznámá ID) skrýt nejde.
  static bool canHide(String id) => DashboardCardIds.defaultOrder.contains(id);

  bool get isDefault =>
      hidden.isEmpty && listEquals(order, DashboardCardIds.defaultOrder);

  DashboardCardRender renderOf(String id) {
    if (!isHidden(id)) return DashboardCardRender.normal;
    return DashboardCardIds.warningCapable.contains(id)
        ? DashboardCardRender.onlyWhenWarning
        : DashboardCardRender.none;
  }

  /// Skrýt / zobrazit. Pevnou kartu ⛔ odmítne (vrátí beze změny).
  DashboardLayout setHidden(String id, {required bool hide}) {
    if (!canHide(id)) return this;
    final next = Set<String>.of(hidden);
    if (hide) {
      next.add(id);
    } else {
      next.remove(id);
    }
    return DashboardLayout._(order, Set<String>.unmodifiable(next));
  }

  /// Přesun se sémantikou `ReorderableListView.onReorder` (newIndex je index
  /// PŘED odebráním položky).
  DashboardLayout move(int oldIndex, int newIndex) {
    if (oldIndex < 0 || oldIndex >= order.length) return this;
    var target = newIndex;
    if (target > oldIndex) target -= 1;
    if (target < 0) target = 0;
    if (target > order.length - 1) target = order.length - 1;
    if (target == oldIndex) return this;
    final next = List<String>.of(order);
    final item = next.removeAt(oldIndex);
    next.insert(target, item);
    return DashboardLayout._(List<String>.unmodifiable(next), hidden);
  }

  /// Počet skrytých karet (patička).
  int get hiddenCount => hidden.length;

  Map<String, Object?> toJson() => <String, Object?>{
        'v': 1,
        'order': order,
        'hidden': <String>[
          for (final id in order)
            if (hidden.contains(id)) id,
        ],
      };

  String encode() => jsonEncode(toJson());

  /// Robustní načtení. Cokoli nečitelného ⇒ [defaults] (⛔ nikdy výjimka).
  /// * neznámé ID ⇒ ignoruje se,
  /// * chybějící známé ID (karta z novější verze) ⇒ doplní se hned za
  ///   nejbližšího předchůdce podle výchozího pořadí (neztratí se),
  /// * duplicity ⇒ první výskyt.
  static DashboardLayout decode(String? raw) {
    if (raw == null || raw.isEmpty) return defaults;
    try {
      return fromJson(jsonDecode(raw));
    } catch (_) {
      return defaults;
    }
  }

  static DashboardLayout fromJson(Object? json) {
    if (json is! Map) return defaults;
    const known = DashboardCardIds.defaultOrder;
    final order = <String>[];
    final rawOrder = json['order'];
    if (rawOrder is List) {
      for (final id in rawOrder) {
        if (id is String && known.contains(id) && !order.contains(id)) {
          order.add(id);
        }
      }
    }
    for (var i = 0; i < known.length; i++) {
      final id = known[i];
      if (order.contains(id)) continue;
      // Najdi nejbližšího předchůdce z výchozího pořadí, který už v seznamu je.
      var insertAt = 0;
      for (var j = i - 1; j >= 0; j--) {
        final at = order.indexOf(known[j]);
        if (at >= 0) {
          insertAt = at + 1;
          break;
        }
      }
      order.insert(insertAt, id);
    }
    final hidden = <String>{};
    final rawHidden = json['hidden'];
    if (rawHidden is List) {
      for (final id in rawHidden) {
        if (id is String && canHide(id)) hidden.add(id);
      }
    }
    return DashboardLayout._(
      List<String>.unmodifiable(order),
      Set<String>.unmodifiable(hidden),
    );
  }

  @override
  bool operator ==(Object other) =>
      other is DashboardLayout &&
      listEquals(order, other.order) &&
      setEquals(hidden, other.hidden);

  @override
  int get hashCode => Object.hash(Object.hashAll(order), hidden.length);

  @override
  String toString() => 'DashboardLayout($order, hidden: $hidden)';
}

/// Úložiště surových řetězců (test ⇒ paměť; produkce ⇒ trezor).
abstract class DashboardLayoutBackend {
  Future<String?> readLayout();
  Future<void> writeLayout(String value);
  Future<String?> readGarminSlots();
  Future<void> writeGarminSlots(String value);
}

/// Produkce: trezor přes [UserSettingsService] (vzor ostatních nastavení).
class UserSettingsDashboardLayoutBackend implements DashboardLayoutBackend {
  UserSettingsDashboardLayoutBackend([UserSettingsService? settings])
      : _settings = settings ?? UserSettingsService();

  final UserSettingsService _settings;

  @override
  Future<String?> readLayout() => _settings.getDashboardLayoutRaw();

  @override
  Future<void> writeLayout(String value) =>
      _settings.setDashboardLayoutRaw(value);

  @override
  Future<String?> readGarminSlots() => _settings.getDashboardGarminSlotsRaw();

  @override
  Future<void> writeGarminSlots(String value) =>
      _settings.setDashboardGarminSlotsRaw(value);
}

/// Sdílený stav rozvržení (dashboard poslouchá, editor zapisuje).
class DashboardLayoutStore {
  DashboardLayoutStore({DashboardLayoutBackend? backend})
      : _backendOverride = backend;

  /// Jediná instance pro appku (dashboard, editor, Nastavení).
  static final DashboardLayoutStore instance = DashboardLayoutStore();

  DashboardLayoutBackend? _backendOverride;
  DashboardLayoutBackend get _backend =>
      _backendOverride ??= UserSettingsDashboardLayoutBackend();

  /// Testy: vyměnit úložiště a vrátit paměť do výchozího stavu.
  @visibleForTesting
  void debugUseBackend(DashboardLayoutBackend? backend) {
    _backendOverride = backend;
    resetInMemory();
  }

  final ValueNotifier<DashboardLayout> layout =
      ValueNotifier<DashboardLayout>(DashboardLayout.defaults);

  final ValueNotifier<List<String>> garminSlots =
      ValueNotifier<List<String>>(GarminMetricKeys.defaultSlots);

  bool _loaded = false;
  Future<void>? _loading;

  /// Generace — přepnutí účtu zneplatní rozběhnuté načtení.
  int _generation = 0;

  /// Načte uložené rozvržení (jednou). ⛔ Nikdy nevyhazuje.
  Future<void> ensureLoaded() {
    if (_loaded) return Future<void>.value();
    return _loading ??= _load();
  }

  Future<void> _load() async {
    final gen = _generation;
    try {
      final rawLayout = await _backend.readLayout();
      final rawSlots = await _backend.readGarminSlots();
      // Přepnutí účtu mezitím, nebo uživatel mezitím už uložil novější
      // volbu ⇒ starší hodnotu z úložiště ⛔ nepřepisovat přes ni.
      if (gen != _generation || _loaded) return;
      layout.value = DashboardLayout.decode(rawLayout);
      garminSlots.value = decodeGarminSlots(rawSlots);
      _loaded = true;
    } catch (e) {
      debugPrint('[DashboardLayout] načtení selhalo (výchozí): $e');
    } finally {
      if (gen == _generation) _loading = null;
    }
  }

  static List<String> decodeGarminSlots(String? raw) {
    if (raw == null || raw.isEmpty) return GarminMetricKeys.defaultSlots;
    try {
      return GarminMetricKeys.sanitizeSlots(jsonDecode(raw));
    } catch (_) {
      return GarminMetricKeys.defaultSlots;
    }
  }

  /// Uloží a hned promítne do přehledu. Chyba zápisu ⇒ platí aspoň v paměti.
  Future<void> saveLayout(DashboardLayout next) async {
    layout.value = next;
    _loaded = true;
    try {
      await _backend.writeLayout(next.encode());
    } catch (e) {
      debugPrint('[DashboardLayout] uložení selhalo: $e');
    }
  }

  Future<void> saveGarminSlots(List<String> slots) async {
    final clean = GarminMetricKeys.sanitizeSlots(slots);
    garminSlots.value = clean;
    _loaded = true;
    try {
      await _backend.writeGarminSlots(jsonEncode(clean));
    } catch (e) {
      debugPrint('[DashboardLayout] uložení slotů selhalo: $e');
    }
  }

  /// Obnovit výchozí (pořadí, viditelnost i Garmin sloty).
  Future<void> resetToDefaults() async {
    await saveLayout(DashboardLayout.defaults);
    await saveGarminSlots(GarminMetricKeys.defaultSlots);
  }

  /// Přepnutí účtu (`AccountSwitchCleanup`): paměť zpět na výchozí, příští
  /// [ensureLoaded] čte znovu z úložiště (už uklizeného).
  void resetInMemory() {
    _generation++;
    _loaded = false;
    _loading = null;
    layout.value = DashboardLayout.defaults;
    garminSlots.value = GarminMetricKeys.defaultSlots;
  }
}
