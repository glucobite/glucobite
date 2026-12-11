// V4-OPRAVY (revize V4, 26. 9. 2026) — nastavení: priorita zdrojů offline
// (nález 2, ⚠️ alarmová cesta K2-1) a strop neúplné obnovy (nález 5).
//
// ⭐ Každý ⭐ test na kódu PŘED opravou spadne — důvod je napsaný u testu.
//
//     cd mobile && flutter test test/core/services/v4_opravy_nastaveni_2026_09_26_test.dart
import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/priorita_zdroju_server_sync.dart';
import 'package:mobile/core/services/user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockSecureStorage extends Mock implements FlutterSecureStorage {}

/// Trezor v paměti. [selhaniZapisu] = klíče, jejichž zápis „selže" (Keystore).
_MockSecureStorage _trezor(
  Map<String, String> store, {
  Set<String> selhaniZapisu = const <String>{},
}) {
  final s = _MockSecureStorage();
  when(() => s.read(key: any(named: 'key'))).thenAnswer(
    (inv) async => store[inv.namedArguments[#key] as String],
  );
  when(
    () => s.write(key: any(named: 'key'), value: any(named: 'value')),
  ).thenAnswer((inv) async {
    final key = inv.namedArguments[#key] as String;
    if (selhaniZapisu.contains(key)) throw Exception('keystore nedostupný');
    final value = inv.namedArguments[#value] as String?;
    if (value == null) {
      store.remove(key);
    } else {
      store[key] = value;
    }
  });
  when(() => s.delete(key: any(named: 'key'))).thenAnswer((inv) async {
    store.remove(inv.namedArguments[#key] as String);
  });
  return s;
}

const _libre = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'libre_linkup',
);
const _dexcom = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'dexcom_share',
);

Map<String, dynamic> _profilSPrioritou(CgmSourcePreference p) =>
    <String, dynamic>{
      'data_source_preferences': <String, dynamic>{'cgm': p.toJson()},
    };

Future<void> _offline(Map<String, dynamic> _) async {
  throw Exception('offline');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockDio dio;

  void putVzdyOk() {
    when(() => dio.put<dynamic>(any(), data: any(named: 'data'))).thenAnswer(
      (inv) async => Response<dynamic>(
        requestOptions:
            RequestOptions(path: inv.positionalArguments.first as String),
        statusCode: 200,
      ),
    );
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{
      AccountScope.prefKeyActiveAccountUserId: 7,
    });
    SharedPreferences.resetStatic();
    dio = _MockDio();
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 2 — souběh saveAndPush × hydrate (⚠️ alarmy jedou podle volby)
  // ═════════════════════════════════════════════════════════════════════
  group('nález 2 — priorita CGM: souběh a dopočet mimo obrazovku', () {
    test(
        '⭐ NOC: ťuknu na Libre PRÁVĚ když Senzory dostaly odpověď serveru '
        '(Dexcom) ⇒ zůstane Libre a hypo 3,2 z Libre alarmuje', () async {
      // Dnes by spadl: `saveAndPush` zapsal příznak „čeká" až PO
      // `next.save()` (dva awaity). `hydrate`, který mezitím dostal
      // odpověď serveru, příznak neviděl a uložil STARŠÍ Dexcom přes právě
      // zvolený Libre ⇒ `selectForAlarm` hlídá Dexcom 5,5 ⇒ hypo 3,2
      // z Libre alarm GlucoBite nespustí.
      final prefs = await SharedPreferences.getInstance();
      await _dexcom.save(prefs);
      Future<bool>? tuk;

      await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async {
          // Člověk ťukne (offline PUT) — NEčekáme na dokončení, jako v UI.
          tuk = CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
          return _profilSPrioritou(_dexcom);
        },
        put: _offline,
      );
      await tuk;

      expect(await CgmSourcePreference.load(prefs), _libre);
      expect(CgmPriorityServerSync.isPending(prefs), isTrue);

      // Noc, zamčený telefon: pozadí čte prioritu z úložiště (K2-1).
      final now = DateTime.utc(2026, 9, 26, 3);
      final vyber = CgmSourceSelector.selectForAlarm(
        <CgmRowLike>[
          CgmRowLike(
            source: 'libre_api',
            value: 3.2,
            timestamp: now.subtract(const Duration(minutes: 2)),
          ),
          CgmRowLike(
            source: 'dexcom_share',
            value: 5.5,
            timestamp: now.subtract(const Duration(minutes: 1)),
          ),
        ],
        preference: await CgmSourcePreference.load(prefs),
        now: now,
      );
      expect(vyber.sourceId, 'libre_linkup');
      expect(vyber.series.first.value, 3.2);
    });

    test('příznak „čeká" je zapsaný dřív, než se volba uloží lokálně',
        () async {
      // Synchronní část `saveAndPush` (do prvního awaitu) už musí příznak
      // zapsat do mezipaměti prefs. Dnes: první je `next.save()` ⇒ false.
      final prefs = await SharedPreferences.getInstance();
      final f =
          CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
      expect(CgmPriorityServerSync.isPending(prefs), isTrue);
      await f;
    });

    test(
        '⭐ čekající volba se dopošle i MIMO Senzory — při syncu nastavení '
        '(AppSettingsSyncService.push)', () async {
      // Dnes by spadl: čekající volba se posílala JEN při otevření Senzorů
      // ⇒ server měl dlouho starý Dexcom a po přeinstalaci by se obnovil.
      final prefs = await SharedPreferences.getInstance();
      await CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
      // Záloha nastavení je zablokovaná (profil se ještě nestáhl) — dopočet
      // priority jde přes PROFIL, takže ho blokace nesmí zastavit.
      await prefs.setStringList(
        AppSettingsSyncService.prefSeededKeys,
        <String>[PrefKeys.notifLowThreshold],
      );
      putVzdyOk();
      final service = AppSettingsSyncService(
        dio: dio,
        settings: UserSettingsService(storage: _trezor(<String, String>{})),
      );

      await service.push(force: true);

      verify(
        () => dio.put<dynamic>(
          '/api/v1/profile',
          data: CgmPriorityServerSync.body(_libre),
        ),
      ).called(1);
      expect(CgmPriorityServerSync.isPending(prefs), isFalse);
      // ⛔ Záloha `/app-settings` zůstala zablokovaná (beze změny).
      verifyNever(
        () => dio.put<dynamic>(
          '/api/v1/app-settings',
          data: any(named: 'data'),
        ),
      );
    });

    test('nic nečeká ⇒ sync priority nic neposílá (žádná síť navíc)',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setStringList(
        AppSettingsSyncService.prefSeededKeys,
        <String>[PrefKeys.notifLowThreshold],
      );
      putVzdyOk();
      final service = AppSettingsSyncService(
        dio: dio,
        settings: UserSettingsService(storage: _trezor(<String, String>{})),
      );
      await service.push(force: true);
      verifyNever(
        () => dio.put<dynamic>('/api/v1/profile', data: any(named: 'data')),
      );
    });

    test('čekající volba JINÉHO účtu se při syncu ⛔ nepošle', () async {
      final prefs = await SharedPreferences.getInstance();
      await CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
      await prefs.setInt(AccountScope.prefKeyActiveAccountUserId, 8);
      final poslano = <Map<String, dynamic>>[];

      final hotovo = await CgmPriorityServerSync.flushPending(
        prefs,
        put: (b) async => poslano.add(b),
      );

      expect(hotovo, isTrue);
      expect(poslano, isEmpty);
      expect(prefs.getString(CgmPriorityServerSync.prefKeyPending), isNull);
    });

    test('⭐ wearables: čekající klíč se dopošle při syncu nastavení',
        () async {
      // Dnes by spadl: `AppSettingsSyncService.push` wearables nezná.
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('${kDataSourcePrefix}sleep', 'garmin_ciq');
      await WearablePriorityServerSync.push(
        prefs,
        <String, String>{'sleep': 'garmin_ciq'},
        put: _offline,
      );
      await prefs.setStringList(
        AppSettingsSyncService.prefSeededKeys,
        <String>[PrefKeys.notifLowThreshold],
      );
      putVzdyOk();
      final service = AppSettingsSyncService(
        dio: dio,
        settings: UserSettingsService(storage: _trezor(<String, String>{})),
      );

      await service.push(force: true);

      verify(
        () => dio.put<dynamic>(
          '/api/v1/profile',
          data: <String, dynamic>{
            'data_source_preferences': <String, String>{'sleep': 'garmin_ciq'},
          },
        ),
      ).called(1);
      expect(WearablePriorityServerSync.pendingKeys(prefs), isEmpty);
    });

    test('wearables: klíč jde označit jako čekající PŘED lokálním zápisem',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await WearablePriorityServerSync.oznacitCekajici(
        prefs,
        <String>['hr', 'steps'],
      );
      expect(
        WearablePriorityServerSync.pendingKeys(prefs),
        <String>{'hr', 'steps'},
      );
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 5 — trvale rozbitý Keystore nesmí blokovat zálohu prahů navždy
  // ═════════════════════════════════════════════════════════════════════
  group('nález 5 — strop neúplné obnovy (restore_incomplete)', () {
    void serverMa(Map<String, dynamic> s) {
      when(() => dio.get<Map<String, dynamic>>(any())).thenAnswer(
        (_) async => Response<Map<String, dynamic>>(
          requestOptions: RequestOptions(path: '/api/v1/app-settings'),
          statusCode: 200,
          data: <String, dynamic>{'settings': s},
        ),
      );
    }

    Future<AppSettingsSyncService> rozbityTrezor() async {
      final prefs = await SharedPreferences.getInstance();
      // Po přepnutí účtu / přeinstalaci: push záloh prahů je zablokovaný,
      // dokud se profil nestáhne.
      await prefs.setInt(PrefKeys.accountSwitchedAt, 1);
      serverMa(<String, dynamic>{
        'notif_low_threshold': 3.5,
        'sensor_type': 'dexcom',
      });
      putVzdyOk();
      return AppSettingsSyncService(
        dio: dio,
        settings: UserSettingsService(
          storage: _trezor(
            <String, String>{},
            selhaniZapisu: <String>{'sensor_type'},
          ),
        ),
      );
    }

    test(
        '⭐ Keystore trvale rozbitý: po 3 neúplných obnovách se prahy '
        'uvolní, nový práh se zálohuje a typ senzoru ze zálohy se ⛔ nepřepíše '
        'výchozím', () async {
      // Dnes by spadl: `_markOk` se nikdy nezapíše ⇒ `thresholdsMayBeDefaults`
      // navždy ⇒ push `/app-settings` se nikdy neodešle ⇒ práh 3,5 → 4,0,
      // který si člověk nastaví, se nezálohuje a po další přeinstalaci se
      // obnoví starý.
      final service = await rozbityTrezor();
      for (var i = 0; i < AppSettingsSyncService.maxNeuplnychObnov; i++) {
        await service.pull();
      }
      final prefs = await SharedPreferences.getInstance();
      final status = AppSettingsSyncService.readStatus(prefs);
      expect(status.thresholdsMayBeDefaults, isFalse);
      expect(status.isKnownGood, isTrue);
      // ⭐ Hlasitý stav: banner ví, co se neobnovilo.
      expect(status.trezorNeobnoven, <String>['sensor_type']);
      expect(prefs.getDouble(PrefKeys.notifLowThreshold), 3.5);

      await prefs.setDouble(PrefKeys.notifLowThreshold, 4.0);
      await service.push(force: true);

      final poslano = verify(
        () => dio.put<dynamic>(
          '/api/v1/app-settings',
          data: captureAny(named: 'data'),
        ),
      ).captured.single as Map<String, dynamic>;
      final settings = poslano['settings'] as Map<String, dynamic>;
      expect(settings['notif_low_threshold'], 4.0);
      expect(
        settings['sensor_type'],
        'dexcom',
        reason: 'push nahrazuje celý blob — výchozí hodnota by zálohu '
            'typu senzoru přemazala',
      );
    });

    test('před stropem (2 neúplné obnovy) zůstává push prahů zablokovaný',
        () async {
      final service = await rozbityTrezor();
      for (var i = 0; i < AppSettingsSyncService.maxNeuplnychObnov - 1; i++) {
        await service.pull();
      }
      final prefs = await SharedPreferences.getInstance();
      final status = AppSettingsSyncService.readStatus(prefs);
      expect(status.thresholdsMayBeDefaults, isTrue);
      expect(status.lastErrorCode, 'restore_incomplete');
      expect(status.trezorNeobnoven, isEmpty);
    });

    test('úplná obnova později hlasitý stav zhasne', () async {
      final service = await rozbityTrezor();
      for (var i = 0; i < AppSettingsSyncService.maxNeuplnychObnov; i++) {
        await service.pull();
      }
      // Trezor se „spravil" (nový servis se zdravým úložištěm).
      final zdravy = AppSettingsSyncService(
        dio: dio,
        settings: UserSettingsService(storage: _trezor(<String, String>{})),
      );
      await zdravy.pull();
      final prefs = await SharedPreferences.getInstance();
      final status = AppSettingsSyncService.readStatus(prefs);
      expect(status.isKnownGood, isTrue);
      expect(status.trezorNeobnoven, isEmpty);
      expect(prefs.getInt(AppSettingsSyncService.prefNeuplneObnovy), isNull);
    });
  });
}
