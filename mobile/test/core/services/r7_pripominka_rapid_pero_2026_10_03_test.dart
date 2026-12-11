import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/insulin_dose_reminder_service.dart';

/// ⭐ R7 (OPR-2, NOC-B11-03, 3. 10. 2026) — připomínku typu `rapid` zruší
/// jen dávka s nastaveným perem, které sedí.
///
/// Modelová situace zadání: připomínka rapid 6 U ve 12:00 bez nastaveného
/// pera, bolus 4 U v 9:30 ⇒ DNES zrušeno → PO OPRAVĚ připomínka přijde.
/// Pojistky: rapid s nastaveným perem (sedí ⇒ ruší, nesedí ⇒ neruší),
/// typ `long` bez pera beze změny (ruší).
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final now = DateTime(2026, 10, 3, 9, 35);

  Future<SharedPreferences> pripominka({
    required String typ,
    int hodina = 12,
    String? pero,
  }) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(InsulinDoseReminderService.kEnabled, true);
    await prefs.setInt(InsulinDoseReminderService.kHour, hodina);
    await prefs.setInt(InsulinDoseReminderService.kMinute, 0);
    await prefs.setDouble(InsulinDoseReminderService.kUnits, 6);
    await prefs.setString(InsulinDoseReminderService.kType, typ);
    if (pero != null) {
      await prefs.setString(InsulinDoseReminderService.kPen, pero);
    }
    return prefs;
  }

  test('rapid bez pera, bolus 9:30 ⇒ připomínka se NEzruší_2026_10_03',
      () async {
    final prefs = await pripominka(typ: 'rapid');
    expect(
      InsulinDoseReminderService.rusiDnesniPripominku(
        prefs,
        typ: 'rapid',
        cas: DateTime(2026, 10, 3, 9, 30),
        now: now,
      ),
      isFalse,
    );
  });

  test('rapid s perem: stejné pero ruší, jiné ne_2026_10_03', () async {
    final prefs = await pripominka(typ: 'rapid', pero: 'PERO-A');
    expect(
      InsulinDoseReminderService.rusiDnesniPripominku(
        prefs,
        typ: 'rapid',
        pero: 'PERO-A',
        cas: DateTime(2026, 10, 3, 9, 30),
        now: now,
      ),
      isTrue,
    );
    expect(
      InsulinDoseReminderService.rusiDnesniPripominku(
        prefs,
        typ: 'rapid',
        pero: 'PERO-B',
        cas: DateTime(2026, 10, 3, 9, 30),
        now: now,
      ),
      isFalse,
    );
  });

  test('long bez pera beze změny — ruší_2026_10_03', () async {
    final prefs = await pripominka(typ: 'long', hodina: 22);
    expect(
      InsulinDoseReminderService.rusiDnesniPripominku(
        prefs,
        typ: 'long',
        cas: DateTime(2026, 10, 3, 21, 0),
        now: DateTime(2026, 10, 3, 21, 5),
      ),
      isTrue,
    );
  });
}
