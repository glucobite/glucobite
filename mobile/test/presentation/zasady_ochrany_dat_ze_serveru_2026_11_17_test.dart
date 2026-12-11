// ════════════════════════════════════════════════════════════════════════
// ⭐ 17. 11. 2026: Nastavení → „Zásady ochrany osobních údajů" ze SERVERU
// (`GET /api/v1/app/privacy?lang=cs|en|sk`, bez přihlášení), stejně jako
// kontakt U14 / E6. Dřív appka ukazovala natvrdo `privacyPolicyText`
// s nepravdivými větami („vývoj vlastního modelu", „šifrování se teprve
// připravuje") — ten text je teď jen krátká obecná záloha při chybě.
//
// DK11: chyba / starší server (404) se ukáže VIDITELNĚ (důvod), ⛔ netváří
// se jako načtené zásady.
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/zasady_ochrany_dat_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/zasady_ochrany_dat_obsah.dart';

const _platne = '''
{"version": "1.0.0", "lang": "cs", "updated": "2026-11-17",
 "title": "Zásady provozovatele",
 "sections": [{"heading": "Kdo data zpracovává", "body": "Provozovatel serveru."},
              {"heading": "Vaše práva", "body": "Export a smazání."}],
 "controller_name": "Provoz s.r.o.", "controller_email": "provoz@example.invalid"}
''';

class _Adapter implements HttpClientAdapter {
  _Adapter(this.status, this.telo);
  final int status;
  final String telo;
  RequestOptions? posledni;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    posledni = options;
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

(ZasadyOchranyDatApiClient, _Adapter) _klient(int status, String telo) {
  final a = _Adapter(status, telo);
  final dio = Dio(BaseOptions(baseUrl: 'https://server.invalid'))
    ..httpClientAdapter = a;
  return (ZasadyOchranyDatApiClient(dio: dio), a);
}

Widget _wrap(Widget w, {String jazyk = 'cs'}) => MaterialApp(
      locale: Locale(jazyk),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: w)),
    );

Map<String, dynamic> _arb(String jazyk) =>
    jsonDecode(File('lib/l10n/app_$jazyk.arb').readAsStringSync())
        as Map<String, dynamic>;

