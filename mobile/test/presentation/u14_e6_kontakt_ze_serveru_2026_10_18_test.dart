// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E6 A (B17, rozhodnutí majitele 18. 10. 2026): Kontakt v Nastavení
// ze serveru (`GET /api/v1/app/kontakt` → {"email": str|null}), ⛔ natvrdo.
//
// Dnes (před U14) by padlo: v `settings_page.dart` je osobní e-mail natvrdo
// a klient ani řádek `KontaktTile` neexistují. Po U14 projde.
// ⛔ Test záměrně nepoužívá skutečnou adresu — jen vymyšlenou.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/kontakt_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/kontakt_tile.dart';

const String _vymyslena = 'provoz@example.invalid';

/// Dio na oko: vrátí připravenou odpověď / chybu.
class _Adapter implements HttpClientAdapter {
  _Adapter(this.status, this.telo);
  final int status;
  final String telo;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (status == 0) {
      throw DioException.connectionError(
        requestOptions: options,
        reason: 'offline',
      );
    }
    return ResponseBody.fromString(
      telo,
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

KontaktApiClient _klient(int status, String telo) {
  final dio = Dio(BaseOptions(baseUrl: 'https://server.invalid'))
    ..httpClientAdapter = _Adapter(status, telo);
  return KontaktApiClient(dio: dio);
}

Widget _wrap(Widget w) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: w),
    );

void main() {
  group('klient GET /api/v1/app/kontakt', () {
    test('e-mail ⇒ nastaven', () async {
      final v = await _klient(200, '{"email": "$_vymyslena"}').nacti();
      expect(v.stav, KontaktStav.nastaven);
      expect(v.email, _vymyslena);
    });

    test('null / prázdný / nesmysl ⇒ nenastaven', () async {
      for (final telo in [
        '{"email": null}',
        '{"email": ""}',
        '{"email": "neni-to-adresa"}',
        '{}',
      ]) {
        expect((await _klient(200, telo).nacti()).stav, KontaktStav.nenastaven,
            reason: telo,);
      }
    });

    test('404 (starší backend) ⇒ nenastaven', () async {
      expect((await _klient(404, '{"detail":"Not Found"}').nacti()).stav,
          KontaktStav.nenastaven,);
    });

    test('bez spojení ⇒ nedostupný (⛔ netvrdit „není nastaven")', () async {
      expect((await _klient(0, '').nacti()).stav, KontaktStav.nedostupny);
    });
  });

  group('řádek v Nastavení', () {
    testWidgets('nastaven ⇒ ukáže adresu ze serveru', (tester) async {
      await tester.pumpWidget(_wrap(KontaktTile(
        nacti: () async =>
            const KontaktVysledek(KontaktStav.nastaven, email: _vymyslena),
      ),),);
      await tester.pump();
      expect(find.text(_vymyslena), findsOneWidget);
    });

    testWidgets('nenastaven ⇒ „Kontakt není nastaven", nelze klepnout',
        (tester) async {
      await tester.pumpWidget(_wrap(KontaktTile(
        nacti: () async => const KontaktVysledek(KontaktStav.nenastaven),
      ),),);
      await tester.pump();
      expect(find.text('Kontakt není nastaven'), findsOneWidget);
      final tile = tester.widget<ListTile>(find.byType(ListTile));
      expect(tile.onTap, isNull);
    });

    testWidgets('bez spojení ⇒ „Kontakt teď nejde načíst…"', (tester) async {
      await tester.pumpWidget(_wrap(KontaktTile(
        nacti: () async => const KontaktVysledek(KontaktStav.nedostupny),
      ),),);
      await tester.pump();
      expect(find.textContaining('Kontakt teď nejde načíst'), findsOneWidget);
    });
  });

  test('⛔ v kódu mobilu už není natvrdo žádný mailto: s adresou', () {
    final soubory = Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'));
    final vzor = RegExp(r'mailto:[A-Za-z0-9._%+-]+@');
    for (final f in soubory) {
      expect(vzor.hasMatch(f.readAsStringSync()), isFalse, reason: f.path);
    }
    final nastaveni =
        File('lib/presentation/pages/settings/settings_page.dart')
            .readAsStringSync();
    expect(nastaveni, contains('const KontaktTile()'));
  });
}
