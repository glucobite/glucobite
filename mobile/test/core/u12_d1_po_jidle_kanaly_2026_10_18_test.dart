/// ════════════════════════════════════════════════════════════════════════
/// U12 / D1 A (majitel 18. 10. 2026, nález B14 zkušebny U11): upozornění
/// „po jídle" z POZADÍ jdou na stejné kanály jako z popředí.
///
/// DNES SPADNE: pozadí (`background_cgm_service.dart`) posílalo upozornění
/// po jídle — i úroveň `hypo` — na `cgm_foreground` (kanál trvalé notifikace,
/// Importance.low ⇒ bez zvuku). Sdílený `post_meal_kanaly.dart` neexistoval.
/// PO OPRAVĚ PROJDE: obě cesty berou kanál z `postMealKanal(level)`.
/// ⛔ Texty upozornění beze změny (B13), ⛔ opožděné `post_meal_late` beze změny.
///
///     cd mobile && flutter test test/core/u12_d1_po_jidle_kanaly_2026_10_18_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/post_meal_kanaly.dart';

String _src(String p) => File(p).readAsStringSync();

/// Úsek pozadí od načtení pending upozornění po jídle po jejich ACK.
String _postMealBlokPozadi() {
  final s = _src('lib/core/services/background_cgm_service.dart');
  final od = s.indexOf('/api/v1/post-meal-alerts/pending');
  final po = s.indexOf('ACK i při dedup skipu', od);
  expect(od, greaterThan(0));
  expect(po, greaterThan(od));
  return s.substring(od, po);
}

void main() {
  group('U12 D1 — kanály upozornění po jídle (18. 10. 2026)', () {
    test('test_kanal_podle_urovne_jako_v_popredi_2026_10_18', () {
      expect(postMealKanal('hypo').id, 'post_meal_hypo');
      expect(postMealKanal('hypo').importance, Importance.high);
      expect(postMealKanal('hypo').priority, Priority.high);
      expect(postMealKanal('hypo').vibrace, isTrue);
      expect(postMealKanal('low').id, 'post_meal_low');
      expect(postMealKanal('low').importance, Importance.defaultImportance);
      expect(postMealKanal('high').id, 'post_meal_high');
      expect(postMealKanal('high').importance, Importance.defaultImportance);
      // Neznámá úroveň ⇒ high (jako `default` v popředí).
      expect(postMealKanal('xyz').id, 'post_meal_high');
      for (final l in <String>['hypo', 'low', 'high', 'xyz']) {
        final k = postMealKanal(l);
        expect(k.id, isNot('cgm_foreground'));
        expect(k.importance, isNot(Importance.low));
        expect(k.nazev, isNot(k.id), reason: 'název kanálu ≠ ID');
        expect(k.androidKanal.importance, k.importance);
      }
    });

    test('test_pozadi_nepouziva_cgm_foreground_pro_upozorneni_po_jidle_2026_10_18',
        () {
      final blok = _postMealBlokPozadi();
      expect(blok, isNot(contains("channelId: 'cgm_foreground'")));
      expect(blok, contains('kanal: postMealKanal(level)'));
      expect(blok, contains('_showPostMealNotification('));
      // ⛔ Opožděná větev beze změny (tichý `post_meal_late`).
      expect(blok, contains("'post_meal_late',"));
      expect(blok, contains('importance: Importance.low,'));
      // ⛔ Texty beze změny (B13).
      expect(blok, contains("'⚠️ Vysoká glykémie po jídle'"));
      expect(blok, contains(r"'ℹ️ Kontrola po jídle: $mealName'"));
    });

    test('test_pozadi_bere_vlastnosti_kanalu_ze_sdileneho_helperu_2026_10_18',
        () {
      final s = _src('lib/core/services/background_cgm_service.dart');
      final i = s.indexOf('static Future<void> _showPostMealNotification(');
      expect(i, greaterThan(0));
      final telo = s.substring(i, s.indexOf('\n  }\n', i));
      for (final kus in <String>[
        'kanal.id,',
        'kanal.nazev,',
        'channelDescription: kanal.popis,',
        'importance: kanal.importance,',
        'priority: kanal.priority,',
        'NotificationCenter.record(',
      ]) {
        expect(telo, contains(kus), reason: kus);
      }
    });

    test('test_popredi_bere_kanal_ze_stejneho_helperu_2026_10_18', () {
      final s = _src('lib/core/services/notification_service.dart');
      expect(s, contains('final kanal = postMealKanal(alertLevel);'));
      expect(s, contains('importance: kanal.importance,'));
      expect(s, contains('createNotificationChannel(k.androidKanal)'));
      // Žádná druhá (jiná) definice týchž kanálů.
      expect(s, isNot(contains("'post_meal_hypo'")));
      expect(s, isNot(contains("'post_meal_high'")));
      expect(s, isNot(contains("'post_meal_low'")));
    });
  });
}
