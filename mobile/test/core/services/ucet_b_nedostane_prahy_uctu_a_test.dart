// 🔴🔴 POJISTKA: po přepnutí účtu ⛔ NESMÍ zůstat nic od předchozího člověka.
//
// ## Co se opravovalo (AUD-02, nález externího auditu Codex, 11. 9. 2026)
//
// `_reconcileAccount` při přepnutí účtu mazal databázi, fotky, CGM
// přihlášení a synchronizační kurzory — ⛔ **ale ani jedno nastavení.**
//
// Účtu B tedy zůstaly viset hodnoty účtu A:
//
//   * ⚠️ `notif_low_threshold` / `notif_high_threshold` — **hypo a hyper
//     práh**, které čte produkční evaluátor `checkGlucoseAlarm()`;
//   * ⚠️ `notif_signal_loss_minutes` — brána stáří měření; ⛔ když se
//     překročí, práh se **vůbec nevyhodnotí**;
//   * 🔴🔴 `bgcgm_prev_alarm_value_<zdroj>` a `cgm_last_alarm_ts_<zdroj>` —
//     **naměřená hodnota a čas předchozího člověka**;
//   * 🔴 `biometric_email` / `biometric_password` — přihlášení účtu A.
//
// ## ⭐⭐ Tři pravidla, která tenhle test zamyká
//
// 1. *Přepnutí účtu má telefon uvést do stavu **ČERSTVÉHO TELEFONU** pro
//    nový účet* — ⛔ ne do zvlášť vymyšleného stavu. Ten stav appka umí.
// 2. *Vylučovací seznam je SLIB, že ho budeš udržovat.* Proto se tu
//    porovnávají seznamy s `PrefKeys` — ⭐ nový klíč musí být zařazený,
//    ⛔ jinak test spadne.
// 3. *Dvě různé cesty do téhož nebezpečného stavu potřebují dvě různá
//    měřidla.* `thresholdsMayBeDefaults` uměl poznat jen průvodce; přepnutí
//    účtu mu proklouzlo — a s ním i destruktivní `push()`.
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: ⛔ nespouští `checkGlucoseAlarm()` ani
// nativní službu. Hlídá **stav úložiště**, ze kterého alarm čte — právě
// tam byla cizí čísla.
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

class _TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      data[key];

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Telefon účtu A těsně před přepnutím.
Map<String, Object> _prefsUctuA() => {
      // ⚠️ prahy, které řídí alarm
      PrefKeys.notifLowThreshold: 4.6,
      PrefKeys.notifHighThreshold: 8.2,
      PrefKeys.notifLowEnabled: true,
      PrefKeys.notifSignalLossMinutes: 45,
      PrefKeys.legacyBgcgmLowThreshold: 4.6,
      // 🔴🔴 naměřená data účtu A
      '${PrefKeys.cgmAlarmPrevValuePrefix}dexcom': 5.5,
      '${PrefKeys.cgmAlarmGateTsPrefix}dexcom': 1757000000000,
      '${PrefKeys.cgmAlarmPrevValuePrefix}libre': 6.1,
      // rozhodnutí účtu A o monitoringu
      BackgroundCgmService.prefKeyEnabled: false,
      BackgroundCgmService.prefKeyReenableAfterLogin: true,
      // diagnostika účtu A
      PrefKeys.dexcomLoginFailedAt: 1757000000000,
      PrefKeys.cgmLibreTimezone: 'Europe/Prague',
      // ⭐ blokátory samoopravy
      AppSettingsSyncService.prefLastOkAtMs: 1757000000000,
      AppSettingsSyncService.prefLocalChangeAtMs: 1757000000000,
      // 🖥️ značky ZAŘÍZENÍ — ⛔ tyhle přežít MUSÍ
      PrefKeys.dbKeyCreatedAt: 1750000000000,
      PrefKeys.secureStorageResetAt: 1751000000000,
      PrefKeys.dbQuarantinePath: '/data/glucobite.sqlite.necitelna-1.bak',
      PrefKeys.thresholdsMigratedV1: true,
    };

