// ════════════════════════════════════════════════════════════════════════
// BRÁNA ALARMU JE PER CGM ZDROJ (2026-08-25) — 🔁 hlavička přepsána 25. 9. 2026
//
// 🔁 K2-1 / K3-1 (rozhodnutí majitele): *„pokud mám data ze dvou CGM → beru
// ten s prioritou na všechno včetně alarmů"*. Do 25. 9. 2026 tu stálo
// „⛔ HYPOGLYKEMICKÝ ALARM MUSÍ VIDĚT KAŽDÝ CGM ZDROJ … bez ohledu na
// preferovaný" — to pravidlo je ZRUŠENÉ. KTERÝ zdroj se k bráně dostane,
// teď rozhoduje `CgmSourceSelector.selectForAlarm` (testy v
// `cgm_source_priority_test.dart` a `alarm_prioritni_senzor_2026_09_25_test.dart`).
// ⚠️ Vědomý důsledek (DK2): prioritní Dexcom 5,5 + Libre 3,2 ⇒ alarm nepřijde.
//
// CO SE TU TESTUJE (beze změny): `BackgroundCgmService.acceptAlarmReading` —
// brána, přes kterou musí projít KAŽDÉ čtení, než se vůbec vyhodnotí prahy.
// Do 8/2026 byla SPOLEČNÁ pro všechny zdroje; protože Libre chodí ~1×/min
// a Dexcom ~1×/5 min, mělo Dexcom měření skoro vždy STARŠÍ razítko než
// poslední Libre bod a brána ho zahodila.
// ⭐ Per-zdroj brána je po K2-1 POŘÁD nutná: výběr se mezi zdroji PŘEPÍNÁ
// (výpadek prioritního ⇒ druhý, návrat ⇒ zpět, K3-1). Se sdíleným klíčem by
// se prioritní po návratu nedostal k prahům, protože druhý mezitím zapsal
// novější razítko — test „K3-1 návrat prioritního" níž.
//
// Test „regrese: se SPOLEČNOU bránou by hypo propadla" tu je schválně — je to
// důkaz, že jde o skutečnou opravu, ne o kosmetiku.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:shared_preferences/shared_preferences.dart';

