// 🩸 Řádek „Zdroj glykémie: …" na kartě dávky (27. 10. 2026).
//
// 🗣️ Majitel: *„predpokladam ze se tam bude ukazovat realny zdroj CGM at uz
// libre nebo dexcom nebo syai a do budoucna jakykoliv dalsi"* ⇒ OBECNÝ řádek
// (dřív `SyaiZdrojDavkyRadek` jen pro Syai a nikde nezapojený). Jméno zdroje
// bere z registru `CgmSourceRegistry` podle `glucose_readings.source` ⇒ nový
// CGM zdroj stačí přidat do registru a řádek ho ukáže sám.
//
// 🔌 Syai specifika (Q5 d, rozhodnutí majitele 25. 10. 2026) zůstávají: svítí-li
// varování „hodnoty nejsou úplně z aplikace Syai" a glykémie je ze Syai ⇒
// „Zdroj glykémie: Syai (neověřený odesílatel)" výstražnou barvou.
//
// DK11: zdroj nedohledáme ⇒ „nevíme" (⛔ mlčet, ⛔ hádat); neznámá hodnota
// sloupce ⇒ ukáže se, jaká (⛔ vydávat za Libre / Dexcom).
//
// ⛔⛔ ČISTĚ ZOBRAZENÍ. Nic nepočítá, nemění ani nepředává do výpočtu dávky:
// vstupem je jen TEXT `source` a čas měření, které karta už ukazuje. Výpočet
// dávky i jeho vstupy zůstávají beze změny (pravidlo majitele „nesahat na
// matematiku"); hledání zdroje jen ČTE lokální DB.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_varovani.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Hodnota `glucose_readings.source` ručního měření glukometrem (stejná
/// konstanta jako `kZdrojGlukometr` v kalkulačce — tady jen pro text).
const String kZdrojGlykemieGlukometr = 'manual';

/// ⭐ D-4 (b) (28. 10. 2026): nejdelší čekání na dohledání zdroje; pak řádek
/// řekne „nevíme" (⛔ prázdné místo bez konce). Jen zobrazení.
const Duration kLimitNacitaniZdroje = Duration(seconds: 3);

/// Druh řádku (čistá funkce [druhZdrojeGlykemie], testy).
enum DruhZdrojeGlykemie {
  /// Senzor z registru (Libre, Dexcom, Syai, … budoucí).
  senzor,

  /// Syai, ale svítí varování o odesílateli (Q5 d).
  syaiNeovereny,

  /// Ruční měření glukometrem.
  glukometr,

  /// Hodnota sloupce, kterou registr nezná.
  neznamy,

  /// Zdroj nedohledán (DK11 „nevíme").
  nevime,
}

/// Jaký řádek ukázat pro [zdroj] (`glucose_readings.source`).
DruhZdrojeGlykemie druhZdrojeGlykemie({
  required String? zdroj,
  required bool svitiVarovaniSyai,
}) {
  if (zdroj == null || zdroj.isEmpty) return DruhZdrojeGlykemie.nevime;
  if (zdroj == kZdrojGlykemieGlukometr) return DruhZdrojeGlykemie.glukometr;
  final d = CgmSourceRegistry.forSourceValue(zdroj);
  if (d == null) return DruhZdrojeGlykemie.neznamy;
  if (d.id == SyaiKlice.idZdroje && svitiVarovaniSyai) {
    return DruhZdrojeGlykemie.syaiNeovereny;
  }
  return DruhZdrojeGlykemie.senzor;
}

/// Ze kterých řádků DB vybrat zdroj glykémie karty: řádky se STEJNÝM časem
/// měření, jaký karta ukazuje. Glukometr ⇒ jen `manual`; CGM ⇒ bez
/// `manual` a bez kalibrací. Jeden jednoznačný zdroj ⇒ ten; žádný nebo víc
/// různých ⇒ `null` („nevíme" / „víc zdrojů", ⛔ hádat).
///
/// ⭐ D-1 (28. 10. 2026): kódy se porovnávají podle ZAŘÍZENÍ z registru
/// (`CgmSourceRegistry.forSourceValue(...).id`) — `libre_api` × `libre_ble`
/// ve stejné sekundě je TÝŽ senzor ⇒ ukáže se (dřív nepravdivé „nevíme").
String? vyberZdrojGlykemieKarty(
  Iterable<({String source, bool isCalibration})> radky, {
  required bool zGlukometru,
}) {
  final z = _zdrojePodleZarizeni(radky, zGlukometru: zGlukometru);
  return z.length == 1 ? z.values.first : null;
}

