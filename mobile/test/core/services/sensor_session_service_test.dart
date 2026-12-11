import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// PA-P3a: texty odpočtu jsou v ARB — testy je čtou v češtině (cs = dnešní text).
final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

/// Životnost CGM senzoru — ČISTÝ výpočet „kolik dní zbývá" + (de)serializace.
///
/// Dvojník serverového `backend/tests/test_sensor_lifetime.py` — obě strany
/// MUSÍ dávat stejné výsledky (mobil kreslí kartu, server ji jen dopočítává
/// pro klienta). Testuje se bez GetIt/SharedPreferences, aby to běželo v čisté
/// `flutter test`.
void main() {
  final now = DateTime(2026, 8, 1, 12);

  SensorSession session({
    required DateTime startedAt,
    int days = 15,
    String? type = 'libre2plus',
    DateTime? endedAt,
  }) =>
      SensorSession(
        id: 'test-id',
        startedAt: startedAt,
        durationDays: days,
        sensorType: type,
        endedAt: endedAt,
      );

  group('výchozí délky (návrh §4)', () {
    test('Libre 2 Plus 15 / Libre 3 14 / Dexcom ONE+ 10', () {
      expect(SensorSessionService.defaultDurationFor('libre2plus'), 15);
      expect(SensorSessionService.defaultDurationFor('libre3'), 14);
      expect(SensorSessionService.defaultDurationFor('dexcom_one_plus'), 10);
    });

    test('neznámý typ padá na fallback', () {
      expect(
        SensorSessionService.defaultDurationFor('nesmysl'),
        SensorSessionService.fallbackDurationDays,
      );
      expect(
        SensorSessionService.defaultDurationFor(null),
        SensorSessionService.fallbackDurationDays,
      );
    });

    test('prefill podle sensor_type z wizardu', () {
      expect(
        SensorSessionService.presetForWizardSensorType('libre2'),
        'libre2plus',
      );
      expect(
        SensorSessionService.presetForWizardSensorType('dexcom'),
        'dexcom_one_plus',
      );
      expect(SensorSessionService.presetForWizardSensorType('none'), isNull);
    });

    test('prefill bere i KONKRÉTNÍ model (z poslední session / ze serveru)', () {
      // Dřív se sem dal jen 'libre2'/'dexcom'; konkrétní model spadl na null
      // → dialog nechal fallback 14 dní. Pro Dexcom to je LIBRE životnost,
      // tedy o 4 dny delší, než senzor vydrží.
      expect(
        SensorSessionService.presetForWizardSensorType('dexcom_g7'),
        'dexcom_g7',
      );
      expect(
        SensorSessionService.presetForWizardSensorType('  DEXCOM_ONE_PLUS  '),
        'dexcom_one_plus',
      );
      expect(SensorSessionService.presetForWizardSensorType(''), isNull);
      expect(SensorSessionService.presetForWizardSensorType('nesmysl'), isNull);
    });

    test('Dexcom NIKDY nedostane Libre životnost (rozdíl 4–5 dní)', () {
      for (final key in const [
        'dexcom',
        'dexcom_one_plus',
        'dexcom_g6',
        'dexcom_g7',
      ]) {
        expect(SensorSessionService.defaultDurationFor(key), 10, reason: key);
      }
      expect(SensorSessionService.defaultDurationFor('libre2plus'), 15);
      expect(SensorSessionService.defaultDurationFor('libre3'), 14);
    });
  });

  group('clamp délky', () {
    test('nikdy 0 ani záporná (to by znamenalo konec v okamžiku nasazení)', () {
      expect(SensorSessionService.clampDuration(0),
          SensorSessionService.minDurationDays,);
      expect(SensorSessionService.clampDuration(-3),
          SensorSessionService.minDurationDays,);
    });

    test('strop a null', () {
      expect(SensorSessionService.clampDuration(9999),
          SensorSessionService.maxDurationDays,);
      expect(SensorSessionService.clampDuration(null),
          SensorSessionService.fallbackDurationDays,);
    });
  });

  group('odpočet', () {
    test('normální běh', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 3))),
        now: now,
      );
      expect(life.remainingDays, 12);
      expect(life.overdueDays, 0);
      expect(life.state, SensorState.ok);
      expect(life.isOverdue, isFalse);
    });

    test('zaokrouhluje DOLŮ (podle toho se balí náhradní senzor)', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 3, hours: 2))),
        now: now,
      );
      expect(life.remainingDays, 11);
    });

    test('≤ 2 dny = „blíží se konec"', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 13))),
        now: now,
      );
      expect(life.remainingDays, SensorSessionService.warnDays);
      expect(life.state, SensorState.ending);
    });

    test('poslední hodiny — dny 0, ale pořád „ending", ne „overdue"', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 14, hours: 20))),
        now: now,
      );
      expect(life.remainingDays, 0);
      expect(life.state, SensorState.ending);
      expect(life.remaining.inHours, 4);
    });

    test('zpětné zadání výměny se počítá od zadaného času', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 1)), days: 10),
        now: now,
      );
      expect(life.remainingDays, 9);
    });
  });

  group('PŘETEČENÍ — stav nesmí zmizet', () {
    test('senzor běží déle, než měl → overdue + počet dní navíc', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 18))),
        now: now,
      );
      expect(life.state, SensorState.overdue);
      expect(life.isOverdue, isTrue);
      expect(life.remainingDays, 0);
      expect(life.overdueDays, 3);
      expect(life.remaining.isNegative, isTrue);
    });

    test('hodinu po expiraci už je overdue (radši dřív než později)', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 15, hours: 1))),
        now: now,
      );
      expect(life.state, SensorState.overdue);
      expect(life.overdueDays, 1);
    });

    test('progress ukazatel se u přetečení zastaví na 1.0 (nepřeteče graf)', () {
      final s = session(startedAt: now.subtract(const Duration(days: 40)));
      final life = SensorSessionService.evaluate(s, now: now);
      expect(life.progress(s.durationDays), 1.0);
    });

    // 2026-08-26: ukazatel senzoru se PLNIL, jak senzor stárnul → „plno"
    // znamenalo „konec", zatímco vedle na dashboardu ukazatel náplně pera
    // ubývá. Dvě nádrže na jedné obrazovce nesmí číst opačně.
    group('remainingFraction — ukazatel UBÝVÁ', () {
      test('čerstvý senzor = skoro plno', () {
        final s = session(startedAt: now.subtract(const Duration(minutes: 1)));
        final life = SensorSessionService.evaluate(s, now: now);
        expect(life.remainingFraction(s.durationDays), greaterThan(0.99));
      });

      test('v polovině životnosti = zhruba polovina', () {
        final s = session(startedAt: now.subtract(const Duration(days: 7)));
        final life = SensorSessionService.evaluate(s, now: now);
        expect(life.remainingFraction(s.durationDays), closeTo(0.5, 0.05));
      });

      test('přetečený senzor = prázdno (a NEjde do záporu)', () {
        final s = session(startedAt: now.subtract(const Duration(days: 40)));
        final life = SensorSessionService.evaluate(s, now: now);
        expect(life.remainingFraction(s.durationDays), 0.0);
      });

      test('je to přesně doplněk progressu', () {
        for (final dny in [0, 3, 7, 13, 14, 20]) {
          final s = session(startedAt: now.subtract(Duration(days: dny)));
          final life = SensorSessionService.evaluate(s, now: now);
          expect(
            life.remainingFraction(s.durationDays) + life.progress(s.durationDays),
            closeTo(1.0, 1e-9),
            reason: 'po $dny dnech',
          );
        }
      });
    });

    test('text stavu přiznává nejistotu místo záporného odpočtu', () {
      // Formulaci hlídá `sensorStatusText` v UI; tady jen dokládáme, že
      // výpočet nikdy nevrátí záporné „zbývá".
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 30))),
        now: now,
      );
      expect(life.remainingDays, isNonNegative);
    });
  });

  // ── ROZDÍL „O DEN": 24h bloky vs. kalendář (2026-08) ──────────────────────
  // Uživatel hlásil, že mu appka u Dexcomu ukazuje jinou dobu do výměny, než
  // si spočítá — „třeba i o den". Odpočet jede v celých 24h blocích a
  // zaokrouhluje DOLŮ, člověk počítá podle data konce po kalendářních dnech.
  // Tyhle testy hlídají, že (a) se dny nikdy nezaokrouhlí NAHORU a
  // (b) text ten rozdíl vysvětlí místo aby ho zamlčel.
  group('rozdíl o den — hraniční případy odpočtu', () {
    test('zbývá 1,5 dne → 1 den (dolů), text řekne i hodiny', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 8, hours: 12)),
            days: 10, type: 'dexcom_one_plus',),
        now: now,
      );
      expect(life.remainingDays, 1);
      expect(life.remaining.inHours, 36);
      // Dřív: „Senzoru zbývá poslední den" → uživateli podle kalendáře
      // vycházely dva. Teď je vidět, kde ten rozdíl je.
      expect(SensorSessionService.statusText(_cs, life), 'Senzoru zbývá 1 den a 12 h');
    });

    test('zbývá 1 d 22 h — přesně ten případ z hlášení', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 8, hours: 2)),
            days: 10, type: 'dexcom_one_plus',),
        now: now,
      );
      expect(life.remainingDays, 1); // appka: „1 den"
      expect(life.remaining.inHours, 46); // člověk podle kalendáře: „2 dny"
      expect(SensorSessionService.statusText(_cs, life), 'Senzoru zbývá 1 den a 22 h');
    });

    test('zbývá 0,5 dne → 0 dní, hodiny, pořád „ending" (ne overdue)', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 9, hours: 12)),
            days: 10, type: 'dexcom_one_plus',),
        now: now,
      );
      expect(life.remainingDays, 0);
      expect(life.state, SensorState.ending);
      expect(SensorSessionService.statusText(_cs, life), 'Senzoru zbývá 12 h');
    });

    test('přesně 2 dny → bez zbytečného „a 0 h"', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 8)), days: 10),
        now: now,
      );
      expect(SensorSessionService.statusText(_cs, life),
          'Senzoru zbývají přesně 2 dny',);
    });

    test('nad 3 dny stačí dny (rozhoduje se až v posledních dnech)', () {
      final life = SensorSessionService.evaluate(
        session(startedAt: now.subtract(const Duration(days: 2, hours: 5)),
            days: 10,),
        now: now,
      );
      expect(life.remainingDays, 7);
      expect(SensorSessionService.statusText(_cs, life), 'Senzoru zbývá 7 dní');
    });

    test('odpočet NIKDY nezaokrouhluje nahoru', () {
      // Kdyby ano, appka slíbí čas, který senzor nemá.
      for (var h = 1; h < 24; h++) {
        final life = SensorSessionService.evaluate(
          session(
            startedAt: now.subtract(Duration(days: 7, hours: 24 - h)),
            days: 10,
          ),
          now: now,
        );
        expect(life.remainingDays, 2, reason: 'zbývá 2 d $h h');
      }
    });
  });

  group('rozdíl o den — text konce životnosti', () {
    test('konec se ukazuje VČETNĚ HODINY (jinak se počítá podle kalendáře)', () {
      final life = SensorSessionService.evaluate(
        session(
          startedAt: DateTime(2026, 8, 6, 21, 30),
          days: 10,
          type: 'dexcom_one_plus',
        ),
        now: DateTime(2026, 8, 14, 23, 0),
      );
      expect(
        SensorSessionService.endsText(life, l10n: _cs),
        'končí 16. 8. v 21:30',
      );
      // Karta tak neříká dvě různé věci: „zbývá 1 den a 22 h" + „končí 16. 8.
      // v 21:30" už si odpovídá.
      expect(SensorSessionService.statusText(_cs, life), 'Senzoru zbývá 1 den a 22 h');
    });

    test('senzor nasazený těsně před půlnocí končí taky před půlnocí', () {
      // Konec = start + N × 24 h, takže „poslední den" přetéká do dalšího
      // kalendářního data. Bez hodiny by to vypadalo na den navíc.
      final life = SensorSessionService.evaluate(
        session(
          startedAt: DateTime(2026, 8, 6, 23, 40),
          days: 10,
          type: 'dexcom_one_plus',
        ),
        now: DateTime(2026, 8, 16, 20),
      );
      expect(
        SensorSessionService.endsText(life, l10n: _cs),
        'končí 16. 8. v 23:40',
      );
      expect(life.remainingDays, 0);
      expect(SensorSessionService.statusText(_cs, life), 'Senzoru zbývá 3 h');
    });

    test('přetečení: místo záporného odpočtu přesný konec + přiznaná nejistota',
        () {
      final life = SensorSessionService.evaluate(
        session(
          startedAt: DateTime(2026, 8, 1, 7, 5),
          days: 10,
          type: 'dexcom_one_plus',
        ),
        now: DateTime(2026, 8, 14, 12),
      );
      expect(life.isOverdue, isTrue);
      expect(
        SensorSessionService.endsText(life, l10n: _cs),
        'životnost skončila 11. 8. v 07:05',
      );
      expect(SensorSessionService.statusText(_cs, life), contains('vypršela'));
      // Žádný záporný odpočet („zbývá -3 dny") — pravidlo pozitivní detekce.
      expect(SensorSessionService.statusText(_cs, life), isNot(contains('zbývá')));
    });
  });

  group('letní čas / absolutní běh', () {
    test('konec = start + N × 24 h (ne kalendářní přičtení dnů)', () {
      // Pojistka proti „opravě" na kalendářní počítání: na podzimním přechodu
      // by slíbilo hodinu, kterou senzor nemá. Platí i v zóně bez DST.
      final started = DateTime(2026, 10, 20, 0, 30);
      final life = SensorSessionService.evaluate(
        session(startedAt: started, days: 10, type: 'dexcom_one_plus'),
        now: started,
      );
      expect(life.endsAt.difference(started), const Duration(days: 10));
      expect(life.endsAt.difference(started).inHours, 240);
    });

    test('přes přechod letního času se konec ROZEJDE s „+10 dní v kalendáři"',
        () {
      // Portable: nezávisí na zóně, ve které testy běží. Když se mezi startem
      // a koncem změní UTC posun (přechod letního času), wall-clock konec
      // NENÍ „stejná hodina o 10 dní později" — a právě proto se konec v UI
      // ukazuje i s hodinou. V zóně bez DST musí sedět přesně.
      final started = DateTime(2026, 10, 20, 0, 30);
      final life = SensorSessionService.evaluate(
        session(startedAt: started, days: 10, type: 'dexcom_one_plus'),
        now: started,
      );
      expect(life.remaining, const Duration(days: 10));
      final naiveCalendarAdd = DateTime(
        started.year,
        started.month,
        started.day + 10,
        started.hour,
        started.minute,
      );
      if (life.endsAt.timeZoneOffset != started.timeZoneOffset) {
        expect(life.endsAt, isNot(naiveCalendarAdd));
      } else {
        expect(life.endsAt, naiveCalendarAdd);
      }
    });
  });

  group('(de)serializace', () {
    test('toJson → fromJson zachová všechna pole', () {
      final s = SensorSession(
        id: 'abc',
        startedAt: DateTime(2026, 7, 30, 8, 12),
        durationDays: 15,
        sensorType: 'libre2plus',
        source: 'auto_llu',
        sensorSerial: 'SN-1',
        supplyDeducted: true,
      );
      final back = SensorSession.fromJson(s.toJson());
      expect(back, isNotNull);
      expect(back!.id, 'abc');
      expect(back.startedAt, s.startedAt);
      expect(back.durationDays, 15);
      expect(back.sensorType, 'libre2plus');
      expect(back.source, 'auto_llu');
      expect(back.sensorSerial, 'SN-1');
      expect(back.supplyDeducted, isTrue);
    });

    test('poškozený JSON nikdy neshodí appku', () {
      expect(SensorSessionService.decodeList('{{ tohle není JSON'), isEmpty);
      expect(SensorSessionService.decodeList(null), isEmpty);
      expect(SensorSessionService.decodeList('[]'), isEmpty);
    });

    test('řádek bez id / bez času se zahodí, zbytek přežije', () {
      const raw = '['
          '{"id":"","startedAt":"2026-07-30T08:12:00.000","durationDays":15},'
          '{"id":"ok","startedAt":"2026-07-30T08:12:00.000","durationDays":15}'
          ']';
      final list = SensorSessionService.decodeList(raw);
      expect(list.length, 1);
      expect(list.first.id, 'ok');
    });
  });

  group('sync (wire formát)', () {
    test('toWire posílá časy v UTC a snake_case klíče', () {
      final s = SensorSession(
        id: 'abc',
        startedAt: DateTime(2026, 7, 30, 8, 12),
        durationDays: 15,
        sensorType: 'libre3',
      );
      final wire = SensorSessionService.toWire(s);
      expect(wire['client_session_id'], 'abc');
      expect(wire['expected_duration_days'], 15);
      expect(wire['sensor_type'], 'libre3');
      expect(wire['source'], 'manual');
      expect(wire['started_at'], endsWith('Z'));
      expect(
        DateTime.parse(wire['started_at'] as String).toLocal(),
        s.startedAt,
      );
    });

    test('fromWire je inverzní (round-trip přes server)', () {
      final s = SensorSession(
        id: 'abc',
        startedAt: DateTime(2026, 7, 30, 8, 12),
        durationDays: 10,
        sensorType: 'dexcom_one_plus',
        source: 'auto_llu',
        sensorSerial: 'SN-9',
        supplyDeducted: true,
      );
      final back = SensorSessionService.fromWire(SensorSessionService.toWire(s));
      expect(back, isNotNull);
      expect(back!.id, s.id);
      expect(back.startedAt, s.startedAt);
      expect(back.durationDays, 10);
      expect(back.source, 'auto_llu');
      expect(back.sensorSerial, 'SN-9');
      expect(back.supplyDeducted, isTrue);
    });

    test('fromWire zahodí řádek bez id nebo s nečitelným časem', () {
      expect(
        SensorSessionService.fromWire(<String, dynamic>{
          'client_session_id': '',
          'started_at': '2026-07-30T08:12:00Z',
        }),
        isNull,
      );
      expect(
        SensorSessionService.fromWire(<String, dynamic>{
          'client_session_id': 'x',
          'started_at': 'nesmysl',
        }),
        isNull,
      );
    });

    test('neznámý source ze serveru se normalizuje na manual', () {
      final back = SensorSessionService.fromWire(<String, dynamic>{
        'client_session_id': 'x',
        'started_at': '2026-07-30T08:12:00Z',
        'expected_duration_days': 15,
        'source': 'z_budoucnosti',
      });
      expect(back!.source, 'manual');
    });
  });
}
