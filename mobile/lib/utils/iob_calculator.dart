import 'dart:math' as math;

import 'package:flutter/foundation.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/utils/iob_parametry.dart';

/// M119 → A2 (audit 2026-07): Insulin On Board (IOB) kalkulátor.
///
/// Počítá, kolik rychlého inzulínu je ještě aktivní v těle.
///
/// PŮVODNĚ lineární decay (DIA 270, subtypy ignorované) → DISPLAY IOB
/// (dashboard, graf jídla) NESOUHLASIL se serverem, který pro report i bolus
/// kalkulačku používá TYPOVANÝ BIEXPONENCIÁLNÍ model (OpenAPS oref0 / Walsh
/// 2014) s DIA/peak per subtyp inzulínu. Např. 10 U NovoRapid ve 120 min:
/// biexp ≈ 4.1 U, ale starý lineární ≈ 5.6 U.
///
/// A2 completion: tento model je PŘESNÁ REPLIKA
/// `backend/services/iob_service.py`:
///   • `_iob_fraction_biexp`         → [insulinActivityFractionBiexp]
///   • `INSULIN_SUBTYPE_PARAMS`      → [_subtypeParams]
///   • `_DOSE_NAME_TO_SUBTYPE`       → [_nameToSubtype]
///   • priorita výběru subtypu z `calculate_iob_at_time`
///   • `_is_rapid` / `RAPID_TYPES`   → [_isRapid] / [_rapidTypes]
/// ⚠️ Math MUSÍ zůstat identická se serverem (je to klinický display). Když se
/// změní server, změň i tohle A test `test/utils/iob_calculator_test.dart`.
///
/// Počítá se jen rychlý (bolusový) inzulín. Bazální (long/slow) a mixed jsou
/// vyloučené (background krytí, ne bolus), stejně jako priming (is_prime) —
/// shodně se serverem i s původním mobilním kalkulátorem.
///
/// ⚠️ ODHAD — ne výpočet dávky.
///
/// ⭐ B7 (medicínský audit 2026-10, 2. 10. 2026): parametry DIA / vrchol jsou
/// nastavitelné PRO KAŽDÉHO UŽIVATELE a jejich zdroj pravdy je SERVER
/// (`GET /api/v1/iob/nastaveni`). Model (exponenciála oref0) se NEMĚNÍ —
/// mění se jen, odkud se berou DIA / peak:
///   • [nastavParametry] — aktivní parametry účtu (ze serveru / z cache,
///     plní `IobParametryService`);
///   • nikdy nenačtené ⇒ [parametryPredB7] (dnešní tabulka) a appka to
///     VIDITELNĚ řekne (nic potichu, [parametryNactene] = false);
///   • okno nabírání dávek = [oknoMin] = max(DIA) aktivních parametrů (A8).
/// 🔒 S parametry „migrace" (= dnešní tabulka) počítá [calculateIob] bit po
/// bitu stejně jako před B7 (test `iob_parametry_2026_10_02_test.dart`).
class IobCalculator {
  IobCalculator._();

  /// Maximální DIA napříč subtypy (min) = lookback okno pro nabírání dávek.
  /// Shodné se serverovým `_max_dia = max(INSULIN_SUBTYPE_PARAMS[*].dia)`.
  /// Skutečný decay je PER-SUBTYP (viz [_subtypeParams]); tato konstanta říká
  /// jen, jak daleko zpět nabrat dávky — delší okno nikdy neuškodí, protože
  /// dávka starší než VLASTNÍ dia se stejně vynuluje uvnitř [calculateIob].
  /// (Volající — meal graf, bolus kalkulačka — nabírají dávky za 5 h = 300 min.)
  ///
  /// ⚠️ B7 / A8 (2. 10. 2026): jako OKNO se už NEPOUŽÍVÁ — okno je [oknoMin]
  /// (max DIA aktivních parametrů uživatele). Konstanta zůstává jen kvůli
  /// kompatibilitě (= okno dnešní tabulky [parametryPredB7]).
  static const int dia = 300;

  /// Nejkratší okno nabírání dávek (min) — nikdy méně než dnešních 5 h.
  static const int oknoMinimum = 300;

  /// Rychlé (bolusové) typy — zápočet do IOB. 1:1 s
  /// `backend/utils/insulin_types.py::RAPID_TYPES`.
  static const Set<String> _rapidTypes = {
    'rapid', 'novorapid', 'humalog', 'apidra', 'fiasp', 'lispro', 'aspart',
  };

