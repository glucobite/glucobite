// ════════════════════════════════════════════════════════════════════════
// T2-C (29. 9. 2026) — VÝŽIVA U JÍDEL: hodnoty, snímek při zápisu, denní souhrn
//
// Rozhodnutí majitele: O4a A (kcal, bílkoviny, tuky, vláknina — volitelné),
// O4b A (při zápisu jídla uložit SNÍMEK maker), O5 A (rozsah „Den" ve
// Statistikách). Kontrakt serveru: `docs/tester1/zaznamy/T2-B.md`,
// `backend/services/meal_nutrition.py` (tady je jeho zrcadlo pro telefon).
//
// ⭐ DK11 — NEZNÁMÉ ≠ 0. `null` = „nevím" a ⛔ nikdy se nesčítá jako 0.
//    Součet dne je jen ze známých hodnot a vždy nese, kolik jídel údaj nemá.
//
// ⛔ DÁVKA: nic z tohoto souboru nevstupuje do výpočtu ani do karty návrhu
//    dávky. Kalkulačka čte z katalogu jen porci + `carbsGrams` (beze změny).
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/foundation.dart';

import 'package:mobile/data/local/app_database.dart';

/// Pět živin jednoho jídla / porce / dne. `null` = nevím.
@immutable
class NutritionValues {
  const NutritionValues({
    this.carbsG,
    this.kcal,
    this.proteinG,
    this.fatG,
    this.fiberG,
  });

  /// Katalogové hodnoty položky (na VÝCHOZÍ porci).
  factory NutritionValues.zKatalogu(MealsTableData m) => NutritionValues(
        carbsG: platneCislo(m.carbsGrams),
        kcal: platneCislo(m.kcal),
        proteinG: platneCislo(m.proteinG),
        fatG: platneCislo(m.fatG),
        fiberG: platneCislo(m.fiberG),
      );

  /// Snímek uložený u záznamu jídla (za snědenou porci).
  factory NutritionValues.zeZaznamu(MealEventRow e) => NutritionValues(
        carbsG: platneCislo(e.nutritionCarbsG),
        kcal: platneCislo(e.nutritionKcal),
        proteinG: platneCislo(e.nutritionProteinG),
        fatG: platneCislo(e.nutritionFatG),
        fiberG: platneCislo(e.nutritionFiberG),
      );

  final double? carbsG;
  final double? kcal;
  final double? proteinG;
  final double? fatG;
  final double? fiberG;

  static const NutritionValues nic = NutritionValues();

  /// Hodnoty v pevném pořadí (sacharidy, kcal, bílkoviny, tuky, vláknina).
  List<double?> get vse => [carbsG, kcal, proteinG, fatG, fiberG];

  /// Není známá žádná živina.
  bool get jePrazdne => vse.every((v) => v == null);

  /// Všech pět je známých.
  bool get jeUplne => vse.every((v) => v != null);

  /// Vynásobí známé hodnoty [faktor]em (neznámé zůstanou `null`).
  NutritionValues nasobek(double faktor) {
    double? x(double? v) => v == null ? null : zaokrouhlit(v * faktor);
    return NutritionValues(
      carbsG: x(carbsG),
      kcal: x(kcal),
      proteinG: x(proteinG),
      fatG: x(fatG),
      fiberG: x(fiberG),
    );
  }

  /// Tělo `nutrition_*` pro server (všech pět najednou, null = nevím).
  Map<String, double?> doPayloadu() => <String, double?>{
        'nutrition_carbs_g': carbsG,
        'nutrition_kcal': kcal,
        'nutrition_protein_g': proteinG,
        'nutrition_fat_g': fatG,
        'nutrition_fiber_g': fiberG,
      };

  /// Snímek ze serverového záznamu (`MealEventRead`). Klíče, které starý
  /// server neposílá, se vrátí jako `null` — volající pozná přes
  /// [serverPosilaSnimek], jestli je vůbec číst.
  factory NutritionValues.zeServeru(Map<String, dynamic> s) => NutritionValues(
        carbsG: platneCislo(s['nutrition_carbs_g']),
        kcal: platneCislo(s['nutrition_kcal']),
        proteinG: platneCislo(s['nutrition_protein_g']),
        fatG: platneCislo(s['nutrition_fat_g']),
        fiberG: platneCislo(s['nutrition_fiber_g']),
      );

