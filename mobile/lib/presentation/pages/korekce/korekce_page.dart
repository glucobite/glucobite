// ⭐ B10 (medicínský audit 2026-10, kolo 10 „O9 ano") — KALKULAČKA KOREKCE
// BEZ JÍDLA. Tlačítko „Korekce" na hlavní obrazovce (vedle karty aktivního
// inzulinu; skrytá karta ⇒ pod CGM, NOC-OTAZKY B12) otevře tuhle stránku.
//
// Proč: téměř všechny korekce ve zkušebních datech vznikly bez návrhu appky (dotaz 6), 43 %
// z nich bylo o víc než 1 U větších, než by spočítala appka i s aktivním
// inzulinem (hypo do 3 h 23 % × 6–14 %).
//
// ⛔ Telefon NIC nepočítá (pravidlo 0.8): vstupy čte `BolusCalculatorCubit
// .loadKorekce` stejně jako u jídla, výpočet je na serveru (`/korekce`,
// sdílená `korekcni_cast` = tatáž korekce jako v návrhu k jídlu).
// ⛔ Alarmová cesta se tu ničeho nedotýká. ⛔ Předvyplněná dávka = přesné
// číslo ze serveru, „Na pero" jen zobrazení (A13).
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/services/syai/syai_do_db.dart'; // ZK-6
import 'package:mobile/core/services/korekce_token.dart';
import 'package:mobile/core/theme/semantic_colors.dart'; // RUN9c P5
import 'package:mobile/core/utils/mmol_text.dart'; // Z5
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/iob_parametry_nenactene_note.dart';
import 'package:mobile/presentation/widgets/posledni_bolus_radek.dart'; // RUN6-IOB-BOLUS
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/pen_unknown_iob_warning.dart';
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart';
import 'package:mobile/presentation/widgets/zdroj_glykemie_davky_radek.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Název route (`app_router.dart`).
const String kKorekceRoute = 'korekce';

/// ⭐ B10: tlačítko „Korekce" na hlavní obrazovce. ⛔ Nic nepočítá — jen
/// otevře kalkulačku korekce.
class KorekceTlacitko extends StatelessWidget {
  const KorekceTlacitko({
    super.key,
    this.margin = EdgeInsets.zero,
  });

  final EdgeInsetsGeometry margin;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    // ⭐ UX 2026-10-02 (majitel): malé tlačítko přímo v kartě aktivního
    // inzulinu (vpravo vedle hodnoty) — dřív přes celou šířku pod kartou.
    return Padding(
      padding: margin,
      child: Tooltip(
        message: l10n.korekceTlacitkoPopis,
        child: OutlinedButton.icon(
          key: const Key('korekce_tlacitko'),
          onPressed: () => context.pushNamed(kKorekceRoute),
          style: OutlinedButton.styleFrom(
            visualDensity: VisualDensity.compact,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            minimumSize: const Size(0, 32),
            textStyle: const TextStyle(fontSize: 12),
          ),
          icon: const Icon(Icons.trending_down, size: 15),
          label: Text(l10n.korekceTlacitko),
        ),
      ),
    );
  }
}

