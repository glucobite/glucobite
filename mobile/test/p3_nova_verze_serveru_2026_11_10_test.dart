/// ════════════════════════════════════════════════════════════════════════
/// 📣 P3 RUN9b (10. 11. 2026) — proužek „vyšla nová verze serveru GlucoBite X"
///
/// 🗣️ Majitel 10. 11. 2026: *„slo by nejakou notifikaci v aplikaci? protoze
/// kdo se bdue koukat denne do dohledu? … jako nejaky prouzek v apce ktery uz
/// i ted tusim tam nejak mame"*.
///
/// CO SE HLÍDÁ
///   A. `AppVersionGate.applyServerUpdate`: jen `newer_available: true` +
///      tag ⇒ nabídka; cokoli jiného ⇒ ticho; odkaz jen `https://github.com/…`.
///   B. `checkServerRelease` se ptá JEN vlastního serveru
///      (`/api/v1/app/server-update`), chyba ⇒ ticho; ⛔ appka na GitHub
///      nechodí (ani v kódu brány).
///   C. Proužek: znovu použitý `NewerVersionNotice`, pod obsahem (obsah =
///      alarmy jsou vidět a klikatelné), zavřít ⇒ pro tu verzi natrvalo;
///      další verze ⇒ znovu.
///
///     cd mobile && flutter test test/p3_nova_verze_serveru_2026_11_10_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/newer_version_notice.dart';