  /// Poslal server pole snímku? (starý server ⇒ ne ⇒ lokální snímek se
  /// ⛔ nepřepisuje na „nevím").
  static bool serverPosilaSnimek(Map<String, dynamic> s) =>
      s.containsKey('nutrition_carbs_g') ||
      s.containsKey('nutrition_kcal') ||
      s.containsKey('nutrition_protein_g') ||
      s.containsKey('nutrition_fat_g') ||
      s.containsKey('nutrition_fiber_g');

  @override
  bool operator ==(Object other) =>
      other is NutritionValues &&
      other.carbsG == carbsG &&
      other.kcal == kcal &&
      other.proteinG == proteinG &&
      other.fatG == fatG &&
      other.fiberG == fiberG;

  @override
  int get hashCode => Object.hash(carbsG, kcal, proteinG, fatG, fiberG);

  @override
  String toString() => 'NutritionValues(carbs: $carbsG, kcal: $kcal, '
      'protein: $proteinG, fat: $fatG, fiber: $fiberG)';
}

/// Konečné nezáporné číslo, jinak `null` (= nevím). ⛔ Text, bool, NaN,
/// záporné ⇒ nevím (stejně jako `_num` na serveru).
double? platneCislo(Object? v) {
  if (v is! num) return null;
  final d = v.toDouble();
  if (d.isNaN || d.isInfinite || d < 0) return null;
  return d;
}

/// Zaokrouhlení na 3 desetinná místa (jako server `round(…, 3)`).
double zaokrouhlit(double v) => (v * 1000).roundToDouble() / 1000;

bool _stejnaJednotka(String a, String b) =>
    a.trim().toLowerCase() == b.trim().toLowerCase();

/// ⭐ O4b A: snímek výživy za SNĚDENOU porci z katalogu.
///
/// Zrcadlo serverového `snapshot_from_catalog`: katalogová hodnota ×
/// snědená porce ÷ výchozí porce, **jen když sedí jednotka**. Jinak
/// (jiná jednotka, porce ≤ 0, jídlo bez katalogu) ⇒ [NutritionValues.nic]
/// = „nevím" — ⛔ nehádá se (ks vs g).
NutritionValues snimekZKatalogu({
  required MealsTableData? jidlo,
  required double snedenaPorce,
  required String jednotka,
}) {
  if (jidlo == null) return NutritionValues.nic;
  final vychozi = jidlo.defaultPortionValue;
  if (vychozi.isNaN || vychozi <= 0) return NutritionValues.nic;
  if (snedenaPorce.isNaN || snedenaPorce <= 0) return NutritionValues.nic;
  if (!_stejnaJednotka(jidlo.defaultPortionUnit, jednotka)) {
    return NutritionValues.nic;
  }
  return NutritionValues.zKatalogu(jidlo).nasobek(snedenaPorce / vychozi);
}

// ─── Denní souhrn (O5 A) ─────────────────────────────────────────────────

/// Součet jedné živiny za den. [soucet] jen ze známých hodnot, `null` když
/// není známé nic (⛔ ne 0).
@immutable
class SoucetZiviny {
  const SoucetZiviny({
    required this.soucet,
    required this.znamych,
    required this.neznamych,
  });

  factory SoucetZiviny.zeServeru(Object? raw) {
    if (raw is! Map) {
      return const SoucetZiviny(soucet: null, znamych: 0, neznamych: 0);
    }
    return SoucetZiviny(
      soucet: platneCislo(raw['sum']),
      znamych: (raw['known_count'] as num?)?.toInt() ?? 0,
      neznamych: (raw['unknown_count'] as num?)?.toInt() ?? 0,
    );
  }

  final double? soucet;
  final int znamych;
  final int neznamych;

  /// Všechna jídla dne mají tuhle živinu.
  bool get uplne => neznamych == 0;
}

/// Odkud je denní souhrn.
enum ZdrojVyzivyDne { server, telefon }

/// Souhrn výživy jednoho dne (odpověď `GET /statistics/nutrition/day`
/// nebo dopočet z lokálních snímků).
@immutable
class VyzivaDne {
  const VyzivaDne({
    required this.datum,
    required this.pocetJidel,
    required this.uplnychJidel,
    required this.sacharidy,
    required this.kcal,
    required this.bilkoviny,
    required this.tuky,
    required this.vlaknina,
    required this.zdroj,
  });

