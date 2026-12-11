// ════════════════════════════════════════════════════════════════════════
// U12-6 (zkušebna U11, 18. 10. 2026): texty a drobné UI — bezpečná část.
//
// • B7  diakritika na obrazovce „Export pro lékaře" + český plurál
//       „Platí ještě 2 dny" (dřív „2 dní");
// • B8  nadpis Přehledu = popisek záložky (EN „Overview", ne „Dashboard"),
//       čip „před 3 min" přes l10n (dřív česky i v EN);
// • B10 konec průvodce a dialog před reportem slibují senzor / pero /
//       Garmin jen tomu, kdo je zvolil;
// • B11 jedno „Přidat pero" (dřív dvě pod sebou);
// • B12 písmo 200 %: list „+" pod stavovým řádkem (useSafeArea), dlaždice
//       pod sebou (dřív „hypoglykémi / i");
// • B15 „Používáte, ale není připojeno" jen u záměru „používám".
// ⛔ Mimo: B9 tykání notifikací, B13 texty alarmů, B17, názvy kanálů.
//
// DNES SPADNE → PO OPRAVĚ PROJDE (funkce / klíče l10n neexistují,
// zdrojové texty bez diakritiky).
//
//     cd mobile && flutter test test/presentation/u12_texty_a_drobnosti_2026_10_18_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/export/export_page.dart';
import 'package:mobile/presentation/pages/health/health_hub_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/whats_next_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';
import 'package:mobile/presentation/widgets/fab_akce_poradi.dart';
import 'package:mobile/presentation/widgets/fab_akce_sheet.dart';

