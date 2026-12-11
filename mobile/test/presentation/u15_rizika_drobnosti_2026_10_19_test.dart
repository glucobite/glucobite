// ════════════════════════════════════════════════════════════════════════
// U15 (19. 10. 2026): rizika a drobnosti (mobil).
//
// ⛔ Na dnešním kódu (větev u15 z `b8f8d1da`, APK 1.33.0+47) SPADNE:
//   • K-U10-1: `fab_akce_definice.dart` / `fabAkceDefinice` / `FabAkceCile`
//     neexistují (kompilace) — definice dlaždic byly jen uvnitř
//     `main_scaffold._openActionSheet` a vazbu ID ⇒ akce hlídal jen
//     řetězcový test; v listu `defs[id]!`.
//   • K-U14-2: `TextyAlarmu.rizikoveOkno` / `poJidleTelo` / `hodinyCarkou`
//     neexistují; notifikace id 33 a „CGM: x.y" po jídle s tečkou.
//   • U3 rod tlačítek: „Vyměnil jsem náplň", „Doplnil jsem",
//     „Gramáž jsem ověřil(a)", sync „nechtěl(a)", „jsem … nenašel".
// ✅ Po U15 projde.
//
// ⛔ Testy nesahají na výpočet dávky, IOB ani podmínky alarmů — jen na to,
// co uživatel čte, a na to, že list pod „+" (🔴 s Hypo) nespadne.
// ⚠️ NE `pumpAndSettle` (režim úprav listu animuje opakovaně).
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/texty_alarmu.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/fab_akce_definice.dart';
import 'package:mobile/presentation/widgets/fab_akce_poradi.dart';
import 'package:mobile/presentation/widgets/fab_akce_sheet.dart';

String _src(String p) => File(p).readAsStringSync();

/// Definice z JEDINÉ funkce (jako `main_scaffold`), akce se zapisují.
List<FabAkceDef> _skutecneDefinice(List<String> log) => fabAkceDefinice(
      l10n: lookupAppLocalizations(const Locale('cs')),
      accent: AccentPalette.copper,
      zavriList: () => log.add('zavri'),
      otevriHypo: () async => log.add('hypo'),
      otevriPero: () async => log.add('pero'),
      otevriTrasu: (t) => log.add('trasa:$t'),
    );

Future<void> _pumpSheet(
  WidgetTester tester,
  List<FabAkceDef> definice, {
  FabAkceRozvrzeni rozvrzeni = FabAkceRozvrzeni.vychozi,
}) async {
  tester.view.physicalSize = const Size(1200, 3000);
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: FabAkceSheet(
          definice: definice,
          rozvrzeni: rozvrzeni,
          onZmena: (_) {},
        ),
      ),
    ),
  );
  await tester.pump();
}

