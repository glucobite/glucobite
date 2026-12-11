import 'package:flutter/widgets.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// K4/W0 (severka): navigace + progres wizardu v2 (DESIGN-wizard-overhaul §5.4).
///
/// Drží SEZNAM viditelných kroků (z registru), aktuální index a **perzistuje
/// progres** (resumabilita — návrat pokračuje tam, kde uživatel skončil, místo
/// restartu od 0, jako je tomu u starého wizardu). DATA jednotlivých kroků řeší
/// dál existující `WizardCubit` / služby — tohle je jen navigační vrstva
/// (`ChangeNotifier`, konzistentní s `AuthStateNotifier`).
///
/// **Tvrdá brána (rozhodnutí majitele 2026-07-22):** žádné „přeskočit celé".
/// Wizard se dokončí JEN dojitím na poslední krok. Vyplnit nic nemusíte —
/// tlačítko „Další" je vždy aktivní a nevyplněné položky se objeví jako
/// varování v závěrečném shrnutí. Ven z wizardu se ale nedá jinak než
/// dokončením — to vynucuje shell + router.
class WizardController extends ChangeNotifier {
  WizardController({
    required List<WizardStep> steps,
    required UserSettingsService settings,
  })  : _steps = steps,
        _settings = settings;

  final List<WizardStep> _steps;
  final UserSettingsService _settings;

  int _index = 0;

  List<WizardStep> get steps => List.unmodifiable(_steps);
  int get index => _index;
  int get stepCount => _steps.length;
  WizardStep get current => _steps[_index];
  bool get isFirst => _index == 0;
  bool get isLast => _index == _steps.length - 1;

  /// 0..1 pro horní indikátor postupu.
  double get progress =>
      _steps.isEmpty ? 0 : (_index + 1) / _steps.length;

  /// Index prvního kroku označeného `optional` (−1 = všechny jsou povinné).
  ///
  /// Registr kroků je seřazený „nejdřív nutné, pak nepovinné" — od téhle
  /// hranice dál už se průvodce smí ukončit (viz [canFinishHere]).
  int get firstOptionalIndex => _steps.indexWhere((s) => s.optional);

  /// Smí se průvodce dokončit UŽ TADY, bez dojití na poslední krok?
  ///
  /// Změkčení „tvrdé brány" (2026-08-26, analýza wizardu §6): brána zůstává
  /// pro věci, bez kterých appka nefunguje (CGM, oprávnění pro alarmy, cíl),
  /// ale nikdo nemá být uvězněný v dvacetikrokovém formuláři. Poslední krok
  /// pořád existuje a shrnutí ukáže, co chybí — tohle je jen únikový východ.
  bool get canFinishHere {
    final first = firstOptionalIndex;
    return first >= 0 && _index >= first;
  }

  /// Načti uložený progres a skoč na něj (resumabilita). Volat při vstupu.
  ///
  /// ⭐ 2026-09-10: postup se ukládá jako **`id` kroku**, ⛔ ne jako index.
  /// Překlad uložené hodnoty (včetně migrace starého čísla) dělá
  /// [resolveSavedProgress] — čistá funkce, testovatelná bez widgetů a prefs.
  Future<void> restoreProgress() async {
    if (_steps.isEmpty) return;
    final saved = await _settings.getWizardProgressStepId();
    final resolved = resolveSavedProgress(
      saved: saved,
      ids: [for (final s in _steps) s.id],
    );
    _index = resolved.index;
    final migrated = resolved.idToPersist;
    if (migrated != null) {
      // Migrace čísla → `id` se zapisuje HNED, ⛔ ne až při dalším „Další":
      // dokud je v úložišti číslo, každé další vložení kroku by ho přeložilo
      // jinak. Teď je to naposledy, kdy číslo ještě jde přečíst správně.
      await _settings.setWizardProgressStepId(migrated);
    }
    notifyListeners();
  }

