import 'package:flutter/material.dart';

/// K4/W0 (severka): jeden krok onboarding wizardu v2.
///
/// Nahrazuje 7 kroků natvrdo v `PageView` deklarativním registrem — kroky lze
/// přidávat/odebírat/podmiňovat bez zásahu do navigace (viz DESIGN-wizard-overhaul
/// §5.4). Krok si sám řekne, zda se má zobrazit (`showFor` — např. baterie jen
/// na Androidu, krok připojení jen podle vybraného senzoru) a vykreslí své tělo.
///
/// **Data se ukládají uvnitř kroku** (přes existující `WizardCubit` / služby),
/// stejně jako dnes — tenhle framework řeší jen navigaci, progres a edukační
/// obal. Proto krok NEdrží stav; je to popis „co vykreslit + jak se chová".
abstract class WizardStep {
  const WizardStep();

  /// Stabilní ID (pro `wizard_step_status` checklist v D5 + re-run „co chybí").
  ///
  /// 🔴 Od 2026-09-10 je to zároveň **klíč uloženého postupu** (resumabilita —
  /// `WizardController.resolveSavedProgress`). Proto:
  ///   • ⛔ **nikdy neměnit** `id` existujícího kroku — kdo má u něj rozdělaný
  ///     wizard, začal by od začátku (bezpečné, ale otravné);
  ///   • ⛔ **nikdy čistě číselné** (`'3'`) — číslo je vyhrazené pro starý
  ///     formát (index) a jeho migraci; hlídá test nad reálným registrem.
  String get id;

  /// Nadpis kroku (do horní lišty). Lokalizovaný přes `AppLocalizations`.
  String title(BuildContext context);

  /// „Tenhle krok NENÍ potřeba k tomu, aby appka fungovala."
  ///
  /// HISTORIE (ať se to nezopakuje): do 2026-08 tu byl příznak `canSkipLater`,
  /// který **nikdo nevykresloval** — kód tvrdil něco, co v aplikaci neplatilo,
  /// tak se smazal. Teď je příznak zpátky, ale **spolu s tím, kdo ho čte**:
  /// `wizard_v2_page` na prvním nepovinném kroku ukáže tlačítko „Dokončit teď".
  /// Když ho odsud zase někdo odstraní, musí zmizet i to tlačítko (a naopak).
  ///
  /// Motivace (analýza wizardu 2026-08-06 §6): první externí tester musí vidět
  /// glykémii do pár minut. Povinné je proto jen to, bez čeho appka nefunguje
  /// (jazyk, CGM, oprávnění pro alarmy, cílové rozmezí); zbytek se **nabízí**,
  /// nevynucuje. Vyplnit nemusí nikdo nic — „Další" je vždy aktivní a co chybí,
  /// ukáže závěrečné shrnutí jako varování.
  bool get optional => false;

  /// Podmíněné zobrazení kroku (např. Android-only, nebo dle předchozí volby).
  /// Default: vždy viditelný. Registr kroků `showFor` vyhodnotí při sestavení
  /// seznamu viditelných kroků.
  bool showFor(WizardStepContext ctx) => true;

  /// Tělo kroku (obsah bez horní lišty / spodních tlačítek — ty řeší shell).
  Widget build(BuildContext context);
}

/// Lehký snapshot kontextu, na kterém můžou kroky podmiňovat viditelnost
/// (`showFor`). Rozšiřuje se dle potřeby.
///
/// PROČ tudy a ne přímo přes `getIt` v kroku: `showFor` se volá při sestavení
/// registru, takže dostupnost služby musí být rozhodnutá JEDNOU a na jednom
/// místě — jinak by krok mohl zmizet uprostřed průvodce a rozházet indexy
/// uloženého progresu.
class WizardStepContext {
  const WizardStepContext({
    required this.isAndroid,
    this.hasRescueCatalog = false,
  });

  final bool isAndroid;

  /// Je zaregistrovaná `RescueCatalogService`? (Starší DI ji nemusí mít —
  /// krok „Čím léčím hypoglykémii" se pak vůbec nenabídne.)
  final bool hasRescueCatalog;
}

/// Stav kroku pro finální checklist (D5) a re-run („co ještě chybí / co je
/// hotové / co přeskočené").
enum StepStatus { pending, done, skipped }
