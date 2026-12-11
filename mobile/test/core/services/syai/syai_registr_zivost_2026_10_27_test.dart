// 🔌 SYAI (vlna Syai, S1, 27. 10. 2026): Syai v registru zdrojů, živost,
// rodina senzoru, stav připojení a úklid.
//
// 🔴 Alarmová cesta (A7): bez položky v `CgmSourceRegistry.catalog` by Syai
// v alarmech vedle Libre / Dexcom CHYBĚL — výběr alarmu jde nad registrem.
// „Dnes spadne → po opravě projde": před S1 `forSourceValue('syai_app')`
// vracel `null` a hypo jen na Syai by se neposoudila jako senzor.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/cgm_bez_senzoru.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/syai/syai_texty.dart';

import '../../../helpers/mock_user_settings_service.dart';

final DateTime t = DateTime(2026, 10, 27, 3, 0);

CgmRowLike syai(double v, {int minutesAgo = 0}) => CgmRowLike(
      source: SyaiKlice.zdrojGlykemie,
      value: v,
      timestamp: t.subtract(Duration(minutes: minutesAgo)),
    );

CgmRowLike libre(double v, {int minutesAgo = 0}) => CgmRowLike(
      source: 'libre_api',
      value: v,
      timestamp: t.subtract(Duration(minutes: minutesAgo)),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('kontrakt zdroje (§3.4) — ID se už NIKDY nemění', () {
    test('syai_kontrakt_zdroje_2026_10_27', () {
      final d = CgmSourceRegistry.forSourceValue('syai_app');
      expect(d, isNotNull);
      expect(d!.id, 'syai');
      expect(d.label, 'Syai');
      expect(CgmSourceRegistry.byId('syai')?.sourceValues, <String>['syai_app']);
      expect(SyaiKlice.idempotencyKey(1761534000123), 'syai_1761534000');
      // Syai NENÍ historický zdroj bez odesílání — na server se posílá.
      expect(
        CgmSourceRegistry.historickeZdrojeBezOdesilani,
        isNot(contains('syai_app')),
      );
    });

    test('syai_rodina_a_zivotnost_14_dni_2026_10_27', () {
      expect(SensorSessionService.familyOfSourceId('syai'), 'syai');
      expect(SensorSessionService.familyOf('syai_tag'), 'syai');
      expect(SensorSessionService.defaultDurationFor('syai_tag'), 14);
      expect(SensorSessionService.labelFor('syai_tag'), 'Syai Tag');
      expect(SensorSessionService.presetForWizardSensorType('syai'), 'syai_tag');
    });
  });

  group('🔴 alarmy nad registrem (A7)', () {
    test('syai_hypo_jen_na_syai_zazvoni_2026_10_27', () {
      // Libre 6,0 a Syai 3,2, priorita nenastavená ⇒ hlídají se OBA čerstvé
      // senzory (O1 → c) ⇒ hypo na Syai se vyhodnotí.
      final sel = CgmSourceSelector.selectForAlarm(
        <CgmRowLike>[libre(6.0, minutesAgo: 1), syai(3.2, minutesAgo: 2)],
        now: t,
      );
      expect(sel.evaluatesAll, isTrue);
      expect(sel.freshSeriesBySource.keys, containsAll(<String>['syai']));
      expect(sel.freshSeriesBySource['syai']!.first.value, 3.2);
    });

    test('syai_jediny_zdroj_alarm_ho_pozna_2026_10_27', () {
      final sel =
          CgmSourceSelector.selectForAlarm(<CgmRowLike>[syai(3.0)], now: t);
      expect(sel.sourceId, 'syai');
      expect(sel.series.single.value, 3.0);
    });

    test('syai_vypnuty_alarmy_libre_beze_zmeny_2026_10_27', () {
      // Bez řádků Syai je výběr pro Libre přesně jako před vlnou.
      final sel = CgmSourceSelector.selectForAlarm(
        <CgmRowLike>[libre(3.1, minutesAgo: 1), libre(3.4, minutesAgo: 6)],
        now: t,
      );
      expect(sel.sourceId, 'libre_linkup');
      expect(sel.series.map((r) => r.value), <double>[3.1, 3.4]);
      expect(sel.evaluatesAll, isFalse);
    });
  });

  group('živost (S2 / S8) — pozitivní detekce', () {
    late MockUserSettingsService settings;
    setUp(() {
      settings = createMockUserSettingsService();
      when(() => settings.isDexcomConnected()).thenAnswer((_) async => false);
    });

    Future<SharedPreferences> prefsWith(Map<String, Object> v) async {
      SharedPreferences.setMockInitialValues(v);
      return SharedPreferences.getInstance();
    }

    test('syai_vypnute_neni_zive_2026_10_27', () async {
      final prefs = await prefsWith(<String, Object>{
        SyaiKlice.prefPosledniHodnotaTs: DateTime.now().millisecondsSinceEpoch,
      });
      expect(
        await CgmSourceRegistry.liveSourceLabels(settings: settings, prefs: prefs),
        isEmpty,
      );
    });

    test('syai_zapnute_cerstve_je_zive_2026_10_27', () async {
      final ted = DateTime.now();
      final prefs = await prefsWith(<String, Object>{
        SyaiKlice.prefZapnuto: true,
        SyaiKlice.prefZapnutoOd:
            ted.subtract(const Duration(hours: 1)).millisecondsSinceEpoch,
        SyaiKlice.prefPosledniHodnotaTs:
            ted.subtract(const Duration(minutes: 4)).millisecondsSinceEpoch,
      });
      expect(
        await CgmSourceRegistry.liveSourceLabels(settings: settings, prefs: prefs),
        <String>['Syai'],
      );
    });

    test('syai_mlci_neni_zive_a_rekne_proc_2026_10_27', () async {
      final ted = DateTime.now();
      final prefs = await prefsWith(<String, Object>{
        SyaiKlice.prefZapnuto: true,
        SyaiKlice.prefZapnutoOd:
            ted.subtract(const Duration(hours: 2)).millisecondsSinceEpoch,
        SyaiKlice.prefPosledniHodnotaTs:
            ted.subtract(const Duration(minutes: 20)).millisecondsSinceEpoch,
      });
      expect(
        await CgmSourceRegistry.anyLive(settings: settings, prefs: prefs),
        isFalse,
        reason: 'banner + notifikace „žádný živý zdroj" musí naskočit',
      );
      final text = textSyaiNedodava(SyaiNastaveni.stav(prefs, ted));
      expect(text, contains('Syai neposílá data'));
    });
  });

  group('stav připojení (DK11)', () {
    int ms(Duration zpet) => t.subtract(zpet).millisecondsSinceEpoch;

    test('syai_stavy_pripojeni_2026_10_27', () {
      expect(
        vyhodnotStavSyai(
          zapnuto: false,
          zapnutoOdMs: null,
          posledniHodnotaMs: null,
          ted: t,
        ),
        SyaiStavPripojeni.vypnuto,
      );
      expect(
        vyhodnotStavSyai(
          zapnuto: true,
          zapnutoOdMs: ms(const Duration(minutes: 3)),
          posledniHodnotaMs: null,
          ted: t,
        ),
        SyaiStavPripojeni.cekamNaPrvniHodnotu,
      );
      expect(
        vyhodnotStavSyai(
          zapnuto: true,
          zapnutoOdMs: ms(const Duration(minutes: 16)),
          posledniHodnotaMs: null,
          ted: t,
        ),
        SyaiStavPripojeni.nicNeprislo,
      );
      expect(
        vyhodnotStavSyai(
          zapnuto: true,
          zapnutoOdMs: ms(const Duration(hours: 5)),
          posledniHodnotaMs: ms(const Duration(minutes: 5)),
          ted: t,
        ),
        SyaiStavPripojeni.pripojeno,
      );
      expect(
        vyhodnotStavSyai(
          zapnuto: true,
          zapnutoOdMs: ms(const Duration(hours: 5)),
          posledniHodnotaMs: ms(const Duration(minutes: 16)),
          ted: t,
        ),
        SyaiStavPripojeni.mlci,
      );
      // Znovu zapnuto po pauze: stará hodnota z dřívějška ⇒ „čekám".
      expect(
        vyhodnotStavSyai(
          zapnuto: true,
          zapnutoOdMs: ms(const Duration(minutes: 2)),
          posledniHodnotaMs: ms(const Duration(days: 3)),
          ted: t,
        ),
        SyaiStavPripojeni.cekamNaPrvniHodnotu,
      );
    });

    test('syai_texty_nedodava_2026_10_27', () {
      expect(textSyaiNedodava(SyaiStavPripojeni.pripojeno), isNull);
      expect(textSyaiNedodava(SyaiStavPripojeni.cekamNaPrvniHodnotu), isNull);
      expect(textSyaiNedodava(SyaiStavPripojeni.vypnuto), isNull);
      expect(
        textSyaiNedodava(SyaiStavPripojeni.nicNeprislo),
        contains('Connect Now with AAPS'),
      );
    });

    test('vyjmenovani_zdroju_do_vety_2026_10_27', () {
      expect(spojZdrojeDoVety(<String>['Libre', 'Dexcom']), 'Libre ani Dexcom');
      expect(
        spojZdrojeDoVety(<String>['Libre', 'Dexcom', 'Syai']),
        'Libre, Dexcom ani Syai',
      );
      expect(spojZdrojeDoVety(<String>[]), '');
      // Notifikace bez parametru = dnešní text beze změny.
      expect(
        textNotifikaceBezSenzoru(nedavnaData: false),
        contains('(Libre ani Dexcom)'),
      );
    });
  });

  group('zapnutí / vypnutí / úklid', () {
    late Directory dir;
    setUp(() async {
      final base = await Directory.systemTemp.createTemp('syai_nast_');
      dir = Directory('${base.path}/syai');
    });
    tearDown(() async {
      if (await dir.parent.exists()) await dir.parent.delete(recursive: true);
    });

    File soubor(String jmeno) => File('${dir.path}/$jmeno');

    test('syai_zapnuti_vytvori_branu_vypnuti_ji_smaze_2026_10_27', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      expect(SyaiNastaveni.jeZapnuto(prefs), isFalse, reason: 'výchozí vypnuto');

      await SyaiNastaveni.zapni(prefs: prefs, dir: dir, ted: t);
      expect(SyaiNastaveni.jeZapnuto(prefs), isTrue);
      expect(soubor(SyaiKlice.souborZapnuto).existsSync(), isTrue);
      expect(SyaiNastaveni.stav(prefs, t), SyaiStavPripojeni.cekamNaPrvniHodnotu);

      await soubor(SyaiKlice.souborFronta).writeAsString('{}\n');
      await SyaiNastaveni.vypni(prefs: prefs, dir: dir);
      expect(SyaiNastaveni.jeZapnuto(prefs), isFalse);
      expect(soubor(SyaiKlice.souborZapnuto).existsSync(), isFalse);
      expect(
        soubor(SyaiKlice.souborFronta).existsSync(),
        isTrue,
        reason: 'změřené hodnoty se potichu nemažou',
      );
    });

    test('syai_uklid_uctu_smaze_vse_2026_10_27', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        SyaiKlice.prefZapnuto: true,
        SyaiKlice.prefZapnutoOd: 1,
        SyaiKlice.prefOtiskPodpisu: 'ab',
        SyaiKlice.prefVarovaniStav: SyaiKlice.stavOvereniVarovani,
        SyaiKlice.prefVarovaniCas: 1,
        SyaiKlice.prefPosledniHodnotaTs: 1,
        SyaiKlice.prefKurzor: 1,
        'jiny_klic': 'zustane',
      });
      final prefs = await SharedPreferences.getInstance();
      await dir.create(recursive: true);
      for (final j in SyaiKlice.souboryKUklidu) {
        await soubor(j).writeAsString('x');
      }
      expect(await SyaiNastaveni.smazVse(prefs: prefs, dir: dir), 0);
      for (final k in SyaiKlice.prefKlice) {
        expect(prefs.containsKey(k), isFalse, reason: k);
      }
      for (final j in SyaiKlice.souboryKUklidu) {
        expect(soubor(j).existsSync(), isFalse, reason: j);
      }
      expect(prefs.getString('jiny_klic'), 'zustane');
      expect(SyaiKlice.souboryKUklidu.first, SyaiKlice.souborZapnuto,
          reason: 'nejdřív brána, ať přijímač mezitím nic nepřidá',);
    });
  });
}
