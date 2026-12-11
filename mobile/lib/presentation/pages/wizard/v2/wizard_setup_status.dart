import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_cgm_live_value.dart';

/// Skutečný stav nastavení pro závěrečný checklist wizardu.
///
/// PROČ existuje: do 2026-08 shrnutí hlásilo „Senzor: Dexcom" už podle toho,
/// co si uživatel VYBRAL v kroku 2 — i když se nikdy nepřipojil. Shrnutí je
/// přitom poslední pojistka celého návrhu: když jde všechno přeskočit, musí
/// člověk na konci vidět, co mu doopravdy nefunguje. Proto se tady důsledně
/// odděluje **„zvoleno"** od **„opravdu funguje"**.
///
/// `null` u příznaku znamená **nevíme** (plugin/služba nedostupná) — v tom
/// případě se nic netvrdí, ani dobré, ani špatné.
@immutable
class WizardSetupStatus {
  const WizardSetupStatus({
    required this.sensorType,
    required this.cgmConnected,
    required this.notificationsGranted,
    required this.batteryExempt,
    this.icrSet,
    this.dndBypassActive,
  });

  /// `libre2` / `dexcom` / `none` (nebo prázdné).
  final String sensorType;

  /// Opravdu teče spojení? `null` = nevíme.
  final bool? cgmConnected;
  final bool? notificationsGranted;
  final bool? batteryExempt;

  /// ⭐ 2026-09-01: má uživatel v SERVEROVÉM profilu ruční ICR?
  ///
  /// Bez něj bolusová kalkulačka **nespočítá dávku na jídlo** — automatický
  /// odhad (pravidlo 500 / TDD) potřebuje týdny záznamů, které nový uživatel
  /// nemá. Do téhle změny se to člověk dozvěděl až u prvního jídla, ve chvíli,
  /// kdy si chtěl píchnout. Shrnutí je poslední místo, kde se to dá říct včas.
  ///
  /// `null` = nevíme (offline / server neodpověděl) → nic se netvrdí.
  ///
  /// ⛔ 2026-09-22 — **BRÁNA NENÍ TADY, a záměrně.** Vědomé potvrzení ICR
  /// vynucuje sám krok profilu (`profile_step.dart` → `vyhodnotIcrBranu`
  /// → `WizardController.duvodZablokovani`). Důvody:
  ///   1. tenhle příznak čte **serverový** profil ⇒ offline je `null`
  ///      (= nevíme), a brána, která se offline nedá splnit, ⛔ je past;
  ///   2. shrnutí je **hlášení**, ⛔ ne branka — má říkat, co chybí,
  ///      ne držet člověka na místě.
  /// ⇒ ⭐ `icrSet` zůstává tím, čím byl: varováním na konci.
  final bool? icrSet;

  /// ⭐ 2026-09-01: přebije hypo alarm režim „Nerušit"?
  ///
  /// Bez toho telefon se zapnutým Nerušit (i tím, co si sám zapne noční režim)
  /// noční hypo alarm **umlčí** — a aplikace přitom vypadá nastavená. Je to
  /// přesně ten druh tichého selhání, kvůli kterému shrnutí vzniklo.
  ///
  /// ⛔ Tohle je „PROKAZATELNĚ přebíjí", ne „uživatel si to přeje": bere se
  /// z `AlarmDndStatus.activeOrUnknown`, tedy až po přečtení skutečného stavu
  /// kanálu. `null` = nevíme (nativní kanál neodpověděl) → nic se netvrdí.
  final bool? dndBypassActive;

  // 🔌 Vlna Syai (S1, 27. 10. 2026): Syai je plnohodnotná volba senzoru.
  bool get cgmChosen =>
      sensorType == 'libre2' ||
      sensorType == 'dexcom' ||
      sensorType == SyaiKlice.typSenzoruPruvodce;

  /// Je něco, co je potřeba dodělat? „Nevíme" se za problém NEpovažuje.
  bool get hasWarnings =>
      (cgmChosen && cgmConnected == false) ||
      notificationsGranted == false ||
      batteryExempt == false ||
      icrSet == false ||
      dndBypassActive == false;
}

/// Zjistí stav pro [WizardSetupStatus]. V testech se podstrčí vlastní.
typedef WizardSetupStatusLoader = Future<WizardSetupStatus> Function(
  String sensorType,
);

