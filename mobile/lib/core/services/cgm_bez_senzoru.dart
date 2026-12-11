/// 🩸 U12 / B2 (zkušebna U11, 18. 10. 2026): pravdivý text „není přihlášený
/// žádný senzor".
///
/// PROBLÉM: pruh na Přehledu i notifikace (id 41) tvrdily *„nefungují hodnoty
/// v reálném čase ani alarmy"* pokaždé, když v TELEFONU nebyl přihlášený Libre
/// ani Dexcom. Ve zkušebně (B1 tabulka) přitom hodnoty chodily ze SERVERU
/// a alarmy z nich chodily taky (hypo 4,0 v 21:33). Tvrzení „alarmy
/// nefungují" tak bylo nepravdivé (DK11 — nic nesmí tvrdit víc, než víme).
///
/// ŘEŠENÍ: „alarmy nefungují" se říká JEN tehdy, když za posledních
/// [kCgmNedavnaDataOkno] nepřišla žádná hodnota CGM. Když hodnoty chodí (ze
/// serveru), text říká pravdu: v telefonu senzor není, hodnoty jdou jen ze
/// serveru se zpožděním a alarmy se počítají z nich.
///
/// ⛔ Alarmová logika (prahy, kontrola ztráty signálu, kanály) se tu NEMĚNÍ —
/// jen podmínka a text pruhu / notifikace. ⛔ Čisté funkce bez I/O.
library;

import 'package:flutter/widgets.dart' show Locale;

import 'package:mobile/l10n/app_localizations.dart';

/// 🌐 Z6 (web 24. 11. 2026, majitel „ano, udělej bod 3“): texty jsou v ARB
/// (`z6PruhInfo` / `z6PruhPoplach` / `z6NotifInfo` / `z6NotifPoplach` /
/// `z6ZdrojeSpojka`). Bez [AppLocalizations] (testy, starší volání) ⇒ čeština
/// — česká znění jsou v ARB byte po bytu stejná jako dřív natvrdo.
AppLocalizations _l(AppLocalizations? l10n) =>
    l10n ?? lookupAppLocalizations(const Locale('cs'));

/// Okno „hodnoty CGM chodí". 30 min = dvojnásobek nejdelšího běžného cyklu
/// pozadí (WorkManager à 15 min), aby jeden zpožděný cyklus nepřepnul text
/// na poplašný. Ztrátu signálu (> 15 min) dál hlásí vlastní notifikace.
const Duration kCgmNedavnaDataOkno = Duration(minutes: 30);

/// Tolerance „měření z budoucnosti" (posun hodin telefonu × serveru).
const Duration _kTolerancePosunuHodin = Duration(minutes: 5);

/// Přišla za posledních [okno] nějaká hodnota CGM?
///
/// [posledniMereniMs] = čas MĚŘENÍ nejnovější hodnoty (epoch ms), `null` nebo
/// ≤ 0 = žádná. Měření „z budoucnosti" víc než o pár minut se nebere (⛔
/// nevěřit nesmyslu ⇒ zůstane poplašný text — bezpečnější směr).
bool maNedavnaCgmData({
  required int? posledniMereniMs,
  required DateTime ted,
  Duration okno = kCgmNedavnaDataOkno,
}) {
  if (posledniMereniMs == null || posledniMereniMs <= 0) return false;
  final stari =
      ted.difference(DateTime.fromMillisecondsSinceEpoch(posledniMereniMs));
  if (stari < -_kTolerancePosunuHodin) return false;
  return stari <= okno;
}

/// Novější ze dvou časů měření (epoch ms); `null`, když nejsou oba.
int? novejsiMereniMs(int? a, int? b) {
  if (a == null || a <= 0) return (b != null && b > 0) ? b : null;
  if (b == null || b <= 0) return a;
  return a > b ? a : b;
}

/// Text červeného / žlutého pruhu na Přehledu („žádný živý senzor").
/// [zdroje] = „Libre ani Dexcom" (z registru zdrojů).
String textPruhuBezSenzoru({
  required String zdroje,
  required bool nedavnaData,
  AppLocalizations? l10n,
}) =>
    nedavnaData
        ? _l(l10n).z6PruhInfo(zdroje)
        : _l(l10n).z6PruhPoplach(zdroje);

/// Tělo notifikace id 41 pro stav „žádný živý senzor" (bez jiného příznaku).
///
/// 🔌 SYAI (S1, 27. 10. 2026): [zdroje] volitelně (výchozí = dnešní text
/// beze změny); fáze 2 sem z pozadí pošle `spojZdrojeDoVety` nad registrem.
String textNotifikaceBezSenzoru({
  required bool nedavnaData,
  String? zdroje,
  AppLocalizations? l10n,
}) {
  final z = zdroje ?? spojZdrojeDoVety(const ['Libre', 'Dexcom'], l10n: l10n);
  return nedavnaData ? _l(l10n).z6NotifInfo(z) : _l(l10n).z6NotifPoplach(z);
}

/// Je text pruhu jen INFORMACE (hodnoty i alarmy jdou, chybí jen senzor
/// v telefonu)? ⇒ pruh žlutě, ⛔ ne červeně (červená patří stavům, kdy alarmy
/// opravdu neběží — jinak by uživatele naučila červenou přehlížet).
/// 🌐 Z6: pozná informativní větu ve VŠECH jazycích (začátek věty před
/// `({zdroje})` z ARB) — dřív jen česká předpona.
bool jePruhBezSenzoruInformativni(String zprava) {
  for (final jazyk in const ['cs', 'en', 'sk']) {
    final vzor = lookupAppLocalizations(Locale(jazyk)).z6PruhInfo('\u0000');
    final predpona = vzor.substring(0, vzor.indexOf('\u0000')).trimRight();
    if (predpona.isNotEmpty && zprava.startsWith(predpona)) return true;
  }
  return false;
}

/// 🔌 SYAI (S1, 27. 10. 2026): vyjmenování zdrojů z registru do věty —
/// `['Libre', 'Dexcom']` ⇒ „Libre ani Dexcom" (beze změny proti dnešku),
/// tři ⇒ „Libre, Dexcom ani Syai" (dřív by `join(' ani ')` dal „Libre ani
/// Dexcom ani Syai"). Prázdný seznam ⇒ prázdný řetězec.
String spojZdrojeDoVety(List<String> zdroje, {AppLocalizations? l10n}) {
  if (zdroje.isEmpty) return '';
  if (zdroje.length == 1) return zdroje.first;
  final hlava = zdroje.sublist(0, zdroje.length - 1).join(', ');
  return '$hlava ${_l(l10n).z6ZdrojeSpojka} ${zdroje.last}';
}
