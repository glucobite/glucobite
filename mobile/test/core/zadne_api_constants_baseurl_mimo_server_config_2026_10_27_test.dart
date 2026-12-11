/// ════════════════════════════════════════════════════════════════════════
/// ⭐ Vlna „Tvůj server" (27. 10. 2026, VV-B2) — hlídací test: adresa serveru
/// má JEDEN zdroj pravdy (`lib/core/config/server_config.dart`).
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE": do 1.36 četlo `ApiConstants.baseUrl`
/// přímo 10 míst (injection, api_client, app_version_gate, crash_reporter,
/// error_telemetry 2×, monitor_heartbeat_reporter, auth_repository_impl,
/// background_cgm_service 2×) ⇒ změna serveru by se tam nepropsala.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('zadne_api_constants_baseurl_mimo_server_config_2026_10_27', () {
    final nalezy = <String>[];
    for (final f in Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'))) {
      final cesta = f.path.replaceAll(r'\', '/');
      if (cesta == 'lib/core/config/server_config.dart') continue;
      final radky = f.readAsLinesSync();
      for (var i = 0; i < radky.length; i++) {
        final r = radky[i].trimLeft();
        if (r.startsWith('//')) continue;
        if (r.contains('ApiConstants.baseUrl')) nalezy.add('$cesta:${i + 1}');
      }
    }
    expect(nalezy, isEmpty);
  });

  test('Dio appky se napojí na ServerConfig (jedno místo pro změnu)', () {
    expect(
      File('lib/data/remote/api_client.dart').readAsStringSync(),
      contains('ServerConfig.pripojDio(dio);'),
    );
    final inj = File('lib/injection.dart').readAsStringSync();
    expect(inj, contains('ServerConfig.pripojDio(authDio);'));
    // Migrace Q2 PŘED vytvořením Dio a před prvním _reconcileAccount.
    expect(
      inj.indexOf('await ServerConfig.nacti();'),
      lessThan(inj.indexOf('ApiClient.create(')),
    );
  });
}
