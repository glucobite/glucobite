import 'dart:async'; // B7 (M5): unawaited
import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/statistics_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/models/statistics_models.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/presentation/pages/supplies/supplies_stats_card.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/info_button.dart';
import 'package:mobile/presentation/widgets/nutrition_day_card.dart'; // T2-C

/// M89+M148: Statistics page — insulin charts + CGM analytics + correlations.
class InsulinStatisticsPage extends StatefulWidget {
  const InsulinStatisticsPage({super.key});

  @override
  State<InsulinStatisticsPage> createState() => _InsulinStatisticsPageState();
}

class _InsulinStatisticsPageState extends State<InsulinStatisticsPage> {
  String _range = 'week'; // day (T2-C), week, month, 3months

  /// ⭐ T2-C (T1-10, O5 A): vybraný kalendářní den rozsahu „Den" (zóna
  /// telefonu = zóna pacienta). Výchozí dnešek; do budoucna ⛔ nejde.
  DateTime _den = DateUtils.dateOnly(DateTime.now());
  List<InsulinDoseRow> _doses = [];
  bool _loading = true;

  // M148: CGM statistics from backend.
  //
  // ⭐ B2-d (2026-09-21): každá sekce si nese VÝSLEDEK SE STAVEM
  // (`ok` / `empty` / `failed`), ⛔ ne holá data. Do té doby služba chybu
  // spolkla a vrátila `null` / `[]` — totéž co prázdná odpověď — takže
  // `_statsLoadFailed` z D1-3 (ráno téhož dne) se ⛔ NIKDY nenastavil: catch
  // pod `Future.wait` byl mrtvý kód a karta „Co tu zatím není“ při 500
  // tvrdila „zatím nemáte dost naměřeno“. Přesně ta záměna, kvůli které
  // vznikla. Výchozí `empty` = stav před načtením (jako dřív prázdné seznamy).
  StatsResult<CGMStats> _cgmStats = const StatsResult.empty();
  StatsResult<List<DailyTIR>> _dailyTIR = const StatsResult.empty();
  StatsResult<List<IOBCGMPoint>> _iobCGM = const StatsResult.empty();
  StatsResult<List<StressCGMPoint>> _stressCGM = const StatsResult.empty();
  StatsResult<List<Map<String, dynamic>>> _isfEstimates =
      const StatsResult.empty(); // M153
  StatsResult<MealDoseStats> _mealDoseStats =
      const StatsResult.empty(); // Sprint 12
  late StatisticsService _statsService;

  /// ⭐ M32 (V3-C, 26. 9. 2026): pořadové číslo POSLEDNÍHO načítání.
  ///
  /// 🔴 Do 26. 9. hlídaly `_loadData` / `_loadStats` jen `mounted`. Rychlé
  /// přepnutí Týden → Měsíc rozjelo dvě načítání naráz; když pomalá odpověď
  /// za týden dorazila AŽ PO měsíční, přepsala ji ⇒ přepínač ukazoval
  /// „Měsíc", ale TIR, průměr a dávky byly za 7 dní (do dalšího přepnutí).
  /// ⇒ Každé načítání si vezme `gen` a výsledek zapíše ⛔ JEN když je pořád
  /// poslední (`gen == _requestGen`). Starší výsledek se tiše zahodí — je to
  /// odpověď na otázku, kterou už nikdo neklade.
  int _requestGen = 0;

  @override
  void initState() {
    super.initState();
    _statsService = StatisticsService(
        dio: GetIt.instance<ApiClient>().dio,);
    _nactiVse();
  }

  /// Jedno „načti znovu" = jedno `gen` pro OBĚ načítání (dávky z lokální DB
  /// i statistiky ze serveru), ať jedno nezneplatní druhé.
  void _nactiVse() {
    final gen = ++_requestGen;
    if (_range == 'day') {
      // ⭐ T2-C: „Den" ukazuje jen kartu Výživa (ta si data načte sama).
      // `gen` zneplatní rozběhnutá načítání týdne/měsíce (M32).
      setState(() => _loading = false);
      return;
    }
    _loadData(gen);
    _loadStats(gen);
  }

  /// M32: platí výsledek načítání [gen] ještě? (stránka žije A nikdo mezitím
  /// nezačal novější načítání).
  bool _platne(int gen) => mounted && gen == _requestGen;

  Future<void> _loadData(int gen) async {
    setState(() => _loading = true);

    final now = DateTime.now();
    final days = _selectedDays;
    final from = DateTime(now.year, now.month, now.day)
        .subtract(Duration(days: days));

    final dao = getIt<InsulinDoseDao>();
    final doses = await dao.getForStatistics(from: from, to: now);

    if (_platne(gen)) {
      setState(() {
        _doses = doses;
        _loading = false;
      });
    }
  }

  int get _selectedDays => _range == 'day'
      ? 1
      : _range == 'week'
          ? 7
          : _range == 'month'
              ? 30
              : 90;

