/// AUD8-042: deduplikace dat z více zdrojů v Health Connect.
///
/// PROČ TENHLE SOUBOR EXISTUJE
/// ---------------------------
/// Health Connect je agregátor — čte data ze VŠECH připojených aplikací naráz
/// (Garmin Connect, Samsung Health, Fitbit, Google Fit, hodinky i telefon).
/// Když měří dva zdroje totéž, přijde tatáž fyzická aktivita dvakrát a naivní
/// součet ji započítá dvakrát: nafouklé kroky, kalorie i spánek. Ta čísla
/// krmí model, takže to není kosmetika.
///
/// PRAVIDLO
/// --------
///   PŘEKRYV V ČASE = duplicita (tatáž aktivita dvakrát)  → započítat jednou
///   MEZERA         = legitimní data (měřil jen jeden)     → započítat
///
/// Vědomě se NEVYBÍRÁ „jeden vítězný zdroj": to by zahodilo skutečná data —
/// hodinky odložené přes oběd, kdy kroky měřil jen telefon. Zahazuje se jen
/// překryv, a i ten jen tou částí, která se opravdu překrývá.
///
/// Logika je schválně oddělená od `health_connect_service.dart` a nezná typy
/// balíčku `health` — díky tomu je testovatelná bez Health Connectu i bez
/// zařízení (viz `test/core/services/health_connect_dedup_test.dart`).
library;

/// Jedno měření jednoho zdroje. Interval je polootevřený: [from, to).
///
/// `metric` slouží jen jako součást klíče u okamžitých vzorků — tep a klidový
/// tep ve stejnou vteřinu jsou DVĚ různé metriky, ne duplicita.
/// `tag` si volající nese zpátky (typicky původní `HealthDataPoint`).
class SourceSample {
  const SourceSample({
    required this.source,
    required this.from,
    required this.to,
    this.value = 0,
    this.metric = '',
    this.tag,
  });

  final String source;
  final DateTime from;
  final DateTime to;
  final double value;
  final String metric;
  final Object? tag;
}

/// Sjednocené (slité, nepřekrývající se) intervaly jedné metriky.
class IntervalCoverage {
  final List<List<int>> _merged = <List<int>>[];

  /// Vrátí NEPOKRYTOU část intervalu [from, to) v milisekundách a rovnou si ji
  /// zabere. Druhé volání se stejným intervalem vrátí 0.
  int claimMillis(int from, int to) {
    if (to <= from) return 0;
    var overlap = 0;
    for (final iv in _merged) {
      final start = iv[0] > from ? iv[0] : from;
      final end = iv[1] < to ? iv[1] : to;
      if (end > start) overlap += end - start;
    }
    _merged.add(<int>[from, to]);
    _mergeAll();
    final uncovered = (to - from) - overlap;
    return uncovered > 0 ? uncovered : 0;
  }

  /// Totéž nad `DateTime`, výsledek v celých sekundách (dolů).
  int claimSeconds(DateTime from, DateTime to) => claimMillis(
        from.millisecondsSinceEpoch,
        to.millisecondsSinceEpoch,
      ) ~/
      1000;

  /// Drží seznam setříděný a slitý. Jen když jsou uložené intervaly navzájem
  /// disjunktní, je součet překryvů v `claimMillis` správný.
  void _mergeAll() {
    _merged.sort((a, b) => a[0].compareTo(b[0]));
    final out = <List<int>>[];
    for (final iv in _merged) {
      if (out.isEmpty || iv[0] > out.last[1]) {
        out.add(<int>[iv[0], iv[1]]);
      } else if (iv[1] > out.last[1]) {
        out.last[1] = iv[1];
      }
    }
    _merged
      ..clear()
      ..addAll(out);
  }
}

/// Seřadí vzorky tak, aby šel první zdroj, kterému nejvíc věříme.
///
/// Pořadí: nejdelší naměřené pokrytí → nejvíc záznamů → abecedně podle jména
/// → čas. Poslední stupně jsou tam kvůli DETERMINISMU: stejná data musí dát
/// stejný výsledek nezávisle na pořadí, v jakém je Health Connect vrátil.
List<SourceSample> orderBySourcePriority(List<SourceSample> samples) {
  final durationBySource = <String, int>{};
  final countBySource = <String, int>{};
  for (final s in samples) {
    final dur = s.to.difference(s.from).inMilliseconds;
    durationBySource[s.source] =
        (durationBySource[s.source] ?? 0) + (dur > 0 ? dur : 0);
    countBySource[s.source] = (countBySource[s.source] ?? 0) + 1;
  }

  final sorted = List<SourceSample>.from(samples);
  sorted.sort((a, b) {
    final durA = durationBySource[a.source] ?? 0;
    final durB = durationBySource[b.source] ?? 0;
    if (durA != durB) return durB.compareTo(durA);
    final cntA = countBySource[a.source] ?? 0;
    final cntB = countBySource[b.source] ?? 0;
    if (cntA != cntB) return cntB.compareTo(cntA);
    final byName = a.source.compareTo(b.source);
    if (byName != 0) return byName;
    final byStart = a.from.compareTo(b.from);
    if (byStart != 0) return byStart;
    return a.to.compareTo(b.to);
  });
  return sorted;
}

/// Součet hodnot bez dvojího započtení překrývajících se intervalů.
///
/// Záznam se započítá POMĚRNOU částí podle toho, kolik z jeho intervalu ještě
/// nikdo nepokryl (celý překryv → 0, půlka venku → půlka hodnoty). Proto se
/// neztratí ani „hodinky měřily do 12:10, telefon 12:00–12:20".
int sumWithoutOverlap(List<SourceSample> samples) {
  final coverage = IntervalCoverage();
  var total = 0.0;
  for (final s in orderBySourcePriority(samples)) {
    final from = s.from.millisecondsSinceEpoch;
    final to = s.to.millisecondsSinceEpoch;
    if (to <= from) {
      // Okamžitý záznam (nulová délka): duplicita = tentýž časový bod.
      if (coverage.claimMillis(from, from + 1) > 0) total += s.value;
      continue;
    }
    final uncovered = coverage.claimMillis(from, to);
    if (uncovered <= 0) continue;
    total += s.value * (uncovered / (to - from));
  }
  return total.round();
}

/// Dedup okamžitých vzorků (tep, SpO2) na (metrika, přesný čas).
///
/// Dvě různé hodnoty ve stejný okamžik jsou dva odhady TÉHOŽ jevu, ne dvě
/// měření — vyhraje zdroj s vyšší prioritou. Cokoli s jiným časem zůstává,
/// i kdyby to bylo o vteřinu vedle.
List<SourceSample> dedupInstant(List<SourceSample> samples) {
  final seen = <String>{};
  final out = <SourceSample>[];
  for (final s in orderBySourcePriority(samples)) {
    final key = '${s.metric}|${s.from.toUtc().microsecondsSinceEpoch}';
    if (seen.add(key)) out.add(s);
  }
  out.sort((a, b) => a.from.compareTo(b.from));
  return out;
}