/// ⭐ B10: stránka kalkulačky korekce (route [kKorekceRoute]).
class KorekcePage extends StatelessWidget {
  const KorekcePage({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return BlocProvider<BolusCalculatorCubit>(
      create: (_) {
        final dao = GetIt.instance<GlucoseReadingDao>();
        final cubit = BolusCalculatorCubit(
          api: GetIt.instance<BolusCalculatorApiClient>(),
          glucoseDao: dao,
          insulinDao: GetIt.instance<InsulinDoseDao>(),
        );
        // 🔌 ZK-6 (schváleno majitelem 27. 10. 2026): nejdřív fronta Syai
        // → DB (nejvýš 3 s), pak vstupy kalkulačky ⇒ nejnovější hodnota,
        // kterou telefon má. ⛔ Výpočet beze změny. Do té doby „načítám".
        unawaited(
          SyaiDoDb.predVstupemDavky(dao: dao).then((_) async {
            if (!cubit.isClosed) await cubit.loadKorekce();
          }),
        );
        return cubit;
      },
      child: Scaffold(
        appBar: AppBar(title: Text(l10n.korekceNadpis)),
        body: const SafeArea(child: KorekceObsah()),
      ),
    );
  }
}

/// ⭐ B10: obsah kalkulačky korekce podle stavu cubitu (veřejné kvůli
/// testům — stačí `BlocProvider<BolusCalculatorCubit>.value`).
class KorekceObsah extends StatelessWidget {
  const KorekceObsah({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<BolusCalculatorCubit, BolusCalcState>(
      builder: (context, state) {
        final potvrzuji = state is BolusCalcReady && state.potvrzuji;
        return PopScope(
          // M27: během potvrzování nejde odejít (jako karta k jídlu).
          canPop: !potvrzuji,
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
            child: switch (state) {
              BolusCalcInitial() || BolusCalcLoading() => const Padding(
                  padding: EdgeInsets.all(32),
                  child: Center(child: CircularProgressIndicator()),
                ),
              BolusCalcReady() => _Navrh(state: state),
              BolusCalcEatCarbs() => _Hypo(state: state),
              BolusCalcStaleCgm() => _Nevim(
                  key: const Key('korekce_nevim_cgm'),
                  text: AppLocalizations.of(context)!.korekceNevimCgm,
                  zadatGlykemii: true,
                ),
              BolusCalcIobUnsynced() => _Nevim(
                  key: const Key('korekce_nevim_iob'),
                  text: AppLocalizations.of(context)!.korekceNevimIob,
                  detail: state.reason,
                ),
              BolusCalcNoData() => _Nevim(
                  key: const Key('korekce_bez_navrhu'),
                  text: state.message,
                ),
              BolusCalcGlukometrKonflikt() => _Konflikt(state: state),
              BolusCalcError() => _Nevim(
                  key: const Key('korekce_chyba'),
                  text: state.message,
                ),
            },
          ),
        );
      },
    );
  }
}

// 🔢 Z5 (28. 10. 2026): desetinná čárka podle jazyka (`mmolUi`, 1611).
// ⛔ Jen ZOBRAZENÍ — hodnoty, výpočet ani předvyplněná dávka beze změny.
String _u(BuildContext context, double x) => mmolUi(context, x);

/// ⭐ B10 (NOC-OTAZKY B15): potvrzení korekce přes stávající `/confirm`
/// (revalidace v `confirmDose`) + `pending_bolus_suggestion_*` — dávka
/// z pera / ruční zápis se pak spáruje s návrhem (M18 „skutečně podáno").
/// [stranaPlati] = stránka je pořád otevřená; jinak se ⛔ nic nezapíše.
///
/// ⭐ U2-4 (7. 10. 2026): token nese druh `korekce` a čas ŤUKNUTÍ
/// ([tuknuti], výchozí = začátek volání) ⇒ sken pera přiřadí PRVNÍ dávku
/// v okně [ťuknutí − 2 min; ťuknutí + 10 min] podle času v peru
/// (`core/services/korekce_token.dart`). Ruční zápis páruje jako dřív.
/// [zapamatovano] = token se opravdu uložil (jinak stránka otevře ruční
/// zápis jako dřív — DK11, nic nezmizí).
Future<({BolusSuggestionResponse odpoved, bool zapamatovano})?>
    potvrditKorekci(
  BolusCalculatorCubit cubit, {
  required bool Function() stranaPlati,
  Future<SharedPreferences> Function() nactiPrefs =
      SharedPreferences.getInstance,
  DateTime? tuknuti,
}) async {
  final casTuknuti = tuknuti ?? DateTime.now();
  final accepted = await cubit.confirmDose();
  if (accepted == null) return null;
  if (cubit.isClosed || !stranaPlati()) return null;
  var zapamatovano = false;
  final sid = accepted.suggestionId;
  if (sid != null) {
    try {
      final prefs = await nactiPrefs();
      if (cubit.isClosed || !stranaPlati()) return null;
      await KorekceToken.ulozit(prefs, suggestionId: sid, tuknuti: casTuknuti);
      zapamatovano = true;
    } catch (e) {
      // Server návrh UŽ potvrdil ⇒ selhání lokálního párování nic neblokuje.
      debugPrint('[Korekce] pending návrh se neuložil: $e');
    }
  }
  if (cubit.isClosed || !stranaPlati()) return null;
  return (odpoved: accepted, zapamatovano: zapamatovano);
}

/// ⭐ U2-4: hláška po „Dám si" — „Zapamatováno …" + „Zrušit" (zruší jen
/// párování s dávkou z pera; přijatý návrh na serveru zůstává).
SnackBar korekceZapamatovanoSnackBar(
  AppLocalizations l10n, {
  required int suggestionId,
  Future<SharedPreferences> Function() nactiPrefs =
      SharedPreferences.getInstance,
}) {
  return SnackBar(
    key: const Key('korekce_zapamatovano'),
    content: Text(l10n.korekceZapamatovano),
    duration: const Duration(seconds: 8),
    action: SnackBarAction(
      key: const Key('korekce_zapamatovano_zrusit'),
      label: l10n.cancel,
      onPressed: () async {
        try {
          await KorekceToken.zrusit(await nactiPrefs(), suggestionId);
        } catch (e) {
          debugPrint('[Korekce] zrušení párování selhalo: $e');
        }
      },
    ),
  );
}

class _Navrh extends StatelessWidget {
  const _Navrh({required this.state});

