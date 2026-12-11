/// Katalog „Čím léčím hypoglykémii" — položka + typ sacharidu.
///
/// Zrcadlo serverové domény (`backend/services/rescue_carbs.py`, migrace 0071).
/// Klient si NIC nedomýšlí: chybějící gramáž zůstává `null` a aplikace si o ni
/// řekne. Rozbor záměru: `docs/DESIGN-lecba-hypoglykemie-2026-08-05.md`.
///
/// ⚠️ Gramy z léčby hypoglykémie NEVSTUPUJÍ do výpočtu doporučené dávky ani
/// do COB. Je to vědomé klinické rozhodnutí (rebound smyčka + dvojí započtení
/// se změřenou glykémií), ne nedodělek.
library;

/// Typ sacharidu = nositel RYCHLOSTI NÁSTUPU.
///
/// Glukóza (hroznový cukr) se vstřebává přímo. Sacharóza (kostka, sypaný cukr)
/// je disacharid — tělo ji musí nejdřív rozštěpit, proto působí pomaleji.
enum CarbType {
  glucose('glucose'),
  sucrose('sucrose'),
  mixed('mixed'),
  other('other');

  const CarbType(this.wire);

  /// Hodnota, kterou zná server.
  final String wire;

  /// Fail-open: neznámý/prázdný řetězec → [CarbType.other]. Nikdy nehází —
  /// tohle je záznam léčby hypoglykémie, ne validace formuláře.
  static CarbType fromWire(String? value) {
    final v = value?.trim().toLowerCase();
    if (v == null || v.isEmpty) return CarbType.other;
    for (final t in CarbType.values) {
      if (t.wire == v) return t;
    }
    return CarbType.other;
  }
}

/// Původ gramáže — příjemce (report, model, lékař) musí vědět, JAK číslo vzniklo.
class CarbsSource {
  CarbsSource._();

  /// Uživatel gramáž potvrdil / opsal z obalu. Jediná hodnota k věření na desetiny.
  static const declared = 'declared';

  /// Z katalogové položky, ale gramáž je pořád jen náš předvyplněný návrh.
  static const catalog = 'catalog';

  /// Dopočet ze staré pseudojednotky (kostky/lžičky). Nejslabší.
  static const estimated = 'estimated';

  /// `declared` = ne. Cokoliv jiného VČETNĚ `null` = ano (neznámý původ se
  /// nesmí tvářit jako ověřené číslo). Zrcadlí `rescue_carbs.is_estimate`.
  static bool isEstimate(String? source) => source != declared;
}

/// Jedna položka katalogu „Čím léčím hypoglykémii".
class RescueItem {
  const RescueItem({
    required this.itemKey,
    required this.name,
    this.unitLabel = 'ks',
    this.gramsPerUnit,
    this.carbType = CarbType.other,
    this.gramsVerified = false,
    this.isDefault = false,
    this.sortOrder = 0,
    this.note,
  });

  /// Stabilní identita (upsert na serveru), NE text k zobrazení.
  final String itemKey;
  final String name;

  /// Popisek jednoho kusu — „kostka", „tableta", „bonbon", „100 ml".
  final String unitLabel;

  /// Gramů sacharidů na JEDEN kus. `null` = uživatel gramáž zatím nezadal.
  /// Položka se pak dá použít k záznamu, ale gramy u něj zůstanou prázdné —
  /// raději prázdno než vymyšlené číslo.
  final double? gramsPerUnit;
  final CarbType carbType;

  /// Uživatel gramáž ověřil na obalu. `false` → UI hlásí „ověřte na obalu".
  final bool gramsVerified;
  final bool isDefault;
  final int sortOrder;
  final String? note;

  /// Má položka použitelnou gramáž?
  bool get hasGrams => gramsPerUnit != null && gramsPerUnit! > 0;

  /// Gramy za [count] kusů (`null`, když gramáž neznáme — NEDOSAZUJEME nulu).
  double? gramsFor(double? count) {
    if (!hasGrams || count == null) return null;
    return double.parse((gramsPerUnit! * count).toStringAsFixed(1));
  }

  /// Původ gramáže pro záznam z téhle položky. Zrcadlí serverové
  /// `rescue_carbs.resolve_carbs_grams`, ať lokální a serverová hodnota
  /// nesouhlasí jen náhodou.
  String? sourceFor(double? count) {
    if (gramsFor(count) == null) return null;
    return gramsVerified ? CarbsSource.declared : CarbsSource.catalog;
  }

  RescueItem copyWith({
    String? itemKey,
    String? name,
    String? unitLabel,
    double? gramsPerUnit,
    bool clearGrams = false,
    CarbType? carbType,
    bool? gramsVerified,
    bool? isDefault,
    int? sortOrder,
    String? note,
  }) {
    return RescueItem(
      itemKey: itemKey ?? this.itemKey,
      name: name ?? this.name,
      unitLabel: unitLabel ?? this.unitLabel,
      gramsPerUnit: clearGrams ? null : (gramsPerUnit ?? this.gramsPerUnit),
      carbType: carbType ?? this.carbType,
      gramsVerified: gramsVerified ?? this.gramsVerified,
      isDefault: isDefault ?? this.isDefault,
      sortOrder: sortOrder ?? this.sortOrder,
      note: note ?? this.note,
    );
  }

  /// Serverový tvar (`GET/PUT /api/v1/rescue/items`) i lokální JSON cache.
  Map<String, dynamic> toJson() => <String, dynamic>{
        'item_key': itemKey,
        'name': name,
        'unit_label': unitLabel,
        'grams_per_unit': gramsPerUnit,
        'carb_type': carbType.wire,
        'grams_verified': gramsVerified,
        'is_default': isDefault,
        'sort_order': sortOrder,
        'note': note,
      };

  /// `null` = nepoužitelný řádek (chybí `item_key`). Zbytek fail-open.
  static RescueItem? fromJson(Map<String, dynamic> j) {
    final key = (j['item_key'] as String?)?.trim() ?? '';
    if (key.isEmpty) return null;
    final grams = (j['grams_per_unit'] as num?)?.toDouble();
    return RescueItem(
      itemKey: key,
      name: (j['name'] as String?) ?? '',
      unitLabel: (j['unit_label'] as String?)?.trim().isNotEmpty == true
          ? (j['unit_label'] as String).trim()
          : 'ks',
      // Server nikdy neposílá 0, ale ochrana proti dělení nesmyslem.
      gramsPerUnit: (grams != null && grams > 0) ? grams : null,
      carbType: CarbType.fromWire(j['carb_type'] as String?),
      gramsVerified: (j['grams_verified'] as bool?) ?? false,
      isDefault: (j['is_default'] as bool?) ?? false,
      sortOrder: (j['sort_order'] as num?)?.toInt() ?? 0,
      note: j['note'] as String?,
    );
  }

  /// Předvyplněný NÁVRH ze serveru (`suggestions` v `GET /rescue/items`).
  /// Tvar se liší jediným polem: `key` místo `item_key`.
  static RescueItem? fromSuggestionJson(Map<String, dynamic> j) {
    final key = (j['key'] as String?)?.trim() ?? '';
    if (key.isEmpty) return null;
    return fromJson(<String, dynamic>{...j, 'item_key': key});
  }
}
