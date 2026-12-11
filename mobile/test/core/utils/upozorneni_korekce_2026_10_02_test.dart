// ⭐ B9 (medicínský audit 2026-10): upozornění při korekci — N1, N2, N3.
//
// Dnes (před B9) spadne: `lib/core/utils/upozorneni_korekce.dart`, box
// `UpozorneniKorekceBox` ani vstupy na dashboardu neexistují. Po B9 projde.
//
// ⭐ Pravidlo 0.8 (server i mobil počítají totéž): podmínky se ověřují proti
// SPOLEČNÉMU fixture `backend/tests/fixtures/upozorneni_korekce_2026_10_02.json`
// — tentýž soubor čte `backend/tests/test_upozorneni_korekce_2026_10_02.py`.
// Testy se spouštějí z `mobile/` ⇒ cesta `../backend/...`.

import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/upozorneni_korekce.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart';

const _fixture = '../backend/tests/fixtures/upozorneni_korekce_2026_10_02.json';

DateTime? _dt(Object? s) => s == null ? null : DateTime.parse(s as String);

double? _num(Object? v) => v == null ? null : (v as num).toDouble();

UpozorneniKorekce _ocekavane(Map<String, dynamic> o) {
  final kod = switch (o['kod']) {
    'N1' => UpozorneniKorekceKod.n1,
    'N2' => UpozorneniKorekceKod.n2,
    _ => UpozorneniKorekceKod.n3,
  };
  return UpozorneniKorekce(
    kod,
    jidloV: _dt(o['jidlo_v']),
    iobU: _num(o['iob_u']),
  );
}

MealEventEntity _jidlo(DateTime t, {bool smazane = false}) => MealEventEntity(
      localId: 1,
      localUuid: 'jidlo-${t.millisecondsSinceEpoch}',
      userId: 1,
      mealId: 1,
      mealNameSnapshot: 'Oběd',
      portionValue: 1,
      portionUnit: 'porce',
      eventTime: t,
      isDeleted: smazane,
      syncStatus: 'synced',
      createdAtLocal: t,
      updatedAtLocal: t,
    );

GlucoseReadingRow _row(String source, double value, DateTime ts) =>
    GlucoseReadingRow(
      localId: 0,
      localUuid: '$source-${ts.millisecondsSinceEpoch}',
      userId: 1,
      value: value,
      timestamp: ts,
      source: source,
      isCalibration: false,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: ts,
      updatedAtLocal: ts,
    );

