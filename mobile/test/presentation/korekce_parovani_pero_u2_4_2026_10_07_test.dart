// ⭐ U2-4 (7. 10. 2026; rozhodnutí majitele 4. 10. 2026) — „Dám si korekci
// X U" nemá otevírat ruční zápis.
//
// Pravidla: stránka se zavře + „Zapamatováno … Zrušit"; token s druhem
// `korekce`; párování JEN pro korekce podle ČASU DÁVKY V PERU v okně
// [ťuknutí − 2 min; ťuknutí + 10 min] (ne času skenu ⇒ i pozdní sken);
// jen PRVNÍ píchnutí v okně; do „skutečně podáno" jen přiřazená dávka;
// ⛔ starší dávka (oběd) ze stejného skenu se ke korekci nepřilepí;
// (c) přepnutí účtu token smaže. ⛔ Token jídel beze změny (pojistka).
//
// DNES SPADNE → PO OPRAVĚ PROJDE: stránka po „Dám si" otevře
// `insulin-entry` (ruční zápis) a ⛔ žádnou hlášku neukáže; token nemá druh
// ani okno (`core/services/korekce_token.dart` neexistuje), sken by token
// dal NEJNOVĚJŠÍ nové dávce skenu (i obědu před ťuknutím) a do „skutečně
// podáno" poslal SOUČET skenu; přepnutí účtu `pending_bolus_suggestion_*`
// nemazalo.
//
// Spouští se jen přes `scripts\gb.ps1 mobil`.
import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/korekce_token.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/korekce/korekce_page.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart';

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

class _TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      data[key];

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Brana implements NotificationGateway {
  @override
  Future<void> cancel(int id) async {}

  @override
  Future<void> show(int id, NotificationSpec spec) async {}

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async =>
      false;

  @override
  Future<Set<int>?> pendingAlarmIds() async => <int>{};

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Odpověď `/korekce` v tvaru backendu (jako test B10): 0,7 U, id 999.
Map<String, dynamic> _korekceJson() {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 999,
    'druh': 'korekce',
    'stav': 'davka',
    'suggested_dose': 0.7,
    'message': null,
    'reason': null,
    'vysvetleni': null,
    'no_more_insulin_needed': false,
    'eat_carbs_instead': false,
    'iob_strop': null,
    'breakdown': <String, dynamic>{
      'correction': 2.2,
      'correction_bez_g9': 2.2,
      'iob_adjustment': -1.5,
      'trend_adjustment': 0.0,
      'vypocet': 0.7,
      'guardrails_applied': <String>[],
      'target_cgm': 5.8,
      'isf': 1.0,
      'iob_total': 1.5,
    },
    'cgm_stale': false,
    'dose_limited': <String, dynamic>{
      'limited': false,
      'adjusted': false,
      'warned': false,
      'changed': false,
      'severity': 'none',
      'events': <dynamic>[],
      'message': null,
    },
    'iob_authority_uncertain': false,
    'iob_authority_reason': null,
    'server_ledger_behind': false,
    'confidence': 'high',
    'warnings': <String>[],
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 5)).toIso8601String(),
    'upozorneni_korekce': <Map<String, dynamic>>[],
    'na_pero': <String, dynamic>{'krok_u': 1.0, 'navrh': null},
  };
}

/// Čas ťuknutí „Dám si" v modelové situaci.
final DateTime _t = DateTime(2026, 10, 7, 14);

KorekceToken get _token => KorekceToken(suggestionId: 999, tuknuti: _t);