  /// 🔴 Překlad uložené hodnoty postupu na index v **dnešním** seznamu kroků.
  ///
  /// PROČ `id`, a ne index (nález 2026-09-10): do 1.3.0+5 se ukládalo pořadové
  /// číslo kroku. Vložení kroku **před** rozdělané místo pak uživatele
  /// posunulo **dopředu** a povinný krok (cílové rozmezí → prahy alarmů)
  /// tiše přeskočil. 9. 9. to prošlo jen proto, že „wearables" šel na konec.
  /// Přeskočený krok tu ⛔ není kosmetika — je to nenastavený práh alarmu.
  ///
  /// Tři tvary vstupu:
  ///   1. `null` / prázdné ⇒ čistý start (index 0), nic se neukládá.
  ///   2. **číslo** (starý formát ≤ 1.3.0+5) ⇒ přeloží se podle dnešního
  ///      pořadí a vrátí se `idToPersist`, aby se uložilo zpět už jako `id`.
  ///      ⭐ Kdo má rozdělaný wizard právě teď, pokračuje tam, kde byl —
  ///      ⛔ nikdy se nevyhazuje na začátek kvůli změně formátu.
  ///      ⚠️ Přesné je to jen tehdy, když se pořadí od uložení nezměnilo —
  ///      pro 1.3.0+5 → 1.3.1+6 to platí (registr se neměnil). Bez historie
  ///      pořadí to lépe udělat nejde. Číslo **mimo rozsah** (krok byl
  ///      odstraněn ⇒ pořadí se změnilo a číslo nevypovídá o ničem) ⇒ index 0
  ///      — stejné pravidlo jako u neznámého `id` níže. 🪤 Dřív se ořezávalo
  ///      na POSLEDNÍ krok, což by uživatele poslalo rovnou na „Hotovo".
  ///   3. **`id`** ⇒ index kroku s tímto `id`. Známé ⇒ hotovo, nic se
  ///      neukládá. ⛔ Neznámé (krok byl mezitím odstraněn) ⇒ index 0.
  ///      PROČ od začátku, a ne „první nedokončený": per-krok stav dokončení
  ///      se nikde neukládá (`wizard_step_status` z návrhu nikdy nevznikl),
  ///      takže „první nedokončený" ⛔ nejde spočítat. A odstraněný krok
  ///      znamená, že se průvodce strukturálně změnil — jediné bezpečné místo
  ///      je začátek: chyba směrem **dozadu** stojí pár klepnutí na „Další"
  ///      (data kroků jsou uložená, nic se nevyplňuje znovu), chyba směrem
  ///      **dopředu** = přeskočený povinný krok. Nic se neukládá — první
  ///      `next()` zapíše platné `id`.
  ///
  /// 🪤 Předpoklad: žádné `id` kroku není čistě číselné (jinak by nešlo
  /// odlišit od starého formátu). Hlídá to test nad reálným registrem.
  ///
  /// ⚠️ Platforma: seznam `ids` je už filtrovaný přes `showFor` (na iOS chybí
  /// `battery`/`dnd`). Staré číslo vzniklo na **témže** zařízení se **stejným**
  /// filtrem, takže překlad podle stejného seznamu sedí.
  static WizardProgressResolution resolveSavedProgress({
    required String? saved,
    required List<String> ids,
  }) {
    const start = WizardProgressResolution(index: 0);
    if (ids.isEmpty) return start;
    final raw = saved?.trim();
    if (raw == null || raw.isEmpty) return start;

    final legacyIndex = int.tryParse(raw);
    if (legacyIndex != null) {
      // Starý formát: index. V rozsahu ⇒ týž krok + uložit jeho `id`.
      if (legacyIndex >= 0 && legacyIndex < ids.length) {
        return WizardProgressResolution(
          index: legacyIndex,
          idToPersist: ids[legacyIndex],
        );
      }
      // Mimo rozsah ⇒ od začátku, ale číslo z úložiště pryč (uložit `id`
      // prvního kroku), aby se při příštím vstupu znovu nepřekládalo.
      return WizardProgressResolution(index: 0, idToPersist: ids.first);
    }

    final i = ids.indexOf(raw);
    return i < 0 ? start : WizardProgressResolution(index: i);
  }

  // ── ⛔ BRÁNY KROKŮ (22. 9. 2026) ───────────────────────────────────────────
  //
  // 🔴 PROČ: ICR ve wizardu je **nepovinné**, ⛔ ale tichý průchod bez
  // JAKÉKOLI volby měl zmizet (rozhodnutí majitele 16. 9. 2026). Krok tedy
  // musí umět říct „tudy zatím ne" — a shell to musí poslechnout.
  //
  // ⭐ PROČ CALLBACK, a ⛔ ne hodnota: tělo kroku (`State`) se registruje
  // v `didChangeDependencies`, tedy **uprostřed stavby stromu**. Uložit
  // hodnotu by znamenalo `notifyListeners()` během buildu ⇒ „setState()
  // called during build". Zápis callbacku nic nepřekresluje — a shell si
  // o verdikt řekne AŽ ve chvíli klepnutí, takže vždycky dostane ten
  // **současný** stav, ⛔ ne kopii z minulého snímku.
  //
  // ⚠️ FAIL-OPEN: když krok registrovaný není (tělo ještě nevzniklo), brána
  // nic nedrží. ⭐ Záměr: neviditelná brána bez vysvětlení = past, ze které
  // se člověk nedostane. Tohle ⛔ není alarmová cesta; cena za propuštění
  // je nevyplněné ICR (a varování ve shrnutí), cena za uvěznění je odinstalace.
  final Map<String, String? Function()> _brany = <String, String? Function()>{};

