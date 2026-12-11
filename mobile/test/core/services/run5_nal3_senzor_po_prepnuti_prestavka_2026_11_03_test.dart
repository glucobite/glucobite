/// ════════════════════════════════════════════════════════════════════════
/// ❔→✅ RUN5-NAL-3 (3. 11. 2026) — Jan po přepnutí účtu neviděl svůj běžící
/// Libre 3 (server ho měl).
///
/// PŘÍČINA (jedna ze dvou, tahle je v kódu jistá): `pullIfEmpty` si po
/// prázdné odpovědi serveru dává 6 h přestávku (`_lastEmptyPull`) — v PAMĚTI
/// služby. Úklid přepnutí účtu maže jen prefs ⇒ účet A bez senzorů a do 6 h
/// přihlášený účet B: obnova ze serveru se vůbec nezeptala.
///
/// Dnes spadne (druhé `pullIfEmpty` vrátí 0), po opravě projde (přestávka
/// platí jen pro tutéž generaci účtu). Regrese: v rámci jednoho účtu
/// přestávka platí dál.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/data/remote/sensor_sessions_api_client.dart';

class _MockSensorApi extends Mock implements SensorSessionsApiClient {}

const int _eva = 601;
const int _jan = 602;

Map<String, dynamic> _januvNaServeru() => <String, dynamic>{
      'client_session_id': 'jan-libre3',
      'started_at': DateTime.now()
          .subtract(const Duration(days: 2))
          .toUtc()
          .toIso8601String(),
      'expected_duration_days': 14,
      'sensor_type': 'libre3',
      'source': 'manual',
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockSensorApi api;
  late AccountScope scope;
  late SensorSessionService svc;
  late List<Map<String, dynamic>> naServeru;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    scope = AccountScope();
    await scope.setActiveAccountUserId(_eva);
    naServeru = <Map<String, dynamic>>[]; // Eva na serveru nic nemá
    api = _MockSensorApi();
    when(() => api.list(limit: any(named: 'limit')))
        .thenAnswer((_) async => naServeru);
    when(() => api.list()).thenAnswer((_) async => naServeru);
    svc = SensorSessionService(api: api, accountScope: scope);
  });

  test('po_prepnuti_uctu_obnova_nepocka_6_h_2026_11_03', () async {
    expect(await svc.pullIfEmpty(), 0); // Eva: server prázdný ⇒ přestávka

    // Přepnutí účtu: nové přihlášení (generace) + úklid prefs.
    AccountScope.bumpGeneration('login');
    await scope.setActiveAccountUserId(_jan);
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(SensorSessionService.storageKey);
    await prefs.remove(SensorSessionService.ownerKey);
    naServeru = <Map<String, dynamic>>[_januvNaServeru()];

    expect(await svc.pullIfEmpty(), 1,
        reason: 'Janův běžící Libre 3 se má obnovit hned',
    );
    expect((await svc.getActive()).map((s) => s.id), <String>['jan-libre3']);
  });

  test('stejny_ucet_prestavka_plati_dal_2026_11_03', () async {
    expect(await svc.pullIfEmpty(), 0);
    naServeru = <Map<String, dynamic>>[_januvNaServeru()];
    expect(await svc.pullIfEmpty(), 0, reason: 'přestávka 6 h beze změny');
    expect(await svc.pullIfEmpty(force: true), 1);
  });
}