/// Dávka z pera [min] minut po ťuknutí.
InsulinDose _davka(double min, double u, String klic, {String typ = 'rapid'}) =>
    InsulinDose(
      amount: u,
      insulinType: typ,
      insulinName: 'Fiasp',
      timestamp: _t.add(Duration(seconds: (min * 60).round())),
      source: 'novopen6',
      penSerial: 'PEN-1',
      idempotencyKey: klic,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ════════════════════════════════════════════ párování po skenu pera ═══
  group('U2-4: korekce ↔ dávka z pera (okno −2/+10 min)', () {
    late AppDatabase db;
    late InsulinDoseDao dao;
    late SharedPreferences prefs;
    late List<(int, double)> odeslano;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      prefs = await SharedPreferences.getInstance();
      await KorekceToken.ulozit(prefs, suggestionId: 999, tuknuti: _t);
      db = AppDatabase.forTesting(NativeDatabase.memory());
      dao = db.insulinDoseDao;
      odeslano = <(int, double)>[];
    });

    tearDown(() async => db.close());

    /// Sken jako v `pen_scan_helper.dart`: import BEZ tokenu (korekce se
    /// páruje až po importu), pak přiřazení.
    Future<KorekcePrirazeni> sken(
      List<InsulinDose> davky, {
      required DateTime ted,
      Set<String> prostriky = const <String>{},
    }) async {
      final token = KorekceToken.nacti(prefs);
      expect(token, isNotNull, reason: 'token korekce musí ležet v prefs');
      final imported = await importPenScanDoses(
        dao: dao,
        doses: davky,
        userId: 1,
      );
      final r = await priraditKorekciPoSkenu(
        prefs: prefs,
        token: token!,
        dao: dao,
        noveDavky: imported.inserted,
        prostrikKlice: prostriky,
        potvrdit: (sid, u) async => odeslano.add((sid, u)),
        ted: ted,
      );
      await Future<void>.delayed(Duration.zero);
      return r;
    }

    Future<int?> odkaz(String klic) async =>
        (await dao.findByIdempotencyKey(klic))?.bolusSuggestionId;

    test('dávka z pera za 5 min ⇒ přiřazena_2026_10_07', () async {
      final r = await sken(
        [_davka(5, 2, 'k5')],
        ted: _t.add(const Duration(minutes: 6)),
      );
      expect(r.stav, KorekcePrirazeniStav.prirazeno);
      expect(await odkaz('k5'), 999);
      expect(odeslano, [(999, 2.0)]);
      expect(KorekceToken.nacti(prefs), isNull, reason: 'token spotřebován');
      expect(prefs.getInt(PendingNavrhKlice.id), isNull);
    });

    test('dávka za 12 min ⇒ ne (okno skončilo, token smazán)_2026_10_07',
        () async {
      final r = await sken(
        [_davka(12, 2, 'k12')],
        ted: _t.add(const Duration(minutes: 13)),
      );
      expect(r.stav, KorekcePrirazeniStav.oknoProslo);
      expect(await odkaz('k12'), isNull);
      expect(odeslano, isEmpty);
      expect(prefs.getInt(PendingNavrhKlice.id), isNull);
    });

    test('dávka −1 min (hodiny pera) ⇒ přiřazena_2026_10_07', () async {
      final r = await sken(
        [_davka(-1, 3, 'km1')],
        ted: _t.add(const Duration(minutes: 1)),
      );
      expect(r.stav, KorekcePrirazeniStav.prirazeno);
      expect(await odkaz('km1'), 999);
      expect(odeslano, [(999, 3.0)]);
    });

    test('−3 min ⇒ ne, okno ještě běží ⇒ token zůstává_2026_10_07', () async {
      final r = await sken(
        [_davka(-3, 3, 'km3')],
        ted: _t.add(const Duration(minutes: 1)),
      );
      expect(r.stav, KorekcePrirazeniStav.cekame);
      expect(await odkaz('km3'), isNull);
      expect(KorekceToken.nacti(prefs)?.suggestionId, 999);
    });

    test(
        'dvě dávky v okně ⇒ jen PRVNÍ; „skutečně podáno" = jen ona, '
        '⛔ ne součet_2026_10_07', () async {
      final r = await sken(
        [_davka(3, 2, 'k3'), _davka(7, 3, 'k7')],
        ted: _t.add(const Duration(minutes: 8)),
      );
      expect(r.davka?.idempotencyKey, 'k3');
      expect(await odkaz('k3'), 999);
      expect(await odkaz('k7'), isNull, reason: 'druhá dávka samostatná');
      expect(odeslano, [(999, 2.0)], reason: '⛔ ne 5 U (součet skenu)');
    });

    test(
        'pozdní sken (20 min po ťuknutí), dávka v okně ⇒ přiřazena'
        '_2026_10_07', () async {
      final r = await sken(
        [_davka(4, 2, 'k4')],
        ted: _t.add(const Duration(minutes: 20)),
      );
      expect(r.stav, KorekcePrirazeniStav.prirazeno);
      expect(await odkaz('k4'), 999);
    });

    test(
        'starší dávka (oběd) ze stejného skenu ⇒ ⛔ nepřiřadí se, '
        'korekce ano_2026_10_07', () async {
      await sken(
        [_davka(-90, 6, 'obed'), _davka(4, 2, 'k4')],
        ted: _t.add(const Duration(minutes: 5)),
      );
      expect(await odkaz('obed'), isNull);
      expect(await odkaz('k4'), 999);
      expect(odeslano, [(999, 2.0)]);
    });

    test(
        'sken jen s obědem (korekce ještě nepíchnutá) ⇒ ⛔ oběd nic, '
        'token čeká_2026_10_07', () async {
      final r = await sken(
        [_davka(-90, 6, 'obed')],
        ted: _t.add(const Duration(minutes: 2)),
      );
      expect(r.stav, KorekcePrirazeniStav.cekame);
      expect(await odkaz('obed'), isNull);
      expect(odeslano, isEmpty);
      expect(KorekceToken.nacti(prefs)?.suggestionId, 999);
    });

    test('prostřik v okně se nepočítá jako píchnutí_2026_10_07', () async {
      await sken(
        [_davka(1, 2, 'prostrik'), _davka(2, 4, 'k2')],
        ted: _t.add(const Duration(minutes: 3)),
        prostriky: {'prostrik'},
      );
      expect(await odkaz('prostrik'), isNull);
      expect(await odkaz('k2'), 999);
      expect(odeslano, [(999, 4.0)]);
    });

    test('„Zrušit" ⇒ token pryč ⇒ sken nic nepřiřadí_2026_10_07', () async {
      expect(await KorekceToken.zrusit(prefs, 999), isTrue);
      expect(KorekceToken.nacti(prefs), isNull);
      for (final k in PendingNavrhKlice.vsechny) {
        expect(prefs.containsKey(k), isFalse, reason: k);
      }
      // Sken jako v pen_scan_helper: bez tokenu korekce se nic nevolá a
      // import bez id nic nepřiřadí.
      await importPenScanDoses(
        dao: dao,
        doses: [_davka(3, 2, 'k3')],
        userId: 1,
      );
      expect(await odkaz('k3'), isNull);
    });
  });

  // ═════════════════════════════════════════ pojistka: token JÍDLA ═══
  group('U2-4 pojistka: token jídla beze změny', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('token jídla (jen id + ts) není korekce_2026_10_07', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'pending_bolus_suggestion_id': 77,
        'pending_bolus_suggestion_ts': DateTime.now().millisecondsSinceEpoch,
      });
      final prefs = await SharedPreferences.getInstance();
      expect(KorekceToken.nacti(prefs), isNull);
    });

    test(
        'karta k jídlu přepíše id po korekci ⇒ token jídla; „Zrušit" '
        'korekce ho ⛔ nesmaže_2026_10_07', () async {
      final prefs = await SharedPreferences.getInstance();
      await KorekceToken.ulozit(prefs, suggestionId: 999, tuknuti: _t);
      // Přesně to, co zapisuje `MealInsightCard.potvrditNavrh` (beze změny).
      await prefs.setInt('pending_bolus_suggestion_id', 77);
      await prefs.setInt(
        'pending_bolus_suggestion_ts',
        DateTime.now().millisecondsSinceEpoch,
      );
      expect(KorekceToken.nacti(prefs), isNull);
      expect(await KorekceToken.zrusit(prefs, 999), isFalse);
      expect(prefs.getInt('pending_bolus_suggestion_id'), 77);
      expect(prefs.getInt('pending_bolus_suggestion_ts'), isNotNull);
    });

    test(
        'F1 import s id jídla: dál NEJNOVĚJŠÍ nová rychlá dávka skenu'
        '_2026_10_07', () async {
      final db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      await importPenScanDoses(
        dao: db.insulinDoseDao,
        doses: [_davka(-20, 2, 'starsi'), _davka(5, 6, 'novejsi')],
        userId: 1,
        pendingSuggestionId: 77,
      );
      final dao = db.insulinDoseDao;
      expect((await dao.findByIdempotencyKey('novejsi'))?.bolusSuggestionId, 77);
      expect((await dao.findByIdempotencyKey('starsi'))?.bolusSuggestionId,
          isNull,);
    });
  });

  // ══════════════════════════════════════════ (c) přepnutí účtu ═══
  test('přepnutí účtu ⇒ pending_* (korekce) smazán_2026_10_07', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    final prefs = await SharedPreferences.getInstance();
    await KorekceToken.ulozit(prefs, suggestionId: 999, tuknuti: _t);
    expect(KorekceToken.nacti(prefs), isNotNull);
    final brana = _Brana();
    PizzaEffectReminderService.gatewayOverride = brana;
    addTearDown(() => PizzaEffectReminderService.gatewayOverride = null);
    await AccountSwitchCleanup.smazOsobniNastaveni(
      trezor: _TrezorVPameti(),
      brana: brana,
      prefsInstance: prefs,
    );
    for (final k in PendingNavrhKlice.vsechny) {
      expect(prefs.containsKey(k), isFalse, reason: k);
    }
  });

  test('okno: hranice −2 min a +10 min včetně_2026_10_07', () {
    final t = _token;
    expect(t.vOkne(_t.subtract(const Duration(minutes: 2))), isTrue);
    expect(t.vOkne(_t.add(const Duration(minutes: 10))), isTrue);
    expect(
      t.vOkne(_t.subtract(const Duration(minutes: 2, seconds: 1))),
      isFalse,
    );
    expect(t.vOkne(_t.add(const Duration(minutes: 10, seconds: 1))), isFalse);
  });

  // ═══════════════════════════════════════════ stránka korekce ═══
  group('U2-4: „Dám si" ⇒ zavřít + „Zapamatováno … Zrušit"', () {
    late AppDatabase db;
    late _MockBolusApi api;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = _MockBolusApi();
      when(
        () => api.korekce(
          currentCgm: any(named: 'currentCgm'),
          currentIob: any(named: 'currentIob'),
          currentTrend: any(named: 'currentTrend'),
          currentTrendRate: any(named: 'currentTrendRate'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          cgmFresh: any(named: 'cgmFresh'),
          clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
          clientDoseCount5h: any(named: 'clientDoseCount5h'),
          clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          penStepU: any(named: 'penStepU'),
        ),
      ).thenAnswer((_) async => KorekceOdpoved.fromJson(_korekceJson()));
      when(
        () => api.confirmSuggestion(
          suggestionId: any(named: 'suggestionId'),
          actualDose: any(named: 'actualDose'),
          mealEventId: any(named: 'mealEventId'),
          currentCgm: any(named: 'currentCgm'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          currentIob: any(named: 'currentIob'),
        ),
      ).thenAnswer((_) async {});
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-1',
          userId: 1,
          value: 8.0,
          timestamp: now.subtract(const Duration(minutes: 2)),
          source: 'dexcom_share',
          isCalibration: const Value(false),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> dobeh(WidgetTester tester) async {
      for (var i = 0; i < 6; i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 30)),
        );
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    testWidgets(
        'ťuknutí ⇒ stránka se zavře, hláška „Zapamatováno", ⛔ ruční zápis; '
        '„Zrušit" ⇒ token pryč_2026_10_07', (tester) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(cubit.loadKorekce);
      final router = GoRouter(
        routes: [
          GoRoute(
            path: '/',
            builder: (_, __) => const Scaffold(body: Text('domov')),
            routes: [
              GoRoute(
                path: 'korekce',
                name: kKorekceRoute,
                builder: (_, __) => Scaffold(
                  body: BlocProvider<BolusCalculatorCubit>.value(
                    value: cubit,
                    child: const KorekceObsah(),
                  ),
                ),
              ),
            ],
          ),
          GoRoute(
            path: '/insulin-entry',
            name: 'insulin-entry',
            builder: (_, __) => const Scaffold(body: Text('rucni zapis')),
          ),
        ],
      );
      addTearDown(router.dispose);
      await tester.pumpWidget(
        MaterialApp.router(
          routerConfig: router,
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
        ),
      );
      unawaited(router.pushNamed(kKorekceRoute));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));

      final tlacitko = find.byKey(const Key('korekce_prijmout'));
      expect(tlacitko, findsOneWidget);
      await tester.ensureVisible(tlacitko);
      await tester.pump();
      await tester.tap(tlacitko);
      await dobeh(tester);

      expect(find.text('rucni zapis'), findsNothing,
          reason: '⛔ ruční zápis se neotevírá',);
      expect(find.text('domov'), findsOneWidget, reason: 'stránka zavřená');
      expect(find.byKey(const Key('korekce_zapamatovano')), findsOneWidget);
      expect(find.textContaining('Zapamatováno'), findsOneWidget);

      final prefs = await SharedPreferences.getInstance();
      final token = KorekceToken.nacti(prefs);
      expect(token?.suggestionId, 999);
      expect(prefs.getString(PendingNavrhKlice.druh), kDruhKorekce);

      await tester.tap(find.byKey(const Key('korekce_zapamatovano_zrusit')));
      await dobeh(tester);
      expect(KorekceToken.nacti(prefs), isNull);
      expect(prefs.getInt(PendingNavrhKlice.id), isNull);

      await tester.runAsync(cubit.close);
    });
  });
}