  /// IOB parametry per subtyp — 1:1 se serverovým `INSULIN_SUBTYPE_PARAMS`.
  /// dia = Duration of Insulin Action (min), peak = čas peak efektu (min).
  /// ⚠️ ČÍSLA NEMĚNIT bez klinické revize (mění celý IOB timeline) a bez
  /// synchronizace se serverem. Fiasp dia=240 je VĚDOMÁ odchylka od oref0
  /// defaultu 300 (faster aspart — rychlejší onset i odeznění).
  static const Map<String, Map<String, int>> _subtypeParams = {
    'fiasp': {'dia': 240, 'peak': 55}, // Faster Aspart (NovoNordisk)
    'novorapid': {'dia': 300, 'peak': 75}, // Aspart (NovoNordisk)
    'humalog': {'dia': 270, 'peak': 65}, // Lispro (Eli Lilly)
    'apidra': {'dia': 255, 'peak': 60}, // Glulisine (Sanofi)
    'lyumjev': {'dia': 240, 'peak': 50}, // Ultra-rapid Lispro (Eli Lilly)
    'other': {'dia': 300, 'peak': 75}, // Neznámý rychlý — default
  };

  /// ⭐ B7: dnešní (do B7 jediná) tabulka = záložní parametry, dokud se
  /// parametry účtu nenačtou ze serveru. Stejné hodnoty dostali migrací
  /// všichni stávající uživatelé (`IobPredvolby.migrace`).
  static const Map<String, Map<String, int>> parametryPredB7 = _subtypeParams;

  // ── ⭐ B7: aktivní parametry účtu ──────────────────────────────────────
  //
  // STATICKÝ stav (jeden na isolate) — výpočet IOB je statický a volá se
  // z mnoha míst (dashboard, kalkulačka, graf jídla). Plní ho JEN
  // `IobParametryService` (cache / server) a nuluje úklid při přepnutí účtu.
  // ⚠️ Background isolate má vlastní (nenačtený) stav ⇒ dnešní tabulka.

  /// null = parametry účtu nikdy nenačtené ⇒ [parametryPredB7].
  static Map<String, Map<String, int>>? _aktivni;
  static String? _verze;

  /// Čítač změn aktivních parametrů (posluchači: dashboard přepočítá IOB
  /// a přenastaví okno odběru dávek).
  static final ValueNotifier<int> _zmena = ValueNotifier<int>(0);

  /// Změnily se aktivní parametry (načtení / uložení / úklid účtu).
  static ValueListenable<int> get zmenaParametru => _zmena;

  /// `true` = parametry účtu jsou načtené (ze serveru nebo z jeho cache).
  /// `false` = počítá se dnešní tabulkou a appka to musí VIDITELNĚ říct.
  static bool get parametryNactene => _aktivni != null;

  /// Verze nastavení ze serveru (null = nenačteno).
  static String? get verzeParametru => _verze;

  /// Parametry, se kterými se právě počítá.
  static Map<String, Map<String, int>> get aktivniParametry =>
      _aktivni ?? _subtypeParams;

  /// ⭐ A8: okno nabírání dávek (min) = max(DIA) aktivních parametrů,
  /// nikdy méně než [oknoMinimum] (300). Shodné se serverovým `_max_dia`.
  static int get oknoMin => oknoProParametry(aktivniParametry);

  /// Okno (min) pro libovolnou tabulku — max(DIA), nejméně [oknoMinimum].
  static int oknoProParametry(Map<String, Map<String, int>> parametry) {
    var okno = oknoMinimum;
    for (final p in parametry.values) {
      final d = p['dia'];
      if (d != null && d > okno) okno = d;
    }
    return okno;
  }

  /// ⭐ B7: nastaví aktivní parametry účtu. Matematicky nepoužitelná tabulka
  /// (chybí subtyp, peak ≥ DIA/2, …) se ODMÍTNE ([ArgumentError]) a stav se
  /// nezmění — nic se nepoužije potichu napůl.
  static void nastavParametry(
    Map<String, Map<String, int>> parametry, {
    required String verze,
  }) {
    if (!iobTabulkaPouzitelna(parametry)) {
      throw ArgumentError.value(parametry, 'parametry', 'nepoužitelné');
    }
    final kopie = Map<String, Map<String, int>>.unmodifiable(
      <String, Map<String, int>>{
        for (final s in kIobSubtypy)
          s: Map<String, int>.unmodifiable(<String, int>{
            'dia': parametry[s]!['dia']!,
            'peak': parametry[s]!['peak']!,
          }),
      },
    );
    final stejne = _aktivni != null &&
        _verze == verze &&
        iobTabulkySeShoduji(_aktivni!, kopie);
    _aktivni = kopie;
    _verze = verze;
    if (!stejne) _zmena.value = _zmena.value + 1;
  }

