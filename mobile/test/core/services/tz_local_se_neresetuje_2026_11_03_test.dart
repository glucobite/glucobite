/// ════════════════════════════════════════════════════════════════════════
/// 🕐 K-R5V-1 (3. 11. 2026) — `tz.local` se po kontrole pásma neresetuje.
///
/// PROČ: `tzdata.initializeTimeZones()` (volané v `posunPasemMinut`,
/// `pasmaSeStejnymPosunem` i `detectIanaTimeZone`) při každém volání
/// přenačte databázi a nastaví `tz.local` na UTC. Dnes po kontrole posunu
/// zůstane `tz.local` = UTC ⇒ testy padají; po opravě (databáze jednou,
/// `zajistiDatabaziPasem`) zůstane nastavené pásmo.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:timezone/data/latest.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

import 'package:mobile/core/services/timezone_sync_service.dart';

void main() {
  final ted = DateTime.utc(2026, 11, 3, 12);

  setUp(() {
    tzdata.initializeTimeZones();
    tz.setLocalLocation(tz.getLocation('Europe/Prague'));
  });

  test('posun_pasem_nemeni_tz_local_2026_11_03', () {
    expect(posunPasemMinut('Europe/Prague', 'Asia/Tokyo', ted), 480);
    expect(tz.local.name, 'Europe/Prague');
  });

  test('stejny_posun_nemeni_tz_local_2026_11_03', () {
    expect(
      pasmaSeStejnymPosunem('Europe/Prague', 'Europe/Bratislava', ted),
      isTrue,
    );
    expect(tz.local.name, 'Europe/Prague');
  });

  test('detekce_bez_setlocal_nemeni_tz_local_2026_11_03', () {
    detectIanaTimeZone(now: ted, setLocal: false);
    expect(tz.local.name, 'Europe/Prague');
  });

  test('zajisti_databazi_nacte_jen_kdyz_chybi_2026_11_03', () {
    zajistiDatabaziPasem();
    expect(tz.timeZoneDatabase.locations, isNotEmpty);
    expect(tz.local.name, 'Europe/Prague');
  });
}
