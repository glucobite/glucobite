import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/l10n/app_localizations.dart';

/// T1-04 / O1 A (29. 9. 2026): co udělá ťuknutí na záložku spodní lišty.
///
/// 🗣️ Tester: *„zmáčkl jsem Menu a zůstala tam poslední položka, ne hlavní
/// menu"* (zůstal viset v „Propojování Garminu"). Majitel: *„po tom co
/// zmáčknu Menu, ať se ukáže Menu, ne poslední otevřená položka"*.
///
/// Pravidla (rozhodnutí O1 = A):
///  1. **Menu** z jiné záložky ⇒ vždy kořen Menu (`goBranch(…, initialLocation:
///     true)`). ⭐ B7 (M4, 30. 9. 2026): **Přehled** z jiné záložky taky vždy
///     hlavní stránka. Deník a Statistiky z jiné záložky ⇒ jako dřív (obnoví
///     poslední místo).
///  2. **Opětovné ťuknutí na už aktivní záložku** (jakoukoli) ⇒ návrat na její
///     začátek.
///  2b. ⭐ B7 (M3/M4): kdykoli se jde na kořen záložky, dostane kořenová
///     stránka signál [naZacatek] ⇒ Menu i Přehled se odscrollují nahoru
///     ([NavratNaZacatek]).
///  3. ⛔ **Rozpracovaný formulář se nikdy nezahodí potichu.** Když horní
///     stránka větve vypadá rozpracovaně ([vypadaRozpracovane]), chová se
///     ťuknutí přesně jako dřív: Menu z jiné záložky obnoví podstránku,
///     opětovné ťuknutí nic nezahodí (stránka, která si hlídá odchod přes
///     `PopScope`, dostane stejnou šanci jako při systémovém Zpět).
///
/// ⛔ Systémové Zpět se tu neřeší — to dál obsluhuje `MainScaffold._handleBack`
/// (jen jeho krok 1 je tu jako [zpetNadKorenemZalozky], RUN5-K9, kvůli testu).
class TabNavigace {
  TabNavigace._();

  /// Index záložky Přehled (pořadí větví v `app_router.dart`).
  static const int prehledIndex = 0;

  /// Index záložky Menu (pořadí větví v `app_router.dart`).
  static const int menuIndex = 3;

  /// Počet záložek spodní lišty.
  static const int pocetZalozek = 4;

  // ⭐ B7 (M3/M4, 30. 9. 2026): „odscrolluj na začátek".
  //
  // 🗣️ Tester: po návratu na Menu zůstalo Menu odscrollované tam, kde byl
  // naposled. Majitel: ťuknutí na Přehled ⇒ hlavní stránka nahoře na grafu
  // (i když už na Přehledu je — běžné „tap to top").
  // Signál = počítadlo na záložku; kořenová stránka si ho poslouchá přes
  // [NavratNaZacatek] a vrátí svůj seznam na začátek. ⛔ Posílá se JEN, když
  // se opravdu jde na kořen záložky (rozpracovaný formulář ⇒ nic).
  static final List<ValueNotifier<int>> _naZacatek =
      List<ValueNotifier<int>>.generate(
    pocetZalozek,
    (_) => ValueNotifier<int>(0),
  );

  /// Signál „vrať seznam kořenové stránky záložky [index] na začátek".
  static ValueNotifier<int> naZacatek(int index) => _naZacatek[index];

  /// Poslední signál [naZacatek] přišel z opětovného ťuknutí na už aktivní
  /// záložku (stránka je vidět ⇒ smí se odscrollovat plynule). Z jiné
  /// záložky ⇒ `false` (stránka je zatím mimo obrazovku ⇒ okamžitý skok).
  static bool get naposledyPlynule => _naposledyPlynule;
  static bool _naposledyPlynule = false;

  static void _poslatNaZacatek(int index, {required bool plynule}) {
    if (index < 0 || index >= _naZacatek.length) return;
    _naposledyPlynule = plynule;
    _naZacatek[index].value++;
  }

  /// 💉 B7 (M1): přepnutí záložky (spodní lišta i systémové Zpět na
  /// Přehled) — obrazovky v `IndexedStack` přežívají, tohle je pro ně
  /// „opuštění obrazovky" (Deník / Přehled pak znovu schovají dočasně
  /// ukázané prostřiky).
  static final ValueNotifier<int> zmenaZalozky = ValueNotifier<int>(0);

  /// Oznámí [zmenaZalozky] (volá i `MainScaffold._handleBack`).
  static void oznamitZmenuZalozky() => zmenaZalozky.value++;

