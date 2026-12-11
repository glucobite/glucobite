/// ════════════════════════════════════════════════════════════════════════
/// V2a-M4 (25. 9. 2026) — PROFIL, PRŮVODCE, PERA A NÁPLNĚ, RUČNÍ DÁVKA,
/// LIBRE HODNOTA.
///
/// Všechno jsou opravy VSTUPU do výpočtu dávky (OTAZKY Q2, majitel: A =
/// „schválit všechny řádky a–m"), ⛔ žádná změna vzorce:
///   M24  (Q2d)  nenačtený profil ⇒ „Zkusit znovu", Uložit nejde.
///   W01  (Q2k)  „Uloženo" jen pro přesně viditelnou hodnotu.
///   W02  (Q2l)  ICR/ISF bez načteného profilu ⇒ pravdivé „NEuloženo".
///   WST01(Q2m)  přepnutí jednotky cíle jen převede.
///   M26  (Q2e)  typ inzulinu jen z daného pera.
///   M37  (Q2g)  dvojí ťuknutí = 1 dávka; M40 poznámka se uloží.
///   MCG01(Q2h)  LLU: hodnota + čas z téže platné odpovědi.
///   M55 / M60   výměna náplně: dluh staré náplně pryč, zásoby až po Uložit.
///   P1 (INT01/NEW06, Q16 B)  průvodce: výběr člověka, údaje až po výběru.
///
/// PROČ BY TO NA KÓDU PŘED 25. 9. SPADLO — viz záznam
/// `docs/audit-realizace-2026-09-25/vlny/zaznamy/V2a-M4.md` (u každého testu).
///
///     cd mobile && flutter test test/presentation/profil_pera_vstupy_2026_09_25_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_pens_page.dart';
import 'package:mobile/presentation/pages/profile/profile_cubit.dart';
import 'package:mobile/presentation/pages/profile/profile_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/profile_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

import '../helpers/mock_user_settings_service.dart';

// ─── Mocky ────────────────────────────────────────────────────────────────

class _MockProfileRepository extends Mock implements ProfileRepository {}

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockInsulinDoseDao extends Mock implements InsulinDoseDao {}

class _MockSyncService extends Mock implements SyncService {}

class _MockCartridgeService extends Mock implements InsulinCartridgeService {}

class _MockReminder extends Mock implements InsulinCartridgeReminderService {}

class _MockSupplies extends Mock implements SuppliesRepository {}

/// Lokální DB glykémií na oko (jen to, co volá `fetchAndSaveHistory`).
class _FakeGlucoseDao extends Fake implements GlucoseReadingDao {
  final List<GlucoseReadingsTableCompanion> inserted =
      <GlucoseReadingsTableCompanion>[];

  @override
  Future<bool> existsByTimestamp(DateTime timestamp) async => inserted
      .any((c) => c.timestamp.value.isAtSameMomentAs(timestamp));

  @override
  Future<int> insertReading(GlucoseReadingsTableCompanion entry) async {
    inserted.add(entry);
    return inserted.length;
  }
}

// ─── Abbott (LibreLinkUp) na oko ──────────────────────────────────────────

typedef _Route = (int, Object?) Function(RequestOptions o);

class _FakeHttp implements HttpClientAdapter {
  _FakeHttp(this.route);

