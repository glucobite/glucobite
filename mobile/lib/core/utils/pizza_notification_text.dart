/// ⭐ B8.3 (medicínský audit 2026-10, M-042, M-043, M-044; 2. 10. 2026):
/// text notifikace druhé (pizza) dávky — ČISTÁ funkce [pizzaNotifikace].
///
/// Rozhodnutí majitele (runbook B8, kola 1–2, 6; NOC-OTAZKY B24, B27, B36):
///  * „obvyklá" místo „doporučeno" (⛔ slovo „Doporučeno" se nepoužívá),
///  * dávky podané PO první dávce ukázat, odečíst a napsat, že jsou odečtené,
///  * aktuální CGM a aktivní inzulin — ⭐ B24 záložní varianta: pozadí nemá
///    databázi, text se sestaví PŘI NAPLÁNOVÁNÍ a nese ČAS MĚŘENÍ
///    ([zPlanovani] = `true` ⇒ „stav při naplánování"),
///  * výrazná poznámka JEN při CGM < 4,5 (varianta C), doporučení místo
///    tlačítka, věta u zpětně zapsaného jídla (B27: čas zápisu jídla),
///  * nad osobním maximem a nad 40 % denní dávky jen upozornit (B8.4),
///  * bez čísla ⇒ vysvětlení (`SecondDoseExplainer`) + „Rozhodni podle
///    glykémie.".
///
/// ⛔ Nic tu nepočítá dávku. Číslo [obvyklaDavka] přichází ze serveru;
/// jediná aritmetika je odečet už podaných dávek pro ZOBRAZENÍ
/// („zbývá max(0, X − Y)"), jak to majitel rozhodl (M-042). Zodpovědnost za
/// dávku nese uživatel (M-043, M-044 ⇒ jen informace).
library;

/// Titulek + text notifikace.
class PizzaNotifikace {
  final String title;
  final String body;

  const PizzaNotifikace({required this.title, required this.body});
}

/// Práh „výrazné poznámky" (varianta C): CGM pod touto hodnotou (mmol/l).
const double pizzaNizkaGlykemie = 4.5;

/// CGM starší než tohle se v textu neuvádí jako aktuální (B12.4: 15 min).
const Duration pizzaMaxStariCgm = Duration(minutes: 15);

/// Jídlo zapsané víc než tohle po čase jídla = „zapsané zpětně".
const Duration pizzaZpetnyZapis = Duration(minutes: 30);

String _hhmm(DateTime t) =>
    '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

String _u(double v, String jazyk) {
  final s = v.toStringAsFixed(1);
  return jazyk == 'en' ? s : s.replaceAll('.', ',');
}

/// „z 1 jídla" / „z 3 jídel" (cs), „z 1 jedla" / „z 3 jedál" (sk).
String _zJidel(int n, String jazyk) {
  switch (jazyk) {
    case 'en':
      return 'from $n ${n == 1 ? 'meal' : 'meals'}';
    case 'sk':
      return 'z $n ${n == 1 ? 'jedla' : 'jedál'}';
    default:
      return 'z $n ${n == 1 ? 'jídla' : 'jídel'}';
  }
}