void main() {
  // ─────────────────────────────────────────── K-U10-1 dlaždice pod „+" ──
  group('🔴 K-U10-1 — definice dlaždic na jednom místě', () {
    test('test_id_definic_odpovidaji_vychozimu_poradi_2026_10_19', () {
      final ids = _skutecneDefinice(<String>[]).map((d) => d.id).toList();
      expect(ids, FabAkceIds.vychoziPoradi);
      expect(ids, contains(FabAkceIds.hypo));
    });

    test('test_kazda_dlazdice_zavre_list_a_otevre_svuj_cil_2026_10_19',
        () async {
      // Tabulka ID ⇒ cíl (⛔ beze změny proti 1.31.1 / U10).
      const ocekavane = <String, String>{
        FabAkceIds.hypo: 'hypo',
        FabAkceIds.tlak: 'trasa:/blood-pressure',
        FabAkceIds.glykemie: 'trasa:/manual-glucose',
        FabAkceIds.inzulin: 'trasa:/insulin-entry',
        FabAkceIds.korekce: 'trasa:/korekce',
        FabAkceIds.pero: 'pero',
        FabAkceIds.jidlo: 'trasa:/quick-add',
        FabAkceIds.jidloAi: 'trasa:/meal-ai',
        FabAkceIds.jidloRucne: 'trasa:/meal-manual',
      };
      for (final e in ocekavane.entries) {
        final log = <String>[];
        final d = _skutecneDefinice(log).firstWhere((d) => d.id == e.key);
        d.onTap();
        await Future<void>.delayed(Duration.zero);
        expect(log, <String>['zavri', e.value], reason: e.key);
      }
    });

    test('test_main_scaffold_bere_definice_z_funkce_2026_10_19', () {
      final s = _src('lib/presentation/widgets/main_scaffold.dart');
      expect(s, contains('fabAkceDefinice('));
      expect(s, contains('zavriList: () => Navigator.pop(ctx)'));
      expect(
        s,
        contains('otevriHypo: () => RescueDialog.show(context, cgmValue: null)'),
      );
      expect(s, contains('otevriPero: () => showPenScanSheet(context)'));
      // Definice už nejsou napsané ručně v main_scaffold.
      expect(s, isNot(contains('FabAkceDef(')));
      expect(
        _src('lib/presentation/widgets/fab_akce_sheet.dart'),
        isNot(contains('defs[id]!')),
      );
    });

    testWidgets(
        'test_chybejici_definice_list_se_otevre_a_hypo_je_tam_2026_10_19',
        (tester) async {
      final bezDvou = _skutecneDefinice(<String>[])
          .where(
            (d) => d.id != FabAkceIds.tlak && d.id != FabAkceIds.korekce,
          )
          .toList();
      await _pumpSheet(tester, bezDvou);
      expect(tester.takeException(), isNull);
      expect(find.byKey(const ValueKey<String>('fab_akce_hypo')), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('fab_akce_tlak')), findsNothing);
      expect(find.byKey(const Key('fab_akce_korekce')), findsNothing);
      expect(
        find.byKey(const ValueKey<String>('fab_akce_glykemie')),
        findsOneWidget,
      );

      // Režim úprav taky nespadne.
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(
        find.byKey(const ValueKey<String>('fab_uprava_zamek_hypo')),
        findsOneWidget,
      );
    });

    testWidgets('test_hypo_klepnuti_vola_hypo_akci_v_listu_2026_10_19',
        (tester) async {
      final log = <String>[];
      await _pumpSheet(tester, _skutecneDefinice(log));
      await tester.tap(find.byKey(const ValueKey<String>('fab_akce_hypo')));
      await tester.pump();
      expect(log, <String>['zavri', 'hypo']);
    });
  });

  // ──────────────────────────────── K-U14-2 desetinná čárka v notifikacích ──
  group('🟡 K-U14-2 — notifikace s desetinnou čárkou', () {
    test('test_rizikove_okno_s_carkou_2026_10_19', () {
      final t = TextyAlarmu.rizikoveOkno(value: 4.6);
      expect(t.title, '🕐 Rizikové okno pro hypo');
      expect(
        t.body,
        'Jste v rizikovém okně pro hypo a glykémie klesá (4,6 mmol/L) — '
        'mrkněte na to. (Orientační signál, ne lékařská rada.)',
      );
    });

    test('test_po_jidle_cgm_s_carkou_2026_10_19', () {
      expect(
        TextyAlarmu.poJidleTelo(mealName: 'Rohlík', cgm: 9.43),
        'Jídlo: Rohlík | CGM: 9,4 mmol/L',
      );
      expect(TextyAlarmu.poJidleTelo(mealName: 'Rohlík'), 'Jídlo: Rohlík');
      expect(hodinyCarkou(90), '1,5 h');
    });

    test('test_zdroj_pozadi_bez_tecky_id_a_kanal_beze_zmeny_2026_10_19', () {
      final s = _src('lib/core/services/background_cgm_service.dart');
      expect(s, isNot(contains('toStringAsFixed(1)} mmol/L')));
      expect(s, contains('TextyAlarmu.rizikoveOkno(value: value)'));
      expect(
        s,
        contains('TextyAlarmu.poJidleTelo(mealName: mealName, cgm: cgm)'),
      );
      // ⛔ ID a kanál rizikového okna beze změny.
      expect(
        RegExp(r'id: 33,\s*channelId: _proactiveHypoWindowChannelId,')
            .hasMatch(s),
        isTrue,
      );
    });
  });

  // ─────────────────────────────── K-U14-3 formát generovaných l10n ──
  group('🟡 K-U14-3 — generované l10n ve tvaru dart format', () {
    // Python `tool/l10n_gen.py --check` (3 rozdíly ⇒ 0) se tu pustit nedá;
    // hlídá se aspoň, že žádná větev pluralu není delší než 80 sloupců
    // (dart format by ji zalomil ⇒ build by soubory přepsal).
    test('test_vetve_pluralu_jsou_zalomene_jako_dart_format_2026_10_19', () {
      final vetev = RegExp(r"^      (zero|one|two|few|many|other): '");
      for (final loc in <String>['cs', 'en', 'sk']) {
        final radky = _src('lib/l10n/app_localizations_$loc.dart').split('\n');
        for (final r in radky) {
          if (vetev.hasMatch(r)) {
            expect(r.length <= 80, isTrue, reason: '$loc: $r');
          }
        }
      }
      expect(_src('tool/l10n_gen.py'), contains('def dart_len(line):'));
    });
  });

  // ───────────────────────────────────────── U3 rod tlačítek / „(a)" ──
  group('🟡 U3 — bez rodových tvarů', () {
    Map<String, dynamic> arb(String loc) =>
        jsonDecode(_src('lib/l10n/app_$loc.arb')) as Map<String, dynamic>;

    test('test_tlacitka_bez_rodu_cs_2026_10_19', () {
      final cs = arb('cs');
      expect(cs['insulinPensCartridgeChanged'], 'Náplň vyměněna');
      expect(cs['insulinPensNeedleChanged'], 'Jehla vyměněna');
      expect(cs['suppliesRestockButton'], 'Doplněno');
      expect(cs['suppliesRestockTitle'], 'Doplnění zásob');
      expect(cs['supplyUsedOne'], '−1 · Vyměněno');
      expect(cs['rescueItemGramsVerify'], 'Gramáž ověřena na obalu');
      expect(
        cs['insulinPensTrackingOffHint'] as String,
        contains('„Náplň vyměněna"'),
      );
    });

    test('test_zadny_text_cs_sk_s_rodem_a_ani_jsem_som_2026_10_19', () {
      final rod = RegExp(r'\p{L}l\(a\)', unicode: true);
      for (final loc in <String>['cs', 'sk']) {
        for (final e in arb(loc).entries) {
          if (e.key.startsWith('@') || e.value is! String) continue;
          final v = e.value as String;
          expect(rod.hasMatch(v), isFalse, reason: '$loc ${e.key}: $v');
          expect(
            RegExp(r'(^|\s)(jsem|som)(\s|$)').hasMatch(v),
            isFalse,
            reason: '$loc ${e.key}: $v',
          );
        }
      }
    });

    test('test_sync_smazana_lecba_bez_rodu_2026_10_19', () {
      final s = _src('lib/data/remote/sync_service.dart');
      expect(s, isNot(contains('nechtěl(a)')));
      // ⭐ l10n (17. 11. 2026): věta je v ARB (cs beze změny).
      expect(s, contains('l.rescueDeletedElsewhereBody(kdy, gramy)'));
      final cs = _src('lib/l10n/app_cs.arb');
      expect(cs, isNot(contains('nechtěl(a)')));
      expect(cs, contains('nebyl váš záměr, zapište léčbu znovu.'));
    });
  });
}
