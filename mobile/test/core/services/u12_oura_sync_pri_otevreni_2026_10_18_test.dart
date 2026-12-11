// ════════════════════════════════════════════════════════════════════════
// U12 / R5 B (majitel 18. 10. 2026 „R5 - A + B"): Oura sync při otevření
// appky a návratu do popředí (`docs/NAVRH-OURA-SYNC-2026-10-18.md`).
//
// DNES (před U12): telefon Ouru sám nesynchronizoval nikdy (H1) a odznak na
// Přehledu se načetl jen jednou — cache `oura:*` (TTL 90 s) a `initState`
// (H2). Data se objevila až po ťuknutí na „Synchronizovat".
//
// PO U12: `POST /api/v1/oura/sync-if-stale` při studeném startu a `resumed`
// (jen popředí, fire-and-forget, brzda 10 min i v telefonu); po
// `completed` / `partial` se zahodí cache `oura:*` a odznaky se přenačtou.
// Starší backend (404) ⇒ ticho.
//
// DNES SPADNE: `OuraApiClient.syncIfStale`, `OuraForegroundSync` ani
// napojení v `dashboard_page.dart` neexistují. PO OPRAVĚ PROJDE.
//
//     cd mobile && flutter test test/core/services/u12_oura_sync_pri_otevreni_2026_10_18_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/oura_foreground_sync.dart';
import 'package:mobile/core/utils/async_cache.dart';
import 'package:mobile/data/remote/oura_api_client.dart';

