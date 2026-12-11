// 🔌 SYAI (vlna Syai, S1, 27. 10. 2026): kontrakt Kotlin přijímač ↔ Dart
// a izolace přijímače (runbook vlny §3.5).
//
// Přijímač `SyaiBroadcastReceiver.kt` a Dart (`syai_klice.dart`) spolu
// mluví jen přes soubory ⇒ názvy MUSÍ sedět znak na znak. Přijímač je
// exportovaný (posílá ho jiná appka) ⇒ hlídáme, že nic nepočítá, nevolá
// Flutter ani síť a neloguje hodnoty.
//
// „Dnes spadne → po opravě projde": před S1 přijímač ani `<receiver>`
// v manifestu neexistovaly.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/syai/syai_klice.dart';

const String _kt =
    'android/app/src/main/kotlin/com/glucobite/mobile/SyaiBroadcastReceiver.kt';
const String _manifest = 'android/app/src/main/AndroidManifest.xml';

void main() {
  final kotlin = File(_kt).readAsStringSync();
  final manifest = File(_manifest).readAsStringSync();

  test('syai_kontrakt_kotlin_dart_2026_10_27', () {
    expect(kotlin, contains('const val AKCE = "${SyaiKlice.akceBroadcastu}"'));
    expect(
      kotlin,
      contains('const val BALICEK_SYAI = "${SyaiKlice.balicekSyai}"'),
    );
    expect(kotlin, contains('const val SLOZKA = "${SyaiKlice.slozka}"'));
    expect(
      kotlin,
      contains('const val SOUBOR_ZAPNUTO = "${SyaiKlice.souborZapnuto}"'),
    );
    expect(
      kotlin,
      contains('const val SOUBOR_FRONTA = "${SyaiKlice.souborFronta}"'),
    );
    expect(
      kotlin,
      contains(
        'const val SOUBOR_FRONTA_STARA = "${SyaiKlice.souborFrontaStara}"',
      ),
    );
    expect(
      kotlin,
      contains('const val SOUBOR_CITACE = "${SyaiKlice.souborCitace}"'),
    );
    expect(
      kotlin,
      contains('const val MAX_BAJTU_DILU = ${SyaiKlice.maxBajtuDiluFronty}L'),
    );
    // Pole řádku fronty.
    for (final pole in <String>[
      SyaiKlice.poleDate,
      SyaiKlice.poleSgv,
      SyaiKlice.poleDirection,
      SyaiKlice.poleOdesilatel,
      SyaiKlice.polePodpis,
      SyaiKlice.polePrijato,
    ]) {
      expect(kotlin, contains('radek.put("$pole"'), reason: pole);
    }
  });

  test('syai_prijimac_izolovany_bez_flutteru_site_a_logu_2026_10_27', () {
    // Jen import řádky (komentáře smí o Flutteru mluvit).
    final importy = kotlin
        .split('\n')
        .where((r) => r.trimLeft().startsWith('import '))
        .join('\n');
    expect(importy, isNot(contains('io.flutter')));
    expect(importy, isNot(contains('java.net')));
    expect(importy, isNot(contains('okhttp')));
    expect(importy, isNot(contains('android.util.Log')));
    expect(kotlin, isNot(contains('Log.')), reason: 'PHI: nic nelogovat');
    // Brána „zapnuto" se kontroluje DŘÍV, než se cokoli zpracuje.
    final brana = kotlin.indexOf('SOUBOR_ZAPNUTO).exists()');
    final zpracuj = kotlin.indexOf('zpracuj(context, slozka, intent)');
    expect(brana, greaterThan(-1));
    expect(zpracuj, greaterThan(brana));
    // Jen přidávání: zápis do fronty jen v režimu append.
    expect(kotlin, contains('FileOutputStream(fronta, true)'));
  });

  test('syai_manifest_receiver_jen_s_akci_syai_2026_10_27', () {
    final start = manifest.indexOf('android:name=".SyaiBroadcastReceiver"');
    expect(start, greaterThan(-1), reason: '<receiver> Syai chybí');
    final konec = manifest.indexOf('</receiver>', start);
    final blok = manifest.substring(start, konec);
    expect(blok, contains('android:exported="true"'));
    expect(
      RegExp('<action ').allMatches(blok).length,
      1,
      reason: 'intent-filter JEN s akcí Syai',
    );
    expect(blok, contains(SyaiKlice.akceBroadcastu));
    // Viditelnost balíčku Syai (Android 11+), jinak podpis nejde zjistit.
    expect(
      manifest,
      contains('<package android:name="${SyaiKlice.balicekSyai}"/>'),
    );
  });
}
