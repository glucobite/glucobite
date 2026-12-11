// JEDEN AKTIVNÍ ZDROJ (2026-08-30) — regrese k hlášení z provozu.
//
// Majitel vypnul Libre a nechal jen Dexcom; zároveň přibyla obrazovka priorit
// zdrojů, která píše do TÉŽE mapy `user_profiles.data_source_preferences`.
// Podezření znělo: „nepřepsalo nám to `cgm` a nezastavilo to sběr a alarmy?"
//
// Tenhle soubor zabetonovává odpověď: **preference nesmí ZASTAVIT nic.**
// Ať je v ní cokoli — prázdno, nesmysl, nebo zdroj, který už neexistuje —
// hodnota se pořád vybere a alarm pořád dostane řadu k vyhodnocení.
//
// 🔁 K2-1 / K3-1 (25. 9. 2026): do 25. 9. tu stálo „alarmová cesta se jí ani
// nedotkne". Majitel rozhodl *„pokud mám data ze dvou CGM → beru ten
// s prioritou na všechno včetně alarmů"*, takže alarm dnes prioritu ČTE
// (`CgmSourceSelector.selectForAlarm`). Platí dál: preference smí jen vybrat
// zdroj, nikdy alarm nezastavit (prioritní mlčí > 15 min ⇒ druhý zdroj).
//
// Čistě funkční (bez Driftu / libsqlite3), takže běží všude.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';

final DateTime t = DateTime(2026, 8, 30, 3, 0);

CgmRowLike dex(double v, {int minutesAgo = 0}) => CgmRowLike(
      source: 'dexcom_share',
      value: v,
      timestamp: t.subtract(Duration(minutes: minutesAgo)),
    );

CgmRowLike lib(double v, {int minutesAgo = 0}) => CgmRowLike(
      source: 'libre_api',
      value: v,
      timestamp: t.subtract(Duration(minutes: minutesAgo)),
    );