  final BolusCalcReady state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final s = state.suggestion;
    final k = state.korekce;
    final b = s.breakdown;
    final stav = k?.stav ?? KorekceStav.davka;
    final davka = s.suggestedDose ?? 0.0;
    final strop = s.iobStrop;
    final cil = b?.targetCgm;

    // Text u čísla: 0 U ⇒ proč (DK11 — ⛔ holá nula).
    final String? duvodNuly = switch (stav) {
      KorekceStav.nula => s.zeroDoseReason ?? kBolusZeroDoseFallback,
      KorekceStav.naStrope => strop?.duvodNuly ?? kIobNaStropeText,
      _ => null,
    };
    // B6: „Na pero" jen k číslu, ke kterému ho server spočítal.
    final kandidat = s.naPero?.navrh;
    final NaPero? naPero = stav == KorekceStav.davka &&
            kandidat != null &&
            kandidat.patriK(state.editedDose)
        ? kandidat
        : null;
    final vysvetleni = k?.vysvetleni;
    final vypocet = k?.vypocet;
    final iobAdj = b?.iobAdjustment;
    final trendAdj = b?.trendAdjustment;
    final isfPopis = s.isfEvidence?.popis;
    final dlZprava =
        (s.doseLimited?.changed ?? false) ? s.doseLimited?.message : null;

    // Hlášky, které už jsou vidět v boxech, se v seznamu neopakují.
    final vBoxech = <String?>{strop?.text, s.doseLimited?.message};
    final ostatni = [
      for (final w in s.warnings)
        if (!vBoxech.contains(w)) w,
    ];

