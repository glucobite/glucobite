/// ════════════════════════════════════════════════════════════════════════
/// V1-D (25. 9. 2026) — texty „GlucoBite je doplněk", MCG04 bez BLE,
/// ztlumený kanál hypo alarmu (M45), ověření odesílatele Juggluco (M06).
///
/// PROČ TENHLE TEST EXISTUJE
///   NEW05 (K2-1, K3-1, DK1): `cgmPriorityAlarmsNote` sliboval „alarmy ze
///     VŠECH senzorů" — od K2-1 neplatí (alarmy jdou podle prioritního
///     senzoru) a hlavně: *„my jsme nadstavba … případné alarmy musí zajistit
///     aplikace senzoru"*. Nastavení priority i průvodce to musí říct.
///   MCG04 (Q17 A): texty průvodce slibovaly přímé čtení přes BLE, které
///     appka nenabízí ⇒ „Libre přes LibreLinkUp (potřebuje internet)".
///   M45 (Q0 A): kanál hypo alarmu přepnutý v systému na „Tichý" = alarm
///     nezazní, a Nastavení přitom svítilo zeleně. ⛔ Jen UKÁZAT, nikdy
///     neměnit kanál za uživatele.
///   M06 (🗑️ od NEW22 / O2 26. 9. 2026 zrušeno i s mostem Juggluco):
///     `glucodata.Minute` umí poslat jakákoli appka ⇒ do DB (a tedy do
///     dávky a alarmů) jen ověřený odesílatel `tk.glucodata`.
///
/// PROČ BY TO NA KÓDU PŘED 25. 9. SPADLO
///   * `cgmPriorityAlarmsNote` obsahoval „ze VŠECH senzorů" a ne „doplněk";
///   * klice `cgmSupplementNote`, `alarmChannelMuted*`, `jugglucoSender*`
///     neexistovaly (kompilace);
///   * `wizardV2CgmLibreSub` = „Přímé čtení přes telefon (BLE) + …";
///   * `AlarmDndStatus.channelAudible`, `AlarmDndService.evaluateChannelAudible`,
///     `AlarmChannelAudibilityPlatform`, `AlarmChannelMutedWarning`,
///     `JugglucoBridgeService.isTrustedSender` neexistovaly (kompilace).
///
///     cd mobile && flutter test test/presentation/texty_doplnek_2026_09_25_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/cgm_source_priority_section.dart';
import 'package:mobile/presentation/pages/settings/settings_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/cgm_source_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

import '../helpers/mock_user_settings_service.dart';

/// Věta majitele (K3-1) — doslova.
/// 🟡 U3-5 (8. 10. 2026): majitel rozhodl, že appka VYKÁ ⇒ věta je
/// ve vykání („vašeho senzoru — nechte je zapnuté"); obsah beze změny.
const String kVetaDoplnek =
    'GlucoBite je doplněk. Hlavní alarmy zajišťuje aplikace vašeho senzoru '
    '— nechte je zapnuté.';

const List<String> kJazyky = <String>['cs', 'en', 'sk'];

Map<String, dynamic> _arb(String kod) =>
    jsonDecode(File('lib/l10n/app_$kod.arb').readAsStringSync())
        as Map<String, dynamic>;

Widget _app(Widget child, {String locale = 'cs'}) => MaterialApp(
      locale: Locale(locale),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    );

class MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class MockProfileRepository extends Mock implements ProfileRepository {}

/// Nativní strana M45: bypass OK, ale kanál má zadanou důležitost/zvuk.
class _KanalPlatform
    implements AlarmDndPlatform, AlarmChannelAudibilityPlatform {
  _KanalPlatform({
    required this.importance,
    this.notificationsEnabled = true,
  });

  final int? importance;
  final bool? notificationsEnabled;
  // Testy zatím mění jen důležitost a povolení notifikací; zbytek je pevný
  // (analyze: nepoužitý volitelný parametr = varování).
  final bool? hasSound = true;
  final bool exists = true;
  final bool bypassReady = true;
  final List<String> dotazaneKanaly = <String>[];
  int otevreno = 0;

  @override
  Future<bool?> isPolicyAccessGranted() async => true;

  @override
  Future<bool?> openPolicyAccessSettings() async => true;

  @override
  Future<bool?> ensureBypassChannel() async => bypassReady;

  @override
  Future<bool?> isBypassChannelReady() async => bypassReady;

  @override
  Future<Map<String, Object?>?> channelAudibility(String channelId) async {
    dotazaneKanaly.add(channelId);
    return <String, Object?>{
      'notificationsEnabled': notificationsEnabled,
      'exists': exists,
      'importance': importance,
      'hasSound': hasSound,
    };
  }

  @override
  Future<bool?> openChannelSettings(String channelId) async {
    otevreno++;
    return true;
  }
}

