// E1 (2026-08): po návratu z Oura OAuth se stav MUSÍ ověřovat opakovaně.
//
// Nález: `Future.delayed(3s)` + jediné načtení stavu → pomalejší přihlášení
// vypadalo jako selhání, i když prošlo. Testy hlídají stop-podmínky pollingu:
// potvrzení co nejdřív, strop se dodrží, chyba sítě polling nezabije a
// odpojený widget se dál neptá.
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/utils/poll_until.dart';

void main() {
  // Spánek nahrazujeme počítadlem — test nesmí reálně čekat.
  late List<Duration> slept;
  Future<void> fakeSleep(Duration d) async => slept.add(d);

  setUp(() => slept = <Duration>[]);

  test('potvrzení hned při 1. pokusu → žádné čekání', () async {
    var calls = 0;
    final ok = await pollUntil(
      probe: () async {
        calls++;
        return true;
      },
      interval: const Duration(seconds: 1),
      timeout: const Duration(seconds: 15),
      sleep: fakeSleep,
    );

    expect(ok, isTrue);
    expect(calls, 1);
    expect(slept, isEmpty);
  });

  test('pomalejší přihlášení: potvrdí se až na 4. pokus', () async {
    var calls = 0;
    final ok = await pollUntil(
      probe: () async {
        calls++;
        return calls >= 4;
      },
      interval: const Duration(seconds: 1),
      timeout: const Duration(seconds: 15),
      sleep: fakeSleep,
    );

    expect(ok, isTrue, reason: 'dřív by po 3 s hlásilo selhání');
    expect(calls, 4);
    expect(slept.length, 3);
  });

  test('chyba během ověřování polling nezabije', () async {
    var calls = 0;
    final ok = await pollUntil(
      probe: () async {
        calls++;
        if (calls < 3) throw Exception('server chvíli neodpovídal');
        return true;
      },
      interval: const Duration(milliseconds: 1),
      timeout: const Duration(seconds: 15),
      sleep: fakeSleep,
    );

    expect(ok, isTrue);
    expect(calls, 3);
  });

  test('strop se dodrží a vrací se „nepotvrzeno" (ne výjimka)', () async {
    var calls = 0;
    final ok = await pollUntil(
      probe: () async {
        calls++;
        return false;
      },
      interval: Duration.zero,
      // Strop v minulosti → po prvním pokusu se končí.
      timeout: const Duration(microseconds: -1),
      sleep: fakeSleep,
    );

    expect(ok, isFalse);
    expect(calls, 1);
    expect(slept, isEmpty, reason: 'po vypršení se už nečeká');
  });

  test('odpojený widget (isActive=false) se dál neptá', () async {
    var calls = 0;
    var alive = true;
    final ok = await pollUntil(
      probe: () async {
        calls++;
        alive = false; // widget se mezitím odpojil
        return false;
      },
      interval: const Duration(seconds: 1),
      timeout: const Duration(seconds: 15),
      isActive: () => alive,
      sleep: fakeSleep,
    );

    expect(ok, isFalse);
    expect(calls, 1);
    expect(slept, isEmpty);
  });
}