    final korekce = b?.correction;
    final bezG9 = k?.korekceBezG9;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          l10n.korekceGlykemieCil(
            _u(context, state.currentCgm),
            cil == null ? '?' : _u(context, cil),
          ),
          key: const Key('korekce_glykemie'),
          style: theme.textTheme.titleMedium,
        ),
        if (state.zGlukometru)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              l10n.korekceTrendChybi,
              style: theme.textTheme.bodySmall,
            ),
          ),
        // 🩸 27. 10. 2026 (majitel: „ano doplň to i na korekci"): zdroj
        // glykémie výše — totéž co karta k jídlu. ⛔ Jen text, výpočet nic.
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
        // ⭐ OPR-1 bod 1 (NOC-B10-01): totéž co karta k jídlu. Korekce
        // odečítá aktivní inzulin ⇒ otevřená „dávka neznámé velikosti" z pera
        // (Balík P) znamená, že IOB může být vyšší a korekce vyjde větší.
        // ⛔ Jen zobrazení — výpočet ani předvyplněná dávka beze změny.
        const PenUnknownIobWarning(),
        // 📤 O-6: dávky v karanténě mladší 6 h ⇒ IOB je nemusí obsahovat
        // (korekce IOB odečítá). ⛔ Jen text — IOB ani výpočet se nemění.
        const KarantenaDavkyIobVarovani(),
        // ⭐ B7: parametry aktivního inzulinu nenačtené ze serveru ⇒ říct to.
        const IobParametryNenacteneNote(),
        // ⭐ OPR-1 bod 1: nedávná léčba hypa ⇒ vzestup může být rebound.
        // ⛔ Do výpočtu NEVSTUPUJE (DESIGN-lecba-hypoglykemie-2026-08-05.md).
        if (state.recentRescueMinutesAgo != null)
          _ZachranaBox(minuty: state.recentRescueMinutesAgo!),
        const SizedBox(height: 12),
        Center(
          child: Text(
            // Přesná nula ⇒ „0 U" (vedle ní je vždy důvod, DK11).
            davka.abs() < 0.05 ? '0 U' : '${_u(context, davka)} U',
            key: const Key('korekce_davka'),
            style: theme.textTheme.displaySmall?.copyWith(
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
        if (duvodNuly != null)
          Center(
            child: Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                // 🔢 N10: věta ze serveru („Glykémie 6.2 …") s čárkou podle
                // jazyka — jen zobrazení.
                desetinnaCarkaVTextuUi(context, duvodNuly),
                key: const Key('korekce_duvod_nuly'),
                textAlign: TextAlign.center,
                style: theme.textTheme.titleSmall,
              ),
            ),
          ),
        if (naPero != null)
          Center(
            child: Padding(
              key: const Key('korekce_na_pero'),
              padding: const EdgeInsets.only(top: 4),
              child: Column(
                children: [
                  Text(
                    naPero.text,
                    textAlign: TextAlign.center,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  if (naPero.poznamka != null)
                    Text(
                      naPero.poznamka ?? '',
                      style: theme.textTheme.bodySmall,
                    ),
                ],
              ),
            ),
          ),
        if (vysvetleni != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              desetinnaCarkaVTextuUi(context, vysvetleni), // 🔢 N10
              key: const Key('korekce_vysvetleni'),
              textAlign: TextAlign.center,
            ),
          ),
        const SizedBox(height: 12),
        if (korekce != null &&
            iobAdj != null &&
            trendAdj != null &&
            vypocet != null)
          Text(
            // 🔢 Z5: čárka jen v zobrazeném textu (⛔ funkce rozpadu beze
            // změny — chráněný soubor).
            desetinnaCarkaVTextuUi(
              context,
              korekceRozpadText(
                korekce: korekce,
                iobOdecet: iobAdj,
                trend: trendAdj,
                celkem: vypocet,
                slova: (
                  korekce: l10n.korekceSlovoKorekce,
                  aktivni: l10n.korekceSlovoAktivni,
                  trend: l10n.korekceSlovoTrend,
                ),
                // ⭐ OPR-1 bod 6 (NOC-B10-02): rozpad končí VÝSLEDNOU dávkou;
                // číslo před stropem aktivního inzulinu až po klepnutí (B2.1).
                stropy: KorekceStropyRozpadu.zOdpovedi(
                  s,
                  slovoStropAktivni: l10n.korekceSlovoStropAktivni,
                  slovoStropAbs: l10n.korekceSlovoStropAbs,
                ),
                ukazatPredStropem: state.stropOdkryt,
              ),
            ),
            key: const Key('korekce_rozpad'),
          ),
        if (korekce != null && bezG9 != null && (bezG9 - korekce).abs() >= 0.05)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              l10n.korekceZmirnena(
                _u(context, bezG9),
                _u(context, korekce),
              ),
              style: theme.textTheme.bodySmall,
            ),
          ),
        if (isfPopis != null)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              isfPopis,
              style: theme.textTheme.bodySmall,
            ),
          ),
        if (strop != null) _StropBox(strop: strop, odkryto: state.stropOdkryt),
        if (dlZprava != null)
          _Box(
            key: const Key('korekce_dose_limited'),
            text: dlZprava,
          ),
        const SizedBox(height: 8),
        // B9: upozornění při korekci (vypínač v Nastavení respektuje box).
        UpozorneniKorekceBox(upozorneni: s.upozorneniKorekce),
        for (final w in ostatni)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(w, style: theme.textTheme.bodySmall),
          ),
        const SizedBox(height: 16),
        if (stav == KorekceStav.davka && davka > 0) ...[
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              key: const Key('korekce_prijmout'),
              onPressed: state.potvrzuji ? null : () => _prijmout(context),
              child: Text(
                l10n.korekcePrijmout(_u(context, state.editedDose)),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              l10n.korekcePrijmoutPopis,
              style: theme.textTheme.bodySmall,
            ),
          ),
        ],
        const SizedBox(height: 8),
        SizedBox(
          width: double.infinity,
          child: OutlinedButton(
            key: const Key('korekce_zavrit'),
            onPressed: state.potvrzuji ? null : () => context.pop(),
            child: Text(l10n.korekceZavrit),
          ),
        ),
      ],
    );
  }

  /// Potvrzení přes stávající `/confirm` (NOC-OTAZKY B15) + `pending_*`
  /// (párování dávky z pera s návrhem).
  ///
  /// ⭐ U2-4 (majitel 4. 10. 2026): stránka se ZAVŘE a ukáže „Zapamatováno …
  /// Zrušit" — dřív `pushReplacementNamed('insulin-entry')` (ruční zápis).
  /// Bez pera jde korekce zapsat ručně jako dřív (zápis dávky páruje token).
  /// Když se token neuložil, otevře se ruční zápis jako dřív (DK11).
  Future<void> _prijmout(BuildContext context) async {
    final tuknuti = DateTime.now();
    final cubit = context.read<BolusCalculatorCubit>();
    final route = ModalRoute.of(context);
    final l10n = AppLocalizations.of(context)!;
    // Messenger PŘED zavřením stránky (po popu už `context` neplatí).
    final messenger = ScaffoldMessenger.maybeOf(context);
    final vysledek = await potvrditKorekci(
      cubit,
      stranaPlati: () => context.mounted && (route?.isCurrent ?? false),
      tuknuti: tuknuti,
    );
    if (vysledek == null || !context.mounted) return;
    final sid = vysledek.odpoved.suggestionId;
    if (!vysledek.zapamatovano || sid == null) {
      context.pushReplacementNamed('insulin-entry');
      return;
    }
    context.pop();
    messenger?.showSnackBar(
      korekceZapamatovanoSnackBar(l10n, suggestionId: sid),
    );
  }
}

