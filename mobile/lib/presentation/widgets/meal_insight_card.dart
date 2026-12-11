import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/services/syai/syai_do_db.dart'; // ZK-6
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/core/utils/vyskyty_jidla.dart'; // U2-3
import 'package:mobile/core/utils/mmol_text.dart'; // Z5 desetinná čárka
import 'package:mobile/core/utils/historie_nenabidnuti.dart'; // U2-1 C
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/rozpis_vypoctu_store.dart'; // U6-7
// `SecondDoseExplainer` / `DelayedAbsorptionInfo` chodí přes re-export
// v `bolus_calculator_api_client.dart` (viz jeho `export ... show`).
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/oura_api_client.dart' show kSickDayTextZaloha;
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/pen_unknown_iob_warning.dart'; // 🩺 Balík P
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart'; // O-6
import 'package:mobile/presentation/widgets/zdroj_glykemie_davky_radek.dart'; // zdroj CGM
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart'; // U12 / B4
import 'package:mobile/presentation/widgets/iob_parametry_nenactene_note.dart'; // B7
import 'package:mobile/presentation/widgets/posledni_bolus_radek.dart'; // RUN6-IOB-BOLUS
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/isf_nesouhlas_dialog.dart';
import 'package:mobile/presentation/widgets/meal_occurrence_view.dart';
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart'; // B9
import 'package:shared_preferences/shared_preferences.dart';

/// ⭐ C05 / Q5 A (V2a-Z): text u návrhu přesně 0 U, když server příznak
/// `no_more_insulin_needed` pošle bez `reason`. Česká výchozí podoba
/// (= ARB cs `mealBolusZeroDoseFallback`); karta bere text z ARB.
const String kBolusZeroDoseFallback = '0 U — další inzulin není potřeba.';

/// ⭐ B1 (medicínský audit M-013, 2. 10. 2026): řádek korekce v rozpisu
/// návrhu dávky — „Korekce (8.0 → korekční cíl 5.8)". Stejné slovo jako
/// posuvník „Korekční cíl" v profilu (server `target_cgm` z
/// `_vyber_korekce`). Jen text, čísla beze změny. `null` cíl ⇒ „?".
/// Text z ARB `mealKorekceRadek`; bez [l10n] česky.
/// 🔢 Z5 (28. 10. 2026): [jazyk] jen pro desetinnou čárku (`mmolText`);
/// výchozí 'en' = tečka jako dřív.
String korekceRadekText(
  double currentCgm,
  double? korekcniCil, {
  String jazyk = 'en',
  AppLocalizations? l10n,
}) =>
    (l10n ?? lookupAppLocalizations(const Locale('cs'))).mealKorekceRadek(
      mmolText(currentCgm, jazyk),
      korekcniCil == null ? '?' : mmolText(korekcniCil, jazyk),
    );

/// 🔢 Z5 (28. 10. 2026): jazyk aplikace pro desetinnou čárku na kartě
/// (bez lokalizace ⇒ 'en' = tečka, jako `mmolUi`). ⛔ Jen zobrazení.
String _jazyk(BuildContext context) =>
    Localizations.maybeLocaleOf(context)?.languageCode ?? 'en';

/// ⭐ NUT01 / D005 (V2b-M2): text výrazného upozornění u potraviny z USDA.
/// Stejné znění posílá server v `carbs_note`. Číslo sacharidů se ⛔ nemění,
/// vláknina se ⛔ neodečítá, nic se nepotvrzuje. Česká výchozí podoba
/// (= ARB cs `mealUsdaFiberText`); karta bere text z ARB.
const String kUsdaVlakninaText =
    'Sacharidy včetně vlákniny (USDA) — ověřte na etiketě.';

/// ⭐ NUT01 / D005 (V2b-M2): „tahle jídla mají sacharidy včetně vlákniny".
///
/// Server v `/bolus-calculator/suggest` o vybrané potravině nic neví, takže
/// příznak musí nést telefon sám. `NutritionCard` při zápisu jídla z USDA
/// označí `local_uuid` záznamu jídla a karta návrhu ho podle
/// [MealInsightCard.mealEventLocalUuid] najde. Jen paměť procesu (karta
/// návrhu se otvírá hned po zápisu); drží posledních [_max] jídel.
class UsdaVlakninaRegistr {
  UsdaVlakninaRegistr._();

  static const int _max = 50;
  static final Set<String> _jidla = <String>{};

  /// Označí záznam jídla (`meal_events.local_uuid`) jako „sacharidy z USDA".
  static void oznacit(String mealEventLocalUuid) {
    _jidla.remove(mealEventLocalUuid);
    _jidla.add(mealEventLocalUuid);
    while (_jidla.length > _max) {
      _jidla.remove(_jidla.first);
    }
  }

  /// `true` = sacharidy tohohle jídla jsou z USDA (včetně vlákniny).
  static bool jeOznaceno(String? mealEventLocalUuid) =>
      mealEventLocalUuid != null && _jidla.contains(mealEventLocalUuid);

  @visibleForTesting
  static void vymazat() => _jidla.clear();
}

/// ⭐ F1-5: texty z ARB; bez delegátů (testy) češtinou jako `_historieDuvodBox`.
AppLocalizations _l10n(BuildContext context) =>
    AppLocalizations.of(context) ?? lookupAppLocalizations(const Locale('cs'));

/// M263c: "Smart Meal Card" bottom sheet — shows bolus suggestion or "no data" fallback.
///
/// Usage:
///   MealInsightCard.show(context, mealId: 23, mealName: 'Pizza', portions: 1.0,
///       onConfirm: (dose) { ... }, onCancel: () { ... });
class MealInsightCard extends StatelessWidget {
  final int mealId;

  /// ⭐ U2-3 (7. 10. 2026): LOKÁLNÍ PK jídla z katalogu — ⭐ jen pro historii
  /// výskytů ([jeVyskytemJidla]). [mealId] je SERVEROVÉ id pro `/suggest`
  /// a s `meal_events.meal_id` (lokální PK) se ⛔ nesmí porovnávat.
  /// `null` = jídlo bez lokální položky ⇒ ⭐ F1-3 historie jen podle názvu
  /// (se štítkem); bez shody názvem se skryje s vysvětlením.
  final int? localMealId;
  final String mealName;
  final double portions;
  // Sprint 8 P5: explicit unit so food-DB items show "100.0 g", not "100.0 porce".
  final String portionUnit;
  final void Function(double dose) onConfirm;
  final VoidCallback onCancel;

  /// 2026-09-02: čas jídla (kotva pizza připomínky) + `local_uuid` záznamu
  /// jídla (vazba kvůli přeplánování / zrušení). Obojí volitelné — bez nich
  /// se připomínka chová jako dřív (od „teď", bez vazby).
  final DateTime? mealTime;
  final String? mealEventLocalUuid;

  /// ⭐ NUT01 / D005 (V2b-M2): sacharidy jídla jsou z USDA (včetně vlákniny)
  /// ⇒ karta ukáže výrazné žluté upozornění. Stačí buď tenhle příznak, nebo
  /// označení v [UsdaVlakninaRegistr]. Na výpočet dávky ⛔ nemá vliv.
  final bool sacharidyVcetneVlakniny;

  /// 🍽️ U8-1 / R3 (majitel 16. 10. 2026): sacharidy jsou ODHAD AI, který
  /// člověk na obrazovce kontroly potvrdil ⇒ v hlavičce karty řádek
  /// „🍽️ Sacharidy: odhad AI, potvrzeno vámi". Jen u přímé cesty
  /// „+ → Jídlo s AI" (U5: u jídel z katalogu se původ AI na kartě dál
  /// neukazuje). ⛔ Na výpočet dávky nemá vliv — číslo jde do `/suggest`
  /// stejně jako z katalogu.
  final bool sacharidyOdhadAi;

  const MealInsightCard({
    super.key,
    required this.mealId,
    this.localMealId,
    required this.mealName,
    required this.portions,
    this.portionUnit = 'porce',
    required this.onConfirm,
    required this.onCancel,
    this.mealTime,
    this.mealEventLocalUuid,
    this.sacharidyVcetneVlakniny = false,
    this.sacharidyOdhadAi = false,
  });

  /// NUT01: upozornění „včetně vlákniny" se na kartě ukáže.
  bool get _usdaVlaknina =>
      sacharidyVcetneVlakniny ||
      UsdaVlakninaRegistr.jeOznaceno(mealEventLocalUuid);

  /// Show the insight card as a modal bottom sheet.
  static Future<void> show(
    BuildContext context, {
    required int mealId,
    int? localMealId, // U2-3: jen pro historii výskytů
    required String mealName,
    required double portions,
    String portionUnit = 'porce', // Sprint 8 P5
    double? carbsGrams, // M280: optional
    required void Function(double dose) onConfirm,
    required VoidCallback onCancel,
    DateTime? mealTime,
    String? mealEventLocalUuid,
    bool sacharidyVcetneVlakniny = false, // NUT01 / D005
    bool sacharidyOdhadAi = false, // U8-1 / R3
  }) {
    return otevritList<void>(
      context,
      (_) => BlocProvider(
        create: (_) {
          final dao = GetIt.instance<GlucoseReadingDao>();
          final cubit = BolusCalculatorCubit(
            api: GetIt.instance<BolusCalculatorApiClient>(),
            glucoseDao: dao,
            insulinDao: GetIt.instance<InsulinDoseDao>(),
          );
          // 🔌 ZK-6 (schváleno majitelem 27. 10. 2026): nejdřív fronta Syai
          // → DB (nejvýš 3 s), pak vstupy ⇒ nejnovější hodnota, kterou
          // telefon má. ⛔ Výpočet ani vstupy jídla beze změny.
          unawaited(
            SyaiDoDb.predVstupemDavky(dao: dao).then((_) async {
              if (!cubit.isClosed) {
                await cubit.loadSuggestion(
                  mealId: mealId,
                  portions: portions,
                  carbsGrams: carbsGrams,
                  mealEventLocalUuid: mealEventLocalUuid, // B9 / B13
                );
              }
            }),
          );
          return cubit;
        },
        child: MealInsightCard(
          mealId: mealId,
          localMealId: localMealId,
          mealName: mealName,
          portions: portions,
          portionUnit: portionUnit,
          onConfirm: onConfirm,
          onCancel: onCancel,
          mealTime: mealTime,
          mealEventLocalUuid: mealEventLocalUuid,
          sacharidyVcetneVlakniny: sacharidyVcetneVlakniny,
          sacharidyOdhadAi: sacharidyOdhadAi,
        ),
      ),
    );
  }

