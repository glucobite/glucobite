/// ════════════════════════════════════════════════════════════════════════
/// T1-25 (T2-A, 30. 9. 2026) — model hodinek jako NÁZEV, ne číslo dílu.
///
/// Tester při párování viděl „006-B…". Čísla dílů 6 podporovaných produktů
/// jsou z výstupu kompilátoru Connect IQ SDK
/// (`garmin-widget/GlucoBiteWidget/bin/*.prg.debug.xml`, `<deviceInfo
/// partNumber=…>`), ⛔ ne odhadem.
///
/// Dnes spadne: `garminModelLabel('006-B4115-00')` vrací syrový řetězec.
/// MUTACE: smazat řádek mapy ⇒ test 1; mapovat i neznámé ⇒ test 2.
///
///     cd mobile && flutter test test/data/remote/t2a_garmin_model_partnumber_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/garmin_pair_api_client.dart';

void main() {
  test('1) ⭐ čísla dílů podporovaných hodinek ⇒ název modelu', () {
    const ocekavane = <String, String>{
      '006-B4115-00': 'Venu Sq 2',
      '006-B4534-00': 'fēnix 8 43 mm',
      '006-B4536-00': 'fēnix 8 47 mm',
      '006-B4532-00': 'fēnix 8 47 mm Solar',
      '006-B4533-00': 'fēnix 8 51 mm Solar',
      '006-B4631-00': 'fēnix 8 Pro 47 mm',
    };
    ocekavane.forEach((cislo, nazev) {
      expect(garminModelLabel(cislo), nazev, reason: cislo);
      expect(garminModelLabel(' ${cislo.toLowerCase()} '), nazev);
    });
    const zarizeni = GarminDevice(
      id: 1,
      deviceType: 'garmin_ciq',
      deviceModel: '006-B4532-00',
    );
    expect(zarizeni.title, 'Garmin fēnix 8 47 mm Solar');
  });

  test('2) ⛔ neznámé číslo dílu zůstane syrové (nic se nevymýšlí)', () {
    expect(garminModelLabel('006-B9999-00'), '006-B9999-00');
    expect(garminModelLabel('006-B4115-01'), '006-B4115-01');
    // Product id (starší cesta) funguje dál.
    expect(garminModelLabel('venusq2'), 'Venu Sq 2');
  });
}