/// ⭐ D-1: různá zařízení ve stejném čase měření (jména pro větu „víc
/// zdrojů"). Prázdné, když je zdroj jen jeden nebo žádný.
List<String> ruzneZdrojeGlykemieKarty(
  Iterable<({String source, bool isCalibration})> radky, {
  required bool zGlukometru,
}) {
  final z = _zdrojePodleZarizeni(radky, zGlukometru: zGlukometru);
  if (z.length < 2) return const <String>[];
  return [
    for (final kod in z.values)
      CgmSourceRegistry.forSourceValue(kod)?.label ?? kod,
  ]..sort();
}

/// Klíč = id zařízení z registru (neznámý kód = kód sám), hodnota = první
/// kód sloupce `source` toho zařízení (abecedně ⇒ deterministicky).
Map<String, String> _zdrojePodleZarizeni(
  Iterable<({String source, bool isCalibration})> radky, {
  required bool zGlukometru,
}) {
  final kody = <String>[
    for (final r in radky)
      if (zGlukometru
          ? r.source == kZdrojGlykemieGlukometr
          : r.source != kZdrojGlykemieGlukometr && !r.isCalibration)
        r.source,
  ]..sort();
  final out = <String, String>{};
  for (final k in kody) {
    final id = k == kZdrojGlykemieGlukometr
        ? k
        : CgmSourceRegistry.forSourceValue(k)?.id ?? k;
    out.putIfAbsent(id, () => k);
  }
  return out;
}

/// Řádek „Zdroj glykémie: …" — jen text.
///
/// [zdrojGlykemie] = `glucose_readings.source` glykémie, ze které karta
/// vychází (`null` = nedohledáno ⇒ „nevíme"). [svitiVarovani] `null` =
/// přečíst stav varování Syai z prefs ([SyaiVarovaniStav.svitiVarovani]).
class ZdrojGlykemieDavkyRadek extends StatefulWidget {
  const ZdrojGlykemieDavkyRadek({
    super.key,
    required this.zdrojGlykemie,
    this.svitiVarovani,
    this.viceZdroju = const <String>[],
  });

  final String? zdrojGlykemie;
  final bool? svitiVarovani;

  /// ⭐ D-1: jména RŮZNÝCH zařízení se stejným časem měření (z
  /// [ruzneZdrojeGlykemieKarty]). Neprázdné a [zdrojGlykemie] `null` ⇒ věta
  /// „ve stejném čase víc zdrojů (…)" (⛔ nepravdivé „nepodařilo dohledat").
  final List<String> viceZdroju;

  @override
  State<ZdrojGlykemieDavkyRadek> createState() =>
      _ZdrojGlykemieDavkyRadekState();
}

class _ZdrojGlykemieDavkyRadekState extends State<ZdrojGlykemieDavkyRadek> {
  bool _sviti = false;

  @override
  void initState() {
    super.initState();
    final dano = widget.svitiVarovani;
    if (dano != null) {
      _sviti = dano;
    } else {
      unawaited(_nacti());
    }
  }

  @override
  void didUpdateWidget(covariant ZdrojGlykemieDavkyRadek oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Rodič poslal nový stav varování ⇒ převzít (⛔ držet starý ze stavu).
    final dano = widget.svitiVarovani;
    if (dano != null && dano != _sviti) {
      _sviti = dano;
    } else if (dano == null && oldWidget.svitiVarovani != null) {
      unawaited(_nacti());
    }
  }

  Future<void> _nacti() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final sviti = SyaiVarovaniStav.svitiVarovani(prefs);
      if (mounted && sviti != _sviti) setState(() => _sviti = sviti);
    } catch (_) {
      // Nejde zjistit ⇒ bez varování Syai (výpočet se tím nemění nijak).
    }
  }

  @override
  Widget build(BuildContext context) {
    // Bez lokalizace (holé testovací obaly karty) se řádek nekreslí —
    // v appce je lokalizace vždy (MaterialApp s delegáty).
    final l10n = AppLocalizations.of(context);
    if (l10n == null) return const SizedBox.shrink();
    final zdroj = widget.zdrojGlykemie;
    final druh = druhZdrojeGlykemie(zdroj: zdroj, svitiVarovaniSyai: _sviti);
    final vice = druh == DruhZdrojeGlykemie.nevime &&
        widget.viceZdroju.length > 1;
    final text = vice
        ? l10n.vzkZdrojGlykemieViceZdroju(widget.viceZdroju.join(', '))
        : switch (druh) {
            DruhZdrojeGlykemie.senzor => l10n.vzkZdrojGlykemie(
                CgmSourceRegistry.forSourceValue(zdroj)!.label,
              ),
            DruhZdrojeGlykemie.syaiNeovereny => l10n.syaiZdrojDavkyNeovereny,
            DruhZdrojeGlykemie.glukometr => l10n.vzkZdrojGlykemieGlukometr,
            DruhZdrojeGlykemie.neznamy => l10n.vzkZdrojGlykemieNeznamy(zdroj!),
            DruhZdrojeGlykemie.nevime => l10n.vzkZdrojGlykemieNevime,
          };
    final varovani = druh == DruhZdrojeGlykemie.syaiNeovereny;
    final barva = varovani ? context.gb.warn : context.gb.text2;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: DT.s1),
      child: Row(
        children: [
          Icon(
            varovani ? Icons.warning_amber_rounded : Icons.sensors,
            size: 16,
            color: barva,
          ),
          const SizedBox(width: DT.s2),
          Expanded(
            child: Text(
              text,
              key: ValueKey(
                varovani ? 'syai-zdroj-davky' : 'zdroj-glykemie-davky',
              ),
              style: DT.body(fontSize: 13, color: barva),
            ),
          ),
        ],
      ),
    );
  }
}

