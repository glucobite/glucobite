/// ⭐ B7 (medicínský audit 2026-10, K6 + K14 kolo 8; 2. 10. 2026): parametry
/// aktivního inzulinu (DIA / vrchol) — meze, předvolby a validace.
///
/// ⭐ Pravidlo 0.8 (server i mobil počítají totéž): tohle je 1:1 zrcadlo
/// `backend/services/iob_parametry.py` (`SUBTYPY`, meze, `validuj`). Kódy chyb
/// a varování jsou KONTRAKT — shodu hlídá sdílený fixture
/// `backend/tests/fixtures/iob_parametry_shoda_2026_10_02.json`
/// (`test/utils/iob_parametry_2026_10_02_test.dart`).
///
/// Zdroj pravdy je SERVER (PUT `/iob/nastaveni` validuje znovu). Mobil
/// validuje jen proto, aby posuvníky nepustily neplatnou hodnotu a uživatel
/// hned viděl proč.
library;

/// Tabulka parametrů: subtyp → {'dia': min, 'peak': min}.
typedef IobTabulka = Map<String, Map<String, int>>;

/// Všechny subtypy, které server zná (pořadí = pořadí v nastavení).
const List<String> kIobSubtypy = <String>[
  'fiasp',
  'novorapid',
  'humalog',
  'apidra',
  'lyumjev',
  'other',
];

/// Rychlé analogy s užším rozsahem vrcholu (Fiasp, Lyumjev).
const Set<String> kIobRychleSubtypy = <String>{'fiasp', 'lyumjev'};

/// Meze B7.4 („tvrdě, validuje server i mobil").
abstract final class IobMeze {
  /// 4 h — níž ⛔ (migrované hodnoty začínají na 240).
  static const int diaMin = 240;

  /// 9 h = `MAX_DIA` v AndroidAPS.
  static const int diaMax = 540;
  static const int diaKrok = 15;

  /// Pod 5 h ⇒ uloží se, ale se žlutým varováním (`dia_pod_5h`).
  static const int diaVarovaniPod = 300;
  static const int peakKrok = 5;
  static const int peakRychleMin = 35;
  static const int peakRychleMax = 100;
  static const int peakOstatniMin = 50;
  static const int peakOstatniMax = 120;

  /// A5: peak ≤ DIA/2 − 5 (jinak vzorec oref0 dělí nulou).
  static const int peakRezervaOdPolovinyDia = 5;

  /// Rozsah vrcholu pro subtyp (min, max).
  static (int, int) peak(String subtyp) => kIobRychleSubtypy.contains(subtyp)
      ? (peakRychleMin, peakRychleMax)
      : (peakOstatniMin, peakOstatniMax);

  /// Nejvyšší vrchol povolený pravidlem A5 při dané DIA.
  static int peakMaxProDia(int diaMin) =>
      diaMin ~/ 2 - peakRezervaOdPolovinyDia;
}

/// Předvolby (stejné jako server `SABLONA_V1`, `PREDVOLBA_AAPS`,
/// `PARAMETRY_PRED_B7`).
abstract final class IobPredvolby {
  /// „Výchozí — jako Loop (6 h)" = šablona v1 pro nové uživatele.
  static const IobTabulka loop = <String, Map<String, int>>{
    'fiasp': <String, int>{'dia': 360, 'peak': 55},
    'novorapid': <String, int>{'dia': 360, 'peak': 75},
    'humalog': <String, int>{'dia': 360, 'peak': 75},
    'apidra': <String, int>{'dia': 360, 'peak': 75},
    'lyumjev': <String, int>{'dia': 360, 'peak': 55},
    'other': <String, int>{'dia': 360, 'peak': 75},
  };

  /// „Jako AndroidAPS / OpenAPS (5 h)" (AAPS pluginy, L6-29).
  static const IobTabulka aaps = <String, Map<String, int>>{
    'fiasp': <String, int>{'dia': 300, 'peak': 55},
    'novorapid': <String, int>{'dia': 300, 'peak': 75},
    'humalog': <String, int>{'dia': 300, 'peak': 75},
    'apidra': <String, int>{'dia': 300, 'peak': 75},
    'lyumjev': <String, int>{'dia': 300, 'peak': 45},
    'other': <String, int>{'dia': 300, 'peak': 75},
  };

  /// Dnešní hodnoty (do B7 jediné) = co migrace zapsala stávajícím
  /// uživatelům („převzato z dřívější verze"). Totéž jako
  /// `IobCalculator.parametryPredB7`.
  static const IobTabulka migrace = <String, Map<String, int>>{
    'fiasp': <String, int>{'dia': 240, 'peak': 55},
    'novorapid': <String, int>{'dia': 300, 'peak': 75},
    'humalog': <String, int>{'dia': 270, 'peak': 65},
    'apidra': <String, int>{'dia': 255, 'peak': 60},
    'lyumjev': <String, int>{'dia': 240, 'peak': 50},
    'other': <String, int>{'dia': 300, 'peak': 75},
  };
}