  /// ⭐ V2a-4 / M27 (V2b-M2): spodní list karty návrhu (jediné místo s jeho
  /// nastavením — používá ho [show]).
  ///
  /// Tažení dolů zavírá list přes `Navigator.pop` a `PopScope(canPop:
  /// !potvrzuji)` ho NEZASTAVÍ — karta by šla stáhnout uprostřed potvrzování
  /// dávky. `enableDrag` se za běhu měnit nedá, proto je vypnuté vždy. Kartu
  /// dál zavře Zrušit, systémové zpět nebo klepnutí mimo (ty `PopScope`
  /// respektují).
  @visibleForTesting
  static Future<T?> otevritList<T>(
    BuildContext context,
    WidgetBuilder builder,
  ) {
    return showModalBottomSheet<T>(
      context: context,
      isScrollControlled: true,
      isDismissible: true,
      enableDrag: false,
      // ⭐ RUN5-NAL N8 (31. 10. 2026, jen vzhled): list v KOŘENOVÉM
      // navigátoru (nad spodní lištou i plovoucím „+" — „Zapsat dávku ručně"
      // už neleží pod „+") a pod stavovým řádkem (hlavička karty nejde pod
      // hodiny). Karta si cubit zakládá sama (`show`), zavírá se svým
      // kontextem ⇒ kořenový navigátor jí nic nebere. ⛔ Výpočet beze změny.
      useRootNavigator: true,
      useSafeArea: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: builder,
    );
  }

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<BolusCalculatorCubit, BolusCalcState>(
      builder: (context, state) {
        // M27 (audit 2026-09-25): během potvrzování návrhu kartu NEJDE zavřít
        // (zpět / klepnutí mimo). Jinak by se potvrzení dokončilo až po
        // zavření a `onConfirm` by uložil jídlo, které je zrovna rozepsané.
        final potvrzuji = state is BolusCalcReady && state.potvrzuji;
        // BUG-scroll (2026-07-15): obsah karty (doporučení dávky) byl obyčejný
        // Column bez scrollview → u dlouhého obsahu tlačítka přetekla pod lištu
        // a nešla zmáčknout. Obalíme do SingleChildScrollView + cap výšky sheetu
        // + SafeArea, aby šlo odscrollovat a tlačítka byla vždy dosažitelná.
        return PopScope(
          canPop: !potvrzuji,
          child: SafeArea(
            top: false,
            child: ConstrainedBox(
              constraints: BoxConstraints(
                maxHeight: MediaQuery.of(context).size.height * 0.92,
              ),
              child: SingleChildScrollView(
                child: Padding(
                  padding: EdgeInsets.only(
                    left: 20,
                    right: 20,
                    top: 16,
                    bottom: MediaQuery.of(context).viewInsets.bottom + 16,
                  ),
                  child: switch (state) {
                    BolusCalcInitial() ||
                    BolusCalcLoading() =>
                      _buildLoading(context),
                    // ⭐ NEW11 (V2c-M): dialog „ruční × vypočtený ISF"
                    // jednou, nad hotovým návrhem (i nad výzvou k jídlu).
                    BolusCalcReady() => IsfNesouhlasHlidac(
                        nesouhlas: state.potvrzuji
                            ? null
                            : state.suggestion.isfEvidence?.nesouhlas,
                        poUprave: context.read<BolusCalculatorCubit>().prepocitat,
                        child: _buildReady(context, state),
                      ),
                    BolusCalcEatCarbs() => IsfNesouhlasHlidac(
                        nesouhlas: state.suggestion.isfEvidence?.nesouhlas,
                        poUprave: context.read<BolusCalculatorCubit>().prepocitat,
                        child: _buildEatCarbs(context, state),
                      ),
                    BolusCalcNoData() => _buildNoData(context, state),
                    BolusCalcStaleCgm() => _buildStaleCgm(context, state),
                    BolusCalcIobUnsynced() => _buildIobUnsynced(context, state),
                    BolusCalcGlukometrKonflikt() =>
                      _buildGlukometrKonflikt(context, state),
                    BolusCalcError() => _buildError(context, state),
                  },
                ),
              ),
            ),
          ),
        );
      },
    );
  }

  /// M27 (audit 2026-09-25): potvrzení návrhu + zápis `pending_bolus_*`
  /// s TOKENEM karty.
  ///
  /// [kartaPlati] = karta je pořád otevřená (context žije a route je aktivní).
  /// Když se karta mezitím zavřela (nebo cubit zavřel BlocProvider), vrací
  /// `null` a ⛔ nic nezapíše — dávka se nesmí přilepit k jinému jídlu.
  @visibleForTesting
  static Future<BolusSuggestionResponse?> potvrditNavrh(
    BolusCalculatorCubit cubit, {
    required bool Function() kartaPlati,
    Future<SharedPreferences> Function() nactiPrefs =
        SharedPreferences.getInstance,
  }) async {
    final accepted = await cubit.confirmDose();
    if (accepted == null) return null;
    if (cubit.isClosed || !kartaPlati()) return null;
    // M264b: Store pending suggestion for override tracking
    if (accepted.suggestionId != null) {
      // 🟡 V2a-OPRAVY (revize V2a, nález 12): server návrh UŽ potvrdil ⇒
      // selhání lokálního zápisu `pending_*` (jen párování ruční dávky
      // s návrhem) nesmí nechat kartu zamčenou (`potvrzuji`) bez výsledku.
      // Zaloguje se a pokračuje se jako po úspěchu.
      try {
        final prefs = await nactiPrefs();
        if (cubit.isClosed || !kartaPlati()) return null;
        await prefs.setInt(
          'pending_bolus_suggestion_id',
          accepted.suggestionId!,
        );
        await prefs.setInt(
          'pending_bolus_suggestion_ts',
          DateTime.now().millisecondsSinceEpoch,
        );
      } catch (e) {
        debugPrint('[MealInsightCard] pending návrh se neuložil: $e');
      }
    }
    if (cubit.isClosed || !kartaPlati()) return null;
    return accepted;
  }

  /// ⭐ C02 / K5-3 (V2b-M2): která záložka je aktivní (`'midi'` = „Z historie",
  /// `'icr'` = „Z gramů", `null` = žádná).
  ///
  /// Pořadí: jediná dostupná záložka → záložka, kterou ťukl uživatel
  /// ([zvoleno]) → `primary_source` ze serveru (předvýběr K5-3) → starý
  /// odhad podle čísla dávky (server bez `primary_source`). Dřív rozhodovalo
  /// jen číslo: při shodě dávek obou záložek vyhrála historie, i když server
  /// předvybral „Z gramů".
  @visibleForTesting
  static String? aktivniZalozka({
    required bool maHistorii,
    required bool maGramy,
    required String? primarySource,
    required String? zvoleno,
    required double editedDose,
    required double? midiDose,
    required double? icrDose,
  }) {
    if (!maHistorii && !maGramy) return null;
    if (!maHistorii) return 'icr';
    if (!maGramy) return 'midi';
    if (zvoleno == 'midi' || zvoleno == 'icr') return zvoleno;
    if (primarySource == 'midi' || primarySource == 'icr') {
      return primarySource;
    }
    if (icrDose != null &&
        (midiDose == null ||
            (editedDose - icrDose).abs() < (editedDose - midiDose).abs())) {
      return 'icr';
    }
    return 'midi';
  }

  /// ⭐ B6: řádek „Na pero" pro aktivní záložku ([zalozka] `'midi'` /
  /// `'icr'`) a zobrazenou dávku. `null` = neukázat (starý server, ruční
  /// úprava dávky, přesná nula, „0 U na stropu").
  @visibleForTesting
  static NaPero? radekNaPero(
    BolusSuggestionResponse s,
    String? zalozka,
    double zobrazenaDavka,
  ) {
    final pole = s.naPero;
    if (pole == null) return null;
    if (s.iobStrop?.naStrope ?? false) return null;
    final maObe = s.midiSuggestion != null && s.icrSuggestion != null;
    final radek = maObe
        ? pole.proZalozku(zalozka)
        : (pole.navrh ?? pole.proZalozku(zalozka));
    if (radek == null || !radek.patriK(zobrazenaDavka)) return null;
    return radek;
  }

  Widget _naPeroRadek(BuildContext context, NaPero r) {
    final theme = Theme.of(context);
    return Padding(
      key: const Key('bolus_na_pero'),
      padding: const EdgeInsets.only(top: 4),
      child: Column(
        children: [
          Text(
            '🖊️ ${r.text}',
            textAlign: TextAlign.center,
            style: theme.textTheme.titleSmall?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          if (r.poznamka != null)
            Text(
              r.poznamka!,
              key: const Key('bolus_na_pero_poznamka'),
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall,
            ),
        ],
      ),
    );
  }

  /// Karta je pořád ta otevřená (pro token M27).
  static bool _kartaPlati(BuildContext context) {
    if (!context.mounted) return false;
    return ModalRoute.of(context)?.isActive ?? true;
  }

  /// Čas měření „hh:mm" (M25 / Q8 C popisek).
  static String _hhmm(DateTime t) {
    final l = t.toLocal();
    return '${l.hour.toString().padLeft(2, '0')}:'
        '${l.minute.toString().padLeft(2, '0')}';
  }

  /// M25 / Q8 C: výrazný popisek „počítáno z glukometru (hh:mm) — trend
  /// chybí". ⭐ Majitel: *„je důležité vědět i jestli klesám/stoupám — to
  /// řekne jedině víc měření"*.
  Widget _glukometrBox(BuildContext context, double hodnota, DateTime cas) {
    return Container(
      key: const Key('bolus_z_glukometru'),
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      margin: const EdgeInsets.only(bottom: 8),
      decoration: BoxDecoration(
        color: SemanticColors.davkaGlukometr.withValues(alpha: 0.22),
        border: Border.all(color: SemanticColors.davkaGlukometr.shade700),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        _l10n(context).mealGlucometerBox(
          _hhmm(cas),
          mmolUi(context, hodnota),
        ),
        style: TextStyle(
          fontSize: 12,
          color: Theme.of(context).colorScheme.onSurface,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }

  Widget _buildLoading(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        _header(context),
        const SizedBox(height: 24),
        const CircularProgressIndicator(),
        const SizedBox(height: 16),
        const Text('Na\u010D\u00EDt\u00E1m doporu\u010Den\u00ED...'),
        const SizedBox(height: 24),
      ],
    );
  }

  Widget _buildReady(BuildContext context, BolusCalcReady state) {
    final s = state.suggestion;
    final b = s.breakdown;
    final h = s.history;
    final cubit = context.read<BolusCalculatorCubit>();
    final theme = Theme.of(context);
    // R8-C1 (6. 11. 2026): tón štítku z tématu (světlý i tmavý režim), text = gb.text na nádechu tónu.
    final gb = context.gb;
    final confColor = s.confidence == 'high'
        ? gb.good
        : s.confidence == 'medium'
            ? gb.warn
            : gb.text3;
    // Sprint 7 FIX-5: Clearer Czech labels for confidence levels
    final confLabel = s.confidence == 'high'
        ? 'Spolehliv\u00E9'
        : s.confidence == 'medium'
            ? '\u26A0 Orienta\u010Dn\u00ED \u2014 ov\u011B\u0159te'
            : 'Omezen\u00E9';

    // Sprint 15 FIX-3: no MIDI + no ICR data → disclaimer instead of
    // a blank/confusing card. Reached when backend returned suggested_dose=null
    // (insufficient MIDI history AND no carbs_grams for the ICR branch).
    final hasMidiSource = s.midiSuggestion != null;
    final hasIcrSource = s.icrSuggestion != null;
    if (s.suggestedDose == null && !hasMidiSource && !hasIcrSource) {
      return _buildNoDataDisclaimer(context, state, s.midiCount);
    }

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        // History
        if (h != null) ...[
          // ⭐ O52 → b (V2c-M): úspěšnost jen z vyhodnocených; null ⇒
          // „nevyhodnoceno" (⛔ ne 0 %). Viz [textHistorie].
          _infoRow('\uD83D\uDCCA', textHistorie(h, l10n: _l10n(context))),
          if (h.avgPeak != null)
            _infoRow(
              '',
              'Pr\u016Fm\u011Brn\u00FD peak: ${mmolUi(context, h.avgPeak!)} mmol/L'
              '${h.avgPeakTimeMin != null ? ' za ${h.avgPeakTimeMin} min' : ''}',
            ),
          const SizedBox(height: 8),
        ],
        // ⭐ U2-1 C (7. 10. 2026): PROČ se „Z historie" nenabízí (DK11) —
        // počty protokolů jídla podle stavu ze serveru; starší server ⇒
        // „důvod nevíme". ⛔ Jen text, dávku ani záložky nemění.
        ..._historieDuvodBox(
          context,
          zapocteno:
              (s.midiSuggestion?['count'] as num?)?.toInt() ?? s.midiCount,
          poslano: s.historieNabidkaPoslana,
          h: s.historieNabidka,
        ),
        // H5 (2026-06): proklik na carousel historick\u00FDch v\u00FDskyt\u016F tohoto j\u00EDdla
        // (CGM k\u0159ivka 1 h p\u0159ed \u2192 4 h po + sacharidy + d\u00E1vky), a\u0165 u\u017Eivatel
        // posoud\u00ED, jestli navr\u017Een\u00E1 d\u00E1vka v minulosti fungovala.
        // ⭐ F1-3 (majitel 7. 10. „b"): tlačítko vždy — carousel najde i
        // výskyty se stejným názvem (označené „podle názvu"); když nenajde
        // nic a jídlo nemá lokální položku, řekne proč (DK11, U2-3).
        _historyButton(context),
        const SizedBox(height: 8),
        // Current state
        if (state.zGlukometru) ...[
          // M25 / Q8 C: hodnota z glukometru, trend NEZNÁMÝ (ne „stabilní").
          _infoRow(
            '\u26A1',
            _l10n(context).mealInfoRowGlucometer(
              mmolUi(context, state.currentCgm),
              mmolUi(context, state.currentIob),
            ),
          ),
          const SizedBox(height: 8),
          _glukometrBox(context, state.currentCgm, state.cgmTimestamp),
        ] else
          _infoRow(
            '\u26A1',
            'CGM: ${mmolUi(context, state.currentCgm)} mmol/L  '
            'IOB: ${mmolUi(context, state.currentIob)} U  '
            'Trend: ${_trendIcon(state.currentTrend)}',
          ),
        // 🩸 27. 10. 2026: ze kterého zdroje je glykémie výše (Libre / Dexcom /
        // Syai / glukometr / … z registru; nedohledáno ⇒ „nevíme", DK11).
        // ⛔ Jen text — do výpočtu nic nevstupuje.
        ZdrojGlykemieKartyDavky(
          casMereni: state.cgmTimestamp,
          zGlukometru: state.zGlukometru,
        ),
        // 💡 RUN6-IOB-BOLUS: „poslední bolus před X h Y min" u IOB (jako
        // ciferník). ⛔ Jen text — do výpočtu nic nevstupuje.
        const Padding(
          padding: EdgeInsets.only(top: 2),
          child: PosledniBolusRadek(),
        ),
        // 🩺 Balík P: dávka neznámé velikosti z pera ⇒ „IOB může být vyšší"
        // (jen varování, výpočet beze změny).
        const PenUnknownIobWarning(),
        // 📤 O-6: dávky v karanténě (jiný server) mladší 6 h ⇒ IOB je nemusí
        // obsahovat. ⛔ Jen text — IOB ani výpočet se nemění.
        const KarantenaDavkyIobVarovani(),
        // ⭐ B7: parametry aktivního inzulinu nenačtené ze serveru ⇒ říct to.
        const IobParametryNenacteneNote(),
        const SizedBox(height: 12),
        // ⭐ B9 (medicínský audit 2026-10): upozornění při korekci — jen když
        // návrh obsahuje korekci > 0 (po škálování G9, `breakdown.correction`)
        // a server nějaké podmínky N1–N3 našel. Vypínač v Nastavení (B11).
        // ⛔ Jen text — dávku ani výpočet nemění.
        if ((b?.correction ?? 0) > 0)
          UpozorneniKorekceBox(upozorneni: s.upozorneniKorekce),
        // INCIDENT-TICHA-UPRAVA (2026-07-31): KAŽDÝ zásah, který dávku změnil
        // (strop i klinická úprava jako G4 „glykémie pod 4,5 → −20 %"), musí
        // být vidět DŘÍV, než uživatel přečte výsledné číslo — proto box stojí
        // NAD velkou dávkou, ne pod ní. Do téhle verze karta `dose_limited`
        // ani `warnings` nezobrazovala vůbec.
        // ⭐ B2.1: u samotného stropu aktivního inzulinu (G2) se „z X U"
        // (číslo bez stropu) ukáže až po klepnutí „Ukázat spočtenou dávku".
        if (s.doseLimited?.changed == true)
          _doseChangedBox(
            context, s.doseLimited!,
            // ⭐ R8: i při řetězu G1 + G2 (`stropAktivnihoInzulinuVRetezu`).
            skrytPuvodni: s.doseLimited!.stropAktivnihoInzulinuVRetezu &&
                !state.stropOdkryt,
            jazyk: _jazyk(context),
          ),
        // Sprint 15 FIX-2/FIX-5: big dose number + tab switcher + new
        // 3-section breakdown. V2b-M2 (C02 / K5-3): místo StatefulBuilderu
        // `_VolbaZalozky`, který si pamatuje ťuknutou záložku.
        _VolbaZalozky(
          key: const ValueKey('bolus_volba_zalozky'),
          builder: (ctx, zvoleno, zvol) {
            // When both sources exist the user can switch.
            final List<_DoseSource> available = [
              if (hasMidiSource) _DoseSource.midi,
              if (hasIcrSource) _DoseSource.icr,
            ];
            // ⭐ C02 / K5-3: předvybraná záložka = `primary_source` ze
            // serveru; ťuknutí uživatele má přednost. Viz [aktivniZalozka].
            final aktivni = aktivniZalozka(
              maHistorii: hasMidiSource,
              maGramy: hasIcrSource,
              primarySource: s.primarySource,
              zvoleno: zvoleno == null
                  ? null
                  : (zvoleno == _DoseSource.icr ? 'icr' : 'midi'),
              editedDose: state.editedDose,
              midiDose: (s.midiSuggestion?['dose'] as num?)?.toDouble(),
              icrDose: (s.icrSuggestion?['dose'] as num?)?.toDouble(),
            );
            final _DoseSource active =
                aktivni == 'icr' ? _DoseSource.icr : _DoseSource.midi;
            // ⭐ K5-3: historie pod 3 podáními je „informativní" — záložka
            // zůstává vidět a jde zvolit, jen není předvybraná.
            final historieInformativni =
                hasMidiSource && s.midiSuggestion?['informativni'] == true;
            final pocetPodani =
                (s.midiSuggestion?['count'] as num?)?.toInt() ?? s.midiCount;

            // 🧮 U6-7: rozpis výpočtu sbalitelný (výchozí podle Nastavení).
            // ⛔ Velké číslo, „Na pero", varování a strop jsou VŽDY vidět.
            return _RozpisPrepinac(
              key: const ValueKey('bolus_rozpis_stav'),
              builder: (_, rozbaleno, prepnout) => Container(
              padding: const EdgeInsets.all(16),
              // ⭐ U14 / E7 C (UX1): tmavá plocha (`primaryContainer`, viz
              // AppTheme) + RÁMEČEK v akcentu (návrh G) — značka zůstává
              // vidět, číslo dávky je čitelné (12 : 1 místo 2,1 : 1).
              decoration: BoxDecoration(
                color: theme.colorScheme.primaryContainer,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: theme.colorScheme.primary, width: 2),
              ),
              child: Column(
                children: [
                  // Tab switcher — only when both sources are available
                  if (available.length == 2) ...[
                    Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        _sourceTab(
                          context,
                          '\uD83D\uDCCA Z historie',
                          active == _DoseSource.midi,
                          SemanticColors.davkaZalozkaHistorie,
                          () {
                            // M27: během potvrzování se dávka nemění.
                            if (state.potvrzuji) return;
                            final d = (s.midiSuggestion?['dose'] as num?)
                                    ?.toDouble() ??
                                state.editedDose;
                            zvol(_DoseSource.midi);
                            cubit.updateDose(d);
                          },
                          key: const Key('bolus_zalozka_historie'),
                        ),
                        const SizedBox(width: 8),
                        _sourceTab(
                          context,
                          '\uD83D\uDCD0 Z gram\u016F',
                          active == _DoseSource.icr,
                          SemanticColors.davkaZalozkaGramy,
                          () {
                            if (state.potvrzuji) return;
                            final d = (s.icrSuggestion?['dose'] as num?)
                                    ?.toDouble() ??
                                state.editedDose;
                            zvol(_DoseSource.icr);
                            cubit.updateDose(d);
                          },
                          key: const Key('bolus_zalozka_gramy'),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                  ],
                  // ⭐ C02 / K5-3: popisek informativní historie.
                  if (historieInformativni) ...[
                    Text(
                      _l10n(context).mealHistoryInformative('$pocetPodani'),
                      key: const Key('bolus_historie_informativni'),
                      textAlign: TextAlign.center,
                      style: theme.textTheme.bodySmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 8),
                  ],
                  // ⭐ O49 → b (V2c-M): pod 3 podáními vyšla historie záporně.
                  // Jen informace u záložky „Z historie" — ⛔ žádná výzva
                  // k jídlu (o té rozhoduje server).
                  if (hasMidiSource && s.zapornaPotrebaHistorieU != null) ...[
                    Text(
                      textZaporneHistorie(
                        s.zapornaPotrebaHistorieU!,
                        jazyk: _jazyk(context),
                        l10n: _l10n(context),
                      ),
                      key: const Key('bolus_historie_zaporna'),
                      textAlign: TextAlign.center,
                      style: theme.textTheme.bodySmall,
                    ),
                    const SizedBox(height: 8),
                  ],
                  Text(
                    '\uD83D\uDC89 Doporu\u010Den\u00E1 d\u00E1vka',
                    style: theme.textTheme.titleSmall,
                  ),
                  const SizedBox(height: 4),
                  Text(
                    '${mmolUi(context, state.editedDose)} U',
                    style: theme.textTheme.headlineMedium?.copyWith(
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  // ⭐ C05 / Q5 A (V2a-A2 → V2a-Z): přesná nula ze serveru je
                  // pozitivní tvrzení „další inzulin není potřeba", ne jen
                  // holé „0,0 U". Jen text — dávku ani výpočet nemění.
                  // ⭐ O30 A (V2c-M): „0 U na stropu" ⛔ není „další inzulin
                  // není potřeba" (server příznak neposílá; pojistka i tady).
                  if (s.noMoreInsulinNeeded &&
                      state.editedDose.abs() < 0.05 &&
                      !(s.iobStrop?.naStrope ?? false))
                    Padding(
                      key: const Key('bolus_zero_dose_reason'),
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(
                        (s.zeroDoseReason?.trim().isNotEmpty ?? false)
                            ? s.zeroDoseReason!.trim()
                            : _l10n(context).mealBolusZeroDoseFallback,
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  // ⭐ OPR-1 bod 7 (NOC-B2-02): vedlejší záložka nad 40 %
                  // denní dávky ⇒ stejný oranžový box jako u hlavního
                  // návrhu (nic potichu). ⛔ Dávku nemění.
                  if (upozorneniTdd40Zalozky(
                        s,
                        active == _DoseSource.icr ? 'icr' : 'midi',
                      ) !=
                      null)
                    Padding(
                      key: const Key('bolus_zalozka_tdd40'),
                      padding: const EdgeInsets.only(top: 8),
                      child: _doseChangedBox(
                        context, DoseLimitedInfo(
                          warned: true,
                          severity: 'warning',
                          message: upozorneniTdd40Zalozky(
                            s,
                            active == _DoseSource.icr ? 'icr' : 'midi',
                          ),
                        ),
                      ),
                    ),
                  // ⭐ B6 (medicínský audit 2026-10, M-014): „Na pero" —
                  // hotový řádek ze serveru (zaokrouhlení ZOBRAZENÍ na krok
                  // pera). ⛔ Předvyplněná dávka zůstává přesná (A13), ⛔ telefon
                  // nic nepočítá (0.8). Jen když zobrazená dávka je ta, ke
                  // které server řádek spočítal.
                  if (radekNaPero(
                        s,
                        active == _DoseSource.icr ? 'icr' : 'midi',
                        state.editedDose,
                      ) !=
                      null)
                    _naPeroRadek(
                      context,
                      radekNaPero(
                        s,
                        active == _DoseSource.icr ? 'icr' : 'midi',
                        state.editedDose,
                      )!,
                    ),
                  // ⭐ O30 A (V2c-M): strop aktivního inzulinu — „0 U na
                  // stropu" + VÝRAZNÉ varování přímo u čísla. Předvyplněná
                  // je dávka se stropem; kolik si uživatel píchne, rozhoduje
                  // on (dávku zadává z pera jako dřív).
                  if (s.iobStrop != null) ...[
                    if (s.iobStrop!.naStrope &&
                        _patriKZalozce(s, active) &&
                        state.editedDose.abs() < 0.05)
                      Padding(
                        key: const Key('bolus_iob_na_strope'),
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          // 🔢 RUN5-NAL-4 (3. 11. 2026): čárka i tady (korekce
                          // ji u téhož textu má). ⛔ Jen zobrazení.
                          desetinnaCarkaVTextuUi(
                            context,
                            s.iobStrop!.duvodNuly,
                          ),
                          textAlign: TextAlign.center,
                          style: theme.textTheme.bodyMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    _iobStropBox(
                      context,
                      s.iobStrop!,
                      patri: _patriKZalozce(s, active),
                      odkryto: state.stropOdkryt,
                      onPrepnout: state.potvrzuji
                          ? null
                          : cubit.prepnoutStropOdkryt,
                    ),
                  ],
                  // ⭐ NEW10 (V2c-M, K5-1 bod 7): VŽDY (i při korekci 0 U)
                  // „Počítáno s ISF 1,7 (večer, z 22 korekcí)".
                  // 🧮 U6-F1 (K-U6-1, majitel 13. 10. 2026, varianta A):
                  // rozpis U6-7 tenhle řádek NESBALUJE — vždy vidět.
                  if (s.isfEvidence?.popis != null)
                    Padding(
                      key: const Key('bolus_isf_evidence'),
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        textIsfNaKarte(s.isfEvidence!, l10n: _l10n(context)),
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  // ⭐ NEW12 (V2c-M): ISF se za týden změnil o > 25 % —
                  // jen informace (⛔ ne push, ⛔ nic se nepřepočítává).
                  if (s.isfEvidence?.zmenaTydne?.popis != null)
                    Padding(
                      key: const Key('bolus_isf_zmena_tydne'),
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(
                        'ℹ️ ${s.isfEvidence!.zmenaTydne!.popis!}',
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodySmall?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  // IOB cluster match tag (kept from Sprint 7)
                  if (hasMidiSource && active == _DoseSource.midi)
                    _iobClusterTag(context, s),
                  // 🧮 U6-7 (majitel 13. 10. 2026): tlačítko „Zobrazit /
                  // Skrýt výpočet" — VŽDY, když je co rozbalit (DK11: nic
                  // nezmizí potichu). Výchozí stav podle Nastavení.
                  // U6-F1: řádek ISF už v rozpisu není ⇒ jen když `b != null`.
                  if (b != null) _rozpisTlacitko(context, rozbaleno, prepnout),
                  // Sprint 15 FIX-2: new 3-section breakdown (Jídlo /
                  // Úpravy / Doporučená dávka + equation).
                  // 🧮 U6-7: sbalené ⇒ zůstávají jen bezpečnostní pojistky
                  // a „Aplikujte X min před jídlem".
                  if (b != null) ...[
                    if (rozbaleno) const SizedBox(height: 12),
                    _buildBreakdownSections(
                      context,
                      state,
                      s,
                      b,
                      active,
                      rozbaleno: rozbaleno,
                    ),
                  ],
                ],
              ),
            ),
            );
          },
        ),
        const SizedBox(height: 8),
        // 2026-08: INFORMATIVNÍ upozornění na nedávnou LÉČBU HYPOGLYKÉMIE.
        //
        // Riziko tu není „zapomněl jsi na cukr při dávce", ale opačné: za ~20
        // minut je vidět vysoká hodnota z REBOUNDU a člověk ji chce korigovat.
        // ⚕️ Do výpočtu dávky NEVSTUPUJE — `state.suggestion` o léčbě hypo
        // vůbec neví a záchranné sacharidy se nepřičítají do COB.
        // Viz docs/DESIGN-lecba-hypoglykemie-2026-08-05.md.
        if (state.recentRescueMinutesAgo != null)
          Container(
            padding: const EdgeInsets.all(10),
            margin: const EdgeInsets.only(bottom: 8),
            decoration: BoxDecoration(
              color: SemanticColors.davkaNedavnaLecbaHypa.withValues(alpha: 0.22),
              border: Border.all(color: SemanticColors.davkaNedavnaLecbaHypa.shade700),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('🩹', style: TextStyle(fontSize: 18)),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    AppLocalizations.of(context)!
                        .rescueRecentDisclaimer(state.recentRescueMinutesAgo!),
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.colorScheme.onSurface,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
          ),
        // FB-F4 (2026-07): INFORMATIVNÍ recovery banner. Zobrazí se jen když je
        // dnešní recovery (HRV/readiness) nízká a uživatel ho nezavřel.
        // ⚕️ NIKDY nemění doporučenou dávku — jen upozorní. Dismissable.
        // ⭐ B25.4 (3. 10. 2026, M-129): text BEZ rady se směrem dávky
        // (dřív „zvažte opatrnější korekci"), z l10n `recoveryLowBanner`.
        if (state.recoveryLow && !state.recoveryBannerDismissed)
          Container(
            padding: const EdgeInsets.fromLTRB(10, 10, 4, 10),
            margin: const EdgeInsets.only(bottom: 8),
            decoration: BoxDecoration(
              color: SemanticColors.davkaRegenerace.withValues(alpha: 0.30),
              border: Border.all(color: SemanticColors.davkaRegenerace.shade700),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('🔋', style: TextStyle(fontSize: 18)),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    AppLocalizations.of(context)!.recoveryLowBanner,
                    key: const Key('bolus_recovery_low'),
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.colorScheme.onSurface,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                // Zavřít (×) — jen skryje banner, na návrh dávky nemá vliv.
                GestureDetector(
                  onTap: cubit.dismissRecoveryBanner,
                  child: Padding(
                    padding: const EdgeInsets.all(4),
                    child: Icon(Icons.close,
                        size: 16, color: theme.colorScheme.onSurface,),
                  ),
                ),
              ],
            ),
          ),
        // M298c: Sick day warning from Oura
        // ⭐ B27.2 (M-098, 3. 10. 2026): nadpis + JEDINÝ text nemoci ze
        // serveru (stejný jako na dashboardu). ⛔ Žádná rada ke změně dávky
        // u výpočtu (dřív „opatrnější" rada — při nemoci potřeba inzulinu
        // často ROSTE). Do výpočtu dávky NEVSTUPUJE.
        if (state.sickDayDetected)
          Container(
            key: const Key('bolus_sick_day'),
            padding: const EdgeInsets.all(10),
            margin: const EdgeInsets.only(bottom: 8),
            decoration: BoxDecoration(
              // Sprint 6 FIX-3: stronger amber bg + explicit dark text for contrast
              color: SemanticColors.davkaNemoc.withValues(alpha: 0.30),
              border: Border.all(color: SemanticColors.davkaNemoc.shade700),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Row(
              children: [
                const Text('\u26A0\uFE0F', style: TextStyle(fontSize: 18)),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    '${state.sickDayNadpis ?? 'Tělo pod zátěží'}\n'
                    '${state.sickDayText ?? kSickDayTextZaloha}',
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.colorScheme.onSurface,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
          ),
        // Pizza effect
        if (s.delayedAbsorption?.detected == true)
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              // Sprint 6 FIX-3: stronger orange bg + dark text for contrast
              color: SemanticColors.davkaPizza.withValues(alpha: 0.25),
              border: Border.all(color: SemanticColors.davkaPizza.shade700),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Row(
              children: [
                const Text('\uD83C\uDF55', style: TextStyle(fontSize: 18)),
                const SizedBox(width: 8),
                Expanded(
                  // 2026-08-07: ZDROJ mus\u00ED b\u00FDt vid\u011Bt. \u201ENam\u011B\u0159ila appka" a
                  // \u201Ezadali jste vy" nejsou zam\u011Bniteln\u00E1 tvrzen\u00ED \u2014 bez toho
                  // by karta u ru\u010Dn\u011B zadan\u00E9ho j\u00EDdla tvrdila, \u017Ee to appka
                  // vy\u010Detla z dat. Jednotky se ukazuj\u00ED jen kdy\u017E EXISTUJ\u00CD
                  // (tj. jsou z m\u011B\u0159en\u00ED); u ru\u010Dn\u00EDho zad\u00E1n\u00ED se neh\u00E1daj\u00ED.
                  child: Text(
                    _pizzaLine(
                      s.delayedAbsorption!,
                      jazyk: _jazyk(context),
                    ),
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.colorScheme.onSurface,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
          ),
        const SizedBox(height: 8),
        // INCIDENT-TICHA-UPRAVA (2026-07-31): ostatní varování ze serveru
        // (stacking, vysoké IOB, nesedící sacharidy…) se do UI nikdy
        // nedostala — appka je parsovala a zahodila.
        _warningsSection(context, s),
        // Confidence badge
        // Sprint 7 FIX-2: white text on stronger colored bg, no same-color-on-same-color
        Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
              decoration: BoxDecoration(
                color: confColor.withValues(alpha: 0.16),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: confColor, width: 1.2),
              ),
              child: Text(
                confLabel,
                style: TextStyle(
                  fontSize: 12,
                  color: gb.text,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                '\u26A0\uFE0F Konzultujte s l\u00E9ka\u0159em',
                style: TextStyle(
                  fontSize: 11,
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.75),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 16),
        // Buttons
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                key: const Key('bolus_ready_zrusit'),
                // M27: během potvrzování Zrušit NEJDE (jinak by se dávka
                // mohla zapsat k jinému jídlu).
                onPressed: state.potvrzuji
                    ? null
                    : () {
                        Navigator.pop(context);
                        onCancel();
                      },
                child: const Text('Zru\u0161it'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                key: const Key('bolus_ready_prijmout'),
                onPressed: state.potvrzuji
                    ? null
                    : () => _prijmout(context, state, cubit),
                icon: const Icon(Icons.check_circle_outline),
                label: const Text('P\u0159ijmout doporu\u010Den\u00ED'),
              ),
            ),
          ],
        ),
        // ⭐ U12 / B4 (zkušebna U11, majitel 18. 10. „R3 - A"): bez NFC pera
        // „Přijmout" dávku nezapsalo nikam ⇒ jídlo v Deníku „Žádná přiřazená
        // dávka". Druhá cesta: přijmout + otevřít STÁVAJÍCÍ ruční zápis
        // s hodnotou z karty. ⛔ Nic se neuloží samo, ⛔ žádný nový výpočet.
        if (davkaKRucnimuZapisu(s, state.editedDose) != null) ...[
          const SizedBox(height: 4),
          TextButton.icon(
            key: const Key('bolus_ready_zapsat_rucne'),
            onPressed: state.potvrzuji
                ? null
                : () => _prijmout(
                      context,
                      state,
                      cubit,
                      rucneZapsat: davkaKRucnimuZapisu(s, state.editedDose),
                    ),
            icon: const Icon(Icons.edit_note),
            label: Text(_l10nCs(context).u12BolusZapsatRucne),
          ),
          Text(
            _l10nCs(context).u12BolusZapsatRucneHint,
            key: const Key('bolus_ready_zapsat_rucne_hint'),
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 10,
              color: Theme.of(context)
                  .colorScheme
                  .onSurface
                  .withValues(alpha: 0.75),
            ),
          ),
        ],
        // M291: Clarification — insulin is recorded via NFC, not here
        const SizedBox(height: 6),
        Text(
          '\uD83D\uDC89 Doporu\u010Den\u00E1 d\u00E1vka: ${mmolUi(context, state.editedDose)} U. '
          'Aplikujte inzul\u00EDn z pera a naskenujte NFC.',
          style: TextStyle(
            fontSize: 10,
            color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.75),
          ),
        ),
      ],
    );
  }

  /// Texty U12: kartu staví i místa bez l10n delegátů (starší testy) ⇒ čeština.
  static AppLocalizations _l10nCs(BuildContext context) =>
      AppLocalizations.of(context) ??
      lookupAppLocalizations(const Locale('cs'));

  /// ⭐ U12 / B4: hodnota, kterou předvyplní ruční zápis dávky („Zapsat dávku
  /// ručně"). ⛔ Telefon nic nepočítá — bere se jen to, co karta UKAZUJE:
  ///   * řádek „Na pero" ze serveru, který patří k zobrazené dávce
  ///     ([NaPero.patriK]) a má číslo (`stav == 'davka'`) ⇒ jeho `davkaU`;
  ///   * ten řádek je „méně než krok pera" / „0 U" ⇒ `null` (tlačítko se
  ///     neukáže — karta sama říká proč; ⛔ appka si číslo nevymýšlí);
  ///   * řádek „Na pero" k zobrazené dávce není (starší server, ruční úprava
  ///     čísla na kartě) ⇒ zobrazená dávka;
  ///   * zobrazená dávka 0 U (nebo na stropu) ⇒ `null` (není co zapsat).
  @visibleForTesting
  static double? davkaKRucnimuZapisu(
    BolusSuggestionResponse s,
    double zobrazenaDavka,
  ) {
    if (zobrazenaDavka < 0.05) return null;
    final pole = s.naPero;
    if (pole != null) {
      for (final r in <NaPero?>[pole.navrh, pole.zHistorie, pole.zGramu]) {
        if (r == null || !r.patriK(zobrazenaDavka)) continue;
        final u = r.davkaU;
        if (r.stav == 'davka' && u != null && u >= 0.05) return u;
        return null;
      }
    }
    return zobrazenaDavka;
  }

  /// „Přijmout doporučení" (a ⭐ U12 / B4 volitelně ruční zápis dávky).
  ///
  /// [rucneZapsat] = hodnota „Na pero" z karty (nebo zobrazená dávka, když
  /// řádek „Na pero" k ní není) ⇒ po přijetí se otevře ruční zápis dávky
  /// s touto hodnotou. ⛔ Žádný nový výpočet, ⛔ nic se neukládá samo.
  Future<void> _prijmout(
    BuildContext context,
    BolusCalcReady state,
    BolusCalculatorCubit cubit, {
    double? rucneZapsat,
  }) async {
    final s = state.suggestion;
    // ⭐ U12 / B4: navigátor PŘED zavřením karty (po popu context neplatí).
    final navigator = Navigator.of(context);
    // M27: token karty — zavřená karta nic nezapíše.
    final accepted = await potvrditNavrh(
      cubit,
      kartaPlati: () => _kartaPlati(context),
    );
    if (accepted == null || !context.mounted) return;
    Navigator.pop(context);
    onConfirm(state.editedDose);
    // ⭐ U12 / B4 (zkušebna U11, majitel „R3 - A"): bez pera ⇒ otevřít
    // STÁVAJÍCÍ ruční zápis předvyplněný hodnotou z karty. ⛔ Nic se
    // neukládá samo — uživatel dávku potvrdí (nebo upraví) tlačítkem
    // Uložit. Vazbu na návrh (a tím na jídlo) nese `pending_bolus_*`,
    // které právě zapsal [potvrditNavrh].
    if (rucneZapsat != null) {
      unawaited(
        navigator.push<void>(
          MaterialPageRoute<void>(
            builder: (_) => InsulinEntryPage(
              initialAmount: rucneZapsat,
              predvyplnenoZKarty: true,
            ),
          ),
        ),
      );
    } else if (context.mounted) {
      // BUG-019: Show reminder that insulin is recorded separately
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
        content: Text('Doporu\u010Den\u00ED p\u0159ijato. Aplikujte inzul\u00EDn a naskenujte pero.'),
        duration: Duration(seconds: 4),
      ),);
    }
    // M264a: Pizza effect reminder
    // 2026-08-07: podmínka `avgSecondDose != null` ZMIZELA.
    // Držela připomínku vypnutou přesně tam, kde je nejvíc
    // potřeba — u jídla, které uživatel ručně označil, ale
    // appka k němu ještě nemá naměřené jednotky. Připomínka
    // teď vyjde i bez čísla („zkontrolujte se"); jednotky se
    // dál berou VÝHRADNĚ z měření a nikdy se nedopočítávají.
    if (s.delayedAbsorption?.detected == true &&
        s.delayedAbsorption!.suggestedDelayMin != null &&
        context.mounted) {
      // 2026-09-02: kotva = ČAS JÍDLA (ne okamžik potvrzení)
      // + vazba na záznam jídla. Číslo `avgSecondDose` se tu
      // NEPOČÍTÁ ANI NEMĚNÍ — přichází ze serveru, kde je nově
      // přepočtené na zadanou porci (na pokyn majitele).
      // `doseNote` říká, NA ČEM to číslo stojí — a když číslo
      // chybí, tak PROČ.
      await PizzaEffectReminderService.showReminderDialog(
        context,
        suggestedSecondDose: s.delayedAbsorption!.avgSecondDose,
        delayMin: s.delayedAbsorption!.suggestedDelayMin!,
        suggestionId: s.suggestionId,
        source: s.delayedAbsorption!.source,
        mealTime: mealTime,
        mealEventLocalUuid: mealEventLocalUuid,
        portion: portions,
        doseNote: _doseNote(s.delayedAbsorption!),
        // P6 (V1-E/1): název jídla do opožděného textu pizzy.
        mealName: mealName,
        // ⭐ B8.3 (B24, B27): stav pro text notifikace —
        // CGM s časem měření, aktivní inzulin, čas zápisu
        // jídla. ⛔ Jen text, číslo dávky se nemění.
        kontext: PizzaTextKontext.zInfo(
          s.delayedAbsorption,
          zachyceno: DateTime.now(),
          cgm: state.currentCgm,
          cgmArrow: state.zGlukometru
              ? null
              : _trendIcon(state.currentTrend),
          cgmTime: state.cgmTimestamp,
          iob: state.currentIob,
          mealCreatedAt: DateTime.now(),
          lang: Localizations.localeOf(context).languageCode,
        ),
      );
    }
  }

  /// Řádek pizza efektu ve žluté kartě — VČETNĚ ZDROJE (2026-08-07).
  ///
  /// Pizza efekt může nově pocházet ze dvou různých míst a uživatel má právo
  /// vědět, z kterého: „naměřila appka" (frekvence z protokolů) vs. „zadali
  /// jste vy" (jeho vlastní výrok). Jednotky se ukazují JEN když existují —
  /// a existují jen z měření. Ruční zadání číslo nevyrábí, protože bolus
  /// kalkulačka je klinické jádro projektu.
  static String _pizzaLine(
    DelayedAbsorptionInfo d, {
    String jazyk = 'en',
  }) {
    final buf = StringBuffer('Pizza efekt');
    switch (d.source) {
      case DelayedAbsorptionSource.declared:
        buf.write(' — zadali jste vy');
      case DelayedAbsorptionSource.both:
        buf.write(' — vaše zadání i měření'
            '${d.frequency != null ? ' (${d.frequency})' : ''}');
      default:
        if (d.frequency != null) buf.write(' (${d.frequency})');
    }
    if (d.suggestedDelayMin != null) {
      buf.write(' — za ~${d.suggestedDelayMin} min');
    }
    if (d.avgSecondDose != null) {
      buf.write(', druhá dávka podle měření '
          '~${mmolText(d.avgSecondDose!, jazyk)} U');
    }
    // 2026-09-02: NA ČEM to stojí. Píše se i když číslo CHYBÍ — „neukazuji,
    // protože tak velkou porci jsem u tohohle jídla neměřil(a)" je pro
    // uživatele informace, ⛔ ticho není.
    final note = _doseNote(d);
    if (note != null) {
      buf.write('\n$note');
    }
    return buf.toString();
  }

  /// Věta „na čem to číslo stojí" — jeden zdroj pravdy (model), aby karta
  /// a dialog nemohly tvrdit každý něco jiného.
  /// ⭐ B8.4: + osobní maximum a 40 % denní dávky (`SecondDoseExplainer.note`).
  static String? _doseNote(DelayedAbsorptionInfo d) =>
      SecondDoseExplainer.note(d);

  // ══ INCIDENT-TICHA-UPRAVA (2026-07-31): zásahy do dávky jsou VIDĚT ══
  //
  // Kontext: kalkulačka srazila majiteli dávku o 20 % kvůli glykémii pod
  // 4,5 mmol/L (guardrail G4) a on se to nedozvěděl — server zásah poslal
  // v `dose_limited`, ale karta pole nečetla. Box drží dva stupně, které
  // rozlišuje server, aby varování neztratilo váhu opakováním:
  //   critical (strop) → červená, „zkontroluj zadání"
  //   notice  (úprava) → oranžová, „takhle to má být, a proto"
  // Vizuál používá design tokeny DT (stejná paleta jako zbytek V3 UI).

  //   ⭐ warning (B2, 40 % TDD) → oranžová, „zkontroluj porci", dávka
  //                              beze změny (stejně výrazný jako strop)
  //
  // [skrytPuvodni] (⭐ B2.1): dávku stáhl JEN strop aktivního inzulinu —
  // přeškrtnuté „z X U" (číslo bez stropu) se neukáže, dokud uživatel
  // neklepne „Ukázat spočtenou dávku".
  Widget _doseChangedBox(BuildContext context, DoseLimitedInfo dl, {
    bool skrytPuvodni = false,
    String jazyk = 'en',
  }) {
    final critical = dl.severity == 'critical';
    final upozorneni = dl.severity == 'warning';
    final accent = critical ? context.gb.bad : context.gb.warn;
    final from = dl.originalDose;
    final to = dl.finalDose;

    return Container(
      key: const Key('bolus_dose_changed_box'),
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: DT.s3),
      padding: const EdgeInsets.all(DT.s3),
      decoration: BoxDecoration(
        color: accent.withValues(alpha: 0.16),
        border: Border.all(color: accent, width: 1.4),
        borderRadius: BorderRadius.circular(DT.rCard),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                critical
                    ? Icons.report_gmailerrorred
                    : (upozorneni ? Icons.warning_amber : Icons.trending_down),
                color: accent,
                size: 20,
              ),
              const SizedBox(width: DT.s2),
              Expanded(
                child: Text(
                  critical
                      ? _l10n(context).mealCapTitleCritical
                      : (upozorneni
                          ? _l10n(context).mealCapTitleWarning
                          : _l10n(context).mealCapTitleAdjusted),
                  style: DT.label(
                    fontSize: 13,
                    color: accent,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          // Původní → výsledná dávka. Kdyby se čísla lišila jen zaokrouhlením
          // (nebo chyběla), nekreslíme matoucí „5.0 U → 5.0 U".
          if (!skrytPuvodni &&
              from != null &&
              to != null &&
              (from - to).abs() > 0.049) ...[
            const SizedBox(height: DT.s2),
            Row(
              children: [
                Text(
                  '${mmolText(from, jazyk)} U',
                  style: DT
                      .numStyle(fontSize: 17, color: context.gb.text2)
                      .copyWith(decoration: TextDecoration.lineThrough),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: DT.s2),
                  child: Icon(Icons.arrow_forward, size: 16, color: context.gb.text2),
                ),
                Text(
                  '${mmolText(to, jazyk)} U',
                  style: DT.numStyle(
                    fontSize: 22,
                    color: accent,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ],
            ),
          ],
          if (dl.message != null && dl.message!.isNotEmpty) ...[
            const SizedBox(height: DT.s2),
            Text(
              dl.message!,
              style: DT.body(fontSize: 12, color: context.gb.text, height: 1.35),
            ),
          ],
        ],
      ),
    );
  }

  /// Ostatní varování ze serveru. Hlášku, která už stojí ve výrazném boxu
  /// výše, nevypisujeme podruhé — duplicita by box zlevnila.
  Widget _warningsSection(BuildContext context, BolusSuggestionResponse s) {
    final rest = varovaniKZobrazeni(s);
    if (rest.isEmpty) return const SizedBox.shrink();

    return Padding(
      padding: const EdgeInsets.only(bottom: DT.s2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final w in rest)
            Padding(
              padding: const EdgeInsets.only(bottom: DT.s1),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.info_outline, size: 13, color: context.gb.text3),
                  const SizedBox(width: DT.s2),
                  Expanded(
                    child: Text(
                      w,
                      style:
                          DT.body(fontSize: 11.5, color: context.gb.text2, height: 1.3),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  // ══ V2c-M (audit 2026-09-25): ISF na kartě, strop IOB, O49, O52 ══════

  /// Varování ze serveru, která patří do drobného seznamu pod kartou.
  ///
  /// Vynechává hlášky, které už stojí ve výrazném boxu výš:
  ///  * `dose_limited.message` (INCIDENT-TICHA-UPRAVA),
  ///  * ⭐ O30 A (V2c-M): `iob_strop.text` (server ho dává na začátek
  ///    `warnings`) a s ním i drobné „IOB + dávka by překročily …"
  ///    (`bolus.combined_iob_cap`) — obojí říká box u čísla. ⛔ Dvakrát ne.
  static List<String> varovaniKZobrazeni(BolusSuggestionResponse s) {
    final shown = s.doseLimited?.message;
    final strop = s.iobStrop;
    return s.warnings.where((w) {
      if (w.trim().isEmpty || w == shown) return false;
      if (strop != null) {
        if (w == strop.text || w == strop.varovani) return false;
        if (_jeHlaskaKombIob(w)) return false;
      }
      return true;
    }).toList();
  }

  /// `bolus.combined_iob_cap` (cs / en) — viz backend `locales/*.py`.
  static bool _jeHlaskaKombIob(String w) {
    final t = w.trimLeft();
    return t.startsWith('IOB + davka by prekrocily') ||
        t.startsWith('IOB + dávka by překročily') ||
        t.startsWith('IOB plus the dose would exceed');
  }

  /// Patří zásah serveru (strop, pojistka) k PRÁVĚ ZOBRAZENÉ záložce?
  /// Server hlásí zásahy jen pro hlavní větev (`primary_source`).
  static bool _patriKZalozce(BolusSuggestionResponse s, _DoseSource active) {
    final primary = s.primarySource;
    if (primary == 'midi' || primary == 'icr') {
      return (active == _DoseSource.icr) == (primary == 'icr');
    }
    // Neznámý/starší server: jednoznačné jen při jediném zdroji dávky.
    return s.midiSuggestion == null || s.icrSuggestion == null;
  }

  /// ⭐ U2-1 C (7. 10. 2026): box „proč se Z historie nenabízí" (DK11).
  /// Prázdný seznam, když se historie nabízí nebo návrh skončil z jiného
  /// důvodu (viz [duvodyNenabidnutiHistorie]). ⛔ Jen text.
  List<Widget> _historieDuvodBox(
    BuildContext context, {
    required int zapocteno,
    required bool poslano,
    HistorieNabidka? h,
    double nahore = 0,
  }) {
    final l = AppLocalizations.of(context) ??
        lookupAppLocalizations(const Locale('cs'));
    final radky = duvodyNenabidnutiHistorie(
      l: l,
      mealId: mealId,
      zapocteno: zapocteno,
      poslano: poslano,
      h: h,
    );
    if (radky == null || radky.isEmpty) return const <Widget>[];
    // ⭐ F1-1 (7. 10. 2026): barva textu z tématu (`onSurface`), ⛔ natvrdo
    // `Colors.grey.shade900` — ten byl na tmavé kartě (průsvitné pozadí
    // boxu) skoro stejně tmavý jako pozadí ⇒ ikony vidět, text ne.
    final popredi = Theme.of(context).colorScheme.onSurface;
    return [
      if (nahore > 0) SizedBox(height: nahore),
      Container(
        key: const Key('bolus_historie_duvod'),
        width: double.infinity,
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: SemanticColors.davkaDuvodHistorie.withValues(alpha: 0.10),
          border: Border.all(color: SemanticColors.davkaDuvodHistorie.shade300),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            for (var i = 0; i < radky.length; i++)
              Padding(
                padding: EdgeInsets.only(top: i == 0 ? 0 : 4),
                child: Text(
                  radky[i],
                  style: TextStyle(
                    fontSize: i == 0 ? 13 : 12,
                    color: popredi,
                    fontWeight: i == 0 ? FontWeight.w700 : FontWeight.w500,
                  ),
                ),
              ),
          ],
        ),
      ),
      const SizedBox(height: 8),
    ];
  }

  /// ⭐ O52 → b: řádek historie na kartě. `null` úspěšnost ⇒ „nevyhodnoceno"
  /// (⛔ ne 0 %); „nelze posoudit" se ukáže zvlášť. Texty z ARB; bez
  /// [l10n] česky.
  static String textHistorie(HistoryInfo h, {AppLocalizations? l10n}) {
    final l = l10n ?? lookupAppLocalizations(const Locale('cs'));
    final uspesnost = h.nevyhodnoceno
        ? l.mealHistoryNotEvaluated
        : l.mealHistorySuccess(h.successRatePct!.toStringAsFixed(0));
    final nelze = h.nelzePosoudit ?? 0;
    final radek = l.mealHistoryLine('${h.totalOccurrences}', uspesnost);
    return nelze > 0 ? '$radek ${l.mealHistoryCannotAssess('$nelze')}' : radek;
  }

  // ⭐ C2 = K-PN2 (noc 3. 10. 2026, majitel „dobře" 2. 10. = ano): šedý
  // řádek B3 nanečisto („Zkušebně — nový výpočet …") se na kartě dávky
  // ⛔ NEUKAZUJE — nový základ je u jídel s aktivním inzulinem horní odhad
  // (K-PN1) a uživatele by mátl. Server pole `breakdown.historie_novy_zaklad`
  // dál posílá a ukládá (`midi_avg_new`) kvůli dotazu 8; mobil ho jen načte
  // (`BreakdownInfo.historieNovyZaklad`), nezobrazí.

  /// ⭐ O49 → b: „z historie by vyšlo −1,0 U" — jen informace. Text z ARB;
  /// bez [l10n] česky.
  static String textZaporneHistorie(
    double u, {
    String jazyk = 'en',
    AppLocalizations? l10n,
  }) =>
      (l10n ?? lookupAppLocalizations(const Locale('cs')))
          .mealHistoryNegative(mmolText(u, jazyk));

  /// ⭐ NEW10: „Počítáno s ISF 1,7 (večer, z 22 korekcí)". Text bez ISF
  /// („ISF není k dispozici…") se ukáže tak, jak je. Text z ARB; bez
  /// [l10n] česky.
  static String textIsfNaKarte(IsfEvidence e, {AppLocalizations? l10n}) {
    final popis = e.popis ?? '';
    if (e.hodnota == null) return '📐 $popis';
    return (l10n ?? lookupAppLocalizations(const Locale('cs')))
        .mealIsfUsed(popis);
  }

  /// ⭐ O30 A: VÝRAZNÉ (oranžové, ne drobné šedé) varování u čísla dávky.
  ///
  /// [patri] = zobrazená záložka je ta, kterou strop stáhl (hlavní návrh).
  /// Na druhé záložce se ukáže jen „hodně aktivního inzulinu" bez čísla
  /// „bez stropu", protože to patří k jinému výpočtu.
  ///
  /// ⭐ B2.1 (medicínský audit 2026-10, O7, kolo 9): box strop VYSVĚTLÍ
  /// (bez čísla bez stropu) a nabídne tlačítko „Ukázat spočtenou dávku (bez
  /// stropu)". Po klepnutí ([odkryto]) se ukáže [IobStrop.textOdkryti];
  /// druhé klepnutí číslo schová. ⛔ Předvyplněná dávka se nemění, nic se
  /// nepotvrzuje ani neukládá jako dávka.
  Widget _iobStropBox(
    BuildContext context,
    IobStrop strop, {
    required bool patri,
    bool odkryto = false,
    VoidCallback? onPrepnout,
  }) {
    final iob = strop.iob;
    // ⭐ F1-6 (7. 10. 2026): barva textu z tématu (`onSurface`), ⛔ natvrdo
    // `Colors.grey.shade900` — na tmavé kartě (průsvitné oranžové pozadí)
    // bylo bezpečnostní varování nečitelné (kontrast ≈ 1 : 1).
    final popredi = Theme.of(context).colorScheme.onSurface;
    final odkrytiText = strop.textOdkryti;
    final text = patri
        // 🔢 N10 dotažení: náhradní text stropu s čárkou (jen zobrazení).
        ? desetinnaCarkaVTextuUi(context, strop.varovani)
        : (iob != null
            ? _l10n(context).mealIobCapWarningWithIob(mmolUi(context, iob))
            : _l10n(context).mealIobCapWarning);
    final stropU = strop.stropU;
    final predvyplnenoText = stropU == null
        ? _l10n(context).mealIobCapPrefilled
        : _l10n(context)
            .mealIobCapPrefilledWithLimit(mmolUi(context, stropU));
    return Container(
      key: const Key('bolus_iob_strop'),
      width: double.infinity,
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: SemanticColors.davkaStropIob.withValues(alpha: 0.28),
        border: Border.all(color: SemanticColors.davkaStropIob.shade800, width: 1.6),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            text,
            style: TextStyle(
              fontSize: 14,
              color: popredi,
              fontWeight: FontWeight.w800,
            ),
          ),
          if (patri) ...[
            const SizedBox(height: 4),
            Text(
              predvyplnenoText,
              style: TextStyle(
                fontSize: 12,
                color: popredi,
                fontWeight: FontWeight.w600,
              ),
            ),
            if (odkrytiText != null) ...[
              const SizedBox(height: 6),
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  key: const Key('bolus_iob_strop_ukazat'),
                  onPressed: onPrepnout,
                  icon: Icon(
                    odkryto ? Icons.visibility_off : Icons.visibility,
                    size: 18,
                  ),
                  label: Text(
                    odkryto
                        ? _l10n(context).mealIobCapHide
                        : _l10n(context).mealIobCapShow,
                  ),
                ),
              ),
              if (odkryto) ...[
                const SizedBox(height: 4),
                Text(
                  desetinnaCarkaVTextuUi(context, odkrytiText),
                  key: const Key('bolus_iob_strop_odkryto'),
                  style: TextStyle(
                    fontSize: 13,
                    color: popredi,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ],
          ],
        ],
      ),
    );
  }

  // ══ Sprint 15 FIX-3: no-data disclaimer ═════════════════════════

  Widget _buildNoDataDisclaimer(
    BuildContext context,
    BolusCalcReady state,
    int midiCount,
  ) {
    final theme = Theme.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        _infoRow(
          '\u26A1',
          '${state.zGlukometru ? 'Glukometr' : 'CGM'}: '
          '${mmolUi(context, state.currentCgm)} mmol/L  '
          'IOB: ${mmolUi(context, state.currentIob)} U',
        ),
        // 🩸 27. 10. 2026: zdroj glykémie (jen text, ⛔ výpočet).
        ZdrojGlykemieKartyDavky(
          casMereni: state.cgmTimestamp,
          zGlukometru: state.zGlukometru,
        ),
        // 💡 RUN6-IOB-BOLUS: „poslední bolus před X h Y min" u IOB (jako
        // ciferník). ⛔ Jen text — do výpočtu nic nevstupuje.
        const Padding(
          padding: EdgeInsets.only(top: 2),
          child: PosledniBolusRadek(),
        ),
        // 🩺 Balík P: dávka neznámé velikosti ⇒ varování (jen zobrazení).
        const PenUnknownIobWarning(),
        // 📤 O-6: dávky v karanténě mladší 6 h (jen text, ⛔ IOB / výpočet).
        const KarantenaDavkyIobVarovani(),
        // ⭐ B7: parametry aktivního inzulinu nenačtené ze serveru ⇒ říct to.
        const IobParametryNenacteneNote(),
        const SizedBox(height: 12),
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: SemanticColors.davkaNavrh.withValues(alpha: 0.15),
            border: Border.all(color: SemanticColors.davkaNavrh.shade700),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Icon(Icons.info_outline,
                      color: SemanticColors.davkaNavrh, size: 20,),
                  const SizedBox(width: 8),
                  Text(
                    'Nedostatek dat pro doporu\u010Den\u00ED',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.bold,
                      color: theme.colorScheme.onSurface,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                'Pro toto j\u00EDdlo zat\u00EDm nem\u00E1me dostatek informac\u00ED '
                '(MIDI historie: $midiCount v\u00FDskyt\u016F, pot\u0159eba \u22653 '
                '\u00FAsp\u011B\u0161n\u00FDch).',
                style: TextStyle(
                  fontSize: 12,
                  color: theme.colorScheme.onSurface
                      .withValues(alpha: 0.85),
                ),
              ),
              const SizedBox(height: 10),
              Text(
                'Co m\u016F\u017Eete ud\u011Blat:',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              const SizedBox(height: 4),
              _bulletLine(
                context,
                'P\u0159idejte sacharidy k j\u00EDdlu v katalogu '
                '(sken barcode nebo ru\u010Dn\u00ED zad\u00E1n\u00ED) \u2192 dostanete '
                'doporu\u010Den\u00ED z gram\u016F sacharid\u016F.',
              ),
              _bulletLine(
                context,
                'Pokra\u010Dujte v zaznamen\u00E1v\u00E1n\u00ED tohoto j\u00EDdla '
                '\u2192 po 3+ \u00FAsp\u011B\u0161n\u00FDch v\u00FDskytech se aktivuje '
                'doporu\u010Den\u00ED z historie (MIDI).',
              ),
            ],
          ),
        ),
        // \u2B50 U2-1 C: pro\u010D se \u201EZ historie" nenab\u00EDz\u00ED (DK11). Jen text.
        ..._historieDuvodBox(
          context,
          zapocteno: midiCount,
          poslano: state.suggestion.historieNabidkaPoslana,
          h: state.suggestion.historieNabidka,
          nahore: 12,
        ),
        // 2026-07 (UX): i kdy\u017E je\u0161t\u011B nem\u00E1me dost dat na n\u00E1vrh, uka\u017E historii
        // v\u00FDskyt\u016F tohoto j\u00EDdla p\u0159\u00EDmo tady (klik na v\u00FDskyt \u2192 CGM/IOB + ud\u00E1losti).
        _inlineHistorySection(),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zav\u0159\u00EDt'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  Widget _bulletLine(BuildContext context, String text) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('\u2022  ',
              style: TextStyle(
                fontSize: 12,
                color: theme.colorScheme.onSurface.withValues(alpha: 0.8),
              ),),
          Expanded(
            child: Text(
              text,
              style: TextStyle(
                fontSize: 12,
                color: theme.colorScheme.onSurface.withValues(alpha: 0.85),
              ),
            ),
          ),
        ],
      ),
    );
  }

  // ══ Sprint 15 FIX-2/FIX-5: 3-section breakdown + equation ═══════

  /// 🧮 U6-7: klíč tlačítka „Zobrazit / Skrýt výpočet" (testy).
  static const Key rozpisTlacitkoKey = Key('bolus_rozpis_prepinac');

  /// 🧮 U6-7 (majitel 13. 10. 2026): tlačítko pro rozpis výpočtu. Mění jen
  /// zobrazení TÉHLE karty — ⛔ nastavení, dávku ani výpočet ne.
  ///
  /// 🎨 U6-F2 (majitel 13. 10. 2026, APK 1.29.0): `TextButton` bral barvu
  /// z tématu = akcent (`primary`) a karta má pozadí `primaryContainer`,
  /// které v našem tématu JE akcent ⇒ text i šipka splynuly s kartou
  /// (neviditelné tlačítko, klepnutí fungovalo). Teď obrysové tlačítko
  /// v barvě `onPrimaryContainer` (tmavý tón určený pro text NA akcentu,
  /// kontrast ≥ 4,5 : 1 u všech akcentů). ⛔ Jen vzhled.
  Widget _rozpisTlacitko(
    BuildContext context,
    bool rozbaleno,
    VoidCallback prepnout,
  ) {
    final l10n = AppLocalizations.of(context)!;
    final popredi = Theme.of(context).colorScheme.onPrimaryContainer;
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Center(
        child: OutlinedButton.icon(
          key: rozpisTlacitkoKey,
          onPressed: prepnout,
          style: OutlinedButton.styleFrom(
            foregroundColor: popredi,
            side: BorderSide(color: popredi, width: 1.2),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            textStyle: const TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
            ),
          ),
          icon: Icon(
            rozbaleno ? Icons.expand_less : Icons.expand_more,
            color: popredi,
          ),
          label: Text(
            rozbaleno ? l10n.u6BreakdownHide : l10n.u6BreakdownShow,
            style: TextStyle(color: popredi),
          ),
        ),
      ),
    );
  }

  Widget _iobClusterTag(BuildContext context, BolusSuggestionResponse s) {
    final cluster = s.midiSuggestion?['midi_cluster'] as String?;
    final isSameBucket = cluster != null && cluster.startsWith('same_bucket');
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 4),
      child: Text(
        isSameBucket
            ? '\uD83C\uDFAF IOB shoda (${s.midiSuggestion?['current_iob_bucket']})'
            : '\u26A0\uFE0F IOB z r\u016Fzn\u00FDch situac\u00ED',
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w500,
          color: theme.colorScheme.onSurface.withValues(alpha: 0.75),
        ),
      ),
    );
  }

  Widget _sourceTab(
    BuildContext context,
    String label,
    bool selected,
    MaterialColor color,
    VoidCallback onTap, {
    Key? key,
  }) {
    return GestureDetector(
      key: key,
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        decoration: BoxDecoration(
          color: selected
              ? color.withValues(alpha: 0.35)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: selected
                ? color.shade700
                : color.withValues(alpha: 0.45),
            width: selected ? 1.5 : 1,
          ),
        ),
        // 🎨 RUN9d (majitel 10. 11.: „kontrasty - ano uprav prosim"): bílý
        // text zvolené záložky na 35% oranžové / modré je ve SVĚTLÉM režimu
        // ~1,5–2 : 1 ⇒ hlavní text z tématu (`gb.text`); odstín záložky nese
        // dál plocha a rámeček. Tmavý režim beze změny (bílá). Jen barva textu,
        // ⛔ výběr zdroje ani dávka se nemění.
        child: Text(
          label,
          style: TextStyle(
            color: selected
                ? (context.gb.isDark ? Colors.white : context.gb.text)
                : Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.7),
            fontSize: 12,
            fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
          ),
        ),
      ),
    );
  }

  /// Sprint 15 FIX-2: 3-section breakdown with explicit equation.
  /// Replaces Sprint 8 P3 two-section layout — users complained the old
  /// "Potřeba jídla / Úprava dle stavu / Potřeba celkem" triple was
  /// showing the same number twice and hiding how the final dose was
  /// arrived at. Now we show the meal base, each adjustment on its own
  /// line with an ℹ️ hint, and a literal "= a + b − c" under the final.
  Widget _buildBreakdownSections(
    BuildContext context,
    BolusCalcReady state,
    BolusSuggestionResponse s,
    BreakdownInfo b,
    _DoseSource active, {
    // 🧮 U6-7: `false` ⇒ jen bezpečnostní pojistky + „Aplikujte X min
    // před jídlem" (⛔ ty se nesbalují); Jídlo / Úpravy / rovnice skryté.
    bool rozbaleno = true,
  }) {
    final theme = Theme.of(context);

    // Resolve the "meal base" depending on the active tab.
    double mealBase;
    Widget mealBaseRow;
    if (active == _DoseSource.icr && s.icrSuggestion != null) {
      final carbsNum = s.icrSuggestion?['carbs_grams'] as num?;
      final icrNum = s.icrSuggestion?['icr'] as num?;
      final carbs = carbsNum?.toDouble();
      final icr = icrNum?.toDouble();
      mealBase = (carbs != null && icr != null && icr > 0)
          ? carbs / icr
          : (b.mealDose ?? 0);
      mealBaseRow = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _breakdownRowLabel(context, 'Z obsahu sacharid\u016F',
              '${mmolUi(context, mealBase)} U',
              bold: true,),
          if (carbs != null && icr != null)
            _hint(
              context,
              '${carbs.toStringAsFixed(0)} g \u00F7 ICR '
              '${mmolUi(context, icr)}',
            ),
        ],
      );
    } else {
      mealBase = b.mealDose ?? 0;
      mealBaseRow = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _breakdownRowLabel(context, 'Z historie (MIDI)',
              '${mmolUi(context, mealBase)} U',
              bold: true,),
          _hint(
            context,
            'Pr\u016Fm\u011Br z ${s.midiCount} \u00FAsp\u011B\u0161n\u00FDch j\u00EDdel',
          ),
          // ⭐ C2 = K-PN2 (3. 10. 2026): šedý řádek B3 nanečisto
          // se na kartě neukazuje (viz komentář u `textZaporneHistorie`).
        ],
      );
    }

    final correction = b.correction ?? 0;
    final trendAdj = b.trendAdjustment ?? 0;
    final iobAdj = b.iobAdjustment ?? 0;
    final finalDose = state.editedDose;
    final iobMatched = b.iobMatched ?? 0;
    final iobFree = b.iobFree ?? 0;
    // INCIDENT-TICHA-UPRAVA (2026-07-31), 2. část: do rovnice patří i zásahy
    // guardrailů. Bez nich rozpis ukazoval „= 13.9 -0.9 -1.1" nad výsledkem
    // 9.5 U (chyběl krok G4 ×0,8) — uživatel viděl rovnici, která si sama
    // odporuje. Prázdný seznam (starý server bez `dose_limited`) = chování
    // beze změny.
    final guardrailSteps = _guardrailStepsFor(s, active);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (rozbaleno) ...[
        _sectionHeader(context, '\uD83C\uDF7D J\u00EDdlo'),
        mealBaseRow,
        const SizedBox(height: 10),
        _sectionHeader(context, '\uD83D\uDC89 \u00DApravy'),
        // Correction
        // ⭐ U15 / B9 B: krok |x| < 0,05 U se nezobrazuje (jako pojistky
        // `> 0.049`) — „-0.0 U" nikde. ⛔ Čísla ani dávka beze změny.
        if (correction.abs() > 0.049) ...[
          _breakdownRowLabel(
            context,
            korekceRadekText(
              state.currentCgm,
              b.targetCgm,
              jazyk: _jazyk(context),
              l10n: _l10n(context),
            ),
            '${textHodnotyRadkuRozpisu(correction, jazyk: _jazyk(context))} U',
          ),
          // NEW10 (V2c-M): původ ISF lidsky (isf_evidence); starší server
          // ⇒ jako dřív „ISF 2.5, rule_100".
          if (s.isfEvidence?.popis != null)
            _hint(context, s.isfEvidence!.popis!)
          else if (b.isf != null)
            _hint(
              context,
              'ISF ${mmolUi(context, b.isf!)}, '
              '${b.isfSource ?? "?"}',
            ),
        ],
        // Trend
        if (trendAdj.abs() > 0.049) ...[
          _breakdownRowLabel(
            context,
            trendAdj > 0
                ? 'Stoupaj\u00EDc\u00ED trend'
                : 'Klesaj\u00EDc\u00ED trend',
            '${textHodnotyRadkuRozpisu(trendAdj, jazyk: _jazyk(context))} U',
          ),
          _hint(
            context,
            trendAdj > 0
                ? 'CGM stoup\u00E1 \u2192 p\u0159id\u00E1no '
                    '${mmolUi(context, trendAdj.abs())} U'
                : 'CGM kles\u00E1 \u2192 ode\u010Dteno '
                    '${mmolUi(context, trendAdj.abs())} U',
          ),
        ],
        // IOB
        _breakdownRowLabel(
          context,
          'Aktivn\u00ED inzul\u00EDn',
          '${textHodnotyRadkuRozpisu(iobAdj, jazyk: _jazyk(context))} U',
        ),
        // ⭐ RUN5-NAL N2 (31. 10. 2026, schválil majitel): věta dřív říkala
        // „… přiřazeno k předchozímu jídlu — neodečteno", ač výpočet od
        // dávky odečítá CELÉ aktivní IOB (AUDIT-FIX 2026-06 C2; rozpad
        // `iob_matched` je jen popisek). ⛔ Jen TEXT — výpočet beze změny.
        if (iobMatched > 0.1)
          _hint(
            context,
            _l10n(context).run5IobPrirazenoOdecteno(
              mmolUi(context, iobMatched),
            ),
          )
        else if (iobFree > 0.1)
          _hint(
            context,
            '${mmolUi(context, iobFree)} U voln\u00E9ho IOB ode\u010Dteno',
          ),
        if (correction.abs() <= 0.049 &&
            trendAdj.abs() <= 0.049 &&
            iobAdj.abs() <= 0.049 &&
            guardrailSteps.isEmpty)
          _hint(context,
              '\u017D\u00E1dn\u00E9 \u00FApravy pot\u0159eba',),
        ],
        // \u2500\u2500 Bezpe\u010Dnostn\u00ED pojistky (G1/G2/G_abs strop, G4 \u00FAprava, G6 podlaha).
        // Vlastn\u00ED sekce, ne mezi \u201E\u00DApravy": strop ani klinick\u00E1 \u00FAprava NEJSOU
        // sou\u010D\u00E1st v\u00FDpo\u010Dtu z j\u00EDdla \u2014 jsou to kroky, kter\u00E9 v\u00FDsledek p\u0159epsaly.
        if (guardrailSteps.isNotEmpty) ...[
          // 🧮 U6-7: pojistky (zásahy do dávky) VŽDY vidět, i sbalené.
          const SizedBox(height: 10),
          _sectionHeader(
            context,
            '\uD83D\uDEE1\uFE0F Bezpe\u010Dnostn\u00ED pojistky',
          ),
          for (final (i, e) in guardrailSteps.indexed)
            // \u2B50 B2.1 (NOC-OTAZKY B8): u stropu aktivn\u00EDho inzulinu (G2) se
            // \u010D\u00EDslo bez stropu (rozd\u00EDl i \u201Ez X U") uk\u00E1\u017Ee a\u017E po klepnut\u00ED
            // \u201EUk\u00E1zat spo\u010Dtenou d\u00E1vku" \u2014 do t\u00E9 doby jen \u201E\u2192 Y U".
            if (e.guardrail == 'G2_kombiob_limit' && !state.stropOdkryt) ...[
              _breakdownRowLabel(
                context,
                _guardrailLabels[e.guardrail]!,
                '\u2192 ${mmolUi(context, e.toU!)} U',
                accent: context.gb.bad,
              ),
              _hint(
                context,
                _l10n(context)
                    .mealGuardrailHintCapButton(_guardrailHints[e.guardrail]!),
              ),
            ] else ...[
              _breakdownRowLabel(
                context,
                _guardrailLabels[e.guardrail] ??
                    'Pojistka ${e.guardrail}',
                '${textHodnotyRadkuRozpisu(
                  e.toU! - e.fromU!,
                  jazyk: _jazyk(context),
                )} U',
                accent: e.kind == 'cap' ? context.gb.bad : context.gb.warn,
              ),
              _hint(
                context,
                textPojistkyRadek(
                  e,
                  jazyk: _jazyk(context),
                  skrytCisla: !state.stropOdkryt &&
                      predStropemAktivnihoInzulinu(guardrailSteps, i),
                ),
              ),
            ],
        ],
        if (rozbaleno) ...[
        const SizedBox(height: 10),
        Divider(
          thickness: 1.5,
          color: theme.colorScheme.onSurface.withValues(alpha: 0.25),
        ),
        const SizedBox(height: 4),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Flexible(
              child: Text(
                '\uD83C\uDFAF Doporu\u010Den\u00E1 d\u00E1vka',
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            Text(
              '${mmolUi(context, finalDose)} U',
              style: theme.textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.w900,
              ),
            ),
          ],
        ),
        _equationLine(context, mealBase, correction, trendAdj, iobAdj,
            guardrailSteps, finalDose,),
        ],
        // 🧮 U6-7: „Aplikujte X min před jídlem" VŽDY vidět.
        if (s.preBolusMin != null && s.preBolusMin! > 0) ...[
          const SizedBox(height: 6),
          Row(
            children: [
              Icon(Icons.timer,
                  size: 14,
                  color: theme.colorScheme.onSurface
                      .withValues(alpha: 0.75),),
              const SizedBox(width: 4),
              Text(
                'Aplikujte ${s.preBolusMin} min p\u0159ed j\u00EDdlem',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: theme.colorScheme.onSurface
                      .withValues(alpha: 0.85),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }

  Widget _breakdownRowLabel(
    BuildContext context,
    String label,
    String value, {
    bool bold = false,
    // INCIDENT-TICHA-UPRAVA: řádek zásahu pojistky se musí odlišit od běžné
    // úpravy (DT.bad = strop, DT.warn = klinická úprava). Bez `accent` je
    // vzhled BEZE ZMĚNY.
    Color? accent,
  }) {
    final theme = Theme.of(context);
    final color = accent ?? theme.colorScheme.onSurface;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Flexible(
            child: Text(
              label,
              style: TextStyle(
                fontSize: 13,
                color: color,
                fontWeight: bold ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
          const SizedBox(width: 8),
          Text(
            value,
            style: TextStyle(
              fontSize: 13,
              color: color,
              fontWeight: bold ? FontWeight.w700 : FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }

  Widget _hint(BuildContext context, String text) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(left: 4, top: 1, bottom: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline,
              size: 11,
              color: theme.colorScheme.onSurface.withValues(alpha: 0.55),),
          const SizedBox(width: 4),
          Flexible(
            child: Text(
              text,
              style: TextStyle(
                fontSize: 11,
                fontStyle: FontStyle.italic,
                color:
                    theme.colorScheme.onSurface.withValues(alpha: 0.70),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Rovnice pod doporučenou dávkou — MUSÍ vyjít na zobrazený výsledek.
  ///
  /// INCIDENT-TICHA-UPRAVA (2026-07-31), 2. část: do téhle verze rovnice
  /// sčítala jen jídlo + korekci + trend + IOB, takže po zásahu guardrailu
  /// (typicky G4: glykémie pod 4,5 → ×0,8) ukazovala „= 13.9 -0.9 -1.1" nad
  /// výsledkem 9,5 U. Rovnice, která si protiřečí, je horší než žádná: kdo si
  /// ji přepočítá, dostane jiné číslo a nedozví se proč.
  ///
  /// Kroky se sčítají ZAOKROUHLENÉ na 0,1 U — přesně tak, jak je uživatel
  /// vidí a jak si je sečte. Zbytek (server dávku zaokrouhlil jinak, nebo
  /// zásah není v odpovědi rozepsaný) se NEZAMLČUJE: rovnice pak nese svůj
  /// vlastní součet a pod ní stojí věta, které číslo platí.
  Widget _equationLine(
    BuildContext context,
    double base,
    double correction,
    double trendAdj,
    double iobAdj,
    List<DoseLimitEvent> guardrailSteps,
    double finalDose,
  ) {
    double round1(double v) => (v * 10).roundToDouble() / 10;

    final jazyk = _jazyk(context);
    final parts = <String>[mmolText(base, jazyk)];
    var sum = round1(base);
    void addStep(double v) {
      parts.add(_formatDelta(v, jazyk));
      sum = round1(sum + round1(v));
    }

    // ⭐ U15 / B9 B (majitel 19. 10. 2026): krok |x| < 0,05 U do rovnice
    // nepatří — vypsal by se jako „-0.0" / „+0.0" a součet (zaokrouhlené
    // kroky) by se stejně nezměnil. Stejná mez jako pojistky (`> 0.049`).
    // ⛔ Čísla, dávka ani výpočet beze změny — jen zobrazení.
    if (correction.abs() > 0.049) {
      addStep(correction);
    }
    if (trendAdj.abs() > 0.049) {
      addStep(trendAdj);
    }
    if (iobAdj.abs() > 0.049) {
      addStep(iobAdj);
    }
    for (final e in guardrailSteps) {
      addStep(e.toU! - e.fromU!);
    }

    final matches = (sum - finalDose).abs() < 0.05;
    // -0.0 by se vypsalo jako „-0.0 U" — u dávky nesmysl.
    final sumText = mmolText(sum.abs() < 0.05 ? 0.0 : sum, jazyk);
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 2, left: 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '= ${parts.join(" ")} = $sumText U',
            style: TextStyle(
              fontSize: 12,
              fontFamily: 'monospace',
              color: theme.colorScheme.onSurface.withValues(alpha: 0.75),
            ),
          ),
          if (!matches)
            _hint(
              context,
              'Rozpis dává $sumText U, doporučená dávka je '
              '${mmolText(finalDose, jazyk)} U. Platí doporučená dávka — '
              'rozdíl je zaokrouhlení nebo krok, který server nerozepsal.',
            ),
        ],
      ),
    );
  }

  // ── INCIDENT-TICHA-UPRAVA (2026-07-31): české popisky guardrailů ──────
  //
  // Zrcadlí `bolus.limit.*` z backendu (locales/cs.py). Server posílá v
  // `dose_limited.events` jen KÓD, ne text — texty tam jsou jen v souhrnné
  // `message`. Neznámý kód se NEZAHAZUJE: vypíše se jako „Pojistka <kód>",
  // ať rovnice sedí i po přidání guardrailu na serveru bez update appky.
  static const Map<String, String> _guardrailLabels = {
    'G4_low_glucose_warning': 'Snížení při nízké glykémii',
    'G1_max_dose_cap': 'Strop: 2× obvyklý průměr',
    'G2_kombiob_limit': 'Strop: IOB + dávka nad 40 % denní dávky',
    'G_abs_cap': 'Strop: absolutní maximum na jeden bolus (30 U)',
    // ⭐ B2: jen upozornění (dávka beze změny ⇒ v rozpisu se neukáže, popisek
    // pro úplnost a pro budoucí zobrazení událostí).
    'G_tdd40_warning': 'Upozornění: dávka nad 40 % denní dávky',
    // ⚠️ HISTORIE: pojistka G6 byla 16. 9. 2026 ODSTRANĚNA a ⛔ nové dávky
    // ji už nenesou. Popisek zůstává, aby se daly přečíst STARÉ záznamy.
    // 🪤 Dřív tu stálo „Minimální krok pera" — to bylo nepravdivé (pero
    // majitele podá nejméně 1 U). ⭐ Text teď mluví o tom, co se stalo,
    // ⛔ ne o domnělé vlastnosti pera.
    'G6_min_floor': 'Zaokrouhleno nahoru (zrušeno 16. 9. 2026)',
  };

  static const Map<String, String> _guardrailHints = {
    'G4_low_glucose_warning':
        'Glykémie pod 4,5 mmol/L → dávka ×0,8, tedy o 20 % méně',
    'G1_max_dose_cap':
        'Sraženo na 2× vaši obvyklou dávku u tohoto jídla — zkontrolujte porci',
    'G2_kombiob_limit':
        'Aktivní inzulín + dávka by přesáhly 40 % denní dávky',
    'G_abs_cap':
        'Sraženo na absolutní strop jednoho bolusu — zkontrolujte zadání',
    'G6_min_floor': 'Starší doporučení: dávka byla zvýšena na 0,5 U. '
        'Tahle úprava už neplatí — appka teď ukáže vypočtené číslo.',
  };

  /// Zásahy guardrailů, které patří k PRÁVĚ ZOBRAZENÉMU zdroji dávky.
  ///
  /// Server posílá `dose_limited` jen pro PRIMÁRNÍ větev (`primary_source`);
  /// druhá záložka („Z gramů" vs. „Z historie") prochází vlastními
  /// guardraily, které v odpovědi vůbec nejsou. Připsat cizí zásah do cizí
  /// rovnice by byla přesně ta chyba, kterou tenhle fix odstraňuje — u
  /// nepřimární záložky proto raději nepíšeme nic a nesoulad se ohlásí
  /// větou pod rovnicí.
  ///
  /// `null` (starší server bez `dose_limited`) → prázdný seznam → rozpis
  /// vypadá a počítá se přesně jako dosud.
  List<DoseLimitEvent> _guardrailStepsFor(
    BolusSuggestionResponse s,
    _DoseSource active,
  ) {
    final dl = s.doseLimited;
    if (dl == null || dl.events.isEmpty) return const [];
    // Neznámý/starší server: přiřazení je jednoznačné jen tehdy, když
    // existuje jediný zdroj dávky (pak je aktivní záložka i primární).
    // V2c-M: stejné pravidlo sdílí box stropu IOB ([_patriKZalozce]).
    if (!_patriKZalozce(s, active)) return const [];
    // No-op záznamy (from == to) by jen rozředily rozpis nulovým řádkem.
    return dl.events
        .where((e) =>
            e.fromU != null &&
            e.toU != null &&
            (e.toU! - e.fromU!).abs() > 0.049,)
        .toList();
  }

  /// ⭐ OPR-1 bod 5 (NOC-B2-01, B2.1): zásah na pozici [i] stojí v řetězu
  /// PŘED stropem aktivního inzulinu (G2) ⇒ jeho „X → Y U" by prozradilo
  /// mezivýsledek před stropem (číslo bez stropu až po klepnutí „Ukázat
  /// spočtenou dávku").
  static bool predStropemAktivnihoInzulinu(
    List<DoseLimitEvent> kroky,
    int i,
  ) =>
      kroky.skip(i + 1).any((k) => k.guardrail == 'G2_kombiob_limit');

  /// Vysvětlivka pod řádkem pojistky v rozpisu. [skrytCisla] (⭐ OPR-1
  /// bod 5): bez „(X → Y U)", jen důvod (u G4 „o 20 % méně"). Hodnota
  /// řádku (rozdíl) zůstává — rovnice rozpisu musí sedět (NOC-PRESKOCENO
  /// B2-7). // TODO l10n
  static String textPojistkyRadek(
    DoseLimitEvent e, {
    bool skrytCisla = false,
    String jazyk = 'en',
  }) {
    final duvod = _guardrailHints[e.guardrail] ?? 'Pojistka změnila dávku';
    if (skrytCisla || e.fromU == null || e.toU == null) return duvod;
    return '$duvod (${mmolText(e.fromU!, jazyk)} → '
        '${mmolText(e.toU!, jazyk)} U)';
  }

  /// ⭐ OPR-1 bod 7 (NOC-B2-02): upozornění 40 % denní dávky u VEDLEJŠÍ
  /// záložky ([aktivni] = 'icr' / 'midi'). Server ho posílá jen když platí
  /// (`tdd40_warning`); u hlavní záložky ho nese `dose_limited` (box nahoře)
  /// ⇒ tady `null`. ⛔ Jen text — dávku nemění.
  static String? upozorneniTdd40Zalozky(
    BolusSuggestionResponse s,
    String aktivni,
  ) {
    if (_patriKZalozce(
      s,
      aktivni == 'icr' ? _DoseSource.icr : _DoseSource.midi,
    )) {
      return null;
    }
    final zalozka = aktivni == 'icr' ? s.icrSuggestion : s.midiSuggestion;
    final text = zalozka?['tdd40_warning'];
    return text is String && text.trim().isNotEmpty ? text : null;
  }

  /// Znaménko kroku v ROVNICI pod dávkou (beze změny; do rovnice se nulové
  /// kroky nedostanou — filtr `abs() > 0.049`, U15 / B9 B).
  String _formatDelta(double v, String jazyk) =>
      v >= 0 ? '+${mmolText(v, jazyk)}' : mmolText(v, jazyk);

  /// 🎨 U6-F2 (majitel 13. 10. 2026, APK 1.29.0): hodnota ŘÁDKU rozpisu
  /// (korekce, trend, aktivní inzulín, pojistka). Dřív `_formatDelta` ⇒ pro
  /// `-0.0` (záporná nula ze serveru) „+-0.0", pro -0,03 „-0.0". Když se
  /// zaokrouhlená hodnota rovná nule ⇒ „0.0" bez znaménka. Nenulové
  /// hodnoty BEZE ZMĚNY („+1.2" / „-0.8"). ⛔ Jen text — číslo ani výpočet
  /// se nemění.
  /// 🔢 Z5 (28. 10. 2026): [jazyk] jen pro desetinnou čárku; výchozí 'en'
  /// = tečka jako dřív.
  static String textHodnotyRadkuRozpisu(double v, {String jazyk = 'en'}) {
    final t = v.toStringAsFixed(1);
    if (double.parse(t) == 0) return mmolText(0, jazyk);
    final z = mmolText(v, jazyk);
    return v > 0 ? '+$z' : z;
  }

  /// M279b: "Eat carbs instead" UI — IOB too high
  Widget _buildEatCarbs(BuildContext context, BolusCalcEatCarbs state) {
    final theme = Theme.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        // INCIDENT-TICHA-UPRAVA: i cesta „sněz sacharidy" vzniká zásahem do
        // dávky (typicky strop kombIOB, který ji stáhl k nule) — uživatel má
        // vidět, co ji změnilo, ne jen výsledek.
        if (state.suggestion.doseLimited?.changed == true)
          _doseChangedBox(context, state.suggestion.doseLimited!,
            jazyk: _jazyk(context),
          ),
        // Warning box
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            // Sprint 6 FIX-3: stronger orange bg + dark text (was orange-on-orange)
            color: SemanticColors.davkaUpravaStropem.withValues(alpha: 0.25),
            border: Border.all(color: SemanticColors.davkaUpravaStropem.shade700),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            children: [
              const Text('\u26A0\uFE0F', style: TextStyle(fontSize: 28)),
              const SizedBox(height: 8),
              Text(
                'Vysok\u00FD aktivn\u00ED inzul\u00EDn',
                style: theme.textTheme.titleSmall?.copyWith(
                  color: theme.colorScheme.onSurface,
                  fontWeight: FontWeight.bold,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                // M25 / Q8 C: z glukometru trend neznáme.
                state.zGlukometru
                    ? _l10n(context).mealNoDataGlucometerLine(
                        mmolUi(context, state.currentIob),
                        mmolUi(context, state.currentCgm),
                      )
                    : 'IOB: ${mmolUi(context, state.currentIob)} U\n'
                        'CGM: ${mmolUi(context, state.currentCgm)} mmol/L',
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 13,
                  color: theme.colorScheme.onSurface,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
        // ⭐ D-5 (28. 10. 2026): i tady (ruční dávkování bez návrhu) říct,
        // že IOB může být vyšší — pero neznámé velikosti / karanténa O-6.
        // ⛔ Jen text — IOB ani výpočet se nemění.
        const PenUnknownIobWarning(),
        const KarantenaDavkyIobVarovani(),
        // ⭐ NEW10 (V2c-M): ISF je vidět i u výzvy k jídlu (server ho posílá
        // i tady) — korekce na glykémii je součástí „záporné potřeby".
        if (state.suggestion.isfEvidence?.popis != null)
          Padding(
            key: const Key('bolus_isf_evidence'),
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              textIsfNaKarte(
                state.suggestion.isfEvidence!,
                l10n: _l10n(context),
              ),
              textAlign: TextAlign.center,
              style: theme.textTheme.bodyMedium?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        const SizedBox(height: 12),
        // Carbs recommendation
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            // Sprint 6 FIX-3: stronger green bg + dark text (was green-on-green)
            color: SemanticColors.davkaSnezSacharidy.withValues(alpha: 0.20),
            border: Border.all(color: SemanticColors.davkaSnezSacharidy.shade700),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            children: [
              const Text('\uD83C\uDF6C', style: TextStyle(fontSize: 24)),
              const SizedBox(height: 6),
              Text(
                'Sn\u011Bzte ~${state.recommendedCarbsG}g sacharid\u016F',
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                state.reason,
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 12,
                  color: theme.colorScheme.onSurface,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Text(
          '\u26A0\uFE0F Konzultujte s l\u00E9ka\u0159em',
          style: TextStyle(
            fontSize: 10,
            color: theme.colorScheme.onSurface.withValues(alpha: 0.75),
          ),
        ),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zru\u0161it'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                onPressed: () {
                  Navigator.pop(context);
                  onConfirm(0); // 0 dose — eating carbs instead
                },
                icon: const Icon(Icons.restaurant),
                label: const Text('J\u00EDst bez inzul\u00EDnu'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  /// M25 / Q8 C (audit 2026-09-25): čerstvé CGM a glukometr se výrazně liší
  /// (≥ 2 mmol/l) nebo glukometr ukazuje < 3,9 ⇒ ukázat OBĚ hodnoty a nechat
  /// vybrat. ⛔ Bez volby žádná dávka.
  Widget _buildGlukometrKonflikt(
    BuildContext context,
    BolusCalcGlukometrKonflikt state,
  ) {
    final theme = Theme.of(context);
    final cubit = context.read<BolusCalculatorCubit>();
    final cgm = mmolUi(context, state.cgmHodnota);
    final glu = mmolUi(context, state.glukometrHodnota);
    return Column(
      key: const Key('bolus_glukometr_konflikt'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: SemanticColors.davkaKonfliktGlukometru.withValues(alpha: 0.25),
            border: Border.all(color: SemanticColors.davkaKonfliktGlukometru.shade700),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            children: [
              const Text('⚠️', style: TextStyle(fontSize: 28)),
              const SizedBox(height: 8),
              Text(
                _l10n(context).mealConflictTitle,
                style: theme.textTheme.titleSmall?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                _l10n(context).mealConflictValues(
                  cgm,
                  _hhmm(state.cgmCas),
                  glu,
                  _hhmm(state.glukometrCas),
                ),
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 14,
                  color: theme.colorScheme.onSurface,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                _l10n(context).mealConflictChoose,
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 12,
                  color: theme.colorScheme.onSurface,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _infoRow(
          '⚡',
          'IOB: ${mmolUi(context, state.currentIob)} U',
        ),
        // ⭐ MD-6 (29. 10. 2026): i ve volbě CGM × glukometr říct, že IOB
        // může být vyšší — pero neznámé velikosti / karanténa O-6 (jako
        // ostatní stavy). ⛔ Jen text — IOB ani výpočet se nemění.
        const PenUnknownIobWarning(),
        const KarantenaDavkyIobVarovani(),
        const SizedBox(height: 12),
        FilledButton(
          key: const Key('bolus_konflikt_glukometr'),
          onPressed: () =>
              cubit.vybratGlykemii(BolusGlykemieZdroj.glukometr),
          child: Text(
            _l10n(context).mealConflictUseGlucometer(glu),
          ),
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          key: const Key('bolus_konflikt_cgm'),
          onPressed: () => cubit.vybratGlykemii(BolusGlykemieZdroj.cgm),
          child: Text(_l10n(context).mealConflictUseCgm(cgm)),
        ),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zrušit'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: TextButton.icon(
                onPressed: () {
                  Navigator.pop(context);
                  // Uloží jídlo bez dávky; inzulín řeší ručně.
                  onConfirm(0);
                },
                icon: const Icon(Icons.restaurant),
                label: const Text('Zaznamenat jídlo bez dávky'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  /// A1 (audit 2026-07): CGM není čerstvá / chybí → NEDÁVÁME dávku.
  /// Prominentní výzva změřit glykémii. Uživatel může jídlo uložit bez
  /// dávky (inzulín pak řeší ručně / NFC perem po změření).
  Widget _buildStaleCgm(BuildContext context, BolusCalcStaleCgm state) {
    final theme = Theme.of(context);
    final hasReading = state.lastCgmValue != null;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            // Sprint-6 kontrast pattern: silnější oranžové pozadí + tmavý text.
            color: SemanticColors.davkaStareCgm.withValues(alpha: 0.25),
            border: Border.all(color: SemanticColors.davkaStareCgm.shade700),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            children: [
              const Text('⚠️', style: TextStyle(fontSize: 28)),
              const SizedBox(height: 8),
              Text(
                'Není aktuální CGM',
                style: theme.textTheme.titleSmall?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                // M25 / Q8 C: ruční měření z posledních 15 min se použije.
                _l10n(context).mealNoGlucoseMeasure,
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 13,
                  color: theme.colorScheme.onSurface,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                hasReading
                    ? 'Poslední CGM: '
                        '${mmolUi(context, state.lastCgmValue!)} mmol/L'
                        '${state.lastReadingAgeMinutes != null ? ' (před ${state.lastReadingAgeMinutes} min)' : ''}'
                    : 'Zatím nemáme žádné CGM čtení.',
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 12,
                  color: theme.colorScheme.onSurface,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _infoRow(
          '⚡',
          'IOB: ${mmolUi(context, state.currentIob)} U',
        ),
        // ⭐ D-5 (28. 10. 2026): i tady (ruční dávkování bez návrhu) říct,
        // že IOB může být vyšší — pero neznámé velikosti / karanténa O-6.
        // ⛔ Jen text — IOB ani výpočet se nemění.
        const PenUnknownIobWarning(),
        const KarantenaDavkyIobVarovani(),
        // 2026-07 (UX): i bez čerstvé CGM (a tedy bez návrhu dávky) ukaž
        // historii výskytů tohoto jídla — nemusíš kvůli ní do deníku.
        _inlineHistorySection(),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zrušit'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                onPressed: () {
                  Navigator.pop(context);
                  // Uloží jídlo bez dávky; inzulín řeší ručně po změření.
                  onConfirm(0);
                },
                icon: const Icon(Icons.restaurant),
                label: const Text('Zaznamenat jídlo bez dávky'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  /// GB-001 (2026-07): server si není jistý, že vidí všechny nedávné dávky
  /// (nesynchronizovaný inzulin nad prahem) → NEUKAZUJEME žádné číslo ani
  /// doporučené sacharidy (zrcadlo [_buildStaleCgm]). Uživatel má sladit data
  /// (připojení + sync) a spočítat návrh znovu; jídlo lze uložit bez dávky.
  Widget _buildIobUnsynced(BuildContext context, BolusCalcIobUnsynced state) {
    final theme = Theme.of(context);
    final unsyncedInfo = state.unsyncedDoseCount > 0
        ? '\nČeká na sync: ${state.unsyncedDoseCount}× dávka '
            '(~${mmolUi(context, state.unsyncedIob)} U aktivního inzulinu).'
        : '';
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            // Sprint-6 kontrast pattern: silnější oranžové pozadí + tmavý text.
            color: SemanticColors.davkaIobNesynchronizovany.withValues(alpha: 0.25),
            border: Border.all(color: SemanticColors.davkaIobNesynchronizovany.shade700),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            children: [
              const Text('⚠️', style: TextStyle(fontSize: 28)),
              const SizedBox(height: 8),
              Text(
                'Dávky nejsou sladěné se serverem',
                style: theme.textTheme.titleSmall?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                state.reason ??
                    'Právě píchnutý inzulin možná ještě není na serveru — '
                        'bez sladění dávek vám dávku nedoporučíme.',
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 13,
                  color: theme.colorScheme.onSurface,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                'Připojte se k internetu, počkejte na synchronizaci '
                'a spočítejte návrh znovu.$unsyncedInfo',
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 12,
                  color: theme.colorScheme.onSurface,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _infoRow(
          '⚡',
          'IOB (včetně nesynchronizovaných): '
              '${mmolUi(context, state.currentIob)} U',
        ),
        // ⭐ D-5 (28. 10. 2026): i tady (ruční dávkování bez návrhu) říct,
        // že IOB může být vyšší — pero neznámé velikosti / karanténa O-6.
        // ⛔ Jen text — IOB ani výpočet se nemění.
        const PenUnknownIobWarning(),
        const KarantenaDavkyIobVarovani(),
        _inlineHistorySection(),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zrušit'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                onPressed: () {
                  Navigator.pop(context);
                  // Uloží jídlo bez dávky; inzulín řeší ručně po sladění.
                  onConfirm(0);
                },
                icon: const Icon(Icons.restaurant),
                label: const Text('Zaznamenat jídlo bez dávky'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  /// 2026-08-31: \u201EPRO\u010C SE D\u00C1VKA NEPO\u010C\u00CDT\u00C1" \u2014 d\u0159\u00EDv tu bylo jen hol\u00E9
  /// \u201ENedostatek dat.", tak\u017Ee nov\u00FD u\u017Eivatel netu\u0161il, \u017Ee mu sta\u010D\u00ED opsat ICR/ISF
  /// od diabetolo\u017Eky do pacientsk\u00E9ho profilu. Server te\u010F pos\u00EDl\u00E1 vysv\u011Btlen\u00ED
  /// (`message`) i strojov\u00FD seznam (`missing_inputs`), podle kter\u00E9ho tady
  /// nab\u00EDdneme rovnou spr\u00E1vnou akci. \u26D4 Na v\u00FDpo\u010Det d\u00E1vky to nem\u00E1 vliv.
  Widget _buildNoData(BuildContext context, BolusCalcNoData state) {
    final theme = Theme.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: SemanticColors.davkaBezDat.withValues(alpha: 0.05),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            children: [
              const Text('\u2139\uFE0F', style: TextStyle(fontSize: 28)),
              const SizedBox(height: 8),
              Text(
                'D\u00E1vku zat\u00EDm nespo\u010D\u00EDt\u00E1m',
                textAlign: TextAlign.center,
                style: theme.textTheme.titleSmall
                    ?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 8),
              Text(
                state.message,
                key: const Key('bolus_no_data_message'),
                textAlign: TextAlign.center,
                style: theme.textTheme.bodyMedium,
              ),
            ],
          ),
        ),
        // \u2B50 U2-1 C: pro\u010D se \u201EZ historie" nenab\u00EDz\u00ED (DK11). Jen text.
        ..._historieDuvodBox(
          context,
          zapocteno: state.midiCount,
          poslano: state.historieNabidkaPoslana,
          h: state.historieNabidka,
          nahore: 12,
        ),
        // Konkr\u00E9tn\u00ED seznam \u201Eco doplnit" + tla\u010D\u00EDtko do profilu. Ukazuje se jen
        // tehdy, kdy\u017E server \u0159ekl, co chyb\u00ED (star\u0161\u00ED backend \u2192 jen text v\u00FD\u0161e).
        if (state.missingInputs.isNotEmpty) ...[
          const SizedBox(height: 12),
          _MissingInputsBox(state: state),
        ],
        const SizedBox(height: 12),
        _infoRow(
          '\u26A1',
          'CGM: ${mmolUi(context, state.currentCgm)} mmol/L  '
          'IOB: ${mmolUi(context, state.currentIob)} U',
        ),
        // ⭐ D-5 (28. 10. 2026): i tady (ruční dávkování bez návrhu) říct,
        // že IOB může být vyšší — pero neznámé velikosti / karanténa O-6.
        // ⛔ Jen text — IOB ani výpočet se nemění.
        const PenUnknownIobWarning(),
        const KarantenaDavkyIobVarovani(),
        // 2026-07 (UX): i bez n\u00e1vrhu uka\u017e historii v\u00fdskyt\u016f tohoto j\u00eddla.
        _inlineHistorySection(),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zru\u0161it'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                onPressed: () {
                  Navigator.pop(context);
                  onConfirm(0); // User will enter dose manually
                },
                icon: const Icon(Icons.restaurant),
                label: const Text('Zaznamenat j\u00EDdlo'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  // AUDIT-FIX 2026-06 v2: p\u0159i chyb\u011B serveru/s\u00EDt\u011B \u0161lo d\u0159\u00EDve jen \u201EZav\u0159\u00EDt" \u2192
  // j\u00EDdlo se v\u016Fbec neulo\u017Eilo (audit \u00A74.2 \u201Enejde zadat j\u00EDdlo p\u0159i v\u00FDpadku").
  // Lok\u00E1ln\u00ED ulo\u017Een\u00ED je offline-first a na serveru nez\u00E1vis\u00ED \u2014 nab\u00EDdneme ho.
  Widget _buildError(BuildContext context, BolusCalcError state) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context),
        const Divider(),
        Padding(
          padding: const EdgeInsets.all(16),
          child: Text(
            state.message,
            style: const TextStyle(color: SemanticColors.davkaChyba),
          ),
        ),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () {
                  Navigator.pop(context);
                  onCancel();
                },
                child: const Text('Zru\u0161it'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                onPressed: () {
                  // Messenger P\u0158ED pop \u2014 context sheetu po zav\u0159en\u00ED zanik\u00E1.
                  final messenger = ScaffoldMessenger.of(context);
                  final ulozenoOffline = _l10n(context).mealSavedOffline;
                  Navigator.pop(context);
                  onConfirm(0); // ulo\u017E\u00ED j\u00EDdlo lok\u00E1ln\u011B, bez doporu\u010Den\u00ED
                  messenger.showSnackBar(SnackBar(
                    content: Text(ulozenoOffline),
                    backgroundColor: SemanticColors.snackOffline,
                    duration: const Duration(seconds: 4),
                  ),);
                },
                icon: const Icon(Icons.restaurant),
                label: const Text('Ulo\u017Eit j\u00EDdlo i tak'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  // ─── Helpers ──────────────────

  Widget _header(BuildContext context) {
    final radek = Row(
      children: [
        const Text('\uD83C\uDF55', style: TextStyle(fontSize: 24)),
        const SizedBox(width: 8),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                mealName,
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.bold,
                ),
              ),
              Text(
                // Sprint 8 P5: show actual unit ("100.0 g") instead of always "porce"
                // 🔢 N10: desetinná čárka podle jazyka (jen zobrazení).
                '${mmolUi(context, portions)} $portionUnit',
                // 🌗 RUN8 B9: šedá #9E9E9E je na světlé ploše 2,7 : 1 ⇒ ve
                // světlém režimu tlumený text tématu (tmavý beze změny).
                style: TextStyle(
                  fontSize: 12,
                  color: context.gb.isDark ? SemanticColors.davkaPorceSedaTmavy : context.gb.text3,
                ),
              ),
            ],
          ),
        ),
      ],
    );
    if (!_usdaVlaknina && !sacharidyOdhadAi) return radek;
    // ⭐ NUT01 / D005 (V2b-M2): hlavička je ve VŠECH stavech karty, takže
    // upozornění je vidět u návrhu dávky, u „sněz sacharidy" i u „bez dat".
    // 🍽️ U8-1 / R3: stejně i původ sacharidů z AI.
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        radek,
        if (sacharidyOdhadAi) ...[
          const SizedBox(height: 6),
          const SacharidyOdhadAiRadek(key: Key('bolus_sacharidy_odhad_ai')),
        ],
        if (_usdaVlaknina) ...[
          const SizedBox(height: 8),
          const UsdaVlakninaBox(key: Key('bolus_usda_vlaknina')),
        ],
      ],
    );
  }

  Widget _infoRow(String emoji, String text) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          if (emoji.isNotEmpty) ...[
            Text(emoji, style: const TextStyle(fontSize: 14)),
            const SizedBox(width: 6),
          ],
          Expanded(
            child: Text(text, style: const TextStyle(fontSize: 13)),
          ),
        ],
      ),
    );
  }

  /// Sprint 8 P3: Section header inside the breakdown card.
  Widget _sectionHeader(BuildContext context, String label) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 4, bottom: 4),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 13,
          fontWeight: FontWeight.w700,
          color: theme.colorScheme.onSurface,
        ),
      ),
    );
  }

  String _trendIcon(String trend) {
    return switch (trend) {
      'rising' => '\u2197\uFE0F',
      'falling' => '\u2198\uFE0F',
      _ => '\u2192',
    };
  }

  /// H5 (2026-06): tla\u010D\u00EDtko \u201EHistorick\u00E9 v\u00FDskyty" \u2192 otev\u0159e swipeovateln\u00FD
  /// carousel posledn\u00EDch ~5 v\u00FDskyt\u016F tohoto j\u00EDdla.
  Widget _historyButton(BuildContext context) {
    return OutlinedButton.icon(
      onPressed: () {
        Navigator.push(
          context,
          MaterialPageRoute<void>(
            builder: (_) => MealHistoryCarouselPage(
              mealName: mealName,
              localMealId: localMealId,
              serverMealId: mealId > 0 ? mealId : null,
              vynechatLocalUuid: mealEventLocalUuid, // F1-3
            ),
          ),
        );
      },
      icon: const Icon(Icons.history, size: 18),
      label: Text(_l10n(context).mealHistoryOccurrencesButton),
      style: OutlinedButton.styleFrom(
        padding: const EdgeInsets.symmetric(vertical: 8),
      ),
    );
  }

  /// 2026-07 (UX): historie v\u00FDskyt\u016F TOHOTO j\u00EDdla vlo\u017Een\u00E1 p\u0159\u00EDmo do karty.
  /// Pou\u017E\u00EDv\u00E1 se ve stavech, kdy kalkula\u010Dka NED\u00C1 terapeutick\u00FD n\u00E1vrh (m\u00E1lo
  /// v\u00FDskyt\u016F / nen\u00ED \u010Derstv\u00E1 CGM / nedostatek dat) \u2014 historie je ODD\u011ALEN\u00C1 od
  /// dostupnosti n\u00E1vrhu, tak\u017Ee u\u017Eivatel vid\u00ED minul\u00E9 v\u00FDskyty hned tady a nemus\u00ED
  /// kv\u016Fli nim do den\u00EDku.
  Widget _inlineHistorySection() {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Divider(height: 24),
        _InlineMealHistory(
          localMealId: localMealId,
          serverMealId: mealId > 0 ? mealId : null,
          mealName: mealName,
          // ⭐ F1-3: právě zapsané jídlo není „dřívější výskyt".
          vynechatLocalUuid: mealEventLocalUuid,
        ),
      ],
    );
  }
}

/// Sprint 15 FIX-5: which source powers the currently visible breakdown.
enum _DoseSource { midi, icr }

/// 🍽️ U8-1 / R3: řádek „🍽️ Sacharidy: odhad AI, potvrzeno vámi" v hlavičce
/// karty dávky. Jen text — ⛔ číslo ani výpočet nemění.
class SacharidyOdhadAiRadek extends StatelessWidget {
  const SacharidyOdhadAiRadek({super.key});

  @override
  Widget build(BuildContext context) {
    return Text(
      _l10n(context).u8CarbsAiConfirmed,
      style: TextStyle(
        fontSize: 13,
        fontWeight: FontWeight.w600,
        // Jako tlačítko rozpisu (U6-F2): na měděné kartě je čitelné jen
        // onPrimaryContainer (onSurface by mělo kontrast ~2,4 : 1).
        color: Theme.of(context).colorScheme.onPrimaryContainer,
      ),
    );
  }
}

/// ⭐ NUT01 / D005 (V2b-M2): výrazné žluté upozornění „sacharidy včetně
/// vlákniny (USDA)". Sdílí ho karta potraviny (`NutritionCard`) i karta
/// návrhu dávky. Jen text — ⛔ nic nepotvrzuje, ⛔ nemění číslo.
class UsdaVlakninaBox extends StatelessWidget {
  const UsdaVlakninaBox({super.key, this.text});

  /// Text upozornění (V2b-Z2: `PublicFood.carbsNote` ze serveru). `null`
  /// nebo prázdný ⇒ [kUsdaVlakninaText].
  final String? text;

  @override
  Widget build(BuildContext context) {
    final vlastni = text?.trim();
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: SemanticColors.usdaVlaknina.withValues(alpha: 0.30),
        border: Border.all(color: SemanticColors.usdaVlaknina.shade700, width: 1.5),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('\u26A0\uFE0F', style: TextStyle(fontSize: 18)),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              (vlastni == null || vlastni.isEmpty)
                  ? _l10n(context).mealUsdaFiberText
                  : vlastni,
              style: TextStyle(
                fontSize: 13,
                color: Theme.of(context).colorScheme.onSurface,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// ⭐ C02 / K5-3 (V2b-M2): drží volbu záložky, kterou uživatel ťukl.
/// Bez ní by se aktivní záložka odvozovala jen z čísla dávky a při shodě
/// čísel obou záložek by vyhrála vždy historie.
class _VolbaZalozky extends StatefulWidget {
  const _VolbaZalozky({super.key, required this.builder});

  final Widget Function(
    BuildContext context,
    _DoseSource? zvoleno,
    void Function(_DoseSource zdroj) zvol,
  ) builder;

  @override
  State<_VolbaZalozky> createState() => _VolbaZalozkyState();
}

class _VolbaZalozkyState extends State<_VolbaZalozky> {
  _DoseSource? _zvoleno;

  void _zvol(_DoseSource zdroj) {
    if (!mounted) return;
    setState(() => _zvoleno = zdroj);
  }

  @override
  Widget build(BuildContext context) =>
      widget.builder(context, _zvoleno, _zvol);
}

/// 🧮 U6-7 (majitel 13. 10. 2026): drží, jestli je rozpis výpočtu na téhle
/// kartě rozbalený. Výchozí stav = volba v Nastavení
/// ([RozpisVypoctuStore.zobrazitAutomaticky], výchozí sbaleno) přečtená při
/// otevření karty. Klepnutí na „Zobrazit / Skrýt výpočet" mění jen TUHLE
/// kartu (⛔ ne nastavení) a vydrží i přepočet návrhu, dokud je karta
/// otevřená. ⛔ Jen zobrazení — dávku, čísla ani varování nemění.
class _RozpisPrepinac extends StatefulWidget {
  const _RozpisPrepinac({super.key, required this.builder});

  final Widget Function(
    BuildContext context,
    bool rozbaleno,
    VoidCallback prepnout,
  ) builder;

  @override
  State<_RozpisPrepinac> createState() => _RozpisPrepinacState();
}

class _RozpisPrepinacState extends State<_RozpisPrepinac> {
  late bool _rozbaleno = RozpisVypoctuStore.zobrazitAutomaticky.value;

  void _prepnout() {
    if (!mounted) return;
    setState(() => _rozbaleno = !_rozbaleno);
  }

  @override
  Widget build(BuildContext context) =>
      widget.builder(context, _rozbaleno, _prepnout);
}

/// H5 (2026-06): SWIPEOVATELN\u00DD carousel posledn\u00EDch ~5 v\u00FDskyt\u016F jednoho j\u00EDdla.
///
/// Otev\u00EDr\u00E1 se z karty bolus doporu\u010Den\u00ED (\u010C\u00C1ST 3). Ka\u017Ed\u00E1 str\u00E1nka = jeden v\u00FDskyt
/// vykreslen\u00FD sd\u00EDlen\u00FDm widgetem [MealOccurrenceView] (CGM k\u0159ivka 1 h p\u0159ed \u2192
/// 4 h po, sacharidy, p\u00EDchnut\u00E9 d\u00E1vky). V\u00FDskyty se hledaj\u00ED v meal_events dle
/// `mealNameSnapshot` (shoda s n\u00E1zvem j\u00EDdla) \u2014 nesah\u00E1me do DAO/DB sch\u00E9matu.
class MealHistoryCarouselPage extends StatefulWidget {
  const MealHistoryCarouselPage({
    super.key,
    required this.mealName,
    required this.localMealId,
    required this.serverMealId,
    this.maxOccurrences = 5,
    this.vynechatLocalUuid,
  });

  final String mealName;

  /// ⭐ U2-3: lokální PK / serverové id jídla pro [jeVyskytemJidla].
  final int? localMealId;
  final int? serverMealId;
  final int maxOccurrences;

  /// ⭐ F1-3: `local_uuid` právě zapsaného jídla (není „dřívější výskyt").
  final String? vynechatLocalUuid;

  @override
  State<MealHistoryCarouselPage> createState() =>
      _MealHistoryCarouselPageState();
}

class _MealHistoryCarouselPageState extends State<MealHistoryCarouselPage> {
  final _controller = PageController();
  late Future<List<VyskytJidla>> _future;
  int _page = 0;

  bool get _maLokalniJidlo =>
      widget.localMealId != null && widget.localMealId! > 0;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<List<VyskytJidla>> _load() async {
    final dao = GetIt.instance<AppDatabase>().mealEventDao;
    final recent = await dao.getRecent(limit: 500);
    // ⭐ U2-3: výskyty podle id jedním pravidlem; ⭐ F1-3: pak stejný název
    // se štítkem „podle názvu" (i potraviny ze skeneru / databáze).
    final list = vyskytyJidlaVcetneNazvu(
      recent,
      localMealId: widget.localMealId,
      serverMealId: widget.serverMealId,
      nazevJidla: widget.mealName,
      vynechatLocalUuid: widget.vynechatLocalUuid,
    );
    return list.take(widget.maxOccurrences).toList();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.mealName),
      ),
      body: FutureBuilder<List<VyskytJidla>>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const Center(child: CircularProgressIndicator());
          }
          final occ = snap.data ?? const <VyskytJidla>[];
          // ⭐ F1-3 / DK11: bez lokální položky a bez shody názvem ⛔
          // netvrdit „žádné výskyty" — říct proč (U2-3).
          if (occ.isEmpty && !_maLokalniJidlo) {
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  _l10n(context).historieJidlaNedostupna,
                  key: const Key('historie_jidla_nedostupna'),
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodyMedium,
                ),
              ),
            );
          }
          if (occ.isEmpty) {
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  _l10n(context).mealNoHistoryOccurrences,
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodyMedium,
                ),
              ),
            );
          }
          return Column(
            children: [
              // Indik\u00E1tor pozice + datum aktu\u00E1ln\u00ED str\u00E1nky.
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Flexible(
                      child: Text(
                        _occurrenceLabel(occ[_page].zaznam),
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    // ⭐ F1-3: shoda jen podle názvu je vidět i v carouselu.
                    if (occ[_page].jenPodleNazvu)
                      _StitekPodleNazvu(
                        text: _l10n(context).historieJidlaPodleNazvu,
                      ),
                    Text(
                      '${_page + 1} / ${occ.length}',
                      style: theme.textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
              // Te\u010Dky.
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: List.generate(
                    occ.length,
                    (i) => Container(
                      width: 7,
                      height: 7,
                      margin: const EdgeInsets.symmetric(horizontal: 3),
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: i == _page
                            ? theme.colorScheme.primary
                            : theme.colorScheme.onSurface
                                .withValues(alpha: 0.25),
                      ),
                    ),
                  ),
                ),
              ),
              Expanded(
                child: PageView.builder(
                  controller: _controller,
                  itemCount: occ.length,
                  onPageChanged: (i) => setState(() => _page = i),
                  itemBuilder: (context, i) {
                    return MealOccurrenceView(
                      key: ValueKey(occ[i].zaznam.localId),
                      occurrence: occ[i].zaznam,
                    );
                  },
                ),
              ),
            ],
          );
        },
      ),
    );
  }

  String _occurrenceLabel(MealEventRow e) {
    final t = e.eventTime.isUtc ? e.eventTime.toLocal() : e.eventTime;
    final dateStr = '${t.day}.${t.month}.${t.year}';
    final timeStr =
        '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
    return '$dateStr  $timeStr';
  }
}

