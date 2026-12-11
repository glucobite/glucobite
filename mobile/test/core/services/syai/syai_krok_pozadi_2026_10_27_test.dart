// 🔌 SYAI (vlna Syai, FÁZE 2, 27. 10. 2026): krok fronty Syai ve smyčce na
// pozadí — 🔴 alarmová cesta.
//
// „Dnes spadne → po opravě projde": před fázi 2 smyčka frontu Syai nečetla
// (`syai_krok_pozadi.dart` neexistoval) ⇒ hypo jen na Syai by nezazvonila,
// Syai-only bez tokenu by vůbec nečetl a LLU zrcadlo by u Syai viselo.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_krok_pozadi.dart';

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

  late Directory dir;
  final ted = DateTime.now();

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('syai_krok_');
  });
  tearDown(() async {
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<SharedPreferences> prefs({
    bool zapnuto = true,
    int? kurzor,
  }) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      SyaiKlice.prefZapnuto: zapnuto,
      if (kurzor != null) SyaiKlice.prefKurzor: kurzor,
    });
    return SharedPreferences.getInstance();
  }

  Future<void> fronta(List<({int minutZpet, num sgv, int prijato})> r) async {
    final b = StringBuffer();
    for (final x in r) {
      b.writeln(jsonEncode(<String, Object?>{
        'date': ted.subtract(Duration(minutes: x.minutZpet)).millisecondsSinceEpoch,
        'sgv': x.sgv,
        'odesilatel': null,
        'podpis_sha256': 'ab',
        'prijato': x.prijato,
      },),);
    }
    await File('${dir.path}/${SyaiKlice.souborFronta}')
        .writeAsString(b.toString(), mode: FileMode.append);
  }

  Map<String, dynamic> libre(double v, int minutZpet) => <String, dynamic>{
        'value': v,
        'timestamp':
            ted.subtract(Duration(minutes: minutZpet)).toUtc().toIso8601String(),
        'source': 'libre_api',
        'idempotency_key': 'libre_api_$minutZpet',
      };

  group('🔴 alarmy ze Syai', () {
    test('syai_vypnuty_krok_prazdny_smycka_jako_driv_2026_10_27', () async {
      await fronta([(minutZpet: 2, sgv: 54, prijato: 1)]);
      final k = await nactiKrokSyai(
        prefs: await prefs(zapnuto: false),
        ted: ted,
        dir: dir,
      );
      expect(k.zapnuto, isFalse);
      expect(k.proAlarm, isEmpty);
      expect(k.kOdeslani, isEmpty);
    });

    test('syai_hypo_z_fronty_zazvoni_2026_10_27', () async {
      // 54 mg/dL ≈ 3,0 mmol/L, Syai jediný zdroj (Syai-only uživatel).
      await fronta([
        (minutZpet: 12, sgv: 70, prijato: 1),
        (minutZpet: 7, sgv: 61, prijato: 2),
        (minutZpet: 2, sgv: 54, prijato: 3),
      ]);
      final k = await nactiKrokSyai(prefs: await prefs(), ted: ted, dir: dir);
      final sel = BackgroundCgmService.selectAlarmSeries(
        k.proAlarm,
        preference: CgmSourcePreference.defaults,
        now: ted,
      );
      expect(sel.sourceId, 'syai');
      expect(sel.series.first.value, closeTo(3.0, 0.01));
      expect(sel.series, hasLength(3), reason: 'řada pro trend');
    });

    test('syai_hypo_vedle_libre_zazvoni_2026_10_27', () async {
      await fronta([(minutZpet: 2, sgv: 58, prijato: 1)]);
      final k = await nactiKrokSyai(prefs: await prefs(), ted: ted, dir: dir);
      final sel = BackgroundCgmService.selectAlarmSeries(
        <Map<String, dynamic>>[libre(6.0, 1), ...k.proAlarm],
        preference: CgmSourcePreference.defaults,
        now: ted,
      );
      expect(sel.evaluatesAll, isTrue);
      expect(sel.freshSeriesBySource['syai']!.first.value,
          closeTo(58 / 18.0, 1e-9),); // 18,0: majitel 27. 10.
    });

    test('poskozena_fronta_syai_libre_dal_zvoni_2026_10_27', () async {
      await File('${dir.path}/${SyaiKlice.souborFronta}')
          .writeAsBytes(<int>[0xff, 0x00, ...utf8.encode('{nesmysl\n')]);
      final k = await nactiKrokSyai(prefs: await prefs(), ted: ted, dir: dir);
      expect(k.zapnuto, isTrue);
      expect(k.proAlarm, isEmpty);
      final sel = BackgroundCgmService.selectAlarmSeries(
        <Map<String, dynamic>>[libre(3.1, 1), ...k.proAlarm],
        preference: CgmSourcePreference.defaults,
        now: ted,
      );
      expect(sel.sourceId, 'libre_linkup');
      expect(sel.series.first.value, 3.1);
    });

    test('fronta_syai_casovy_limit_2026_10_27', () async {
      // Deterministicky: čtení, které nikdy neskončí (zaseknutý disk) —
      // ⛔ závod s nulovým časovačem, ⛔ skutečný soubor.
      final nikdy = Completer<SyaiDavka>();
      final k = await nactiKrokSyai(
        prefs: await prefs(),
        ted: ted,
        dir: dir,
        limit: const Duration(milliseconds: 50),
        cteni: ({required Directory dir, required DateTime ted, int? kurzor}) =>
            nikdy.future,
      );
      // Limit vypršel ⇒ prázdný krok s kódem, ⛔ výjimka (Libre jede dál).
      expect(k.zapnuto, isTrue);
      expect(k.chyba, 'syai_timeout');
      expect(k.proAlarm, isEmpty);
    });

    test('syai_trend_jako_dexcom_2026_10_27', () async {
      // ⛔ Trend se NEMĚNÍ: řada Syai jde do STEJNÉHO výběru jako Dexcom
      // (5min kadence) — stejné body ⇒ stejná řada (a tedy stejný trend).
      await fronta([
        for (var i = 0; i < 4; i++)
          (minutZpet: 20 - i * 5, sgv: 180 - i * 18, prijato: i + 1),
      ]);
      final k = await nactiKrokSyai(prefs: await prefs(), ted: ted, dir: dir);
      final jakoDexcom = <Map<String, dynamic>>[
        for (final m in k.proAlarm)
          <String, dynamic>{...m, 'source': 'dexcom_share'},
      ];
      final s = BackgroundCgmService.selectAlarmSeries(
        k.proAlarm,
        preference: CgmSourcePreference.defaults,
        now: ted,
      );
      final d = BackgroundCgmService.selectAlarmSeries(
        jakoDexcom,
        preference: CgmSourcePreference.defaults,
        now: ted,
      );
      expect(s.series.map((r) => r.value), d.series.map((r) => r.value));
      expect(
        s.series.map((r) => r.timestamp),
        d.series.map((r) => r.timestamp),
      );
    });
  });

  group('push a kurzor', () {
    test('syai_k_odeslani_jen_za_kurzorem_2026_10_27', () async {
      await fronta([
        (minutZpet: 15, sgv: 100, prijato: 10),
        (minutZpet: 10, sgv: 110, prijato: 11),
        (minutZpet: 5, sgv: 120, prijato: 12),
      ]);
      final k = await nactiKrokSyai(
        prefs: await prefs(kurzor: 11),
        ted: ted,
        dir: dir,
      );
      expect(k.proAlarm, hasLength(3), reason: 'alarm vidí celou řadu');
      expect(k.kOdeslani, hasLength(1));
      expect(k.kOdeslani.single['source'], 'syai_app');
      expect(
        k.kOdeslani.single['idempotency_key'],
        startsWith(SyaiKlice.predponaIdempotence),
      );
      expect(k.novyKurzor, 12);
      expect(k.nove, hasLength(1));
    });

    test('syai_cerstve_jen_do_15_min_2026_10_27', () async {
      await fronta([
        (minutZpet: 40, sgv: 100, prijato: 1),
        (minutZpet: 3, sgv: 110, prijato: 2),
      ]);
      final k = await nactiKrokSyai(prefs: await prefs(), ted: ted, dir: dir);
      expect(k.cerstve(ted), hasLength(1));
      expect(
        k.nejnovejsiMereniMs,
        ted.subtract(const Duration(minutes: 3)).millisecondsSinceEpoch,
      );
    });
  });

  group('hlídač fronty v 60s tiku', () {
    test('syai_hlidac_spusti_cyklus_jen_pri_zmene_2026_10_27', () async {
      // ZK-2 (27. 10.): „viděno" potvrzuje až `tik` po proběhlém cyklu.
      SyaiHlidacFronty.resetProTest();
      final p = await prefs();
      var cykly = 0;
      Future<bool> cyklus() async {
        cykly++;
        return true;
      }

      await fronta([(minutZpet: 2, sgv: 100, prijato: 1)]);
      expect(await SyaiHlidacFronty.maNovaData(prefs: p, dir: dir), isTrue);
      expect(
        await SyaiHlidacFronty.tik(prefs: p, dir: dir, cyklus: cyklus),
        isTrue,
      );
      expect(await SyaiHlidacFronty.maNovaData(prefs: p, dir: dir), isFalse);
      expect(
        await SyaiHlidacFronty.tik(prefs: p, dir: dir, cyklus: cyklus),
        isFalse,
      );
      expect(cykly, 1, reason: 'beze změny fronty ⛔ cyklus navíc');
      await fronta([(minutZpet: 1, sgv: 101, prijato: 2)]);
      expect(await SyaiHlidacFronty.maNovaData(prefs: p, dir: dir), isTrue);
      SyaiHlidacFronty.resetProTest();
      final vyp = await prefs(zapnuto: false);
      expect(await SyaiHlidacFronty.maNovaData(prefs: vyp, dir: dir), isFalse);
      expect(
        await SyaiHlidacFronty.tik(prefs: vyp, dir: dir, cyklus: cyklus),
        isFalse,
      );
      expect(cykly, 1, reason: 'Syai vypnuté ⇒ ⛔ cyklus kvůli Syai');
    });
  });

  group('zapojení v BackgroundCgmService (zdroják)', () {
    test('uklid_llu_pri_zivem_syai_2026_10_27', () {
      // Dřív `isDexcomSource` ⇒ Syai uživateli se starým LLU zrcadlem
      // navždy viselo `llu_no_data`.
      expect(BackgroundCgmService.isDolozenyJinyZdrojNezLibre('syai_app'),
          isTrue,);
      expect(BackgroundCgmService.isDolozenyJinyZdrojNezLibre('dexcom_share'),
          isTrue,);
      expect(BackgroundCgmService.isDolozenyJinyZdrojNezLibre('libre_api'),
          isFalse,);
      expect(BackgroundCgmService.isDolozenyJinyZdrojNezLibre('server'),
          isFalse,);
      expect(BackgroundCgmService.isDolozenyJinyZdrojNezLibre(null), isFalse);
      final t = _telo('_bgSyncCGM');
      expect(t, contains('isDolozenyJinyZdrojNezLibre(servedSource)'));
      expect(t, isNot(contains('isDexcomSource(servedSource)')));
    });

    test('syai_zapojeni_v_bg_sync_2026_10_27', () {
      final t = _telo('_bgSyncCGM');
      // Krok fronty ve vlastním try/catch (funkce nikdy nehází).
      expect(t, contains('nactiKrokSyai(prefs: prefs, ted: DateTime.now())'));
      // R1: Syai-only bez tokenu čte dál.
      expect(t, contains('final bool maLokalniZdroj = hasLlu || syai.zapnuto;'));
      expect(t, contains('if (!smi || !maLokalniZdroj) return;'));
      // Stejný výběr alarmu jako Libre / Dexcom.
      expect(t, contains('[...readings, ...alarmExtra, ...syai.proAlarm]'));
      // Stav Syai až PO kontrole účtu (A3).
      final a3 = t.indexOf("'bez alarmu a bez zapisu'");
      final stav = t.indexOf('_bgZapisStavSyai(');
      expect(a3, greaterThan(0));
      expect(stav, greaterThan(a3));
      // Push Syai jen s tokenem, adresou a beze změny účtu.
      expect(
        t,
        contains('_bgPushSyai(prefs, syai, url: pushUrl, token: '
            'backendToken)'),
      );
      final push = _telo('_bgPushSyai');
      final ok = push.indexOf('resp.statusCode == 200');
      final kurzor = push.indexOf('SyaiFronta.posunKurzor');
      expect(ok, greaterThan(0));
      expect(kurzor, greaterThan(ok), reason: 'kurzor AŽ po potvrzení');
    });

    test('syai_varovani_existujicim_kanalem_2026_10_27', () {
      final t = _telo('_bgZapisStavSyai');
      expect(t, contains('_showDataSourceInfoNotification('));
      expect(t, contains('id: syaiVarovaniNoticeId'));
      expect(t, isNot(contains('AndroidNotificationChannel(')));
      expect(BackgroundCgmService.syaiVarovaniNoticeId, 47);
    });

    test('syai_60s_tik_spusti_cyklus_2026_10_27', () {
      final t = _telo('_checkAlarms');
      // ZK-2: tik potvrzuje změnu až po proběhlém cyklu (s podnětem Syai).
      expect(t, contains('SyaiHlidacFronty.tik('));
      expect(t, contains('cyklus: _bgSyncCGMZPodnetuSyai'));
    });
  });
}