/// Sestaví notifikaci druhé dávky. Viz knihovní komentář nahoře.
///
/// * [obvyklaDavka] = X ze serveru (`avg_second_dose`), `null` = číslo není
///   / server ho vědomě skryl ⇒ [vysvetleniBezCisla] + „Rozhodni podle
///   glykémie.".
/// * [pocetJidel] = N (`second_dose_sample_count`).
/// * [podanoPoPrvni] = Y — rychlé dávky (⛔ prostřik) podané po první dávce
///   jídla do okamžiku [ted].
/// * [cgm] / [sipka] / [casCgm] / [iob] — stav v okamžiku sestavení.
/// * [casZapisuJidla] + [obvyklyCas] — věta o zpětně zapsaném jídle.
PizzaNotifikace pizzaNotifikace({
  required DateTime ted,
  String? jidlo,
  DateTime? casJidla,
  double? obvyklaDavka,
  int pocetJidel = 0,
  double podanoPoPrvni = 0,
  double? cgm,
  String? sipka,
  DateTime? casCgm,
  double? iob,
  double? osobniMax,
  bool nadOsobnimMax = false,
  double? tddAvg,
  bool nadTdd40 = false,
  DateTime? casZapisuJidla,
  DateTime? obvyklyCas,
  String? vysvetleniBezCisla,
  bool zPlanovani = false,
  bool sCgmRadkem = true,
  String jazyk = 'cs',
}) {
  final t = _Texty.pro(jazyk);
  final nazev = (jidlo != null && jidlo.trim().isNotEmpty) ? jidlo.trim() : null;

  // ── titulek ────────────────────────────────────────────────────────────
  final String title;
  if (nazev != null && casJidla != null) {
    title = '🍕 ${t.titulek} — $nazev (${_hhmm(casJidla)})';
  } else if (nazev != null) {
    title = '🍕 ${t.titulek} — $nazev';
  } else if (casJidla != null) {
    title = '🍕 ${t.titulek} — ${t.jidloV} ${_hhmm(casJidla)}';
  } else {
    title = '🍕 ${t.titulek}';
  }

  // Čerstvé CGM (≤ 15 min, ⛔ ne z budoucnosti); jinak „CGM teď nemám".
  final double? g = (cgm != null &&
          casCgm != null &&
          !casCgm.isAfter(ted.add(const Duration(minutes: 1))) &&
          ted.difference(casCgm) <= pizzaMaxStariCgm)
      ? cgm
      : null;
  final DateTime? casG = g != null ? casCgm : null;

  final radky = <String>[];

  // ── varianta C: výrazná poznámka jen při CGM < 4,5 ─────────────────────
  if (g != null && casG != null && g < pizzaNizkaGlykemie) {
    radky.add(t.nizko(_u(g, jazyk), zPlanovani ? _hhmm(casG) : null));
  }

  // ── číslo ──────────────────────────────────────────────────────────────
  final x = obvyklaDavka;
  if (x != null && x > 0) {
    final zN = pocetJidel > 0 ? _zJidel(pocetJidel, jazyk) : null;
    radky.add(t.obvykla(_u(x, jazyk), zN));
    final y = podanoPoPrvni;
    if (y > 0) {
      final zbyva = x - y > 0 ? x - y : 0.0;
      radky.add(t.odecteno(_u(y, jazyk), _u(zbyva, jazyk)));
    }
    if (nadOsobnimMax && osobniMax != null) {
      radky.add(t.nadMax(_u(osobniMax, jazyk)));
    }
    if (nadTdd40 && tddAvg != null) {
      radky.add(t.nadTdd40(_u(x, jazyk), _u(tddAvg, jazyk)));
    }
  } else {
    final v = vysvetleniBezCisla?.trim();
    if (v != null && v.isNotEmpty) radky.add(v);
    radky.add(t.rozhodni);
  }

  // ── CGM + aktivní inzulin (s časem měření) ─────────────────────────────
  final iobText = iob != null ? _u(iob, jazyk) : null;
  // [sCgmRadkem] = false: stav z okamžiku naplánování neznáme (plán ze
  // starší verze) ⇒ řádek vynechat.
  if (sCgmRadkem && g != null && casG != null) {
    final s = (sipka != null && sipka.trim().isNotEmpty) ? ' ${sipka.trim()}' : '';
    radky.add(
      t.cgm(
        '${_u(g, jazyk)}$s',
        _hhmm(casG),
        iobText,
        zPlanovani: zPlanovani,
      ),
    );
  } else if (sCgmRadkem) {
    radky.add(
      t.cgmChybi(
        casCgm != null ? _hhmm(casCgm) : null,
        iobText,
        zPlanovani: zPlanovani,
      ),
    );
  }

  // ── jídlo zapsané zpětně (B27) ─────────────────────────────────────────
  if (casJidla != null &&
      casZapisuJidla != null &&
      obvyklyCas != null &&
      casZapisuJidla.difference(casJidla) > pizzaZpetnyZapis &&
      !obvyklyCas.isAfter(ted)) {
    radky.add(t.zpetne(_hhmm(obvyklyCas)));
  }

  return PizzaNotifikace(title: title, body: radky.join('\n'));
}

/// Texty cs / en / sk (B36 — překlad agenta; ⚠️ k revizi majitelem).
class _Texty {
  final String titulek;
  final String jidloV;
  final String rozhodni;
  final String Function(String g, String? kdy) nizko;
  final String Function(String x, String? zN) obvykla;
  final String Function(String y, String zbyva) odecteno;
  final String Function(String m) nadMax;
  final String Function(String d, String s) nadTdd40;
  final String Function(String g, String kdy, String? iob, {required bool zPlanovani}) cgm;
  final String Function(String? posledni, String? iob, {required bool zPlanovani})
      cgmChybi;
  final String Function(String obvykly) zpetne;

  const _Texty({
    required this.titulek,
    required this.jidloV,
    required this.rozhodni,
    required this.nizko,
    required this.obvykla,
    required this.odecteno,
    required this.nadMax,
    required this.nadTdd40,
    required this.cgm,
    required this.cgmChybi,
    required this.zpetne,
  });

  static _Texty pro(String jazyk) {
    switch (jazyk) {
      case 'en':
        return _en;
      case 'sk':
        return _sk;
      default:
        return _cs;
    }
  }

