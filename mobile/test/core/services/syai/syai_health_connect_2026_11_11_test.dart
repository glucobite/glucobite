// 🔌 SYAI-HC (11. 11. 2026): glykémie ze Syai přes Health Connect.
//
// Majitel 11. 11. 2026: appka Syai posílá broadcast adresně jen do AndroidAPS
// (ověřeno na telefonu: k nám nedojde), do Health Connect ale zapisuje.
// *„normalne se tohle CGM bude chovat stejne jako jakekoliv jine -> jen je
// treba hlidat "Stari" hodnoty CGM"*.
//
// Hlídá:
//  1. kontrakt Kotlin čtenář ↔ přijímač ↔ manifest ↔ Dart (kanál, metody,
//     oprávnění, filtr původu `com.syai.tag`, brána „zapnuto");
//  2. izolaci čtenáře (žádné logování, Flutter ani síť; vše v try/catch —
//     ve stejném procesu běží hypo alarm);
//  3. do fronty jde ČAS MĚŘENÍ z Health Connect (⛔ čas přečtení) ⇒ stáří
//     hodnoty hlídají stávající brány (15 min) beze změny;
//  4. Dart most: stav z mapy, chyba kanálu = ❔ (⛔ „nepovoleno");
//  5. karta Syai: tlačítko „Povolit" jen když něco chybí.
//
// „Dnes spadne → po opravě projde": před SYAI-HC čtenář ani kanál neexistovaly.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_health_connect.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/syai_zapnuti_karta.dart';

const String _ctenar =
    'android/app/src/main/kotlin/com/glucobite/mobile/SyaiHealthConnect.kt';
const String _prijimac =
    'android/app/src/main/kotlin/com/glucobite/mobile/SyaiBroadcastReceiver.kt';
const String _aktivita =
    'android/app/src/main/kotlin/com/glucobite/mobile/MainActivity.kt';