  /// ⭐ B7: zpět do stavu „nenačteno" (přepnutí účtu / odhlášení, testy).
  static void resetNaNenactene() {
    final bylo = _aktivni != null;
    _aktivni = null;
    _verze = null;
    if (bylo) _zmena.value = _zmena.value + 1;
  }

  /// Fallback subtyp když neznámý — novorapid (konzervativní, delší DIA =
  /// méně stackingu). Shodné se serverovým `_DEFAULT_SUBTYPE`.
  static const String _defaultSubtype = 'novorapid';

  /// Detekce subtypu z názvu dávky (substring, lowercase) — 1:1 se serverovým
  /// `_DOSE_NAME_TO_SUBTYPE`.
  static const Map<String, String> _nameToSubtype = {
    'fiasp': 'fiasp',
    'novorapid': 'novorapid',
    'novomix': 'novorapid',
    'humalog': 'humalog',
    'lispro': 'humalog',
    'apidra': 'apidra',
    'glulisine': 'apidra',
    'lyumjev': 'lyumjev',
  };

  /// Legacy FIASP pojistka (server `FIASP_NAMES`) — zachována per zadání.
  static const Set<String> _fiaspNames = {'fiasp'};

  /// Server parita `_is_rapid`: None ⇒ true (neznámý typ = konzervativně rapid).
  static bool _isRapid(String? insulinType) {
    if (insulinType == null) return true;
    return _rapidTypes.contains(insulinType.toLowerCase());
  }

  /// Server parita `_get_iob_params_for_subtype`: fallback na novorapid
  /// (⭐ B7: z PRÁVĚ POUŽÍVANÉ tabulky [tabulka], jako server).
  static Map<String, int> _paramsForSubtype(
    String? subtype,
    Map<String, Map<String, int>> tabulka,
  ) {
    if (subtype != null && tabulka.containsKey(subtype.toLowerCase())) {
      return tabulka[subtype.toLowerCase()]!;
    }
    return tabulka[_defaultSubtype]!;
  }

  /// Server parita `_detect_subtype_from_name`: substring match, lowercase.
  static String? _detectSubtypeFromName(String? insulinName) {
    if (insulinName == null || insulinName.isEmpty) return null;
    final lower = insulinName.toLowerCase();
    for (final entry in _nameToSubtype.entries) {
      if (lower.contains(entry.key)) return entry.value;
    }
    return null;
  }

  /// Biexponenciální IOB frakce (0.0–1.0) v čase [t] (min) po dávce, pro daný
  /// [diaMin] (DIA, min) a [peak] (min). PŘESNÁ REPLIKA serverového
  /// `_iob_fraction_biexp` (OpenAPS oref0 exponenciální model, Walsh 2014).
  static double insulinActivityFractionBiexp(
    double t,
    double diaMin,
    double peak,
  ) {
    if (t <= 0) return 1.0;
    if (t >= diaMin) return 0.0;
    final double tau = peak * (1 - peak / diaMin) / (1 - 2 * peak / diaMin);
    final double a = 2 * tau / diaMin;
    final double s = 1.0 / (1 - a + (1 + a) * math.exp(-diaMin / tau));
    final double frac = 1 -
        s *
            (1 - a) *
            ((t * t / (tau * diaMin * (1 - a)) - t / tau - 1) *
                    math.exp(-t / tau) +
                1);
    // Server: max(0.0, min(1.0, frac)). Explicitně (num.clamp vrací num).
    if (frac < 0.0) return 0.0;
    if (frac > 1.0) return 1.0;
    return frac;
  }

  /// Celkové IOB (U, zaokrouhleno na 1 desetinné místo pro display).
  ///
  /// [doses] — dávky za posledních ~[dia] min (volající typicky nabírá 5 h).
  /// [now] — aktuální čas (injectable pro testovatelnost).
  /// [penSubtypes] — volitelná mapa {insulin_name: subtype} (server priorita 2,
  ///   `pen_subtypes` z insulin_pen_subtypes). Volající typicky předá null a
  ///   spoléhá na per-dávka subtype (priorita 1, M236c) — ten pen subtyp už
  ///   nese ze sync času, takže na mobilu se priorita 2 obvykle přeskočí.
  ///
  /// [parametry] — ⭐ B7: tabulka DIA/peak (subtyp → {'dia', 'peak'});
  ///   null ⇒ [aktivniParametry] (účet; nikdy nenačtené ⇒ dnešní tabulka).
  ///
  /// Returns IOB v jednotkách, zaokrouhleno na 1 desetinné místo.
  /// 🔒 = zaokrouhlení [calculateIobPresne] (bit po bitu jako před B7).
  static double calculateIob(
    List<InsulinDoseRow> doses, {
    DateTime? now,
    Map<String, String>? penSubtypes,
    Map<String, Map<String, int>>? parametry,
  }) {
    final double totalIob = calculateIobPresne(
      doses,
      now: now,
      penSubtypes: penSubtypes,
      parametry: parametry,
    );
    return double.parse(totalIob.toStringAsFixed(1));
  }

