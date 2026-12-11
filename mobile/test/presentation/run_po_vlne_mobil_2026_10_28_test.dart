// GlucoBite Open - VEREJNA NAHRADA testu (tools/export/nahrady-core.toml):
// bez kontrol zdrojaku ovladacu Libre NFC / BLE (ve verejne verzi nejsou).
// 🩸 Run po vlně — mobil (28. 10. 2026). ⛔⛔ Výpočet dávky / IOB se NEMĚNÍ:
// všechno níž je ZOBRAZENÍ (texty, počet pro varování, desetinná čárka) nebo
// konfigurace buildu. „Dnes spadne → po opravě projde":
//  D-1  `libre_api` × `libre_ble` ve stejné sekundě = TÝŽ senzor ⇒ dřív
//       nepravdivé „nevíme — nepodařilo dohledat"; dva různé ⇒ vlastní věta.
//  D-3  počet dávek v karanténě bral bazál, průtok pera i `odmitnuto`.
//  D-4  pruh karantény při chybě čtení zmizel potichu; řádek zdroje a
//       varování karantény čekaly bez limitu.
//  D-5  stavy bez návrhu dávky neměly varování O-6 / pero neznámé dávky.
//  D-9  řádek zdroje = zdroj hodnoty kalkulačky (dvě CGM), didUpdateWidget.
//  ZK-8 přihlášení ukazovalo syrovou chybu 422.
//  1613 rod „(a)" ve vykání; 1611 desetinná čárka mmol/L v UI.
//  VV-B8 / VV-B5 / VV-B13 / PA-1 / K-U15-2.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/core/utils/mmol_text.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';
import 'package:mobile/presentation/widgets/zdroj_glykemie_davky_radek.dart';

import '../_otisky_majitele.dart' as om;

Widget _obal(Widget w, {String jazyk = 'cs'}) => MaterialApp(
      locale: Locale(jazyk),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: w),
    );

String _src(String p) => File(p).readAsStringSync();

/// DB, jejíž karanténa nejde přečíst (D-4 a).
class _RozbitaKarantenaDb extends AppDatabase {
  _RozbitaKarantenaDb() : super.forTesting(NativeDatabase.memory());

  @override
  Future<List<Map<String, Object?>>> radkyKaranteny() async =>
      throw StateError('db nejde cist');
}