void main() {
  group('parsování odpovědi', () {
    test('platná odpověď ⇒ všechna pole', () {
      final z = zasadyZOdpovedi(jsonDecode(_platne))!;
      expect(z.verze, '1.0.0');
      expect(z.jazyk, 'cs');
      expect(z.aktualizovano, '2026-11-17');
      expect(z.nazev, 'Zásady provozovatele');
      expect(z.sekce, hasLength(2));
      expect(z.sekce.first.nadpis, 'Kdo data zpracovává');
      expect(z.sekce.first.text, 'Provozovatel serveru.');
      expect(z.spravceJmeno, 'Provoz s.r.o.');
      expect(z.spravceEmail, 'provoz@example.invalid');
    });

    test('správce null ⇒ null (nic se nevymýšlí)', () {
      final m = jsonDecode(_platne) as Map<String, dynamic>
        ..['controller_name'] = null
        ..['controller_email'] = null;
      final z = zasadyZOdpovedi(m)!;
      expect(z.spravceJmeno, isNull);
      expect(z.spravceEmail, isNull);
    });

    test('chybí povinné pole / žádná sekce ⇒ null (= chyba, ⛔ prázdné zásady)',
        () {
      for (final klic in ['title', 'version', 'updated', 'sections']) {
        final m = jsonDecode(_platne) as Map<String, dynamic>..remove(klic);
        expect(zasadyZOdpovedi(m), isNull, reason: klic);
      }
      final prazdne = jsonDecode(_platne) as Map<String, dynamic>
        ..['sections'] = <dynamic>[];
      expect(zasadyZOdpovedi(prazdne), isNull);
      expect(zasadyZOdpovedi('nesmysl'), isNull);
      expect(zasadyZOdpovedi(null), isNull);
    });

    test('jazyk dotazu jen cs / en / sk, jinak cs', () {
      expect(jazykZasad('en'), 'en');
      expect(jazykZasad('sk'), 'sk');
      expect(jazykZasad('cs'), 'cs');
      expect(jazykZasad('de'), 'cs');
    });
  });

  group('klient GET /api/v1/app/privacy', () {
    test('200 ⇒ načteno, posílá ?lang=', () async {
      final (k, a) = _klient(200, _platne);
      final v = await k.nacti('sk');
      expect(v.stav, ZasadyStav.nacteno);
      expect(v.zasady!.nazev, 'Zásady provozovatele');
      expect(a.posledni!.path, '/api/v1/app/privacy');
      expect(a.posledni!.queryParameters['lang'], 'sk');
    });

    test('404 (starší server) ⇒ serverNeposkytuje', () async {
      final (k, _) = _klient(404, '{"detail":"Not Found"}');
      expect((await k.nacti('cs')).stav, ZasadyStav.serverNeposkytuje);
    });

    test('500 / bez spojení / rozbitá odpověď ⇒ nedostupné', () async {
      expect((await _klient(500, '{}').$1.nacti('cs')).stav,
          ZasadyStav.nedostupne,);
      expect((await _klient(0, '').$1.nacti('cs')).stav,
          ZasadyStav.nedostupne,);
      expect((await _klient(200, '{"title": "x"}').$1.nacti('cs')).stav,
          ZasadyStav.nedostupne,);
    });
  });

  group('obsah dialogu', () {
    testWidgets('načítání ⇒ indikátor', (tester) async {
      await tester.pumpWidget(_wrap(ZasadyOchranyDatObsah(
        nacti: (_) => Future<ZasadyVysledek>.delayed(
          const Duration(seconds: 1),
          () => const ZasadyVysledek(ZasadyStav.nedostupne),
        ),
      ),),);
      expect(find.byKey(const Key('zasady_nacitani')), findsOneWidget);
      expect(find.text('Načítám zásady ze serveru…'), findsOneWidget);
      await tester.pump(const Duration(seconds: 2));
    });

    testWidgets('načteno ⇒ název, sekce, správce, verze a datum',
        (tester) async {
      String? jazyk;
      await tester.pumpWidget(_wrap(ZasadyOchranyDatObsah(
        nacti: (j) async {
          jazyk = j;
          return ZasadyVysledek(
            ZasadyStav.nacteno,
            zasady: zasadyZOdpovedi(jsonDecode(_platne)),
          );
        },
      ),),);
      await tester.pump();
      expect(jazyk, 'cs');
      expect(find.text('Zásady provozovatele'), findsOneWidget);
      expect(find.text('Kdo data zpracovává'), findsOneWidget);
      expect(find.text('Export a smazání.'), findsOneWidget);
      expect(find.text('Správce osobních údajů'), findsOneWidget);
      expect(find.text('Provoz s.r.o.'), findsOneWidget);
      expect(find.text('provoz@example.invalid'), findsOneWidget);
      expect(find.textContaining('Verze 1.0.0'), findsOneWidget);
      expect(find.textContaining('2026'), findsOneWidget);
      expect(find.byKey(const Key('zasady_chyba')), findsNothing);
    });

    testWidgets('bez správce ⇒ sekce správce se neukáže', (tester) async {
      final m = jsonDecode(_platne) as Map<String, dynamic>
        ..['controller_name'] = null
        ..['controller_email'] = null;
      await tester.pumpWidget(_wrap(ZasadyOchranyDatObsah(
        nacti: (_) async => ZasadyVysledek(
          ZasadyStav.nacteno,
          zasady: zasadyZOdpovedi(m),
        ),
      ),),);
      await tester.pump();
      expect(find.text('Správce osobních údajů'), findsNothing);
    });

    testWidgets('404 ⇒ viditelný důvod „starší server" + záloha + znovu',
        (tester) async {
      await tester.pumpWidget(_wrap(ZasadyOchranyDatObsah(
        nacti: (_) async =>
            const ZasadyVysledek(ZasadyStav.serverNeposkytuje),
      ),),);
      await tester.pump();
      expect(
        find.text('Tento server zásady ochrany dat zatím neposkytuje '
            '(starší verze serveru).'),
        findsOneWidget,
      );
      expect(find.textContaining('provozovatel serveru'), findsOneWidget);
      expect(find.byKey(const Key('zasady_znovu')), findsOneWidget);
    });

    testWidgets('bez spojení ⇒ jiný důvod; „Zkusit znovu" načte znovu',
        (tester) async {
      var pokus = 0;
      await tester.pumpWidget(_wrap(ZasadyOchranyDatObsah(
        nacti: (_) async {
          pokus++;
          return pokus == 1
              ? const ZasadyVysledek(ZasadyStav.nedostupne)
              : ZasadyVysledek(
                  ZasadyStav.nacteno,
                  zasady: zasadyZOdpovedi(jsonDecode(_platne)),
                );
        },
      ),),);
      await tester.pump();
      expect(find.textContaining('nepodařilo načíst ze serveru'),
          findsOneWidget,);
      await tester.tap(find.byKey(const Key('zasady_znovu')));
      await tester.pump();
      await tester.pump();
      expect(pokus, 2);
      expect(find.text('Zásady provozovatele'), findsOneWidget);
    });

    testWidgets('anglicky ⇒ dotaz lang=en a anglický důvod chyby',
        (tester) async {
      String? jazyk;
      await tester.pumpWidget(_wrap(
        ZasadyOchranyDatObsah(
          nacti: (j) async {
            jazyk = j;
            return const ZasadyVysledek(ZasadyStav.nedostupne);
          },
        ),
        jazyk: 'en',
      ),);
      await tester.pump();
      expect(jazyk, 'en');
      expect(find.textContaining('could not be loaded from the server'),
          findsOneWidget,);
    });
  });

  group('záloha privacyPolicyText (cs / en / sk)', () {
    const cesty = {
      'cs': 'Menu → Nastavení → Moje data a účet',
      'en': 'Menu → Settings → My data and account',
      'sk': 'Menu → Nastavenia → Moje údaje a účet',
    };
    for (final j in cesty.keys) {
      test('$j: krátký pravdivý text, cesta do Menu, bez starých tvrzení', () {
        final t = _arb(j)['privacyPolicyText'] as String;
        expect(t, contains(cesty[j]));
        expect(t.length, lessThan(500));
        for (final zakazane in [
          'vlastního modelu',
          'teprve připravuje',
          'SQLCipher',
          'own model',
          'vlastného modelu',
        ]) {
          expect(t.contains(zakazane), isFalse, reason: zakazane);
        }
      });
    }

    test('cesta z textu opravdu existuje (Nastavení + Moje data a účet)', () {
      for (final j in cesty.keys) {
        final a = _arb(j);
        expect(cesty[j], contains(a['settingsTitle'] as String));
        expect(cesty[j], contains(a['myDataTitle'] as String));
      }
    });
  });
}