/// Stará platforma bez M45 rozhraní — stav kanálu NEZNÁ.
class _StaraPlatform implements AlarmDndPlatform {
  @override
  Future<bool?> isPolicyAccessGranted() async => true;

  @override
  Future<bool?> openPolicyAccessSettings() async => true;

  @override
  Future<bool?> ensureBypassChannel() async => true;

  @override
  Future<bool?> isBypassChannelReady() async => true;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  // ─────────────────────────────────────────────────────────────────────
  group('l10n — cs/en/sk jsou konzistentní (V1-D je jediný, kdo je mění)', () {
    test('ARB jsou validní JSON a mají STEJNÉ klice', () {
      final klice = <String, Set<String>>{
        for (final k in kJazyky)
          k: _arb(k).keys.where((x) => !x.startsWith('@')).toSet(),
      };
      expect(klice['en'], equals(klice['cs']));
      expect(klice['sk'], equals(klice['cs']));
      for (final novy in <String>[
        'cgmSupplementNote',
        'alarmChannelMutedTitle',
        'alarmNotificationsDisabledTitle',
        'alarmChannelMutedBody',
        'alarmChannelMutedOpen',
        // NEW22 (O2 „nepoužívám → … kompletně vymazal“, 26. 9. 2026): klíče
        // `jugglucoSenderNote` / `jugglucoRejectedCount` odstraněny spolu s
        // mostem Juggluco ⇒ tady se už nevyžadují (M06 přestal existovat).
      ]) {
        expect(klice['cs'], contains(novy), reason: 'chybí klic $novy');
      }
    });

    test('vygenerované AppLocalizations mají nové texty ve všech jazycích',
        () {
      for (final k in kJazyky) {
        final l = lookupAppLocalizations(Locale(k));
        final arb = _arb(k);
        expect(l.cgmSupplementNote, arb['cgmSupplementNote'], reason: k);
        expect(l.cgmPriorityAlarmsNote, arb['cgmPriorityAlarmsNote'],
            reason: k,);
        expect(l.alarmChannelMutedTitle, arb['alarmChannelMutedTitle'],
            reason: k,);
        // NEW22 (O2): texty mostu Juggluco zrušeny — žádná kontrola.
      }
      // Překlady opravdu přeložené (en ≠ cs).
      expect(
        lookupAppLocalizations(const Locale('en')).cgmSupplementNote,
        isNot(lookupAppLocalizations(const Locale('cs')).cgmSupplementNote),
      );
    });
  });

