// ════════════════════════════════════════════════════════════════════════
// T2-C (T1-10, O5 A): Statistiky → rozsah „Den" → karta VÝŽIVA
//
// Součty dne (kcal, sacharidy, bílkoviny, tuky, vláknina) ze SNÍMKŮ u
// zapsaných jídel — `GET /statistics/nutrition/day`, offline dopočet z
// lokálních snímků.
// ⭐ DK11: neúplná data ⇒ „nejméně X · N bez údaje" a „Z N jídel má údaje M";
//    ⛔ neznámé se nikdy nevydává za 0.
// ⛔ Jen pro přehled — do výpočtu dávky se nic z toho nedostane.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/nutrition/nutrition_values.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Jak se má řádek živiny ukázat.
enum StavRadkuZiviny {
  /// Žádné jídlo ten den.
  zadneJidlo,

  /// Všechna jídla hodnotu mají ⇒ přesný součet.
  presne,

  /// Jen některá ⇒ „nejméně X · N bez údaje".
  nejmene,

  /// Žádné jídlo hodnotu nemá ⇒ „nevím" (⛔ ne 0).
  nevime,
}

/// ⭐ Čisté rozhodnutí pro řádek živiny (testovatelné bez widgetů).
({StavRadkuZiviny stav, double? hodnota, int bezUdaje}) radekZiviny(
  SoucetZiviny s,
) {
  if (s.znamych + s.neznamych == 0) {
    return (stav: StavRadkuZiviny.zadneJidlo, hodnota: null, bezUdaje: 0);
  }
  if (s.soucet == null || s.znamych == 0) {
    return (
      stav: StavRadkuZiviny.nevime,
      hodnota: null,
      bezUdaje: s.neznamych,
    );
  }
  if (s.neznamych > 0) {
    return (
      stav: StavRadkuZiviny.nejmene,
      hodnota: s.soucet,
      bezUdaje: s.neznamych,
    );
  }
  return (stav: StavRadkuZiviny.presne, hodnota: s.soucet, bezUdaje: 0);
}

/// Text hodnoty řádku („1 234 kcal", „nejméně 850 kcal · 1 bez údaje",
/// „nevím · 2 bez údaje").
String textRadkuZiviny(
  AppLocalizations l10n,
  SoucetZiviny s,
  String jednotka,
) {
  final r = radekZiviny(s);
  switch (r.stav) {
    case StavRadkuZiviny.zadneJidlo:
      return '—';
    case StavRadkuZiviny.presne:
      return '${cisloVyzivy(r.hodnota!)} $jednotka';
    case StavRadkuZiviny.nejmene:
      return '${l10n.t2cNutritionAtLeast('${cisloVyzivy(r.hodnota!)} $jednotka')}'
          ' · ${l10n.t2cNutritionMissingFor('${r.bezUdaje}')}';
    case StavRadkuZiviny.nevime:
      return '${l10n.t2cNutritionUnknown}'
          ' · ${l10n.t2cNutritionMissingFor('${r.bezUdaje}')}';
  }
}

/// ⭐ Výběr zdroje: server, když odpověděl A telefon nemá ten den jídla,
/// která server ještě nezná (bez `serverId`). Jinak lokální dopočet.
/// Selhání serveru ⇒ lokální (⛔ ne nuly, ⛔ ne chyba přes celou kartu).
Future<VyzivaDne> nacistVyzivuDne(
  DateTime den, {
  required Future<VyzivaDne> Function(DateTime den) zeServeru,
  required Future<List<MealEventRow>> Function(DateTime od, DateTime doo)
      zTelefonu,
}) async {
  final h = hraniceDne(den);
  // `getByDateRange` bere horní mez včetně ⇒ o mikrosekundu dřív.
  final lokalni = (await zTelefonu(
    h.zacatek,
    h.konec.subtract(const Duration(microseconds: 1)),
  ))
      .where((e) => !e.isDeleted)
      .toList();
  final maNeodeslane = lokalni.any((e) => e.serverId == null);
  if (!maNeodeslane) {
    try {
      return await zeServeru(den);
    } catch (e) {
      debugPrint('[T2-C výživa] server: $e — dopočet z telefonu');
    }
  }
  return vyzivaDneZeZaznamu(den, lokalni);
}

/// Karta „Výživa" pro jeden den.
class NutritionDayCard extends StatefulWidget {
  const NutritionDayCard({super.key, required this.den, this.nacist});

