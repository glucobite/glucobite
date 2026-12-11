// ⭐ 1.50.0 (majitel 26. 11. 2026 „ano 1.50.0“): vlastní přehrávač alarmu
// „hraje dokola“ — ostrý telefon 26. 11.: cizí upozornění smyčku FLAG_INSISTENT
// přerušilo („jede cca 2,5 minuty“).
//
// Hlídá: (1) přehrávač se pouští JEN při „dokola“, (2) když hraje, upozornění je
// tiché a bez příznaku smyčky, (3) když NEHRAJE (false), upozornění jde POSTARU
// se zvukem i smyčkou a s tichým přepisem po mezi (1.49.1), (4) plugin nikdy
// nehází a bez platformy vrací false, (5) nativní část: mez, kontrola lišty,
// Nerušit / kanál bez zvuku ⇒ false, USAGE_ALARM, bez nových oprávnění,
// (6) návrat aplikace do popředí přehrávač ztiší.
// ⛔ Prahy, ID kanálů, výpočet — beze změny (hlídají jiné testy).
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:glucobite_alarm/glucobite_alarm.dart';

String _cti(String cesta) => File(cesta).readAsStringSync();

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final zdroj = _cti('lib/core/services/background_cgm_service.dart');
  final i = zdroj.indexOf('static Future<void> _showNotification({');
  final telo = zdroj.substring(i, zdroj.indexOf('await NotificationCenter.record(', i));
  final java = _cti(
    'third_party/glucobite_alarm/android/src/main/java/com/glucobite/alarm/GlucobiteAlarmPlugin.java',
  );

  group('napojení v _showNotification', () {
    test('přehrávač jen při „dokola“ a PŘED zobrazením upozornění', () {
      final start = telo.indexOf('GlucobiteAlarm.start(');
      expect(start, greaterThan(0));
      expect(telo.substring(telo.lastIndexOf('if (', start), start), contains('if (dokola)'));
      expect(start, lessThan(telo.indexOf('await _notifications.show(')));
      expect(telo, contains('mez: AlarmDokola.mez'));
    });

    test('hraje přehrávač ⇒ upozornění tiché a bez smyčky', () {
      expect(telo, contains('silent: tise || prehravac || doprovodTise,')); // + V5-4 (1.51.0)
      expect(telo, contains('tise || prehravac ? null : AlarmDokola.priznaky(dokola)'));
    });

    test('přehrávač NEhraje ⇒ postaru: smyčka + tichý přepis po mezi', () {
      final vetev = telo.indexOf('} else if (AlarmDokola.hlidatMez(');
      expect(vetev, greaterThan(0));
      final zbytek = telo.substring(vetev);
      expect(zbytek, contains('Future<void>.delayed(AlarmDokola.mez'));
      expect(zbytek, contains('await _notifications.cancel(id);'));
    });

    test('selže zobrazení ⇒ přehrávač zastavit a chybu poslat dál', () {
      final c = telo.indexOf('} catch (_) {\n      if (prehravac) await GlucobiteAlarm.stop();\n      rethrow;');
      expect(c, greaterThan(0));
    });

    test('vypnuté „dokola“ = beze změny (přehrávač se vůbec nevolá)', () {
      expect('GlucobiteAlarm.start('.allMatches(telo).length, 1);
      expect(zdroj.split('GlucobiteAlarm.start(').length - 1, 1); // jinde v souboru ne
    });
  });

  group('plugin v Dartu', () {
    const kanal = MethodChannel('com.glucobite/alarm_player');
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

    tearDown(() => messenger.setMockMethodCallHandler(kanal, null));

    test('bez platformy ⇒ start false, stop nehází', () async {
      expect(await GlucobiteAlarm.start(idUpozorneni: 1, mez: const Duration(minutes: 5)), isFalse);
      await GlucobiteAlarm.stop();
      expect(await GlucobiteAlarm.hraje(), isFalse);
    });

    test('chyba platformy ⇒ false (volající pak hraje postaru)', () async {
      messenger.setMockMethodCallHandler(kanal, (c) async => throw PlatformException(code: 'x'));
      expect(await GlucobiteAlarm.start(idUpozorneni: 1, mez: const Duration(minutes: 5)), isFalse);
    });

    test('posílá ID upozornění a mez v ms', () async {
      MethodCall? volani;
      messenger.setMockMethodCallHandler(kanal, (c) async {
        volani = c;
        return true;
      });
      expect(await GlucobiteAlarm.start(idUpozorneni: 98, mez: const Duration(minutes: 5)), isTrue);
      expect(volani!.method, 'start');
      expect(volani!.arguments, {'notificationId': 98, 'maxMs': 300000});
    });
  });

  group('nativní přehrávač (Java)', () {
    test('zvuk budíku ve smyčce, mez a kontrola lišty', () {
      expect(java, contains('AudioAttributes.USAGE_ALARM'));
      expect(java, contains('mp.setLooping(true)'));
      expect(java, contains('HANDLER.postDelayed(konecPoMezi, maxMs)'));
      expect(java, contains('upozorneniVListe(ctx, idUpozorneni)'));
    });

    test('Nerušit / kanál blokovaný / bez zvuku ⇒ false (postaru přes kanál)', () {
      expect(java, contains('INTERRUPTION_FILTER_ALL'));
      expect(java, contains('IMPORTANCE_NONE'));
      expect(java, contains('if (zvuk == null)'));
      expect(java, contains('"cgm_alarm_low_dnd"'));
    });

    test('nevíme ⇒ hrát dál do meze (ne ticho)', () {
      final f = java.substring(java.indexOf('private static boolean upozorneniVListe'));
      expect(f.substring(0, f.indexOf('\n    }\n')), contains('return true; // nevime'));
    });

    test('AP-5: wake lock s limitem, úklid na každé cestě stop (jedno místo)', () {
      expect(java, contains('zamek.acquire(limitMs)'));
      expect(java, contains('drzZamek(ctx, maxMs + REZERVA_ZAMKU_MS)'));
      expect(java, isNot(contains('setWakeMode')));
      final zastav = java.substring(java.indexOf('private static void zastavInterne'));
      final telo = zastav.substring(0, zastav.indexOf('\n    }\n'));
      for (final krok in ['removeCallbacks(konecPoMezi)', 'removeCallbacks(kontrolaListy)',
          'prehravac.release()', 'vibrator.cancel()', 'pustFokus(ctx)', 'pustZamek()',]) {
        expect(telo, contains(krok), reason: krok);
      }
      // start() vždy nejdřív uklidí předchozí přehrávač (alarm za 15 min nehromadí přehrávače)
      final start = java.substring(java.indexOf('static boolean start('));
      expect(start.indexOf('zastavInterne(ctx);'), lessThan(start.indexOf('new MediaPlayer()')));
    });

    test('AP-4: stav jediný za proces (static), sdílený enginem služby i UI', () {
      for (final pole in ['private static MediaPlayer prehravac;', 'private static Vibrator vibrator;',
          'private static final Handler HANDLER', 'private static PowerManager.WakeLock zamek;',]) {
        expect(java, contains(pole), reason: pole);
      }
    });

    test('hovor: ztráta fokusu se ignoruje (hraje dál)', () {
      expect(java, contains('setOnAudioFocusChangeListener(zmena -> { })'));
    });

    test('bez nových oprávnění a bez Kotlinu (KGP)', () {
      final manifest = _cti('third_party/glucobite_alarm/android/src/main/AndroidManifest.xml');
      expect(manifest, isNot(contains('<uses-permission')));
      final gradle = _cti('third_party/glucobite_alarm/android/build.gradle');
      expect(gradle, isNot(contains('kotlin')));
    });
  });

  test('text přepínače: bez slibu „dokud neotevřete“ samotného, s aplikací a Nerušit (cs/en/sk)', () {
    for (final jaz in ['cs', 'en', 'sk']) {
      final arb = _cti('lib/l10n/app_$jaz.arb');
      final r = arb.split('\n').firstWhere((x) => x.startsWith('  "alarmDokolaDesc": '));
      expect(r, contains('{minutes}'), reason: jaz);
    }
    final cs = _cti('lib/l10n/app_cs.arb');
    // V5-3 (1.51.0): i stažení lišty při otevřené aplikaci
    expect(cs, contains('nebo dokud nezačnete pracovat v aplikaci (ztiší ho i stažení lišty'));
    expect(cs, contains('V režimu Nerušit hraje přes systém a jiné upozornění ho může přerušit.'));
    expect(cs, contains('Hraje i během hovoru (mimo režim Nerušit).'));
  });

  test('návrat do popředí ztiší přehrávač — KD-1: až po 5 s od startu', () {
    final s = _cti('lib/presentation/widgets/main_scaffold.dart');
    final r = s.indexOf('if (state == AppLifecycleState.resumed) {');
    expect(s.indexOf('unawaited(GlucobiteAlarm.stopPoNavratu());', r), greaterThan(r));
    expect(s, isNot(contains('GlucobiteAlarm.stop()')));
  });

  group('KD-1 / KD-2 (KONTROLA-KOD-1.50.0)', () {
    const kanal = MethodChannel('com.glucobite/alarm_player');
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    tearDown(() => messenger.setMockMethodCallHandler(kanal, null));

    test('stopPoNavratu posílá výchozí 5 s; chyba ⇒ false', () async {
      MethodCall? volani;
      messenger.setMockMethodCallHandler(kanal, (c) async {
        volani = c;
        return true;
      });
      expect(await GlucobiteAlarm.stopPoNavratu(), isTrue);
      expect(volani!.method, 'stopPoNavratu');
      expect(volani!.arguments, {'minMs': 5000});
      messenger.setMockMethodCallHandler(kanal, (c) async => throw PlatformException(code: 'x'));
      expect(await GlucobiteAlarm.stopPoNavratu(), isFalse);
    });

    test('Java: návrat < minMs ⇒ hraje dál, ≥ minMs ⇒ ticho; čas startu ve statickém stavu', () {
      final f = java.substring(java.indexOf('static boolean stopPoNavratu('));
      final telo = f.substring(0, f.indexOf('\n    }\n'));
      final podminka = telo.indexOf('SystemClock.elapsedRealtime() - startHrani < minMs');
      expect(podminka, greaterThan(0));
      expect(telo.indexOf('return false;', podminka), lessThan(telo.indexOf('zastavInterne(ctx);')));
      expect(java, contains('private static long startHrani'));
      expect(java, contains('startHrani = SystemClock.elapsedRealtime();'));
    });

    test('Java: ticho až po 2 kontrolách po sobě bez upozornění v liště', () {
      expect(java, contains('CHYBI_PO_SOBE = 2'));
      expect(java, contains('} else if (++chybiVListe >= CHYBI_PO_SOBE) {'));
      expect(java, contains('chybiVListe = 0;'));
    });

    test('ostatní cesty stop beze změny (mez, lišta, start) — jen návrat má prodlevu', () {
      expect(java, contains('case "stop":'));
      expect('stopPoNavratu('.allMatches(_cti('lib/presentation/widgets/main_scaffold.dart')).length, 1);
    });
  });
}