/// Řádek zdroje pro kartu dávky: dohledá `source` glykémie, kterou karta
/// ukazuje (stejný čas měření [casMereni]), v lokální DB a ukáže
/// [ZdrojGlykemieDavkyRadek]. ⛔ Jen čte — nic nemění, nic nepředává dál.
///
/// [nactiRadky] = jen pro testy; výchozí `GlucoseReadingDao.getByTimeRange`.
class ZdrojGlykemieKartyDavky extends StatefulWidget {
  const ZdrojGlykemieKartyDavky({
    super.key,
    required this.casMereni,
    required this.zGlukometru,
    this.nactiRadky,
    this.svitiVarovani,
  });

  final DateTime casMereni;
  final bool zGlukometru;
  final Future<List<({String source, bool isCalibration})>> Function(
    DateTime cas,
  )? nactiRadky;
  final bool? svitiVarovani;

  @override
  State<ZdrojGlykemieKartyDavky> createState() =>
      _ZdrojGlykemieKartyDavkyState();
}

class _ZdrojGlykemieKartyDavkyState extends State<ZdrojGlykemieKartyDavky> {
  String? _zdroj;
  List<String> _vice = const <String>[];
  bool _hotovo = false;

  /// ⭐ D-4 (b): dohledávání trvá déle než [kLimitNacitaniZdroje] ⇒ „nevíme"
  /// (⛔ prázdné místo bez konce). Přijde-li výsledek později, nahradí ho.
  Timer? _limit;

  /// Pořadí dotazu — starší (pomalejší) odpověď ⛔ přepíše novější.
  int _dotaz = 0;

  @override
  void initState() {
    super.initState();
    unawaited(_zjisti());
  }

  @override
  void didUpdateWidget(covariant ZdrojGlykemieKartyDavky oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.casMereni != widget.casMereni ||
        oldWidget.zGlukometru != widget.zGlukometru) {
      _hotovo = false;
      unawaited(_zjisti());
    }
  }

  @override
  void dispose() {
    _limit?.cancel();
    super.dispose();
  }

  static Future<List<({String source, bool isCalibration})>> _zDb(
    DateTime cas,
  ) async {
    final gi = GetIt.instance;
    if (!gi.isRegistered<GlucoseReadingDao>()) {
      return const <({String source, bool isCalibration})>[];
    }
    final rows =
        await gi<GlucoseReadingDao>().getByTimeRange(from: cas, to: cas);
    return [
      for (final r in rows) (source: r.source, isCalibration: r.isCalibration),
    ];
  }

  Future<void> _zjisti() async {
    final dotaz = ++_dotaz;
    _limit?.cancel();
    _limit = Timer(kLimitNacitaniZdroje, () {
      if (!mounted || dotaz != _dotaz || _hotovo) return;
      debugPrint('[ZdrojGlykemie] dohledani trva prilis dlouho -> nevime');
      setState(() {
        _zdroj = null; // DK11 ⇒ „nevíme"
        _vice = const <String>[];
        _hotovo = true;
      });
    });
    String? zdroj;
    var vice = const <String>[];
    try {
      final radky = await (widget.nactiRadky ?? _zDb)(widget.casMereni);
      zdroj = vyberZdrojGlykemieKarty(radky, zGlukometru: widget.zGlukometru);
      vice = ruzneZdrojeGlykemieKarty(radky, zGlukometru: widget.zGlukometru);
    } catch (e) {
      debugPrint('[ZdrojGlykemie] nejde dohledat: $e');
      zdroj = null; // DK11 ⇒ „nevíme"
    }
    if (!mounted || dotaz != _dotaz) return;
    _limit?.cancel();
    setState(() {
      _zdroj = zdroj;
      _vice = vice;
      _hotovo = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    // Během dohledávání nic (zlomek sekundy; nejdéle [kLimitNacitaniZdroje],
    // pak „nevíme") — potom vždy řádek, i „nevíme".
    if (!_hotovo) return const SizedBox.shrink();
    return ZdrojGlykemieDavkyRadek(
      zdrojGlykemie: _zdroj,
      svitiVarovani: widget.svitiVarovani,
      viceZdroju: _vice,
    );
  }
}