  /// 🟠 RUN5-K9 (3. 11. 2026): krok 1 systémového Zpět v `MainScaffold`.
  ///
  /// 🗣️ Majitel: karta s výpočtem inzulinu zůstala otevřená a Zpět se
  /// „stalo" pod ní (vyjelo z katalogu jídel). PROČ: karta (N8) i dialog
  /// notifikace jsou na KOŘENOVÉM navigátoru, ale go_router 13.x
  /// (`GoRouterDelegate.popRoute`) dává přednost navigátoru větve, kdykoli
  /// může popnout — list / dialog na kořeni go_router nezná.
  ///
  /// Pořadí: cokoli nad shellem (list, dialog, stránka na kořeni) se zavře
  /// první ⇒ `true` (zpracováno). Jinak detail ve větvi ⇒ `false` (popne ho
  /// go_router jako dřív). Nic nad kořenem záložky ⇒ `null` (pokračuje
  /// logika záložek). ⛔ `maybePop` respektuje stránky, které si odchod
  /// hlídají (PopScope), stejně jako dřív go_router.
  static Future<bool?> zpetNadKorenemZalozky({
    required NavigatorState? rootNav,
    required NavigatorState? branchNav,
  }) async {
    if (rootNav != null && rootNav.canPop()) {
      await rootNav.maybePop();
      return true;
    }
    if (branchNav?.canPop() ?? false) return false;
    return null;
  }

  /// Obsluha ťuknutí na záložku [index].
  ///
  /// [branchNavigatorKeys] = klíče navigátorů větví ve stejném pořadí jako
  /// větve (v appce `AppRouter.branchNavigatorKeys`; v testu vlastní).
  static void onTabTapped({
    required StatefulNavigationShell shell,
    required int index,
    required List<GlobalKey<NavigatorState>> branchNavigatorKeys,
  }) {
    final nav = index < branchNavigatorKeys.length
        ? branchNavigatorKeys[index].currentState
        : null;

    if (index != shell.currentIndex) {
      // (1) Menu vždy jako Menu — ⛔ kromě rozpracovaného formuláře.
      // ⭐ B7 (M4): Přehled z jiné záložky taky vždy hlavní stránka.
      final naKoren = (index == menuIndex || index == prehledIndex) &&
          !vypadaRozpracovane(nav);
      oznamitZmenuZalozky();
      shell.goBranch(index, initialLocation: naKoren);
      // ⭐ B7 (M3/M4): … a nahoře (seznam Menu / graf Přehledu).
      if (naKoren) _poslatNaZacatek(index, plynule: false);
      return;
    }

    // (2) Opětovné ťuknutí na aktivní záložku.
    if (nav == null || !nav.canPop()) {
      // Ve větvi není nic nad kořenem ⇒ pro jistotu na výchozí adresu větve
      // (pokryje i větev, do které se „skočilo" rovnou na podstránku).
      shell.goBranch(index, initialLocation: true);
      // ⭐ B7 (M4): „tap to top" (stránka je vidět ⇒ plynule).
      _poslatNaZacatek(index, plynule: true);
      return;
    }
    final horni = horniRoute(nav);
    if (horni != null &&
        horni.popDisposition == RoutePopDisposition.doNotPop) {
      // (3) Stránka si odchod hlídá sama (PopScope) ⇒ stejně jako Zpět:
      // zeptá se / nic neudělá podle sebe. ⛔ Nic se nezahodí.
      unawaited(nav.maybePop());
      return;
    }
    if (vypadaRozpracovane(nav)) return; // (3) jako dřív: nic
    shell.goBranch(index, initialLocation: true);
    // ⭐ B7 (M3/M4): kořen byl zakrytý podstránkou ⇒ okamžitý skok.
    _poslatNaZacatek(index, plynule: false);
  }

  /// Horní (viditelná) route navigátoru větve, ⛔ bez jakéhokoli popu.
  ///
  /// `popUntil` volá predikát nejdřív na horní route; když vrátí `true`,
  /// ⛔ nepopne nic. Navigator jiný způsob, jak se na horní route podívat, nemá.
  static Route<dynamic>? horniRoute(NavigatorState nav) {
    Route<dynamic>? horni;
    nav.popUntil((route) {
      horni = route;
      return true;
    });
    return horni;
  }

  /// Může být na horní stránce větve rozpracovaná práce?
  ///
  /// Konzervativně (⇒ radši obnovit jako dřív, než něco zahodit):
  ///  * stránka si hlídá odchod (`PopScope(canPop: false)`);
  ///  * stránka je otevřená přes `Navigator.push` mimo router (průvodce
  ///    přidáním pera, hledání / úprava potraviny…) — ty mívají stav mimo
  ///    textová pole;
  ///  * stránka má **vyplněné** textové pole (profil, účet, tlak, výsledky…).
  ///
  /// Kořen větve (nic nad ním) rozpracovaný není nikdy — na něj se nevrací.
  static bool vypadaRozpracovane(NavigatorState? nav) {
    if (nav == null || !nav.canPop()) return false;
    final horni = horniRoute(nav);
    if (horni == null) return false;
    if (horni.popDisposition == RoutePopDisposition.doNotPop) return true;
    if (horni.settings is! Page<dynamic>) return true; // Navigator.push
    if (horni is ModalRoute<dynamic>) {
      final ctx = horni.subtreeContext;
      if (ctx != null && _maVyplnenePole(ctx)) return true;
    }
    return false;
  }