  // ─────────────────────────────────────────────────────────────────────
  group('NEW05 — „GlucoBite je doplněk" (K2-1, K3-1, DK1)', () {
    test('cgmPriorityAlarmsNote už neslibuje alarmy ze všech senzorů', () {
      final cs = lookupAppLocalizations(const Locale('cs'));
      final en = lookupAppLocalizations(const Locale('en'));
      final sk = lookupAppLocalizations(const Locale('sk'));
      expect(cs.cgmPriorityAlarmsNote, isNot(contains('VŠECH')));
      expect(en.cgmPriorityAlarmsNote, isNot(contains('ALL sensors')));
      expect(sk.cgmPriorityAlarmsNote, isNot(contains('VŠETKÝCH')));
      expect(cs.cgmPriorityAlarmsNote, contains('doplněk'));
      expect(en.cgmPriorityAlarmsNote, contains('add-on'));
      expect(sk.cgmPriorityAlarmsNote, contains('doplnok'));
      // Popis pravidla K2-1/K3-1: prioritní senzor, při výpadku druhý.
      expect(cs.cgmPriorityAlarmsNote, contains('15 minut'));
      expect(cs.cgmPriorityAlarmsNote, contains('druhým'));
    });

    test('věta pro průvodce je doslova věta majitele', () {
      expect(
        lookupAppLocalizations(const Locale('cs')).cgmSupplementNote,
        kVetaDoplnek,
      );
    });

    testWidgets('Nastavení → priorita senzoru: je vidět „doplněk", ne „VŠECH"',
        (tester) async {
      await tester.pumpWidget(_app(const CgmSourcePrioritySection()));
      await tester.pumpAndSettle();

      expect(find.textContaining('doplněk'), findsOneWidget);
      expect(find.textContaining('ze VŠECH senzorů'), findsNothing);
    });

    testWidgets('průvodce — výběr senzoru ukáže větu „GlucoBite je doplněk"',
        (tester) async {
      final settings = createMockUserSettingsService();
      final notifier = MockAppSettingsNotifier();
      final profile = MockProfileRepository();
      when(() => notifier.setLocale(any())).thenAnswer((_) async {});
      when(() => profile.getProfile()).thenAnswer((_) async => null);
      final cubit = WizardCubit(
        settingsService: settings,
        appSettingsNotifier: notifier,
        lluService: LibreLinkUpService(),
        profileRepository: profile,
      );

      await tester.pumpWidget(
        _app(
          BlocProvider<WizardCubit>.value(
            value: cubit,
            child: Builder(
              builder: (context) => const CgmSourceStep().build(context),
            ),
          ),
        ),
      );
      await tester.pump();

      expect(find.text(kVetaDoplnek), findsOneWidget);
      // MCG04: volba Libre neslibuje BLE.
      expect(
        find.text('Libre přes LibreLinkUp (potřebuje internet)'),
        findsOneWidget,
      );
      expect(find.textContaining('BLE'), findsNothing);

      await tester.pumpWidget(const SizedBox.shrink());
      await cubit.close();
    });
  });

  // ─────────────────────────────────────────────────────────────────────
  group('MCG04 (Q17 A) — texty neslibují BLE', () {
    const klice = <String>[
      'wizardV2CgmLibreSub',
      'wizardV2CgmConnectHow',
      'wizardLluSubtitle',
      'wizardSensorLibre2PlusBle',
    ];

    test('app_cs/en/sk.arb: žádné „BLE", místo toho LibreLinkUp', () {
      for (final k in kJazyky) {
        final arb = _arb(k);
        for (final klic in klice) {
          final text = arb[klic] as String;
          expect(text, isNot(contains('BLE')), reason: '$k/$klic');
          expect(text, contains('LibreLinkUp'), reason: '$k/$klic');
        }
      }
      expect(
        _arb('cs')['wizardV2CgmLibreSub'],
        'Libre přes LibreLinkUp (potřebuje internet)',
      );
    });

    test('vygenerovaný Dart sedí s ARB (ne jen ARB)', () {
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(cs.wizardV2CgmLibreSub, isNot(contains('BLE')));
      expect(cs.wizardV2CgmConnectHow, isNot(contains('BLE')));
      expect(cs.wizardLluSubtitle, isNot(contains('BLE')));
      expect(cs.wizardSensorLibre2PlusBle, isNot(contains('BLE')));
    });
  });

