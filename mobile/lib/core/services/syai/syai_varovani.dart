/// 🔌 SYAI (S1, 27. 10. 2026): ověření, že hodnoty jsou z oficiální aplikace
/// Syai — ⭐ JEN VAROVÁNÍ, ⛔ NIKDY blokace.
///
/// ## Rozhodnutí majitele 25. 10. 2026 (doslova)
/// *„ok s tim overovanim ale jen abychom nebyli papezstejsi nez papez...
/// udelal bych to mozna tak, ze by to CGM hodnotu furt bralo - pro jistotu -
/// co kdyby to overovani nefungovalo a treba by jen vyskocila notifikace ve
/// smyslu -> hele vypada to ze CGM hodnoty nejsou uplne z aplikace Syai ->
/// proverte to prosim"*
///
/// ⇒ Hodnota ze Syai se BERE VŽDY (graf, alarmy, hodinky i návrh dávky —
/// stejně jako Libre / Dexcom). Tady se jen rozhodne, jestli svítí varování
/// (pruh v appce + jedna notifikace při změně stavu, nejvýš 1× / 24 h).
///
/// ## Co se kontroluje (runbook vlny §3.5, Q5 b–c)
///   1. odesílatel (Android 14+, jen když ho appka Syai sdílí): jiný balíček
///      než `com.syai.tag` ⇒ varování; `null` = nevíme ⇒ samo o sobě nic,
///   2. `com.syai.tag` je nainstalovaná (otisk podpisu z přijímače ≠ null),
///   3. otisk podpisu = očekávaný (z buildu, nebo uložený z první hodnoty —
///      „důvěra při prvním použití"; pozdější změna ⇒ varování),
///   4. věrohodný rytmus: ≥ [SyaiKlice.rytmusMaxMereniVOkne] různých měření
///      v okně [SyaiKlice.rytmusOkno] ⇒ varování (senzor měří à 5 min).
///
/// ⛔ Čisté funkce bez I/O (stav ukládá volající přes [SyaiVarovaniStav]).
library;

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';

/// Proč svítí varování (diagnostika + text v appce).
enum SyaiDuvodVarovani {
  /// Android 14+ ohlásil jiného odesílatele než `com.syai.tag`.
  ciziOdesilatel,

  /// Aplikace Syai v telefonu není (nebo není vidět).
  appkaSyaiChybi,

  /// Aplikace Syai má jiný podpis, než jaký jsme si uložili.
  jinyPodpis,

  /// Měření chodí hustěji, než senzor měří.
  neverohodnyRytmus,
}

/// Výsledek ověření jedné dávky z fronty.
class SyaiVysledekOvereni {
  const SyaiVysledekOvereni({
    required this.duvody,
    this.otiskKUlozeni,
  });

  /// Prázdné = vše v pořádku.
  final Set<SyaiDuvodVarovani> duvody;

  /// Neměli jsme očekávaný otisk ⇒ volající ho uloží (důvěra při prvním
  /// použití). `null` = nic neukládat.
  final String? otiskKUlozeni;

  bool get varovani => duvody.isNotEmpty;

  String get stav =>
      varovani ? SyaiKlice.stavOvereniVarovani : SyaiKlice.stavOvereniOk;
}

/// Normalizace otisku: malá písmena, bez dvojteček a mezer (otisk z
/// `apksigner` / Play Console se píše `AB:CD:…`).
String normalizujOtisk(String? otisk) {
  if (otisk == null) return '';
  return otisk
      .split(',')
      .map((d) => d.replaceAll(RegExp(r'[\s:]'), '').toLowerCase())
      .where((d) => d.isNotEmpty)
      .toList()
      .join(',');
}