const libre = 'libre_linkup';
const dexcom = 'dexcom_share';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late SharedPreferences prefs;
  final now = DateTime.utc(2026, 8, 25, 3); // noc — nejhorší čas na zmeškání

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    prefs = await SharedPreferences.getInstance();
  });

  Future<bool> accept(String? source, Duration ago) =>
      BackgroundCgmService.acceptAlarmReading(
        prefs,
        sourceId: source,
        readingTimestamp: now.subtract(ago),
        now: now,
      );

  group('⛔ brána alarmu je PER ZDROJ', () {
    test(
        'brána nezná prioritu: čtení druhého zdroje PROJDE — i když má starší '
        'razítko než poslední čtení toho prvního (K2-1: KTERÝ zdroj sem '
        'dojde, rozhoduje selectForAlarm, ne brána)', () async {
      // Realistický průběh: Libre poslal bod „teď", Dexcom o 3 minuty starší.
      expect(await accept(libre, Duration.zero), isTrue);
      // ⛔ TOHLE je ta věta z celého zadání. Dřív tady bylo `false`
      //    a hypoglykémie z Dexcomu se NIKDY nevyhodnotila.
      expect(
        await accept(dexcom, const Duration(minutes: 3)),
        isTrue,
        reason: 'Dexcom čtení MUSÍ projít k vyhodnocení prahů, i když je '
            'starší než poslední Libre bod — jinak zmeškáme hypoglykémii, '
            'kterou vidí jen Dexcom.',
      );
    });

    test('regrese: se SPOLEČNOU bránou (stav do 8/2026) by hypo propadla',
        () async {
      // Simulace STARÉHO chování: oba zdroje na jednom klíči (sourceId=null).
      expect(await accept(null, Duration.zero), isTrue); // Libre
      expect(
        await accept(null, const Duration(minutes: 3)), // Dexcom, starší
        isFalse,
        reason: 'Dokládá, PROČ musí být brána per zdroj — se sdíleným klíčem '
            'se pomalejší senzor k vyhodnocení prahů nikdy nedostane.',
      );
    });

    test('rychlejší zdroj může chodit libovolně často a druhý neumlčí',
        () async {
      for (var i = 10; i >= 0; i--) {
        expect(await accept(libre, Duration(minutes: i)), isTrue,
            reason: 'Libre bod před $i min',);
      }
      expect(await accept(dexcom, const Duration(minutes: 5)), isTrue);
    });

    test('při VÝPADKU preferovaného zdroje převezme prahy ten druhý', () async {
      expect(await accept(dexcom, const Duration(minutes: 20)), isTrue);
      // Dexcom zmlkl; Libre jede dál a jeho čtení musí procházet.
      expect(await accept(libre, const Duration(minutes: 2)), isTrue);
      expect(await accept(libre, const Duration(minutes: 1)), isTrue);
    });
  });

  group('🔁 K3-1: přepínání prioritní ↔ druhý senzor v noci', () {
    test(
        'návrat prioritního Dexcomu: jeho bod projde, i když Libre během '
        'výpadku zapsal novější razítko', () async {
      // 2:40–3:00 Dexcom mlčí ⇒ alarmy jedou podle Libre (K3-1).
      expect(await accept(libre, const Duration(minutes: 1)), isTrue);
      expect(await accept(libre, Duration.zero), isTrue);
      // 3:00 Dexcom zase měří; jeho bod je o 2 min starší než poslední Libre.
      expect(
        await accept(dexcom, const Duration(minutes: 2)),
        isTrue,
        reason: 'K3-1 „automatický návrat, jakmile prioritní měří" — se '
            'sdílenou bránou by prioritní Dexcom po výpadku k prahům '
            'nedošel, dokud by jeho razítko nepředběhlo Libre.',
      );
    });
  });

  group('původní účel brány zůstal zachován', () {
    test('TOTÉŽ měření podruhé neprojde (žádné dvojité cinknutí)', () async {
      expect(await accept(dexcom, const Duration(minutes: 2)), isTrue);
      expect(await accept(dexcom, const Duration(minutes: 2)), isFalse);
    });

    test('starší bod TÉHOŽ zdroje neprojde (opožděný backfill)', () async {
      expect(await accept(libre, const Duration(minutes: 1)), isTrue);
      expect(await accept(libre, const Duration(minutes: 9)), isFalse);
    });

    test('razítko z budoucnosti neprojde', () async {
      expect(await accept(libre, const Duration(minutes: -5)), isFalse);
    });
  });

  group('signal-loss zůstává SPOLEČNÝ a monotónní', () {
    test('starší bod pomalejšího zdroje neposune čas dozadu', () async {
      await accept(libre, Duration.zero);
      final afterLibre = prefs.getInt('bgcgm_last_reading_ts');
      await accept(dexcom, const Duration(minutes: 4));
      expect(
        prefs.getInt('bgcgm_last_reading_ts'),
        afterLibre,
        reason: '„Ztráta signálu" znamená „nechodí NIC ze žádného zdroje". '
            'Starší bod druhého senzoru by jinak falešně hlásil výpadek.',
      );
    });

    test('novější bod čas posune', () async {
      await accept(dexcom, const Duration(minutes: 4));
      final afterDexcom = prefs.getInt('bgcgm_last_reading_ts')!;
      await accept(libre, Duration.zero);
      expect(prefs.getInt('bgcgm_last_reading_ts')!, greaterThan(afterDexcom));
    });
  });

  group('klíče', () {
    test('každý zdroj má vlastní klíč brány', () async {
      await accept(libre, Duration.zero);
      await accept(dexcom, const Duration(minutes: 3));
      expect(prefs.getInt('${PrefKeys.cgmAlarmGateTsPrefix}$libre'),
          isNotNull,);
      expect(prefs.getInt('${PrefKeys.cgmAlarmGateTsPrefix}$dexcom'),
          isNotNull,);
      expect(
        prefs.getInt('${PrefKeys.cgmAlarmGateTsPrefix}$libre'),
        isNot(prefs.getInt('${PrefKeys.cgmAlarmGateTsPrefix}$dexcom')),
      );
    });

    test('neznámý zdroj (mock/legacy) má vlastní bránu, ne cizí', () async {
      await accept(libre, Duration.zero);
      expect(await accept(null, const Duration(minutes: 7)), isTrue);
    });
  });
}