/// 2026-07 (UX): KOMPAKTNÍ inline historie výskytů jednoho jídla.
///
/// Vkládá se do bolus karty (viz [MealInsightCard._inlineHistorySection]) ve
/// stavech, kdy kalkulačka NEDÁ terapeutický návrh. Zobrazí posledních pár
/// výskytů (datum/čas/porce) — klik na řádek otevře plný [MealOccurrencePage]
/// (CGM + IOB + všechny události v okně), tlačítko dole otevře swipeovatelný
/// [MealHistoryCarouselPage]. Historie je tak dostupná i bez návrhu, aniž by
/// uživatel musel do deníku.
///
/// Data jsou lokální (meal_events dle mealId, fallback dle názvu) — žádná síť,
/// žádná změna schématu.
class _InlineMealHistory extends StatefulWidget {
  const _InlineMealHistory({
    required this.localMealId,
    required this.serverMealId,
    required this.mealName,
    this.vynechatLocalUuid,
  });

  /// ⭐ U2-3: LOKÁLNÍ PK jídla (porovnává se s `meal_events.meal_id`);
  /// `null` ⇒ jen shoda podle názvu (⭐ F1-3); když ani ta nic nenajde,
  /// karta řekne proč.
  final int? localMealId;

  /// Serverové id (jen pro záporné značky / staré řádky), `null` = nemá.
  final int? serverMealId;
  final String mealName;