/// Výsledek validace jedné položky (kódy jako server).
class IobValidace {
  const IobValidace(this.chyby, this.varovani);

  /// `neznamy_subtyp`, `dia_mimo_meze`, `dia_krok`, `peak_mimo_meze`,
  /// `peak_krok`, `peak_nad_polovinou_dia`.
  final List<String> chyby;

  /// `dia_pod_5h` (jen když nejsou chyby — jako server).
  final List<String> varovani;

  bool get platne => chyby.isEmpty;
}

/// 1:1 se serverovým `iob_parametry.validuj(subtyp, dia_min, peak_min)`.
IobValidace validujIobParametr({
  required String subtyp,
  required int diaMin,
  required int peakMin,
}) {
  if (!kIobSubtypy.contains(subtyp)) {
    return const IobValidace(<String>['neznamy_subtyp'], <String>[]);
  }
  final chyby = <String>[];
  final varovani = <String>[];
  if (diaMin < IobMeze.diaMin || diaMin > IobMeze.diaMax) {
    chyby.add('dia_mimo_meze');
  }
  if (diaMin % IobMeze.diaKrok != 0) chyby.add('dia_krok');
  final (lo, hi) = IobMeze.peak(subtyp);
  if (peakMin < lo || peakMin > hi) chyby.add('peak_mimo_meze');
  if (peakMin % IobMeze.peakKrok != 0) chyby.add('peak_krok');
  // A5: τ = peak·(1 − peak/DIA)/(1 − 2·peak/DIA) ⇒ peak = DIA/2 dělí nulou.
  if (peakMin * 2 > diaMin - 2 * IobMeze.peakRezervaOdPolovinyDia) {
    chyby.add('peak_nad_polovinou_dia');
  }
  if (chyby.isEmpty && diaMin < IobMeze.diaVarovaniPod) {
    varovani.add('dia_pod_5h');
  }
  return IobValidace(chyby, varovani);
}

/// Je tabulka MATEMATICKY použitelná pro vzorec oref0? (všech 6 subtypů,
/// dia > 0, peak > 0, 2·peak < dia). ⚠️ Záměrně NE meze B7.4 — data ze
/// serveru se nezahazují kvůli mezím (ty hlídá server při ukládání), jen
/// kvůli tomu, co by vzorec rozbilo (dělení nulou, záporné τ).
bool iobTabulkaPouzitelna(IobTabulka? p) {
  if (p == null) return false;
  for (final s in kIobSubtypy) {
    final v = p[s];
    if (v == null) return false;
    final dia = v['dia'];
    final peak = v['peak'];
    if (dia == null || peak == null) return false;
    if (dia <= 0 || peak <= 0 || peak * 2 >= dia) return false;
  }
  return true;
}

/// Obranné čtení tabulky z JSON (`{"fiasp": {"dia_min": 240, "peak_min": 55}}`
/// ze serveru, nebo `{"dia": …, "peak": …}` z cache / fixture). Vadná ⇒ null.
IobTabulka? iobTabulkaZJson(Object? raw) {
  if (raw is! Map) return null;
  final out = <String, Map<String, int>>{};
  for (final s in kIobSubtypy) {
    final v = raw[s];
    if (v is! Map) return null;
    final dia = v['dia_min'] ?? v['dia'];
    final peak = v['peak_min'] ?? v['peak'];
    if (dia is! num || peak is! num) return null;
    if (dia != dia.roundToDouble() || peak != peak.roundToDouble()) {
      return null;
    }
    out[s] = <String, int>{'dia': dia.toInt(), 'peak': peak.toInt()};
  }
  return iobTabulkaPouzitelna(out) ? out : null;
}

/// Tabulka → JSON pro cache (`{"fiasp": {"dia": 240, "peak": 55}}`).
Map<String, Map<String, int>> iobTabulkaDoJson(IobTabulka p) =>
    <String, Map<String, int>>{
      for (final e in p.entries)
        e.key: <String, int>{'dia': e.value['dia']!, 'peak': e.value['peak']!},
    };

/// Shodují se dvě tabulky (všech 6 subtypů, dia i peak)?
bool iobTabulkySeShoduji(IobTabulka a, IobTabulka b) {
  for (final s in kIobSubtypy) {
    final x = a[s];
    final y = b[s];
    if (x == null || y == null) return false;
    if (x['dia'] != y['dia'] || x['peak'] != y['peak']) return false;
  }
  return true;
}
