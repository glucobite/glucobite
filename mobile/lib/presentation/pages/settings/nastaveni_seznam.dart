// ⭐ NS-1 (29. 10. 2026): rolovací seznam obrazovky Nastavení.
//
// 🗣️ Majitel: v Nastavení po sjetí úplně dolů „nejde vyjet zpět nahoru
// a obrazovka prosakuje" (víc APK za sebou). Příčina: Android 12+ efekt
// „roztažení" (StretchingOverscrollIndicator) na konci seznamu + spodní
// odsazení jen 16 px ⇒ poslední položky ležely pod plovoucím „+" lišty shellu
// (`main_scaffold.dart`, FAB `centerDocked`).
//
// Oprava: ⛔ bez roztažení (overscroll: false) a spodní odsazení nad „+".
//
// ⚠️ NS-1 znovu (30. 10. 2026, APK 1.40.0+54, K11 neprošlo). 🗣️ Majitel: dole
// jde sjet tak, že „Odhlásit se" je skoro v půlce obrazovky, a při rolování
// zpět nahoru to „skáče" a „odráží se". Příčiny:
//   1. Tělo shellu končí UŽ NAD lištou (Scaffold s `bottomNavigationBar`),
//      do obsahu zasahuje jen půlka „+" (31 px). Odsazení 96 (= lišta + půl
//      FABu) počítalo lištu podruhé a navíc se přičítala gestová zóna
//      Androidu (`systemGestureInsets`), která leží POD lištou ⇒ ~200 px
//      prázdna pod poslední položkou.
//   2. Líný `ListView` dlaždice mimo obrazovku zahodí a při návratu staví
//      znovu; několik dlaždic Nastavení po asynchronním načtení mění výšku
//      (pruh karantény, stav služby, kontakt…) ⇒ obsah pod prstem poskočí.
//      ⇒ Seznam se staví celý naráz (`SingleChildScrollView` + `Column`),
//      dlaždice si drží stav i výšku.
// Výpočet dávky ani alarmy se tu nemění — jen rozložení stránky.
import 'package:flutter/material.dart';

/// ⭐ NS-1 / Menu (29. 10. 2026): spodní odsazení obsahu Menu, aby poslední
/// položka nebyla pod plovoucím „+" (`menu_page.dart`). Nastavení od 30. 10.
/// používá [kSpodniOdsazeniNastaveni].
const double kSpodniOdsazeniNadFab = 96;

/// ⭐ NS-1 (30. 10. 2026): o kolik „+" (FAB 62 px, `centerDocked`) vyčnívá
/// z lišty do těla shellu — polovina FABu.
const double kPresahFabu = 31;

/// ⭐ NS-1 (30. 10. 2026): spodní odsazení Nastavení = přesah „+" a malá
/// rezerva. Lištu ⛔ nepřičítat — tělo shellu končí nad ní.
const double kSpodniOdsazeniNastaveni = kPresahFabu + 16;

/// ⭐ NS-1: seznam Nastavení bez efektu roztažení, se spodním odsazením
/// nad „+", postavený celý naráz.
class NastaveniSeznam extends StatelessWidget {
  const NastaveniSeznam({super.key, required this.children});

  final List<Widget> children;

  /// Spodní odsazení: systémový okraj, který tělu ještě zbyl (v shellu
  /// obvykle 0 — lištu a klávesnici řeší Scaffold) + [kSpodniOdsazeniNastaveni].
  /// ⛔ `systemGestureInsets`: gestová zóna leží pod lištou shellu.
  static double spodniOdsazeni(BuildContext context) =>
      MediaQuery.viewPaddingOf(context).bottom + kSpodniOdsazeniNastaveni;

  @override
  Widget build(BuildContext context) {
    return ScrollConfiguration(
      behavior: ScrollConfiguration.of(context).copyWith(overscroll: false),
      child: SingleChildScrollView(
        key: const ValueKey<String>('settings-list'),
        padding: EdgeInsets.only(bottom: spodniOdsazeni(context)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        ),
      ),
    );
  }
}