String _src(String cesta) => File(cesta).readAsStringSync();

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  group('U12 B7 — Export pro lékaře (18. 10. 2026)', () {
    test('test_cesky_plural_dni_2026_10_18', () {
      expect(pocetDniCesky(1), '1 den');
      expect(pocetDniCesky(2), '2 dny');
      expect(pocetDniCesky(4), '4 dny');
      expect(pocetDniCesky(5), '5 dní');
      expect(pocetDniCesky(14), '14 dní');
      expect(pocetDniCesky(0), '0 dní');
    });

    test('test_texty_exportu_maji_diakritiku_2026_10_18', () {
      final src = _src('lib/presentation/pages/export/export_page.dart');
      for (final spatne in <String>[
        'Export pro lekare',
        'Report vygenerovan',
        'Otevrit v prohlizeci',
        'Sdilet odkaz',
        'Zkopirovat URL',
        'Glykemie za',
        "'Davky za",
        // (v komentáři se starý text cituje ⇒ hlídá se jen řetězec tlačítka)
        "'Exportovat inzulin (CSV)', ",
        r"'$d dni'",
        'dni s daty',
        'CGM prehled',
        "'Prumer'",
        'tisk pres',
        'Raw data export',
      ]) {
        expect(src, isNot(contains(spatne)), reason: spatne);
      }
      for (final dobre in <String>[
        'Export pro lékaře',
        'Report vygenerován',
        'Otevřít v prohlížeči',
        'Sdílet odkaz',
        r'Glykémie za $_days dní',
        r'Dávky za $_days dní',
        r"'$d dní'",
        'pocetDniCesky(zbyva.inDays)',
      ]) {
        expect(src, contains(dobre), reason: dobre);
      }
    });
  });

  group('U12 B8 — angličtina na Přehledu (18. 10. 2026)', () {
    test('test_nadpis_prehledu_je_popisek_zalozky_2026_10_18', () {
      final src = _src('lib/presentation/pages/dashboard/dashboard_page.dart');
      expect(src, contains('title: Text(l10n.navOverview),'));
      expect(src, isNot(contains('title: Text(l10n.dashboardTitle),')));
      expect(en.navOverview, 'Overview');
      expect(cs.navOverview, 'Přehled');
    });

    test('test_cip_stari_syncu_pres_l10n_2026_10_18', () {
      final src = _src('lib/presentation/pages/dashboard/dashboard_page.dart');
      expect(src, contains('text = l10n.cgmAgo(ago.inMinutes);'));
      expect(src, contains('text = l10n.u12AgoHours(ago.inHours);'));
      expect(src, contains('text = l10n.u12AgoDays(ago.inDays);'));
      expect(src, isNot(contains(r"text = 'před ${ago.inMinutes} min';")));
      expect(en.cgmAgo(3), '3 min ago');
      expect(en.u12AgoHours(2), '2 h ago');
      expect(en.u12AgoDays(4), '4 d ago');
      expect(cs.u12AgoHours(2), 'před 2 h');
      expect(sk.u12AgoDays(4), 'pred 4 d');
    });
  });

  group('U12 B10 — sliby jen podle volby (18. 10. 2026)', () {
    test('test_konec_pruvodce_bez_senzoru_a_bez_pera_2026_10_18', () {
      final r = WhatsNextStep.radky(
        cs,
        const WizardState(sensorType: 'none', penType: 'none'),
      );
      expect(r[0], cs.u12WizardNextNoSensor);
      expect(r[2], cs.u12WizardNextNoPen);
      expect(r.join(' '), isNot(contains('ze senzoru')));
      expect(r.join(' '), isNot(contains('z pera přiložením')));
    });

    test('test_konec_pruvodce_se_senzorem_a_perem_beze_zmeny_2026_10_18', () {
      final r = WhatsNextStep.radky(
        cs,
        const WizardState(sensorType: 'dexcom', penType: 'novopen6'),
      );
      expect(r, <String>[
        cs.wizardV2Next1,
        cs.wizardV2Next2,
        cs.wizardV2Next3,
        cs.wizardV2Next4,
      ]);
      // Bez průvodce kolem (null) ⇒ původní texty.
      expect(WhatsNextStep.radky(cs, null)[0], cs.wizardV2Next1);
    });

    test('test_dialog_pred_reportem_pero_a_garmin_jen_kdyz_je_uzivatel_ma_2026_10_18',
        () {
      final nic = radyPredReportem(
        penType: 'none',
        pocetPer: 0,
        zamery: const <String, String>{},
      );
      expect(nic.pero, isFalse);
      expect(nic.garmin, isFalse);

      final vse = radyPredReportem(
        penType: 'novopen6',
        pocetPer: 1,
        zamery: const <String, String>{'garmin': 'use'},
      );
      expect(vse.pero, isTrue);
      expect(vse.garmin, isTrue);

      // Pero v telefonu, i když typ v průvodci „none" ⇒ rada o skenu.
      expect(
        radyPredReportem(
          penType: 'none',
          pocetPer: 2,
          zamery: const <String, String>{'garmin': 'pause'},
        ),
        (pero: true, garmin: false),
      );
      // Nečitelný typ ⇒ jako dřív (fail-open).
      expect(
        radyPredReportem(
          penType: null,
          pocetPer: 0,
          zamery: const <String, String>{},
        ).pero,
        isTrue,
      );
    });

    test('test_dialog_pred_reportem_pouziva_rady_2026_10_18', () {
      final src = _src('lib/presentation/pages/export/export_page.dart');
      expect(src, contains('if (rady.pero) ...['));
      expect(src, contains('if (rady.garmin) ...['));
      // ⚖️ Potvrzení sdílení (veřejný odkaz) zůstává VŽDY.
      expect(src, contains("_dialogSection('🔗 Vznikne veřejný odkaz',"));
    });
  });

  group('U12 B11 — jedno „Přidat pero" (18. 10. 2026)', () {
    test('test_druhe_tlacitko_jen_kdyz_uz_nejake_pero_je_2026_10_18', () {
      final src = _src('lib/presentation/pages/insulin/insulin_pens_page.dart');
      final i = src.indexOf("key: const Key('insulin_pens_pridat'),");
      expect(i, greaterThan(0));
      final pred = src.substring(i - 200, i);
      expect(pred, contains('if (state.penConfigs.isNotEmpty)'));
      // Prázdný stav dál nabízí „Přidat pero" (jediné tlačítko).
      expect(src, contains("key: const Key('insulin_pens_empty'),"));
    });
  });

  group('U12 B12 — písmo 200 % (18. 10. 2026)', () {
    test('test_list_plus_respektuje_stavovy_radek_2026_10_18', () {
      final src = _src('lib/presentation/widgets/main_scaffold.dart');
      expect(src, contains('useSafeArea: true,'));
    });

    Future<void> pumpList(WidgetTester tester, double meritko) async {
      tester.view.physicalSize = const Size(1200, 6000);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (c) => MediaQuery(
              data: MediaQuery.of(c).copyWith(
                textScaler: TextScaler.linear(meritko),
              ),
              child: Scaffold(
                body: FabAkceSheet(
                  definice: <FabAkceDef>[
                    for (final id in FabAkceIds.vychoziPoradi)
                      FabAkceDef(
                        id: id,
                        icon: Icons.circle_outlined,
                        color: Colors.red,
                        background: Colors.black12,
                        title: 'T-$id',
                        subtitle: 'Zaznamenat hypoglykémii',
                        onTap: () {},
                      ),
                  ],
                  rozvrzeni: FabAkceRozvrzeni.vychozi,
                  onZmena: (_) {},
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
    }

    testWidgets('test_pri_200_procentech_dlazdice_pod_sebou_2026_10_18',
        (tester) async {
      await pumpList(tester, 2);
      final hypo = tester.getTopLeft(find.text('T-${FabAkceIds.hypo}'));
      final tlak = tester.getTopLeft(find.text('T-${FabAkceIds.tlak}'));
      expect(tlak.dy, greaterThan(hypo.dy), reason: 'pod sebou');
      expect((tlak.dx - hypo.dx).abs(), lessThan(1), reason: 'stejný okraj');
    });

    testWidgets('test_pri_beznem_pismu_dlazdice_vedle_sebe_jako_drive_2026_10_18',
        (tester) async {
      await pumpList(tester, 1);
      final hypo = tester.getTopLeft(find.text('T-${FabAkceIds.hypo}'));
      final tlak = tester.getTopLeft(find.text('T-${FabAkceIds.tlak}'));
      expect((tlak.dy - hypo.dy).abs(), lessThan(1), reason: 'vedle sebe');
      expect(tlak.dx, greaterThan(hypo.dx));
    });
  });

  group('U12 B15 — Zdraví & wearables (18. 10. 2026)', () {
    DataSource zdroj(DataSourceIntent? intent) => DataSource(
          key: 'oura',
          label: 'Oura',
          state: DataSourceState.notConnected,
          intent: intent,
          connected: false,
        );

    test('test_nezvolene_neni_pouzivate_2026_10_18', () {
      expect(nepripojenoUzivatelPouziva(zdroj(null)), isFalse);
      expect(nepripojenoUzivatelPouziva(zdroj(DataSourceIntent.pause)), isFalse);
      expect(nepripojenoUzivatelPouziva(zdroj(DataSourceIntent.use)), isTrue);
      expect(cs.u12DataSourceStateNotConnectedNoIntent, 'Nepřipojeno');
      expect(cs.dataSourceStateNotConnected, contains('Používáte'));
    });
  });
}
