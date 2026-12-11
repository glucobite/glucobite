// 🧪 Zkušebna Z (emulátor, HEAD 40efb861), nálezy ZK-3 a ZK-4 — 27. 10. 2026.
//
// ZK-3 „dnes spadne → po opravě projde":
//   * notifikace id 41 při zapnutém, ale mlčícím Syai psala „není přihlášený
//     žádný senzor (Libre, Dexcom ani Syai)" — Přehled přitom správně „Syai
//     neposílá data déle než 15 minut". Po opravě říká totéž co Přehled.
//   * stránka Syai ukazovala „Syai připojeno ✅" a zároveň „Ze Syai zatím
//     v telefonu není žádná hodnota" (hodnota z fronty ještě nebyla v DB).
// ZK-4 „dnes spadne → po opravě projde":
//   * chybí access token a obnova DOČASNĚ selže ⇒ formulář bez věty proč.
//     Po opravě appka ví, že selhání bylo dočasné, a stránka to řekne.
//   * alarm ze zastaralé hodnoty: platí STEJNÁ brána stáří jako pro Libre /
//     Dexcom (`checkGlucoseAlarm`, AUD8-M2-001: nejnovější bod starší než
//     „ztráta signálu po X min", výchozí 15 min ⇒ ⛔ prahový alarm) — Syai jde
//     tímtéž výběrem i branou (zámek, ⛔ nový práh).
import 'dart:io';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_syai_page.dart';

class _MockAuthApi extends Mock implements AuthApi {}

class _MockAuthStorage extends Mock implements AuthStorage {}

class _MockCookieJar extends Mock implements PersistCookieJar {}

final String _src =
    File('lib/core/services/background_cgm_service.dart').readAsStringSync();

