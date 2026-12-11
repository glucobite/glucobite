/// ════════════════════════════════════════════════════════════════════════
/// „Wizard: po dokončení poslat tep hned (`sendHeartbeatNow`) — dnes až
/// příštím cyklem" (backlog, balíček B2, 21. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// `completeWizard()` zapisuje přepínače alarmů (`notif_low_enabled`, …),
/// které provozní tep hlásí dohledu. Do 21. 9. odešly až s příštím
/// background cyklem — u čerstvě nastaveného telefonu klidně 30 minut, po
/// které dohled tvrdil „alarmy nevíme". Vědomá akce uživatele (dokončení
/// průvodce) je přesně ten případ, kdy smí `force` přebít časovou brzdu
/// (`MonitorHeartbeatReporter.reportIfDue`) — stejně jako přepnutí
/// monitoringu v Nastavení.
///
/// CO SE HLÍDÁ
///   1. Po `completeWizard()` se tep odešle PRÁVĚ JEDNOU.
///   2. Odešle se AŽ PO zápisu prahů — v okamžiku volání už je v prefs
///      `notif_low_enabled == true`. Opačné pořadí by poslalo starý stav
///      a dohled by dál čekal na příští cyklus.
///   3. Selhání tepu ⛔ nezdrží ani neshodí dokončení průvodce (fire-and-forget,
///      `isSaving` se vrátí na `false`).
///   4. `v1SkipWizard` tep NEposílá (nic nezapisuje, není co hlásit) — hlídá,
///      že se volání nedostalo na špatné místo.
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * volání `_sendHeartbeatNow()` smazané → test 1.
///   * volání přesunuté PŘED `_saveDefaultNotifThresholds()` → test 2.
///   * `await _sendHeartbeatNow()` místo `unawaited` → test 3 (visí / hází).
///
///     cd mobile && flutter test test/wizard_tep_po_dokonceni_2026_09_21_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

import 'helpers/mock_user_settings_service.dart';

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockUserSettingsService settings;
  late _MockProfileRepository profile;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    settings = createMockUserSettingsService();
    profile = _MockProfileRepository();
    when(() => profile.getProfile()).thenAnswer((_) async => null);
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
  });

  WizardCubit cubit(Future<void> Function() tep) {
    final notifier = _MockAppSettingsNotifier();
    when(() => notifier.setLocale(any())).thenAnswer((_) async {});
    return WizardCubit(
      settingsService: settings,
      appSettingsNotifier: notifier,
      lluService: LibreLinkUpService(),
      profileRepository: profile,
      sendHeartbeatNow: tep,
    );
  }

  test('completeWizard pošle tep PRÁVĚ JEDNOU', () async {
    var volani = 0;
    final c = cubit(() async => volani++);

    await c.completeWizard();
    // Fire-and-forget: dej mikrotaskům šanci doběhnout.
    await Future<void>.delayed(Duration.zero);

    expect(volani, 1);
    await c.close();
  });

  test('tep odchází AŽ PO zápisu přepínačů alarmů', () async {
    bool? lowEnabledVOkamzikuTepu;
    final c = cubit(() async {
      final prefs = await SharedPreferences.getInstance();
      lowEnabledVOkamzikuTepu = prefs.getBool(PrefKeys.notifLowEnabled);
    });

    await c.completeWizard();
    await Future<void>.delayed(Duration.zero);

    expect(
      lowEnabledVOkamzikuTepu,
      isTrue,
      reason: 'kdyby tep odešel dřív, hlásil by serveru stav PŘED průvodcem',
    );
    await c.close();
  });

  test('selhání tepu nezdrží ani neshodí dokončení průvodce', () async {
    final nikdy = Completer<void>();
    var volani = 0;
    // Tep, který visí (síť) — dokončení průvodce na něj ⛔ nesmí čekat.
    final c = cubit(() {
      volani++;
      return nikdy.future;
    });

    await c.completeWizard().timeout(const Duration(seconds: 2));

    expect(volani, 1);
    expect(c.state.isSaving, isFalse, reason: 'průvodce se musí dokončit');
    verify(() => settings.setWizardCompleted(true)).called(1);
    await c.close();
    nikdy.complete();
  });

  test('v1SkipWizard tep neposílá (není co hlásit)', () async {
    var volani = 0;
    final c = cubit(() async => volani++);

    await c.v1SkipWizard();
    await Future<void>.delayed(Duration.zero);

    expect(volani, 0);
    await c.close();
  });
}
