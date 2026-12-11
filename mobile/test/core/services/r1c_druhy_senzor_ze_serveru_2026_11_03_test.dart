// K6-1 (KONTROLA-RUN6-PRED-NASAZENIM, 3. 11. 2026; majitel *„1 ano"*):
// telefon bez Libre údajů, Dexcom přímo (R1-C) uspěje — druhý senzor, který
// chodí jen přes server (např. Libre po přenosu na nový telefon), MUSÍ dál
// vstoupit do výběru alarmu. Dřív (run6 před opravou) se server po úspěchu
// Dexcomu přímo vůbec nestáhl ⇒ low na Libre na pozadí nezazvonil.
//
// (a) čistá funkce `dotahnoutServerPoDexcomuPrimo` (dnes neexistuje ⇒ test
//     se nepřeloží = spadne),
// (b) výběr alarmu z [Dexcom přímo + Libre ze serveru].
// (c) bez údajů Dexcomu se větev nemění — hlídá stávající test aditivity
//     (`dexcom_pozadi_r1c_2026_11_03_test.dart`).

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';

const String libreApi = 'libre_api';
const String dexcomShare = 'dexcom_share';

const CgmSourcePreference preferDexcom = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'dexcom_share',
);
const CgmSourcePreference preferLibre = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'libre_linkup',
);

final DateTime now = DateTime.utc(2026, 11, 3, 3);

Map<String, dynamic> bod(String source, double value, int minutesAgo) {
  final ts = now.subtract(Duration(minutes: minutesAgo));
  return <String, dynamic>{
    'value': value,
    'timestamp': ts.toIso8601String(),
    'source': source,
    'idempotency_key': '${source}_${ts.millisecondsSinceEpoch ~/ 1000}',
  };
}

void main() {
  final dexcomPrimo = [
    bod(dexcomShare, 5.6, 10),
    bod(dexcomShare, 5.5, 5),
    bod(dexcomShare, 5.4, 0),
  ];

  group('K6-1 (a) dotáhnout server po Dexcomu přímo?', () {
    test('k6_1_priorita_dexcom_cerstvy_dexcom_server_netreba_2026_11_03', () {
      expect(
        BackgroundCgmService.dotahnoutServerPoDexcomuPrimo(
          preferDexcom,
          dexcomPrimo,
          now: now,
        ),
        isFalse,
      );
    });

    test('k6_1_priorita_libre_server_ano_2026_11_03', () {
      expect(
        BackgroundCgmService.dotahnoutServerPoDexcomuPrimo(
          preferLibre,
          dexcomPrimo,
          now: now,
        ),
        isTrue,
      );
    });

    test('k6_1_rezim_nejnovejsi_server_ano_2026_11_03', () {
      expect(
        BackgroundCgmService.dotahnoutServerPoDexcomuPrimo(
          CgmSourcePreference.defaults,
          dexcomPrimo,
          now: now,
        ),
        isTrue,
      );
    });

    test('k6_1_priorita_dexcom_ale_dexcom_stary_server_ano_2026_11_03', () {
      expect(
        BackgroundCgmService.dotahnoutServerPoDexcomuPrimo(
          preferDexcom,
          [bod(dexcomShare, 5.5, 40)],
          now: now,
        ),
        isTrue,
      );
    });
  });

  group('K6-1 (b) výběr alarmu: Dexcom přímo + Libre ze serveru', () {
    final libreZeServeru = [
      bod(libreApi, 3.4, 6),
      bod(libreApi, 3.2, 1),
    ];

    test('k6_1_nejnovejsi_oba_senzory_jsou_cile_alarmu_2026_11_03', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [...dexcomPrimo, ...libreZeServeru],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.alarmTargets.length, 2,
          reason: 'bez priority se čerstvé senzory hlídají každý zvlášť (O1 → c)',);
      expect(
        sel.alarmTargets.any((t) =>
            t.newest != null &&
            t.newest!.value < PrefKeys.defaultLowThreshold,),
        isTrue,
        reason: 'low na Libre ze serveru musí dojít k prahům',
      );
    });

    test('k6_1_priorita_libre_vybere_libre_ze_serveru_2026_11_03', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [...dexcomPrimo, ...libreZeServeru],
        preference: preferLibre,
        now: now,
      );
      expect(sel.sourceId, 'libre_linkup');
      expect(sel.newest!.value, 3.2);
    });

    test('k6_1_server_nedodal_alarm_jen_z_dexcomu_2026_11_03', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        dexcomPrimo,
        preference: preferLibre,
        now: now,
      );
      expect(sel.sourceId, 'dexcom_share',
          reason: 'fail-open: bez serveru hlídá Dexcom, nic neztichne',);
    });
  });
}