  Future<void> _loadStats(int gen) async {
    // M32: období se zafixuje HNED — `_range` se může během `await` změnit.
    final days = _selectedDays;
    // ⭐ B19.3 (2. 10. 2026, M-115): TITR už NEpočítá appka z lokální DB
    // (jiné filtry než report, váha 1 na čtení) — bere se ze serveru
    // (`/statistics/cgm-stats` → `titr_percent`, stejná funkce jako report).
    try {
      // Každý dotaz vrací StatsResult a ⛔ nikdy nehází — jedna selhaná
      // sekce (500 na jednom endpointu) nesmí strhnout ostatní. Rozjedou se
      // naráz (jako dřív přes Future.wait), sbírají se po jednom, ať typy
      // zůstanou — ⛔ žádné `as List<…>` přetypování.
      final cgmF = _statsService.getCGMStats(days: days);
      final tirF = _statsService.getDailyTIR(days: days);
      // ⭐ M31 (V3-C): IOB × CGM a stres mají na serveru kratší mez (7 / 30
      // dní) ⇒ ptáme se nejvýš na ni a sekce to přizná popiskem
      // ([popisekZkracenehoObdobi]). ⛔ Dřív 720 / 2160 h ⇒ vždy 422.
      final iobF = _statsService.getIOBCGMOverlay(
        hours: math.min(days * 24, StatisticsService.maxIobCgmHours),
      );
      final stressF = _statsService.getStressCGM(
        days: math.min(days, StatisticsService.maxStressDays),
      );
      final cgm = await cgmF;
      final tir = await tirF;
      final iob = await iobF;
      final stress = await stressF;
      // M153: Fetch ISF estimates separately (not time-range dependent)
      final isf = await _statsService.getISFEstimates();
      // Sprint 12: average dose per meal category for the same window.
      final mealDose = await _statsService.getMealDoseStats(days: days);
      // M32: ⛔ starší načítání (jiné období) nesmí přepsat novější.
      if (_platne(gen)) {
        setState(() {
          _cgmStats = cgm;
          _dailyTIR = tir;
          _iobCGM = iob;
          _stressCGM = stress;
          _isfEstimates = isf;
          _mealDoseStats = mealDose;
        });
      }
    } catch (e) {
      // Sem se dojde jen při chybě MIMO službu (ta nehází). I tak: ⛔ nesmí
      // to vypadat jako „nemáte data“ — všechno je ❔ nenačteno.
      debugPrint('[STATS] Load error: $e');
      if (_platne(gen)) {
        setState(() {
          final failed = 'load: $e';
          _cgmStats = StatsResult.failed(failed);
          _dailyTIR = StatsResult.failed(failed);
          _iobCGM = StatsResult.failed(failed);
          _stressCGM = StatsResult.failed(failed);
          _isfEstimates = StatsResult.failed(failed);
          _mealDoseStats = StatsResult.failed(failed);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    // B2-d: sekce se kreslí JEN z `ok` výsledku. `empty` i `failed` nesou
    // prázdno — rozdíl mezi nimi řekne karta „Co tu zatím není“ dole.
    // ⚠️ `cgmStatsData` je i u `empty` (prahy pacienta pro popisek TIR
    // trendu), přehled se z něj ale kreslí jen při `ok`.
    final cgmStatsData = _cgmStats.data;
    final cgmStats = _cgmStats.isOk ? cgmStatsData : null;
    final dailyTIR = _dailyTIR.data ?? const <DailyTIR>[];
    final iobCGM = _iobCGM.data ?? const <IOBCGMPoint>[];
    final stressCGM = _stressCGM.data ?? const <StressCGMPoint>[];
    final isfEstimates = _isfEstimates.data ?? const <Map<String, dynamic>>[];
    final mealDoseStats = _mealDoseStats.data;
    // ⭐ M31: sekce s kratší mezí serveru to ⛔ NEPOTICHU přiznají.
    final iobObdobi = popisekZkracenehoObdobi(
      l10n,
      _selectedDays,
      StatisticsService.maxIobCgmHours ~/ 24,
    );
    final stresObdobi = popisekZkracenehoObdobi(
      l10n,
      _selectedDays,
      StatisticsService.maxStressDays,
    );

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text('Statistiky', style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _range == 'day'
              ? _denView(l10n) // ⭐ T2-C (O5 A)
              : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                // Range switcher (V3)
                _rangeSelector(l10n),
                const SizedBox(height: 24),

                // ZÁSOBY v2: přehled zbývajících zásob (inzulín + senzory).
                // Skryje se sama, když uživatel žádné zásoby nemá. NEjde na
                // hlavní dashboard (ten nepřehlcovat) — patří sem do Statistik.
                const SuppliesStatsCard(),

                // Rapid insulin section
                // AUDIT-FIX 2026-06 v2 (audit §2.4): filtr sjednocen
                // s backendem — jen insulin_type == 'rapid' (dřív
                // != 'long', tj. včetně případných jiných typů).
                _InsulinTypeSection(
                  title: l10n.insulinStatsRapidTitle,
                  doses: _doses.where((d) => d.insulinType == 'rapid').toList(),
                  color: context.gb.copper.accent,
                  range: _range,
                ),
                const SizedBox(height: 24),

                // Long insulin section
                _InsulinTypeSection(
                  title: l10n.insulinStatsLongTitle,
                  doses: _doses.where((d) => d.insulinType == 'long').toList(),
                  color: context.gb.info,
                  range: _range,
                ),
                const SizedBox(height: 16),

                // Note
                AppCard(
                  padding: EdgeInsets.zero,
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      children: [
                        Icon(
                          Icons.info_outline,
                          size: 16,
                          color: theme.colorScheme.onSurface
                              .withValues(alpha: 0.5),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            l10n.insulinStatsPrimeNote,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurface
                                  .withValues(alpha: 0.6),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),

                // === M148: CGM STATISTIKY ===
                if (cgmStats != null) ...[
                  const SizedBox(height: 24),
                  // V6-Z (Předat V6-E, A11Y02): InfoButton má 48 dp cíl ⇒ nadpisy
                  // sekcí jsou ve `Flexible` (jinak přetečení řádku na 360 dp
                  // telefonu / se zvětšeným písmem). Platí pro všechny nadpisy níž.
                  Row(children: [
                    Flexible(child: Text('📊 Glykémie — přehled', style: DT.title(color: context.gb.text, fontSize: 16))),
                    const SizedBox(width: 6),
                    // ⭐ B19.6 (2. 10. 2026, M-135): nápověda jen s UZNÁVANÝMI
                    // cíli (CV ≤ 36 %, čas se senzorem ≥ 70 %). Pryč „Průměr
                    // 6–8" a „GMI < 7 %" — pro průměr ani GMI mezinárodní
                    // cíl není (GMI = odhad HbA1c, cíl HbA1c určuje lékař).
                    const InfoButton(
                      title: 'Glykémie — přehled',
                      description: textNapovedyPrehledu,
                      idealValues: textCiluPrehledu,
                    ),
                  ],),
                  const SizedBox(height: 8),
                  _CGMStatsCard(stats: cgmStats),
                  const SizedBox(height: 12),
                  // ⭐ B19.3: TITR ze serveru (null = starší server ⇒ řádek
                  // se neukáže). Bez hodnocení — uznávaný cíl zatím není.
                  _TIRBarWidget(
                    stats: cgmStats,
                    titrPercent: cgmStats.titrPercent,
                  ),
                ],

                // === TIR TREND ===
                if (dailyTIR.isNotEmpty) ...[
                  const SizedBox(height: 24),
                  Row(children: [
                    Flexible(child: Text('📈 TIR trend po dnech', style: DT.title(color: context.gb.text, fontSize: 16))),
                    const SizedBox(width: 6),
                    // 🔴⛔ POPISEK MUSÍ ŘÍKAT ROZMEZÍ, ZE KTERÉHO ČÍSLO VZNIKLO.
                    //
                    // Do 18. 9. 2026 tu stálo natvrdo „(3.9–10.0 mmol/L)".
                    // Souběžná serverová změna udělala TIR závislý na CÍLI
                    // PACIENTA ⇒ ten popisek se stal NEPRAVDIVÝM: graf mohl
                    // ukazovat TIR pro rozmezí 4,0–9,0 a pod ním text tvrdil
                    // 3,9–10,0. ⛔ Špatně popsané klinické číslo je horší než
                    // žádné — pacient podle něj mění dávkování.
                    //
                    // ⭐ Rozsah se bere z `/statistics/cgm-stats`
                    // (`tir_low`/`tir_high`, tentýž `_resolve_user_targets`,
                    // jakým se počítá i denní TIR) — ⛔ nikdy se nepíše ručně.
                    // ⚠️ `cgmStatsData` může být null (CGM přehled se
                    // nenačetl, TIR trend ano) → pak se přizná, že rozmezí
                    // neznáme. ⛔ Nedosazovat 3,9–10,0 jako „asi to bude ono"
                    // — to je přesně ta lež, kterou tahle změna odstraňuje.
                    InfoButton(
                      title: 'TIR trend po dnech',
                      description: cgmStatsData != null
                          ? 'Denní % času v cílovém rozmezí '
                              '(${desetinnaCarkaVTextuUi(context, cgmStatsData.tirRangeLabel)}) — podle vašeho '
                              'nastaveného cíle.\n\n🟢 Zelený: TIR ≥ 70%\n'
                              '🟡 Oranžový: 50–70%\n🔴 Červený: < 50%\n\n'
                              'Přerušovaná čára = cíl 70%.'
                          : 'Denní % času ve vašem cílovém rozmezí.\n'
                              '⚠️ Rozmezí se teď nenačetlo — najdete ho '
                              'v nastavení cílové glykémie.\n\n'
                              '🟢 Zelený: TIR ≥ 70%\n🟡 Oranžový: 50–70%\n'
                              '🔴 Červený: < 50%\n\n'
                              'Přerušovaná čára = cíl 70%.',
                      idealValues: 'Většina dní nad 70%\n> 50% dní s TIR ≥ 70%',
                    ),
                  ],),
                  const SizedBox(height: 8),
                  _TIRTrendChart(data: dailyTIR),
                ],

                // === IOB × CGM ===
                if (iobCGM.length >= 5) ...[
                  const SizedBox(height: 24),
                  Row(children: [
                    Flexible(child: Text('💉 IOB × Glykémie', style: DT.title(color: context.gb.text, fontSize: 16))),
                    const SizedBox(width: 6),
                    const InfoButton(
                      title: 'IOB × Glykémie overlay',
                      description: '🟢 Zelená: CGM (mmol/L)\n🟡 Oranžová přerušovaná: IOB — aktivní inzulín (U)\n\nKorelace: když IOB roste → glykémie by měla klesat. Pokud neklesá = inzulínová rezistence nebo velké jídlo.',
                      idealValues: 'IOB před jídlem: < 1U\nIOB v noci: < 0.5U',
                    ),
                  ],),
                  if (iobObdobi != null) ...[
                    const SizedBox(height: 4),
                    Text(
                      iobObdobi,
                      key: const Key('stat_iob_obdobi'),
                      style: TextStyle(fontSize: 11, color: context.gb.text3),
                    ),
                  ],
                  const SizedBox(height: 8),
                  _IOBCGMChart(points: iobCGM),
                ],

                // === STRES × CGM ===
                if (stressCGM.length >= 10) ...[
                  const SizedBox(height: 24),
                  Row(children: [
                    Flexible(child: Text('😰 Stres × Glykémie', style: DT.title(color: context.gb.text, fontSize: 16))),
                    const SizedBox(width: 6),
                    const InfoButton(
                      title: 'Stres × Glykémie korelace',
                      description: 'Bodový graf: stres (Garmin) × CGM (±7.5 min).\n\n🟢 Klidný (0–25)\n🟡 Nízký (26–50)\n🟠 Střední (51–75)\n🔴 Vysoký (76–100)\n\nPokud body s vysokým stresem jsou výše → stres zvyšuje glykémii (kortizol).',
                      idealValues: 'r > 0.3: slabá korelace\nr > 0.5: střední (klinicky relevantní)\nr > 0.7: silná',
                    ),
                  ],),
                  if (stresObdobi != null) ...[
                    const SizedBox(height: 4),
                    Text(
                      stresObdobi,
                      key: const Key('stat_stres_obdobi'),
                      style: TextStyle(fontSize: 11, color: context.gb.text3),
                    ),
                  ],
                  const SizedBox(height: 8),
                  _StressCGMScatter(points: stressCGM),
                ],

                // M153: ISF karta
                if (isfEstimates.isNotEmpty) ...[
                  const SizedBox(height: 24),
                  Row(children: [
                    Flexible(child: Text('⚡ Citlivost na inzulín (ISF)', style: DT.title(color: context.gb.text, fontSize: 16))),
                    const SizedBox(width: 6),
                    const InfoButton(
                      title: 'ISF — Citlivost na inzulín',
                      description: 'O kolik mmol/L klesne glykémie po 1U rychlého inzulínu za 4h.\n\nVypočteno z izolovaných korekčních dávek (bez jídla ±2h). Rozdělen dle denní doby.\n\n⚕️ Orientační — nikdy neměň dávkování bez lékaře.',
                      idealValues: 'DM1 dospělí: 1.5–4.0 mmol/L/U\nRáno: nižší ISF (vyšší rezistence)\nPo cvičení: ISF dočasně vyšší',
                    ),
                  ],),
                  const SizedBox(height: 8),
                  ISFCard(estimates: isfEstimates),
                ],

                // Sprint 12: average dose per meal category
                if (mealDoseStats != null &&
                    mealDoseStats.categories.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  const Row(children: [
                    // V6-Z (Předat V6-E): InfoButton má 48 dp cíl ⇒ nadpis
                    // v `Flexible`, ať řádek na úzkém telefonu nepřeteče.
                    Flexible(
                      child: Text(
                        '\uD83D\uDC89 Pr\u016Fm\u011Brn\u00E9 d\u00E1vkov\u00E1n\u00ED dle kategorie j\u00EDdla',
                        style: TextStyle(
                            fontSize: 14, fontWeight: FontWeight.w600,),
                      ),
                    ),
                    SizedBox(width: 6),
                    InfoButton(
                      title: 'Pr\u016Fm\u011Brn\u00E9 d\u00E1vkov\u00E1n\u00ED \u2014 per kategorie',
                      description:
                          'Pr\u016Fm\u011Brn\u00E1 rapid d\u00E1vka inzul\u00EDnu per kategorie '
                          'j\u00EDdla za vybran\u00E9 obdob\u00ED.\n\nPo\u010D\u00EDtaj\u00ED se '
                          'pouze d\u00E1vky p\u0159i\u0159azen\u00E9 k j\u00EDdlu '
                          '(Sprint 10 p\u00E1rov\u00E1n\u00ED). Korek\u010Dn\u00ED d\u00E1vky '
                          'a nespa\u010Drovan\u00E9 bolus\u016F se nezapo\u010D\u00EDt\u00E1vaj\u00ED.',
                      idealValues:
                          'Z\u00E1visl\u00E9 na I:C pom\u011Bru a obsahu sacharid\u016F.\n'
                          'Pro porovn\u00E1n\u00ED trend\u016F v \u010Dase.',
                    ),
                  ],),
                  const SizedBox(height: 8),
                  _MealDoseStatsCard(stats: mealDoseStats),
                ],

                // === CO TU ZATÍM NENÍ A PROČ (11. 9. 2026, rozšířeno 21. 9.) ===
                // ⭐ Sekce výš se při nedostatku dat SKRYJÍ CELÉ (`if (...)`).
                // Uživatel pak vidí kratší obrazovku a ⛔ nemá jak poznat,
                // jestli mu chybí data, nebo se něco rozbilo / nesynchronizovalo.
                //
                // Pravidlo projektu: prázdno ⛔ NESMÍ vypadat jako „vše v pořádku".
                // ⇒ Místo ticha jeden řádek, který PŘIZNÁ, co chybí a kolik.
                //
                // ⚠️ ZÁMĚRNĚ jedna společná karta, ⛔ ne prázdný stav u každé
                // sekce: tohle je obrazovka „hezké mít", ⛔ ne bezpečnostní.
                // Šest velkých prázdných stavů by z ní udělalo seznam výčitek.
                //
                // 21. 9. 2026: karta je AŽ NA KONCI (dřív uprostřed — ISF a
                // dávkování dle kategorie pod ní pořád mizely beze slova) a umí
                // rozlišit „nenačetlo se ze serveru“ od „zatím nemám data“ —
                // ⭐ od B2-d PER SEKCI, protože služba už stav nepolyká.
                // Seznam skládá čistá funkce [chybejiciSekceStatistik].
                _ChybejiciSekce(
                  chybi: chybejiciSekceStatistik(
                    cgmStats: _sekce(_cgmStats, cgmStats?.totalReadings ?? 0),
                    dailyTir: _sekce(_dailyTIR, dailyTIR.length),
                    iobCgm: _sekce(_iobCGM, iobCGM.length),
                    stressCgm: _sekce(_stressCGM, stressCGM.length),
                    isf: _sekce(_isfEstimates, isfEstimates.length),
                    mealDose: _sekce(
                      _mealDoseStats,
                      mealDoseStats?.categories.length ?? 0,
                    ),
                  ),
                ),
              ],
            ),
    );
  }

  /// Stav + počet pro kartu „Co tu zatím není“ z výsledku služby.
  static StavSekce _sekce(StatsResult<Object?> r, int pocet) =>
      (vysledek: r.outcome, pocet: pocet);

  Widget _rangeSelector(AppLocalizations l10n) => _RangeSelector(
        range: _range,
        labels: [
          l10n.t2cStatsDay, // T2-C
          l10n.insulinStatsWeek,
          l10n.insulinStatsMonth,
          l10n.insulinStats3Months,
        ],
        onChanged: (v) {
          setState(() => _range = v);
          _nactiVse(); // M148 + M32 (gen)
        },
      );

  /// ⭐ T2-C (T1-10, O5 A): rozsah „Den" — šipky ← → a karta Výživa.
  ///
  /// Rozhodnutí (zapsané v záznamu T2-C): OSTATNÍ karty Statistik se v „Den"
  /// ⛔ NEUKAZUJÍ. Serverové statistiky počítají klouzavá okna „posledních N
  /// dní" (ne kalendářní den) — pod šipkami s datem by jejich čísla byla za
  /// jiné období, než ukazuje hlavička. Místo tichého zmizení je pod kartou
  /// věta, kde je najít.
  Widget _denView(AppLocalizations l10n) {
    final dnes = DateUtils.dateOnly(DateTime.now());
    final jeDnes = !_den.isBefore(dnes);
    return ListView(
      key: const Key('t2c_statistiky_den'),
      padding: const EdgeInsets.all(16),
      children: [
        _rangeSelector(l10n),
        const SizedBox(height: 16),
        Row(
          children: [
            IconButton(
              key: const Key('t2c_den_predchozi'),
              tooltip: l10n.t2cDayPrev,
              icon: const Icon(Icons.chevron_left),
              onPressed: () => setState(
                () => _den = posunDne(_den, -1, dnes: dnes),
              ),
            ),
            // ⭐ B7 (M5, 30. 9. 2026): ťuknutí na datum / „Dnes" otevře
            // kalendář (dřív jen šipky ← → po jednom dni).
            Expanded(
              child: Tooltip(
                message: l10n.b7DayPickTooltip,
                child: InkWell(
                  key: const Key('b7_den_kalendar'),
                  borderRadius: BorderRadius.circular(DT.rChip),
                  onTap: () => unawaited(_vybratDenVKalendari(l10n)),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(minHeight: 48),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(
                          Icons.calendar_month_outlined,
                          size: 18,
                          color: context.gb.text3,
                        ),
                        const SizedBox(width: 6),
                        Flexible(
                          child: Text(
                            popisDne(l10n, _den, dnes: dnes),
                            key: const Key('t2c_den_popis'),
                            textAlign: TextAlign.center,
                            style: DT.title(color: context.gb.text, fontSize: 16),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
            IconButton(
              key: const Key('t2c_den_dalsi'),
              tooltip: l10n.t2cDayNext,
              icon: const Icon(Icons.chevron_right),
              onPressed: jeDnes
                  ? null
                  : () => setState(
                        () => _den = posunDne(_den, 1, dnes: dnes),
                      ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        NutritionDayCard(den: _den),
        const SizedBox(height: 16),
        Text(
          l10n.t2cDayOtherStatsNote,
          style: TextStyle(fontSize: 12, color: context.gb.text3),
        ),
      ],
    );
  }

  /// ⭐ B7 (M5): výběr dne v kalendáři (jazyk appky — výchozí čeština).
  /// Rozsah [rozsahKalendareDne]: 2 roky zpět až dnešek, ⛔ budoucnost ne.
  Future<void> _vybratDenVKalendari(AppLocalizations l10n) async {
    final dnes = DateUtils.dateOnly(DateTime.now());
    final rozsah = rozsahKalendareDne(dnes);
    final vybrany = await showDatePicker(
      context: context,
      initialDate: omezDenNaRozsah(_den, rozsah),
      firstDate: rozsah.start,
      lastDate: rozsah.end,
      helpText: l10n.b7DayPickHelp,
    );
    if (vybrany == null || !mounted) return;
    setState(() => _den = omezDenNaRozsah(vybrany, rozsah));
  }
}

/// ⭐ B7 (M5): rozsah kalendáře v „Den" — 2 roky zpět (kalendářně, ⛔ ne
/// 730 × 24 h) až DNES; ⛔ do budoucna nejde (stejně jako šipka →).
@visibleForTesting
DateTimeRange rozsahKalendareDne(DateTime dnes) {
  final d = DateUtils.dateOnly(dnes);
  return DateTimeRange(start: DateTime(d.year - 2, d.month, d.day), end: d);
}

/// ⭐ B7 (M5): den oříznutý do [rozsah] (po dnech) — `showDatePicker`
/// jinak spadne na assert `initialDate` mimo `firstDate`/`lastDate`.
@visibleForTesting
DateTime omezDenNaRozsah(DateTime den, DateTimeRange rozsah) {
  final d = DateUtils.dateOnly(den);
  if (d.isBefore(rozsah.start)) return rozsah.start;
  if (d.isAfter(rozsah.end)) return rozsah.end;
  return d;
}

/// ⭐ T2-C: posun vybraného dne o [o] dní — přes kalendářní datum (⛔ ne
/// ±24 h ⇒ správně i přes změnu letního času); do budoucna ⛔ nejde.
@visibleForTesting
DateTime posunDne(DateTime den, int o, {required DateTime dnes}) {
  final novy = DateTime(den.year, den.month, den.day + o);
  final dnesDen = DateUtils.dateOnly(dnes);
  return novy.isAfter(dnesDen) ? dnesDen : novy;
}

/// ⭐ T2-C: „Dnes" / „Včera" / „28. 9. 2026".
@visibleForTesting
String popisDne(AppLocalizations l10n, DateTime den, {required DateTime dnes}) {
  final d = DateUtils.dateOnly(den);
  final t = DateUtils.dateOnly(dnes);
  if (d == t) return l10n.t2cDayToday;
  if (d == DateTime(t.year, t.month, t.day - 1)) return l10n.t2cDayYesterday;
  return '${d.day}. ${d.month}. ${d.year}';
}

/// ⭐ M31 (V3-C, 26. 9. 2026): popisek sekce, která ukazuje KRATŠÍ období,
/// než je vybrané nahoře (server má pro ni nižší mez — viz
/// `StatisticsService.maxIobCgmHours` / `maxStressDays`).
///
/// `null` = sekce ukazuje celé vybrané období, popisek netřeba.
/// ⛔ Pod přepínačem „Měsíc" nesmí potichu stát graf za 7 dní.
String? popisekZkracenehoObdobi(
  AppLocalizations l10n,
  int vybraneDny,
  int maxDny,
) =>
    vybraneDny > maxDny ? l10n.insulinStatsShortenedPeriod(maxDny) : null;

/// Vstup pro [chybejiciSekceStatistik]: jak dopadl dotaz sekce a kolik
/// položek přišlo (dny / body / párování / odhady / kategorie / měření).
typedef StavSekce = ({StatsOutcome vysledek, int pocet});

/// Společný text pro sekci, která se ❔ NENAČETLA. ⛔ Nesmí obsahovat „zatím“
/// ani „nemáte“ — to by byla lež o příčině (data možná jsou, jen nedorazila).
const String _nenacetloSe =
    'nenačetlo se ze serveru (offline nebo chyba serveru) — '
    'zkuste to za chvíli znovu';

/// ČISTÉ ROZHODNUTÍ, co karta „Co tu zatím není“ přizná. Bez widgetů, ať to
/// jde otestovat (`test/statistiky_prazdno_neni_ok_2026_09_21_test.dart`,
/// `test/statistiky_tri_stavy_2026_09_21c_test.dart`).
///
/// ⭐ B2-d (2026-09-21): každá sekce má TŘI STAVY —
///   * `failed`  ⇒ ❔ „nenačetlo se“ (⛔ NIKDY „zatím nemáte dost naměřeno“;
///                 to by byla lež o příčině),
///   * `empty`   ⇒ server odpověděl, dat není ⇒ „zatím …“,
///   * `ok`      ⇒ řádek jen pod prahem sekce (5 bodů, 10 párování) — s
///                 POKROKEM („zatím jich je 3“).
/// Když selhalo VŠECHNO, je to jeden společný řádek, ⛔ ne šest výčitek.
/// Prahy jsou tytéž, kterými se sekce výš zapínají.
@visibleForTesting
List<(String, String)> chybejiciSekceStatistik({
  required StavSekce cgmStats,
  required StavSekce dailyTir,
  required StavSekce iobCgm,
  required StavSekce stressCgm,
  required StavSekce isf,
  required StavSekce mealDose,
}) {
  final vsechny = [cgmStats, dailyTir, iobCgm, stressCgm, isf, mealDose];
  if (vsechny.every((s) => s.vysledek == StatsOutcome.failed)) {
    return const [
      (
        '📊 Statistiky ze serveru',
        'nenačetly se (offline nebo chyba serveru) — nic z níže uvedeného '
            'proto nejde ukázat; zkuste to za chvíli znovu',
      ),
    ];
  }

  /// Řádek sekce: ❔ selhání má přednost; jinak [prazdno], když je pod prahem.
  (String, String)? radek(
    String nazev,
    StavSekce s, {
    required bool Function(int pocet) chybi,
    required String Function(int pocet) prazdno,
  }) {
    if (s.vysledek == StatsOutcome.failed) return (nazev, _nenacetloSe);
    if (chybi(s.pocet)) return (nazev, prazdno(s.pocet));
    return null;
  }

  return [
    radek(
      '📊 Glykémie — přehled',
      cgmStats,
      chybi: (n) => n == 0,
      prazdno: (_) => 'za vybrané období nejsou žádná CGM data',
    ),
    radek(
      '📈 TIR trend po dnech',
      dailyTir,
      chybi: (n) => n == 0,
      prazdno: (_) => 'zatím není ani jeden celý den s CGM daty',
    ),
    radek(
      '💉 IOB × Glykémie',
      iobCgm,
      chybi: (n) => n < 5,
      prazdno: (n) => 'potřebuje aspoň 5 bodů, zatím jich je $n',
    ),
    radek(
      '😰 Stres × Glykémie',
      stressCgm,
      chybi: (n) => n < 10,
      prazdno: (n) => 'potřebuje aspoň 10 párování s Garminem, zatím jich je $n',
    ),
    radek(
      '⚡ Citlivost na inzulín (ISF)',
      isf,
      chybi: (n) => n == 0,
      prazdno: (_) =>
          'zatím žádná izolovaná korekční dávka (bez jídla ±2 h), ze které by šla spočítat',
    ),
    radek(
      '💉 Průměrné dávkování dle kategorie jídla',
      mealDose,
      chybi: (n) => n == 0,
      prazdno: (_) => 'zatím žádná dávka spárovaná s jídlem, které má kategorii',
    ),
  ].nonNulls.toList();
}

// ─── V3: Range selector (přepínač období) ────────────────────────

class _RangeSelector extends StatelessWidget {
  const _RangeSelector({
    required this.range,
    required this.labels,
    required this.onChanged,
  });

  final String range;
  final List<String> labels; // [day, week, month, 3months]
  final ValueChanged<String> onChanged;

  static const _values = ['day', 'week', 'month', '3months']; // T2-C: + day

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: context.gb.surface,
        border: Border.all(color: context.gb.border),
        borderRadius: BorderRadius.circular(DT.rPill),
      ),
      padding: const EdgeInsets.all(4),
      child: Row(
        children: [
          for (int i = 0; i < _values.length; i++)
            Expanded(
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: () => onChanged(_values[i]),
                child: Container(
                  alignment: Alignment.center,
                  padding: const EdgeInsets.symmetric(vertical: 9),
                  decoration: BoxDecoration(
                    color: range == _values[i]
                        ? context.gb.surface3
                        : Colors.transparent,
                    borderRadius: BorderRadius.circular(DT.rPill),
                  ),
                  child: Text(
                    labels[i],
                    style: DT.font(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w600,
                      color: range == _values[i] ? context.gb.text : context.gb.text3,
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

// ─── M148: CGM Stats Card (V3) ───────────────────────────────────

class _CGMStatsCard extends StatelessWidget {
  final CGMStats stats;
  const _CGMStatsCard({required this.stats});

  @override
  Widget build(BuildContext context) {
    final cvColor = stats.cvPercent <= 36 ? context.gb.gluIn : context.gb.gluHigh;
    final actColor = stats.sensorActivePercent >= 70 ? context.gb.gluIn : context.gb.gluHigh;
    return AppCard(
      child: Column(
        children: [
          StatTilesRow(tiles: [
            StatTile(
              label: 'Průměr',
              value: mmolUi(context, stats.avgGlucose), // 🔢 N10
              valueColor: context.gb.forGlucose(stats.avgGlucose),
            ),
            // ⭐ B19.1: GMI bez barvy; < 10 dní s ≥ 70 % dat ⇒ „—".
            StatTile(
              label: 'GMI',
              value: desetinnaCarkaVTextuUi(context, stats.gmiText),
            ),
            StatTile(
              label: 'CV',
              value: '${stats.cvPercent.toStringAsFixed(0)}%',
              valueColor: cvColor,
            ),
          ],),
          const SizedBox(height: 8),
          StatTilesRow(tiles: [
            StatTile(label: 'SD', value: mmolUi(context, stats.sdGlucose)),
            StatTile(label: 'Měření', value: '${stats.totalReadings}'),
            StatTile(
              label: 'Aktivita',
              value: '${stats.sensorActivePercent}%',
              valueColor: actColor,
            ),
          ],),
          // ⭐ B19.1: co GMI je a kolik dat za ním stojí (DK11 — „—" vždy
          // s vysvětlením).
          if (stats.gmiPoznamkaText(AppLocalizations.of(context)!) != null) ...[
            const SizedBox(height: 8),
            Text(
              desetinnaCarkaVTextuUi(context, stats.gmiPoznamkaText(AppLocalizations.of(context)!)!),
              style: DT.font(fontSize: 12, color: context.gb.text3),
            ),
          ],
        ],
      ),
    );
  }
}

/// ⭐ B19.6 (2. 10. 2026, M-135): texty nápovědy „Glykémie — přehled".
/// Veřejné kvůli testu (jen uznávané cíle: CV ≤ 36 %, čas se senzorem ≥ 70 %).
const String textNapovedyPrehledu =
    'Souhrn CGM dat za vybrané období: průměr, variabilita (SD, CV), GMI '
    'a aktivita senzoru. Průměr ani GMI nemají uznávaný cíl — GMI je odhad '
    'HbA1c z CGM, porovnejte ho s cílem HbA1c od lékaře. GMI se ukazuje od '
    '10 dní s ≥ 70 % dat (do 14 dní orientačně).';
const String textCiluPrehledu = 'CV ≤ 36 %\nČas se senzorem (aktivita) ≥ 70 %';

// ─── M148: TIR Bar (V3) ──────────────────────────────────────────

/// ⭐ B18.4: klinické „pod 3,9" (fixní práh, vč. pod 3,0) — samostatný údaj
/// pod pruhem, ⛔ ne segment pruhu (jiné měřítko než „pod cílem").
/// ⭐ U4 (11. 10. 2026): text z ARB podle jazyka (dřív natvrdo česky i v EN).
/// Bez [l10n] česky (stejná věta z ARB). ⛔ Číslo beze změny.
String textZTohoPod39(CGMStats stats, [AppLocalizations? l10n]) {
  final l = l10n ?? lookupAppLocalizations(const Locale('cs'));
  // 🔢 N10 dotažení: desetinná čárka podle jazyka (jen zobrazení).
  return l.statsTirBelow39(
    mmolText(stats.tbr1Percent, l.localeName.split('_').first),
  );
}

/// U3-3 / PA-6 (2026-10-08): pruh „Čas v rozmezí" na Statistikách.
/// Popisky z ARB (dřív natvrdo česky i v EN / SK). Do popisku jde JEN slovo —
/// procento k němu připíše legenda [TirBar] sama (dřív bylo procento
/// v popisku i z legendy ⇒ „V cíli 75% 75%"). ⛔ Hodnoty beze změny.
@visibleForTesting
TirBar tirBarStatistik(
  CGMStats stats,
  double? titrPercent,
  AppLocalizations l10n,
) =>
    TirBar(
      inPct: stats.tirPercent,
      lowPct: stats.belowTargetForBar,
      highPct: stats.tar1Percent,
      titrPct: titrPercent,
      labelIn: l10n.tirInRange,
      labelLow: l10n.statsTirBelowTarget,
      labelHigh: l10n.tirAbove,
    );

class _TIRBarWidget extends StatelessWidget {
  final CGMStats stats;

  /// ⭐ B19.3: TITR (3,9–7,8) ze serveru (`titr_percent`); null = nezobrazit.
  final double? titrPercent;
  const _TIRBarWidget({required this.stats, this.titrPercent});

  @override
  Widget build(BuildContext context) {
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            AppLocalizations.of(context)!.statsTirCardTitle,
            style: DT.label(color: context.gb.text2, fontSize: 12.5),
          ),
          const SizedBox(height: 12),
          // ⭐ B18.4 (2. 10. 2026, M-104): pruh = pod cílem + v cíli + nad
          // cílem = 100 %. Dřív `tbr1Percent` (fixní 3,9) ⇒ u cíle od 3,8
          // přes 100 %. Klinické „pod 3,9" zvlášť pod pruhem.
          tirBarStatistik(
            stats,
            titrPercent,
            AppLocalizations.of(context)!,
          ),
          const SizedBox(height: 6),
          Text(
            textZTohoPod39(stats, AppLocalizations.of(context)),
            style: DT.font(fontSize: 12, color: context.gb.text2),
          ),
        ],
      ),
    );
  }
}

// ─── Co tu zatím není a proč (11. 9. 2026) ──────────────────────
//
// ⭐ PROČ TENHLE WIDGET EXISTUJE. Sekce statistik se při nedostatku dat
// skrývají CELÉ (`if (_stressCGM.length >= 10) ...[ nadpis + graf ]`).
// Obrazovka je pak prostě kratší — ⛔ a uživatel nemá jak poznat rozdíl mezi:
//   • „ještě nemám dost naměřeno"  (⭐ v pořádku, chce to čas)
//   • „nesynchronizovalo se"       (⚠️ něco je jinak)
//   • „rozbilo se to"              (⛔ porucha)
//
// ⭐⭐ PRAVIDLO PROJEKTU: prázdno ⛔ nesmí vypadat jako „vše v pořádku".
// Tady to stojí jeden řádek na sekci, který PŘIZNÁ důvod — včetně čísla
// („zatím jich je 3"), takže je vidět i POKROK.
//
// ⛔ CO TENHLE WIDGET ZÁMĚRNĚ NEDĚLÁ: ⛔ nepřidává tlačítko ani radu „co s tím".
// U těchhle tří sekcí totiž ⛔ není co poradit — jediná cesta je nosit senzor
// dál. ⭐ Falešná výzva k akci by byla horší než strohé konstatování.
class _ChybejiciSekce extends StatelessWidget {
  /// Dvojice (název sekce, důvod). Prázdný seznam ⇒ widget se nekreslí.
  final List<(String, String)> chybi;
  const _ChybejiciSekce({required this.chybi});

  @override
  Widget build(BuildContext context) {
    // ⭐ Tohle je JEDINÝ případ, kdy se tu smí zmizet beze slova: když
    // nechybí nic, ⛔ není co přiznávat.
    if (chybi.isEmpty) return const SizedBox.shrink();

    return Padding(
      padding: const EdgeInsets.only(top: 24),
      child: AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Co tu zatím není', style: DT.title(color: context.gb.text, fontSize: 14)),
            const SizedBox(height: 8),
            for (final (nazev, duvod) in chybi)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('·  ', style: TextStyle(color: context.gb.text3)),
                    Expanded(
                      child: RichText(
                        text: TextSpan(
                          style: TextStyle(fontSize: 12, color: context.gb.text3, height: 1.35),
                          children: [
                            TextSpan(
                              text: nazev,
                              style: TextStyle(fontWeight: FontWeight.w600, color: context.gb.text2),
                            ),
                            TextSpan(text: ' — $duvod'),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

// ─── M148: TIR Trend Chart ───────────────────────────────────────
//
// ⭐⭐ 23. 9. 2026 — PROČ SMÍ TENHLE WIDGET ZMIZET BEZE SLOVA (D1-3, dokončení)
// „Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje" — proto se
// prázdné `SizedBox.shrink()` na téhle stránce musí VŽDY doložit, kdo místo
// něj uživateli řekne PROČ.
//
// Tady to je: graf se staví jen pod `if (dailyTIR.isNotEmpty)` (viz sekce
// „=== TIR TREND ===" výš) a ❔ nenačtení / ✅ prázdný výsledek přiznává
// společná karta „Co tu zatím není" přes [chybejiciSekceStatistik] (řádek
// „📈 TIR trend po dnech"). Ta ⛔ NIKDY neřekne „nemáte data", když šlo
// o chybu načtení — `failed` má vlastní text „nenačetlo se ze serveru".
//
// ⛔ Vlastní prázdný stav uvnitř grafu by byl LEŽ: widget dostává jen
// `List<DailyTIR>` a z prázdného seznamu ⛔ NEJDE poznat „server odpověděl,
// dat není" od „nenačetlo se". Rozdíl zná jen `StatsResult` o patro výš.
// Proto se rozhodování ⛔ nepřesouvá sem a graf zůstává hloupý.
//
// 🪤 Ta podmínka je tedy jen POJISTKA proti prázdnému `BarChart`, ⛔ ne
// prázdný stav — a v ladicím běhu (test/debug) hlasitě upozorní, kdyby někdo
// volání výš odstranil a graf se začal stavět i pro prázdná data.

class _TIRTrendChart extends StatelessWidget {
  final List<DailyTIR> data;
  const _TIRTrendChart({required this.data});

  @override
  Widget build(BuildContext context) {
    assert(
      data.isNotEmpty,
      '_TIRTrendChart s prázdnými daty: volající ztratil podmínku '
      '`if (dailyTIR.isNotEmpty)`. Graf by zmizel beze slova a důvod by '
      'uživateli neřekl NIKDO — karta „Co tu zatím není" se řídí stavem '
      'sekce, ne tímhle widgetem.',
    );
    if (data.isEmpty) return const SizedBox.shrink();

    return AppCard(
      padding: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: SizedBox(
          height: 150,
          child: BarChart(BarChartData(
            barGroups: data.asMap().entries.map((e) =>
              BarChartGroupData(x: e.key, barRods: [
                BarChartRodData(
                  toY: e.value.tirPercent,
                  color: e.value.tirPercent >= 70
                      ? context.gb.gluIn
                      : e.value.tirPercent >= 50
                          ? context.gb.gluHigh
                          : context.gb.gluLow,
                  width: 8,
                  borderRadius: const BorderRadius.vertical(top: Radius.circular(3)),
                ),
              ],),
            ).toList(),
            maxY: 100, minY: 0,
            gridData: FlGridData(
              show: true, horizontalInterval: 25,
              getDrawingHorizontalLine: (val) => FlLine(
                color: val == 70 ? context.gb.gluIn.withValues(alpha: 0.4) : context.gb.border,
                strokeWidth: val == 70 ? 1.5 : 0.5,
                dashArray: val == 70 ? [5, 3] : null,),
              drawVerticalLine: false,
            ),
            titlesData: FlTitlesData(
              leftTitles: AxisTitles(sideTitles: SideTitles(showTitles: true, reservedSize: 28, interval: 25,
                getTitlesWidget: (v, _) => Text('${v.toInt()}%', style: TextStyle(fontSize: 8, color: context.gb.text3)),),),
              bottomTitles: AxisTitles(sideTitles: SideTitles(showTitles: true, reservedSize: 16,
                getTitlesWidget: (v, _) {
                  final i = v.toInt();
                  if (i < 0 || i >= data.length || i % 3 != 0) return const SizedBox.shrink();
                  final d = data[i].date;
                  return Text('${d.day}.${d.month}', style: TextStyle(fontSize: 8, color: context.gb.text3));
                },),),
              topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
              rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
            ),
            borderData: FlBorderData(show: false),
          ),),
        ),
      ),
    );
  }
}

// ─── M148: IOB × CGM Overlay Chart ──────────────────────────────

class _IOBCGMChart extends StatelessWidget {
  final List<IOBCGMPoint> points;
  const _IOBCGMChart({required this.points});

  @override
  Widget build(BuildContext context) {
    if (points.length < 5) return const SizedBox.shrink();
    final start = points.first.timestamp;

    final cgmSpots = points
        .where((p) => p.cgmValue != null)
        .map((p) => FlSpot(p.timestamp.difference(start).inMinutes.toDouble(), p.cgmValue!))
        .toList();
    final iobSpots = points
        .map((p) => FlSpot(p.timestamp.difference(start).inMinutes.toDouble(), p.iobValue * 2))
        .toList();

    return AppCard(
      padding: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: [
          Row(children: [
            _leg(context, context.gb.gluIn, 'CGM (mmol/L)'),
            const SizedBox(width: 12),
            _leg(context, context.gb.gluHigh, 'IOB (U, ×2)'),
          ],),
          const SizedBox(height: 8),
          SizedBox(
            height: 150,
            child: LineChart(LineChartData(
              lineBarsData: [
                if (cgmSpots.isNotEmpty)
                  LineChartBarData(spots: cgmSpots, isCurved: true, color: context.gb.gluIn,
                      barWidth: 2, dotData: const FlDotData(show: false),),
                LineChartBarData(spots: iobSpots, isCurved: true, color: context.gb.gluHigh,
                    barWidth: 1.5, dotData: const FlDotData(show: false), dashArray: [4, 2],),
              ],
              gridData: const FlGridData(show: true, drawVerticalLine: false),
              titlesData: const FlTitlesData(
                topTitles: AxisTitles(sideTitles: SideTitles(showTitles: false)),
                bottomTitles: AxisTitles(sideTitles: SideTitles(showTitles: false)),
                rightTitles: AxisTitles(sideTitles: SideTitles(showTitles: false)),
              ),
              borderData: FlBorderData(show: false),
            ),),
          ),
        ],),
      ),
    );
  }

  Widget _leg(BuildContext context, Color c, String t) => Row(mainAxisSize: MainAxisSize.min, children: [
    Container(width: 14, height: 2, color: c), const SizedBox(width: 4),
    Text(t, style: TextStyle(fontSize: 9, color: context.gb.text3)),
  ],);
}

// ─── M148: Stress × CGM Scatter ─────────────────────────────────

class _StressCGMScatter extends StatelessWidget {
  final List<StressCGMPoint> points;
  const _StressCGMScatter({required this.points});

  @override
  Widget build(BuildContext context) {
    if (points.length < 10) return const SizedBox.shrink();

    final spots = points.map((p) => ScatterSpot(
      p.stress.toDouble(), p.cgmValue,
      dotPainter: FlDotCirclePainter(radius: 3,
          color: _sc(context, p.stress).withValues(alpha: 0.6), strokeWidth: 0,),
    ),).toList();

    return AppCard(
      padding: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${points.length} párování (stres × CGM ±7,5 min)',
              style: TextStyle(fontSize: 9, color: context.gb.text3),),
          const SizedBox(height: 8),
          SizedBox(
            height: 160,
            child: ScatterChart(ScatterChartData(
              scatterSpots: spots,
              minX: 0, maxX: 100, minY: 2.0, maxY: 15.0,
              gridData: const FlGridData(show: true),
              titlesData: FlTitlesData(
                leftTitles: AxisTitles(sideTitles: SideTitles(showTitles: true, reservedSize: 28,
                    getTitlesWidget: (v, _) => Text(v.toStringAsFixed(0), style: TextStyle(fontSize: 8, color: context.gb.text3)),),),
                bottomTitles: AxisTitles(sideTitles: SideTitles(showTitles: true, reservedSize: 16, interval: 25,
                    getTitlesWidget: (v, _) => Text('${v.toInt()}', style: TextStyle(fontSize: 8, color: context.gb.text3)),),),
                topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
              ),
              borderData: FlBorderData(show: false),
            ),),
          ),
          Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
            Text('← Klidný   Stres   Vysoký →', style: TextStyle(fontSize: 8, color: context.gb.text3)),
            Text('CGM mmol/L ↑', style: TextStyle(fontSize: 8, color: context.gb.text3)),
          ],),
        ],),
      ),
    );
  }

  Color _sc(BuildContext context, int s) {
    if (s <= 25) return context.gb.gluIn;
    if (s <= 50) return context.gb.gluHigh;
    if (s <= 75) return context.gb.gluHigh;
    return context.gb.gluLow;
  }
}

class _InsulinTypeSection extends StatelessWidget {
  const _InsulinTypeSection({
    required this.title,
    required this.doses,
    required this.color,
    required this.range,
  });

  final String title;
  final List<InsulinDoseRow> doses;
  final Color color;
  final String range;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    // AUDIT-FIX 2026-06 v2 (audit §2.4 — „průměr 29,6 > max den 25,3"):
    // 1) Graf kreslí jen dny startDay…VČERA, ale průměr dřív zahrnoval
    //    i skrytý (rozpracovaný) dnešek → avg a sloupce z různých sad.
    //    Dnešní dávky proto z výpočtu vyřazujeme úplně.
    // 2) Dřív se dělilo jen počtem „dnů s dávkami" (M91) → při výpadku
    //    záznamů průměr neodpovídal realitě „U/den". Teď dělíme počtem
    //    KALENDÁŘNÍCH dnů zobrazeného okna — od prvního dne s daty
    //    (aby krátká historie nepodhodnocovala) do včerejška včetně.
    // Invariant: avg ≤ max zobrazený sloupec.
    final today = DateTime.now();
    final todayMidnight = DateTime(today.year, today.month, today.day);
    final visibleDoses = doses
        .where((d) => d.timestamp.isBefore(todayMidnight))
        .toList();

    // Group by day and sum amounts.
    final dailyTotals = <DateTime, double>{};
    for (final dose in visibleDoses) {
      final day = DateTime(
        dose.timestamp.year,
        dose.timestamp.month,
        dose.timestamp.day,
      );
      dailyTotals[day] = (dailyTotals[day] ?? 0) + dose.amount;
    }

    final totalUnits =
        visibleDoses.fold<double>(0, (sum, d) => sum + d.amount);
    final days = range == 'week'
        ? 7
        : range == 'month'
            ? 30
            : 90;
    // Kalendářní dny: první den s daty v okně … včerejšek (včetně).
    DateTime? firstDayWithData;
    for (final day in dailyTotals.keys) {
      if (firstDayWithData == null || day.isBefore(firstDayWithData)) {
        firstDayWithData = day;
      }
    }
    final calendarDays = firstDayWithData == null
        ? 0
        : todayMidnight.difference(firstDayWithData).inDays;
    final avgPerDay =
        calendarDays > 0 ? totalUnits / calendarDays : 0.0;
    final periodLabel =
        range == 'week' ? 'týden' : range == 'month' ? 'měsíc' : '3 měsíce';

    return AppCard(
      padding: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: DT.title(color: context.gb.text, fontSize: 16)),
            const SizedBox(height: 12),
            if (dailyTotals.isEmpty)
              Text(
                l10n.insulinNoData,
                style: theme.textTheme.bodyMedium?.copyWith(
                  color:
                      theme.colorScheme.onSurface.withValues(alpha: 0.5),
                ),
              )
            else ...[
              // Bar chart
              SizedBox(
                height: 150,
                child: _buildBarChart(context, dailyTotals, days),
              ),
              const SizedBox(height: 12),
              // Stats
              Row(
                children: [
                  _StatChip(
                    label: l10n.insulinStatsAvg,
                    value: '${mmolUi(context, avgPerDay)} U/${l10n.insulinStatsDay}',
                  ),
                  const SizedBox(width: 16),
                  _StatChip(
                    label: l10n.insulinStatsTotal,
                    value: '${totalUnits.toStringAsFixed(0)} U / $periodLabel',
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildBarChart(
    BuildContext context,
    Map<DateTime, double> dailyTotals,
    int days,
  ) {
    final now = DateTime.now();
    final startDay =
        DateTime(now.year, now.month, now.day).subtract(Duration(days: days));

    // Build bar groups
    final barGroups = <BarChartGroupData>[];
    // M91: Start with actual data maximum for proper bar scaling
    double maxY = dailyTotals.values.fold(0.0, (m, v) => v > m ? v : m);
    if (maxY < 5) maxY = 5; // minimum scale

    for (int i = 0; i < days; i++) {
      final day = startDay.add(Duration(days: i));
      final dayKey = DateTime(day.year, day.month, day.day);
      final total = dailyTotals[dayKey] ?? 0;
      if (total > maxY) maxY = total;
      barGroups.add(
        BarChartGroupData(
          x: i,
          barRods: [
            BarChartRodData(
              toY: total,
              color: color.withValues(alpha: 0.7),
              width: days <= 7 ? 24 : days <= 30 ? 6 : 2,
              borderRadius: const BorderRadius.vertical(
                top: Radius.circular(2),
              ),
            ),
          ],
        ),
      );
    }

    return BarChart(
      BarChartData(
        barGroups: barGroups,
        maxY: (maxY * 1.2).ceilToDouble(),
        gridData: const FlGridData(show: false),
        borderData: FlBorderData(show: false),
        titlesData: FlTitlesData(
          topTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          rightTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: days <= 7,
              reservedSize: 22,
              getTitlesWidget: (value, meta) {
                final i = value.toInt();
                if (i < 0 || i >= days) return const SizedBox.shrink();
                final day = startDay.add(Duration(days: i));
                return Text(
                  '${day.day}.${day.month}',
                  style: Theme.of(context).textTheme.labelSmall,
                );
              },
            ),
          ),
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 32,
              interval: maxY > 20 ? 10 : 5,
              getTitlesWidget: (value, meta) {
                return Text(
                  value.toInt().toString(),
                  style: Theme.of(context).textTheme.labelSmall,
                );
              },
            ),
          ),
        ),
        barTouchData: BarTouchData(
          enabled: true,
          touchTooltipData: BarTouchTooltipData(
            getTooltipItem: (group, groupIndex, rod, rodIndex) {
              if (rod.toY == 0) return null;
              return BarTooltipItem(
                '${mmolUi(context, rod.toY)} U',
                TextStyle(
                  color: color,
                  fontWeight: FontWeight.bold,
                  fontSize: 12,
                ),
              );
            },
          ),
        ),
      ),
    );
  }
}

class _StatChip extends StatelessWidget {
  const _StatChip({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: theme.textTheme.labelSmall?.copyWith(
            color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
          ),
        ),
        Text(
          value,
          style: theme.textTheme.bodyMedium?.copyWith(
            fontWeight: FontWeight.bold,
          ),
        ),
      ],
    );
  }
}

// ─── M153: ISF Card ─────────────────────────────────────────────

/// ⭐ U4 (11. 10. 2026): popisky karty ISF z ARB — dřív natvrdo česky BEZ
/// diakritiky („Rano", „Vecer", „nizka", „Orientacni. Konzultuj s lekarem")
/// i v EN / SK. Klíče bloků (`rano` …) jsou ze serveru — ⛔ nemění se.
/// Neznámý blok ⇒ ukáže se jeho klíč tak, jak přišel (DK11).
@visibleForTesting
String isfBlokPopisek(AppLocalizations l10n, String blok) => switch (blok) {
      'rano' => l10n.isfCardMorning,
      'odpoledne' => l10n.isfCardAfternoon,
      'vecer' => l10n.isfCardEvening,
      'noc' => l10n.isfCardNight,
      _ => blok,
    };

/// U4: spolehlivost odhadu ISF (`confidence_score` ze serveru) z ARB.
/// Neznámá / chybějící hodnota ⇒ prázdný text (jako dřív).
@visibleForTesting
String isfSpolehlivostPopisek(AppLocalizations l10n, String? conf) =>
    switch (conf) {
      'high' => l10n.isfCardConfidenceHigh,
      'medium' => l10n.isfCardConfidenceMedium,
      'low' => l10n.isfCardConfidenceLow,
      _ => '',
    };

/// Karta ISF (veřejná kvůli testu U4 — ⛔ jinak beze změny chování).
class ISFCard extends StatelessWidget {
  final List<Map<String, dynamic>> estimates;
  const ISFCard({super.key, required this.estimates});

  /// Pořadí bloků (klíče `time_block` ze serveru).
  static const _blocks = ['rano', 'odpoledne', 'vecer', 'noc'];

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;

    return AppCard(
      padding: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.isfCardSubtitle,
                style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurface.withValues(alpha: 0.5),),),
            const SizedBox(height: 10),
            ..._blocks.map((blok) {
              final popisek = isfBlokPopisek(l10n, blok);
              final data = estimates.firstWhere(
                  (est) => est['time_block'] == blok,
                  orElse: () => <String, dynamic>{},);
              if (data.isEmpty) {
                return _row(context, l10n, popisek, null, null);
              }
              return _row(context, l10n, popisek,
                  (data['isf_value'] as num?)?.toDouble(),
                  data['confidence_score'] as String?,);
            }),
            const SizedBox(height: 8),
            Text(
              l10n.isfCardDisclaimer,
              style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.4),
                  fontSize: 10,),
            ),
          ],
        ),
      ),
    );
  }

  Widget _row(
    BuildContext ctx,
    AppLocalizations l10n,
    String label,
    double? isf,
    String? conf,
  ) {
    final theme = Theme.of(ctx);
    Color confColor = ctx.gb.text3;
    final confLabel = isfSpolehlivostPopisek(l10n, conf);
    if (conf == 'high') {
      confColor = ctx.gb.gluIn;
    } else if (conf == 'medium') {
      confColor = ctx.gb.gluHigh;
    } else if (conf == 'low') {
      confColor = ctx.gb.gluLow;
    }

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(children: [
        Expanded(
            flex: 3,
            child: Text(label,
                style: theme.textTheme.bodySmall,),),
        Expanded(
          flex: 3,
          child: Text(
            isf != null
                ? '${mmolUi(ctx, isf, mista: 2)} mmol/L/U'
                : l10n.isfCardNotEnoughData,
            style: theme.textTheme.bodyMedium?.copyWith(
                fontWeight: FontWeight.w600,
                color: isf != null ? null : theme.colorScheme.onSurface.withValues(alpha: 0.3),),
          ),
        ),
        if (conf != null)
          Text(confLabel,
              style: TextStyle(fontSize: 10, color: confColor),),
      ],),
    );
  }
}

// ─── Sprint 12: Meal dose stats per category ─────────────────────

class _MealDoseStatsCard extends StatelessWidget {
  final MealDoseStats stats;
  const _MealDoseStatsCard({required this.stats});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final fadedColor =
        theme.colorScheme.onSurface.withValues(alpha: 0.65);
    return AppCard(
      padding: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Header row — mirrors the report table columns
            Row(
              children: [
                Expanded(
                  flex: 3,
                  child: Text('Kategorie',
                      style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: fadedColor,),),
                ),
                SizedBox(
                  width: 44,
                  child: Text('Počet',
                      textAlign: TextAlign.right,
                      style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: fadedColor,),),
                ),
                SizedBox(
                  width: 60,
                  child: Text('Průměr',
                      textAlign: TextAlign.right,
                      style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: fadedColor,),),
                ),
                SizedBox(
                  width: 74,
                  child: Text('Min / Max',
                      textAlign: TextAlign.right,
                      style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: fadedColor,),),
                ),
              ],
            ),
            const Divider(height: 12),
            ...stats.categories.map((c) => _rowFor(context, c)),
            const Divider(height: 16),
            // Footer — totals for the window
            Row(
              children: [
                Expanded(
                  child: Text(
                    '${stats.totalMealsWithDose}× jídlo '
                    's dávkou za ${stats.periodDays} dní',
                    style: TextStyle(fontSize: 11, color: fadedColor),
                  ),
                ),
                Text(
                  'Celkem ${mmolUi(context, stats.totalInsulinU)} U',
                  style: const TextStyle(
                      fontSize: 12, fontWeight: FontWeight.w700,),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _rowFor(BuildContext context, MealDoseCategoryStat c) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          Expanded(
            flex: 3,
            child: Text(
              c.category,
              style: const TextStyle(
                  fontSize: 13, fontWeight: FontWeight.w500,),
              overflow: TextOverflow.ellipsis,
            ),
          ),
          SizedBox(
            width: 44,
            child: Text('${c.mealCount}×',
                textAlign: TextAlign.right,
                style: TextStyle(
                    fontSize: 13,
                    color: theme.colorScheme.onSurface
                        .withValues(alpha: 0.75),),),
          ),
          SizedBox(
            width: 60,
            child: Text('${mmolUi(context, c.avgDose)} U',
                textAlign: TextAlign.right,
                style: const TextStyle(
                    fontSize: 14, fontWeight: FontWeight.w700,),),
          ),
          SizedBox(
            width: 74,
            child: Text(
              '${mmolUi(context, c.minDose)} / '
              '${mmolUi(context, c.maxDose)}',
              textAlign: TextAlign.right,
              style: TextStyle(
                  fontSize: 11,
                  color: theme.colorScheme.onSurface
                      .withValues(alpha: 0.6),),
            ),
          ),
        ],
      ),
    );
  }
}