  static bool _maVyplnenePole(BuildContext ctx) {
    var nalezeno = false;
    void navstiv(Element e) {
      if (nalezeno) return;
      final w = e.widget;
      if (w is EditableText && w.controller.text.trim().isNotEmpty) {
        nalezeno = true;
        return;
      }
      e.visitChildren(navstiv);
    }

    ctx.visitChildElements(navstiv);
    return nalezeno;
  }
}

/// ⭐ B7 (M3/M4, 30. 9. 2026): napojí [controller] kořenové stránky záložky
/// [zalozka] na [TabNavigace.naZacatek] — po signálu se seznam vrátí na
/// začátek.
///
/// [animovat] = plynulé odscrollování (Přehled: „tap to top" nahoru na graf)
/// — jen když je stránka vidět (opětovné ťuknutí,
/// [TabNavigace.naposledyPlynule]); z jiné záložky vždy okamžitý skok
/// (stránka je v tu chvíli mimo obrazovku). Menu skáče vždy.
/// Stránka volá [dispose] ve svém `State.dispose` (controller patří stránce).
class NavratNaZacatek {
  NavratNaZacatek({
    required this.zalozka,
    required this.controller,
    this.animovat = false,
  }) {
    TabNavigace.naZacatek(zalozka).addListener(_naZacatek);
  }

  final int zalozka;
  final ScrollController controller;
  final bool animovat;

  /// Délka plynulého odscrollování.
  static const Duration trvani = Duration(milliseconds: 300);

  void _naZacatek() {
    if (!controller.hasClients) return; // seznam ještě / už není
    for (final p in controller.positions) {
      final zacatek = p.minScrollExtent;
      if (p.pixels == zacatek) continue;
      if (animovat && TabNavigace.naposledyPlynule) {
        unawaited(
          p.animateTo(zacatek, duration: trvani, curve: Curves.easeOut),
        );
      } else {
        p.jumpTo(zacatek);
      }
    }
  }

  /// Odpojí posluchače signálu.
  void dispose() => TabNavigace.naZacatek(zalozka).removeListener(_naZacatek);
}

/// AUDIT-FIX 2026-06 v5: Android Zpět pro StatefulShellRoute.
///
/// PROČ: go_router 13.x má regresi (Flutter issue #153672) — PopScope umístěný
/// v SHELLU (nad indexedStack) se s `FlutterFragmentActivity` NEzavolá, takže
/// systémové Zpět appku rovnou zavřelo. Workaround dle issue: PopScope musí být
/// uvnitř KONKRÉTNÍ branche (registruje se s navigátorem té větve) + v manifestu
/// `enableOnBackInvokedCallback="false"`.
///
/// Tímto se proto obalí KOŘENOVÁ stránka každé taby v routeru. Pushnuté detail
/// stránky uvnitř branche popne navigátor větve sám (jsou nad tímto PopScope),
/// takže tento handler se spustí jen na kořeni taby:
///   - tab != Přehled → přepni na Přehled (`/dashboard`),
///   - Přehled → dvojí stisk do 2 s ukončí appku.
class TabBackHandler extends StatefulWidget {
  const TabBackHandler({
    super.key,
    required this.tabIndex,
    required this.child,
  });

  /// 0 = Přehled (na něm se appka ukončuje dvojím Zpět), ostatní → na Přehled.
  final int tabIndex;
  final Widget child;

  @override
  State<TabBackHandler> createState() => _TabBackHandlerState();
}

class _TabBackHandlerState extends State<TabBackHandler> {
  // Sdílené napříč všemi tabami (statické) — čas posledního Zpět na Přehledu.
  static DateTime? _lastBackPress;

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (didPop) return;
        if (widget.tabIndex != 0) {
          // Jiná taba → zpět na Přehled (context.go přepne branch).
          TabNavigace.oznamitZmenuZalozky(); // B7 (M1): opuštění obrazovky
          context.go('/dashboard');
          return;
        }
        // Přehled: dvojí stisk do 2 s ukončí appku.
        final now = DateTime.now();
        if (_lastBackPress != null &&
            now.difference(_lastBackPress!) < const Duration(seconds: 2)) {
          SystemNavigator.pop();
          return;
        }
        _lastBackPress = now;
        final l10n = AppLocalizations.of(context)!;
        ScaffoldMessenger.of(context)
          ..hideCurrentSnackBar()
          ..showSnackBar(
            SnackBar(
              content: Text(l10n.navBackAgainToExit),
              duration: const Duration(seconds: 2),
              behavior: SnackBarBehavior.floating,
            ),
          );
      },
      child: widget.child,
    );
  }
}