  /// Kalendářní den (zóna telefonu = zóna pacienta).
  final DateTime den;

  /// Testy: náhrada načítání (výchozí server + Drift).
  final Future<VyzivaDne> Function(DateTime den)? nacist;

  @override
  State<NutritionDayCard> createState() => _NutritionDayCardState();
}

class _NutritionDayCardState extends State<NutritionDayCard> {
  VyzivaDne? _data;
  bool _selhalo = false;
  int _gen = 0;

  @override
  void initState() {
    super.initState();
    _nacist();
  }

  @override
  void didUpdateWidget(covariant NutritionDayCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!DateUtils.isSameDay(oldWidget.den, widget.den)) {
      // Jiný den ⇒ ⛔ neukazovat čísla předchozího dne, než dorazí nová.
      _data = null;
      _selhalo = false;
      _nacist();
    }
  }

  Future<VyzivaDne> _vychozi(DateTime den) => nacistVyzivuDne(
        den,
        zeServeru: (d) =>
            MealCatalogApiClient(dio: getIt<ApiClient>().dio).vyzivaDne(d),
        zTelefonu: (od, doo) => getIt<AppDatabase>()
            .mealEventDao
            .getByDateRange(from: od, to: doo, limit: 500),
      );

  Future<void> _nacist() async {
    // Jako M32 ve Statistikách: starší odpověď (jiný den) nesmí přepsat novější.
    final gen = ++_gen;
    try {
      final d = await (widget.nacist ?? _vychozi)(widget.den);
      if (!mounted || gen != _gen) return;
      setState(() => _data = d);
    } catch (e) {
      debugPrint('[T2-C výživa] $e');
      if (!mounted || gen != _gen) return;
      setState(() => _selhalo = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final d = _data;
    return Container(
      key: const Key('t2c_karta_vyziva'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: context.gb.surface,
        borderRadius: BorderRadius.circular(DT.rCard),
        border: Border.all(color: context.gb.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(l10n.t2cNutritionCardTitle, style: DT.title(color: context.gb.text, fontSize: 16)),
          const SizedBox(height: 10),
          if (_selhalo)
            Text(
              l10n.t2cNutritionLoadFailed,
              key: const Key('t2c_vyziva_selhalo'),
              style: DT.font(fontSize: 13, color: context.gb.text2),
            )
          else if (d == null)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 12),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (d.pocetJidel == 0)
            Text(
              l10n.t2cNutritionNoMeals,
              key: const Key('t2c_vyziva_zadne_jidlo'),
              style: DT.font(fontSize: 13, color: context.gb.text2),
            )
          else ...[
            if (!d.uplne)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  l10n.t2cNutritionIncomplete(
                    '${d.pocetJidel}',
                    '${d.uplnychJidel}',
                  ),
                  key: const Key('t2c_vyziva_neuplne'),
                  style: DT.font(fontSize: 13, color: context.gb.warn),
                ),
              ),
            _radek(l10n.t2cNutrientKcal, textRadkuZiviny(l10n, d.kcal, 'kcal')),
            _radek(
              l10n.t2cNutrientCarbs,
              textRadkuZiviny(l10n, d.sacharidy, 'g'),
            ),
            _radek(
              l10n.t2cNutrientProtein,
              textRadkuZiviny(l10n, d.bilkoviny, 'g'),
            ),
            _radek(l10n.t2cNutrientFat, textRadkuZiviny(l10n, d.tuky, 'g')),
            _radek(
              l10n.t2cNutrientFiber,
              textRadkuZiviny(l10n, d.vlaknina, 'g'),
            ),
            if (d.zdroj == ZdrojVyzivyDne.telefon) ...[
              const SizedBox(height: 6),
              Text(
                l10n.t2cNutritionLocalSource,
                key: const Key('t2c_vyziva_z_telefonu'),
                style: DT.font(fontSize: 11.5, color: context.gb.text3),
              ),
            ],
          ],
          const SizedBox(height: 8),
          Text(
            l10n.t2cNutritionNotInDose,
            style: DT.font(fontSize: 11.5, color: context.gb.text3),
          ),
        ],
      ),
    );
  }

  Widget _radek(String nazev, String hodnota) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            flex: 2,
            child: Text(nazev, style: DT.font(fontSize: 14, color: context.gb.text2)),
          ),
          Expanded(
            flex: 3,
            child: Text(
              hodnota,
              textAlign: TextAlign.right,
              style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
            ),
          ),
        ],
      ),
    );
  }
}
