import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/app.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/auth_state_notifier.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';

import 'helpers/mock_user_settings_service.dart';

class MockAuthRepository extends Mock implements AuthRepository {}

class MockFlutterSecureStorage extends Mock implements FlutterSecureStorage {}

void main() {
  setUp(() {
    final getIt = GetIt.instance;
    getIt.reset();

    final mockAuthRepo = MockAuthRepository();
    when(() => mockAuthRepo.isAuthenticated).thenAnswer((_) async => false);
    // LoginPage.initState → _tryAutoLogin() volá tohle hned při prvním
    // vykreslení; bez stubu vrací mocktail null a `.timeout(...)` na něm
    // spadne.
    when(() => mockAuthRepo.tryAutoLogin()).thenAnswer((_) async => false);

    final mockStorage = MockFlutterSecureStorage();
    when(() => mockStorage.read(key: any(named: 'key')))
        .thenAnswer((_) async => null);

    final mockSettings = createMockUserSettingsService();

    final appSettingsNotifier =
        AppSettingsNotifier(settingsService: mockSettings);

    getIt.registerSingleton<AuthRepository>(mockAuthRepo);
    getIt.registerSingleton<AuthStorage>(AuthStorage(storage: mockStorage));
    getIt.registerSingleton<AppSettingsNotifier>(appSettingsNotifier);
    // AUDIT-FIX 2026-06 #5: router nyní vyžaduje AuthStateNotifier.
    getIt.registerSingleton<AuthStateNotifier>(AuthStateNotifier());
    // 2026-08-04: LoginPage (i redirect routeru) si tahá UserSettingsService
    // z GetIt — bez registrace test padal na
    // „GetIt: Object/factory with type UserSettingsService is not registered".
    getIt.registerSingleton<UserSettingsService>(mockSettings);
  });

  tearDown(() => GetIt.instance.reset());

  testWidgets('App renders without errors', (WidgetTester tester) async {
    await tester.pumpWidget(const GlucoBiteApp());
    await tester.pump();
    // LoginPage._tryAutoLogin je asynchronní (auto-login + kontrola biometrie);
    // nech ji doběhnout, ať setState nepřijde až po konci testu.
    // (pumpAndSettle NE — přihlašovací obrazovka drží CircularProgressIndicator,
    // takže by se nikdy „neusadila".)
    await tester.pump(const Duration(milliseconds: 100));
  });
}