void main() {
  final gate = AppVersionGate.instance;

  setUp(() {
    gate.serverRelease.value = null;
    gate.updateOffer.value = null;
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  tearDown(() {
    gate.serverRelease.value = null;
    gate.updateOffer.value = null;
  });

  // ── A ──────────────────────────────────────────────────────────────────
  group('applyServerUpdate', () {
    test('novější vydání ⇒ nabídka s odkazem na poznámky', () {
      gate.applyServerUpdate(<String, dynamic>{
        'enabled': true,
        'status': 'ok',
        'latest_release': 'v2027.01.1',
        'release_url':
            'https://github.com/glucobite/glucobite/releases/tag/v2027.01.1',
        'newer_available': true,
      });
      expect(
        gate.serverRelease.value,
        const ServerReleaseOffer(
          release: 'v2027.01.1',
          notesUrl:
              'https://github.com/glucobite/glucobite/releases/tag/v2027.01.1',
        ),
      );
      expect(gate.updateRequired.value, isNull); // ⛔⛔ nikdy neblokuje
    });

    test('cizí odkaz se nepřevezme', () {
      gate.applyServerUpdate(<String, dynamic>{
        'latest_release': 'v1.56.0',
        'release_url': 'https://zle.example/x',
        'newer_available': true,
      });
      expect(gate.serverRelease.value?.notesUrl, isNull);
      expect(gate.serverRelease.value?.release, 'v1.56.0');
    });

    for (final data in <Map<String, dynamic>>[
      {'newer_available': false, 'latest_release': 'v1.56.0'},
      {'newer_available': null, 'latest_release': 'v1.56.0'},
      {'newer_available': true, 'latest_release': ''},
      {'newer_available': true, 'latest_release': 42},
      {'newer_available': true},
      {'enabled': false, 'status': 'disabled'},
      {'status': 'unavailable'},
    ]) {
      test('ticho pro $data', () {
        gate.serverRelease.value =
            const ServerReleaseOffer(release: 'x', notesUrl: null);
        gate.applyServerUpdate(data);
        expect(gate.serverRelease.value, isNull);
      });
    }
  });

  // ── B ──────────────────────────────────────────────────────────────────
  group('checkServerRelease', () {
    test('ptá se jen vlastního serveru na /api/v1/app/server-update', () async {
      final cesty = <String>[];
      final dio = Dio(BaseOptions(baseUrl: 'https://muj-server.example'));
      dio.interceptors.add(
        InterceptorsWrapper(
          onRequest: (o, h) {
            cesty.add(o.uri.toString());
            h.resolve(
              Response<Map<String, dynamic>>(
                requestOptions: o,
                statusCode: 200,
                data: <String, dynamic>{
                  'latest_release': 'v1.56.0',
                  'newer_available': true,
                },
              ),
            );
          },
        ),
      );
      await gate.checkServerRelease(dio);
      expect(cesty, ['https://muj-server.example/api/v1/app/server-update']);
      expect(gate.serverRelease.value?.release, 'v1.56.0');
    });

    test('chyba serveru (starší server 404 / offline) ⇒ ticho', () async {
      final dio = Dio(BaseOptions(baseUrl: 'https://muj-server.example'));
      dio.interceptors.add(
        InterceptorsWrapper(
          onRequest: (o, h) => h.reject(
            DioException(requestOptions: o, type: DioExceptionType.unknown),
          ),
        ),
      );
      await gate.checkServerRelease(dio);
      expect(gate.serverRelease.value, isNull);
    });

    test('⛔ appka sama na GitHub nechodí (zdroj brány)', () {
      final zdroj =
          File('lib/core/services/app_version_gate.dart').readAsStringSync();
      expect(zdroj.contains('api.github.com'), isFalse);
    });
  });

  // ── C ──────────────────────────────────────────────────────────────────
  group('proužek', () {
    final obsah = find.text('OBSAH APPKY');
    final prouzek = find.byKey(const Key('server_release_notice'));

    Widget wrap({Future<void> Function(Uri)? openUrl}) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: NewerVersionNotice(
            openUrl: openUrl,
            child: Scaffold(
              body: Center(
                child: TextButton(
                  key: const Key('alarm_tlacitko'),
                  onPressed: () {},
                  child: const Text('OBSAH APPKY'),
                ),
              ),
            ),
          ),
        );

    testWidgets(
        'nová verze ⇒ proužek pod obsahem, obsah dál vidět a klikatelný',
        (tester) async {
      gate.serverRelease.value = const ServerReleaseOffer(
        release: 'v1.56.0',
        notesUrl: 'https://github.com/glucobite/glucobite/releases/tag/v1.56.0',
      );
      final otevreno = <Uri>[];
      await tester.pumpWidget(wrap(openUrl: (u) async => otevreno.add(u)));
      await tester.pumpAndSettle();

      expect(prouzek, findsOneWidget);
      expect(find.textContaining('v1.56.0'), findsOneWidget);
      expect(find.textContaining('správce serveru'), findsOneWidget);
      expect(obsah, findsOneWidget);
      // proužek je POD obsahem (⛔ přes něj)
      expect(
        tester.getTopLeft(prouzek).dy,
        greaterThan(tester.getBottomLeft(obsah).dy),
      );
      await tester.tap(find.byKey(const Key('alarm_tlacitko')));
      // ⛔ dialog ani MaterialBanner
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.byType(MaterialBanner), findsNothing);

      await tester.tap(find.byKey(const Key('server_release_notice_notes')));
      await tester.pumpAndSettle();
      expect(otevreno.single.host, 'github.com');
    });

    testWidgets('zavřít ⇒ pro tu verzi natrvalo; další verze znovu',
        (tester) async {
      gate.serverRelease.value =
          const ServerReleaseOffer(release: 'v1.56.0', notesUrl: null);
      await tester.pumpWidget(wrap());
      await tester.pumpAndSettle();
      final poznamky = find.byKey(const Key('server_release_notice_notes'));
      expect(poznamky, findsNothing);
      await tester.tap(find.byKey(const Key('server_release_notice_dismiss')));
      await tester.pumpAndSettle();
      expect(prouzek, findsNothing);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(kServerReleaseDismissedKey), 'v1.56.0');

      // znovu spuštěno se stejnou verzí ⇒ ticho
      await tester.pumpWidget(const SizedBox.shrink());
      gate.serverRelease.value = null;
      gate.serverRelease.value =
          const ServerReleaseOffer(release: 'v1.56.0', notesUrl: null);
      await tester.pumpWidget(wrap());
      await tester.pumpAndSettle();
      expect(prouzek, findsNothing);

      // další vydání ⇒ znovu
      gate.serverRelease.value =
          const ServerReleaseOffer(release: 'v1.57.0', notesUrl: null);
      await tester.pumpAndSettle();
      expect(prouzek, findsOneWidget);
    });
  });
}