  /// ⭐ F1-3: `local_uuid` právě zapsaného jídla (není „dřívější výskyt").
  final String? vynechatLocalUuid;

  /// Kolik výskytů se vejde do kompaktní inline karty. Dřív volitelný
  /// parametr, který žádné volání nikdy nepředalo — hodnota se nemění.
  final int maxRows = 3;

  @override
  State<_InlineMealHistory> createState() => _InlineMealHistoryState();
}

class _InlineMealHistoryState extends State<_InlineMealHistory> {
  late Future<List<VyskytJidla>> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  bool get _maLokalniJidlo =>
      widget.localMealId != null && widget.localMealId! > 0;

  /// Výskyty TOHOTO jídla podle [jeVyskytemJidla] (⭐ U2-3: dřív se tu
  /// porovnávalo SERVEROVÉ id s lokálním PK a bral se i každý stejný název)
  /// a ⭐ F1-3 za nimi záznamy se stejným názvem se štítkem „podle názvu"
  /// (i potraviny ze skeneru / databáze bez lokální položky).
  /// Nesaháme do DAO/DB schématu.
  Future<List<VyskytJidla>> _load() async {
    final dao = GetIt.instance<AppDatabase>().mealEventDao;
    final recent = await dao.getRecent(limit: 500);
    return vyskytyJidlaVcetneNazvu(
      recent,
      localMealId: widget.localMealId,
      serverMealId: widget.serverMealId,
      nazevJidla: widget.mealName,
      vynechatLocalUuid: widget.vynechatLocalUuid,
    );
  }

