import 'package:flutter/foundation.dart';

/// ⭐ **JEDINÉ místo v kódu, kde je zapsaná verze aplikace.**
///
/// Do 2. 9. 2026 se verze zrcadlila na pěti místech ve čtyřech souborech
/// (`crash_reporter`, `diagnostics_service`, `settings_page`, `debug_page`)
/// a **dvě z nich se už rozešla**: hlášení o pádu a diagnostika říkaly
/// `1.0.1+2`, ale obrazovka Nastavení a Debug jen `1.0.1` (bez build čísla).
/// ⇒ Tester přečetl v Nastavení jiný řetězec, než jaký šel do dohledu, a při
/// hledání poruchy to lhalo oběma směry.
///
/// ⛔ **Proč to NENÍ `package_info_plus`:** `PackageInfo.fromPlatform()` je
/// **asynchronní** a vyžaduje živý plugin kanál. `CrashReporter` musí umět
/// zapsat verzi **ve chvíli pádu**, kdy na `await` není prostor (a v pozadí,
/// kde plugin nemusí být vůbec zaregistrovaný). Konstanta je dostupná vždy,
/// synchronně, i v background isolátu — a je zakompilovaná přesně do toho
/// APK, které se právě vykonává, takže ⛔ nemůže být „o verzi pozadu" jako
/// cache.
///
/// ⚠️ **Pojistka proti tichému rozjezdu:** `test/core/config/app_build_info_test.dart`
/// porovnává tyhle konstanty s `version:` v `pubspec.yaml`. Když se zapomene
/// jedna strana, **spadnou testy, ne tester**.
///
/// ⭐ Při bumpu verze se tedy mění **dvě místa a nic víc**: `pubspec.yaml`
/// a tenhle soubor.
class AppBuildInfo {
  const AppBuildInfo._();

  /// Semver jádro, přesně jako `version:` v `pubspec.yaml` před `+`.
  static const String version = '1.52.0';

  /// Build číslo (`+N`) — část za `+`. ⭐ Zvyšuje se u KAŽDÉHO APK, které
  /// opustí tenhle počítač (Android podle něj pozná aktualizaci).
  static const String build = '72';

  /// `1.0.1+2` — tvar, který jde do dohledu a do hlášení o pádu.
  static const String fullVersion = '$version+$build';

  /// To, co se ukazuje člověku a co jde do exportů: v debug buildu se `-dev`
  /// připojuje proto, aby se v dohledu nepletl vývojový build s tím, co má
  /// tester v telefonu.
  static const String display =
      kDebugMode ? '$fullVersion-dev' : fullVersion;
}