Map<String, String> _trezorUctuA() => {
      'alarm_hypo_threshold': '4.6',
      'wizard_completed': 'true',
      'biometric_email': 'ucetA@example.com',
      'biometric_password': 'tajne',
      'libre3_sensor_uid': 'deadbeef',
      'pen_configs': '[{"id":1}]',
      'nightscout_url': 'https://ucetA.example.com',
      'influxdb_token': 'token-uctu-A',
      'glucose_target_low': '4.0',
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _TrezorVPameti trezor;

  setUp(() {
    SharedPreferences.setMockInitialValues(_prefsUctuA());
    trezor = _TrezorVPameti()..data.addAll(_trezorUctuA());
  });

  Future<SharedPreferences> prepni() async {
    await AccountSwitchCleanup.smazOsobniNastaveni(trezor: trezor);
    return SharedPreferences.getInstance();
  }

  group('🔴 prahy alarmu po přepnutí účtu', () {
    test('🔴🔴 hypo práh účtu A je PRYČ ⇒ platí výchozí, ⛔ ne cizí',
        () async {
      final prefs = await prepni();

      expect(
        prefs.getDouble(PrefKeys.notifLowThreshold),
        isNull,
        reason: '🔴 4,6 mmol/L patřilo účtu A. Kdyby to tu zůstalo, '
            '`checkGlucoseAlarm()` by účtu B hlásilo hypo podle CIZÍHO '
            'čísla — a nikdo by se to nedozvěděl.',
      );
      expect(prefs.getDouble(PrefKeys.notifHighThreshold), isNull);
      expect(
        prefs.getDouble(PrefKeys.legacyBgcgmLowThreshold),
        isNull,
        reason: '🪤 Legacy klíč se čte jako FALLBACK. Smazat jen nový práh '
            'by cizí hodnotu nechalo prosáknout zadními vrátky.',
      );
      expect(
        prefs.getInt(PrefKeys.notifSignalLossMinutes),
        isNull,
        reason: '⚠️ Tohle není práh, ale BRÁNA STÁŘÍ. Při jejím překročení '
            'se práh ⛔ vůbec nevyhodnotí — cizí hodnota tu alarm umlčí.',
      );
    });

    test('🔴🔴 naměřená data účtu A (základna + časová brána) jsou PRYČ',
        () async {
      final prefs = await prepni();

      for (final klic in prefs.getKeys()) {
        expect(
          klic.startsWith(PrefKeys.cgmAlarmPrevValuePrefix) ||
              klic.startsWith(PrefKeys.cgmAlarmGateTsPrefix),
          isFalse,
          reason: '🔴🔴 `$klic` nese GLYKÉMII A ČAS předchozího člověka. '
              'Data z databáze se při přepnutí mažou — tyhle klíče do '
              '14. 9. ne. ⇒ První měření účtu B se porovnalo s cizí '
              'základnou a časová brána ho mohla zahodit jako „starší". '
              '⛔ To alarm UMLČÍ, ⛔ nejen posune.',
        );
      }
    });

    test('⭐ rozhodnutí účtu A o monitoringu se ⛔ nedědí', () async {
      final prefs = await prepni();

      expect(
        prefs.getBool(BackgroundCgmService.prefKeyEnabled),
        isNull,
        reason: '⭐ Prázdno = „účet B se ještě nerozhodl" ⇒ '
            '`enableByDefaultIfUndecided()` mu monitoring zapne podle '
            'politiky appky. ⭐ Alarmy tedy běží dál — ⛔ jen ne podle '
            'volby cizího člověka.',
      );
      expect(
        prefs.getBool(BackgroundCgmService.prefKeyReenableAfterLogin),
        isNull,
        reason: '🔴 Tenhle příznak zapsal účet A při SVÉM odhlášení. '
            'Do 14. 9. zapnul monitoring komukoli, kdo se přihlásil další.',
      );
    });
  });

  group('🔒 trezor: nic osobního od účtu A nezůstane', () {
    test('🔴 biometrické přihlášení účtu A je PRYČ', () async {
      await prepni();
      expect(
        trezor.data['biometric_email'],
        isNull,
        reason: '🔴 `clearBiometricCredentials()` ⛔ neměla v celém `lib/` '
            'jediného volajícího. Přihlašovací údaje účtu A tedy na '
            'telefonu zůstávaly i po přepnutí.',
      );
      expect(trezor.data['biometric_password'], isNull);
    });

    test('⭐ prahy, průvodce, senzor, pero i integrace jsou pryč', () async {
      await prepni();
      for (final klic in _trezorUctuA().keys) {
        expect(
          trezor.data[klic],
          isNull,
          reason: '⛔ `$klic` patří účtu A. Po přepnutí má být telefon '
              'pro účet B ČERSTVÝ.',
        );
      }
    });
  });

  group('🖥️ ⛔ co se mazat NESMÍ', () {
    test('🔴 značky ZAŘÍZENÍ přežijí (jinak zahodíme paměť o poruchách)',
        () async {
      final prefs = await prepni();

      expect(
        prefs.getInt(PrefKeys.dbKeyCreatedAt),
        isNotNull,
        reason: '🔴🔴 Tahle značka je JEDINÉ, co rozliší „klíč k databázi '
            'tu nikdy nebyl" od „klíč zmizel" (AUD-04). Smazat ji při '
            'přepnutí účtu by tu ochranu odzbrojilo.',
      );
      expect(prefs.getString(PrefKeys.dbQuarantinePath), isNotNull,
          reason: '🔒 Cesta k odložené databázi ⛔ nesmí zmizet — bez ní '
              'je to na disku jen záhadné smetí.',);
      expect(prefs.getInt(PrefKeys.secureStorageResetAt), isNotNull);
      expect(prefs.getBool(PrefKeys.thresholdsMigratedV1), isNotNull,
          reason: '⚠️ Smazání by spustilo migraci prahů znovu.',);
    });
  });

  group('🔓 samooprava: nastavení účtu B se opravdu stáhne', () {
    test('🪤 blokátory stažení jsou vynulované', () async {
      final prefs = await prepni();
      expect(
        prefs.getInt(AppSettingsSyncService.prefLastOkAtMs),
        isNull,
        reason: '🪤 „Už jsme jednou úspěšně stáhli" platilo o účtu A. '
            'Dokud tam ta značka byla, `pullIfNeverRestored()` byl '
            '⛔ NAVŽDY no-op a nastavení účtu B nedorazilo nikdy.',
      );
      expect(
        prefs.getInt(AppSettingsSyncService.prefLocalChangeAtMs),
        isNull,
        reason: '🪤 „Člověk to vědomě nastavil" — o účtu A. Nechat to tam '
            'znamená tvrdit, že účet B své hodnoty potvrdil, i když je '
            'nikdy neviděl.',
      );
    });

    test('🔴🔴 push je ZAKÁZANÝ, dokud nastavení účtu B nedorazí', () async {
      final prefs = await prepni();
      final stav = AppSettingsSyncService.readStatus(prefs);

      expect(stav.poPrepnutiUctu, isTrue);
      expect(
        stav.thresholdsMayBeDefaults,
        isTrue,
        reason: '🔴🔴 `PUT /app-settings` nahrazuje CELÝ blob. Kdyby push '
            'prošel, VÝCHOZÍ prahy by přepsaly serverovou zálohu účtu B — '
            'a ten by se ke svým číslům už nikdy nedostal. '
            '🪤 Do 14. 9. tuhle cestu `thresholdsMayBeDefaults` nepoznal: '
            'stál výhradně na zástupkách od průvodce, a ty jsou po '
            'přepnutí prázdné.',
      );
    });

    test('✅ po ÚSPĚŠNÉM stažení mezičas končí — banner zhasne, push se pustí',
        () async {
      var prefs = await prepni();
      // Simulace toho, co dělá `_markOk` po úspěšném pullu.
      await prefs.setInt(AppSettingsSyncService.prefLastOkAtMs,
          DateTime.now().millisecondsSinceEpoch,);
      await prefs.remove(PrefKeys.accountSwitchedAt);

      prefs = await SharedPreferences.getInstance();
      final stav = AppSettingsSyncService.readStatus(prefs);
      expect(stav.isKnownGood, isTrue);
      expect(
        stav.thresholdsMayBeDefaults,
        isFalse,
        reason: '⭐ Varování nad stavem, který pominul, je výcvik varování '
            'přehlížet. Mezičas MUSÍ umět skončit.',
      );
    });
  });

  group('🪤 pojistky pod ostatními testy', () {
    test('⭐⭐ KAŽDÝ klíč z `PrefKeys` je zařazený — osobní, nebo zařízení',
        () {
      // ⭐⭐ *Vylučovací seznam je SLIB, že ho budeš udržovat.* Bez tohohle
      // testu by nový osobní klíč tiše přežíval přepnutí účtu a nikdo by
      // se to nedozvěděl — přesně tak vznikl celý AUD-02.
      const znameMimo = <String>{
        // prefixy, řeší se zvlášť (`prefsOsobniPrefixy`)
        PrefKeys.cgmAlarmGateTsPrefix,
        PrefKeys.cgmAlarmPrevValuePrefix,
        // příznak mezičasu — ⭐ zapisuje ho sám úklid, ⛔ nemaže
        PrefKeys.accountSwitchedAt,
      };

      final zarazene = {
        ...AccountSwitchCleanup.prefsOsobni,
        ...AccountSwitchCleanup.prefsZarizeni,
        ...znameMimo,
      };

      final chybi = _vsechnyPrefKeys().where((k) => !zarazene.contains(k));
      expect(
        chybi,
        isEmpty,
        reason: '⛔ Tyhle klíče z `PrefKeys` nikdo nezařadil. '
            'Rozhodni u KAŽDÉHO: patří člověku (⇒ `prefsOsobni`), '
            'nebo telefonu (⇒ `prefsZarizeni`)? '
            '🪤 Nezařazený klíč = tiše přežije přepnutí účtu.',
      );
    });

    test('⭐ klíč ⛔ nesmí být v obou seznamech zároveň', () {
      final prunik = AccountSwitchCleanup.prefsOsobni
          .toSet()
          .intersection(AccountSwitchCleanup.prefsZarizeni.toSet());
      expect(prunik, isEmpty,
          reason: '⛔ „Maže se" a „nemaže se" jsou neslučitelné.',);
    });

    test('⭐ výchozí stav testu OPRAVDU obsahuje cizí hodnoty', () async {
      // 🪤 Kdyby se `setMockInitialValues` minulo účinkem, všechny testy
      // „je to pryč" by prošly nad PRÁZDNÝM úložištěm a netvrdily by nic.
      final pred = await SharedPreferences.getInstance();
      expect(pred.getDouble(PrefKeys.notifLowThreshold), 4.6);
      expect(trezor.data['biometric_email'], isNotNull);
      expect(
        pred.getKeys().where(
              (k) => k.startsWith(PrefKeys.cgmAlarmPrevValuePrefix),
            ),
        isNotEmpty,
      );
    });
  });
}

/// Všechny hodnoty `String` konstant z `PrefKeys` — čte se ze ZDROJÁKU,
/// ⛔ ne z ručně udržovaného seznamu (ten by se rozešel).
List<String> _vsechnyPrefKeys() {
  final zdroj =
      File('lib/core/constants/pref_keys.dart').readAsStringSync();
  final bezKomentaru = zdroj
      .split('\n')
      .where((r) => !r.trimLeft().startsWith('//'))
      .join('\n');
  final vzor = RegExp(r"static\s+const\s+(?:String\s+)?\w+\s*=\s*\n?\s*'([^']+)'");
  return vzor
      .allMatches(bezKomentaru)
      .map((m) => m.group(1)!)
      .toList(growable: false);
}
