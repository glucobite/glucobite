/// ════════════════════════════════════════════════════════════════════════
/// N5 / NEW-MOB-03 (audit 2026-09-27, rozhodnutí majitele 28. 9. — Q3 A) —
/// starší záloha (PUT) ⛔ nesmí oživit právě smazaný senzor.
///
/// ⭐ Modelová situace: přidáš senzor omylem (Libre 3) a hned ho smažeš.
/// Záloha (PUT celé sady) se na slabém signálu ještě odesílá. Dřív DELETE
/// odešel SOUBĚŽNĚ, předběhl ji a server pak PUT zpracoval jako poslední ⇒
/// `is_deleted = False` ⇒ senzor na serveru „žije" (obnova na novém telefonu
/// ho vrátí, u Libre zmizí nabídka „detekován nový senzor").
///
/// Po opravě: jedna sériová fronta pro PUT i DELETE — DELETE odejde až PO
/// záloze; id smazané během letu PUT dostane znovu tombstone a DELETE.
/// Fake server modeluje backend: PUT ⇒ živé, DELETE ⇒ smazané.
///
///     cd mobile && flutter test test/core/services/senzor_smazani_soubeh_2026_09_28_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/data/remote/sensor_sessions_api_client.dart';

class _MockSensorApi extends Mock implements SensorSessionsApiClient {}

/// Dopumpuje `unawaited` práce (fronta, SharedPreferences, mocky).
Future<void> _dobehnout() async {
  for (var i = 0; i < 20; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockSensorApi api;
  late SensorSessionService svc;
  // Fake server: id ⇒ true = živá session, false = smazaná (is_deleted).
  late Map<String, bool> server;
  late List<String> poradi;
  late Completer<void> pustitPut;
  late Completer<void> putOdeslan;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    api = _MockSensorApi();
    server = <String, bool>{};
    poradi = <String>[];
    pustitPut = Completer<void>();
    putOdeslan = Completer<void>();
    when(() => api.putAll(any())).thenAnswer((inv) async {
      final sada = List<Map<String, dynamic>>.from(
        inv.positionalArguments.first as List,
      );
      if (!putOdeslan.isCompleted) putOdeslan.complete();
      await pustitPut.future;
      // Backend `upsert_sensor_sessions`: PUT nastaví is_deleted = False.
      for (final s in sada) {
        server[s['client_session_id'] as String] = true;
      }
      poradi.add('PUT');
      return const <Map<String, dynamic>>[];
    });
    when(() => api.delete(any())).thenAnswer((inv) async {
      server[inv.positionalArguments.first as String] = false;
      poradi.add('DELETE');
    });
    svc = SensorSessionService(api: api);
  });

  test(
      '⭐ senzor přidaný omylem a hned smazaný ⇒ DELETE až PO záloze, na '
      'serveru NEžije', () async {
    final s = await svc.addSensor(
      startedAt: DateTime.now().subtract(const Duration(hours: 1)),
      durationDays: 15,
      sensorType: 'libre3',
    );
    await putOdeslan.future; // záloha letí

    await svc.deleteSession(s.id);
    await _dobehnout();
    // Dnes: DELETE odešel souběžně (nezávislý příznak) ⇒ poradi = [DELETE]
    // už teď. Po opravě čeká ve frontě za PUT.
    expect(poradi, isEmpty, reason: 'DELETE ⛔ nepředběhne běžící PUT');

    pustitPut.complete();
    await _dobehnout();

    // Dnes: server[s] == true (PUT oživil), tombstone pryč ⇒ SPADNE.
    expect(poradi, <String>['PUT', 'DELETE']);
    expect(server.values.where((zije) => zije), isEmpty);
    expect(await svc.cekajiciSmazani(), isEmpty);
    expect(await svc.getAll(), isEmpty);
  });

  test('regrese: smazání bez běžící zálohy odejde hned (1× DELETE)', () async {
    pustitPut.complete();
    final s = await svc.addSensor(
      startedAt: DateTime.now().subtract(const Duration(hours: 1)),
      durationDays: 15,
    );
    await _dobehnout();
    expect(poradi, <String>['PUT']);

    await svc.deleteSession(s.id);
    await _dobehnout();

    expect(poradi, <String>['PUT', 'DELETE']);
    expect(await svc.cekajiciSmazani(), isEmpty);
  });

  test('⛔ bez zablokování: push během běžící zálohy doběhne po ní', () async {
    await svc.addSensor(
      startedAt: DateTime.now().subtract(const Duration(hours: 1)),
      durationDays: 15,
    );
    await putOdeslan.future;

    var hotovo = false;
    unawaited(svc.push().then((_) => hotovo = true));
    await _dobehnout();
    expect(hotovo, isFalse, reason: 'čeká za běžící zálohou');

    pustitPut.complete();
    await _dobehnout();
    expect(hotovo, isTrue, reason: 'push volá flush bez druhého zamčení');
    expect(poradi, <String>['PUT'], reason: 'druhý PUT se nezakládá');
  });
}
