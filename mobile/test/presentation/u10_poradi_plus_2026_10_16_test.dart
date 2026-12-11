// ════════════════════════════════════════════════════════════════════════
// U10 (majitel 16. 10. 2026): vlastní pořadí a skrývání dlaždic pod „+".
//
// „pod tlačítkem + mít možnost si popřesouvat volby podle sebe — dlouhé
// podržení, všechny se rozklepou a můžeš si je uspořádat" + „skrývání taky".
//
// ⛔ Na dnešním kódu (main 03c66f02, APK 1.31.1) SPADNE: `fab_akce_poradi.dart` ani
// `fab_akce_sheet.dart` neexistují (kompilace), klíče `u10…` v l10n nejsou,
// `PrefKeys.fabAkcePoradi` / `fabAkceTipZobrazen` nejsou a `main_scaffold`
// staví dlaždice napevno (bez `FabAkceSheet`).
// ✅ Po U10 projde.
//
// ⛔ Testy nesahají na výpočet dávky ani alarmy — skrytí jen nezobrazí
// dlaždici, ⛔ nemění, co dělá.
// ⚠️ NE `pumpAndSettle`: v režimu úprav se dlaždice „kývají" (opakovaná
// animace) ⇒ pumpAndSettle by visel.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/fab_akce_poradi.dart';
import 'package:mobile/presentation/widgets/fab_akce_sheet.dart';

const List<String> _predU8 = <String>[
  FabAkceIds.hypo,
  FabAkceIds.tlak,
  FabAkceIds.glykemie,
  FabAkceIds.inzulin,
  FabAkceIds.korekce,
  FabAkceIds.pero,
  FabAkceIds.jidlo,
];

List<FabAkceDef> _definice(List<String> klepnuto) => <FabAkceDef>[
      for (final id in FabAkceIds.vychoziPoradi)
        FabAkceDef(
          id: id,
          icon: Icons.circle_outlined,
          color: Colors.red,
          background: Colors.black12,
          title: 'T-$id',
          subtitle: 'S-$id',
          onTap: () => klepnuto.add(id),
        ),
    ];

Future<void> _pumpSheet(
  WidgetTester tester, {
  required FabAkceRozvrzeni rozvrzeni,
  List<FabAkceRozvrzeni>? zmeny,
  List<String>? klepnuto,
  bool ukazTip = false,
  bool bezAnimaci = false,
}) async {
  tester.view.physicalSize = const Size(1200, 3000);
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  Widget sheet = FabAkceSheet(
    definice: _definice(klepnuto ?? <String>[]),
    rozvrzeni: rozvrzeni,
    ukazTip: ukazTip,
    onZmena: (r) => zmeny?.add(r),
  );
  if (bezAnimaci) {
    sheet = Builder(
      builder: (c) => MediaQuery(
        data: MediaQuery.of(c).copyWith(disableAnimations: true),
        child: FabAkceSheet(
          definice: _definice(klepnuto ?? <String>[]),
          rozvrzeni: rozvrzeni,
          ukazTip: ukazTip,
          onZmena: (r) => zmeny?.add(r),
        ),
      ),
    );
  }
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: sheet),
    ),
  );
  await tester.pump();
}

