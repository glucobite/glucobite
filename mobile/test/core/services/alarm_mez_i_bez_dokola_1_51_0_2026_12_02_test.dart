// ⭐ 1.51.0 (majitel 2. 12. 2026 „vsechno to co tu je udelat“): horní mez 5 min
// platí i pro alarm nízké glykémie při VYPNUTÉM „hraje dokola“.
// Zkušebna 26. 11.: výchozí tón budíku má v souboru značku smyčky ⇒ obyčejný
// alarm hrál 5 min 41 s, dokud se nestáhla lišta (BACKLOG „1.49.2: … VYPNUTÉM“).
//
// Hlídá: (1) mez jen u prahového alarmu nízké glykémie (kanál nízké), (2) ne
// u trendových hlášek a jiných kanálů, (3) vlastní přehrávač mez hlídá sám ⇒
// tady ne, (4) „dokola“ beze změny, (5) napojení v `_showNotification`.
// ⛔ Prahy, opakování po 15 min, ID kanálů — beze změny (hlídají jiné testy).
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/alarm_dokola.dart';

void main() {
  group('AlarmDokola.hlidatMez', () {
    test('vypnuté „dokola“ + prahový alarm nízké ⇒ mez ANO (nové v 1.51.0)', () {
      expect(
        AlarmDokola.hlidatMez(dokola: false, prehravac: false, asAlarmCategory: true, kanalNizke: true),
        isTrue,
      );
    });

    test('trendová hláška na kanálu nízké (bez kategorie alarm) ⇒ ne', () {
      expect(
        AlarmDokola.hlidatMez(dokola: false, prehravac: false, asAlarmCategory: false, kanalNizke: true),
        isFalse,
      );
    });

    test('jiný kanál (vysoká, připomínky) ⇒ ne', () {
      expect(
        AlarmDokola.hlidatMez(dokola: false, prehravac: false, asAlarmCategory: true, kanalNizke: false),
        isFalse,
      );
    });

    test('hraje vlastní přehrávač ⇒ ne (mez hlídá přehrávač sám)', () {
      expect(
        AlarmDokola.hlidatMez(dokola: true, prehravac: true, asAlarmCategory: true, kanalNizke: true),
        isFalse,
      );
    });

    test('„dokola“ bez přehrávače ⇒ ano jako v 1.49.1 / 1.50.0', () {
      expect(
        AlarmDokola.hlidatMez(dokola: true, prehravac: false, asAlarmCategory: true, kanalNizke: true),
        isTrue,
      );
    });

    test('mez je pořád 5 minut', () {
      expect(AlarmDokola.mez, const Duration(minutes: 5));
    });
  });

  test('V5-4: doprovodná upozornění tiše jen když hraje přehrávač, alarm sám ne', () {
    final zdroj = File('lib/core/services/background_cgm_service.dart').readAsStringSync();
    final i = zdroj.indexOf('static Future<void> _showNotification({');
    final telo = zdroj.substring(i, zdroj.indexOf('await NotificationCenter.record(', i));
    final blok = telo.substring(telo.indexOf('var doprovodTise = false;'));
    expect(
      blok.substring(0, blok.indexOf('AndroidNotificationDetails detaily')),
      allOf(
        contains('if (!asAlarmCategory) {'),
        contains('await GlucobiteAlarm.hraje()'),
        contains('doprovodTise = false;'),
      ),
    );
    expect(telo, contains('silent: tise || prehravac || doprovodTise,'));
  });

  test('K51-2: tichý přepis po mezi drží čas prvního zobrazení (when), první zobrazení ne', () {
    final zdroj = File('lib/core/services/background_cgm_service.dart').readAsStringSync();
    final i = zdroj.indexOf('static Future<void> _showNotification({');
    final telo = zdroj.substring(i, zdroj.indexOf('await NotificationCenter.record(', i));
    final kdy = telo.indexOf('final kdyPrvniZobrazeni = DateTime.now().millisecondsSinceEpoch;');
    expect(kdy, greaterThan(0));
    // čas se bere PŘED prvním zobrazením
    expect(kdy, lessThan(telo.indexOf('await _notifications.show(')));
    expect(telo, contains('when: tise ? kdyPrvniZobrazeni : null,'));
    expect(telo, contains('showWhen: true,'));
  });

  test('napojení: tichý přepis po mezi řídí hlidatMez s kanálem nízké', () {
    final zdroj = File('lib/core/services/background_cgm_service.dart').readAsStringSync();
    final i = zdroj.indexOf('static Future<void> _showNotification({');
    final telo = zdroj.substring(i, zdroj.indexOf('await NotificationCenter.record(', i));
    final vetev = telo.indexOf('} else if (AlarmDokola.hlidatMez(');
    expect(vetev, greaterThan(0));
    final hlava = telo.substring(vetev, telo.indexOf(')) {', vetev));
    expect(hlava, contains('kanalNizke: isLowAlarm'));
    expect(hlava, contains('prehravac: prehravac'));
    final zbytek = telo.substring(vetev);
    expect(zbytek, contains('Future<void>.delayed(AlarmDokola.mez'));
    expect(zbytek, contains('await _notifications.cancel(id);'));
    // upozornění zůstane v liště jen tiše přepsané (ne smazané)
    expect(zbytek, contains('NotificationDetails(android: detaily(tise: true))'));
  });
}
