// ════════════════════════════════════════════════════════════════════════
// T2-C (T1-09, O4a A): volitelná pole výživy u položky katalogu
// (kcal, bílkoviny, tuky, vláknina, hmotnost porce) — sdílí je dialog
// „Přidat jídlo" v katalogu i detail jídla.
//
// ⭐ Prázdné pole = „nevím" (`null`), ⛔ nikdy 0. 0 je platná známá hodnota.
// ⛔ Do výpočtu dávky ani do karty návrhu dávky se nic z toho nedostane —
//    sacharidy zůstávají ve svém dosavadním poli.
// Meze = meze serveru (`MealCreate` / `MealUpdate`, T2-B) — co by server
// odmítl (a fronta syncu by se zasekla), telefon neuloží.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/nutrition_values.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Hodnoty maker z formuláře. `null` u pole = nevím.
typedef HodnotyMaker = ({
  double? kcal,
  double? bilkoviny,
  double? tuky,
  double? vlaknina,
  double? gramyPorce,
});

/// Chyba jednoho pole: `null` = v pořádku, `'cislo'` = není číslo,
/// `'max'` = nad mezí serveru.
String? kodChybyMakra(String text, {required double max, bool nula = true}) {
  final t = text.trim();
  if (t.isEmpty) return null;
  final v = parseLocalizedNumber(t, nulaPovolena: nula);
  if (v == null) return 'cislo';
  if (v > max) return 'max';
  return null;
}

/// ⭐ Čisté rozhodnutí: text polí → hodnoty, nebo `null`, když je některé
/// pole neplatné (⇒ ⛔ neukládat). Prázdné = nevím.
HodnotyMaker? hodnotyMakerZTextu({
  required String kcal,
  required String bilkoviny,
  required String tuky,
  required String vlaknina,
  required String gramyPorce,
}) {
  if (kodChybyMakra(kcal, max: kKcalMax) != null ||
      kodChybyMakra(bilkoviny, max: kMakroMax) != null ||
      kodChybyMakra(tuky, max: kMakroMax) != null ||
      kodChybyMakra(vlaknina, max: kMakroMax) != null ||
      kodChybyMakra(gramyPorce, max: kGramyPorceMax, nula: false) != null) {
    return null;
  }
  double? p(String t, {bool nula = true}) =>
      parseLocalizedNumber(t, nulaPovolena: nula);
  return (
    kcal: p(kcal),
    bilkoviny: p(bilkoviny),
    tuky: p(tuky),
    vlaknina: p(vlaknina),
    gramyPorce: p(gramyPorce, nula: false),
  );
}

/// Číslo do pole formuláře (bez zbytečného „.0"), prázdné = nevím.
String textMakra(double? v) {
  if (v == null) return '';
  final s = v.toString();
  return s.endsWith('.0') ? s.substring(0, s.length - 2) : s;
}

/// Kontroléry pěti polí; vlastník je musí [dispose]-nout.
class MakraKontrolery {
  MakraKontrolery([MealsTableData? m])
      : kcal = TextEditingController(text: textMakra(m?.kcal)),
        bilkoviny = TextEditingController(text: textMakra(m?.proteinG)),
        tuky = TextEditingController(text: textMakra(m?.fatG)),
        vlaknina = TextEditingController(text: textMakra(m?.fiberG)),
        gramyPorce = TextEditingController(text: textMakra(m?.portionGrams));

  final TextEditingController kcal;
  final TextEditingController bilkoviny;
  final TextEditingController tuky;
  final TextEditingController vlaknina;
  final TextEditingController gramyPorce;

  /// Naplní pole z položky katalogu (po znovunačtení detailu).
  void naplnit(MealsTableData m) {
    kcal.text = textMakra(m.kcal);
    bilkoviny.text = textMakra(m.proteinG);
    tuky.text = textMakra(m.fatG);
    vlaknina.text = textMakra(m.fiberG);
    gramyPorce.text = textMakra(m.portionGrams);
  }

  HodnotyMaker? get hodnoty => hodnotyMakerZTextu(
        kcal: kcal.text,
        bilkoviny: bilkoviny.text,
        tuky: tuky.text,
        vlaknina: vlaknina.text,
        gramyPorce: gramyPorce.text,
      );

  void dispose() {
    kcal.dispose();
    bilkoviny.dispose();
    tuky.dispose();
    vlaknina.dispose();
    gramyPorce.dispose();
  }
}

/// Sekce „Výživa (volitelné)" — pět polí ve dvou sloupcích.
class MakraFormular extends StatelessWidget {
  const MakraFormular({
    super.key,
    required this.kontrolery,
    required this.onChanged,
  });

  final MakraKontrolery kontrolery;
  final VoidCallback onChanged;