void main() {
  group('rozbitá / vymazaná `data_source_preferences["cgm"]`', () {
    test('chybějící klíč → výchozí chování, hodnota se VYBERE', () {
      final pref = CgmSourcePreference.fromJson(null);
      expect(pref, CgmSourcePreference.defaults);

      final sel = CgmSourceSelector.select(
        [dex(3.1, minutesAgo: 2)],
        preference: pref,
        now: t,
      );
      expect(sel.value, 3.1, reason: 'prázdná preference nesmí sebrat hodnotu');
    });

    test('přepsaná cizím obsahem (wearable klíče) → výchozí chování', () {
      // Přesně to, čeho se majitel bál: do mapy zapsala jiná obrazovka.
      final pref = CgmSourcePreference.fromJson(
        <String, dynamic>{'steps': 'garmin', 'sleep': 'oura'},
      );
      expect(pref, CgmSourcePreference.defaults);

      final sel = CgmSourceSelector.select(
        [dex(2.9, minutesAgo: 1)],
        preference: pref,
        now: t,
      );
      expect(sel.value, 2.9);
    });

    test('preferovaný zdroj UŽ NEEXISTUJE (Libre sundané) → nespadne, vybere '
        'Dexcom', () {
      const preferLibre = CgmSourcePreference(
        mode: CgmPriorityMode.prefer,
        preferredId: 'libre_linkup',
      );
      final sel = CgmSourceSelector.select(
        [dex(3.4, minutesAgo: 3)],
        preference: preferLibre,
        now: t,
      );
      expect(sel.value, 3.4, reason: 'nikdy nezůstat bez hodnoty');
      expect(sel.fellBack, isTrue);
      expect(sel.fellBackFrom, 'libre_linkup');
    });
  });

  group('jeden zdroj se chová stejně jako dva', () {
    test('jediný Dexcom → vybere se, žádný rozpor, žádný fallback', () {
      final one = CgmSourceSelector.select([dex(5.5)], now: t);
      expect(one.value, 5.5);
      expect(one.perSource, hasLength(1));
      expect(one.discrepancy, isNull);
      expect(one.fellBack, isFalse);
    });

    test('přidání druhého zdroje NEZMĚNÍ, co se stane s hodnotou z prvního',
        () {
      const preferDexcom = CgmSourcePreference(
        mode: CgmPriorityMode.prefer,
        preferredId: 'dexcom_share',
      );
      final one =
          CgmSourceSelector.select([dex(4.2)], preference: preferDexcom, now: t);
      final two = CgmSourceSelector.select(
        [dex(4.2), lib(4.4)],
        preference: preferDexcom,
        now: t,
      );
      expect(one.value, two.value);
    });

    test('Dexcom jako JEDINÝ zdroj je pořád v registru (alarm ho pozná)', () {
      // Kdyby `forSourceValue` Dexcom nepoznal, spadl by v background smyčce
      // do větve `_legacy` a alarmová brána by se pletla s jiným zdrojem.
      final d = CgmSourceRegistry.forSourceValue('dexcom_share');
      expect(d, isNotNull);
      expect(d!.id, 'dexcom_share');
    });
  });

  // 🔁 K2-1 (25. 9. 2026) — skupina PŘEPSÁNA s citací majitele:
  // *„beru ten s prioritou na všechno včetně alarmů"*. Dřív tu byl test
  // „background smyčka NEIMPORTUJE cgm_source_priority.dart"; po K2-1 import
  // mít MUSÍ. Smysl testu (preference nesmí alarm ZASTAVIT) zůstává níž.
  // Chování alarmu podle priority: `alarm_prioritni_senzor_2026_09_25_test.dart`.
  group('alarmová cesta: priorita VYBÍRÁ zdroj, nikdy alarm nezastaví (K2-1)',
      () {
    test('background smyčka vybírá alarmovou řadu přes selectForAlarm', () {
      // Strukturální pojistka: alarm musí jít přes TENTÝŽ výběr jako
      // obrazovka (K2-1), ne přes vlastní logiku nebo přímé `select`.
      const src = 'package:mobile/core/services/cgm_source_priority.dart';
      final f = File('lib/core/services/background_cgm_service.dart');
      expect(f.existsSync(), isTrue, reason: 'test se pouští z mobile/');
      final code = f.readAsStringSync();
      expect(code.contains(src), isTrue,
          reason: 'K2-1: alarm čte prioritu přes cgm_source_priority.dart',);
      expect(code.contains('CgmSourceSelector.selectForAlarm('), isTrue,
          reason: 'adaptér selectAlarmSeries musí volat selectForAlarm',);
      expect(code.contains('selectAlarmSeries('), isTrue,
          reason: '_bgSyncCGM vybírá alarmovou řadu přes selectAlarmSeries',);
    });

    test('preferovaný zdroj NEEXISTUJE → alarm pořád dostane řadu Dexcomu',
        () {
      // Noc: Libre sundané, preference na něm zůstala, Dexcom měří 3,1.
      // ⛔ Preference nesmí alarm umlčet — musí ustoupit na Dexcom (K3-1).
      const preferLibre = CgmSourcePreference(
        mode: CgmPriorityMode.prefer,
        preferredId: 'libre_linkup',
      );
      final sel = CgmSourceSelector.selectForAlarm(
        [dex(3.1, minutesAgo: 2), dex(3.4, minutesAgo: 7)],
        preference: preferLibre,
        now: t,
      );
      expect(sel.sourceId, 'dexcom_share');
      expect(sel.newest?.value, 3.1,
          reason: 'alarm MUSÍ mít co vyhodnotit i s „mrtvou" preferencí',);
      expect(sel.fellBack, isTrue);
    });

    test('rozbitá preference → alarm pořád dostane řadu', () {
      final pref = CgmSourcePreference.fromJson(
        <String, dynamic>{'steps': 'garmin', 'sleep': 'oura'},
      );
      final sel = CgmSourceSelector.selectForAlarm(
        [dex(2.9, minutesAgo: 1)],
        preference: pref,
        now: t,
      );
      expect(sel.newest?.value, 2.9);
    });
  });
}