  /// ⭐ B7: celkové IOB BEZ zaokrouhlení (U). Stejná funkce počítá dávku
  /// (přes [calculateIob]), živý příklad v nastavení i test shody se
  /// serverem (`calculate_iob_at_time`).
  static double calculateIobPresne(
    List<InsulinDoseRow> doses, {
    DateTime? now,
    Map<String, String>? penSubtypes,
    Map<String, Map<String, int>>? parametry,
  }) {
    final Map<String, Map<String, int>> tabulka =
        parametry ?? aktivniParametry;
    final DateTime currentTime = now ?? DateTime.now();
    double totalIob = 0.0;

    for (final dose in doses) {
      // Vyloučit priming (server: `is_prime` filtr)…
      if (dose.isPrime) continue;
      // …a ne-rapid (long/mixed/…) — server `_is_rapid`.
      if (!_isRapid(dose.insulinType)) continue;

      // Fractional minuty (jako serverové `total_seconds()/60`), ne oříznuté
      // celé minuty — aby DISPLAY přesně seděl na serverovou biexp křivku.
      final double minutesSince =
          currentTime.difference(dose.timestamp).inMilliseconds / 60000.0;
      if (minutesSince < 0) continue; // budoucí dávka

      // Výběr subtypu — PRIORITA identická se serverovým `calculate_iob_at_time`:
      String? subtype;
      // 1) per-dávka subtype (M236c — nejvyšší priorita)
      final String? doseSubtype = dose.insulinSubtype;
      if (doseSubtype != null && doseSubtype.isNotEmpty) {
        subtype = doseSubtype;
      }
      // 2) pen mapa (M236b) — na mobilu jen když ji volající předá; jinak se
      //    přeskočí (per-dávka subtype ji už nese ze sync času).
      if (subtype == null &&
          penSubtypes != null &&
          penSubtypes.containsKey(dose.insulinName)) {
        subtype = penSubtypes[dose.insulinName];
      }
      // 3) detekce z názvu dávky (substring match)
      subtype ??= _detectSubtypeFromName(dose.insulinName);
      // 4) legacy FIASP_NAMES pojistka (zachována per zadání — nemazat)
      if (subtype == null &&
          _fiaspNames.contains(dose.insulinName.toLowerCase().trim())) {
        subtype = 'fiasp';
      }
      // 5) _paramsForSubtype vrátí default (novorapid) když subtype == null

      final Map<String, int> params = _paramsForSubtype(subtype, tabulka);
      final double diaMin = params['dia']!.toDouble();
      final double peak = params['peak']!.toDouble();

      if (minutesSince >= diaMin) continue; // po VLASTNÍ dia už 0

      final double fraction =
          insulinActivityFractionBiexp(minutesSince, diaMin, peak);
      totalIob += dose.amount * fraction;
    }

    return totalIob;
  }

  /// ⭐ B7.4: živý příklad v nastavení („Když si teď píchneš 4 U, appka bude
  /// za 2 h počítat s X U…"). Kolik aktivního inzulinu zbude z [davkaU]
  /// subtypu [subtyp] za [minutPo] min — spočteno STEJNOU funkcí jako dávka
  /// ([calculateIobPresne]), jen s kandidátními [parametry].
  static double prikladIob({
    required String subtyp,
    required double davkaU,
    required int minutPo,
    required Map<String, Map<String, int>> parametry,
  }) {
    final DateTime t0 = DateTime.utc(2026, 1, 1, 12);
    final InsulinDoseRow davka = InsulinDoseRow(
      localId: 0,
      localUuid: 'priklad-b7',
      userId: 0,
      amount: davkaU,
      insulinType: 'rapid',
      insulinName: subtyp,
      timestamp: t0,
      source: 'priklad',
      idempotencyKey: 'priklad-b7',
      insulinSubtype: subtyp,
      isPrime: false,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: t0,
      updatedAtLocal: t0,
    );
    return calculateIobPresne(
      <InsulinDoseRow>[davka],
      now: t0.add(Duration(minutes: minutPo)),
      parametry: parametry,
    );
  }
}
