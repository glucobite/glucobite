import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// V1-E / M47 → předáno V1-Z (25. 9. 2026): retry neodeslaného prahu po jídle
/// jde i přes `AppSettingsSyncService.push()`.
///
/// Situace: uživatel v noci offline změnil práh po jídle 10,0 → 7,5. PUT na
/// `/api/v1/profile` selhal ⇒ příznak „čeká". Server (post_meal_monitor) by
/// dál hlídal 10,0. Dřív hodnotu dorovnal jen CGM sync přes
/// `PostMealCheckService` a otevření stránky notifikací; teď i běžný
/// app-settings push.
///
///     cd mobile && flutter test test/core/services/prah_po_jidle_pres_app_settings_2026_09_25_test.dart
class _MockDio extends Mock implements Dio {}

class _MockUserSettings extends Mock implements UserSettingsService {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockDio dio;
  late AppSettingsSyncService service;

  setUp(() {
    dio = _MockDio();
    service = AppSettingsSyncService(dio: dio, settings: _MockUserSettings());
    when(() => dio.put<dynamic>(any(), data: any(named: 'data'))).thenAnswer(
      (inv) async => Response<dynamic>(
        requestOptions:
            RequestOptions(path: inv.positionalArguments.first as String),
        statusCode: 200,
      ),
    );
  });

  /// Push se ODLOŽÍ (zástupka + nestažený profil) ⇒ blob `/app-settings`
  /// neodejde a `_buildSettingsMap` se vůbec nevolá — test tak hlídá jen
  /// cestu prahu.
  Future<SharedPreferences> odlozenyPush(Map<String, Object> extra) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      PrefKeys.notifRapidFallThreshold: PrefKeys.defaultRapidFallThreshold,
      ...extra,
    });
    final prefs = await SharedPreferences.getInstance();
    await AppSettingsSyncService.markSeededDefault(
      prefs,
      PrefKeys.notifRapidFallThreshold,
    );
    return prefs;
  }

  test('neodeslaný práh 7,5 → push ho pošle na /api/v1/profile a shodí příznak',
      () async {
    final prefs = await odlozenyPush(<String, Object>{
      UserSettingsService.postMealThresholdKey: 7.5,
      UserSettingsService.postMealThresholdPendingKey: true,
    });

    await service.push(force: true);

    // ⛔ Dnes (před V1-Z) push na profil vůbec nesahá ⇒ called(1) spadne
    //    na „No matching calls".
    verify(
      () => dio.put<dynamic>(
        '/api/v1/profile',
        data: <String, dynamic>{'post_meal_threshold': 7.5},
      ),
    ).called(1);
    expect(UserSettingsService.isPostMealThresholdPending(prefs), isFalse);
    // Pojistka proti přemazání zálohy platí dál: blob neodešel.
    verifyNever(
      () => dio.put<dynamic>('/api/v1/app-settings', data: any(named: 'data')),
    );
  });

  test('bez příznaku „čeká" se na profil NIC neposílá', () async {
    await odlozenyPush(<String, Object>{
      UserSettingsService.postMealThresholdKey: 7.5,
    });

    await service.push(force: true);

    verifyNever(() => dio.put<dynamic>(any(), data: any(named: 'data')));
  });

  test('PUT prahu selže → příznak zůstane (retry příště), push nespadne',
      () async {
    when(
      () => dio.put<dynamic>('/api/v1/profile', data: any(named: 'data')),
    ).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/api/v1/profile'),
        type: DioExceptionType.connectionTimeout,
      ),
    );
    final prefs = await odlozenyPush(<String, Object>{
      UserSettingsService.postMealThresholdKey: 7.5,
      UserSettingsService.postMealThresholdPendingKey: true,
    });

    await service.push(force: true);

    expect(UserSettingsService.isPostMealThresholdPending(prefs), isTrue);
    expect(prefs.getDouble(UserSettingsService.postMealThresholdKey), 7.5);
  });
}