  Widget _nadpis(BuildContext context, ThemeData theme, {int? pocet}) => Row(
        children: [
          const Icon(Icons.history, size: 18),
          const SizedBox(width: 6),
          Text(
            _l10n(context).mealHistoryOfThisMeal,
            style: theme.textTheme.titleSmall?.copyWith(
              fontWeight: FontWeight.bold,
            ),
          ),
          const SizedBox(width: 6),
          if (pocet != null && pocet > 0)
            Text(
              '($pocet×)',
              style: theme.textTheme.bodySmall,
            ),
        ],
      );

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l = _l10n(context);
    return FutureBuilder<List<VyskytJidla>>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: Center(
              child: SizedBox(
                width: 20,
                height: 20,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
            ),
          );
        }
        final occ = snap.data ?? const <VyskytJidla>[];
        if (occ.isEmpty && !_maLokalniJidlo) {
          // ⭐ U2-3 / DK11: sekce nezmizí potichu a ⛔ netvrdí „žádné
          // výskyty" — bez lokální položky a bez shody názvem řekne proč.
          return Column(
            key: const Key('historie_jidla_nedostupna'),
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _nadpis(context, theme),
              const SizedBox(height: 4),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  l.historieJidlaNedostupna,
                  style: theme.textTheme.bodySmall,
                ),
              ),
            ],
          );
        }
        final zobrazene = occ.take(widget.maxRows).toList();
        return Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _nadpis(context, theme, pocet: occ.length),
            const SizedBox(height: 4),
            if (occ.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  _l10n(context).mealNoOccurrencesYet,
                  style: theme.textTheme.bodySmall,
                ),
              )
            else ...[
              for (final v in zobrazene) _row(context, v),
              // ⭐ F1-3: vysvětlení štítku, když je nějaký řádek „podle názvu".
              if (occ.any((v) => v.jenPodleNazvu))
                Padding(
                  key: const Key('historie_jidla_podle_nazvu_vysvetleni'),
                  padding: const EdgeInsets.only(top: 2, bottom: 4),
                  child: Text(
                    l.historieJidlaPodleNazvuVysvetleni,
                    style: theme.textTheme.bodySmall,
                  ),
                ),
              const SizedBox(height: 4),
              // Plný swipeovatelný carousel (CGM + IOB + všechny události).
              OutlinedButton.icon(
                onPressed: () {
                  Navigator.push(
                    context,
                    MaterialPageRoute<void>(
                      builder: (_) =>
                          MealHistoryCarouselPage(
                        mealName: widget.mealName,
                        localMealId: widget.localMealId,
                        serverMealId: widget.serverMealId,
                        vynechatLocalUuid: widget.vynechatLocalUuid,
                      ),
                    ),
                  );
                },
                icon: const Icon(Icons.timeline, size: 18),
                label: Text(
                  occ.length > widget.maxRows
                      ? _l10n(context).mealShowAllWithChart('${occ.length}')
                      : _l10n(context).mealShowWithChart,
                ),
                style: OutlinedButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                ),
              ),
            ],
          ],
        );
      },
    );
  }

  Widget _row(BuildContext context, VyskytJidla v) {
    final e = v.zaznam;
    final theme = Theme.of(context);
    final t = e.eventTime.isUtc ? e.eventTime.toLocal() : e.eventTime;
    final dateStr = '${t.day}.${t.month}.${t.year}';
    final timeStr =
        '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
    return InkWell(
      onTap: () {
        Navigator.push(
          context,
          MaterialPageRoute<void>(
            builder: (_) => MealOccurrencePage(occurrence: e),
          ),
        );
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(
          children: [
            const Icon(Icons.schedule, size: 16),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                '$dateStr  $timeStr  ·  '
                '${desetinnaCarkaVTextuUi(context, '${e.portionValue}')} '
                '${e.portionUnit}',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodyMedium,
              ),
            ),
            // ⭐ F1-3: shoda jen podle názvu ⇒ štítek (podle id bez štítku).
            if (v.jenPodleNazvu)
              _StitekPodleNazvu(text: _l10n(context).historieJidlaPodleNazvu),
            const Icon(Icons.chevron_right, size: 18),
          ],
        ),
      ),
    );
  }
}

