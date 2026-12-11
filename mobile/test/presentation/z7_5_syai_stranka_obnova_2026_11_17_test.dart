// ⭐ Z7-5 (17. 11. 2026): stránka Syai po návratu z pozadí ukázala zároveň
// „Syai připojeno ✅" (karta se obnovuje každých 20 s) a „zatím žádná
// hodnota" (stránka se načetla jen při otevření). Teď se stránka načte
// znovu po návratu z pozadí a ve stejném 20s rytmu jako karta.
// ⛔ Jen zobrazení — příjem hodnot ani alarmy se nemění.
//
// Před opravou padá: stránka neměla `WidgetsBindingObserver` ani časovač.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  final s = File('lib/presentation/pages/cgm/sensor_syai_page.dart')
      .readAsStringSync();

  test('obnova po návratu z pozadí (resumed ⇒ _nacti)', () {
    expect(s, contains('with WidgetsBindingObserver'));
    expect(s, contains('WidgetsBinding.instance.addObserver(this)'));
    expect(s, contains('WidgetsBinding.instance.removeObserver(this)'));
    expect(
      RegExp(r'AppLifecycleState\.resumed[^;]*_nacti\(\)').hasMatch(s),
      isTrue,
    );
  });

  test('stejný 20s rytmus jako karta + zrušení časovače', () {
    expect(s, contains('Timer.periodic(const Duration(seconds: 20)'));
    expect(s, contains('_obnova?.cancel()'));
    final karta = File('lib/presentation/widgets/syai_zapnuti_karta.dart')
        .readAsStringSync();
    expect(karta, contains('Timer.periodic(const Duration(seconds: 20)'));
  });
}
