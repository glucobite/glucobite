import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/notification_service.dart';

/// V1-E / C14 (Q14 A) → předáno V1-Z (25. 9. 2026): upozornění po jídle
/// z POZADÍ (`_bgSyncCGM`, blok `post-meal-alerts/pending`) jde přes STEJNÉ
/// pravidlo stáří jako popředí.
///
/// Noc: telefon zamčený, síť vypadla ve 22:00, večeře 19:00. Ráno v 7:00 se
/// stáhne alert „CGM 3,1 — hypo po večeři". Dřív ho BG cesta ukázala jako
/// „⚠️ Vysoká glykémie po jídle" / aktuální stav na kanálu `cgm_foreground`.
/// Teď: tichý záznam „Upozornění dorazilo opožděně — jen záznam".
///
///     cd mobile && flutter test test/core/services/bg_post_meal_stari_2026_09_25_test.dart
String _bgBlok() {
  final f = File('lib/core/services/background_cgm_service.dart');
  expect(f.existsSync(), isTrue, reason: 'test se pouští z mobile/');
  final src = f.readAsStringSync();
  final od = src.indexOf('post-meal-alerts/pending');
  expect(od, greaterThan(0), reason: 'BG blok post-meal nenalezen');
  final doo = src.indexOf('post-meal drain error', od);
  expect(doo, greaterThan(od));
  return src.substring(od, doo);
}

void main() {
  test('noční model: večeře 19:00, alert stažen v 7:00 → STARÝ', () {
    final vecere = DateTime(2026, 9, 24, 19, 0);
    final rano = DateTime(2026, 9, 25, 7, 0);
    expect(
      NotificationService.isPostMealAlertStale(
        mealTimestamp: vecere,
        now: rano,
      ),
      isTrue,
    );
    final text = NotificationService.buildPostMealAlertText(
      mealName: 'Večeře',
      alertLevel: 'hypo',
      cgmAtCheck: 3.1,
      mealTimestamp: vecere,
      now: rano,
    );
    expect(text.isStale, isTrue);
    expect(text.body, isNot(contains('Snězte')));
  });

  test('BG blok počítá stáří přes isPostMealAlertStale z meal_timestamp', () {
    final blok = _bgBlok();
    // ⛔ Dnes (před V1-Z) BG blok stáří vůbec nezná ⇒ spadne.
    expect(blok.contains('NotificationService.isPostMealAlertStale('), isTrue);
    expect(blok.contains("raw['meal_timestamp']"), isTrue);
  });

  test('starý alert z BG jde na tichý kanál post_meal_late s textem záznamu',
      () {
    final blok = _bgBlok();
    expect(blok.contains("'post_meal_late'"), isTrue);
    expect(blok.contains('Importance.low'), isTrue);
    expect(blok.contains('playSound: false'), isTrue);
    expect(blok.contains('NotificationService.buildPostMealAlertText('), isTrue);
  });

  // 🔴 U12 / D1 A (majitel 18. 10. 2026, B14): čerstvý alert z BG už ⛔ není
  // na tichém `cgm_foreground`, ale na kanálu podle úrovně jako v popředí
  // (`post_meal_kanaly.dart`). Podrobně: `u12_d1_po_jidle_kanaly_2026_10_18_test`.
  test('čerstvý alert z BG: kanál podle úrovně (jako popředí), ne cgm_foreground',
      () {
    final blok = _bgBlok();
    expect(blok.contains("channelId: 'cgm_foreground'"), isFalse);
    expect(blok.contains('kanal: postMealKanal(level)'), isTrue);
    expect(blok.contains('} else if (shouldShow) {'), isTrue);
  });
}