String _telo(String nazev) {
  final i = _src.indexOf('static Future<void> $nazev(');
  expect(i, greaterThanOrEqualTo(0), reason: '$nazev nenalezena');
  final konec = _src.indexOf('\n  static ', i + 10);
  return _src.substring(i, konec < 0 ? _src.length : konec);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ZK-3 notifikace id 41 při mlčícím Syai', () {
    final ted = DateTime(2026, 10, 27, 12);

    test('zk3_notifikace_syai_mlci_rika_syai_2026_10_27', () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: null,
        tokenFaultCode: null,
        posledniMereniMs:
            ted.subtract(const Duration(hours: 2)).millisecondsSinceEpoch,
        ted: ted,
        syaiStav: SyaiStavPripojeni.mlci,
      );
      expect(n.title, 'Syai neposílá hodnoty');
      expect(n.body, contains('Syai neposílá data déle než 15 minut'));
      expect(n.body, isNot(contains('není přihlášený žádný senzor')));
      expect(n.body, isNot(contains('Není přihlášený žádný senzor')));
    });

    test('zk3_notifikace_syai_nic_neprislo_2026_10_27', () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: null,
        tokenFaultCode: null,
        syaiStav: SyaiStavPripojeni.nicNeprislo,
      );
      expect(n.body, startsWith('Ze Syai zatím nepřišla žádná hodnota'));
    });

    test('zk3_bez_syai_a_konkretni_selhani_beze_zmeny_2026_10_27', () {
      for (final s in <SyaiStavPripojeni?>[
        null,
        SyaiStavPripojeni.vypnuto,
        SyaiStavPripojeni.pripojeno,
        SyaiStavPripojeni.cekamNaPrvniHodnotu,
      ]) {
        final n = BackgroundCgmService.cgmDisconnectNotice(
          resetAt: null,
          loginFailedAt: null,
          tokenUnavailableAt: null,
          tokenFaultCode: null,
          syaiStav: s,
        );
        expect(n.title, 'Senzor není připojený k této aplikaci', reason: '$s');
      }
      // Token má dál přednost; reset úložiště / Dexcom login taky.
      expect(
        BackgroundCgmService.cgmDisconnectNotice(
          resetAt: null,
          loginFailedAt: null,
          tokenUnavailableAt: 1,
          tokenFaultCode: null,
          syaiStav: SyaiStavPripojeni.mlci,
        ).title,
        'Alarmy se nevyhodnocují — otevřete GlucoBite',
      );
      expect(
        BackgroundCgmService.cgmDisconnectNotice(
          resetAt: null,
          loginFailedAt: 1,
          tokenUnavailableAt: null,
          tokenFaultCode: null,
          syaiStav: SyaiStavPripojeni.mlci,
        ).body,
        contains('Dexcomu'),
      );
    });

    test('zk3_kanal_a_id_beze_zmeny_2026_10_27', () {
      final t = _telo('_checkCgmSourceDisconnected');
      expect(t, contains('syaiStav: _syaiStavNehazi(prefs)'));
      expect(t, contains('id: 41,'));
      expect(t, contains('channelId: _signalLostChannelId,'));
    });
  });

  group('ZK-3 stránka Syai — jeden stav', () {
    final ted = DateTime(2026, 10, 27, 12);

    test('zk3_stranka_pripojeno_neni_bez_hodnoty_2026_10_27', () {
      final ms = ted.subtract(const Duration(minutes: 2)).millisecondsSinceEpoch;
      // Karta podle týchž prefs tvrdí „připojeno"…
      expect(
        vyhodnotStavSyai(
          zapnuto: true,
          zapnutoOdMs: ms - 60000,
          posledniHodnotaMs: ms,
          ted: ted,
        ),
        SyaiStavPripojeni.pripojeno,
      );
      // …takže řádek hodnoty ⛔ smí říct „žádná hodnota" (DB ještě prázdná).
      expect(
        vyberHodnotuDetailuSyai(
          nacteno: true,
          casVDb: null,
          posledniHodnotaMs: ms,
        ),
        SyaiDetailHodnota.jenVeFronte,
      );
      // Otisk neznámý PO hodnotě ⇒ proč (⛔ „uloží se s první hodnotou").
      expect(
        vyberOtiskDetailuSyai(otisk: null, hodnotaPrisla: true),
        SyaiDetailOtisk.neznamyPoHodnote,
      );
    });

    test('zk3_stranka_ostatni_stavy_2026_10_27', () {
      final db = ted.subtract(const Duration(minutes: 1));
      expect(
        vyberHodnotuDetailuSyai(
          nacteno: true,
          casVDb: db,
          posledniHodnotaMs: db.millisecondsSinceEpoch,
        ),
        SyaiDetailHodnota.zDb,
      );
      // Ve frontě je NOVĚJŠÍ než v DB ⇒ ukázat novější.
      expect(
        vyberHodnotuDetailuSyai(
          nacteno: true,
          casVDb: db.subtract(const Duration(hours: 1)),
          posledniHodnotaMs: db.millisecondsSinceEpoch,
        ),
        SyaiDetailHodnota.jenVeFronte,
      );
      expect(
        vyberHodnotuDetailuSyai(
          nacteno: true,
          casVDb: null,
          posledniHodnotaMs: null,
        ),
        SyaiDetailHodnota.zadna,
      );
      expect(
        vyberHodnotuDetailuSyai(
          nacteno: false,
          casVDb: null,
          posledniHodnotaMs: null,
        ),
        SyaiDetailHodnota.nacitam,
      );
      expect(
        vyberOtiskDetailuSyai(otisk: 'ab', hodnotaPrisla: true),
        SyaiDetailOtisk.znamy,
      );
      expect(
        vyberOtiskDetailuSyai(otisk: '', hodnotaPrisla: false),
        SyaiDetailOtisk.poPrvniHodnote,
      );
    });
  });

  group('ZK-4 přihlášení po dočasně nepovedené obnově', () {
    late _MockAuthApi api;
    late _MockAuthStorage storage;
    late _MockCookieJar jar;
    late AuthRepositoryImpl repo;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      AuthRepositoryImpl.resetObnovaDocasneSelhalaProTest();
      api = _MockAuthApi();
      storage = _MockAuthStorage();
      jar = _MockCookieJar();
      repo = AuthRepositoryImpl(
        authApi: api,
        authStorage: storage,
        cookieJar: jar,
      );
      when(() => storage.isLoggedInWithin(const Duration(days: 7)))
          .thenAnswer((_) async => true);
      when(() => storage.clearAll()).thenAnswer((_) async {});
      when(() => jar.deleteAll()).thenAnswer((_) async {});
    });

    test('zk4_docasne_selhani_obnovy_se_zapamatuje_2026_10_27', () async {
      when(() => api.refresh()).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
          type: DioExceptionType.connectionTimeout,
        ),
      );
      expect(await repo.tryAutoLogin(), isFalse);
      expect(AuthRepositoryImpl.posledniObnovaDocasneSelhala, isTrue);
      verifyNever(() => storage.clearAll());
    });

    test('zk4_odmitnuti_401_neni_docasne_2026_10_27', () async {
      when(() => api.refresh()).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
          type: DioExceptionType.badResponse,
          response: Response<dynamic>(
            requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
            statusCode: 401,
          ),
        ),
      );
      expect(await repo.tryAutoLogin(), isFalse);
      expect(AuthRepositoryImpl.posledniObnovaDocasneSelhala, isFalse);
    });

    test('zk4_karta_s_vetou_jen_bez_tokenu_a_bez_vynuceni_2026_10_27', () {
      bool k({
        bool ok = false,
        bool docasne = true,
        bool zustalo = false,
        bool vynucene = false,
      }) =>
          loginVysvetlitDocasnouObnovu(
            autoLoginOk: ok,
            obnovaDocasneSelhala: docasne,
            prihlaseniZustalo: zustalo,
            vynuceneOdhlaseni: vynucene,
          );
      expect(k(), isTrue, reason: 'ZK-4: chybí token, obnova dočasně selhala');
      expect(k(ok: true), isFalse);
      expect(k(docasne: false), isFalse, reason: 'běžné první přihlášení');
      expect(k(zustalo: true), isFalse, reason: 'to řeší karta P14');
      expect(k(vynucene: true), isFalse, reason: 'to řeší karta AUD-03');
    });
  });

  group('ZK-4 alarm z hodnoty naměřené během odhlášení', () {
    test('zk4_syai_stejna_brana_stari_jako_libre_dexcom_2026_10_27', () {
      // Syai jde do TÉHOŽ výběru alarmu jako Libre / Dexcom …
      final sync = _telo('_bgSyncCGM');
      expect(sync, contains('[...readings, ...alarmExtra, ...syai.proAlarm]'));
      expect(sync, contains('readingTimestamp: newestTs,'));
      // … a přes TUTÉŽ bránu stáří (práh ztráty signálu, výchozí 15 min).
      final i = _src.indexOf('static Future<void> checkGlucoseAlarm(');
      final brana = _src.substring(i, _src.indexOf('final highThreshold', i));
      expect(brana, contains('PrefKeys.notifSignalLossMinutes'));
      expect(
        brana,
        contains(
          'if (DateTime.now().difference(readingTimestamp).inMinutes > '
          'slMinGate) {',
        ),
      );
      expect(PrefKeys.defaultSignalLossMinutes, 15);
    });
  });
}
