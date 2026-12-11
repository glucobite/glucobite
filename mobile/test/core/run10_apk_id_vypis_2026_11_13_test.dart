// ⭐ RUN10 / APK-ID-VYPIS (13. 11. 2026, majitel RUN10 schválil).
//
// Zkouška návodu ve VM 11. 11. 2026: řádek „GlucoBite: ID aplikace …“ se ve
// výpisu `flutter build apk` bez `-v` neukázal — skript ID aplikace psal přes
// `logger.lifecycle` a Flutter úroveň lifecycle skrývá. ⇒ `logger.quiet`.
// Dnes spadne (lifecycle) → po opravě projde. Že se řádek opravdu ukáže,
// ověřuje build zkušebního APK (bez `-v`).
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('run10_id_aplikace_vypis_pres_quiet_2026_11_13', () {
    final src =
        File('android/gradle/gb-application-id.gradle').readAsStringSync();
    expect(src, isNot(contains('logger.lifecycle(')));
    expect(
      RegExp(r'logger\.quiet\(\s*"GlucoBite: ID aplikace').allMatches(src).length,
      2,
    );
  });
}
