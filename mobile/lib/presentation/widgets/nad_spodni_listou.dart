import 'package:flutter/material.dart';

// ════════════════════════════════════════════════════════════════════════
// 🔴 U6-1 (13. 10. 2026, přejímací test majitele): centrální „+" (FAB)
// překrýval obsah.
//
// PROČ: shell (`MainScaffold`, StatefulShellRoute.indexedStack) má FAB
// `centerDocked` a výchozí `resizeToAvoidBottomInset` ⇒
//   1) s otevřenou klávesnicí FAB „vyjel" nad klávesnici doprostřed obsahu;
//   2) stránky otevřené přes `Navigator.push(context, …)` z obrazovky ve
//      větvi (katalog → asistent / import / detail jídla / hledání) se
//      vykreslily V NAVIGÁTORU VĚTVE ⇒ pod lištou a pod FABem.
//
// OPRAVA:
//   1) [fabMimoKlavesnici] — s otevřenou klávesnicí se FAB nezobrazí
//      (lišta zůstává; po zavření klávesnice se FAB vrátí);
//   2) [otevritPresCelouObrazovku] — celoobrazovkové podstránky jdou na
//      KOŘENOVÝ navigátor ⇒ zakryjí lištu i FAB. Výsledek `pop(result)` se
//      vrací stejně jako dřív. Zpět řeší `MainScaffold._handleBack`
//      (`rootNav.canPop()` ⇒ popne podstránku).
// ⛔ Alarmů ani výpočtu dávky se netýká.
// ════════════════════════════════════════════════════════════════════════

// ════════════════════════════════════════════════════════════════════════
// ⭐ RUN10 (13. 11. 2026, majitel): „behem toho prochazeni pruvodce ->
// tlacitka jsou v nekterych krocich zakryta tim plus uprostred".
// Průvodce darováním má tlačítka (Zpět / Pokračovat / Zavřít / Vytvořit)
// v dolní liště stránky — přesně tam, kam vyčnívá horní půlka „+".
// ⇒ Na obrazovkách darování dat (`/donation…`, i jejich podstránky
// otevřené přes `Navigator.push` — adresa zůstává `/donation…`) se „+"
// neukazuje. Spodní lišta záložek zůstává (Přehled je na jedno ťuknutí).
// ⛔ Alarmů ani výpočtu dávky se netýká.
// ════════════════════════════════════════════════════════════════════════

/// Cesty, na kterých shell plovoucí „+" neukazuje (darování dat).
bool bezFabuNaCeste(String cesta) =>
    cesta == '/donation' || cesta.startsWith('/donation/');

/// FAB shellu, nebo `null`, když je otevřená klávesnice.
Widget? fabMimoKlavesnici(BuildContext context, Widget fab) =>
    MediaQuery.viewInsetsOf(context).bottom > 0 ? null : fab;

/// Otevře celoobrazovkovou podstránku NAD spodní lištou a FABem
/// (kořenový navigátor). Vrací výsledek `Navigator.pop(result)`.
Future<T?> otevritPresCelouObrazovku<T>(
  BuildContext context,
  WidgetBuilder builder,
) =>
    Navigator.of(context, rootNavigator: true).push<T>(
      MaterialPageRoute<T>(builder: builder),
    );