  String? _chyba(
    AppLocalizations l10n,
    String text, {
    required double max,
    bool nula = true,
  }) {
    switch (kodChybyMakra(text, max: max, nula: nula)) {
      case 'cislo':
        return neplatneCisloHlaska;
      case 'max':
        return l10n.t2cNutritionMaxError(cisloVyzivy(max));
      default:
        return null;
    }
  }

  Widget _pole(
    TextEditingController c,
    String label,
    String? chyba,
    Key key,
  ) {
    return TextField(
      key: key,
      controller: c,
      keyboardType: const TextInputType.numberWithOptions(decimal: true),
      onChanged: (_) => onChanged(),
      decoration: InputDecoration(
        labelText: label,
        errorText: chyba,
        border: const OutlineInputBorder(),
        isDense: true,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final k = kontrolery;
    return Column(
      key: const Key('t2c_makra_formular'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          l10n.t2cNutritionSectionTitle,
          style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 2),
        Text(
          l10n.t2cNutritionSectionHint,
          style: DT.font(fontSize: 11.5, color: context.gb.text3),
        ),
        const SizedBox(height: 10),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: _pole(
                k.kcal,
                l10n.t2cKcalLabel,
                _chyba(l10n, k.kcal.text, max: kKcalMax),
                const Key('t2c_pole_kcal'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: _pole(
                k.bilkoviny,
                l10n.t2cProteinLabel,
                _chyba(l10n, k.bilkoviny.text, max: kMakroMax),
                const Key('t2c_pole_bilkoviny'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: _pole(
                k.tuky,
                l10n.t2cFatLabel,
                _chyba(l10n, k.tuky.text, max: kMakroMax),
                const Key('t2c_pole_tuky'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: _pole(
                k.vlaknina,
                l10n.t2cFiberLabel,
                _chyba(l10n, k.vlaknina.text, max: kMakroMax),
                const Key('t2c_pole_vlaknina'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        _pole(
          k.gramyPorce,
          l10n.t2cPortionGramsLabel,
          _chyba(l10n, k.gramyPorce.text, max: kGramyPorceMax, nula: false),
          const Key('t2c_pole_gramy_porce'),
        ),
      ],
    );
  }
}

/// Krátký text výživy („125 kcal · B 4 g · T 1,3 g · V 1,2 g") — jen ZNÁMÉ
/// hodnoty; [sacharidy] se přidají jen když je volající chce (snímek
/// záznamu). `null` = nic není známé ⇒ volající řádek nekreslí.
String? kratkyTextVyzivy(
  AppLocalizations l10n,
  NutritionValues v, {
  bool sacharidy = false,
}) {
  final casti = <String>[
    if (v.kcal != null) l10n.t2cKcalShort(cisloVyzivy(v.kcal!)),
    if (sacharidy && v.carbsG != null)
      l10n.t2cCarbsShort(cisloVyzivy(v.carbsG!)),
    if (v.proteinG != null) l10n.t2cProteinShort(cisloVyzivy(v.proteinG!)),
    if (v.fatG != null) l10n.t2cFatShort(cisloVyzivy(v.fatG!)),
    if (v.fiberG != null) l10n.t2cFiberShort(cisloVyzivy(v.fiberG!)),
  ];
  return casti.isEmpty ? null : casti.join(' · ');
}

/// Značka „z importu" u položky katalogu (`meals.source == 'import'`).
class ZImportuZnacka extends StatelessWidget {
  const ZImportuZnacka({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Container(
      key: const Key('t2c_znacka_z_importu'),
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(DT.rPill),
        border: Border.all(color: context.gb.border2),
      ),
      child: Text(
        l10n.t2cFromImportBadge,
        style: DT.font(fontSize: 10.5, color: context.gb.text2),
      ),
    );
  }
}

/// ⭐ U5-2: značka „AI odhad" u položky katalogu navržené AI
/// (`meals.source == 'ai'`, člověk ji ještě nepotvrdil). Plný text
/// („Makroživiny odhadnuté nebo nalezené pomocí AI") v nápovědě.
/// ⛔ Rozhodnutí majitele 11. 10. 2026: JEN u jídla samotného (katalog,
/// detail) — nikdy ve výběru jídla pro kalkulačku / nabídce dávky.
class ZAiZnacka extends StatelessWidget {
  const ZAiZnacka({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Tooltip(
      message: l10n.u5AiBadgeLong,
      child: Container(
        key: const Key('u5_znacka_ai'),
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(DT.rPill),
          border: Border.all(color: context.gb.warn.withValues(alpha: 0.7)),
        ),
        child: Text(
          l10n.u5AiBadge,
          style: DT.font(fontSize: 10.5, color: context.gb.warn),
        ),
      ),
    );
  }
}
