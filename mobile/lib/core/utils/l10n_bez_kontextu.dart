// ⭐ l10n (17. 11. 2026): texty mimo widgety (cubity, služby, notifikace),
// kde není `BuildContext`.
//
// Pořadí zdrojů jazyka:
//  1. hlavní isolát: [AppSettingsNotifier.locale] (GetIt),
//  2. jinak zrcadlo jazyka v prefs (`SupplyMonitorService.kLangKey`, plní ho
//     hlavní isolát) — jen u asynchronní [l10nProNotifikace],
//  3. jinak čeština (dosavadní chování).
// ⛔ Nikdy nehází. Česká podoba textů je v ARB beze změny (byte po bytu).
import 'package:flutter/widgets.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/l10n/app_localizations.dart';

const Set<String> _podporovane = {'cs', 'en', 'sk'};

/// Klíč zrcadla jazyka v plain prefs (= `SupplyMonitorService.kLangKey`).
const String kZrcadloJazykaKlic = 'supply_lang';

AppLocalizations _pro(String? jazyk) => lookupAppLocalizations(
      Locale(_podporovane.contains(jazyk) ? jazyk! : 'cs'),
    );

String? _jazykAplikace() {
  try {
    final gi = GetIt.instance;
    if (gi.isRegistered<AppSettingsNotifier>()) {
      return gi<AppSettingsNotifier>().locale.languageCode;
    }
  } catch (_) {}
  return null;
}

/// Synchronně: jazyk aplikace z hlavního isolátu, jinak čeština.
AppLocalizations l10nBezKontextu() => _pro(_jazykAplikace());

/// Pro notifikace (i z background isolátu): jazyk aplikace, jinak zrcadlo
/// v prefs, jinak čeština.
Future<AppLocalizations> l10nProNotifikace({SharedPreferences? prefs}) async {
  final jazyk = _jazykAplikace();
  if (jazyk != null) return _pro(jazyk);
  try {
    final p = prefs ?? await SharedPreferences.getInstance();
    return _pro(p.getString(kZrcadloJazykaKlic));
  } catch (_) {
    return _pro(null);
  }
}