void main() {
  group('⭐ B9 shoda se serverem (společný fixture)', () {
    final data = jsonDecode(File(_fixture).readAsStringSync())
        as Map<String, dynamic>;
    final now = DateTime.parse(data['now'] as String);
    for (final p in (data['pripady'] as List).cast<Map<String, dynamic>>()) {
      test('${p['nazev']} _2026_10_02', () {
        final vysledek = upozorneniKorekce(
          cgm: _num(p['cgm']),
          korekcniCil: _num(p['korekcni_cil']),
          rychlost: _num(p['rychlost']),
          posledniJidlo: _dt(p['posledni_jidlo']),
          iob: _num(p['iob']),
          now: now,
        );
        final ocekavano = (p['ocekavano'] as List)
            .cast<Map<String, dynamic>>()
            .map(_ocekavane)
            .toList();
        expect(vysledek, ocekavano);
      });
    }
  });

  group('⭐ B9 vstupy', () {
    test('korekční cíl z profilu, jinak střed rozmezí _2026_10_02', () {
      expect(
        korekcniCilProUpozorneni(
          korekcniCilProfil: 5.8,
          targetLow: 3.8,
          targetHigh: 7.8,
        ),
        5.8,
      );
      expect(
        korekcniCilProUpozorneni(
          korekcniCilProfil: null,
          targetLow: 3.8,
          targetHigh: 7.8,
        ),
        5.8,
      );
      expect(
        korekcniCilProUpozorneni(
          korekcniCilProfil: null,
          targetLow: 3.9,
          targetHigh: 10.0,
        ),
        7.0,
      );
    });

    test('poslední jídlo do teď (budoucí se nebere) _2026_10_02', () {
      final now = DateTime.utc(2026, 10, 2, 12);
      expect(
        posledniJidloDo(
          [
            DateTime.utc(2026, 10, 2, 9),
            DateTime.utc(2026, 10, 2, 11),
            DateTime.utc(2026, 10, 2, 12, 30),
          ],
          now,
        ),
        DateTime.utc(2026, 10, 2, 11),
      );
      expect(posledniJidloDo(const <DateTime>[], now), isNull);
    });

    test('odpověď /suggest: pole upozorneni_korekce se načte _2026_10_02', () {
      final r = BolusSuggestionResponse.fromJson(<String, dynamic>{
        'confidence': 'high',
        'midi_count': 0,
        'warnings': <String>[],
        'upozorneni_korekce': <Object>[
          {'kod': 'N2', 'text': 'x'},
          {'kod': 'N1', 'text': 'x', 'jidlo_v': '2026-10-02T11:00:00+00:00'},
          {'kod': 'N3', 'text': 'x', 'iob_u': 1.2},
          {'kod': 'N9', 'text': 'neznámý kód se přeskočí'},
          'nesmysl',
        ],
      });
      expect(r.upozorneniKorekce.map((u) => u.kodText), ['N2', 'N1', 'N3']);
      expect(r.upozorneniKorekce[2].iobU, 1.2);
      // Starší server pole neposílá ⇒ prázdný seznam.
      final stary = BolusSuggestionResponse.fromJson(<String, dynamic>{
        'confidence': 'high',
        'midi_count': 0,
        'warnings': <String>[],
      });
      expect(stary.upozorneniKorekce, isEmpty);
    });

    test(
        'rychlost N2 = trendRateForAlarm nad řadou VYBRANÉHO senzoru '
        '_2026_10_02', () {
      final t0 = DateTime.utc(2026, 10, 2, 12);
      final rows = <GlucoseReadingRow>[
        // Libre: klesá 0,05 mmol/l/min (vzestupně podle času jako z DAO)
        for (var i = 9; i >= 0; i--)
          _row('libre_api', 9.0 + 0.05 * i, t0.subtract(Duration(minutes: i))),
        // Dexcom: stoupá — ⛔ nesmí se smíchat
        for (var i = 9; i >= 0; i--)
          _row('dexcom_share', 9.0 - 0.1 * i, t0.subtract(Duration(minutes: i))),
      ];
      final libre = DashboardBloc.rychlostProUpozorneniKorekce(
        rows,
        zvolenyZdroj: 'libre_api',
      );
      expect(libre, isNotNull);
      expect(libre!, closeTo(-0.05, 0.005));
      final dexcom = DashboardBloc.rychlostProUpozorneniKorekce(
        rows,
        zvolenyZdroj: 'dexcom_share',
      );
      expect(dexcom!, greaterThan(0));
      expect(
        DashboardBloc.rychlostProUpozorneniKorekce(rows, zvolenyZdroj: null),
        isNull,
      );
    });
  });

  group('⭐ B9 hlavní obrazovka', () {
    final now = DateTime.now();
    DashboardState stav({
      double cgm = 9.0,
      bool stara = false,
      double iob = 0.0,
      double? rychlost,
      List<MealEventEntity> jidla = const [],
    }) =>
        DashboardState(
          currentGlucose: GlucoseReading(
            timestamp: now.subtract(Duration(minutes: stara ? 40 : 2)),
            value: cgm,
          ),
          isDataStale: stara,
          targetLow: 3.8,
          targetHigh: 7.8,
          korekcniCilProfil: 5.8,
          iob: iob,
          rychlostProUpozorneni: rychlost,
          recentMeals: jidla,
        );

    test('aktivní inzulin 0,6 U nad cílem ⇒ N3 _2026_10_02', () {
      final u = upozorneniKorekceProDashboard(stav(iob: 0.6), now);
      expect(u.map((x) => x.kodText), ['N3']);
    });

    test('pod korekčním cílem ani při poklesu nic _2026_10_02', () {
      final u = upozorneniKorekceProDashboard(
        stav(cgm: 5.5, iob: 2, rychlost: -0.1),
        now,
      );
      expect(u, isEmpty);
    });

    test('stará glykémie ⇒ nic (korekce se neposuzuje) _2026_10_02', () {
      final u = upozorneniKorekceProDashboard(
        stav(stara: true, iob: 2, rychlost: -0.1),
        now,
      );
      expect(u, isEmpty);
    });

    test('smazané jídlo se nebere _2026_10_02', () {
      final pred1h = now.subtract(const Duration(hours: 1));
      expect(
        upozorneniKorekceProDashboard(
          stav(jidla: [_jidlo(pred1h, smazane: true)]),
          now,
        ),
        isEmpty,
      );
      expect(
        upozorneniKorekceProDashboard(stav(jidla: [_jidlo(pred1h)]), now)
            .map((x) => x.kodText),
        ['N1'],
      );
    });
  });

  group('⭐ B9 box', () {
    Widget appka(Widget child) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: child),
        );

    final jidloV = DateTime(2026, 10, 2, 12, 15);
    final n1n2 = <UpozorneniKorekce>[
      const UpozorneniKorekce(UpozorneniKorekceKod.n2),
      UpozorneniKorekce(UpozorneniKorekceKod.n1, jidloV: jidloV),
    ];

    tearDown(() => UserSettingsService.upozorneniKorekceZapnuto.value = true);

    testWidgets('N1 + N2 ⇒ jeden box, dva řádky _2026_10_02', (tester) async {
      UserSettingsService.upozorneniKorekceZapnuto.value = true;
      await tester.pumpWidget(appka(UpozorneniKorekceBox(upozorneni: n1n2)));
      expect(find.byKey(const Key('upozorneni_korekce_box')), findsOneWidget);
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      expect(
        find.text(
          '📉 Glykémie klesá. S korekcí počkejte, až se pokles zastaví.',
        ),
        findsOneWidget,
      );
      expect(
        find.text(
          '🍽️ Inzulin k jídlu ještě působí (jídlo v 12:15). Korekce teď '
          'častěji končí hypem — zvažte, jestli počkat.',
        ),
        findsOneWidget,
      );
    });

    testWidgets('vypnutý vypínač ⇒ nic _2026_10_02', (tester) async {
      UserSettingsService.upozorneniKorekceZapnuto.value = false;
      await tester.pumpWidget(appka(UpozorneniKorekceBox(upozorneni: n1n2)));
      expect(find.byKey(const Key('upozorneni_korekce_box')), findsNothing);
    });

    testWidgets('prázdný seznam ⇒ nic _2026_10_02', (tester) async {
      await tester.pumpWidget(
        appka(const UpozorneniKorekceBox(upozorneni: <UpozorneniKorekce>[])),
      );
      expect(find.byKey(const Key('upozorneni_korekce_box')), findsNothing);
    });

    test('N3 text s číslem (cs, en, sk) _2026_10_02', () {
      const n3 = [UpozorneniKorekce(UpozorneniKorekceKod.n3, iobU: 0.6)];
      expect(
        textyUpozorneniKorekce(lookupAppLocalizations(const Locale('cs')), n3),
        // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
        [
          '💉 Ještě vám působí 0,6 U inzulinu. Korekce se k němu přičte — '
              'započítejte ho.',
        ],
      );
      expect(
        textyUpozorneniKorekce(lookupAppLocalizations(const Locale('en')), n3)
            .single,
        contains('0.6 U of insulin'),
      );
      expect(
        textyUpozorneniKorekce(lookupAppLocalizations(const Locale('sk')), n3)
            .single,
        contains('0,6 U inzulínu'),
      );
    });
  });
}
