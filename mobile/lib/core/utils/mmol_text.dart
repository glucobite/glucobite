// 🔢 1611 (28. 10. 2026): glykémie (mmol/L) v UI s desetinnou ČÁRKOU podle
// jazyka — cs/sk „7,8", en „7.8". Stejné pravidlo jako
// `InsulinEntryPage.formatUnits` / `formatIobU` a alarmy (`alarmMmol`,
// K-U14-2 — ty jsou jen česky, proto vždy čárka).
//
// ⛔⛔ JEN ZOBRAZENÍ. Hodnota ani zaokrouhlení se nemění (stejné
// `toStringAsFixed`, jen jiný oddělovač). ⛔ Nepoužívat pro text do polí
// formuláře, který se pak parsuje (`double.parse`), ani pro data na server.
import 'package:flutter/widgets.dart';

/// `7,8` (cs / sk / cokoli jiného než en) nebo `7.8` (en).
String mmolText(double v, String jazyk, {int mista = 1}) {
  final s = v.toStringAsFixed(mista);
  return jazyk == 'en' ? s : s.replaceAll('.', ',');
}

/// 🔢 Z5 (28. 10. 2026): HOTOVÝ text z funkce, na kterou se nesahá
/// (např. rozpad korekce z `bolus_calculator_api_client.dart`) — tečka
/// MEZI ČÍSLICEMI ⇒ čárka (cs / sk); en beze změny. ⛔ Jen zobrazení.
String desetinnaCarkaVTextu(String text, String jazyk) => jazyk == 'en'
    ? text
    : text.replaceAllMapped(
        RegExp(r'(\d)\.(\d)'),
        (m) => '${m[1]},${m[2]}',
      );

/// [desetinnaCarkaVTextu] podle jazyka aplikace v [context] (bez
/// lokalizace ⇒ en, beze změny).
String desetinnaCarkaVTextuUi(BuildContext context, String text) =>
    desetinnaCarkaVTextu(
      text,
      Localizations.maybeLocaleOf(context)?.languageCode ?? 'en',
    );

/// [mmolText] podle jazyka aplikace v [context]. Bez lokalizace (holé
/// testovací obaly) ⇒ jako en (tečka, dnešní chování).
String mmolUi(BuildContext context, double v, {int mista = 1}) =>
    mmolText(
      v,
      Localizations.maybeLocaleOf(context)?.languageCode ?? 'en',
      mista: mista,
    );
