// ════════════════════════════════════════════════════════════════════════
// 🧬 F9 „Darování dat" (23. 10. 2026) — klient `/api/v1/donation/*`.
//
// Dnes spadne (klient ani modely neexistují) → po implementaci projde.
// Hlídá: parsování stavu, chybějící pole = null (⛔ vymyšlená nula / zapnuto,
// DK11), volitelné kategorie ve výchozím stavu VYPNUTÉ, 404 = starší server,
// 409 nese důvod, tělo zapnutí, sanitace názvu souboru, odvolání bez příjemců.
//
//     cd mobile && flutter test test/data/donation_api_client_2026_10_23_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';

class _Http implements HttpClientAdapter {
  _Http(this.route);

  final (int, Object?, Map<String, List<String>>) Function(RequestOptions o)
      route;
  final List<RequestOptions> volani = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    volani.add(options);
    final (status, body, headers) = route(options);
    if (body is List<int>) {
      return ResponseBody.fromBytes(body, status, headers: headers);
    }
    return ResponseBody.fromString(
      body is String ? body : jsonEncode(body),
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
        ...headers,
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

class _Rozbite implements HttpClientAdapter {
  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    throw DioException.connectionError(
      requestOptions: options,
      reason: 'test: server nedostupny',
    );
  }

  @override
  void close({bool force = false}) {}
}

(DonationApiClient, _Http) _klient(
  (int, Object?, Map<String, List<String>>) Function(RequestOptions o) route,
) {
  final http = _Http(route);
  final dio = Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = http;
  return (DonationApiClient(dio: dio), http);
}

const Map<String, List<String>> _bez = <String, List<String>>{};

final Map<String, Object?> _plnyStav = <String, Object?>{
  'available': true,
  'reason_code': 'ok',
  'enabled': false,
  'consent': {'granted': false, 'version': 5},
  'identity': {
    'exists': false,
    'donor_id_short': null,
    'revocation_code_shown': false,
  },
  'settings': {
    'enabled': false,
    'categories': <String, bool>{},
    'interval_days': 30,
  },
  'last_package': null,
  'next_due_at': null,
  'recipients': [
    {'label': 'hlavni', 'fingerprint_short': 'ab12 cd34 ef56 7890'},
  ],
  'recipients_overridden_by_env': false,
  'format_version': '1.0.0',
  'categories_catalog': [
    {'key': 'glucose', 'default': true, 'risk': 'medium', 'has_data': true},
    {'key': 'insulin', 'default': true, 'risk': 'low'},
    // ⚠️ Server tu schválně tvrdí „výchozí zapnuto" — appka ⛔ nesmí.
    {'key': 'garmin', 'default': true, 'risk': 'high', 'has_data': false},
    {'key': 'oura', 'default': true, 'risk': 'high'},
    {'key': 'macros', 'default': false, 'risk': 'low'},
    {'key': 'bolus_suggestions', 'default': true, 'risk': 'low'},
    {'key': 'alerts', 'default': true, 'risk': 'low'},
    {'key': 'body', 'default': true, 'risk': 'high'},
  ],
};

void main() {
  test('stav se načte celý_2026_10_23', () async {
    final (api, http) = _klient((o) => (200, _plnyStav, _bez));
    final s = await api.getStatus();
    expect(http.volani.single.path, '/api/v1/donation/status');
    expect(s.available, isTrue);
    expect(s.reasonCode, 'ok');
    expect(s.consentVersion, '5');
    expect(s.recipients.single.fingerprint, 'ab12 cd34 ef56 7890');
    expect(s.catalog.length, 8);
    expect(s.catalog.firstWhere((c) => c.key == 'garmin').hasData, isFalse);
    expect(s.catalog.firstWhere((c) => c.key == 'insulin').hasData, isNull);
    expect(s.vychoziInterval, 30);
  });

  test('chybějící pole = null, chybí available ⇒ NEdostupné_2026_10_23',
      () async {
    final (api, _) = _klient((o) => (200, <String, Object?>{}, _bez));
    final s = await api.getStatus();
    expect(s.available, isFalse, reason: 'fail-closed, ⛔ ne „dostupné"');
    expect(s.reasonCode, isNull, reason: 'DK11: neznámý důvod ⛔ není „ok"');
    expect(s.enabled, isFalse);
    expect(s.consentGranted, isNull);
    expect(s.lastPackage, isNull);
    expect(s.catalog, isEmpty);
    expect(s.vychoziInterval, kDonationDefaultInterval);
  });

  test('volitelné kategorie jsou ve výchozím stavu VYPNUTÉ_2026_10_23',
      () async {
    final (api, _) = _klient((o) => (200, _plnyStav, _bez));
    final vyber = (await api.getStatus()).vychoziVyber();
    expect(vyber['glucose'], isTrue);
    expect(vyber['insulin'], isTrue);
    for (final k in [
      'garmin',
      'oura',
      'macros',
      'bolus_suggestions',
      'alerts',
      'body',
    ]) {
      expect(vyber[k], isFalse, reason: '$k musí být výchozí vypnuto');
    }
  });

  test('uložený výběr má přednost; jádro zůstává zamčené zapnuté_2026_10_23',
      () async {
    final stav = <String, Object?>{
      ..._plnyStav,
      'settings': {
        'categories': {'garmin': true, 'glucose': false},
        'interval_days': 1,
      },
    };
    final (api, _) = _klient((o) => (200, stav, _bez));
    final s = await api.getStatus();
    expect(s.vychoziVyber()['garmin'], isTrue);
    // 🔒 Jádro (majitel 23. 10. „ano zamknout") ⛔ nejde vypnout ani
    // uloženým stavem.
    expect(s.vychoziVyber()['glucose'], isTrue);
    expect(s.catalog.firstWhere((c) => c.key == 'glucose').povinna, isTrue);
    expect(s.catalog.firstWhere((c) => c.key == 'garmin').povinna, isFalse);
    expect(s.vychoziInterval, 1);
  });

  test('404 na stavu = starší server, který darování nezná_2026_10_23',
      () async {
    final (api, _) = _klient(
      (o) => (404, {'error': 'Not Found', 'status_code': 404}, _bez),
    );
    try {
      await api.getStatus();
      fail('má vyhodit');
    } catch (e) {
      expect(
        DonationApiChyba.z(e).kodDuvodu(proStav: true),
        kDonationServerUnsupported,
      );
      // U jiných volání ⛔ 404 neznamená „starší server".
      expect(DonationApiChyba.z(e).kodDuvodu(), 'nevime');
    }
  });

  test('409 nese důvod v reason_code (obal error)_2026_10_23', () async {
    final (api, _) = _klient(
      (o) => (
        409,
        {
          'error': {
            'code': 'donation_unavailable',
            'message': 'x',
            'reason_code': 'server_disabled',
          },
          'status_code': 409,
        },
        _bez,
      ),
    );
    try {
      await api.buildPackage();
      fail('má vyhodit');
    } catch (e) {
      expect(DonationApiChyba.z(e).kodDuvodu(), 'server_disabled');
    }
  });

  test('409 consent_missing (obal detail) ⇒ consent_missing_2026_10_23',
      () async {
    final (api, _) = _klient(
      (o) => (
        409,
        {
          'detail': {'code': 'consent_missing', 'message': 'x'},
        },
        _bez,
      ),
    );
    try {
      await api.enable(
        categories: const {'glucose': true},
        intervalDays: 7,
        consentVersion: '5',
      );
      fail('má vyhodit');
    } catch (e) {
      expect(DonationApiChyba.z(e).kodDuvodu(), 'consent_missing');
    }
  });

  test('server nedostupný ⇒ kód spojení_2026_10_23', () async {
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))
      ..httpClientAdapter = _Rozbite();
    try {
      await DonationApiClient(dio: dio).getStatus();
      fail('má vyhodit');
    } catch (e) {
      expect(
        DonationApiChyba.z(e).kodDuvodu(proStav: true),
        kDonationConnection,
      );
    }
  });

  test('zapnutí posílá 18+ potvrzení a verzi souhlasu_2026_10_23', () async {
    final (api, http) = _klient(
      (o) => (
        200,
        {
          'enabled': true,
          'donor_id': 'd-1',
          'revocation_code': 'ABCD-EFGH',
          'revocation_code_already_shown': false,
          'next_due_at': '2026-10-30T10:00:00Z',
        },
        _bez,
      ),
    );
    final r = await api.enable(
      categories: const {'glucose': true, 'garmin': false},
      intervalDays: 7,
      consentVersion: '5',
    );
    final body = http.volani.single.data as Map<String, dynamic>;
    expect(http.volani.single.path, '/api/v1/donation/enable');
    expect(body['adult_and_own_data'], isTrue);
    expect(body['consent_version'], '5');
    expect(body['interval_days'], 7);
    expect(body['categories'], {'glucose': true, 'garmin': false});
    expect(r.revocationCode, 'ABCD-EFGH');
    expect(r.nextDueAt, DateTime.utc(2026, 10, 30, 10));
  });

  test('náhled: počty, posunuté období, text_2026_10_23', () async {
    final (api, _) = _klient(
      (o) => (
        200,
        {
          'counts': {'entries.json': 288, 'treatments.json': 12},
          'period': {'from': '2019-05-01', 'to': '2019-05-02'},
          'removed': ['note', 'meal_name'],
          'preview_text': 'GlucoBite náhled',
          'sample_window_days': 1,
        },
        _bez,
      ),
    );
    final n = await api.preview(categories: const {'glucose': true});
    expect(n.counts['entries.json'], 288);
    expect(n.periodFrom, '2019-05-01');
    expect(n.removed, ['note', 'meal_name']);
    expect(n.previewText, 'GlucoBite náhled');
  });

  test('stažení: název ze serveru se sanitizuje_2026_10_23', () async {
    final (api, _) = _klient(
      (o) => (
        200,
        const <int>[1, 2, 3],
        {
          'content-disposition': [
            'attachment; filename="../../etc/x y.gbdonation"',
          ],
        },
      ),
    );
    final f = await api.downloadPackage(
      const DonationPackage(id: 3, donationId: 'uuid-3'),
    );
    expect(f.bytes, [1, 2, 3]);
    expect(f.fileName.contains('/'), isFalse);
    expect(f.fileName.endsWith('.gbdonation'), isTrue);
    expect(
      DonationApiClient.fileNameFrom(null, fallback: 'uuid-3.gbrevoke'),
      'uuid-3.gbrevoke',
    );
  });

  test('odvolání bez příjemců: kód a donor_id k ručnímu odeslání_2026_10_23',
      () async {
    final (api, http) = _klient(
      (o) => (
        200,
        {
          'revoked': true,
          'deleted_packages': 2,
          'revocation_package': null,
          'reason_code_if_null': 'no_recipients',
          'donor_id': 'donor-uuid',
          'revocation_code': 'WXYZ-1234',
        },
        _bez,
      ),
    );
    final r = await api.revoke();
    expect((http.volani.single.data as Map)['confirm'], isTrue);
    expect(r.revocationPackage, isNull);
    expect(r.reasonCodeIfNull, 'no_recipients');
    expect(r.deletedPackages, 2);
    expect(r.revocationCode, 'WXYZ-1234');
  });

  test('balíčky: chybějící počet / velikost = null, ne 0_2026_10_23',
      () async {
    final (api, _) = _klient(
      (o) => (
        200,
        [
          {'id': 1, 'status': 'ready', 'kind': 'data'},
          {'id': 2, 'status': 'failed', 'reason_code': 'timeout'},
        ],
        _bez,
      ),
    );
    final l = await api.listPackages();
    expect(l.length, 2);
    expect(l.first.sizeBytes, isNull);
    expect(l.first.jePripraven, isTrue);
    expect(l.last.reasonCode, 'timeout');
  });
}