void main() {
  // ═════════════════════════════════════════════════════════════════════
  group('D-1 — stejný senzor, různé kódy', () {
    test('d1_libre_api_a_libre_ble_stejna_sekunda_je_libre_2026_10_28', () {
      final radky = [
        (source: 'libre_api', isCalibration: false),
        (source: 'libre_ble', isCalibration: false),
      ];
      expect(
        vyberZdrojGlykemieKarty(radky, zGlukometru: false),
        isNotNull,
        reason: 'dnes: dva kódy = „nevíme", přitom je to TÝŽ senzor',
      );
      expect(
        druhZdrojeGlykemie(
          zdroj: vyberZdrojGlykemieKarty(radky, zGlukometru: false),
          svitiVarovaniSyai: false,
        ),
        DruhZdrojeGlykemie.senzor,
      );
      expect(ruzneZdrojeGlykemieKarty(radky, zGlukometru: false), isEmpty);
    });

    test('d1_dva_ruzne_senzory_vlastni_veta_2026_10_28', () {
      final radky = [
        (source: 'libre_api', isCalibration: false),
        (source: 'dexcom_share', isCalibration: false),
        (source: 'dexcom_g7', isCalibration: false),
      ];
      expect(vyberZdrojGlykemieKarty(radky, zGlukometru: false), isNull);
      expect(
        ruzneZdrojeGlykemieKarty(radky, zGlukometru: false),
        ['Dexcom', 'Libre'],
      );
    });

    testWidgets('d1_texty_libre_a_vice_zdroju_2026_10_28', (tester) async {
      await tester.pumpWidget(
        _obal(
          ZdrojGlykemieKartyDavky(
            casMereni: DateTime.utc(2026, 10, 28, 8),
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: (_) async => [
              (source: 'libre_api', isCalibration: false),
              (source: 'libre_ble', isCalibration: false),
            ],
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Zdroj glykémie: Libre'), findsOneWidget);
      expect(find.textContaining('nepodařilo dohledat'), findsNothing);

      await tester.pumpWidget(
        _obal(
          ZdrojGlykemieKartyDavky(
            key: const ValueKey('dva'),
            casMereni: DateTime.utc(2026, 10, 28, 8),
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: (_) async => [
              (source: 'libre_api', isCalibration: false),
              (source: 'dexcom_share', isCalibration: false),
            ],
          ),
        ),
      );
      await tester.pump();
      expect(
        find.text(
          'Zdroj glykémie: ve stejném čase víc zdrojů (Dexcom, Libre) — '
          'nevíme, ze kterého je hodnota výše',
        ),
        findsOneWidget,
      );
      expect(find.textContaining('nepodařilo dohledat'), findsNothing);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('D-9 — řádek zdroje sleduje hodnotu kalkulačky', () {
    final t1 = DateTime.utc(2026, 10, 28, 8, 0);
    final t2 = DateTime.utc(2026, 10, 28, 8, 3);
    // Dvě CGM: Libre měří v t1, Syai v t2. Kalkulačka (priorita / ZK-6
    // nejnovější hodnota) vybere jednu z nich a karta dostane JEJÍ čas.
    Future<List<({String source, bool isCalibration})>> db(DateTime c) async =>
        c == t1
            ? [(source: 'libre_api', isCalibration: false)]
            : c == t2
                ? [(source: 'syai_app', isCalibration: false)]
                : const [];

    testWidgets('d9_dve_cgm_radek_zdroje_podle_casu_hodnoty_2026_10_28',
        (tester) async {
      await tester.pumpWidget(
        _obal(
          ZdrojGlykemieKartyDavky(
            casMereni: t2,
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: db,
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Zdroj glykémie: Syai'), findsOneWidget);

      // didUpdateWidget: kalkulačka přepočítala na hodnotu Libre (jiný čas)
      // ⇒ řádek se přepne (⛔ zůstat na Syai).
      await tester.pumpWidget(
        _obal(
          ZdrojGlykemieKartyDavky(
            casMereni: t1,
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: db,
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Zdroj glykémie: Libre'), findsOneWidget);
      expect(find.text('Zdroj glykémie: Syai'), findsNothing);
    });

    testWidgets('d9_did_update_varovani_syai_2026_10_28', (tester) async {
      Widget w(bool sviti) => _obal(
            ZdrojGlykemieDavkyRadek(
              zdrojGlykemie: 'syai_app',
              svitiVarovani: sviti,
            ),
          );
      await tester.pumpWidget(w(false));
      expect(find.byKey(const ValueKey('zdroj-glykemie-davky')), findsOneWidget);
      await tester.pumpWidget(w(true));
      expect(find.byKey(const ValueKey('syai-zdroj-davky')), findsOneWidget);
      await tester.pumpWidget(w(false));
      expect(find.byKey(const ValueKey('zdroj-glykemie-davky')), findsOneWidget);
    });

    test('d9_karta_predava_cas_hodnoty_kalkulacky_2026_10_28', () {
      final karta = _src('lib/presentation/widgets/meal_insight_card.dart');
      expect(
        RegExp(r'ZdrojGlykemieKartyDavky\(\s*casMereni: state\.cgmTimestamp,')
            .allMatches(karta)
            .length,
        2,
      );
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('D-3 — počet dávek v karanténě jako IOB', () {
    late AppDatabase db;
    final ted = DateTime.utc(2026, 10, 28, 12);
    var n = 0;

    setUp(() {
      db = AppDatabase.forTesting(NativeDatabase.memory());
    });
    tearDown(() => db.close());

    Future<void> vloz({
      String? typ = 'rapid',
      bool prime = false,
      Duration pred = const Duration(hours: 1),
      String? surovaData,
    }) async {
      n++;
      final cas = ted.subtract(pred);
      final data = <String, Object?>{
        'amount': 2.0,
        if (typ != null) 'insulin_type': typ,
        'is_prime': prime,
      };
      await db.vlozDoKaranteny(
        druh: 'davky',
        klic: 'k$n',
        cas: cas,
        dataJson: surovaData ??
            jsonEncode(
              NeodeslanyZaznam(druh: 'davky', klic: 'k$n', cas: cas, data: data)
                  .toJson(),
            ),
        zdrojOtisk: 'otisk',
        zdrojServer: 'https://a.example',
        zdrojUcet: 1,
        cilServer: 'https://b.example',
        ted: ted,
      );
    }

    test('karantena_d3_bazal_prutok_pera_se_nepocita_2026_10_28', () async {
      await vloz(); // rychlý ⇒ ano
      await vloz(typ: 'fiasp'); // rychlý podtyp ⇒ ano
      await vloz(typ: null); // typ neznámý ⇒ jako IOB ano
      await vloz(typ: 'long'); // bazál ⇒ ne
      await vloz(typ: 'mixed'); // mix ⇒ ne (IOB ho nebere)
      await vloz(prime: true); // průtok pera ⇒ ne
      await vloz(pred: const Duration(hours: 8)); // mimo 6 h ⇒ ne
      await vloz(surovaData: 'nejde-precist'); // nečitelné ⇒ ANO (DK11)
      expect(
        await db.pocetDavekVKaranteneMladsich(
          const Duration(hours: 6),
          ted: ted,
        ),
        4,
        reason: 'dnes 7: bazál, mix i průtok pera by varovaly zbytečně',
      );
    });

    test('karantena_d3_odmitnuto_se_nepocita_2026_10_28', () async {
      await vloz();
      await vloz(typ: 'novorapid');
      expect(
        await db.pocetDavekVKaranteneMladsich(
          const Duration(hours: 6),
          ted: ted,
        ),
        2,
      );
      await db.odmitniPrenosKaranteny();
      expect(
        await db.pocetDavekVKaranteneMladsich(
          const Duration(hours: 6),
          ted: ted,
        ),
        0,
        reason: '„nepatří mně" ⇒ dávky do IOB tohoto účtu nepatří',
      );
    });

    test('karantena_d3_rychle_typy_shodne_s_iob_kalkulackou_2026_10_28', () {
      final iob = _src('lib/utils/iob_calculator.dart');
      final m = RegExp(r'_rapidTypes = \{([^}]*)\}').firstMatch(iob);
      expect(m, isNotNull);
      final typy = {
        for (final x in RegExp("'([a-z_]+)'").allMatches(m!.group(1)!))
          x.group(1)!,
      };
      expect(typy, kRychleTypyInzulinuKaranteny);
      // ⛔ IOB se nemění — varování z kalkulátoru nic neimportuje.
      expect(_src('lib/data/local/app_database.dart'),
          isNot(contains('iob_calculator')),);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('D-4 — karanténa nezmizí potichu, načítání má limit', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    testWidgets('d4a_pruh_pri_chybe_cteni_rekne_nevime_2026_10_28',
        (tester) async {
      final db = _RozbitaKarantenaDb();
      await tester.pumpWidget(_obal(KarantenaPruh(db: db)));
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(
        find.byKey(const ValueKey('karantena-pruh-nevime')),
        findsOneWidget,
        reason: 'dnes: catch jen zalogoval ⇒ pruh zmizel potichu (O-6)',
      );
      expect(find.textContaining('Nevíme, zda v telefonu'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(db.close);
    });

    testWidgets('d4b_varovani_karanteny_po_3_s_nevime_2026_10_28',
        (tester) async {
      final nikdy = Completer<int>();
      await tester.pumpWidget(
        _obal(KarantenaDavkyIobVarovani(nactiPocet: () => nikdy.future)),
      );
      await tester.pump(const Duration(seconds: 1));
      expect(find.textContaining('Nevíme, zda'), findsNothing);
      await tester.pump(kLimitNacitaniKaranteny);
      expect(
        find.textContaining('Nevíme, zda'),
        findsOneWidget,
        reason: 'dnes: čeká se bez konce a karta mlčí',
      );
      // Pozdní odpověď nahradí „nevíme".
      nikdy.complete(0);
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pump(const Duration(milliseconds: 50));
      expect(find.textContaining('Nevíme, zda'), findsNothing);
    });

    testWidgets('d4b_radek_zdroje_po_3_s_nevime_2026_10_28', (tester) async {
      final nikdy = Completer<List<({String source, bool isCalibration})>>();
      await tester.pumpWidget(
        _obal(
          ZdrojGlykemieKartyDavky(
            casMereni: DateTime.utc(2026, 10, 28, 8),
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: (_) => nikdy.future,
          ),
        ),
      );
      await tester.pump(const Duration(seconds: 1));
      expect(find.textContaining('Zdroj glykémie'), findsNothing);
      await tester.pump(kLimitNacitaniZdroje);
      expect(find.textContaining('Zdroj glykémie: nevíme'), findsOneWidget);
      nikdy.complete([(source: 'dexcom_share', isCalibration: false)]);
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pump(const Duration(milliseconds: 50));
      expect(find.text('Zdroj glykémie: Dexcom'), findsOneWidget);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  test('d5_varovani_i_ve_stavech_bez_navrhu_2026_10_28', () {
    final karta = _src('lib/presentation/widgets/meal_insight_card.dart');
    // Tělo každé metody stavu (od její hlavičky po hlavičku další).
    const metody = <String>[
      'Widget _buildEatCarbs(',
      'Widget _buildStaleCgm(',
      'Widget _buildIobUnsynced(',
      'Widget _buildNoData(',
      'Widget _buildError(',
    ];
    for (var i = 0; i < metody.length - 1; i++) {
      final od = karta.indexOf(metody[i]);
      final po = karta.indexOf(metody[i + 1]);
      expect(od, greaterThan(0), reason: metody[i]);
      expect(po, greaterThan(od), reason: metody[i + 1]);
      final telo = karta.substring(od, po);
      expect(telo, contains('const PenUnknownIobWarning()'), reason: metody[i]);
      expect(
        telo,
        contains('const KarantenaDavkyIobVarovani()'),
        reason: metody[i],
      );
    }
    expect(
      RegExp('const PenUnknownIobWarning\\(\\)').allMatches(karta).length,
      // MD-6 (29. 10. 2026): + volba CGM × glukometr ⇒ 7.
      7,
      reason: 'dnes 2 (návrh + karta bez historie); + 4 stavy bez návrhu '
          '+ volba CGM × glukometr (MD-6)',
    );
    expect(
      RegExp('const KarantenaDavkyIobVarovani\\(\\)').allMatches(karta).length,
      7,
    );
  });

  // ═════════════════════════════════════════════════════════════════════
  group('ZK-8 — chyba přihlášení lidsky', () {
    final cs = lookupAppLocalizations(const Locale('cs'));
    String t(dynamic data) => textChybyPrihlaseni(
          data,
          neplatnyEmail: cs.registerInvalidEmail,
          obecna: cs.loginFailed,
        );

    test('zk8_422_email_je_veta_ne_syrovy_seznam_2026_10_28', () {
      final telo = <String, dynamic>{
        'detail': [
          {
            'type': 'value_error',
            'loc': ['body', 'email'],
            'msg': 'value is not a valid email address',
            'input': 'pacient@',
          },
        ],
      };
      expect(t(telo), cs.registerInvalidEmail);
      expect(t(telo), isNot(contains('value_error')));
      // Jiná validace ⇒ obecná věta (⛔ syrový výpis, ⛔ ozvěna vstupu).
      expect(
        t(<String, dynamic>{
          'detail': [
            {'type': 'string_too_long', 'loc': ['body', 'password']},
          ],
        }),
        cs.loginFailed,
      );
      // Věta ze serveru (401) beze změny; nic ⇒ obecná.
      expect(t(<String, dynamic>{'detail': 'Špatné heslo'}), 'Špatné heslo');
      expect(t(null), cs.loginFailed);
      expect(t('<html>'), cs.loginFailed);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  test('t1613_vykani_bez_rodu_v_textech_druhe_davky_2026_10_28', () {
    final rod = RegExp(r'\p{L}l\(a\)', unicode: true);
    for (final p in <String>[
      'lib/core/services/pizza_effect_reminder_service.dart',
      'lib/data/models/delayed_absorption.dart',
    ]) {
      final texty = _src(p)
          .split('\n')
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');
      expect(rod.hasMatch(texty), isFalse, reason: p);
    }
  });

  // ═════════════════════════════════════════════════════════════════════
  group('1611 — desetinná čárka u mmol/L', () {
    test('t1611_mmol_text_podle_jazyka_2026_10_28', () {
      expect(mmolText(7.8, 'cs'), '7,8');
      expect(mmolText(7.8, 'sk'), '7,8');
      expect(mmolText(7.8, 'en'), '7.8');
      expect(mmolText(10, 'cs'), '10,0');
      // ⛔ hodnota ani zaokrouhlení se nemění — jen oddělovač.
      expect(mmolText(6.95, 'cs'), (6.95).toStringAsFixed(1).replaceAll('.', ','));
    });

    testWidgets('t1611_mmol_ui_bere_jazyk_aplikace_2026_10_28',
        (tester) async {
      String? cs;
      String? en;
      await tester.pumpWidget(
        _obal(
          Builder(
            builder: (c) {
              cs = mmolUi(c, 4.7);
              return const SizedBox();
            },
          ),
        ),
      );
      await tester.pumpWidget(
        _obal(
          Builder(
            builder: (c) {
              en = mmolUi(c, 4.7);
              return const SizedBox();
            },
          ),
          jazyk: 'en',
        ),
      );
      expect(cs, '4,7');
      expect(en, '4.7');
    });

    test('t1611_obrazovky_glykemie_bez_tecky_2026_10_28', () {
      final prehled = _src('lib/presentation/pages/dashboard/dashboard_page.dart');
      expect(prehled, contains('mmolUi(context, reading.value)'));
      expect(prehled, isNot(contains('reading.value.toStringAsFixed(1)')));
      for (final p in <String>[
        'lib/presentation/pages/cgm/sensor_dexcom_page.dart',
        'lib/presentation/pages/cgm/sensor_libre_page.dart',
        'lib/presentation/pages/notifications/notifications_page.dart',
        'lib/presentation/pages/profile/profile_page.dart',
      ]) {
        expect(
          RegExp(r'toStringAsFixed\(1\)\} mmol/L').hasMatch(_src(p)),
          isFalse,
          reason: p,
        );
      }
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('VV-B8 / VV-B5 / VV-B13 — nic natvrdo', () {
    final gradle = _src('android/app/build.gradle.kts');
    final manifest = _src('android/app/src/main/AndroidManifest.xml');

    test('vvb8_application_id_z_konfigurace_vychozi_beze_zmeny_2026_10_28',
        () {
      expect(gradle, contains('applicationId = gbApplicationId'));
      expect(gradle, isNot(contains('applicationId = "com.glucobite.mobile"')));
      // RUN9-APP-ID (9. 11. 2026): prázdné ID ⇒ odvozené z otisku klíče,
      // ⛔ už ne com.glucobite.mobile (logika v android/gradle/gb-application-id.gradle).
      expect(gradle, isNot(contains('val gbVychoziApplicationId = "com.glucobite.mobile"')));
      expect(gradle, contains('apply(from = "../gradle/gb-application-id.gradle")'));
      expect(gradle, contains('GB_APPLICATION_ID'));
      // ⛔ namespace / Kotlin package beze změny.
      expect(gradle, contains('namespace = "com.glucobite.mobile"'));
      final vzor = jsonDecode(_src('../glucobite.config.example.json')) as Map;
      expect(vzor['GB_APPLICATION_ID'], '');
    });

    test('vvb5_app_link_host_z_konfigurace_2026_10_28', () {
      expect(manifest, contains(r'android:host="${gbAppLinkHost}"'));
      // ⭐ F0 A (majitel 3. 11. 2026): doména majitele jen jako otisk.
      final hosty = RegExp(r'android:host="([^"]*)"')
          .allMatches(manifest)
          .map((h) => h.group(1)!)
          .join(' ');
      expect(om.najdi(hosty, {om.domena}), isEmpty);
      expect(gradle, contains('manifestPlaceholders["gbAppLinkHost"]'));
      // ⭐ A2 (29. 10. 2026): bez konfigurace NEUTRÁLNÍ host (dřív doména
      // majitele). Release (build-apk.ps1) konfiguraci vyžaduje ⇒ pro
      // majitele beze změny (host vždy z GB_API_BASE_URL).
      expect(gradle, contains('val gbVychoziAppLinkHost = "glucobite.example"'));
    });

    // (GlucoBite Open: vvb13 kontroloval zdroják ovladačů Libre NFC / BLE - ve veřejné verzi nejsou.)
  });

  // ═════════════════════════════════════════════════════════════════════
  test('pa1_selhane_cteni_je_pole_modelu_2026_10_28', () {
    final d = HealthConnectData(date: DateTime(2026, 10, 28), steps: 100);
    expect(hcReadFailures(d), isEmpty);
    final s = hcWithReadFailures(d, {HcReadGroup.sleep});
    expect(s.readFailed, {HcReadGroup.sleep});
    expect(hcReadFailures(s), {HcReadGroup.sleep});
    expect(s.steps, 100, reason: 'ostatní pole beze změny');
    // ⛔ do JSON / cache se nedostane.
    expect(s.toJson().containsKey('read_failed'), isFalse);
    expect(
      _src('lib/core/services/health_connect_foreground_sync.dart'),
      isNot(contains('Expando<')),
    );
  });

  test('ku152_komentar_odkazuje_na_existujici_test_2026_10_28', () {
    final s = _src('test/presentation/u10_poradi_plus_2026_10_16_test.dart');
    expect(s, isNot(contains('u15_fab_definice_2026_10_19_test.dart')));
    expect(
      File('test/presentation/u15_rizika_drobnosti_2026_10_19_test.dart')
          .existsSync(),
      isTrue,
    );
  });
}