/// Server na oko: odpoví na `/oura/sync-if-stale` připraveným kódem a JSONem.
class _Server implements HttpClientAdapter {
  _Server(this.kod, [this.telo = const <String, dynamic>{}]);
  final int kod;
  final Map<String, dynamic> telo;
  final List<String> cesty = <String>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    cesty.add('${options.method} ${options.path}');
    return ResponseBody.fromString(
      jsonEncode(telo),
      kod,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>[Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

OuraApiClient _klient(_Server s) =>
    OuraApiClient(dio: Dio()..httpClientAdapter = s);

/// Oura API na oko pro [OuraForegroundSync] (počítá volání).
class _FakeOura implements OuraApiClient {
  _FakeOura(this.vysledky);
  final List<Object?> vysledky; // OuraSyncResult | null | Exception
  int volani = 0;

  @override
  Future<OuraSyncResult?> syncIfStale() async {
    final v = vysledky[volani < vysledky.length ? volani : vysledky.length - 1];
    volani++;
    if (v is Exception) throw v;
    return v as OuraSyncResult?;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  group('U12 R5 B — OuraApiClient.syncIfStale (18. 10. 2026)', () {
    test('test_vola_post_sync_if_stale_a_cte_status_2026_10_18', () async {
      final s = _Server(200, <String, dynamic>{
        'status': 'completed',
        'sleep': 1,
        'readiness': 1,
      });
      final r = await _klient(s).syncIfStale();
      expect(s.cesty, <String>['POST /api/v1/oura/sync-if-stale']);
      expect(r, isNotNull);
      expect(r!.status, 'completed');
      expect(r.stahlNovaData, isTrue);
    });

    test('test_fresh_a_not_connected_nejsou_nova_data_2026_10_18', () async {
      for (final telo in <Map<String, dynamic>>[
        <String, dynamic>{'status': 'fresh', 'last_sync_at': '2026-10-18T07:00:00Z'},
        <String, dynamic>{'status': 'not_connected'},
        <String, dynamic>{'status': 'error', 'reason': 'token_invalid'},
        <String, dynamic>{'status': 'skipped'},
      ]) {
        final r = await _klient(_Server(200, telo)).syncIfStale();
        expect(r!.stahlNovaData, isFalse, reason: '$telo');
      }
      final partial = await _klient(
        _Server(200, <String, dynamic>{'status': 'partial'}),
      ).syncIfStale();
      expect(partial!.stahlNovaData, isTrue);
    });

    test('test_starsi_backend_404_je_ticho_2026_10_18', () async {
      final r = await _klient(
        _Server(404, <String, dynamic>{'detail': 'Not Found'}),
      ).syncIfStale();
      expect(r, isNull);
    });

    test('test_jina_chyba_se_vyhodi_volajicimu_2026_10_18', () async {
      await expectLater(
        _klient(_Server(500)).syncIfStale(),
        throwsA(isA<DioException>()),
      );
    });
  });

  group('U12 R5 B — OuraForegroundSync (18. 10. 2026)', () {
    test('test_brzda_10_minut_i_v_telefonu_2026_10_18', () async {
      var ted = DateTime(2026, 10, 18, 9);
      final api = _FakeOura(<Object?>[
        const OuraSyncResult(status: 'fresh'),
      ]);
      final sync = OuraForegroundSync(
        api: api,
        hodiny: () => ted,
        generaceUctu: () => 1,
      );
      await sync.naPopredi();
      ted = ted.add(const Duration(minutes: 9));
      await sync.naPopredi();
      expect(api.volani, 1, reason: 'do 10 min jen jednou');
      ted = ted.add(const Duration(minutes: 1));
      await sync.naPopredi();
      expect(api.volani, 2);
    });

    test('test_po_completed_zahodi_cache_a_obnovi_odznak_2026_10_18', () async {
      var stahovani = 0;
      Future<int> nacti() =>
          AsyncTtlCache.run('oura:latest', const Duration(seconds: 90), () async {
        stahovani++;
        return stahovani;
      });
      expect(await nacti(), 1);
      expect(await nacti(), 1, reason: 'z cache (TTL 90 s)');

      final api = _FakeOura(<Object?>[
        const OuraSyncResult(status: 'completed', readiness: 1),
      ]);
      final sync = OuraForegroundSync(api: api, generaceUctu: () => 1);
      var obnov = 0;
      sync.obnovaOdznaku.addListener(() => obnov++);
      await sync.naPopredi();

      expect(obnov, 1, reason: 'odznaky se mají přenačíst');
      expect(await nacti(), 2, reason: 'cache oura:* zahozená ⇒ nové stažení');
    });

    test('test_fresh_404_a_chyba_odznak_neobnovuji_a_nevyhazuji_2026_10_18',
        () async {
      for (final v in <Object?>[
        const OuraSyncResult(status: 'fresh'),
        const OuraSyncResult(status: 'not_connected'),
        null, // starší backend (404)
        Exception('server neodpověděl'),
      ]) {
        final sync = OuraForegroundSync(
          api: _FakeOura(<Object?>[v]),
          generaceUctu: () => 1,
        );
        var obnov = 0;
        sync.obnovaOdznaku.addListener(() => obnov++);
        await sync.naPopredi(); // ⛔ nesmí vyhodit
        expect(obnov, 0, reason: '$v');
      }
    });

    test('test_prepnuti_uctu_brzdu_rusi_2026_10_18', () async {
      var gen = 1;
      final api = _FakeOura(<Object?>[const OuraSyncResult(status: 'fresh')]);
      final sync = OuraForegroundSync(
        api: api,
        hodiny: () => DateTime(2026, 10, 18, 9),
        generaceUctu: () => gen,
      );
      await sync.naPopredi();
      gen = 2;
      await sync.naPopredi();
      expect(api.volani, 2);
    });
  });

  group('U12 R5 B — napojení jen v popředí (18. 10. 2026)', () {
    test('test_prehled_vola_sync_pri_startu_i_navratu_2026_10_18', () {
      final src = File('lib/presentation/pages/dashboard/dashboard_page.dart')
          .readAsStringSync();
      expect(
        'unawaited(OuraForegroundSync.instance.naPopredi());'
            .allMatches(src)
            .length,
        2,
        reason: 'initState (studený start) + resumed',
      );
      final resumed = src.indexOf('state == AppLifecycleState.resumed');
      final volaniPoResumed = src.indexOf(
        'OuraForegroundSync.instance.naPopredi()',
        resumed,
      );
      expect(resumed, greaterThan(0));
      expect(volaniPoResumed, greaterThan(resumed));
      // Odznak Oury (a další Oura karty) poslouchá obnovu.
      expect(
        'OuraForegroundSync.instance.obnovaOdznaku.addListener(_load);'
            .allMatches(src)
            .length,
        3,
      );
    });

    test('test_pozadi_ouru_nesynchronizuje_2026_10_18', () {
      // ⛔ Výpadek Oury nesmí zdržet CGM sync ani alarmy na pozadí.
      final src = File('lib/core/services/background_cgm_service.dart')
          .readAsStringSync();
      expect(src, isNot(contains('OuraForegroundSync')));
      expect(src, isNot(contains('syncIfStale')));
      expect(src, isNot(contains('sync-if-stale')));
    });
  });
}