/// Vyhodnoť varování pro [polozky] (jedna dávka z fronty).
///
/// [ocekavanyOtisk] = uložený otisk; [otiskZKonfigurace] (build) má přednost.
/// [nedavneDatumyMs] = časy měření Syai, které už jsou v DB (pro rytmus přes
/// hranici dávek); smí být prázdné.
SyaiVysledekOvereni vyhodnotOvereni({
  required List<SyaiPolozka> polozky,
  required String? ocekavanyOtisk,
  String otiskZKonfigurace = SyaiKlice.otiskZKonfigurace,
  Iterable<int> nedavneDatumyMs = const <int>[],
}) {
  final duvody = <SyaiDuvodVarovani>{};
  if (polozky.isEmpty) {
    return SyaiVysledekOvereni(duvody: duvody);
  }

  final zKonfigurace = normalizujOtisk(otiskZKonfigurace);
  var ocekavany =
      zKonfigurace.isNotEmpty ? zKonfigurace : normalizujOtisk(ocekavanyOtisk);
  String? kUlozeni;

  for (final p in polozky) {
    final odesilatel = p.odesilatel;
    if (odesilatel != null &&
        odesilatel.isNotEmpty &&
        odesilatel != SyaiKlice.balicekSyai) {
      duvody.add(SyaiDuvodVarovani.ciziOdesilatel);
    }
    final podpis = normalizujOtisk(p.podpisSha256);
    if (podpis.isEmpty) {
      duvody.add(SyaiDuvodVarovani.appkaSyaiChybi);
      continue;
    }
    if (ocekavany.isEmpty) {
      // Důvěra při prvním použití: první viděný otisk se uloží.
      ocekavany = podpis;
      kUlozeni = podpis;
    } else if (podpis != ocekavany) {
      duvody.add(SyaiDuvodVarovani.jinyPodpis);
    }
  }

  if (_neverohodnyRytmus(<int>{
    ...nedavneDatumyMs,
    for (final p in polozky) (p.dateMs ~/ 1000) * 1000,
  })) {
    duvody.add(SyaiDuvodVarovani.neverohodnyRytmus);
  }

  return SyaiVysledekOvereni(duvody: duvody, otiskKUlozeni: kUlozeni);
}

/// ≥ N různých měření v okně ⇒ nevěrohodné.
bool _neverohodnyRytmus(Set<int> datumyMs) {
  if (datumyMs.length < SyaiKlice.rytmusMaxMereniVOkne) return false;
  final serazene = datumyMs.toList()..sort();
  final okno = SyaiKlice.rytmusOkno.inMilliseconds;
  const n = SyaiKlice.rytmusMaxMereniVOkne;
  for (var i = 0; i + n - 1 < serazene.length; i++) {
    if (serazene[i + n - 1] - serazene[i] < okno) return true;
  }
  return false;
}

/// Má odejít notifikace? Jen při PŘECHODU do varování a nejvýš 1× za
/// [SyaiKlice.varovaniNejvysJednouZa] (DK11: nespamovat).
bool maOdejitNotifikaceVarovani({
  required String? predchoziStav,
  required String novyStav,
  required int? posledniNotifikaceMs,
  required DateTime ted,
}) {
  if (novyStav != SyaiKlice.stavOvereniVarovani) return false;
  if (predchoziStav == SyaiKlice.stavOvereniVarovani) return false;
  if (posledniNotifikaceMs == null) return true;
  final od = ted.difference(
    DateTime.fromMillisecondsSinceEpoch(posledniNotifikaceMs),
  );
  return od >= SyaiKlice.varovaniNejvysJednouZa;
}

/// Uložený stav varování (prefs, §3.3).
class SyaiVarovaniStav {
  SyaiVarovaniStav._();

  static String? stav(SharedPreferences prefs) =>
      prefs.getString(SyaiKlice.prefVarovaniStav);

  /// Svítí varování? (pruh v appce, řádek na kartě dávky — fáze 2)
  static bool svitiVarovani(SharedPreferences prefs) =>
      (prefs.getBool(SyaiKlice.prefZapnuto) ?? false) &&
      stav(prefs) == SyaiKlice.stavOvereniVarovani;

  /// Zapíše výsledek ověření. Vrací `true`, když má odejít notifikace
  /// (a rovnou zapíše čas notifikace — volající ji POŠLE).
  static Future<bool> uloz({
    required SharedPreferences prefs,
    required SyaiVysledekOvereni vysledek,
    required DateTime ted,
  }) async {
    final otisk = vysledek.otiskKUlozeni;
    if (otisk != null) {
      await prefs.setString(SyaiKlice.prefOtiskPodpisu, otisk);
    }
    final predchozi = stav(prefs);
    final oznamit = maOdejitNotifikaceVarovani(
      predchoziStav: predchozi,
      novyStav: vysledek.stav,
      posledniNotifikaceMs: prefs.getInt(SyaiKlice.prefVarovaniCas),
      ted: ted,
    );
    if (predchozi != vysledek.stav) {
      await prefs.setString(SyaiKlice.prefVarovaniStav, vysledek.stav);
    }
    if (oznamit) {
      await prefs.setInt(
        SyaiKlice.prefVarovaniCas,
        ted.millisecondsSinceEpoch,
      );
    }
    return oznamit;
  }
}
