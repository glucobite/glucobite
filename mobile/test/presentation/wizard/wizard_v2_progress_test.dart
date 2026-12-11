// Wizard v2 — obnova rozdělaného průvodce podle `id` kroku (⛔ ne indexu).
//
// 🔴 O co jde (nález 2026-09-10): postup se ukládal jako pořadové číslo kroku.
// Vložení kroku PŘED rozdělané místo pak uživatele posunulo DOPŘEDU a povinný
// krok (cílové rozmezí → prahy alarmů) tiše přeskočil. 9. 9. to prošlo jen
// proto, že „wearables" šel na konec. Přeskočený krok tu ⛔ není kosmetika —
// je to nenastavený práh alarmu.
//
// Co se hlídá:
//   1. uložené `id` ⇒ obnoví se TEN krok,
//   2. 🔴 staré číslo ⇒ přeloží se podle dnešního pořadí a uloží zpět jako `id`,
//   3. neznámé `id` ⇒ ⛔ nepadá, jde od začátku (zdůvodnění v controlleru),
//   4. 🔴 vložení kroku doprostřed ⇒ uložené `id` ukazuje pořád na TÝŽ krok
//      — ⭐ to je ten test, kvůli kterému to celé vzniklo,
//   5. reálný registr: `id` jsou unikátní, ⛔ žádné číselné, a pořadí z
//      1.3.0+5 je pinnuté, dokud mají lidé v úložišti číslo.
//
// Čistá logika — `resolveSavedProgress` bez widgetů i prefs; controller
// s mockem služby. ⛔ Nic se nepumpuje.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_progress_test.dart
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_v2_page.dart';

import '../../helpers/mock_user_settings_service.dart';

/// Minimální krok pro testy navigace — jen `id` a `optional`, tělo se
/// nikdy nevykresluje.
class _Step extends WizardStep {
  const _Step(this.id, {this.optional = false});

  @override
  final String id;

  @override
  final bool optional;

  @override
  String title(BuildContext context) => id;

  @override
  Widget build(BuildContext context) => const SizedBox.shrink();
}

/// Pořadí kroků v 1.3.0+5 (Android, s katalogem hypo) — přesně to, podle
/// kterého se překládají stará čísla lidí s rozdělaným wizardem.
const _order130 = <String>[
  'welcome',
  'cgm_source',
  'cgm_connect',
  'battery',
  'dnd',
  'target_range',
  'thresholds',
  'sensor_lifetime',
  'rescue',
  'profile',
  'pen',
  'supplies',
  'appointment',
  'wearables',
  'summary',
  'whats_next',
];

WizardProgressResolution _resolve(String? saved, List<String> ids) =>
    WizardController.resolveSavedProgress(saved: saved, ids: ids);