  // ─────────────────────────────────────────────────────────────────────
  group('M45 — ztlumený kanál hypo alarmu se UKÁŽE (⛔ nic se nemění)', () {
    test('čisté rozhodnutí: LOW (Tichý) ⇒ nezazní', () {
      expect(
        AlarmDndService.evaluateChannelAudible(
          notificationsEnabled: true,
          channelExists: true,
          importance: 2, // IMPORTANCE_LOW = „Tichý"
          hasSound: true,
        ),
        isFalse,
      );
    });

    test('čisté rozhodnutí: HIGH/MAX se zvukem ⇒ zazní', () {
      for (final imp in <int>[4, 5]) {
        expect(
          AlarmDndService.evaluateChannelAudible(
            notificationsEnabled: true,
            channelExists: true,
            importance: imp,
            hasSound: true,
          ),
          isTrue,
          reason: 'importance $imp',
        );
      }
    });

    test('čisté rozhodnutí: bez zvuku / vypnutá oznámení / pod HIGH ⇒ false',
        () {
      expect(
        AlarmDndService.evaluateChannelAudible(
          notificationsEnabled: true,
          channelExists: true,
          importance: 5,
          hasSound: false,
        ),
        isFalse,
      );
      expect(
        AlarmDndService.evaluateChannelAudible(
          notificationsEnabled: false,
          channelExists: false,
          importance: null,
          hasSound: null,
        ),
        isFalse,
      );
      expect(
        AlarmDndService.evaluateChannelAudible(
          notificationsEnabled: true,
          channelExists: true,
          importance: 3, // DEFAULT — pod IMPORTANCE_HIGH (zadání M45)
          hasSound: true,
        ),
        isFalse,
      );
    });

    test('nevíme ⇒ null (⛔ netvrdit poruchu, kterou jsme nezjistili)', () {
      // Kanál ještě neexistuje (plugin ho založí při prvním alarmu).
      expect(
        AlarmDndService.evaluateChannelAudible(
          notificationsEnabled: true,
          channelExists: false,
          importance: null,
          hasSound: null,
        ),
        isNull,
      );
      expect(AlarmDndService.channelAudibleFromFacts(null), isNull);
    });

    test('NOC: uživatel přepnul kanál na „Tichý" ⇒ refresh hlásí ztlumení '
        'a hypo alarm zůstává na stejném kanálu', () async {
      final p = _KanalPlatform(importance: 2);
      final s = await AlarmDndService.refresh(platform: p);

      expect(s.channelAudible, isFalse);
      expect(s.channelMuted, isTrue);
      // Dotaz šel na kanál, na kterém alarm REÁLNĚ poběží.
      expect(p.dotazaneKanaly, <String>[s.lowChannelId]);
      // ⛔ Nic se nepřepíná: volba kanálu je stejná jako bez ztlumení.
      expect(s.lowChannelId, AlarmDndService.bypassLowChannelId);
      expect(p.otevreno, 0);
    });

    test('vrácení na „Vysoká" ⇒ bez varování (zelená)', () async {
      final s = await AlarmDndService.refresh(
        platform: _KanalPlatform(importance: 4),
      );
      expect(s.channelAudible, isTrue);
      expect(s.channelMuted, isFalse);
      expect(s.active, isTrue);
    });

    test('platforma bez M45 ⇒ „nevíme", žádné falešné varování', () async {
      final s = await AlarmDndService.refresh(platform: _StaraPlatform());
      expect(s.channelAudible, isNull);
      expect(s.channelMuted, isFalse);
    });

    test('vypnutá oznámení celé appky se hlásí zvlášť', () async {
      final s = await AlarmDndService.refresh(
        platform: _KanalPlatform(importance: 4, notificationsEnabled: false),
      );
      expect(s.channelMuted, isTrue);
      expect(s.notificationsEnabled, isFalse);
    });

    test('odkaz do nastavení kanálu jen OTEVŘE obrazovku', () async {
      final p = _KanalPlatform(importance: 2);
      final ok = await AlarmDndService.openLowChannelSettings(
        AlarmDndService.bypassLowChannelId,
        platform: p,
      );
      expect(ok, isTrue);
      expect(p.otevreno, 1);
      // Stará platforma: neumí → false, nic nespadne.
      expect(
        await AlarmDndService.openLowChannelSettings(
          AlarmDndService.legacyLowChannelId,
          platform: _StaraPlatform(),
        ),
        isFalse,
      );
    });

    testWidgets('červené varování je vidět a odkaz volá otevření nastavení',
        (tester) async {
      var klepnuto = 0;
      await tester.pumpWidget(
        _app(
          AlarmChannelMutedWarning(
            notificationsDisabled: false,
            onOpenSettings: () => klepnuto++,
          ),
        ),
      );
      expect(
        find.text('Kanál hypo alarmu je v systému ztlumený'),
        findsOneWidget,
      );
      await tester.tap(find.text('Otevřít nastavení kanálu'));
      expect(klepnuto, 1);
    });

    testWidgets('vypnutá oznámení appky mají vlastní titulek', (tester) async {
      await tester.pumpWidget(
        _app(
          AlarmChannelMutedWarning(
            notificationsDisabled: true,
            onOpenSettings: () {},
          ),
        ),
      );
      expect(
        find.text('Oznámení GlucoBite jsou v systému vypnutá'),
        findsOneWidget,
      );
    });
  });

  // 🗑️ NEW22 (O2, 26. 9. 2026): skupina „M06 — most Juggluco bere jen
  // ověřeného odesílatele“ odstraněna — testovala funkci, která s mostem
  // zanikla (🗣️ „nepoužívám → možná bych to z aplikace kompletně vymazal“).
  // Že most v appce opravdu není, hlídá `juggluco_odstraneno_2026_09_26_test.dart`.
}