const String _manifest = 'android/app/src/main/AndroidManifest.xml';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('kontrakt Kotlin ↔ manifest ↔ Dart', () {
    final ctenar = File(_ctenar).readAsStringSync();
    final prijimac = File(_prijimac).readAsStringSync();
    final aktivita = File(_aktivita).readAsStringSync();
    final manifest = File(_manifest).readAsStringSync();

    test('čte JEN záznamy appky Syai (filtr původu + pojistka)', () {
      expect(ctenar, contains('BloodGlucoseRecord::class'));
      expect(
        ctenar,
        contains('dataOriginFilter = setOf(DataOrigin(SyaiBroadcastReceiver.BALICEK_SYAI))'),
      );
      expect(
        ctenar,
        contains(
          'z.metadata.dataOrigin.packageName != SyaiBroadcastReceiver.BALICEK_SYAI',
        ),
      );
      expect(prijimac, contains('const val BALICEK_SYAI = "${SyaiKlice.balicekSyai}"'));
    });

    test('do fronty jde čas MĚŘENÍ (⛔ čas přečtení) v mg/dL', () {
      expect(ctenar, contains('val ms = z.time.toEpochMilli()'));
      expect(ctenar, contains('p.put("date", ms)'));
      expect(ctenar, contains('z.level.inMilligramsPerDeciliter'));
      expect(ctenar, contains('p.put("sgv", mgdl)'));
      expect(ctenar, contains('p.put("type", "sgv")'));
    });

    test('stejná fronta a brána jako broadcast, zápis pod zámkem', () {
      // Přijímač: brána „zapnuto" DŘÍV než zpracování, pak pod zámkem.
      final vchod = prijimac.indexOf('fun pripisZHealthConnect(');
      expect(vchod, greaterThan(-1));
      final brana = prijimac.indexOf('SOUBOR_ZAPNUTO).exists()', vchod);
      final zamek = prijimac.indexOf('synchronized(ZAMEK)', vchod);
      final zpracuj = prijimac.indexOf(
        'zpracujData(context, slozka, "entries", data, BALICEK_SYAI)',
        vchod,
      );
      expect(brana, greaterThan(vchod));
      expect(zamek, greaterThan(brana));
      expect(zpracuj, greaterThan(zamek));
      // Broadcast taky pod zámkem (dva zapisovatelé jedné fronty).
      final onReceive = prijimac.indexOf('override fun onReceive');
      expect(prijimac.indexOf('synchronized(ZAMEK)', onReceive), lessThan(vchod));
      // Čtenář: stejná brána, předání přes přijímač (⛔ vlastní zápis fronty).
      expect(ctenar, contains('SyaiBroadcastReceiver.SOUBOR_ZAPNUTO).exists()'));
      expect(ctenar, contains('pripisZHealthConnect(context, davka.toString())'));
      expect(ctenar, isNot(contains('FileOutputStream')));
      // Dávka pod limitem přijímače (jinak by celou zahodil).
      final limit = RegExp(r'MAX_POLOZEK_DAVKY = (\d+)').firstMatch(ctenar);
      final max = RegExp(r'MAX_POLOZEK = (\d+)').firstMatch(prijimac);
      expect(int.parse(limit!.group(1)!), lessThan(int.parse(max!.group(1)!)));
    });

    test('za předané až po úspěšném zápisu (⛔ ztráta při chybě)', () {
      final zapis = ctenar.indexOf('pripisZHealthConnect(context, davka.toString()) >= 0');
      final oznac = ctenar.indexOf('predano.add(', zapis);
      expect(zapis, greaterThan(-1));
      expect(oznac, greaterThan(zapis));
      expect(RegExp(r'catch \(e: Throwable\) \{\s*-1\s*\}').hasMatch(prijimac),
          isTrue, reason: 'chyba zápisu = -1, ne 0',);
    });

    test('izolace: nic neloguje, žádný Flutter / síť, vše v try/catch', () {
      final importy = ctenar
          .split('\n')
          .where((r) => r.trimLeft().startsWith('import '))
          .join('\n');
      expect(importy, isNot(contains('io.flutter')));
      expect(importy, isNot(contains('java.net')));
      expect(importy, isNot(contains('android.util.Log')));
      expect(ctenar, isNot(contains('Log.')), reason: 'PHI: nic nelogovat');
      expect(ctenar, isNot(contains('println')));
      expect(RegExp(r'catch \(e: Throwable\)').allMatches(ctenar).length,
          greaterThanOrEqualTo(6),);
    });

    test('manifest: obě oprávnění + spouštěč exported=false', () {
      expect(manifest,
          contains('android:name="android.permission.health.READ_BLOOD_GLUCOSE"'),);
      expect(
        manifest,
        contains(
          'android:name="android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"',
        ),
      );
      expect(ctenar,
          contains('"android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"'),);
      final p = manifest.indexOf('android:name=".SyaiHealthConnectStart"');
      expect(p, greaterThan(-1));
      final blok = manifest.substring(p, manifest.indexOf('/>', p));
      expect(blok, contains('android:exported="false"'));
      expect(blok, contains(r'android:authorities="${applicationId}.syaihcstart"'));
      expect(ctenar, contains('class SyaiHealthConnectStart : ContentProvider()'));
    });

    test('kanál a metody sedí s Dartem; žádá jen 2 nová oprávnění', () {
      expect(aktivita, contains('HC_CHANNEL = "${SyaiHealthConnect.kanalHc}"'));
      expect(aktivita, contains('"${SyaiHealthConnect.metodaStav}" ->'));
      expect(aktivita, contains('"${SyaiHealthConnect.metodaPozadat}" ->'));
      final z = aktivita.indexOf('"${SyaiHealthConnect.metodaPozadat}" ->');
      final blok = aktivita.substring(z, aktivita.indexOf('else -> result.notImplemented()', z));
      expect(blok, contains('SyaiHealthConnect.OPRAVNENI_GLUKOZA'));
      expect(blok, contains('SyaiHealthConnect.OPRAVNENI_POZADI'));
      expect(blok, isNot(contains('hcReadPermissions()')));
      // Klíče mapy stavu = klíče, které čte Dart.
      for (final k in <String>[
        'dostupne',
        'glukoza',
        'pozadi',
        'posledni_cteni_ms',
        'posledni_mereni_ms',
        'chyba',
      ]) {
        expect(ctenar, contains('"$k" to'), reason: k);
      }
    });
  });

  group('Dart most', () {
    test('stav z mapy', () {
      final s = SyaiHcStav.zMapy(const <Object?, Object?>{
        'dostupne': true,
        'glukoza': true,
        'pozadi': false,
        'posledni_cteni_ms': 1794426426687,
        'posledni_mereni_ms': 0,
        'chyba': null,
      });
      expect(s.dostupne, isTrue);
      expect(s.glukoza, isTrue);
      expect(s.pozadi, isFalse);
      expect(s.vsePovoleno, isFalse);
      expect(s.nabidnoutPovoleni, isTrue);
      expect(s.posledniCteni, isNotNull);
      expect(s.posledniMereni, isNull);
      expect(s.chyba, isNull);
    });

    test('vše povoleno ⇒ nic nenabízet; nedostupné ⇒ nenabízet', () {
      final ok = SyaiHcStav.zMapy(const <Object?, Object?>{
        'dostupne': true,
        'glukoza': true,
        'pozadi': true,
      });
      expect(ok.vsePovoleno, isTrue);
      expect(ok.nabidnoutPovoleni, isFalse);
      final ne = SyaiHcStav.zMapy(const <Object?, Object?>{'dostupne': false});
      expect(ne.nabidnoutPovoleni, isFalse);
      expect(ne.glukoza, isNull, reason: '❔ ne false');
    });

    test('chyba kanálu ⇒ null (❔), ⛔ nikdy „nepovoleno"', () async {
      const kanal = MethodChannel('test/syai_hc_chyba');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(kanal, (call) async {
        throw PlatformException(code: 'HC_ERROR');
      });
      addTearDown(() => TestDefaultBinaryMessengerBinding
          .instance.defaultBinaryMessenger
          .setMockMethodCallHandler(kanal, null),);
      expect(await SyaiHealthConnect(kanal: kanal).stav(), isNull);
      // pozadat() chybu spolkne (obrazovka si stav ověří znovu).
      await SyaiHealthConnect(kanal: kanal).pozadat();
    });
  });

  group('karta Syai', () {
    late Directory base;
    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      base = await Directory.systemTemp.createTemp('syai_hc_karta_');
    });
    tearDown(() async {
      if (await base.exists()) await base.delete(recursive: true);
    });

    Future<List<String>> postav(
      WidgetTester tester,
      Map<Object?, Object?> stav,
    ) async {
      final volani = <String>[];
      const kanal = MethodChannel('test/syai_hc_karta');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(kanal, (call) async {
        volani.add(call.method);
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
                hodiny: () => DateTime(2026, 11, 11, 21),
                jeAndroid: true,
                healthConnect: SyaiHealthConnect(kanal: kanal),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
      return volani;
    }

    testWidgets('chybí čtení na pozadí ⇒ varování + tlačítko Povolit', (tester) async {
      final volani = await postav(tester, <Object?, Object?>{
        'dostupne': true,
        'glukoza': true,
        'pozadi': false,
      });
      expect(find.text('Health Connect'), findsOneWidget);
      expect(find.byKey(const ValueKey('syai-hc-chybi-pozadi')), findsOneWidget);
      expect(find.byKey(const ValueKey('syai-hc-povolit')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('syai-hc-povolit')));
      await tester.pump();
      await tester.pump();
      expect(volani, contains(SyaiHealthConnect.metodaPozadat));
    });

    testWidgets('vše povoleno ⇒ ✅, žádné tlačítko', (tester) async {
      await postav(tester, <Object?, Object?>{
        'dostupne': true,
        'glukoza': true,
        'pozadi': true,
      });
      expect(find.byKey(const ValueKey('syai-hc-ok')), findsOneWidget);
      expect(find.byKey(const ValueKey('syai-hc-povolit')), findsNothing);
    });

    testWidgets('Health Connect chybí ⇒ řekne to (DK11)', (tester) async {
      await postav(tester, <Object?, Object?>{'dostupne': false});
      expect(find.byKey(const ValueKey('syai-hc-nedostupne')), findsOneWidget);
      expect(find.byKey(const ValueKey('syai-hc-povolit')), findsNothing);
    });
  });
}