/// ⭐ F1-3 (7. 10. 2026): štítek „podle názvu" u výskytu, který se k jídlu
/// přiřadil JEN shodou názvu (ne podle id). Barva z tématu (F1-1 / F1-6).
class _StitekPodleNazvu extends StatelessWidget {
  const _StitekPodleNazvu({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Container(
      key: const Key('stitek_podle_nazvu'),
      margin: const EdgeInsets.symmetric(horizontal: 6),
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: cs.secondaryContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        text,
        style: TextStyle(fontSize: 11, color: cs.onSecondaryContainer),
      ),
    );
  }
}

/// 2026-08-31: box „CO DOPLNIT, ABY SE DÁVKA POČÍTALA".
///
/// Vzniklo z otázky před prvním cizím testerem: podmínka kalkulačky je
/// **ICR (+ sacharidy) NEBO 3 úspěšné protokoly jídla** — stačí jedno z toho.
/// Nový uživatel ale ani jedno nemá a dřív viděl jen „Nedostatek dat.", takže
/// se nedozvěděl, že mu stačí opsat hodnoty od diabetoložky do profilu.
///
/// ⛔ Widget je čistě informativní: nic nepočítá, nic neposílá, jen převádí
/// serverový seznam `missing_inputs` na srozumitelné odrážky a odkaz do
/// pacientského profilu.
class _MissingInputsBox extends StatelessWidget {
  const _MissingInputsBox({required this.state});