/// Výchozí zjišťování stavu — každý dotaz zvlášť a fail-safe.
///
/// Fail-safe znamená: když se stav zjistit nedá, vrátí se `null` (= nevíme),
/// nikdy ne optimistické `true`. Shrnutí radši řekne „nezjištěno", než aby
/// uživateli slíbilo alarmy, které nedorazí.
Future<WizardSetupStatus> loadWizardSetupStatus(String sensorType) async {
  final cgm = await zjistiPripojeniCgm(sensorType);

  final notif = await _probe(
    BackgroundCgmService.isNotificationPermissionGranted,
  );
  final battery = await _probe(
    BackgroundCgmService.isBatteryOptimizationIgnored,
  );

  final icr = await _probe(_icrPresent);

  // ⭐ Nerušit. `refresh()` je JEDINÉ místo v repu, které tenhle stav zjišťuje —
  // a zároveň jediné, které smí (a umí bezpečně) založit kanál s bypassem.
  // Když sem uživatel dojde po uděleném oprávnění, kanál tím vznikne; když
  // oprávnění nedal, `refresh()` nic nezaloží (kontrola v Dartu i nativně).
  // Vedlejší efekt, který chceme: `refresh()` dorovná i most do provozního tepu
  // (`mh_dnd_*`), takže dohled dostane stav z konce onboardingu.
  bool? dnd;
  try {
    dnd = (await AlarmDndService.refresh()).activeOrUnknown;
  } catch (e) {
    // ⛔ „Nevím" ≠ „nefunguje". Neúspěšné zjištění nesmí vyrobit varování.
    debugPrint('[wizard] stav Nerušit se nepodařilo zjistit: $e');
  }

  return WizardSetupStatus(
    sensorType: sensorType,
    cgmConnected: cgm,
    notificationsGranted: notif,
    batteryExempt: battery,
    icrSet: icr,
    dndBypassActive: dnd,
  );
}

/// Je zvolený senzor připojený? `true` / `false` / `null` = nevíme (chyba
/// zjišťování) nebo senzor nezvolený (`none`, ruční zadávání).
///
/// ⭐ RUN5-NAL N15 (31. 10. 2026): vytaženo z [loadWizardSetupStatus], ať
/// „Co teď?" (`whats_next_step.dart`) zná TOTÉŽ, co Shrnutí — bez zbytku
/// zjišťování (Nerušit, oprávnění).
Future<bool?> zjistiPripojeniCgm(String sensorType) async {
  if (sensorType != 'dexcom' &&
      sensorType != 'libre2' &&
      sensorType != SyaiKlice.typSenzoruPruvodce) {
    return null;
  }
  return _probe(() async {
    if (await _sourceConnected(sensorType)) return true;
    // Přímé BLE čtení Libre nepotřebuje ŽÁDNÉ přihlášení — kdyby se
    // rozhodovalo jen podle přihlášení, shrnutí by kvůli nevyplněnému
    // LibreLinkUpu strašilo někoho, komu data chodí. Jediný poctivý důkaz
    // je čerstvá hodnota, ať přišla odkudkoli.
    return await defaultWizardCgmProbe() != null;
  });
}

/// Je v serverovém profilu ruční ICR? ⛔ Žádný odhad, žádná náhradní hodnota —
/// jen „je / není". Výjimka (offline, 5xx) propadne do [_probe] → `null`.
Future<bool> _icrPresent() async {
  if (!getIt.isRegistered<ProfileRepository>()) {
    throw StateError('ProfileRepository není registrován');
  }
  final data = await getIt<ProfileRepository>().getProfile();
  final icr = data?['icr'];
  return icr is num && icr > 0;
}

/// Hlásí ZDROJ sám, že je připojený? (Dexcom Share / LibreLinkUp)
Future<bool> _sourceConnected(String sensorType) async {
  if (sensorType == 'dexcom') {
    // Lokální perzistentní příznak (přežije vypršení session) — táž pravda,
    // jakou používá dlaždice v Nastavení.
    if (getIt.isRegistered<UserSettingsService>() &&
        await getIt<UserSettingsService>().isDexcomConnected()) {
      return true;
    }
    return getIt.isRegistered<DexcomShareService>() &&
        getIt<DexcomShareService>().isConnected;
  }
  if (sensorType == 'libre2' && getIt.isRegistered<LibreLinkUpService>()) {
    final llu = getIt<LibreLinkUpService>();
    return llu.isLoggedIn && llu.isConnected;
  }
  if (sensorType == SyaiKlice.typSenzoruPruvodce) {
    // Syai nemá přihlášení — „připojeno" = zapnuto A čerstvá hodnota.
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    return SyaiNastaveni.jeZivy(prefs, DateTime.now());
  }
  return false;
}

Future<bool?> _probe(Future<bool> Function() f) async {
  try {
    return await f();
  } catch (e) {
    debugPrint('[wizard] stav se nepodařilo zjistit: $e');
    return null;
  }
}