  final _Route route;
  final List<String> calls = <String>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    calls.add('${options.method} ${options.path}');
    final (status, body) = route(options);
    return ResponseBody.fromString(
      jsonEncode(body),
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Dio _dio(_FakeHttp http) {
  final dio = Dio(BaseOptions(baseUrl: 'https://api-eu.libreview.io'));
  dio.httpClientAdapter = http;
  return dio;
}

/// „Teď" zaokrouhlené na celé sekundy (Abbott posílá sekundy).
DateTime _ted() => DateTime.fromMillisecondsSinceEpoch(
      (DateTime.now().millisecondsSinceEpoch ~/ 1000) * 1000,
    );

Map<String, dynamic> _gm(double? mmol, DateTime ts) => <String, dynamic>{
      'GlucoseUnits': 0,
      'Value': mmol,
      // 18,0: jedna konstanta převodu (majitel 27. 10. 2026).
      'ValueInMgPerDl': mmol == null ? null : mmol * 18.0,
      // UTC ISO ⇒ parser vrátí absolutní okamžik (nezávisle na zóně stroje).
      'Timestamp': ts.toUtc().toIso8601String(),
      'TrendArrow': 3,
    };

Map<String, dynamic> _conn(String id, String first, double mmol, DateTime ts) =>
    <String, dynamic>{
      'patientId': id,
      'firstName': first,
      'lastName': 'Novák',
      'glucoseMeasurement': _gm(mmol, ts),
    };

final RegExp _graphRe = RegExp(r'/llu/connections/([^/]+)/graph');

_Route _abbott(
  List<Map<String, dynamic>> connections, {
  Map<String, dynamic>? graphMeasurement,
  List<Map<String, dynamic>> graphData = const <Map<String, dynamic>>[],
}) =>
    (RequestOptions o) {
      if (o.path.endsWith('/llu/auth/login')) {
        return (
          200,
          <String, dynamic>{
            'data': <String, dynamic>{
              'authTicket': <String, dynamic>{'token': 'tok'},
              'user': <String, dynamic>{'id': 'llu-user-1'},
            },
          },
        );
      }
      if (o.path.endsWith('/llu/connections')) {
        return (200, <String, dynamic>{'data': connections});
      }
      final m = _graphRe.firstMatch(o.path);
      if (m != null) {
        for (final c in connections) {
          if (c['patientId'] == m.group(1)) {
            return (
              200,
              <String, dynamic>{
                'data': <String, dynamic>{
                  'connection': <String, dynamic>{
                    'glucoseMeasurement':
                        graphMeasurement ?? c['glucoseMeasurement'],
                  },
                  'graphData': graphData,
                },
              },
            );
          }
        }
        return (404, <String, dynamic>{'message': 'not found'});
      }
      return (404, <String, dynamic>{});
    };

const String _email = 'pacient-a@example.test';
const String _ty = 'ty-0001';
const String _kamarad = 'kamarad-0002';

Widget _app(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final getIt = GetIt.instance;

  setUpAll(() {
    registerFallbackValue(<String, dynamic>{});
    registerFallbackValue(const InsulinDosesTableCompanion());
  });

  setUp(() async {
    await getIt.reset();
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  tearDown(() async => getIt.reset());

  // ═════════════════════════════════════════════════════════════════════
  // M24 (Q2d ✅): nenačtený profil ⇒ „Zkusit znovu", nic se nepřepíše.
  // Model: profil 4,2–8,0, ICR 9 (ručně), strop 120 g. Dnes by formulář
  // ukázal 3,9–10,0 / prázdné ICR / 500 g a Uložit to poslal na server
  // (korekce při 12 mmol/l a ISF 2: 2,95 U → 2,5 U, ICR 9 → auto).
  // ═════════════════════════════════════════════════════════════════════
  group('M24 — profil se nenačetl', () {
    final serverProfil = <String, dynamic>{
      'weight_kg': 80,
      'target_low': 4.2,
      'target_high': 8.0,
      'icr': 9.0,
      'carbs_max_g': 120,
    };

    test('⭐ cubit: GET selže ⇒ loadError, Uložit ⛔ nic neodešle', () async {
      final repo = _MockProfileRepository();
      when(() => repo.getProfile()).thenThrow(Exception('offline'));
      when(() => repo.updateProfile(any()))
          .thenAnswer((_) async => <String, dynamic>{});
      final cubit = ProfileCubit(repository: repo);
      addTearDown(cubit.close);

      await cubit.load();
      expect(cubit.state.status, ProfileStatus.loadError);
      expect(cubit.state.hasLoaded, isFalse);
      expect(cubit.state.canSave, isFalse);

      // Formulář s výchozími hodnotami by poslal přesně tohle:
      final ok = await cubit.save(<String, dynamic>{
        'target_low': 3.9,
        'target_high': 10.0,
        'icr': null,
        'carbs_max_g': 500,
      });
      expect(ok, isFalse);
      verifyNever(() => repo.updateProfile(any()));
    });

    test('chyba při ULOŽENÍ (po načtení) nechá formulář a jde zkusit znovu (E8)',
        () async {
      final repo = _MockProfileRepository();
      when(() => repo.getProfile()).thenAnswer((_) async => serverProfil);
      when(() => repo.updateProfile(any())).thenThrow(Exception('422'));
      final cubit = ProfileCubit(repository: repo);
      addTearDown(cubit.close);

      await cubit.load();
      final ok = await cubit.save(<String, dynamic>{'weight_kg': 81});
      expect(ok, isFalse);
      expect(cubit.state.status, ProfileStatus.error);
      // ⭐ ne loadError: rozdělaný formulář zůstává (stránka ho kreslí dál).
      expect(cubit.state.hasLoaded, isTrue);
      expect(cubit.state.canSave, isTrue);
    });

    testWidgets(
        '⭐ stránka: GET selže ⇒ místo formuláře „Zkusit znovu"; po úspěšném '
        'opakování formulář s daty serveru', (tester) async {
      final repo = _MockProfileRepository();
      var getOk = false;
      when(() => repo.getProfile()).thenAnswer((_) async {
        if (!getOk) throw Exception('offline');
        return serverProfil;
      });
      when(() => repo.updateProfile(any()))
          .thenAnswer((_) async => <String, dynamic>{});
      getIt.registerSingleton<ProfileRepository>(repo);

      await tester.pumpWidget(_app(const ProfilePage()));
      await tester.pumpAndSettle();

      expect(find.byType(ProfileLoadErrorView), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('profile_retry_button')),
          findsOneWidget,);
      // ⛔ žádný formulář s výchozími hodnotami, žádné Uložit.
      expect(find.byType(Form), findsNothing);
      expect(find.text('Uložit profil'), findsNothing);

      getOk = true;
      await tester.tap(find.byKey(const ValueKey<String>('profile_retry_button')));
      await tester.pumpAndSettle();

      expect(find.byType(ProfileLoadErrorView), findsNothing);
      expect(find.byType(Form), findsOneWidget);
      expect(find.text('80'), findsOneWidget, reason: 'váha ze serveru');
      verifyNever(() => repo.updateProfile(any()));

      await tester.pumpWidget(const SizedBox.shrink());
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // W01 / W02 — krok „Profil" v průvodci.
  // ═════════════════════════════════════════════════════════════════════
  group('W01 / W02 — průvodce: uložení ICR', () {
    late _MockProfileRepository profile;
    late List<Map<String, dynamic>> sent;

    setUp(() {
      profile = _MockProfileRepository();
      sent = <Map<String, dynamic>>[];
      getIt.registerSingleton<ProfileRepository>(profile);
    });

    Widget host() => _app(
          Scaffold(
            body: SingleChildScrollView(
              child: Builder(
                builder: (context) => const ProfileStep().build(context),
              ),
            ),
          ),
        );

    Future<void> tapKey(WidgetTester tester, String key) async {
      final finder = find.byKey(Key(key));
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    testWidgets(
        '⭐ W01: „1" → pauza → „12" ⇒ server dostane 12, „Uloženo" až po něm',
        (tester) async {
      when(() => profile.getProfile())
          .thenAnswer((_) async => <String, dynamic>{});
      final prvni = Completer<Map<String, dynamic>>();
      when(() => profile.updateProfile(any())).thenAnswer((inv) {
        sent.add(Map<String, dynamic>.of(
          inv.positionalArguments[0] as Map<String, dynamic>,
        ),);
        return sent.length == 1
            ? prvni.future
            : Future<Map<String, dynamic>>.value(<String, dynamic>{});
      });

      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      await tapKey(tester, 'wizard_profile_icr_have');
      await tester.enterText(find.byKey(const Key('wizard_profile_icr')), '1');
      // Pauza v psaní ⇒ odejde zápis s „1" (a visí na síti).
      await tester.pump(const Duration(milliseconds: 1300));
      expect(sent, hasLength(1));
      expect(sent.single['icr'], 1.0);

      // Mezitím uživatel dopíše „12".
      await tester.enterText(find.byKey(const Key('wizard_profile_icr')), '12');
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text('Uloženo'), findsNothing);

      // První request se vrátí.
      prvni.complete(<String, dynamic>{});
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      await tester.pumpAndSettle();

      // ⭐ Model Q2k: na displeji 12, na serveru MUSÍ být 12 (ne 1 ⇒ pizza
      // 60 g by byla 20 U místo 5 U).
      expect(sent.last['icr'], 12.0);
      expect(
        sent.where((p) => p['icr'] == 1.0),
        hasLength(1),
        reason: 'stará revize odešla jen jednou',
      );
      expect(find.text('Uloženo'), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
    });

    testWidgets(
        '⭐ W02: profil nenačten + ICR 12 ⇒ ⛔ „Uloženo" se neukáže, icr se '
        'nepošle; po úspěšném opakovaném načtení odejde icr: 12',
        (tester) async {
      var getOk = false;
      when(() => profile.getProfile()).thenAnswer((_) async {
        if (!getOk) throw Exception('offline');
        // Na serveru ICR 8 od lékaře (Q2l).
        return <String, dynamic>{'icr': 8.0};
      });
      when(() => profile.updateProfile(any())).thenAnswer((inv) async {
        sent.add(Map<String, dynamic>.of(
          inv.positionalArguments[0] as Map<String, dynamic>,
        ),);
        return <String, dynamic>{};
      });

      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(TextField).at(2), '80'); // váha
      await tapKey(tester, 'wizard_profile_icr_have');
      await tester.enterText(find.byKey(const Key('wizard_profile_icr')), '12');
      await tester.pump(const Duration(milliseconds: 1500));
      await tester.pumpAndSettle();

      expect(sent, isNotEmpty);
      for (final p in sent) {
        expect(p['weight_kg'], 80.0);
        // ⛔ Ochrana lékařovy hodnoty: bez načteného profilu se icr NEPOSÍLÁ
        // (ani null, ani 12).
        expect(p.containsKey('icr'), isFalse);
        expect(p.containsKey('isf_manual'), isFalse);
      }
      // Pravda místo „Uloženo".
      expect(find.text('Uloženo'), findsNothing);
      expect(
        find.byKey(const Key('wizard_profile_save_partial')),
        findsOneWidget,
      );

      // Síť je zpátky ⇒ „Zkusit znovu".
      getOk = true;
      final retry = find.descendant(
        of: find.byKey(const Key('wizard_profile_save_partial')),
        matching: find.byType(TextButton),
      );
      await tester.ensureVisible(retry);
      await tester.pumpAndSettle();
      await tester.tap(retry);
      await tester.pumpAndSettle();

      // Q2l: viditelných 12 vyhrává nad serverovými 8 (dnes 7,5 U na 60 g,
      // po opravě 5 U).
      expect(sent.last['icr'], 12.0);
      expect(find.text('Uloženo'), findsOneWidget);
      expect(
        find.byKey(const Key('wizard_profile_save_partial')),
        findsNothing,
      );

      await tester.pumpWidget(const SizedBox.shrink());
    });

    testWidgets('W02 pojistka: „teď nemám" bez načteného profilu ⛔ nepošle '
        'icr: null (nesmaže lékařovo ICR)', (tester) async {
      when(() => profile.getProfile()).thenThrow(Exception('offline'));
      when(() => profile.updateProfile(any())).thenAnswer((inv) async {
        sent.add(Map<String, dynamic>.of(
          inv.positionalArguments[0] as Map<String, dynamic>,
        ),);
        return <String, dynamic>{};
      });

      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      await tapKey(tester, 'wizard_profile_icr_not_now');
      await tester.pump(const Duration(milliseconds: 1500));
      await tester.pumpAndSettle();

      for (final p in sent) {
        expect(p.containsKey('icr'), isFalse);
      }
      expect(find.text('Uloženo'), findsNothing);

      await tester.pumpWidget(const SizedBox.shrink());
    });

    testWidgets(
        '🔴 V2a-OPRAVY W02: „mám od lékaře" s PRÁZDNÝM polem + pozdě načtený '
        'profil (ICR 8) ⛔ nepošle icr: null; převezme a ukáže 8',
        (tester) async {
      var getOk = false;
      when(() => profile.getProfile()).thenAnswer((_) async {
        if (!getOk) throw Exception('offline');
        return <String, dynamic>{'icr': 8.0};
      });
      when(() => profile.updateProfile(any())).thenAnswer((inv) async {
        sent.add(Map<String, dynamic>.of(
          inv.positionalArguments[0] as Map<String, dynamic>,
        ),);
        return <String, dynamic>{};
      });

      await tester.pumpWidget(host());
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(TextField).at(2), '80'); // váha
      // „Mám od lékaře", ale pole nechá PRÁZDNÉ.
      await tapKey(tester, 'wizard_profile_icr_have');
      await tester.pump(const Duration(milliseconds: 1500));
      await tester.pumpAndSettle();

      // Síť je zpátky ⇒ „Zkusit znovu" ⇒ profil se načte (ICR 8 na serveru).
      getOk = true;
      final retry = find.descendant(
        of: find.byKey(const Key('wizard_profile_save_partial')),
        matching: find.byType(TextButton),
      );
      await tester.ensureVisible(retry);
      await tester.pumpAndSettle();
      await tester.tap(retry);
      await tester.pumpAndSettle();

      expect(sent, isNotEmpty);
      // ⛔ Dnes: sloučení se přeskočí (volba už je „od lékaře") a z prázdného
      // pole odejde `icr: null` ⇒ lékařovo ICR 8 smazané bez vědomí uživatele.
      for (final p in sent) {
        expect(
          p.containsKey('icr') && p['icr'] == null,
          isFalse,
          reason: 'prázdné pole nesmí smazat lékařovu hodnotu',
        );
      }
      expect(sent.last['icr'], 8.0);
      // 🔢 RUN5-NAL N10: v cs s čárkou (jen zobrazení; odeslaná hodnota 8.0 výš).
      expect(find.text('8,0'), findsOneWidget, reason: 'uživatel ji vidí');

      await tester.pumpWidget(const SizedBox.shrink());
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // WST01 (Q2m ✅) + P1 — WizardCubit.
  // ═════════════════════════════════════════════════════════════════════
  group('WizardCubit', () {
    late MockUserSettingsService settings;
    late _MockProfileRepository profileRepo;
    late _MockAppSettingsNotifier notifier;

    setUp(() {
      settings = createMockUserSettingsService();
      profileRepo = _MockProfileRepository();
      notifier = _MockAppSettingsNotifier();
      when(() => profileRepo.getProfile()).thenAnswer((_) async => null);
    });

    WizardCubit cubitWith(LibreLinkUpService llu) => WizardCubit(
          settingsService: settings,
          appSettingsNotifier: notifier,
          lluService: llu,
          profileRepository: profileRepo,
          sendHeartbeatNow: () async {},
        );

    test('⭐ WST01: 5,0–8,0 mmol ⇒ mg/dL ⇒ zpět = 5,0–8,0 (ne 3,8–7,8)',
        () async {
      final cubit = cubitWith(LibreLinkUpService());
      addTearDown(cubit.close);

      await cubit.setGlucoseTargetLow(5.0);
      await cubit.setGlucoseTargetHigh(8.0);

      await cubit.setGlucoseUnit('mg/dL');
      expect(cubit.state.glucoseUnit, 'mg/dL');
      expect(cubit.state.glucoseTargetLow, 90.0);
      expect(cubit.state.glucoseTargetHigh, 144.0);
      // Storage je kanonicky mmol/L — převod jednotky cíl NEMĚNÍ.
      final lows = verify(() => settings.setGlucoseTargetLow(captureAny()))
          .captured
          .cast<double>();
      final highs = verify(() => settings.setGlucoseTargetHigh(captureAny()))
          .captured
          .cast<double>();
      expect(lows.last, 5.0);
      expect(highs.last, 8.0);

      await cubit.setGlucoseUnit('mmol/L');
      // Model Q2m: cíl korekce zůstává 6,5 (dnes 5,8 ⇒ 12 mmol/l, ISF 2:
      // 3,1 U místo 2,75 U) a alarm „vysoko" dál až nad 8,0.
      expect(cubit.state.glucoseTargetLow, 5.0);
      expect(cubit.state.glucoseTargetHigh, 8.0);
      // Alarmové prahy se přepnutím jednotky nemění.
      verifyNever(() => settings.setAlarmHypoThreshold(any()));
      verifyNever(() => settings.setAlarmHyperThreshold(any()));
    });

    test('WST01: výchozí hodnoty vrátí JEN „Obnovit doporučené"', () async {
      final cubit = cubitWith(LibreLinkUpService());
      addTearDown(cubit.close);

      await cubit.setGlucoseTargetLow(5.0);
      await cubit.setGlucoseTargetHigh(8.0);
      await cubit.setGlucoseUnit('mg/dL');
      await cubit.restoreRecommendedTargets();

      // V2a-OPRAVY (nález 3): doporučené = kanonická 3,9–10,0 i v mg/dL
      // (70/180). Dřív WizardState.defaultLow/HighMgDl = 68/140 (3,8–7,8).
      expect(cubit.state.glucoseTargetLow, 70.0);
      expect(cubit.state.glucoseTargetHigh, 180.0);
    });

    test(
        '⭐ V2a-OPRAVY WST01: „Obnovit doporučené" dá v mmol i v mg/dL TENTÝŽ '
        'cíl v mmol (3,9–10,0 = default nového profilu)', () async {
      final cubit = cubitWith(LibreLinkUpService());
      addTearDown(cubit.close);

      List<double> ulozeneLow() =>
          verify(() => settings.setGlucoseTargetLow(captureAny()))
              .captured
              .cast<double>();
      List<double> ulozeneHigh() =>
          verify(() => settings.setGlucoseTargetHigh(captureAny()))
              .captured
              .cast<double>();

      // mmol/L
      await cubit.restoreRecommendedTargets();
      expect(cubit.state.glucoseTargetLow, 3.9);
      expect(cubit.state.glucoseTargetHigh, 10.0);
      final mmolLow = ulozeneLow().last;
      final mmolHigh = ulozeneHigh().last;

      // mg/dL — jiné cíle, pak znovu „Obnovit doporučené".
      await cubit.setGlucoseTargetLow(5.0);
      await cubit.setGlucoseTargetHigh(8.0);
      await cubit.setGlucoseUnit('mg/dL');
      await cubit.restoreRecommendedTargets();
      final mgdlLow = ulozeneLow().last;
      final mgdlHigh = ulozeneHigh().last;

      // Dnes: mg/dL ⇒ 68/140 ⇒ uloženo 3,8/7,8 ≠ 3,9/10,0 (střed korekce
      // 5,8 místo 6,95, alarm „vysoko" od 7,8 místo 10,0).
      expect(mgdlLow, mmolLow);
      expect(mgdlHigh, mmolHigh);
      expect(mmolLow, 3.9);
      expect(mmolHigh, 10.0);
      expect(
        UserSettingsService.mgdlToMmol(cubit.state.glucoseTargetLow),
        3.9,
      );
      expect(
        UserSettingsService.mgdlToMmol(cubit.state.glucoseTargetHigh),
        10.0,
      );
    });

    group('P1 (INT01/NEW06): průvodce u účtu s víc lidmi', () {
      late _FakeHttp http;
      late LibreLinkUpService llu;

      setUp(() {
        final ted = _ted();
        http = _FakeHttp(
          _abbott(
            <Map<String, dynamic>>[
              _conn(_kamarad, 'Kamarád', 3.2, ted),
              _conn(_ty, 'Jana', 9.0, ted),
            ],
          ),
        );
        llu = LibreLinkUpService(dio: _dio(http));
        addTearDown(llu.stopPolling);
      });

      test(
          '⭐ výběr člověka: údaje se uloží až PO výběru, sleduje se jen '
          'zvolený', () async {
        final cubit = cubitWith(llu);
        addTearDown(cubit.close);
        cubit
          ..setLluEmail(_email)
          ..setLluPassword('heslo');

        var nabidnuto = <LluPatientOption>[];
        await cubit.lluLogin(
          choosePatient: (patients, notFound) async {
            nabidnuto = patients;
            // ⛔ NEW06: před výběrem se NIC neuložilo.
            verifyNever(() => settings.setLluEmail(any()));
            verifyNever(() => settings.setLluPassword(any()));
            return _ty;
          },
        );

        expect(
          nabidnuto.map((p) => p.patientId).toList(),
          <String>[_kamarad, _ty],
        );
        expect(cubit.state.lluStatus, LluLoginStatus.loggedIn);
        verify(() => settings.setLluEmail(_email)).called(1);
        verify(() => settings.setLluPassword('heslo')).called(1);
        final prefs = await SharedPreferences.getInstance();
        expect(prefs.getString(LibreLinkUpService.prefBgPatientId), _ty);
      });

      test('⭐ zrušení výběru ⇒ nic se neuloží, poller neběží', () async {
        final cubit = cubitWith(llu);
        addTearDown(cubit.close);
        cubit
          ..setLluEmail(_email)
          ..setLluPassword('heslo');

        await cubit.lluLogin(choosePatient: (_, __) async => null);

        expect(cubit.state.lluStatus, LluLoginStatus.error);
        expect(cubit.state.lluError, WizardCubit.lluPatientChoiceCancelled);
        verifyNever(() => settings.setLluEmail(any()));
        verifyNever(() => settings.setLluPassword(any()));
        expect(llu.isPolling, isFalse);
        final prefs = await SharedPreferences.getInstance();
        expect(prefs.getString(LibreLinkUpService.prefBgPatientId), isNull);
      });

      test('bez dialogu (starší volající) ⇒ nic se neuloží, hláška', () async {
        final cubit = cubitWith(llu);
        addTearDown(cubit.close);
        cubit
          ..setLluEmail(_email)
          ..setLluPassword('heslo');

        await cubit.lluLogin();

        expect(cubit.state.lluStatus, LluLoginStatus.error);
        expect(cubit.state.lluError, isNotEmpty);
        verifyNever(() => settings.setLluEmail(any()));
        expect(llu.isPolling, isFalse);
      });
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // MCG01 (Q2h ✅): LLU — hodnota a čas z téže platné odpovědi.
  // Model: 18:00 14,0; 19:30 Libre pošle měření BEZ čísla ⇒ dnes se uložilo
  // „14,0 v 19:30" (korekce při cíli 6 a ISF 2: 4 U místo 0,75 U).
  // ═════════════════════════════════════════════════════════════════════
  test('⭐ MCG01: měření bez hodnoty ⇒ ⛔ neuloží starou hodnotu s novým časem',
      () async {
    final ted = _ted();
    final v18 = ted.subtract(const Duration(minutes: 90)); // „18:00" 14,0
    final v1930 = ted.subtract(const Duration(minutes: 1)); // „19:30" bez čísla
    final graf = ted.subtract(const Duration(minutes: 6)); // skutečně 5,0

    final http = _FakeHttp(
      _abbott(
        <Map<String, dynamic>>[_conn(_ty, 'Jana', 14.0, v18)],
        graphMeasurement: _gm(null, v1930),
        graphData: <Map<String, dynamic>>[
          <String, dynamic>{
            'Value': 5.0,
            'ValueInMgPerDl': 5.0 * 18.0, // 18,0: majitel 27. 10.
            'Timestamp': graf.toUtc().toIso8601String(),
          },
        ],
      ),
    );
    final dao = _FakeGlucoseDao();
    final llu = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);

    expect(await llu.login(_email, 'heslo'), isTrue);
    expect(await llu.fetchConnections(), isTrue);
    // Předchozí platné čtení je 14,0 (to se nesmí „přesunout" do 19:30).
    expect(llu.lastReading?.value, 14.0);

    await llu.fetchAndSaveHistory();

    final values = dao.inserted.map((c) => c.value.value).toList();
    expect(values, <double>[5.0], reason: 'jen skutečný bod z grafu');
    expect(
      dao.inserted.any((c) => c.timestamp.value.isAtSameMomentAs(v1930)),
      isFalse,
      reason: 'žádný bod s časem neplatného měření',
    );
    expect(values, isNot(contains(14.0)));
  });

  test('MCG01: platné aktuální měření se uloží s VLASTNÍ hodnotou a časem',
      () async {
    final ted = _ted();
    final v18 = ted.subtract(const Duration(minutes: 90));
    final ted1 = ted.subtract(const Duration(minutes: 1));
    final http = _FakeHttp(
      _abbott(
        <Map<String, dynamic>>[_conn(_ty, 'Jana', 14.0, v18)],
        graphMeasurement: _gm(7.5, ted1),
        graphData: <Map<String, dynamic>>[
          <String, dynamic>{
            'Value': 8.0,
            'ValueInMgPerDl': 8.0 * 18.0, // 18,0: majitel 27. 10.
            'Timestamp':
                ted.subtract(const Duration(minutes: 6)).toUtc().toIso8601String(),
          },
        ],
      ),
    );
    final dao = _FakeGlucoseDao();
    final llu = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
    await llu.login(_email, 'heslo');
    await llu.fetchConnections();

    await llu.fetchAndSaveHistory();

    final aktualni = dao.inserted
        .where((c) => c.timestamp.value.isAtSameMomentAs(ted1))
        .toList();
    expect(aktualni, hasLength(1));
    expect(aktualni.single.value.value, 7.5);
  });

  // ═════════════════════════════════════════════════════════════════════
  // M26 (Q2e ✅): typ inzulinu jen z daného pera.
  // Model: pero B NovoRapid, Fiasp z pera A v historii; 10 U před 2 h ⇒
  // IOB 4,1 U (NovoRapid), ne 2,4 U (Fiasp) ⇒ návrh dnes o ~1,7 U vyšší.
  // ═════════════════════════════════════════════════════════════════════
  group('M26 — typ inzulinu pera', () {
    const peroB = PenConfig(
      penId: 'pen-B',
      name: 'Pero B',
      insulinType: 'rapid',
      insulinSubtype: 'novorapid',
    );
    // Serverové mapování jména z HISTORIE dávek (pero A = Fiasp).
    const serverMapa = <String, String>{'Pero A': 'fiasp'};

    test('⭐ pero B zůstane NovoRapid, i když historie zná Fiasp z pera A', () {
      expect(effectivePenSubtype(peroB, serverMapa), 'novorapid');
    });

    test('⭐ změna barvy (uložení dialogu) nezmění typ', () {
      // Dialog předvyplní typ touto funkcí a uloží ho beze změny.
      final predvyplneno = effectivePenSubtype(peroB, serverMapa);
      final poZmeneBarvy =
          peroB.copyWith(color: 'blue', insulinSubtype: predvyplneno);
      expect(poZmeneBarvy.insulinSubtype, 'novorapid');
    });

    test('bez lokálního typu ⇒ jen mapování pod VLASTNÍM jménem, jinak nic',
        () {
      const bezTypu = PenConfig(
        penId: 'pen-C',
        name: 'Pero C',
        insulinType: 'rapid',
      );
      expect(effectivePenSubtype(bezTypu, serverMapa), isNull,
          reason: '⛔ nikdy z cizího pera / historie',);
      expect(
        effectivePenSubtype(bezTypu, const <String, String>{'Pero C': 'humalog'}),
        'humalog',
      );
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // M55 + M60 — výměna náplně.
  // ═════════════════════════════════════════════════════════════════════
  group('M55 / M60 — výměna náplně', () {
    const serial = 'PEN-1';
    late MockUserSettingsService settings;
    late InsulinCartridgeService service;
    late List<PenConfig> pens;
    late Map<String, double> debts;
    late bool debtZeroBroken;

    double? remaining() =>
        pens.firstWhere((p) => p.penId == serial).cartridgeRemainingU;

    setUp(() {
      settings = createMockUserSettingsService();
      debtZeroBroken = false;
      debts = <String, double>{};
      pens = <PenConfig>[
        PenConfig(
          penId: serial,
          name: 'Pero',
          insulinType: 'rapid',
          cartridgeFullU: 300,
          cartridgeRemainingU: 100,
          cartridgeChangedAt: DateTime(2026, 1, 1),
          trackingEnabled: true,
        ),
      ];
      when(() => settings.getPenConfigs())
          .thenAnswer((_) async => List.of(pens));
      when(() => settings.setPenConfigs(any())).thenAnswer((inv) async {
        pens = List.of(inv.positionalArguments[0] as List<PenConfig>);
      });
      when(() => settings.addPenConfig(any())).thenAnswer((inv) async {
        final p = inv.positionalArguments[0] as PenConfig;
        pens = <PenConfig>[
          for (final x in pens)
            if (x.penId == p.penId) p else x,
        ];
      });
      when(() => settings.getPenPendingDeduct(any())).thenAnswer(
        (inv) async => debts[inv.positionalArguments[0] as String] ?? 0.0,
      );
      when(() => settings.setPenPendingDeduct(any(), any())).thenAnswer(
        (inv) async {
          final s = inv.positionalArguments[0] as String;
          final u = inv.positionalArguments[1] as double;
          if (u <= 0) {
            if (debtZeroBroken) throw Exception('prefs down');
            debts.remove(s);
          } else {
            debts[s] = u;
          }
        },
      );
      service = InsulinCartridgeService(
        settings: settings,
        doseDao: _MockInsulinDoseDao(),
      );
    });

    test('⭐ M55: dluh 8 U, výměna z obrazovky na 300 U, sken bez nových '
        'dávek ⇒ 300 U (ne 292 U)', () async {
      debts[serial] = 8;
      final novaNaplnPero = pens.single.copyWith(
        cartridgeFullU: 300,
        cartridgeRemainingU: 300,
        cartridgeChangedAt: DateTime.now(),
      );

      final ok = await commitPenEdit(
        updatedPen: novaNaplnPero,
        cartridgeReplaced: true,
        savePen: settings.addPenConfig,
        onCartridgeReplaced: service.onCartridgeReplacedInUi,
      );
      expect(ok, isTrue);
      expect(remaining(), 300);

      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );
      expect(remaining(), 300, reason: 'dluh patřil staré náplni');
      expect(debts, isEmpty);
    });

    test('⭐ M55: selže nulování dluhu ⇒ druhý sken dluh NEODEČTE znovu',
        () async {
      debts[serial] = 8;

      // 1. sken: nulování dluhu selže.
      debtZeroBroken = true;
      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );
      // 2. sken: úložiště je zpátky.
      debtZeroBroken = false;
      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );
      // 3. sken: nic nového.
      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );

      expect(remaining(), 92, reason: 'dluh 8 U odečten právě jednou');
      expect(debts, isEmpty);
    });

    test('⭐ M60: Uložit selže ⇒ ⛔ žádné důsledky výměny', () async {
      var uklid = 0;
      final ok = await commitPenEdit(
        updatedPen: pens.single,
        cartridgeReplaced: true,
        savePen: (_) async => throw Exception('storage down'),
        onCartridgeReplaced: (_) async {
          uklid++;
          return true;
        },
      );
      expect(ok, isFalse);
      expect(uklid, 0);
    });

    test('M60: Uložit bez výměny náplně ⇒ dluh se nechá být', () async {
      debts[serial] = 8;
      final ok = await commitPenEdit(
        updatedPen: pens.single.copyWith(color: 'blue'),
        cartridgeReplaced: false,
        savePen: settings.addPenConfig,
        onCartridgeReplaced: service.onCartridgeReplacedInUi,
      );
      expect(ok, isTrue);
      expect(debts[serial], 8);
    });

    testWidgets(
        '⭐ M60: „Vyměnil jsem náplň" v rozpracovaném formuláři ⛔ neodečte '
        'ze zásob ani neresetuje připomínku (Zrušit pak nic nezanechá)',
        (tester) async {
      final supplies = _MockSupplies();
      final reminder = _MockReminder();
      when(() => supplies.list())
          .thenAnswer((_) async => <Map<String, dynamic>>[]);
      when(
        () => supplies.consume(
          any(),
          idempotencyKey: any(named: 'idempotencyKey'),
        ),
      ).thenAnswer((_) async => <String, dynamic>{});
      when(() => reminder.resetForPen(any())).thenAnswer((_) async {});
      getIt
        ..registerSingleton<SuppliesRepository>(supplies)
        ..registerSingleton<InsulinCartridgeReminderService>(reminder);

      final draft = PenCartridgeEditState(pens.single);
      await tester.pumpWidget(
        _app(
          Scaffold(
            body: SingleChildScrollView(
              child: PenCartridgeSection(
                penId: serial,
                insulinType: 'rapid',
                state: draft,
                onChanged: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // U15 (19. 10. 2026): tlačítko bez rodu — „Náplň vyměněna".
      await tester.tap(find.text('Náplň vyměněna'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.byType(TextField),
        ),
        '300',
      );
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();

      expect(draft.replacedInDraft, isTrue);
      expect(draft.remainingU, 300);
      verifyNever(() => supplies.list());
      verifyNever(
        () => supplies.consume(
          any(),
          idempotencyKey: any(named: 'idempotencyKey'),
        ),
      );
      verifyNever(() => reminder.resetForPen(any()));

      await tester.pumpWidget(const SizedBox.shrink());
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // M37 (Q2g ✅) + M40: ruční dávka.
  // Model: 2× 6 U ⇒ IOB 9 U, oběd 60 g za hodinu: dnes 0 U + „sněz
  // sacharidy", po opravě 1,5 U (IOB 4,5 U).
  // ═════════════════════════════════════════════════════════════════════
  testWidgets('⭐ M37: dvojí ťuknutí na Uložit ⇒ 1 dávka 6 U, 1 odečet náplně; '
      'M40: poznámka se uloží', (tester) async {
    final dao = _MockInsulinDoseDao();
    final sync = _MockSyncService();
    final cartridge = _MockCartridgeService();
    when(() => dao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) async => <InsulinDoseRow>[]);
    when(() => dao.findByIdempotencyKey(any())).thenAnswer((_) async => null);
    when(() => dao.insertDose(any())).thenAnswer((_) async => 1);
    when(() => sync.sync()).thenAnswer((_) async => const SyncResult());
    when(
      () => cartridge.onDoseRecorded(
        penSerial: any(named: 'penSerial'),
        amountU: any(named: 'amountU'),
        insulinType: any(named: 'insulinType'),
        resetNeedle: any(named: 'resetNeedle'),
      ),
    ).thenAnswer((_) async => null);
    getIt
      ..registerSingleton<InsulinDoseDao>(dao)
      ..registerSingleton<SyncService>(sync)
      ..registerSingleton<InsulinCartridgeService>(cartridge)
      ..registerSingleton<AccountScope>(AccountScope())
      ..registerSingleton<UserSettingsService>(createMockUserSettingsService());

    await tester.pumpWidget(
      _app(
        Builder(
          builder: (context) => Scaffold(
            body: Center(
              child: ElevatedButton(
                onPressed: () => Navigator.of(context).push<void>(
                  MaterialPageRoute<void>(
                    builder: (_) => const InsulinEntryPage(),
                  ),
                ),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('otevřít'));
    await tester.pumpAndSettle();

    // 1 U → 6 U. (O10 / balík P 29. 9. 2026: krok 0,5 U ⇒ 10 ťuknutí.)
    for (var i = 0; i < 10; i++) {
      await tester.tap(find.byIcon(Icons.add));
      await tester.pump();
    }
    expect(find.text('6 U'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, 'po obědě');

    final ulozit = find.byKey(const ValueKey<String>('insulin_entry_save'));
    await tester.ensureVisible(ulozit);
    await tester.pumpAndSettle();
    // Dvě rychlá ťuknutí (bez překreslení mezi nimi).
    await tester.tap(ulozit);
    await tester.tap(ulozit, warnIfMissed: false);
    await tester.pumpAndSettle();

    final vlozeno = verify(() => dao.insertDose(captureAny()))
        .captured
        .cast<InsulinDosesTableCompanion>();
    expect(vlozeno, hasLength(1), reason: 'dvojí ťuknutí = jedna dávka');
    expect(vlozeno.single.amount.value, 6.0);
    // ⭐ M40: poznámka se neztratí.
    expect(vlozeno.single.note.value, 'po obědě');
    verify(
      () => cartridge.onDoseRecorded(
        penSerial: any(named: 'penSerial'),
        amountU: 6.0,
        insulinType: 'rapid',
        resetNeedle: any(named: 'resetNeedle'),
      ),
    ).called(1);
    // Formulář se zavřel (jednou) — jsme zpátky na výchozí obrazovce.
    expect(find.text('otevřít'), findsOneWidget);
  });

  // ═════════════════════════════════════════════════════════════════════
  // V2a-OPRAVY (revize V2a, nález 8 / M37): chyba PO úspěšném zápisu dávky
  // (tady: SyncService není k dispozici) ⛔ nesmí tvrdit „neuloženo".
  // Dřív: „Dávku se nepodařilo uložit" + formulář otevřený ⇒ uživatel
  // zadal znovu (nový formulář = nový klíč) ⇒ 2× 6 U.
  // ═════════════════════════════════════════════════════════════════════
  testWidgets(
      '⭐ V2a-OPRAVY M37: výjimka po úspěšném insertu ⇒ „uloženo", formulář '
      'se zavře, jedna dávka', (tester) async {
    final dao = _MockInsulinDoseDao();
    final cartridge = _MockCartridgeService();
    when(() => dao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) async => <InsulinDoseRow>[]);
    when(() => dao.findByIdempotencyKey(any())).thenAnswer((_) async => null);
    when(() => dao.insertDose(any())).thenAnswer((_) async => 1);
    when(
      () => cartridge.onDoseRecorded(
        penSerial: any(named: 'penSerial'),
        amountU: any(named: 'amountU'),
        insulinType: any(named: 'insulinType'),
        resetNeedle: any(named: 'resetNeedle'),
      ),
    ).thenAnswer((_) async => null);
    // ⛔ SyncService záměrně NEregistrovaný ⇒ `GetIt.instance<SyncService>()`
    // po insertu vyhodí.
    getIt
      ..registerSingleton<InsulinDoseDao>(dao)
      ..registerSingleton<InsulinCartridgeService>(cartridge)
      ..registerSingleton<AccountScope>(AccountScope())
      ..registerSingleton<UserSettingsService>(createMockUserSettingsService());

    await tester.pumpWidget(
      _app(
        Builder(
          builder: (context) => Scaffold(
            body: Center(
              child: ElevatedButton(
                onPressed: () => Navigator.of(context).push<void>(
                  MaterialPageRoute<void>(
                    builder: (_) => const InsulinEntryPage(),
                  ),
                ),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('otevřít'));
    await tester.pumpAndSettle();

    final ulozit = find.byKey(const ValueKey<String>('insulin_entry_save'));
    await tester.ensureVisible(ulozit);
    await tester.pumpAndSettle();
    await tester.tap(ulozit);
    await tester.pumpAndSettle();

    verify(() => dao.insertDose(any())).called(1);
    // Dnes: catch po výjimce z GetIt ⇒ tahle hláška a formulář zůstane.
    expect(find.textContaining('nepodařilo uložit'), findsNothing);
    expect(find.textContaining('uložena'), findsOneWidget);
    expect(find.text('otevřít'), findsOneWidget, reason: 'formulář zavřený');
  });
}