  /// Krok si řekne: „dokud vracím text, ⛔ nepouštěj dál" (text = důvod
  /// pro uživatele). `null` z callbacku = smí se dál.
  void registrujBranu(String stepId, String? Function() brana) {
    _brany[stepId] = brana;
  }

  /// ⭐ Odhlášení je podmíněné IDENTITOU: když se tělo kroku přestaví,
  /// nový `State` se zaregistruje DŘÍV, než se starý odbourá. Bez téhle
  /// podmínky by `dispose()` toho starého smazal bránu toho nového.
  void odregistrujBranu(String stepId, String? Function() brana) {
    if (identical(_brany[stepId], brana)) _brany.remove(stepId);
  }

  /// Proč se z AKTUÁLNÍHO kroku nesmí dál (`null` = smí).
  ///
  /// ⚠️ Výjimka z callbacku ⇒ `null` (pustit). ⛔ Rozbitá brána nesmí
  /// uvěznit člověka v průvodci.
  String? get duvodZablokovani {
    if (_steps.isEmpty) return null;
    try {
      return _brany[current.id]?.call();
    } catch (e) {
      debugPrint('[wizard] brána kroku ${current.id} selhala (pouštím): $e');
      return null;
    }
  }

  Future<void> next() async {
    if (isLast) return;
    _index++;
    await _persist();
    notifyListeners();
  }

  Future<void> back() async {
    if (isFirst) return;
    _index--;
    await _persist();
    notifyListeners();
  }

  Future<void> goTo(int i) async {
    if (i < 0 || i >= _steps.length || i == _index) return;
    _index = i;
    await _persist();
    notifyListeners();
  }

  /// Index kroku podle jeho stabilního `id`, nebo -1 když takový krok není
  /// vidět (např. krok baterie na iOS). Používá závěrečné shrnutí pro tlačítko
  /// „Dodělat" — když krok viditelný není, tlačítko se nenabídne.
  int indexOfId(String id) => _steps.indexWhere((s) => s.id == id);

  /// Skoč na krok podle `id`. Vrací `false`, když krok neexistuje.
  Future<bool> goToId(String id) async {
    final i = indexOfId(id);
    if (i < 0) return false;
    await goTo(i);
    return true;
  }

  /// ⭐ Ukládá se `id` aktuálního kroku, ⛔ ne `_index` — viz
  /// [resolveSavedProgress], proč na tom záleží.
  Future<void> _persist() => _settings.setWizardProgressStepId(current.id);
}

/// Výsledek překladu uloženého postupu ([WizardController.resolveSavedProgress]).
@immutable
class WizardProgressResolution {
  const WizardProgressResolution({required this.index, this.idToPersist});

  /// Index kroku v dnešním seznamu, na který se má skočit.
  final int index;

  /// `id`, které se má **hned** uložit zpět (migrace starého čísla na `id`).
  /// `null` = uložená hodnota je v pořádku (nebo žádná není) ⇒ nic nezapisovat.
  final String? idToPersist;
}

/// Zpřístupní [WizardController] jednotlivým krokům.
///
/// PROČ: `WizardStep.build(context)` dostane jen `BuildContext` — krok tedy
/// nemá jak sáhnout na navigaci. Závěrečné shrnutí ale potřebuje umět poslat
/// uživatele zpátky na konkrétní krok (tlačítko „Dodělat" u chybějících věcí),
/// jinak by mu checklist jen oznámil problém a nechal ho hledat. Inherited
/// widget je nejlevnější způsob, jak to udělat bez další závislosti a bez
/// obousměrného importu mezi shellem a kroky.
class WizardScope extends InheritedWidget {
  const WizardScope({
    super.key,
    required this.controller,
    required super.child,
  });

  final WizardController controller;

  /// `null`, když krok běží mimo wizard (widget testy jednotlivých kroků).
  static WizardController? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<WizardScope>()?.controller;

  @override
  bool updateShouldNotify(WizardScope oldWidget) =>
      oldWidget.controller != controller;
}
