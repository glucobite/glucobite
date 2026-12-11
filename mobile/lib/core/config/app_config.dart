import 'package:flutter/foundation.dart';

class AppConfig {
  static const bool mockApi =
      bool.fromEnvironment('MOCK_API');
  static const bool mockCgm =
      bool.fromEnvironment('MOCK_CGM');
  static const bool mockNfc =
      bool.fromEnvironment('MOCK_NFC_PEN');
  static const bool seedDatabase =
      bool.fromEnvironment('SEED_LOCAL_DATABASE');
  // K3 severka: vstup do registrace. NYNÍ DEFAULT true (rozhodnutí majitele
  // 2026-07-27 — otestováno, appka nepadá) → odkaz „Vytvořit účet" je na loginu
  // v každém APK bez dart-define. Lze vypnout buildem s
  // --dart-define=ENABLE_REGISTRATION=false. POZOR: samotné vytvoření účtu
  // stále řídí SERVER (jeho vlastní flag / study_mode + invite) → dokud server
  // registraci nepovolí, odkaz je vidět, ale endpoint může vrátit 404/gate.
  static const bool enableRegistration =
      bool.fromEnvironment('ENABLE_REGISTRATION', defaultValue: true);
  // K4/W0 severka: nový onboarding wizard (v2). NYNÍ DEFAULT true (rozhodnutí
  // majitele 2026-07-27 — parita dožena, otestováno). Běží v každém APK bez
  // dart-define. Návrat na starý wizard buildem s --dart-define=WIZARD_V2=false.
  static const bool wizardV2Enabled =
      bool.fromEnvironment('WIZARD_V2', defaultValue: true);
  static const bool isDebugMode = kDebugMode;
}
