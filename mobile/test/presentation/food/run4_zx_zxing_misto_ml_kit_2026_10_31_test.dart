// ⭐ RUN4-ZX (E5 / VV-B12, 31. 10. 2026): skener čárových kódů ZXing místo
// Google ML Kit.
//
// Proč: `mobile_scanner` 6.0.11 na Androidu přibaluje proprietární Google
// ML Kit (`com.google.mlkit:barcode-scanning`) ⇒ s AGPL GlucoBite Open
// neslučitelné (audit licencí, KONTROLA-PRIPRAVA-F0 „E5"). Náhrada:
// `flutter_zxing` (zxing-cpp přes FFI, MIT, kamera přes `camera` / CameraX,
// bez Google Play služeb).
//
// ⛔ Sken EAN je VSTUP dávky (EAN → potravina → sacharidy). Podmínka auditora:
// „stejný kód ⇒ stejný řetězec EAN" ⇒ kód ze skeneru jde dál DOSLOVA
// (žádné ořezání, doplnění nul ani jiná normalizace — stejně jako dřív
// `capture.barcodes.firstOrNull?.rawValue`). Katalog / porce / dávka beze změny.
//
// DK11: když se kamera nespustí, uživatel to musí vidět (ne černá obrazovka).
//
// Dnes (před opravou) spadne: pubspec / lock mají `mobile_scanner`, proguard
// drží `com.google.mlkit`, `kodZeSkenu` / `popisChybyKamery` neexistují.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart';

const _skener = 'lib/presentation/pages/food/barcode_scanner_page.dart';

/// Odstraní `// …` a `/* … */` — hlídá se KÓD, ne to, co je o něm napsáno.
String _bezKomentaru(String s) => s
    .replaceAll(RegExp(r'/\*.*?\*/', dotAll: true), ' ')
    .replaceAll(RegExp(r'//[^\n]*'), ' ');

/// Řádky souboru bez komentářů `#` (pubspec, proguard, gradle.properties).
String _bezHashKomentaru(String s) => s
    .split('\n')
    .map((r) => r.replaceFirst(RegExp(r'#.*$'), ''))
    .join('\n');