  static final _cs = _Texty(
    titulek: 'Pizza dávka',
    jidloV: 'jídlo v',
    rozhodni: 'Rozhodněte podle glykémie.',
    nizko: (g, kdy) => kdy == null
        ? '⚠️ Glykémie je nízko ($g). Dávku řídíte vy — zvažte odložit o '
            '15–30 min nebo nejdřív něco malého sníst.'
        : '⚠️ Glykémie byla v $kdy nízko ($g). Dávku řídíte vy — zvažte odložit '
            'o 15–30 min nebo nejdřív něco malého sníst.',
    obvykla: (x, zN) => 'Obvyklá druhá dávka: $x U${zN != null ? ' ($zN)' : ''}.',
    odecteno: (y, zbyva) =>
        'Po jídle už podáno $y U → zbývá $zbyva U (odečteno).',
    nadMax: (m) =>
        '⚠️ Vyšší než vaše dosavadní druhá dávka u tohoto jídla (max. $m U).',
    nadTdd40: (d, s) =>
        '⚠️ $d U je víc než 40 % vaší průměrné denní dávky ($s U).',
    cgm: (g, kdy, iob, {required zPlanovani}) {
      final i = iob != null ? ', aktivní inzulin $iob U' : '';
      return zPlanovani
          ? 'Při naplánování: CGM $g ($kdy)$i.'
          : 'Teď: CGM $g ($kdy)$i.';
    },
    cgmChybi: (posledni, iob, {required zPlanovani}) {
      final p = posledni != null ? ' (poslední $posledni)' : '';
      final i = iob != null ? ' Aktivní inzulin $iob U.' : '';
      return zPlanovani
          ? 'Při naplánování CGM nebylo k dispozici$p.$i'
          : 'CGM teď nemám$p.$i';
    },
    zpetne: (obvykly) => 'Jídlo zapsané zpětně — obvyklý čas druhé dávky '
        '($obvykly) už uplynul, zohledněte to.',
  );

  static final _en = _Texty(
    titulek: 'Pizza dose',
    jidloV: 'meal at',
    rozhodni: 'Decide based on your glucose.',
    nizko: (g, kdy) => kdy == null
        ? '⚠️ Glucose is low ($g). The dose is your call — consider waiting '
            '15–30 min or eating something small first.'
        : '⚠️ Glucose was low at $kdy ($g). The dose is your call — consider '
            'waiting 15–30 min or eating something small first.',
    obvykla: (x, zN) => 'Usual second dose: $x U${zN != null ? ' ($zN)' : ''}.',
    odecteno: (y, zbyva) =>
        'Already given after the meal: $y U → $zbyva U left (subtracted).',
    nadMax: (m) =>
        '⚠️ Higher than your largest second dose for this meal so far '
        '(max. $m U).',
    nadTdd40: (d, s) =>
        '⚠️ $d U is more than 40 % of your average daily dose ($s U).',
    cgm: (g, kdy, iob, {required zPlanovani}) {
      final i = iob != null ? ', insulin on board $iob U' : '';
      return zPlanovani
          ? 'When scheduled: CGM $g ($kdy)$i.'
          : 'Now: CGM $g ($kdy)$i.';
    },
    cgmChybi: (posledni, iob, {required zPlanovani}) {
      final p = posledni != null ? ' (last $posledni)' : '';
      final i = iob != null ? ' Insulin on board $iob U.' : '';
      return zPlanovani
          ? 'No current CGM when scheduled$p.$i'
          : 'No current CGM$p.$i';
    },
    zpetne: (obvykly) => 'Meal logged late — the usual time of the second '
        'dose ($obvykly) has already passed, take that into account.',
  );

  static final _sk = _Texty(
    titulek: 'Pizza dávka',
    jidloV: 'jedlo o',
    rozhodni: 'Rozhodnite podľa glykémie.',
    nizko: (g, kdy) => kdy == null
        ? '⚠️ Glykémia je nízko ($g). Dávku riadite vy — zvážte odložiť o '
            '15–30 min alebo najprv zjesť niečo malé.'
        : '⚠️ Glykémia bola o $kdy nízko ($g). Dávku riadite vy — zvážte '
            'odložiť o 15–30 min alebo najprv zjesť niečo malé.',
    obvykla: (x, zN) => 'Obvyklá druhá dávka: $x U${zN != null ? ' ($zN)' : ''}.',
    odecteno: (y, zbyva) =>
        'Po jedle už podané $y U → zostáva $zbyva U (odpočítané).',
    nadMax: (m) =>
        '⚠️ Vyššia než vaša doterajšia druhá dávka pri tomto jedle '
        '(max. $m U).',
    nadTdd40: (d, s) =>
        '⚠️ $d U je viac než 40 % vašej priemernej dennej dávky ($s U).',
    cgm: (g, kdy, iob, {required zPlanovani}) {
      final i = iob != null ? ', aktívny inzulín $iob U' : '';
      return zPlanovani
          ? 'Pri naplánovaní: CGM $g ($kdy)$i.'
          : 'Teraz: CGM $g ($kdy)$i.';
    },
    cgmChybi: (posledni, iob, {required zPlanovani}) {
      final p = posledni != null ? ' (posledné $posledni)' : '';
      final i = iob != null ? ' Aktívny inzulín $iob U.' : '';
      return zPlanovani
          ? 'Pri naplánovaní CGM nebolo k dispozícii$p.$i'
          : 'CGM teraz nemám$p.$i';
    },
    zpetne: (obvykly) => 'Jedlo zapísané spätne — obvyklý čas druhej dávky '
        '($obvykly) už uplynul, zohľadnite to.',
  );
}
