import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/pripominka_davky_zrusena_radek.dart';

/// ⭐ B11 (medicínský audit 2026-10, M-089, téma T1; runbook B11) —
/// připomínka dávky inzulinu: žádný příkaz, když je hotovo.
///
/// Modelová situace runbooku: bazál 10 U, připomínka ve 22:00.
///
/// „Dnes spadne → po opravě projde": před B11 tyhle testy PADAJÍ —
/// `InsulinDoseReminderService.poUlozeniDavky`, `dnesniZrusena`,
/// `textPripominky`, `kZrusenoDnes` ani `PripominkaDavkyZrusenaRadek`
/// neexistovaly (nekompilují se), zápis dávky připomínku nerušil (ve 22:00
/// přišlo „Aplikuj 10 U" ⇒ riziko 20 U bazálu) a text obsahoval příkaz
/// „Aplikuj X U". Po B11 projdou.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  const s = InsulinDoseReminderService.notifId;
  final pripominka = DateTime(2026, 10, 2, 22, 0);
  final zitra = DateTime(2026, 10, 3, 22, 0);

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  /// Připomínka zapnutá: bazál 10 U ve 22:00, budíky nasazené v 18:00.
  Future<SharedPreferences> zapnuta(
    _FakeGateway gw, {
    String typ = 'long',
    String? pero,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(InsulinDoseReminderService.kEnabled, true);
    await prefs.setInt(InsulinDoseReminderService.kHour, 22);
    await prefs.setInt(InsulinDoseReminderService.kMinute, 0);
    await prefs.setDouble(InsulinDoseReminderService.kUnits, 10);
    await prefs.setString(InsulinDoseReminderService.kType, typ);
    if (pero != null) {
      await prefs.setString(InsulinDoseReminderService.kPen, pero);
    }
    await InsulinDoseReminderService.ensureAlarmArmed(
      prefs,
      gateway: gw,
      now: DateTime(2026, 10, 2, 18, 0),
    );
    expect(gw.scheduled[s], pripominka, reason: 'dnešní budík nasazený');
    return prefs;
  }

  Future<bool> zapis(
    SharedPreferences prefs,
    _FakeGateway gw, {
    required DateTime cas,
    String typ = 'long',
    String? pero,
    DateTime? ted,
  }) =>
      InsulinDoseReminderService.poUlozeniDavky(
        prefs,
        typ: typ,
        pero: pero,
        cas: cas,
        jednotky: 10,
        gateway: gw,
        now: ted ?? cas.add(const Duration(minutes: 1)),
      );

  group('B11 bod 1 — zrušení dnešní připomínky po zápisu dávky', () {
    test('dávka long 21:30 ⇒ dnešní výskyt zrušen, zítřejší nasazen '
        '(budík i smyčka mlčí)_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);

      expect(await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30)), isTrue);

      // OS budík: primární ID přenasazené na ZÍTRA (dnešní nahrazen).
      expect(gw.scheduled[s], zitra);
      expect(gw.scheduled.values, isNot(contains(pripominka)));
      expect(gw.scheduled, hasLength(7), reason: 'týden dopředu od zítřka');
      expect(
        InsulinDoseReminderService.nextFireAt(
          prefs,
          DateTime(2026, 10, 2, 21, 40),
        ),
        zitra,
      );
      expect(
        InsulinDoseReminderService.dnesniZrusena(
          prefs,
          DateTime(2026, 10, 2, 21, 40),
        ),
        isTrue,
      );

      // Smyčka (pojistka) ve 22:05 ⇒ ⛔ nic nedoručí.
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 10, 2, 22, 5),
      );
      expect(gw.shown, isEmpty);

      // Zítra už zrušení neplatí ⇒ smyčka v 22:05 doručí (bez budíku).
      gw.scheduled.clear();
      await ExactAlarmScheduler.setArmed(prefs, s, null);
      await ExactAlarmScheduler.setArmedSeries(
        prefs,
        s,
        <int, ArmedOccurrence>{},
      );
      expect(
        InsulinDoseReminderService.dnesniZrusena(
          prefs,
          DateTime(2026, 10, 3, 21, 0),
        ),
        isFalse,
      );
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: _FakeGateway(canSchedule: false),
        now: DateTime(2026, 10, 3, 22, 5),
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(DateTime(2026, 10, 3)),
        reason: 'zítřejší připomínka přišla',
      );
    });

    test('záznam zrušení nese den, čas a velikost dávky_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30));
      final z = InsulinDoseReminderService.dnesniZruseni(
        prefs,
        DateTime(2026, 10, 2, 21, 40),
      );
      expect(z, isNotNull);
      expect(z!.den, '2026-10-2');
      expect(z.casDavky, DateTime(2026, 10, 2, 21, 30));
      expect(z.jednotky, 10);
      expect(z.hodina, 22);
      expect(z.minuta, 0);
    });

    test('dávka long 18:30 (3,5 h před, mimo okno) ⇒ nezrušeno_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(
        await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 18, 30)),
        isFalse,
      );
      expect(gw.scheduled[s], pripominka);
      expect(prefs.getString(InsulinDoseReminderService.kZrusenoDnes), isNull);
    });

    test('hrana okna: 19:00 (přesně −3 h) ruší, 18:59 ne_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(
        InsulinDoseReminderService.rusiDnesniPripominku(
          prefs,
          typ: 'long',
          cas: DateTime(2026, 10, 2, 18, 59),
          now: DateTime(2026, 10, 2, 19, 0),
        ),
        isFalse,
      );
      expect(
        InsulinDoseReminderService.rusiDnesniPripominku(
          prefs,
          typ: 'long',
          cas: DateTime(2026, 10, 2, 19, 0),
          now: DateTime(2026, 10, 2, 19, 1),
        ),
        isTrue,
      );
    });

    test('dávka rapid 21:00 při připomínce long ⇒ nezrušeno_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(
        await zapis(
          prefs,
          gw,
          cas: DateTime(2026, 10, 2, 21, 0),
          typ: 'rapid',
        ),
        isFalse,
      );
      expect(gw.scheduled[s], pripominka);
    });

    test('jiné pero při nastaveném peru ⇒ nezrušeno; stejné pero ⇒ '
        'zrušeno_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw, pero: 'PERO-A');
      expect(
        await zapis(
          prefs,
          gw,
          cas: DateTime(2026, 10, 2, 21, 30),
          pero: 'PERO-B',
        ),
        isFalse,
      );
      // Ruční zápis pero nemá ⇒ při nastaveném peru nezruší.
      expect(
        await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30)),
        isFalse,
      );
      expect(gw.scheduled[s], pripominka);
      expect(
        await zapis(
          prefs,
          gw,
          cas: DateTime(2026, 10, 2, 21, 31),
          pero: 'PERO-A',
        ),
        isTrue,
      );
      expect(gw.scheduled[s], zitra);
    });

    test('dávka po čase připomínky (22:10) ⇒ nic se neruší (dnešní už '
        'proběhla)_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(
        await zapis(
          prefs,
          gw,
          cas: DateTime(2026, 10, 2, 22, 10),
          ted: DateTime(2026, 10, 2, 22, 12),
        ),
        isFalse,
      );
      expect(prefs.getString(InsulinDoseReminderService.kZrusenoDnes), isNull);
    });

    test('dávka 21:30 zapsaná (synchronizovaná) až ve 22:30 ⇒ nic se neruší, '
        'připomínka už byla_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(
        await zapis(
          prefs,
          gw,
          cas: DateTime(2026, 10, 2, 21, 30),
          ted: DateTime(2026, 10, 2, 22, 30),
        ),
        isFalse,
      );
    });

    test('vypnutá připomínka ⇒ nic_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      await prefs.setBool(InsulinDoseReminderService.kEnabled, false);
      expect(
        await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30)),
        isFalse,
      );
    });

    test('změna času připomínky po zrušení ⇒ zrušení neplatí (připomínka '
        'přijde)_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30));
      await prefs.setInt(InsulinDoseReminderService.kHour, 23);
      expect(
        InsulinDoseReminderService.dnesniZrusena(
          prefs,
          DateTime(2026, 10, 2, 21, 40),
        ),
        isFalse,
      );
    });

    test('budík na zítřek se nenasadil (bez oprávnění) ⇒ dnešní budík se i '
        'tak zruší_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      gw.canSchedule = false;
      expect(await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30)), isTrue);
      expect(gw.scheduled[s], isNull);
      expect(gw.cancelled, contains(s));
    });
  });

  group('B11 bod 2 — text bez příkazu', () {
    test('text neobsahuje „Aplikuj", specVersion změněn ⇒ přenasazení_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      final spec = InsulinDoseReminderService.buildSpec(prefs);
      expect(spec.title, '💉 Připomínka: 10 U pomalého inzulinu');
      // 🟡 U4 (11. 10. 2026): text vyká (rozhodnutí majitele 8. 10.) —
      // smysl beze změny (bez příkazu, bez tvrzení o zápisu).
      expect(
        spec.body,
        'Pokud jste si dnešní dávku už píchli, nic dalšího nepíchejte '
        '— jen ji zapište nebo naskenujte pero. Pokud ne, je čas.',
      );
      expect(spec.title, isNot(contains('Aplikuj')));
      expect(spec.body, isNot(contains('Aplikuj')));
      expect(
        InsulinDoseReminderService.specVersion,
        isNot('k34-bez-tlacitek-1'),
      );

      // Budíky nasazené starým buildem (otisk se starou verzí obsahu) ⇒
      // přenasadí se celá série s novým textem.
      final stary = InsulinDoseReminderService.contentFingerprint(prefs)
          .replaceFirst(
        InsulinDoseReminderService.specVersion,
        'k34-bez-tlacitek-1',
      );
      await prefs.setString(InsulinDoseReminderService.kArmedFingerprint, stary);
      gw.scheduledSpecs.clear();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 10, 2, 18, 5),
      );
      expect(gw.scheduledSpecs, hasLength(7));
      for (final sp in gw.scheduledSpecs.values) {
        expect(sp.body, isNot(contains('Aplikuj')));
      }
    });

    test('rychlý inzulin + překlady en / sk (B36)_2026_10_02', () {
      expect(
        InsulinDoseReminderService.textPripominky(jednotky: 7.5, typ: 'rapid')
            .title,
        '💉 Připomínka: 7,5 U rychlého inzulinu',
      );
      final en = InsulinDoseReminderService.textPripominky(
        jednotky: 7.5,
        typ: 'long',
        jazyk: 'en',
      );
      expect(en.title, '💉 Reminder: 7.5 U of long-acting insulin');
      expect(en.body, contains('do not inject anything more'));
      final sk = InsulinDoseReminderService.textPripominky(
        jednotky: 10,
        typ: 'long',
        jazyk: 'sk',
      );
      expect(sk.title, '💉 Pripomienka: 10 U pomalého inzulínu');
      expect(sk.body, contains('nič ďalšie nepichaj'));
    });
  });

  group('B11 bod 3 — hlavní obrazovka', () {
    testWidgets('hlavní obrazovka ukáže řádek o zrušení_2026_10_02',
        (tester) async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30));

      // Appka běží česky — bez `locale` by testovací MaterialApp měla
      // výchozí angličtinu a řádek by se (správně) vykreslil anglicky.
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: PripominkaDavkyZrusenaRadek(
              nyni: () => DateTime(2026, 10, 2, 21, 45),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump();

      expect(
        find.text(
          '✔ Dávka 10 U zapsána v 21:30 — dnešní připomínka (22:00) zrušena.',
        ),
        findsOneWidget,
      );
    });

    testWidgets('bez zrušení / druhý den ⇒ řádek není_2026_10_02',
        (tester) async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30));

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: PripominkaDavkyZrusenaRadek(
              nyni: () => DateTime(2026, 10, 3, 8, 0),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump();

      expect(find.byKey(const Key('b11_pripominka_zrusena_text')), findsNothing);
    });

    test('text řádku en / sk (B36)_2026_10_02', () {
      final z = ZruseniPripominky(
        den: '2026-10-2',
        casDavky: DateTime(2026, 10, 2, 21, 30),
        jednotky: 10,
        hodina: 22,
        minuta: 0,
        typ: 'long',
      );
      expect(
        InsulinDoseReminderService.textZruseni(z, jazyk: 'en'),
        '✔ Dose 10 U logged at 21:30 — today\'s reminder (22:00) cancelled.',
      );
      expect(
        InsulinDoseReminderService.textZruseni(z, jazyk: 'sk'),
        '✔ Dávka 10 U zapísaná o 21:30 — dnešná pripomienka (22:00) zrušená.',
      );
    });
  });
}

/// Fake nad [NotificationGateway] (plugin sám podědit nejde).
class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true});

  bool canSchedule;

  final List<int> shown = <int>[];
  final List<int> cancelled = <int>[];
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final Map<int, NotificationSpec> scheduledSpecs = <int, NotificationSpec>{};

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    shown.add(id);
  }

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    if (!canSchedule) return false;
    scheduled[id] = fireAt;
    scheduledSpecs[id] = spec;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    cancelled.add(id);
    scheduled.remove(id);
    scheduledSpecs.remove(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