class _StropBox extends StatelessWidget {
  const _StropBox({required this.strop, required this.odkryto});

  final IobStrop strop;
  final bool odkryto;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final odkrytiText = strop.textOdkryti;
    return _Box(
      key: const Key('korekce_iob_strop'),
      // 🔢 N10 dotažení: náhradní text stropu s čárkou (jen zobrazení).
      text: desetinnaCarkaVTextuUi(context, strop.varovani),
      child: odkrytiText == null
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const SizedBox(height: 6),
                OutlinedButton.icon(
                  key: const Key('korekce_iob_strop_ukazat'),
                  onPressed: () => context
                      .read<BolusCalculatorCubit>()
                      .prepnoutStropOdkryt(),
                  icon: Icon(
                    odkryto ? Icons.visibility_off : Icons.visibility,
                    size: 18,
                  ),
                  label: Text(
                    odkryto ? l10n.korekceStropSchovat : l10n.korekceStropUkazat,
                  ),
                ),
                if (odkryto)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text(desetinnaCarkaVTextuUi(context, odkrytiText)),
                  ),
              ],
            ),
    );
  }
}

/// Záložní český text upozornění na léčbu hypa (stejný jako app_cs.arb),
/// když v kontextu nejsou lokalizace. U3-5 (8. 10. 2026): vykání bez rodu.
String _zachranaTextCs(int minuty) =>
    'Před $minuty min jste léčili hypoglykémii. Současný vzestup může být '
    'od ní — zvažte, jestli korekci opravdu potřebujete. (Aplikace sama '
    'dávku nemění.)';