void main() {
  // ───────────────────────────────────────────── logika pořadí ──
  group('U10 pořadí a skrývání (logika)', () {
    test('vychozi_poradi_jako_pred_u8_a_nove_na_konci_2026_10_16', () {
      expect(FabAkceIds.vychoziPoradi.sublist(0, 7), _predU8);
      expect(FabAkceIds.vychoziPoradi.sublist(7), <String>[
        FabAkceIds.jidloAi,
        FabAkceIds.jidloRucne,
      ]);
      expect(FabAkceRozvrzeni.vychozi.poradi, FabAkceIds.vychoziPoradi);
      expect(FabAkceRozvrzeni.vychozi.skryte, isEmpty);
    });

    test('vychozi_rozlozeni_radku_je_dnesni_2026_10_16', () {
      expect(
        rozlozDoRadku(FabAkceRozvrzeni.vychozi.viditelne),
        <List<String>>[
          <String>[FabAkceIds.hypo, FabAkceIds.tlak],
          <String>[FabAkceIds.glykemie, FabAkceIds.inzulin],
          <String>[FabAkceIds.korekce],
          <String>[FabAkceIds.pero, FabAkceIds.jidlo],
          <String>[FabAkceIds.jidloAi, FabAkceIds.jidloRucne],
        ],
      );
    });

    test('hypo_nejde_skryt_ani_z_ulozenych_dat_2026_10_16', () {
      final r = FabAkceRozvrzeni.vychozi
          .nastavSkryti(FabAkceIds.hypo, skryt: true);
      expect(r.jeSkryta(FabAkceIds.hypo), isFalse);
      expect(FabAkceRozvrzeni.lzeSkryt(FabAkceIds.hypo), isFalse);
      // Podvržená / poškozená data se skrytým hypem ⇒ hypo zůstane vidět.
      final z = FabAkceRozvrzeni.decode(
        '{"v":1,"order":["tlak","hypo"],"hidden":["hypo","tlak"]}',
      );
      expect(z.jeSkryta(FabAkceIds.hypo), isFalse);
      expect(z.viditelne, contains(FabAkceIds.hypo));
      expect(z.jeSkryta(FabAkceIds.tlak), isTrue);
    });

    test('nezname_id_ignorovat_chybejici_na_konec_viditelne_2026_10_16', () {
      final r = FabAkceRozvrzeni.decode(
        '{"v":1,"order":["jidlo","zrusena_dlazdice","hypo","jidlo"],'
        '"hidden":["zrusena_dlazdice"]}',
      );
      expect(r.poradi.first, FabAkceIds.jidlo);
      expect(r.poradi[1], FabAkceIds.hypo);
      expect(r.poradi.contains('zrusena_dlazdice'), isFalse);
      expect(r.poradi.length, FabAkceIds.vychoziPoradi.length);
      // Doplněné dlaždice jdou na KONEC ve výchozím pořadí a jsou vidět.
      expect(r.poradi.sublist(2), <String>[
        FabAkceIds.tlak,
        FabAkceIds.glykemie,
        FabAkceIds.inzulin,
        FabAkceIds.korekce,
        FabAkceIds.pero,
        FabAkceIds.jidloAi,
        FabAkceIds.jidloRucne,
      ]);
      expect(r.skryte, isEmpty);
    });

    test('necitelna_data_vychozi_2026_10_16', () {
      expect(FabAkceRozvrzeni.decode(null), FabAkceRozvrzeni.vychozi);
      expect(FabAkceRozvrzeni.decode('{'), FabAkceRozvrzeni.vychozi);
      expect(FabAkceRozvrzeni.decode('[1,2]'), FabAkceRozvrzeni.vychozi);
    });

    test('presun_a_skryti_roundtrip_2026_10_16', () {
      final r = FabAkceRozvrzeni.vychozi
          .presun(8, 0) // Jídlo ručně na začátek
          .nastavSkryti(FabAkceIds.tlak, skryt: true);
      expect(r.poradi.first, FabAkceIds.jidloRucne);
      expect(r.viditelne.contains(FabAkceIds.tlak), isFalse);
      expect(FabAkceRozvrzeni.decode(r.encode()), r);
    });

    test('ulozeni_v_prefs_a_obnovit_vychozi_2026_10_16', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      expect(FabAkceUloziste.nacti(prefs), FabAkceRozvrzeni.vychozi);
      final r = FabAkceRozvrzeni.vychozi.presun(6, 0);
      await FabAkceUloziste.uloz(prefs, r);
      expect(prefs.getString(PrefKeys.fabAkcePoradi), isNotNull);
      expect(FabAkceUloziste.nacti(prefs), r);
      await FabAkceUloziste.uloz(prefs, FabAkceRozvrzeni.vychozi);
      expect(prefs.getString(PrefKeys.fabAkcePoradi), isNull);
    });

    test('tip_jen_jednou_2026_10_16', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      expect(await FabAkceUloziste.tipPoprve(prefs), isTrue);
      expect(await FabAkceUloziste.tipPoprve(prefs), isFalse);
      expect(await FabAkceUloziste.tipPoprve(prefs), isFalse);
    });

    test('pri_prepnuti_uctu_se_maze_2026_10_16', () {
      expect(AccountSwitchCleanup.prefsOsobni, contains(PrefKeys.fabAkcePoradi));
      expect(
        AccountSwitchCleanup.prefsOsobni,
        contains(PrefKeys.fabAkceTipZobrazen),
      );
    });
  });

  // ───────────────────────────────────────────── list „+" ──
  group('U10 list pod „+" (widget)', () {
    testWidgets('dlouhe_podrzeni_zapne_rezim_uprav_2026_10_16',
        (tester) async {
      final klepnuto = <String>[];
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi,
        klepnuto: klepnuto,
      );
      expect(find.byKey(const Key('fab_uprava_hotovo')), findsNothing);
      await tester.longPress(find.text('T-glykemie'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byKey(const Key('fab_uprava_hotovo')), findsOneWidget);
      expect(find.byKey(const Key('fab_uprava_vychozi')), findsOneWidget);
      expect(find.text('Hotovo'), findsOneWidget);
      expect(find.text('Obnovit výchozí'), findsOneWidget);
      // ⛔ Podržení nic neotevřelo.
      expect(klepnuto, isEmpty);
      // Režim úprav: ťuknutí na řádek nic nespustí.
      await tester.tap(find.text('T-pero'));
      await tester.pump();
      expect(klepnuto, isEmpty);
    });

    testWidgets('mimo_rezim_uprav_tuknuti_spusti_akci_2026_10_16',
        (tester) async {
      final klepnuto = <String>[];
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi,
        klepnuto: klepnuto,
      );
      await tester.tap(find.text('T-hypo'));
      await tester.pump();
      expect(klepnuto, <String>[FabAkceIds.hypo]);
    });

    testWidgets('hypo_v_rezimu_uprav_nema_skryti_jen_zamek_2026_10_16',
        (tester) async {
      await _pumpSheet(tester, rozvrzeni: FabAkceRozvrzeni.vychozi);
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      expect(find.byKey(const Key('fab_uprava_skryt_hypo')), findsNothing);
      expect(find.byKey(const Key('fab_uprava_zamek_hypo')), findsOneWidget);
      expect(find.byKey(const Key('fab_uprava_skryt_tlak')), findsOneWidget);
    });

    testWidgets('skryti_a_hotovo_dlazdice_zmizi_paticka_ukaze_2026_10_16',
        (tester) async {
      final zmeny = <FabAkceRozvrzeni>[];
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi,
        zmeny: zmeny,
      );
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('fab_uprava_skryt_tlak')));
      await tester.pump();
      expect(zmeny.last.jeSkryta(FabAkceIds.tlak), isTrue);
      // V režimu úprav skrytá dlaždice zůstává vidět (zašedlá).
      expect(find.text('T-tlak'), findsOneWidget);
      await tester.tap(find.byKey(const Key('fab_uprava_hotovo')));
      await tester.pump();
      expect(find.text('T-tlak'), findsNothing);
      expect(find.text('T-hypo'), findsOneWidget);
      // DK11: nic nezmizí potichu.
      expect(find.byKey(const Key('fab_skryte_paticka')), findsOneWidget);
      expect(find.textContaining('Skryté dlaždice: 1'), findsOneWidget);
    });

    testWidgets('sipka_dolu_presune_bez_tazeni_2026_10_16', (tester) async {
      final zmeny = <FabAkceRozvrzeni>[];
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi,
        zmeny: zmeny,
      );
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('fab_uprava_dolu_hypo')));
      await tester.pump();
      expect(zmeny.last.poradi.sublist(0, 2), <String>[
        FabAkceIds.tlak,
        FabAkceIds.hypo,
      ]);
      await tester.tap(find.byKey(const Key('fab_uprava_nahoru_hypo')));
      await tester.pump();
      expect(zmeny.last.poradi, FabAkceIds.vychoziPoradi);
    });

    testWidgets('obnovit_vychozi_vrati_poradi_i_skryte_2026_10_16',
        (tester) async {
      final zmeny = <FabAkceRozvrzeni>[];
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi
            .presun(8, 0)
            .nastavSkryti(FabAkceIds.pero, skryt: true),
        zmeny: zmeny,
      );
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('fab_uprava_vychozi')));
      await tester.pump();
      expect(zmeny.last, FabAkceRozvrzeni.vychozi);
    });

    testWidgets('tip_se_ukaze_jen_kdyz_ma_2026_10_16', (tester) async {
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi,
        ukazTip: true,
      );
      expect(find.byKey(const Key('fab_tip_poradi')), findsOneWidget);
      expect(find.textContaining('podržením dlaždice'), findsOneWidget);
      await _pumpSheet(tester, rozvrzeni: FabAkceRozvrzeni.vychozi);
      expect(find.byKey(const Key('fab_tip_poradi')), findsNothing);
    });

    testWidgets('omezit_animace_bez_kyvani_2026_10_16', (tester) async {
      await _pumpSheet(
        tester,
        rozvrzeni: FabAkceRozvrzeni.vychozi,
        bezAnimaci: true,
      );
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      // Bez opakované animace se nic dalšího neplánuje.
      expect(tester.binding.hasScheduledFrame, isFalse);
      expect(find.byKey(const Key('fab_uprava_hotovo')), findsOneWidget);
    });

    testWidgets('s_animacemi_se_dlazdice_kyvaji_2026_10_16', (tester) async {
      await _pumpSheet(tester, rozvrzeni: FabAkceRozvrzeni.vychozi);
      await tester.tap(find.byKey(const Key('fab_upravit')));
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      expect(tester.binding.hasScheduledFrame, isTrue);
      // Hotovo kývání zastaví.
      await tester.tap(find.byKey(const Key('fab_uprava_hotovo')));
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      expect(tester.binding.hasScheduledFrame, isFalse);
    });
  });

  // ───────────────────────────────────────────── zdrojový kód ──
  group('U10 napojení v main_scaffold (zdrojový kód)', () {
    final scaffold =
        File('lib/presentation/widgets/main_scaffold.dart').readAsStringSync();
    // U15 / K-U10-1 (19. 10. 2026): definice dlaždic přesunuty do
    // `fab_akce_definice.dart` (vazbu ID ⇒ cíl hlídá funkčně
    // `u15_rizika_drobnosti_2026_10_19_test.dart`, skupina K-U10-1;
    // K-U15-2 28. 10. 2026: dřív odkaz na neexistující soubor).
    final definice = File('lib/presentation/widgets/fab_akce_definice.dart')
        .readAsStringSync();

    test('list_pod_plus_je_fab_akce_sheet_2026_10_16', () {
      expect(scaffold, contains('FabAkceSheet('));
      expect(scaffold, contains('FabAkceUloziste.nacti('));
      expect(scaffold, contains('FabAkceUloziste.tipPoprve('));
      // Všech 9 dlaždic má definici s id.
      for (final id in <String>[
        'FabAkceIds.hypo',
        'FabAkceIds.tlak',
        'FabAkceIds.glykemie',
        'FabAkceIds.inzulin',
        'FabAkceIds.korekce',
        'FabAkceIds.pero',
        'FabAkceIds.jidlo,',
        'FabAkceIds.jidloAi',
        'FabAkceIds.jidloRucne',
      ]) {
        expect(definice, contains('id: $id'), reason: id);
      }
    });

    test('akce_dlazdic_beze_zmeny_2026_10_16', () {
      expect(scaffold, contains('RescueDialog.show(context, cgmValue: null)'));
      expect(scaffold, contains('context.push(trasa)'));
      expect(scaffold, contains('showPenScanSheet(context)'));
      expect(definice, contains("tlak = '/blood-pressure'"));
      expect(definice, contains("glykemie = '/manual-glucose'"));
      expect(definice, contains("inzulin = '/insulin-entry'"));
      expect(definice, contains("korekce = '/korekce'"));
      expect(definice, contains("jidlo = '/quick-add'"));
      expect(definice, contains('jidloAi = kJidloSAiRoute'));
      expect(definice, contains('jidloRucne = kJidloBezKataloguRoute'));
    });
  });
}