  final BolusCalcNoData state;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final items = <(String, String)>[
      if (state.needsIcr)
        (
          'ICR — poměr inzulín:sacharidy',
          'Kolik gramů sacharidů pokryje 1 jednotka inzulínu. Máte ho od své '
              'diabetoložky — stačí ho opsat do pacientského profilu a dávku '
              'spočítám i bez historie jídel.',
        ),
      if (state.needsIsf)
        (
          'ISF — citlivost na inzulín',
          'O kolik mmol/L vás sníží 1 jednotka. Bez něj nepřidávám ke '
              'kalkulaci korekci na aktuální glykémii.',
        ),
      if (state.needsCarbs)
        (
          'Sacharidy u jídla',
          'Doplňte gramáž sacharidů u této položky v katalogu jídel.',
        ),
      if (state.missingInputs.contains('meal_history'))
        (
          'Historie tohoto jídla',
          'Po 3 úspěšných záznamech tohoto jídla se dávka začne počítat i z '
              'vaší vlastní historie. Tohle se doplní samo, časem.',
        ),
    ];
    if (items.isEmpty) return const SizedBox.shrink();

    return Container(
      key: const Key('bolus_missing_inputs_box'),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: SemanticColors.davkaChybiVstupy.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: SemanticColors.davkaChybiVstupy.withValues(alpha: 0.45)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Co doplnit',
            style:
                theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 8),
          for (final (title, body) in items)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '• $title',
                    style: theme.textTheme.bodyMedium
                        ?.copyWith(fontWeight: FontWeight.w600),
                  ),
                  Padding(
                    padding: const EdgeInsets.only(left: 12, top: 2),
                    child: Text(body, style: theme.textTheme.bodySmall),
                  ),
                ],
              ),
            ),
          if (state.canFixInProfile)
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton.icon(
                key: const Key('bolus_open_profile_button'),
                onPressed: () {
                  // Router si vezmeme PŘED zavřením sheetu — po popu už je
                  // jeho context neplatný (stejný vzor jako u snackbarů výše).
                  final router = GoRouter.of(context);
                  Navigator.pop(context);
                  router.push('/profile');
                },
                icon: const Icon(Icons.person_outline, size: 18),
                label: const Text('Otevřít pacientský profil'),
              ),
            ),
        ],
      ),
    );
  }
}
