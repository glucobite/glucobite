// ════════════════════════════════════════════════════════════════════════════
// ⏱️ COOLDOWN 30 MIN **JEN** NA „📈 stoupá" — a ⛔ NA NIC JINÉHO
//
// 🗣️ Rozhodnutí majitele 22. 9. 2026, ve dvou krocích:
//   1. napřed cooldown na „klesá" (id 7) i „stoupá" (id 6),
//   2. ⭐ po ZMĚŘENÍ dopadu **zrušen u „klesá"** — zůstává ⛔ JEN u „stoupá".
// ⛔ „⏬ rychlý pokles" (id 5) a „⏫ rychlý vzestup" (id 4) ho neměly nikdy.
//
// 📊 PROČ VŮBEC: po sjednocení výpočtu rychlosti (22. 9.) firovaly trendové
// notifikace **každý 5min cyklus** (⛔ nemají edge-trigger) ⇒ 66,6 notif/den.
// Změřeno `scripts/diagnostika/simulace_trendovych_alarmu.py` na 118 280
// skutečných bodech / 106 dní / 403 hypoglykemiích:
//   ⛔ cooldown na OBOJÍM  → 27,0 notif/den, ale **pokrytí hypo jen 78,4 %**
//      (44 hypoglykemií ze 403 přišlo o předběžné varování);
//   ⭐ cooldown JEN na „stoupá" → 38,8 notif/den při **pokrytí hypo 89,3 %**.
//
// ⭐⭐ *Úspora cinkání, která se platí zmeškaným varováním, ⛔ není úspora.*
// ⭐⭐ *Stoupající glykémie hypoglykémii ⛔ NEPŘEDCHÁZÍ* — proto smí čekat
//     právě a jen ona.
//
// ╔════════════════════════════════════════════════════════════════════════╗
// ║  ⛔⛔ TO NEJDŮLEŽITĚJŠÍ, CO TENHLE SOUBOR HLÍDÁ:                       ║
// ║  ⛔ HYPOGLYKEMICKÝ ALARM ⛔ NESMÍ NIKDY ZTICHNOUT KVŮLI COOLDOWNU     ║
// ║  ⛔ TRENDU. Prahové alarmy (⬇️ id 2 / ⬆️ id 1) mají vlastní cestu,     ║
// ║  ⛔ vlastní klíče a vlastní dedup — a nesdílejí s trendem NIC.         ║
// ╚════════════════════════════════════════════════════════════════════════╝
//
// ⭐ Proto tu jsou DVĚ vrstvy testů:
//   1. **chování** — cooldown tlumí, po 30 min zase pustí, přežije restart;
//   2. **kotva ve zdrojáku** — že se ta funkce ⛔ NEPŘILEPILA k id 4/5 ani
//      k prahové cestě. 🪤 *Tuhle mutaci by chování nechytilo: přidat
//      cooldown i na „rychlý pokles" nechá všechny behaviorální testy zelené.*
// ════════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _zdrojovySoubor = 'lib/core/services/background_cgm_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late SharedPreferences prefs;
  // Noc — nejhorší možná doba na zmeškaný alarm.
  final t0 = DateTime.utc(2026, 9, 22, 3);

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    prefs = await SharedPreferences.getInstance();
  });

  Future<bool> brana(String kind, Duration po, {SharedPreferences? p}) =>
      BackgroundCgmService.trendAlarmCooldownElapsed(
        p ?? prefs,
        kind: kind,
        now: t0.add(po),
      );

  // ══════════════════════════════════════════════════════════════════════
  // 🪤🪤 POZOR, CO TENHLE ODDÍL **NETVRDÍ**.
  //   Testuje se tu POMOCNÍK `trendAlarmCooldownElapsed`, který je záměrně
  //   symetrický a umí obě jména ('rising' i 'falling'). ⛔ To, že umí
  //   'falling', ⛔ NEZNAMENÁ, že ho větev „📉 klesá" (id 7) volá — od
  //   22. 9. 2026 ho ⛔ NEVOLÁ.
  //   ⭐⭐ *Test pomocníka netestuje větev, která ho volá.*
  //   ⇒ Kdo volá a kdo ne, hlídá **oddíl 4** (kotva ve zdrojáku).
  group('⏱️ 1. POMOCNÍK: cooldown tlumí — a po 30 minutách ZASE PUSTÍ', () {
    test('⭐ první „klesá" cinkne vždycky (⛔ žádné ticho na začátku)',
        () async {
      expect(await brana('falling', Duration.zero), isTrue);
    });

    test('⛔ druhé „klesá" uvnitř 30 min ⛔ NEPROJDE', () async {
      expect(await brana('falling', Duration.zero), isTrue);
      for (final min in const [5, 10, 15, 25, 29]) {
        expect(
          await brana('falling', Duration(minutes: min)),
          isFalse,
          reason: '⛔ v minutě $min má být ticho — to je celý smysl cooldownu',
        );
      }
    });

    test('⭐⭐ PO 30 MINUTÁCH NOTIFIKACE ZASE PŘIJDE', () async {
      expect(await brana('falling', Duration.zero), isTrue);
      expect(
        await brana('falling', const Duration(minutes: 29, seconds: 59)),
        isFalse,
        reason: 'o vteřinu dřív ještě ne',
      );
      expect(
        await brana('falling', const Duration(minutes: 30)),
        isTrue,
        reason: '⛔ TOHLE je ta věta: cooldown je ODKLAD, ⛔ ne vypnutí. '
            'Kdyby tady bylo false, „klesá" by po prvním cinknutí umlklo '
            'napořád a nikdo by si toho nevšiml.',
      );
      // A hned po něm začíná nové okno — ⛔ ne volná zóna.
      expect(
        await brana('falling', const Duration(minutes: 35)),
        isFalse,
        reason: 'razítko se po cinknutí musí posunout, jinak by od 30. minuty '
            'notifikace firovala každý cyklus znovu',
      );
      expect(await brana('falling', const Duration(minutes: 60)), isTrue);
    });

    test('⭐ „klesá" a „stoupá" mají KAŽDÝ SVÉ razítko', () async {
      expect(await brana('falling', Duration.zero), isTrue);
      expect(
        await brana('rising', const Duration(minutes: 1)),
        isTrue,
        reason: '⛔ jeden druh alarmu nesmí umlčet druhý — jsou to dvě různé '
            'informace (glykémie klesá × stoupá)',
      );
      expect(await brana('rising', const Duration(minutes: 2)), isFalse);
      expect(await brana('falling', const Duration(minutes: 3)), isFalse);
    });

    test('🪤 hodiny couvly (změna pásma / NTP) ⇒ FAIL-OPEN, cinkne', () async {
      expect(await brana('falling', const Duration(hours: 5)), isTrue);
      expect(
        await brana('falling', Duration.zero), // „teď" je PŘED razítkem
        isTrue,
        reason: '⛔ couvlé hodiny nesmí umlčet alarm na hodiny dopředu. '
            'Raději cinknutí navíc než ticho.',
      );
    });

    test('⛔ cooldown patří VÝHRADNĚ id 6/7 — jiný druh je chyba programátora',
        () async {
      await expectLater(
        BackgroundCgmService.trendAlarmCooldownElapsed(
          prefs,
          kind: 'rapid_fall',
          now: t0,
        ),
        throwsA(isA<AssertionError>()),
      );
    });

    test('⭐ okno je opravdu 30 minut (⛔ ne „nějaká" konstanta)', () {
      expect(
        BackgroundCgmService.trendAlarmCooldown,
        const Duration(minutes: 30),
        reason: '🗣️ rozhodnutí majitele 22. 9. 2026 — změna = klinické '
            'rozhodnutí, ⛔ ne refaktor',
      );
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('🧱 2. COOLDOWN PŘEŽIJE RESTART APPKY (⛔ není jen v paměti)', () {
    test('⭐ razítko leží v SharedPreferences, ⛔ ne ve statické proměnné',
        () async {
      expect(await brana('falling', Duration.zero), isTrue);
      final klic = BackgroundCgmService.trendCooldownKey('falling');
      expect(
        prefs.getInt(klic),
        t0.millisecondsSinceEpoch,
        reason: '⛔ paměťová proměnná by se po zabití procesu vynulovala — '
            'a background isolát se restartuje běžně',
      );
    });

    test('⭐⭐ po RESTARTU (nová instance prefs) cooldown POŘÁD platí',
        () async {
      expect(await brana('falling', Duration.zero), isTrue);
      final klic = BackgroundCgmService.trendCooldownKey('falling');
      final razitko = prefs.getInt(klic);

      // 🔁 Simulace restartu: `setMockInitialValues` zahodí i nacachovanou
      //    instanci (`_completer = null`), takže `getInstance()` níž postaví
      //    ÚPLNĚ NOVÝ objekt — přesně jako po startu procesu.
      SharedPreferences.setMockInitialValues(<String, Object>{
        klic: razitko!,
      });
      final poRestartu = await SharedPreferences.getInstance();
      expect(
        identical(poRestartu, prefs),
        isFalse,
        reason: 'musí to být opravdu NOVÁ instance, jinak test nic nedokazuje',
      );

      expect(
        await brana('falling', const Duration(minutes: 10), p: poRestartu),
        isFalse,
        reason: '⛔ po restartu appky nesmí cooldown začínat od nuly — jinak '
            'by při každém probuzení služby notifikace cinkla znovu a '
            'cooldown by fakticky neexistoval',
      );
      expect(
        await brana('falling', const Duration(minutes: 31), p: poRestartu),
        isTrue,
      );
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⛔⛔ 3. JMENOVITĚ: COOLDOWN TRENDU ⛔ NEUMLČÍ HYPO ANI RYCHLÝ PÁD',
      () {
    test('⛔ cooldown ⛔ NESÁHNE na jediný klíč prahové (hypo/hyper) cesty',
        () async {
      // Stav prahové cesty, jak si ho vede sama — ⛔ cooldown do něj nesmí.
      const klicePrahu = <String, Object>{
        'bgcgm_alarm_shown_low_ts': 1111,
        'bgcgm_alarm_shown_low_value': 3.1,
        'bgcgm_alarm_shown_high_ts': 2222,
        'bgcgm_alarm_shown_high_value': 12.4,
        'bgcgm_prev_alarm_value_libre_linkup': 4.2,
        'cgm_last_alarm_ts_libre_linkup': 3333,
        'bgcgm_last_rescue_prompt_ts': 4444,
      };
      SharedPreferences.setMockInitialValues(klicePrahu);
      final p = await SharedPreferences.getInstance();

      // Hodně cyklů trendového cooldownu, ať je šance něco přepsat.
      for (var i = 0; i < 20; i++) {
        await BackgroundCgmService.trendAlarmCooldownElapsed(
          p,
          kind: i.isEven ? 'falling' : 'rising',
          now: t0.add(Duration(minutes: i)),
        );
      }

      for (final e in klicePrahu.entries) {
        final aktualni = p.get(e.key);
        expect(
          aktualni,
          e.value,
          reason: '⛔ „${e.key}" patří PRAHOVÉ cestě. Cooldown trendu ho '
              'změnil na $aktualni — přesně takhle by hypo alarm ztichl.',
        );
      }
    });

    test('⭐⭐ „plný" cooldown trendu ⛔ NEZAVŘE bránu prahové cesty '
        '(hypo čtení projde dál)', () async {
      // Trendový cooldown je právě čerstvě zabraný na obě strany.
      expect(await brana('falling', Duration.zero), isTrue);
      expect(await brana('rising', Duration.zero), isTrue);
      expect(await brana('falling', const Duration(minutes: 1)), isFalse);

      // A přesto: čtení 2,9 mmol/L v tutéž minutu projde vstupní bránou
      // prahové cesty k vyhodnocení prahů.
      expect(
        await BackgroundCgmService.acceptAlarmReading(
          prefs,
          sourceId: 'libre_linkup',
          readingTimestamp: t0.add(const Duration(minutes: 1)),
          now: t0.add(const Duration(minutes: 1)),
        ),
        isTrue,
        reason: '⛔ TOHLE je ta věta z celého zadání: cooldown trendu a '
            'hypoglykemický alarm se nesmí potkat. Kdyby tady bylo false, '
            'umlčeli jsme hypo kvůli tomu, že „klesá" nedávno cinklo.',
      );
    });

    test('⛔ klíč cooldownu se jmenuje jinak než COKOLI z prahové cesty', () {
      for (final kind in const ['rising', 'falling']) {
        final klic = BackgroundCgmService.trendCooldownKey(kind);
        expect(klic.startsWith('bgcgm_trend_shown_'), isTrue);
        expect(
          klic.startsWith('bgcgm_alarm_shown_'),
          isFalse,
          reason: '⛔ kolize jmen s prahovým dedupem = tichá hypoglykémie',
        );
        expect(klic.startsWith(PrefKeys.cgmAlarmGateTsPrefix), isFalse);
        expect(klic.startsWith(PrefKeys.cgmAlarmPrevValuePrefix), isFalse);
      }
      expect(
        BackgroundCgmService.trendCooldownKey('rising'),
        isNot(BackgroundCgmService.trendCooldownKey('falling')),
      );
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  // 🪤 Kotva ve zdrojáku. Bez ní projde mutace „přilep cooldown i na id 5"
  //    úplně zeleně — behaviorální testy o existenci té větve nevědí.
  //    ⭐⭐ *Chování se dá otestovat jen tam, kde nějaké je; že se něco
  //    NEPŘILEPILO jinam, hlídá tvar kódu.*
  group('🪤 4. KOTVA VE ZDROJÁKU — cooldown visí PRÁVĚ na id 6, a na ničem '
      'jiném', () {
    late String src;

    setUp(() {
      final f = File(_zdrojovySoubor);
      expect(f.existsSync(), isTrue, reason: 'alarmová cesta zmizela?');
      src = f.readAsStringSync().replaceAll('\r\n', '\n');
    });

    test('⭐⭐ PRÁVĚ JEDEN call-site — ⛔ ani o jeden víc', () {
      expect(
        'trendAlarmCooldownElapsed('.allMatches(src).length,
        2,
        reason: '⛔ 1 definice + PRÁVĚ 1 volání (id 6 „📈 stoupá"). Když tohle '
            'číslo stoupne, někdo cooldown přilepil na další alarm — a '
            'všechny tři zbývající trendové alarmy („📉 klesá", „⏬ rychlý '
            'pokles", „⏫ rychlý vzestup") ho mít ⛔ NESMÍ, protože všechny '
            'tři mluví o klesající glykémii.',
      );
    });

    test('⭐ „📈 stoupá" (id 6) cooldown MÁ — a je POSLEDNÍ podmínkou', () {
      expect(
        src.contains("await trendAlarmCooldownElapsed(prefs, kind: 'rising')) {"
            '\n        await _showNotification(\n          id: 6,'),
        isTrue,
        reason: '⛔ gate musí být POSLEDNÍ podmínka a hned za ní notifikace. '
            'Kdyby stála dřív, posunula by razítko i v cyklech, kdy alarm '
            'vůbec neplatil — a umlčela by tak sama sebe.',
      );
    });

    test('🔴🔴 „📉 klesá" (id 7) cooldown ⛔ NEMÁ — rozhodnutí majitele '
        '22. 9. 2026', () {
      expect(
        src.contains("kind: 'falling'"),
        isFalse,
        reason: '🔴🔴 Někdo vrátil cooldown na „📉 klesá". ⛔ To je ta změna, '
            'která podle MĚŘENÍ sebrala 44 hypoglykemiím ze 403 předběžné '
            'varování (pokrytí 89,3 % → 78,4 %). ⭐⭐ Úspora cinkání, která '
            'se platí zmeškaným varováním, ⛔ není úspora. Kdyby to mělo '
            'platit znovu, musí to napřed znovu rozhodnout majitel.',
      );
    });

    test('⛔⛔ „📉 klesá" (id 7), „⏬ rychlý pokles" (id 5) a „⏫ rychlý '
        'vzestup" (id 4) cooldown ⛔ NEMAJÍ', () {
      // Větev id 7 = od `if (fallingEnabled` po `id: 7,`
      // Větev id 4 = od `if (rapidRiseEnabled` po `id: 4,`
      // Větev id 5 = od `else if (rapidFallEnabled` po `id: 5,`
      for (final vetev in const <List<String>>[
        ['if (fallingEnabled', 'id: 7,'],
        ['if (rapidRiseEnabled', 'id: 4,'],
        ['else if (rapidFallEnabled', 'id: 5,'],
      ]) {
        final od = src.indexOf(vetev[0]);
        final doo = src.indexOf(vetev[1], od);
        expect(od, greaterThan(-1), reason: 'větev „${vetev[0]}" zmizela');
        expect(doo, greaterThan(od), reason: 'větev „${vetev[1]}" zmizela');
        expect(
          src.substring(od, doo).contains('trendAlarmCooldownElapsed'),
          isFalse,
          reason: '⛔ „${vetev[1]}" je VAROVÁNÍ. ⛔ Varování nesmí čekat 30 '
              'minut. Tahle větev cooldown mít ⛔ NESMÍ — a je to zároveň '
              'ta jediná cesta, kudy zhoršující se pád projde okamžitě, '
              'když je „klesá" utlumené.',
        );
      }
    });

    test('⛔⛔ PRAHOVÁ cesta (_fireThresholdAlarm) je BEZE ZMĚNY a bez '
        'cooldownu trendu', () {
      final od = src.indexOf('static Future<void> _fireThresholdAlarm(');
      final doo = src.indexOf('_trendAlarmCooldown =', od);
      expect(od, greaterThan(-1));
      expect(doo, greaterThan(od));
      expect(
        src.substring(od, doo).contains('trendAlarmCooldownElapsed'),
        isFalse,
        reason: '⛔⛔ Hypoglykemický alarm ⛔ NIKDY nesmí projít cooldownem '
            'trendu. Ani omylem, ani „kvůli sdílení kódu".',
      );
      // A její vlastní dedup (90 s, cross-source) tam pořád je.
      expect(src.contains('bgcgm_alarm_shown_'), isTrue);
      expect(
        src.contains('_crossSourceAlarmWindow = Duration(seconds: 90)'),
        isTrue,
        reason: '⛔ prahový dedup zůstává 90 s — ⛔ nesmí zdědit 30 min trendu',
      );
    });
  });
}
