import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/sensor_reminder_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// PA-P3a: texty odpočtu jsou v ARB — testy je čtou v češtině (cs = dnešní text).
final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

/// SOUBĚŽNĚ BĚŽÍCÍ SENZORY (Libre + Dexcom vedle sebe, 8/2026).
///
/// Co se tu hlídá:
///   * dva senzory běží NEZÁVISLE — každý má svůj odpočet a konec jednoho
///     neukončí druhý,
///   * připomínky mají RŮZNÁ ID (stejné ID = jedna tile = zmeškaná výměna;
///     projekt jednu takovou kolizi má u náplně pera, druhou nezakládáme),
///   * s JEDNÍM senzorem se všechno chová přesně jako dřív (zpětná
///     kompatibilita — `getCurrent()`, ID 6101/6102, znění notifikace).
///
/// Bez GetIt: služba se instancuje přímo (`api: null` → push/pull jsou no-op),
/// úložiště je `SharedPreferences.setMockInitialValues`.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late SensorSessionService svc;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    svc = SensorSessionService();
  });

  final t0 = DateTime(2026, 8, 24, 17);

  group('rodina senzoru (podle čeho se souběžné senzory rozlišují)', () {
    test('libre* → libre, dexcom* → dexcom, zbytek → null', () {
      expect(SensorSessionService.familyOf('libre2plus'), 'libre');
      expect(SensorSessionService.familyOf('libre3'), 'libre');
      expect(SensorSessionService.familyOf('LIBRE2'), 'libre');
      expect(SensorSessionService.familyOf('dexcom_one_plus'), 'dexcom');
      expect(SensorSessionService.familyOf('  dexcom_g7 '), 'dexcom');
      expect(SensorSessionService.familyOf(null), isNull);
      expect(SensorSessionService.familyOf(''), isNull);
      expect(SensorSessionService.familyOf('none'), isNull);
      expect(SensorSessionService.familyOf('nesmysl'), isNull);
    });

    test('rodiny bydlí v JEDNOM seznamu — model i ID zdroje jedním pravidlem',
        () {
      // Do 8/2026 tu byla dvě nezávislá prefixová pravidla (familyOf pro
      // `sensor_type`, familyOfSourceId pro ID zdroje) a jejich shodu držela
      // jen náhoda ve jménech. Teď je to jedna tabulka — a tenhle test padne,
      // jakmile by se to zase rozdvojilo.
      // 🔌 Vlna Syai (S1, 27. 10. 2026): třetí rodina `syai`.
      expect(SensorSessionService.knownFamilies, ['libre', 'dexcom', 'syai']);
      for (final family in SensorSessionService.knownFamilies) {
        expect(SensorSessionService.familyOf('${family}_neco'), family);
        expect(SensorSessionService.familyOfSourceId('${family}_neco'), family);
      }
      // Neznámá předpona nesmí spadnout do žádné rodiny (fail-safe směr).
      expect(SensorSessionService.familyOf('nightscout'), isNull);
      expect(SensorSessionService.familyOfSourceId('nightscout'), isNull);
    });

    test('každá známá rodina má vlastní životnost i názvy modelů', () {
      // Rodina bez vlastní životnosti by padala na fallback 14 dní (Libre
      // číslo) — tedy Dexcom uživateli o 4 dny delší slib, než senzor vydrží.
      for (final family in SensorSessionService.knownFamilies) {
        final models = SensorSessionService.defaultDurationDays.keys
            .where((k) => SensorSessionService.familyOf(k) == family)
            .toList();
        expect(
          models,
          isNotEmpty,
          reason: 'rodina $family nemá v defaultDurationDays žádný model',
        );
        for (final m in models) {
          expect(
            SensorSessionService.labelFor(m),
            isNot('Senzor'),
            reason: 'model $m nemá název v modelLabels',
          );
        }
      }
    });

    test('názvy modelů mají jeden katalog (UI i notifikace berou odsud)', () {
      expect(SensorSessionService.labelFor('dexcom_one_plus'), 'Dexcom ONE+');
      expect(
        SensorSessionService.labelFor('libre2plus'),
        'FreeStyle Libre 2 Plus',
      );
      expect(SensorSessionService.labelFor(null), 'Senzor');
      expect(SensorSessionService.labelFor('nesmysl'), 'Senzor');
    });
  });

  group('dva souběžné senzory', () {
    test('přidání druhého NEUKONČÍ první — oba běží', () async {
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      await svc.addSensor(
        startedAt: t0.add(const Duration(hours: 2)),
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );

      final active = await svc.getActive();
      expect(active.length, 2);
      expect(
        active.map((s) => s.sensorType).toSet(),
        {'libre2plus', 'dexcom_one_plus'},
      );
    });

    test('každý má VLASTNÍ odpočet (15 vs 10 dní od svého nasazení)', () async {
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      await svc.addSensor(
        startedAt: t0.add(const Duration(days: 3)),
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );

      final active = await svc.getActive();
      final libre = active.firstWhere((s) => s.sensorType == 'libre2plus');
      final dex = active.firstWhere((s) => s.sensorType == 'dexcom_one_plus');
      final now = t0.add(const Duration(days: 5));

      final lifeLibre = SensorSessionService.evaluate(libre, now: now);
      final lifeDex = SensorSessionService.evaluate(dex, now: now);

      expect(lifeLibre.remainingDays, 10); // 15 − 5
      expect(lifeDex.remainingDays, 8); // 10 − 2
      expect(lifeLibre.endsAt, t0.add(const Duration(days: 15)));
      expect(lifeDex.endsAt, t0.add(const Duration(days: 13)));
      // Dva různé konce = dva různé odpočty. Kdyby si je karta pletla, tohle
      // by prošlo jen náhodou.
      expect(lifeLibre.endsAt, isNot(lifeDex.endsAt));
    });

    test('výměna JEDNOHO senzoru neukončí ten druhý', () async {
      final libre = await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      await svc.addSensor(
        startedAt: t0,
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );

      // Vyměním LIBRE.
      await svc.replaceSensor(
        startedAt: t0.add(const Duration(days: 15)),
        durationDays: 15,
        sensorType: 'libre2plus',
        replacesSessionId: libre.id,
      );

      final active = await svc.getActive();
      expect(active.length, 2);
      // Dexcom pořád běží a má PŮVODNÍ start.
      final dex = active.firstWhere((s) => s.sensorType == 'dexcom_one_plus');
      expect(dex.startedAt, t0);
      expect(dex.endedAt, isNull);
      // Starý Libre je ukončený.
      final all = await svc.getAll();
      final oldLibre = all.firstWhere((s) => s.id == libre.id);
      expect(oldLibre.endedAt, isNotNull);
    });

    test('activeForFamily vrátí správný senzor podle zdroje', () async {
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      await svc.addSensor(
        startedAt: t0.add(const Duration(hours: 1)),
        durationDays: 10,
        sensorType: 'dexcom_g7',
      );

      expect((await svc.activeForFamily('libre'))!.sensorType, 'libre2plus');
      expect((await svc.activeForFamily('dexcom'))!.sensorType, 'dexcom_g7');
    });

    test('detekce Libre se neumlčí Dexcomem nasazeným pár hodin předtím',
        () async {
      // Bez omezení na rodinu by shoda „podle času" (okno 12 h) prohlásila
      // Libre aktivaci za už zaznamenanou — a banner „LibreLinkUp hlásí
      // senzor" by se uživateli nikdy neukázal.
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );
      final libreActivated = t0.add(const Duration(hours: 3));

      expect(
        await svc.isActivationTracked(
          activatedAt: libreActivated,
          family: 'libre',
        ),
        isFalse,
      );
      // Bez [family] platí staré (benevolentní) chování — nezměněné.
      expect(
        await svc.isActivationTracked(activatedAt: libreActivated),
        isTrue,
      );
    });

    test('sérium přebije rodinu (dedup podle SN platí vždycky)', () async {
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
        sensorSerial: 'SN-1',
      );
      expect(
        await svc.isActivationTracked(
          sensorSerial: 'SN-1',
          activatedAt: t0.subtract(const Duration(days: 30)),
          family: 'libre',
        ),
        isTrue,
      );
    });

    test('ořez historie NIKDY nezahodí běžící senzor', () async {
      // Starý, přeteklý, ale pořád běžící senzor + přes 20 novějších výměn.
      await svc.addSensor(
        startedAt: DateTime(2026, 1, 1),
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );
      var last = await svc.addSensor(
        startedAt: DateTime(2026, 6, 1),
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      for (var i = 1; i <= 25; i++) {
        last = await svc.replaceSensor(
          startedAt: DateTime(2026, 6, 1).add(Duration(days: i)),
          durationDays: 15,
          sensorType: 'libre2plus',
          replacesSessionId: last.id,
        );
      }

      final all = await svc.getAll();
      expect(all.length, SensorSessionService.maxStoredSessions);
      final active = await svc.getActive();
      expect(active.length, 2);
      expect(
        active.any((s) => s.sensorType == 'dexcom_one_plus'),
        isTrue,
        reason: 'starý běžící Dexcom nesmí vypadnout z historie',
      );
    });
  });

  group('zpětná kompatibilita — jeden senzor', () {
    test('getCurrent() dál vrací běžící session', () async {
      expect(await svc.getCurrent(), isNull);
      final created = await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      expect((await svc.getCurrent())!.id, created.id);
    });

    test('replaceSensor bez replacesSessionId ukončí všechny běžící (jako dřív)',
        () async {
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      await svc.addSensor(
        startedAt: t0,
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );
      await svc.replaceSensor(
        startedAt: t0.add(const Duration(days: 1)),
        durationDays: 15,
        sensorType: 'libre2plus',
      );
      final active = await svc.getActive();
      expect(active.length, 1);
    });

    test('activeForFamily bere i session bez určeného typu (starší data)',
        () async {
      await svc.replaceSensor(startedAt: t0, durationDays: 14);
      expect(await svc.activeForFamily('libre'), isNotNull);
      expect(await svc.activeForFamily('dexcom'), isNotNull);
    });

    test('běží-li jen JINÁ známá rodina, activeForFamily mlčí', () async {
      await svc.replaceSensor(
        startedAt: t0,
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );
      expect(await svc.activeForFamily('libre'), isNull);
    });
  });

  // ── PŘIPOMÍNKA „ZAPOMENUTÁ VÝMĚNA" VS DRUHÝ ŽIVÝ SENZOR ───────────────────
  // Provoz 8/2026: majitel má zaznamenaný Libre i Dexcom, Libre přestal
  // používat → jeho session přetekla → dashboard ho vyzýval, ať zaznamená
  // výměnu senzoru, který nemá, a odváděl pozornost od běžícího Dexcomu.
  //
  // PRAVIDLO: připomínka na zapomenutou výměnu dává smysl JEN tehdy, když
  // uživatel nemá jiný ŽIVÝ senzor. „Živý" = ⭐ POZITIVNÍ DETEKCE, tedy
  // „dorazila z něj nedávno hodnota", NE „má nastavenou životnost a neuplynula".
  group('přeteklá session vs jiný ŽIVÝ senzor', () {
    // t0 + 20 dní: Libre (15 d) i Dexcom (10 d) jsou dávno po životnosti.
    final long = t0.add(const Duration(days: 20));

    Future<SensorSession> libreSession() => svc.addSensor(
          startedAt: t0,
          durationDays: 15,
          sensorType: 'libre2plus',
        );
    Future<SensorSession> dexcomSession() => svc.addSensor(
          startedAt: t0,
          durationDays: 10,
          sensorType: 'dexcom_one_plus',
        );

    test('dva senzory, jeden vypršel, druhý POSÍLÁ DATA → žádná připomínka',
        () async {
      final libre = await libreSession();
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          libre,
          liveFamilies: const {'dexcom'},
          now: long,
        ),
        isTrue,
        reason: 'Libre dojel, Dexcom měří → není co připomínat',
      );
    });

    test('OPAČNÝ SMĚR: Dexcom vypršel, LIBRE posílá data → žádná připomínka',
        () async {
      // Symetrie: pravidlo nesmí být napsané „pro Libre" jen proto, že takhle
      // se na něj přišlo. Ve výpočtu žádné jméno senzoru není.
      final dex = await dexcomSession();
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          dex,
          liveFamilies: const {'libre'},
          now: long,
        ),
        isTrue,
      );
    });

    test('měří-li DEXCOM téže rodiny, jeho připomínka zůstane', () async {
      final dex = await dexcomSession();
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          dex,
          liveFamilies: const {'dexcom'},
          now: long,
        ),
        isFalse,
        reason: 'Dexcom data pořád chodí → čidlo se vyměnilo, jen se nezapsalo',
      );
    });

    test('TŘI zdroje: dvě rodiny vypršely, měří TŘETÍ → ticho u obou',
        () async {
      // Třetí CGM zdroj (Nightscout, Medtronic, …) — appka ho jako MODEL
      // senzoru zatím nezná, ale data z něj chodí. Nová rodina nesmí
      // vyžadovat sáhnutí do tohohle výpočtu.
      final libre = await libreSession();
      final dex = await dexcomSession();
      for (final s in [libre, dex]) {
        expect(
          SensorSessionService.isSupersededByLiveSensor(
            s,
            liveFamilies: const {'nightscout'},
            now: long,
          ),
          isTrue,
          reason: '${s.sensorType} — měří někdo jiný, není co připomínat',
        );
      }
    });

    test('TŘI rodiny, dvě vypršely, jedna z NICH měří → ticho jen u té druhé',
        () async {
      final libre = await libreSession();
      final dex = await dexcomSession();
      const live = {'dexcom', 'nightscout'};
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          libre,
          liveFamilies: live,
          now: long,
        ),
        isTrue,
      );
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          dex,
          liveFamilies: live,
          now: long,
        ),
        isFalse,
        reason: 'vlastní rodina měří → to JE zapomenutá výměna',
      );
    });

    test('⛔ REGRESE: bez živého zdroje se neztlumí NIC (ani u tří session)',
        () async {
      final libre = await libreSession();
      final dex = await dexcomSession();
      // Starší záznam bez určeného typu — rodinu nemá, a i tak musí zůstat.
      final legacy = await svc.addSensor(startedAt: t0, durationDays: 14);
      for (final s in [libre, dex, legacy]) {
        expect(
          SensorSessionService.isSupersededByLiveSensor(
            s,
            liveFamilies: const <String>{},
            now: long,
          ),
          isFalse,
          reason: 'bez živého CGM zdroje musí být vidět VÍC, ne míň',
        );
        expect(
          SensorSessionService.statusText(
            _cs,
            SensorSessionService.evaluate(s, now: long),
          ),
          contains('zapomněl'),
        );
      }
    });

    test('jeden senzor, vypršel, NIKDO nic neposílá → připomínka JE', () async {
      final libre = await libreSession();
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          libre,
          liveFamilies: const <String>{},
          now: long,
        ),
        isFalse,
      );
      expect(
        SensorSessionService.statusText(
          _cs,
          SensorSessionService.evaluate(libre, now: long),
        ),
        contains('zapomněl'),
      );
    });

    test('dva senzory, OBA vypršely a nic neměří → připomínka u obou',
        () async {
      final libre = await libreSession();
      final dex = await dexcomSession();
      for (final s in [libre, dex]) {
        expect(
          SensorSessionService.isSupersededByLiveSensor(
            s,
            liveFamilies: const <String>{},
            now: long,
          ),
          isFalse,
          reason: '${s.sensorType} — bez živého zdroje se nesmí nic tlumit',
        );
      }
    });

    test('platná životnost BEZ dat se nepočítá za „aktivní senzor"', () async {
      // Dexcom session běží (nepřetekla), ale nic z ní nechodí. Kdyby se
      // „aktivní" četlo z EVIDENCE, umlčela by připomínku u přeteklého Libre.
      final libre = await libreSession();
      await svc.addSensor(
        startedAt: t0.add(const Duration(days: 18)),
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
      );
      final dex = (await svc.getActive())
          .firstWhere((s) => s.sensorType == 'dexcom_one_plus');
      expect(
        SensorSessionService.evaluate(dex, now: long).isOverdue,
        isFalse,
        reason: 'kontrola předpokladu: Dexcom má platnou životnost',
      );
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          libre,
          liveFamilies: const <String>{}, // nic neposílá data
          now: long,
        ),
        isFalse,
        reason: 'evidence není důkaz — připomínka musí zůstat',
      );
    });

    test('měří-li senzor TÉŽE rodiny, připomínka zůstane (fakt zapomenutá '
        'výměna)', () async {
      final libre = await libreSession();
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          libre,
          liveFamilies: const {'libre', 'dexcom'},
          now: long,
        ),
        isFalse,
        reason: 'Libre data pořád chodí → čidlo se vyměnilo, jen se to nezapsalo',
      );
    });

    test('senzor V ŽIVOTNOSTI se netlumí nikdy (netýká se ho to)', () async {
      final libre = await libreSession();
      expect(
        SensorSessionService.isSupersededByLiveSensor(
          libre,
          liveFamilies: const {'dexcom'},
          now: t0.add(const Duration(days: 5)),
        ),
        isFalse,
      );
    });

    test('ztlumená připomínka = KONSTATOVÁNÍ, ne výzva k akci', () async {
      final life = SensorSessionService.evaluate(
        await libreSession(),
        now: long,
      );
      final text = SensorSessionService.statusText(
        _cs,
        life,
        supersededByLiveSensor: true,
      );
      expect(text, isNot(contains('zapomněl')));
      expect(text, contains('vypršela'));
      // Výchozí chování (bez příznaku) se NEMĚNÍ — všichni staří volající.
      expect(SensorSessionService.statusText(_cs, life), contains('zapomněl'));
    });
  });

  // ── ID NOTIFIKACÍ ─────────────────────────────────────────────────────────
  // Kolize = jedna notifikace přepíše druhou = zmeškaná výměna senzoru.
  // Projekt takovou kolizi má u náplně pera (`4000 + hash % 1000` zasahuje
  // 4500 = připomínka dávky); druhou nezakládáme.
  group('ID připomínek senzoru', () {
    test('slot 0 = původní ID 6101/6102 (kdo má senzor jeden, nepozná rozdíl)',
        () {
      expect(SensorReminderService.notifIdFor(1), 6101);
      expect(SensorReminderService.notifIdFor(2), 6102);
      expect(SensorReminderService.notifIdFor(1, slot: 0), 6101);
    });

    test('dva souběžné senzory NIKDY nedostanou stejné ID', () {
      final ids = <int>{};
      for (var slot = 0;
          slot < SensorReminderService.maxTrackedSensors;
          slot++) {
        for (final before in SensorSessionService.notifyDaysBefore) {
          final id = SensorReminderService.notifIdFor(before, slot: slot);
          expect(ids.add(id), isTrue, reason: 'duplicitní ID $id');
        }
      }
      expect(
        ids.length,
        SensorReminderService.maxTrackedSensors *
            SensorSessionService.notifyDaysBefore.length,
      );
    });

    test('rozestup slotů je větší než největší práh (jinak by ID splynula)',
        () {
      final maxBefore =
          SensorSessionService.notifyDaysBefore.reduce((a, b) => a > b ? a : b);
      expect(SensorReminderService.slotStride, greaterThan(maxBefore));
    });

    test('celé pásmo zůstává v 6100–6999 (mimo 4000+/5000+/7000+)', () {
      for (var slot = 0;
          slot < SensorReminderService.maxTrackedSensors;
          slot++) {
        for (final before in SensorSessionService.notifyDaysBefore) {
          final id = SensorReminderService.notifIdFor(before, slot: slot);
          expect(id, greaterThanOrEqualTo(6100));
          expect(id, lessThan(7000));
        }
      }
    });
  });
}