void main() {
  group('RUN4-ZX: žádný Google ML Kit v aplikaci', () {
    test('pubspec.yaml: mobile_scanner pryč, flutter_zxing je '
        'zaznamenano_2026_10_31', () {
      final pubspec = _bezHashKomentaru(File('pubspec.yaml').readAsStringSync());
      expect(
        RegExp(r'^\s+mobile_scanner\s*:', multiLine: true).hasMatch(pubspec),
        isFalse,
        reason: '🔴 `mobile_scanner` na Androidu balí Google ML Kit '
            '(proprietární, s AGPL nejde).',
      );
      expect(pubspec.toLowerCase().contains('google_mlkit'), isFalse);
      expect(
        RegExp(r'^\s+flutter_zxing\s*:', multiLine: true).hasMatch(pubspec),
        isTrue,
        reason: 'Skener má být ZXing (`flutter_zxing`).',
      );
    });

    test('pubspec.lock: žádný balíček s ML Kit ani mobile_scanner '
        'zamek_2026_10_31', () {
      final lock = File('pubspec.lock').readAsStringSync();
      final balicky = RegExp(r'^  ([a-z0-9_]+):\s*$', multiLine: true)
          .allMatches(lock)
          .map((m) => m.group(1)!)
          .toSet();
      expect(balicky, isNot(contains('mobile_scanner')));
      expect(
        balicky.where((b) => b.contains('mlkit')),
        isEmpty,
        reason: '🔴 V zámku závislostí zůstal balíček s ML Kit.',
      );
      expect(balicky, contains('flutter_zxing'));
    });

    test('Android (gradle, proguard, manifest): žádné zbytky ML Kit '
        'android_2026_10_31', () {
      const soubory = [
        'android/app/build.gradle.kts',
        'android/build.gradle.kts',
        'android/settings.gradle.kts',
        'android/gradle.properties',
        'android/app/proguard-rules.pro',
        'android/app/src/main/AndroidManifest.xml',
      ];
      final nalezy = <String>[];
      for (final s in soubory) {
        final f = File(s);
        if (!f.existsSync()) continue;
        final radky = f.readAsLinesSync();
        for (var i = 0; i < radky.length; i++) {
          final r = radky[i].toLowerCase();
          if (r.contains('mlkit') ||
              r.contains('mobile_scanner') ||
              r.contains('gms.vision') ||
              r.contains('play-services-vision')) {
            nalezy.add('$s:${i + 1}: ${radky[i].trim()}');
          }
        }
      }
      expect(
        nalezy,
        isEmpty,
        reason: '🔴 Zbytky ML Kit / mobile_scanner v Android konfiguraci:\n'
            '${nalezy.join('\n')}',
      );
    });

    test('skener: import ZXing, žádný mobile_scanner, chyba kamery '
        'se zpracuje zdroj_2026_10_31', () {
      final kod = _bezKomentaru(File(_skener).readAsStringSync());
      expect(kod.contains('package:mobile_scanner/'), isFalse);
      expect(kod.contains('package:flutter_zxing/flutter_zxing.dart'), isTrue);
      expect(
        kod.contains('onControllerCreated'),
        isTrue,
        reason: 'DK11: chyba startu kamery (null controller + výjimka) se '
            'musí zachytit a ukázat.',
      );
      expect(
        kod.contains('kodZeSkenu('),
        isTrue,
        reason: 'Kód ze skeneru jde dál jen přes `kodZeSkenu` (parita EAN).',
      );
    });
  });

  group('RUN4-ZX: stejný kód ⇒ stejný řetězec EAN (parita)', () {
    test('platný kód jde dál DOSLOVA, bez normalizace '
        'ean_beze_zmeny_2026_10_31', () {
      const vzorky = [
        '8594001234561', // EAN-13 (CZ)
        '0123456789012', // EAN-13 s úvodní nulou — ⛔ neořezávat
        '036000291452', // UPC-A (12 číslic)
        '12345670', // EAN-8
        '01234565', // UPC-E (8 číslic)
        '00012345', // úvodní nuly
        ' 8594001234561', // mezera: dřív se neořezávalo ⇒ ani teď
        'https://example.org/x', // QR: dřív prošel i QR (všechny formáty)
      ];
      for (final v in vzorky) {
        expect(kodZeSkenu(platny: true, text: v), v, reason: 'vzorek „$v"');
      }
    });

    test('neplatné čtení nebo prázdný text ⇒ nic (jako dřív rawValue == '
        'null) neplatny_2026_10_31', () {
      expect(kodZeSkenu(platny: false, text: '8594001234561'), isNull);
      expect(kodZeSkenu(platny: true, text: null), isNull);
      expect(kodZeSkenu(platny: false, text: null), isNull);
    });
  });

  group('RUN4-ZX / DK11: kamera se nespustila ⇒ uživatel ví proč', () {
    final AppLocalizations cs = AppLocalizationsCs();

    test('odepřený přístup ke kameře má vlastní větu '
        'kamera_odeprena_2026_10_31', () {
      final t = popisChybyKamery(
        cs,
        Exception('CameraException(CameraAccessDenied, '
            'Camera access permission was denied.)'),
      );
      expect(t, cs.barcodeCameraDenied);
      expect(jeOdeprenaKamera(
        Exception('CameraException(CameraAccessDeniedWithoutPrompt, x)'),
      ), isTrue,);
      expect(jeOdeprenaKamera(Exception('boom')), isFalse);
    });

    test('jiná chyba kamery se ukáže i s důvodem '
        'kamera_chyba_2026_10_31', () {
      final t = popisChybyKamery(cs, Exception('boom-123'));
      expect(t, contains('boom-123'));
      expect(t, isNot(cs.barcodeCameraDenied));
    });

    test('žádná kamera / nespustila se včas ⇒ věta, ne prázdno '
        'kamera_zadna_2026_10_31', () {
      final t = popisChybyKamery(cs, null);
      expect(t, cs.barcodeCameraUnavailable);
      expect(t.trim(), isNotEmpty);
      for (final l in AppLocalizations.supportedLocales) {
        final loc = lookupAppLocalizations(l);
        expect(loc.barcodeCameraDenied.trim(), isNotEmpty);
        expect(loc.barcodeCameraUnavailable.trim(), isNotEmpty);
        expect(loc.barcodeCameraError('x'), contains('x'));
        expect(loc.barcodeOpenSettings.trim(), isNotEmpty);
      }
    });
  });
}