/// ⭐ OPR-1 bod 1 (NOC-B10-01): upozornění na nedávnou léčbu hypa — stejný
/// vzhled i text jako karta k jídlu (`meal_insight_card.dart`).
class _ZachranaBox extends StatelessWidget {
  const _ZachranaBox({required this.minuty});

  final int minuty;

  @override
  Widget build(BuildContext context) {
    final text = AppLocalizations.of(context)?.rescueRecentDisclaimer(minuty) ??
        _zachranaTextCs(minuty);
    return Container(
      key: const Key('korekce_lecba_hypa'),
      padding: const EdgeInsets.all(10),
      margin: const EdgeInsets.only(top: 8),
      decoration: BoxDecoration(
        color: SemanticColors.korekceLecbaHypa.withValues(alpha: 0.22),
        border: Border.all(color: SemanticColors.korekceLecbaHypa.shade700),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('🩹', style: TextStyle(fontSize: 18)),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              text,
              style: TextStyle(
                fontSize: 12,
                color: Theme.of(context).colorScheme.onSurface,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Box extends StatelessWidget {
  const _Box({super.key, required this.text, this.child});

  final String text;
  final Widget? child;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: SemanticColors.korekceUpozorneni.withValues(alpha: 0.2),
        border: Border.all(
          color: SemanticColors.korekceUpozorneni.shade800,
          width: 1.4,
        ),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(text, style: const TextStyle(fontWeight: FontWeight.w700)),
          if (child != null) child!,
        ],
      ),
    );
  }
}

class _Hypo extends StatelessWidget {
  const _Hypo({required this.state});

  final BolusCalcEatCarbs state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Box(
          key: const Key('korekce_hypo'),
          text: l10n.korekceHypo('${state.recommendedCarbsG}'),
        ),
        if (state.reason.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(state.reason),
          ),
        const SizedBox(height: 16),
        SizedBox(
          width: double.infinity,
          child: OutlinedButton(
            onPressed: () => context.pop(),
            child: Text(l10n.korekceZavrit),
          ),
        ),
      ],
    );
  }
}

/// „Nevím" / bez návrhu — DK11: vždy s důvodem, ⛔ žádné číslo.
class _Nevim extends StatelessWidget {
  const _Nevim({
    super.key,
    required this.text,
    this.detail,
    this.zadatGlykemii = false,
  });

  final String text;
  final String? detail;
  final bool zadatGlykemii;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<BolusCalculatorCubit>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(text, style: Theme.of(context).textTheme.titleSmall),
        if (detail != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(detail!),
          ),
        const SizedBox(height: 16),
        if (zadatGlykemii)
          SizedBox(
            width: double.infinity,
            child: OutlinedButton(
              onPressed: () => context.pushNamed('manual-glucose'),
              child: Text(l10n.korekceZadatGlykemii),
            ),
          ),
        const SizedBox(height: 8),
        SizedBox(
          width: double.infinity,
          child: FilledButton(
            key: const Key('korekce_znovu'),
            onPressed: cubit.loadKorekce,
            child: Text(l10n.korekceZnovu),
          ),
        ),
      ],
    );
  }
}

/// Q8 C: CGM × glukometr si odporují ⇒ bez volby žádný návrh.
class _Konflikt extends StatelessWidget {
  const _Konflikt({required this.state});

  final BolusCalcGlukometrKonflikt state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<BolusCalculatorCubit>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          l10n.korekceKonflikt(
            _u(context, state.cgmHodnota),
            _u(context, state.glukometrHodnota),
          ),
          key: const Key('korekce_konflikt'),
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () => cubit.vybratGlykemii(BolusGlykemieZdroj.cgm),
                child: Text(l10n.korekceZeSenzoru),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton(
                onPressed: () =>
                    cubit.vybratGlykemii(BolusGlykemieZdroj.glukometr),
                child: Text(l10n.korekceZGlukometru),
              ),
            ),
          ],
        ),
      ],
    );
  }
}
