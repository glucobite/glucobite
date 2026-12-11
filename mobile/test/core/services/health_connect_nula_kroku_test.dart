// Health Connect: ⭐ NULA KROKŮ JE NAMĚŘENÁ HODNOTA, ⛔ NE CHYBĚJÍCÍ ÚDAJ.
//
// PROČ TENHLE SOUBOR EXISTUJE (2026-09-18)
// ----------------------------------------
// Do opravy v 1.9.0+15 stálo v `parseData` prosté
// `steps: totalSteps > 0 ? totalSteps : null`. ⇒ Nula kroků ⛔ NIKDY
// NEOPUSTILA TELEFON. Den strávený v posteli (chřipka, hospitalizace) —
// klinicky ten nejzajímavější den celého období — se na server nedostal vůbec
// a v lékařské sestavě pak prostě chyběl. Ne jako „0", ale jako díra.
//
// Oprava přišla v 1.9.0+15 spolu se serverovou půlkou (`_ZERO_WITNESS`
// ve `wearable_source_priority.py`). ⚠️ Backend k ní dostal čtyři nové
// testovací soubory, mobil ⛔ ANI JEDEN — sada zůstala na 1164 testech jako
// u 1.8.0+14. Zelená tedy říkala jen „nerozbilo se nic starého"; o téhle
// větvi ⛔ neříkala nic. Tenhle soubor tu díru zavírá.
//
// ⭐ JÁDRO VĚCI: nula vzniká ze TŘÍ různých důvodů a splést je = poslat na
// server lež.
//   1. HC ten den data MĚL a nachodilo se 0  ⇒ `0`    (měření)
//   2. HC ten den nemá vůbec nic             ⇒ `null` („nevíme")
//   3. pro kroky je preferovaný Garmin CIQ   ⇒ `null` („neptali jsme se")
//
// ⛔ Bod 3 je ten nejdražší omyl: kdyby odešla `0`, COALESCE upsert na serveru
// by jí ⛔ PŘEMAZAL hodnotu, kterou tam Garmin poctivě uložil.
//
//     cd mobile && flutter test test/core/services/health_connect_nula_kroku_test.dart
import 'package:flutter_test/flutter_test.dart';
import 'package:health/health.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/data/models/health_data_source.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final den = DateTime(2026, 9, 17);

  var poradi = 0;

  /// Bod z Health Connectu. ⛔ Žádný plugin, žádné zařízení — jen datová
  /// struktura, kterou by nativní vrstva vrátila.
  HealthDataPoint bod({
    required HealthDataType typ,
    required HealthDataUnit jednotka,
    required num hodnota,
    required int odMinut,
    required int doMinut,
    String zdroj = 'com.google.android.apps.fitness',
  }) =>
      HealthDataPoint(
        uuid: 'p${poradi++}',
        value: NumericHealthValue(numericValue: hodnota),
        type: typ,
        unit: jednotka,
        dateFrom: den.add(Duration(minutes: odMinut)),
        dateTo: den.add(Duration(minutes: doMinut)),
        sourcePlatform: HealthPlatformType.googleHealthConnect,
        sourceDeviceId: 'pixel',
        sourceId: 'fit',
        sourceName: zdroj,
      );

  HealthDataPoint kroky(num kolik, {int od = 600, int doM = 660}) => bod(
        typ: HealthDataType.STEPS,
        jednotka: HealthDataUnit.COUNT,
        hodnota: kolik,
        odMinut: od,
        doMinut: doM,
      );

  HealthDataPoint tep(num bpm, {int minuta = 480}) => bod(
        typ: HealthDataType.HEART_RATE,
        jednotka: HealthDataUnit.BEATS_PER_MINUTE,
        hodnota: bpm,
        odMinut: minuta,
        doMinut: minuta,
      );

  HealthDataPoint kalorie(num kcal, {int od = 0, int doM = 1439}) => bod(
        typ: HealthDataType.TOTAL_CALORIES_BURNED,
        jednotka: HealthDataUnit.KILOCALORIE,
        hodnota: kcal,
        odMinut: od,
        doMinut: doM,
      );

  /// Zavolá skutečnou produkční `parseData` — ⛔ nic se tu nesimuluje znovu.
  Future<HealthConnectData> parse({
    List<HealthDataPoint> steps = const [],
    List<HealthDataPoint> hr = const [],
    List<HealthDataPoint> cal = const [],
    HealthDataSource? zdrojKroku,
  }) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      if (zdrojKroku != null) HealthDataSourceKeys.steps: zdrojKroku.key,
    });
    final prefs = await SharedPreferences.getInstance();
    return HealthConnectService().parseData(
      steps: steps,
      sleep: const [],
      hr: hr,
      spo2: const [],
      cal: cal,
      date: den,
      prefs: prefs,
    );
  }

  // ───────────────── 1) naměřená nula je VÝSLEDEK ─────────────────

  group('⭐ naměřená nula', () {
    test('HC ten den záznamy MĚL a kroků je 0 → ven jde 0, ⛔ ne null',
        () async {
      // Den v posteli: krokoměr běžel (záznam existuje), ale nachodilo se nic.
      final d = await parse(steps: [kroky(0)]);

      expect(d.steps, 0,
          reason: '⛔ null by znamenalo „nevíme" — a to je lež, '
              'my TO VÍME: nachodil nula.',);
      expect(d.steps, isNotNull);
    });

    test('⭐ svědkem nuly může být i TEP — zařízení bylo nasazené', () async {
      // Krokové záznamy dne nejsou žádné, ale hodinky měřily tep ⇒ Health
      // Connect ten den data MĚL ⇒ nula kroků je doložená.
      final d = await parse(hr: [tep(58)]);

      expect(d.steps, 0,
          reason: 'tep je svědek: přístroj měřil, jen se nechodilo',);
    });

    test('nenulové kroky projdou beze změny (⛔ oprava nesmí nic ukousnout)',
        () async {
      final d = await parse(steps: [kroky(4200)]);
      expect(d.steps, 4200);
    });

    test('⭐ dedup překryvu smí dát 0 — a ta 0 je pořád měření', () async {
      // Dva zdroje hlásí TUTÉŽ nulovou půlhodinu. Po deduplikaci zbyde 0,
      // ale záznamy dne existují ⇒ svědek je splněn.
      final d = await parse(steps: [
        kroky(0, od: 600, doM: 630),
        bod(
          typ: HealthDataType.STEPS,
          jednotka: HealthDataUnit.COUNT,
          hodnota: 0,
          odMinut: 600,
          doMinut: 630,
          zdroj: 'com.samsung.health',
        ),
      ],);

      expect(d.steps, 0);
    });
  });

  // ───────────────── 2) neznalost zůstává neznalostí ─────────────────

  group('⛔ žádná data = null, ⛔ ne 0', () {
    test('HC ten den nemá VŮBEC NIC → ven jde null („nevíme")', () async {
      final d = await parse();

      expect(d.steps, isNull,
          reason: '⛔ 0 by tvrdila „pacient se nehýbal" — přitom jsme se '
              'jenom neměli koho zeptat.',);
    });

    test('⛔ svědek musí být ze STEJNÉHO zdroje — spánek ani kalorie nestačí',
        () async {
      // Kalorie ten den přišly (jiná metrika), krokové ani tepové záznamy ne.
      // ⛔ To o kroko-měření nevypovídá → pořád „nevíme".
      final d = await parse(cal: [kalorie(2100)]);

      expect(d.steps, isNull);
    });
  });

  // ───────────────── 3) Garmin CIQ: ⛔ neptali jsme se ─────────────────

  group('⛔ preferovaný Garmin CIQ', () {
    test('⭐ Garmin je preferovaný ⇒ HC se nečetl ⇒ null '
        '(⛔ 0 by na serveru PŘEMAZALA Garminovu hodnotu)', () async {
      // ⚠️ Tohle je ta nejdražší chyba z celé opravy. Backend dělá COALESCE
      // upsert: `null` nechá uloženou Garminovu hodnotu být, `0` ji přepíše.
      // Uživatel by po synchronizaci telefonu viděl místo 9 000 kroků nulu.
      final d = await parse(
        steps: [kroky(9000)], // HC by data mělo…
        hr: [tep(60)],
        zdrojKroku: HealthDataSource.garminCiq,
      );

      expect(d.steps, isNull,
          reason: '⛔ ani 0, ani 9000 — Health Connect se pro kroky '
              'vůbec nemá číst, když si uživatel zvolil Garmin.',);
    });

    test('volba „Health Connect" naopak nulu doložit SMÍ', () async {
      final d = await parse(
        steps: [kroky(0)],
        zdrojKroku: HealthDataSource.healthConnect,
      );

      expect(d.steps, 0);
    });

    test('volba „automaticky" se chová jako Health Connect', () async {
      final d = await parse(steps: [kroky(0)], zdrojKroku: HealthDataSource.auto);
      expect(d.steps, 0);
    });
  });

  // ───────────────── 4) ⛔⛔ kalorie tuhle opravu NEDĚDÍ ─────────────────

  group('⛔⛔ kalorie NEDĚDÍ pravidlo kroků', () {
    test('⭐ POJISTKA PROTI BUDOUCÍMU „SJEDNOCENÍ": 0 kcal zůstává null, '
        'i když 0 kroků ve stejném dni projde jako 0', () async {
      // ⚠️⚠️ AŽ TENHLE TEST NĚKDY SPADNE, ⛔ NEOPRAVUJ HO — někdo právě
      // „sjednotil" kalorie s kroky a je to CHYBA:
      //
      //   0 kroků za den  = fyzicky možné (den v posteli)      ⇒ měření
      //   0 kcal za den   = fyzicky NEMOŽNÉ (bazální metabolismus
      //                     běží i ve spánku)                  ⇒ chybí údaj
      //
      // Nula v kaloriích proto ⛔ NIKDY neznamená „nespálil nic", vždycky jen
      // „Health Connect nám kalorie nedal". Totéž je napsané u `_ZERO_IS_REAL`
      // ve `wearable_source_priority.py` na serveru.
      final d = await parse(
        steps: [kroky(0)],
        cal: [kalorie(0)],
      );

      expect(d.steps, 0, reason: 'kroky: doložená nula');
      expect(d.calories, isNull,
          reason: '⛔ kalorie: nula NENÍ měření, 0 kcal/den neexistuje',);
    });

    test('nenulové kalorie projdou normálně', () async {
      final d = await parse(steps: [kroky(0)], cal: [kalorie(2100)]);
      expect(d.calories, 2100);
    });
  });
}
