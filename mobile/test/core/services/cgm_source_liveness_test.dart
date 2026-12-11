// ════════════════════════════════════════════════════════════════════════
// REGRESNÍ OCHRANA BEZPEČNOSTNÍHO VAROVÁNÍ (8/2026)
//
//        ⚠️  MINIMÁLNĚ JEDEN CGM ZDROJ MUSÍ BÝT VŽDY ŽIVÝ.  ⚠️
//
// Bez živého zdroje nefungují hodnoty v reálném čase ANI ALARMY. Když se
// tenhle invariant poruší, MUSÍ uživatel dostat červený banner i notifikaci.
//
// PROČ TENHLE SOUBOR VZNIKL: současně se zaváděl opačně mířící požadavek —
// ZTLUMIT připomínku „možná jste zapomněl zaznamenat výměnu" u senzoru, který
// dojel, zatímco jiný měří. Ztlumení se nesmí ani omylem přelít na varování
// „nemáte žádný živý CGM zdroj"; to musí být při stejné situaci vidět VÍC,
// ne míň. Testy jsou tu proto, aby to příště nešlo rozbít potichu.
//
// Testy jsou čistě funkční (SharedPreferences mock + mock nastavení), žádný
// Drift ani `libsqlite3`.
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/sensor_session_service.dart';

import '../../helpers/mock_user_settings_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockUserSettingsService settings;

  setUp(() {
    settings = createMockUserSettingsService();
  });

  Future<SharedPreferences> prefsWith(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    return SharedPreferences.getInstance();
  }

  group('invariant „aspoň jeden živý CGM zdroj"', () {
    test('nic není přihlášené → porušeno (banner + notifikace MUSÍ naskočit)',
        () async {
      final prefs = await prefsWith(<String, Object>{});
      when(() => settings.isDexcomConnected()).thenAnswer((_) async => false);

      expect(
        await CgmSourceRegistry.liveSourceLabels(
          settings: settings,
          prefs: prefs,
        ),
        isEmpty,
      );
      expect(
        await CgmSourceRegistry.anyLive(settings: settings, prefs: prefs),
        isFalse,
      );
    });

    test('přihlášené Libre → invariant platí', () async {
      final prefs = await prefsWith(<String, Object>{
        BackgroundCgmService.prefLluTokenKey: 'token',
        BackgroundCgmService.prefLluPatientIdKey: 'patient',
      });
      when(() => settings.isDexcomConnected()).thenAnswer((_) async => false);

      expect(
        await CgmSourceRegistry.liveSourceLabels(
          settings: settings,
          prefs: prefs,
        ),
        ['Libre'],
      );
    });

    test('přihlášený Dexcom → invariant platí', () async {
      final prefs = await prefsWith(<String, Object>{});
      when(() => settings.isDexcomConnected()).thenAnswer((_) async => true);

      expect(
        await CgmSourceRegistry.liveSourceLabels(
          settings: settings,
          prefs: prefs,
        ),
        ['Dexcom'],
      );
    });

    test('půlka Libre přihlášení (token bez pacienta) NESTAČÍ', () async {
      final prefs = await prefsWith(<String, Object>{
        BackgroundCgmService.prefLluTokenKey: 'token',
      });
      when(() => settings.isDexcomConnected()).thenAnswer((_) async => false);

      expect(
        await CgmSourceRegistry.anyLive(settings: settings, prefs: prefs),
        isFalse,
      );
    });

    test('chyba čtení Dexcom stavu = NEŽIVÝ (fail-safe: radši varuj)',
        () async {
      final prefs = await prefsWith(<String, Object>{});
      when(() => settings.isDexcomConnected())
          .thenThrow(Exception('secure storage rozbité'));

      expect(
        await CgmSourceRegistry.anyLive(settings: settings, prefs: prefs),
        isFalse,
      );
    });

    test('text varování jmenuje VŠECHNY známé zdroje (ze stejného registru)',
        () async {
      final prefs = await prefsWith(<String, Object>{});
      expect(
        CgmSourceRegistry.allLabels(settings: settings, prefs: prefs),
        // 🔌 Vlna Syai (S1, 27. 10. 2026): třetí zdroj — padá správně, doplněno.
        ['Libre', 'Dexcom', 'Syai'],
      );
    });
  });

  group('most registr ↔ zaznamenaná session', () {
    test('každé ID z registru má rodinu senzoru', () {
      // Bez toho by „aktivní senzor" (data z registrového zdroje) nešlo spárovat
      // se zaznamenanou session (`sensor_type`) → připomínka výměny by se buď
      // netlumila nikdy, nebo tlumila všude.
      for (final d in CgmSourceRegistry.catalog) {
        expect(
          SensorSessionService.familyOfSourceId(d.id),
          isNotNull,
          reason: 'nový zdroj ${d.id} nemá rodinu — doplň familyOfSourceId',
        );
      }
      expect(
        SensorSessionService.familyOfSourceId('libre_linkup'),
        'libre',
      );
      expect(
        SensorSessionService.familyOfSourceId('dexcom_share'),
        'dexcom',
      );
      expect(SensorSessionService.familyOfSourceId('manual'), isNull);
      expect(SensorSessionService.familyOfSourceId(null), isNull);
    });

    test('každá známá RODINA má v registru aspoň jeden zdroj (a naopak)', () {
      // Test výš hlídá směr „ID zdroje → rodina". Tenhle hlídá ten OPAČNÝ:
      // rodina bez zdroje v registru = senzor, jehož data appka nikdy neuvidí
      // jako „živá", takže by se u něj připomínka výměny netlumila nikdy.
      // Dohromady to drží obě tabulky (CgmSourceRegistry.catalog vs
      // SensorSessionService.familyPrefixes) v páru.
      final fromRegistry = CgmSourceRegistry.catalog
          .map((d) => SensorSessionService.familyOfSourceId(d.id))
          .whereType<String>()
          .toSet();
      expect(
        fromRegistry,
        SensorSessionService.knownFamilies.toSet(),
        reason: 'registr CGM zdrojů a familyPrefixes se rozešly',
      );
    });

    test('⛔ nic neměří: varování PLATÍ a připomínka výměny se NEZTLUMÍ',
        () async {
      // Dvě opačně mířící pravidla v jednom testu, protože se nesmí přelít:
      // ztlumení připomínky („měří jiný senzor") vs bezpečnostní varování
      // („nemáte ŽÁDNÝ živý zdroj" → nefungují ani alarmy).
      final prefs = await prefsWith(<String, Object>{});
      when(() => settings.isDexcomConnected()).thenAnswer((_) async => false);

      expect(
        await CgmSourceRegistry.anyLive(settings: settings, prefs: prefs),
        isFalse,
        reason: 'varování musí naskočit',
      );
      final expired = SensorSession(
        id: 'test',
        startedAt: DateTime(2026, 8, 1),
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          expired,
          liveFamilies: const <String>{},
          now: DateTime(2026, 8, 20),
        ),
        isFalse,
        reason: 'bez živého zdroje se nesmí ztlumit ani připomínka výměny',
      );
    });

    test('rodiny sedí na to, co vrací familyOf(sensor_type)', () {
      // Dvě cesty ke stejné rodině: model senzoru vs zdroj glykémie.
      expect(
        SensorSessionService.familyOfSourceId('libre_linkup'),
        SensorSessionService.familyOf('libre2plus'),
      );
      expect(
        SensorSessionService.familyOfSourceId('dexcom_share'),
        SensorSessionService.familyOf('dexcom_one_plus'),
      );
    });
  });
}