  /// Parsuje odpověď serveru. Nečitelná odpověď ⇒ výjimka `FormatException`
  /// (volající spadne na lokální dopočet, ⛔ neukáže nuly).
  factory VyzivaDne.zeServeru(Object? raw, DateTime datum) {
    if (raw is! Map) {
      throw const FormatException('nutrition/day: odpověď není objekt');
    }
    final n = raw['nutrients'];
    if (n is! Map) {
      throw const FormatException('nutrition/day: chybí nutrients');
    }
    final pocet = (raw['meal_count'] as num?)?.toInt();
    if (pocet == null) {
      throw const FormatException('nutrition/day: chybí meal_count');
    }
    return VyzivaDne(
      datum: datum,
      pocetJidel: pocet,
      uplnychJidel: (raw['fully_known_count'] as num?)?.toInt() ?? 0,
      sacharidy: SoucetZiviny.zeServeru(n['carbs_g']),
      kcal: SoucetZiviny.zeServeru(n['kcal']),
      bilkoviny: SoucetZiviny.zeServeru(n['protein_g']),
      tuky: SoucetZiviny.zeServeru(n['fat_g']),
      vlaknina: SoucetZiviny.zeServeru(n['fiber_g']),
      zdroj: ZdrojVyzivyDne.server,
    );
  }

  final DateTime datum;
  final int pocetJidel;

  /// Jídla, která mají všech pět živin.
  final int uplnychJidel;
  final SoucetZiviny sacharidy;
  final SoucetZiviny kcal;
  final SoucetZiviny bilkoviny;
  final SoucetZiviny tuky;
  final SoucetZiviny vlaknina;
  final ZdrojVyzivyDne zdroj;

  /// Žádné jídlo nemá chybějící údaj.
  bool get uplne => uplnychJidel == pocetJidel;

  List<SoucetZiviny> get vse => [kcal, sacharidy, bilkoviny, tuky, vlaknina];
}

/// ⭐ Offline dopočet dne z LOKÁLNÍCH snímků (zrcadlo `summarize_day`).
/// Záznamy bez snímku se počítají jako „bez údaje", ⛔ ne jako 0.
VyzivaDne vyzivaDneZeZaznamu(DateTime datum, Iterable<MealEventRow> zaznamy) {
  final list = zaznamy.where((e) => !e.isDeleted).toList();
  SoucetZiviny soucet(double? Function(MealEventRow) hodnota) {
    final zname = <double>[];
    for (final e in list) {
      final v = platneCislo(hodnota(e));
      if (v != null) zname.add(v);
    }
    return SoucetZiviny(
      soucet: zname.isEmpty
          ? null
          : (zname.fold<double>(0, (a, b) => a + b) * 10).roundToDouble() / 10,
      znamych: zname.length,
      neznamych: list.length - zname.length,
    );
  }

  final uplnych = list.where((e) => NutritionValues.zeZaznamu(e).jeUplne).length;
  return VyzivaDne(
    datum: datum,
    pocetJidel: list.length,
    uplnychJidel: uplnych,
    sacharidy: soucet((e) => e.nutritionCarbsG),
    kcal: soucet((e) => e.nutritionKcal),
    bilkoviny: soucet((e) => e.nutritionProteinG),
    tuky: soucet((e) => e.nutritionFatG),
    vlaknina: soucet((e) => e.nutritionFiberG),
    zdroj: ZdrojVyzivyDne.telefon,
  );
}

/// Začátek kalendářního dne [den] v zóně telefonu (= zóna pacienta, viz
/// `TimezoneSyncService`) a začátek dne následujícího. Přes kalendářní
/// datum, ⛔ ne +24 h ⇒ správně i při přechodu na letní čas.
({DateTime zacatek, DateTime konec}) hraniceDne(DateTime den) => (
      zacatek: DateTime(den.year, den.month, den.day),
      konec: DateTime(den.year, den.month, den.day + 1),
    );

/// `YYYY-MM-DD` pro `?date=` (kalendářní datum v zóně pacienta).
String datumProServer(DateTime den) {
  String dva(int v) => v.toString().padLeft(2, '0');
  return '${den.year.toString().padLeft(4, '0')}-${dva(den.month)}-${dva(den.day)}';
}

/// Číslo pro zobrazení: bez desetin nad 10, jinak jedna desetina; čárka.
String cisloVyzivy(double v) {
  final t = v >= 10 ? v.toStringAsFixed(0) : v.toStringAsFixed(1);
  final bezNuly = t.endsWith('.0') ? t.substring(0, t.length - 2) : t;
  return bezNuly.replaceAll('.', ',');
}
