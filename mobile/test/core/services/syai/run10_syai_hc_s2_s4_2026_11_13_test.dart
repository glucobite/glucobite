// ⭐ RUN10 (13. 11. 2026) — SYAI-HC-S2 / S3 / S4 (auditor KONTROLA-VYDANI-1.46.0).
//
//  S2 šetrnost čtení Health Connect a S3 časový limit volání: logika je
//     v `SyaiHcRozvrh.kt` (JVM test `SyaiHcRozvrhTest.kt`); tady se hlídá,
//     že ji čtenář opravdu používá (⛔ holý `runBlocking`, ⛔ stará 4min brána).
//  S4: Health Connect bez `FEATURE_READ_HEALTH_DATA_IN_BACKGROUND` ⇒ karta
//     Syai místo „Povolit“ řekne, že HC čtení na pozadí neumí (cs / en / sk).
//
// Dnes spadne (klíč `pozadi_umi` ani text neexistují) → po opravě projde.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_health_connect.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/syai_zapnuti_karta.dart';

const String _ctenar =
    'android/app/src/main/kotlin/com/glucobite/mobile/SyaiHealthConnect.kt';
const String _rozvrh =
    'android/app/src/main/kotlin/com/glucobite/mobile/SyaiHcRozvrh.kt';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('run10_s2_s3_ctenar_pouziva_rozvrh_a_limit_2026_11_13', () {
    final ctenar = File(_ctenar).readAsStringSync();
    final rozvrh = File(_rozvrh).readAsStringSync();
    expect(
      ctenar,
      contains('SyaiHcRozvrh.maCist(ted, posledniMereniMs, posledniCteniMs)'),
    );
    expect(ctenar, contains('val odpoved = SyaiHcRozvrh.sLimitem {'));
    expect(ctenar, isNot(contains('runBlocking')),
        reason: 'každé volání HC jen s časovým limitem',);
    expect(rozvrh, contains('runBlocking { withTimeout(limitMs) { blok() } }'));
    expect(rozvrh, contains('const val LIMIT_VOLANI_MS = 30L * 1000'));
    expect(rozvrh, contains('const val CEKAT_PO_MERENI_MS = 7L * 60 * 1000'));
    expect(rozvrh, contains('const val PAUZA_V_TICHU_MS = 3L * 60 * 1000'));
  });

  test('run10_s4_kotlin_overuje_funkci_hc_2026_11_13', () {
    final ctenar = File(_ctenar).readAsStringSync();
    expect(
      ctenar,
      contains('HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND'),
    );
    expect(ctenar, contains('"pozadi_umi" to'));
  });

  test('run10_s4_text_ve_trech_jazycich_2026_11_13', () {
    for (final j in ['cs', 'en', 'sk']) {
      final arb = jsonDecode(File('lib/l10n/app_$j.arb').readAsStringSync())
          as Map<String, dynamic>;
      expect(arb['sensorSyaiHcPozadiNeumi'], isA<String>(), reason: j);
      expect((arb['sensorSyaiHcPozadiNeumi'] as String).contains('Health Connect'),
          isTrue,);
    }
  });

  test('run10_s4_stav_z_mapy_2026_11_13', () {
    final neumi = SyaiHcStav.zMapy(const <Object?, Object?>{
      'dostupne': true,
      'glukoza': true,
      'pozadi': false,
      'pozadi_umi': false,
    });
    expect(neumi.pozadiNeumi, isTrue);
    expect(neumi.nabidnoutPovoleni, isFalse);
    final nevime = SyaiHcStav.zMapy(const <Object?, Object?>{
      'dostupne': true,
      'glukoza': true,
      'pozadi': false,
    });
    expect(nevime.pozadiUmi, isNull);
    expect(nevime.pozadiNeumi, isFalse, reason: '❔ ⇒ ⛔ „neumí“');
    expect(nevime.nabidnoutPovoleni, isTrue);
    // Chybí i glukóza ⇒ Povolit dál nabízet (glukózu udělit jde).
    final bezGlukozy = SyaiHcStav.zMapy(const <Object?, Object?>{
      'dostupne': true,
      'glukoza': false,
      'pozadi': false,
      'pozadi_umi': false,
    });
    expect(bezGlukozy.nabidnoutPovoleni, isTrue);
  });

  group('karta Syai', () {
    late Directory base;
    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      base = await Directory.systemTemp.createTemp('syai_hc_run10_');
    });
    tearDown(() async {
      if (await base.exists()) await base.delete(recursive: true);
    });

    Future<void> postav(WidgetTester tester, Map<Object?, Object?> stav) async {
      const kanal = MethodChannel('test/syai_hc_run10');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(kanal, (call) async {
        if (call.method == SyaiHealthConnect.metodaStav) return stav;
        return <String>[];
      });
      addTearDown(() => TestDefaultBinaryMessengerBinding
          .instance.defaultBinaryMessenger
          .setMockMethodCallHandler(kanal, null),);
      tester.view.physicalSize = const Size(1080, 6000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: SingleChildScrollView(
              child: SyaiZapnutiKarta(
                nactiSlozku: () async => Directory('${base.path}/syai'),
                hodiny: () => DateTime(2026, 11, 13, 9),
                jeAndroid: true,
                healthConnect: SyaiHealthConnect(kanal: kanal),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
    }

    testWidgets('run10_s4_hc_neumi_pozadi_veta_bez_povolit_2026_11_13',
        (tester) async {
      await postav(tester, <Object?, Object?>{
        'dostupne': true,
        'glukoza': true,
        'pozadi': false,
        'pozadi_umi': false,
      });
      expect(find.byKey(const ValueKey('syai-hc-pozadi-neumi')), findsOneWidget);
      expect(find.byKey(const ValueKey('syai-hc-chybi-pozadi')), findsNothing);
      expect(find.byKey(const ValueKey('syai-hc-povolit')), findsNothing);
    });

    testWidgets('run10_s4_hc_umi_pozadi_dal_povolit_2026_11_13', (tester) async {
      await postav(tester, <Object?, Object?>{
        'dostupne': true,
        'glukoza': true,
        'pozadi': false,
        'pozadi_umi': true,
      });
      expect(find.byKey(const ValueKey('syai-hc-chybi-pozadi')), findsOneWidget);
      expect(find.byKey(const ValueKey('syai-hc-povolit')), findsOneWidget);
    });
  });
}