void main() {
  const ids = <String>[
    'welcome',
    'cgm_source',
    'target_range',
    'thresholds',
    'summary',
  ];

  group('resolveSavedProgress — čistý překlad uložené hodnoty', () {
    test('nic uloženo ⇒ od začátku, nic se nezapisuje', () {
      for (final saved in <String?>[null, '', '   ']) {
        final r = _resolve(saved, ids);
        expect(r.index, 0, reason: 'saved=$saved');
        expect(r.idToPersist, isNull, reason: 'saved=$saved');
      }
    });

    test('uložené `id` ⇒ index TOHO kroku, nic se nezapisuje', () {
      final r = _resolve('target_range', ids);
      expect(r.index, 2);
      expect(r.idToPersist, isNull);

      expect(_resolve('welcome', ids).index, 0);
      expect(_resolve('summary', ids).index, 4);
    });

    test('🔴 staré číslo v rozsahu ⇒ týž krok + uložit zpět jako `id`', () {
      final r = _resolve('3', ids);
      expect(r.index, 3);
      expect(r.idToPersist, 'thresholds');

      final first = _resolve('0', ids);
      expect(first.index, 0);
      expect(first.idToPersist, 'welcome');

      final last = _resolve('4', ids);
      expect(last.index, 4);
      expect(last.idToPersist, 'summary');
    });

    test('staré číslo MIMO rozsah ⇒ od začátku, číslo se nahradí `id`', () {
      // 🪤 Dřív se ořezávalo na POSLEDNÍ krok — tj. rovnou na „Hotovo".
      // Číslo mimo rozsah znamená, že se pořadí změnilo a nevypovídá o ničem.
      final over = _resolve('5', ids);
      expect(over.index, 0);
      expect(over.idToPersist, 'welcome');

      final negative = _resolve('-1', ids);
      expect(negative.index, 0);
      expect(negative.idToPersist, 'welcome');
    });

    test('neznámé `id` (krok odstraněn) ⇒ ⛔ nepadá, od začátku, nezapisuje',
        () {
      final r = _resolve('zmizely_krok', ids);
      expect(r.index, 0);
      expect(r.idToPersist, isNull);
    });

    test('prázdný seznam kroků ⇒ index 0 bez zápisu (žádná výjimka)', () {
      final r = _resolve('3', const <String>[]);
      expect(r.index, 0);
      expect(r.idToPersist, isNull);
    });
  });

  group('WizardController.restoreProgress — s úložištěm', () {
    late MockUserSettingsService settings;

    setUp(() {
      settings = createMockUserSettingsService();
    });

    List<WizardStep> steps() => const <WizardStep>[
          _Step('welcome'),
          _Step('cgm_source'),
          _Step('target_range'),
          _Step('thresholds', optional: true),
          _Step('summary', optional: true),
        ];

    test('uložené `id` ⇒ obnoví se ten krok, do úložiště se nesahá', () async {
      when(() => settings.getWizardProgressStepId())
          .thenAnswer((_) async => 'target_range');
      final c = WizardController(steps: steps(), settings: settings);

      await c.restoreProgress();

      expect(c.index, 2);
      expect(c.current.id, 'target_range');
      verifyNever(() => settings.setWizardProgressStepId(any()));
      c.dispose();
    });

    test('🔴 staré číslo ⇒ týž krok + HNED se přepíše na `id`', () async {
      when(() => settings.getWizardProgressStepId())
          .thenAnswer((_) async => '2');
      final c = WizardController(steps: steps(), settings: settings);

      await c.restoreProgress();

      expect(c.index, 2);
      expect(c.current.id, 'target_range');
      // Migrace proběhne při obnově, ⛔ ne až při dalším „Další" — dokud je
      // v úložišti číslo, každé další vložení kroku by ho přeložilo jinak.
      verify(() => settings.setWizardProgressStepId('target_range')).called(1);
      c.dispose();
    });

    test('neznámé `id` ⇒ od začátku, nepadá, nezapisuje', () async {
      when(() => settings.getWizardProgressStepId())
          .thenAnswer((_) async => 'krok_co_uz_neni');
      final c = WizardController(steps: steps(), settings: settings);

      await c.restoreProgress();

      expect(c.index, 0);
      expect(c.current.id, 'welcome');
      verifyNever(() => settings.setWizardProgressStepId(any()));
      c.dispose();
    });

    test('navigace ukládá `id` aktuálního kroku, ⛔ ne index', () async {
      final c = WizardController(steps: steps(), settings: settings);

      await c.next(); // 0 → 1
      await c.goTo(3); // → 3
      await c.back(); // → 2

      // 🪤 Jediný `verify` s `captureAny()`: mocktail označí ověřená volání
      // za „spotřebovaná", takže po třech dílčích `verify` by tu už nebylo
      // co zachytit. Přesný seznam v přesném pořadí.
      final captured = verify(
        () => settings.setWizardProgressStepId(captureAny()),
      ).captured;
      expect(captured, <String>['cgm_source', 'thresholds', 'target_range']);
      // Nikdy se neuložilo nic, co by šlo přečíst jako číslo (= starý formát).
      for (final v in captured) {
        expect(int.tryParse(v as String), isNull, reason: 'uloženo: $v');
      }
      c.dispose();
    });
  });

  group('🔴 vložení kroku doprostřed', () {
    late MockUserSettingsService settings;

    setUp(() {
      settings = createMockUserSettingsService();
    });

    test('⭐ uložené `id` ukazuje pořád na TÝŽ krok, i když se posunul index',
        () async {
      // Uživatel dojel na `target_range` (index 2) a appku zavřel…
      const before = <WizardStep>[
        _Step('welcome'),
        _Step('cgm_source'),
        _Step('target_range'),
        _Step('summary', optional: true),
      ];
      final c1 = WizardController(steps: before, settings: settings);
      await c1.goTo(2);
      final saved = verify(
        () => settings.setWizardProgressStepId(captureAny()),
      ).captured.last as String;
      expect(saved, 'target_range');
      c1.dispose();

      // …mezitím přišla aktualizace, která PŘED jeho krok vložila nový
      // povinný krok. Index `target_range` se posunul z 2 na 3.
      const after = <WizardStep>[
        _Step('welcome'),
        _Step('cgm_source'),
        _Step('novy_povinny_krok'),
        _Step('target_range'),
        _Step('summary', optional: true),
      ];
      when(() => settings.getWizardProgressStepId())
          .thenAnswer((_) async => saved);
      final c2 = WizardController(steps: after, settings: settings);
      await c2.restoreProgress();

      // ⭐ Pokračuje na `target_range` — ⛔ NE na `summary` (tam by ho poslal
      // starý index 2 + 1 = „o jeden dál", kdyby se místo `id` uložilo číslo
      // a krok se vložil před něj; tady by to znamenalo přeskočit cíl,
      // z něhož plynou prahy alarmů).
      expect(c2.index, 3);
      expect(c2.current.id, 'target_range');
      c2.dispose();
    });

    test('kontrast: staré ČÍSLO by po vložení kroku ukázalo na JINÝ krok',
        () {
      // Tohle je ta past. Číslo 2 před vložením = `target_range`,
      // po vložení = `novy_povinny_krok`. Překlad nemůže poznat rozdíl —
      // PROTO se `id` ukládá a číslo se migruje hned při první obnově.
      const after = <String>[
        'welcome',
        'cgm_source',
        'novy_povinny_krok',
        'target_range',
        'summary',
      ];
      final r = _resolve('2', after);
      expect(r.index, 2);
      expect(r.idToPersist, 'novy_povinny_krok');
    });

    test('odstranění kroku PŘED rozdělaným místem ⇒ `id` pořád sedí',
        () async {
      const after = <WizardStep>[
        _Step('welcome'),
        // `cgm_source` odstraněn
        _Step('target_range'),
        _Step('summary', optional: true),
      ];
      when(() => settings.getWizardProgressStepId())
          .thenAnswer((_) async => 'target_range');
      final c = WizardController(steps: after, settings: settings);
      await c.restoreProgress();
      expect(c.index, 1);
      expect(c.current.id, 'target_range');
      c.dispose();
    });
  });

  group('reálný registr kroků (buildWizardV2Steps)', () {
    const android = WizardStepContext(isAndroid: true, hasRescueCatalog: true);
    const ios = WizardStepContext(isAndroid: false, hasRescueCatalog: true);

    List<String> idsFor(WizardStepContext ctx) =>
        [for (final s in buildWizardV2Steps(ctx)) s.id];

    test('`id` jsou unikátní a ⛔ žádné není čistě číselné', () {
      final all = idsFor(android);
      expect(all.toSet().length, all.length, reason: 'duplicitní id: $all');
      for (final id in all) {
        expect(id.trim(), id, reason: 'id s mezerami: "$id"');
        expect(id, isNotEmpty);
        // 🪤 Číselné `id` by se nedalo odlišit od starého formátu (index).
        expect(int.tryParse(id), isNull, reason: 'číselné id: $id');
      }
    });

    test('⚠️ pořadí z 1.3.0+5 je pinnuté, dokud mají lidé v úložišti číslo',
        () {
      // Stará čísla se překládají podle DNEŠNÍHO pořadí. Kdyby se pořadí
      // změnilo dřív, než si lidé nainstalují 1.3.1+6 (která číslo přepíše
      // na `id`), přeložilo by se špatně. Když tenhle test spadne:
      //   • změnil(a) jsi pořadí / vložil(a) krok ⇒ rozmysli, jestli už je
      //     1.3.1+6 u všech; když ano, pin aktualizuj. Když ne, dej nový
      //     krok NA KONEC (jako 9. 9.) nebo počkej.
      expect(idsFor(android), _order130);
    });

    test('🔴 stará čísla z 1.3.0+5 se přeloží na správný krok (Android)', () {
      final ids = idsFor(android);
      // Hranice povinný/nepovinný blok — nejcitlivější místo.
      expect(_resolve('5', ids).idToPersist, 'target_range');
      expect(_resolve('6', ids).idToPersist, 'thresholds');
      // Poslední krok před přidáním „wearables" 9. 9. a po něm.
      expect(_resolve('13', ids).idToPersist, 'wearables');
      expect(_resolve('15', ids).idToPersist, 'whats_next');
      // Každé číslo v rozsahu ⇒ přesně `ids[n]`, žádný posun.
      for (var n = 0; n < ids.length; n++) {
        final r = _resolve('$n', ids);
        expect(r.index, n);
        expect(r.idToPersist, ids[n]);
      }
    });

    test('iOS: bez `battery`/`dnd` — číslo se překládá podle iOS seznamu', () {
      final ids = idsFor(ios);
      expect(ids, isNot(contains('battery')));
      expect(ids, isNot(contains('dnd')));
      // Na iOS bylo `target_range` na indexu 3 — a číslo vzniklo na iOS,
      // takže se překládá podle iOS seznamu, ⛔ ne podle Androidu.
      expect(_resolve('3', ids).idToPersist, 'target_range');
    });

    test('bez katalogu hypo (starší DI) chybí `rescue`, zbytek drží', () {
      const ctx = WizardStepContext(isAndroid: true);
      final ids = idsFor(ctx);
      expect(ids, isNot(contains('rescue')));
      expect(ids.length, _order130.length - 1);
      expect(_resolve('profile', ids).index, ids.indexOf('profile'));
    });
  });
}
