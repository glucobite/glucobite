// 🔌 ZK-2 (Zkušebna Z, 27. 10. 2026): alarm ze Syai má přijít do ~60 s od
// broadcastu — naměřeno 2:46–6:00 min. 🔴 Alarmová cesta.
//
// „Dnes spadne → po opravě projde": dřív hlídač fronty (`maNovaData`) zapsal
// změnu jako „viděnou" HNED a cyklus z 60s tiku se přeskočil, protože
// single-flight lease (120 s) pořád držel předchozí — už DOBĚHLÝ — běh. Další
// tiky změnu ignorovaly a hodnotu vzal až 5min časovač. Po opravě: změna se
// potvrdí jen po proběhlém cyklu a podnět Syai smí převzít lease od DOBĚHLÉHO
// běhu (⛔ od běžícího — single-flight zůstává).
//
// Simulace s falešnými hodinami: lease, časovač 5 min, tik 60 s a broadcast
// jsou deterministické; cyklus rozhoduje o lease TOUTÉŽ čistou funkcí jako
// produkce (`BackgroundCgmService.smiVzitLease`).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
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

/// Stav lease v „prefs" simulace.
class _Lease {
  int until = 0;
  String? vlastnik;
  String? hotovo;
  int poradi = 0;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory dir;
  setUp(() async {
    dir = await Directory.systemTemp.createTemp('syai_60s_');
    SyaiHlidacFronty.resetProTest();
    SharedPreferences.setMockInitialValues(<String, Object>{
      SyaiKlice.prefZapnuto: true,
    });
  });
  tearDown(() async {
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<void> broadcast(int prijato) async {
    await File('${dir.path}/${SyaiKlice.souborFronta}').writeAsString(
      '${jsonEncode(<String, Object?>{
            'date': DateTime.now().millisecondsSinceEpoch,
            'sgv': 54,
            'prijato': prijato,
          })}\n',
      mode: FileMode.append,
    );
  }

  /// Jeden cyklus `_bgSyncCGM` v simulaci: rozhodnutí o lease = produkční
  /// [BackgroundCgmService.smiVzitLease]; [dobehne] = `false` ⇒ běh drží
  /// lease a ještě neskončil (pomalá síť).
  bool cyklus(
    _Lease l,
    int nowMs, {
    required bool podnetSyai,
    required List<int> zpracovano,
    bool dobehne = true,
  }) {
    if (!BackgroundCgmService.smiVzitLease(
      nowMs: nowMs,
      leaseUntilMs: l.until,
      vlastnik: l.vlastnik,
      hotovo: l.hotovo,
      podnetSyai: podnetSyai,
    )) {
      return false; // „single-flight … přeskakuji"
    }
    l
      ..until = nowMs + 120 * 1000
      ..vlastnik = 'beh_${l.poradi++}';
    zpracovano.add(nowMs);
    if (dobehne) l.hotovo = l.vlastnik;
    return true;
  }

  test('syai_alarm_do_60s_od_broadcastu_2026_10_27', () async {
    final prefs = await SharedPreferences.getInstance();
    final l = _Lease();
    final zpracovano = <int>[];
    const broadcastMs = 10 * 1000;

    // T0 = 0: 5min časovač — cyklus doběhne, lease platí do 120 s.
    await broadcast(0);
    expect(
      await SyaiHlidacFronty.tik(
        prefs: prefs,
        dir: dir,
        cyklus: () async =>
            cyklus(l, 0, podnetSyai: false, zpracovano: zpracovano),
      ),
      isTrue,
    );
    zpracovano.clear();

    // T = 10 s: broadcast nové (nízké) hodnoty.
    await broadcast(1);

    int? alarmMs;
    for (var t = 60 * 1000; t <= 300 * 1000; t += 60 * 1000) {
      final probehl = await SyaiHlidacFronty.tik(
        prefs: prefs,
        dir: dir,
        cyklus: () async =>
            cyklus(l, t, podnetSyai: true, zpracovano: zpracovano),
      );
      if (probehl) {
        alarmMs = t;
        break;
      }
    }
    expect(alarmMs, isNotNull, reason: 'hodnota se ve 5 min vůbec nezpracovala');
    expect(
      alarmMs! - broadcastMs,
      lessThanOrEqualTo(60 * 1000),
      reason: 'ZK-2: alarm do ~60 s od broadcastu (dřív až 5min časovač)',
    );
  });

  test('syai_prerusen_beh_nepotvrdi_zmenu_prista_minuta_ji_vezme_2026_10_27',
      () async {
    final prefs = await SharedPreferences.getInstance();
    final l = _Lease();
    final zpracovano = <int>[];

    // Běh z časovače v T0 DRŽÍ lease a ještě neskončil (pomalá síť).
    cyklus(l, 0, podnetSyai: false, zpracovano: zpracovano, dobehne: false);
    await broadcast(1);

    // T = 60 s: běh pořád běží ⇒ ⛔ souběh (single-flight), změna NEPOTVRZENA.
    expect(
      await SyaiHlidacFronty.tik(
        prefs: prefs,
        dir: dir,
        cyklus: () async =>
            cyklus(l, 60000, podnetSyai: true, zpracovano: zpracovano),
      ),
      isFalse,
    );
    expect(zpracovano, <int>[0]);
    // Mezitím běh doběhl.
    l.hotovo = l.vlastnik;

    // T = 120 s: další tik změnu vezme (⛔ čekat na 5min časovač).
    expect(
      await SyaiHlidacFronty.tik(
        prefs: prefs,
        dir: dir,
        cyklus: () async =>
            cyklus(l, 120000, podnetSyai: true, zpracovano: zpracovano),
      ),
      isTrue,
    );
    expect(zpracovano, <int>[0, 120000]);
  });

  test('syai_vyjimka_v_cyklu_zmenu_nepotvrdi_2026_10_27', () async {
    final prefs = await SharedPreferences.getInstance();
    await broadcast(1);
    expect(
      await SyaiHlidacFronty.tik(
        prefs: prefs,
        dir: dir,
        cyklus: () async => throw StateError('pad'),
      ),
      isFalse,
    );
    expect(await SyaiHlidacFronty.maNovaData(prefs: prefs, dir: dir), isTrue);
  });

  group('single-flight zůstává (smiVzitLease)', () {
    bool smi({
      int now = 50,
      int until = 100,
      String? vlastnik = 'a',
      String? hotovo,
      bool syai = false,
    }) =>
        BackgroundCgmService.smiVzitLease(
          nowMs: now,
          leaseUntilMs: until,
          vlastnik: vlastnik,
          hotovo: hotovo,
          podnetSyai: syai,
        );

    test('syai_lease_jen_od_dobehleho_behu_2026_10_27', () {
      // Vypršelý lease ⇒ kdokoli (jako dřív).
      expect(smi(now: 100), isTrue);
      // Platný lease, běžné cesty ⇒ přeskočit (jako dřív, i když doběhl).
      expect(smi(hotovo: 'a'), isFalse);
      // Podnět Syai: jen od DOBĚHLÉHO běhu.
      expect(smi(syai: true, hotovo: 'a'), isTrue);
      expect(smi(syai: true), isFalse, reason: 'běh ještě běží ⇒ ⛔ souběh');
      expect(smi(syai: true, hotovo: 'b'), isFalse, reason: 'cizí značka');
      expect(smi(syai: true, vlastnik: null, hotovo: null), isFalse);
      expect(smi(syai: true, vlastnik: '', hotovo: ''), isFalse);
    });

    test('syai_zapojeni_lease_v_bg_sync_2026_10_27', () {
      final t = _telo('_bgSyncCGM');
      expect(t, contains('final podnetSyai = _podnetSyaiCeka;'));
      expect(t, contains('if (!smiVzitLease('));
      // Značka „doběhl" až v `finally` (i po předčasném return / výjimce)
      // a jen pro vlastní lease.
      final fin = t.indexOf('} finally {');
      final zapis = t.indexOf('setString(_prefLeaseHotovo, leaseOwner)');
      expect(fin, greaterThan(0));
      expect(zapis, greaterThan(fin));
      expect(t, contains("prefs.getString('bg_sync_lease_owner') == leaseOwner"));
      // Lease se dál nastavuje na 120 s (TTL beze změny).
      expect(t, contains('final myLeaseUntil = leaseNow + 120 * 1000;'));
    });
  });
}
