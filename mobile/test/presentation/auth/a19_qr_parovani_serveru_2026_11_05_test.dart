// ════════════════════════════════════════════════════════════════════════
// 📷 RUN8 A19 / VV-B12 (5. 11. 2026, majitel B13 a) — QR párování serveru.
//
// Na přihlašovací obrazovce u pole „Server“ jde naskenovat QR kód s ADRESOU
// serveru (skener ZXing už v appce je). Appka adresu:
//   * zkontroluje (jen https, ⛔ cesta, ⛔ dotaz / token, ⛔ jméno a heslo
//     v adrese — v QR nesmí být žádné tajemství),
//   * ukáže ji a čeká na POTVRZENÍ („Použít tuto adresu“),
//   * teprve pak ji vyplní do pole — uloží se až běžným „Uložit“ (ověření
//     serveru i pojistka neodeslaných záznamů beze změny).
//
// „Dnes spadne“: `adresaServeruZQr`, `StavQrServeru` ani tlačítko
// `server-pole-qr` neexistují.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/server_pole.dart';
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart';

void main() {
  group('čistá funkce', () {
    test('a19_platna_adresa_2026_11_05', () {
      final v = adresaServeruZQr('https://Glucobite.Example.org/');
      expect(v.stav, StavQrServeru.ok);
      expect(v.origin, 'https://glucobite.example.org');
      expect(adresaServeruZQr('  https://g.example.org:8443  ').origin,
          'https://g.example.org:8443',);
    });

    test('a19_tajemstvi_v_qr_se_odmitne_2026_11_05', () {
      for (final t in <String>[
        'https://g.example.org/?token=abc',
        'https://jmeno:heslo@g.example.org',
        'https://g.example.org/api/v1/login',
        'https://g.example.org#klic',
      ]) {
        expect(adresaServeruZQr(t).stav, StavQrServeru.tajemstviNeboCesta,
            reason: t,);
        expect(adresaServeruZQr(t).origin, isNull, reason: t);
      }
    });

    test('a19_neni_adresa_nebo_nepovolena_2026_11_05', () {
      expect(adresaServeruZQr(null).stav, StavQrServeru.neniAdresa);
      expect(adresaServeruZQr('').stav, StavQrServeru.neniAdresa);
      expect(adresaServeruZQr('8594001234567').stav, StavQrServeru.neniAdresa);
      expect(adresaServeruZQr('ftp://g.example.org').stav,
          StavQrServeru.neniAdresa,);
      expect(adresaServeruZQr('https://a.org\nhttps://b.org').stav,
          StavQrServeru.neniAdresa,);
      expect(adresaServeruZQr('https://${'a' * 300}.org').stav,
          StavQrServeru.neniAdresa,);
      expect(
        adresaServeruZQr('http://g.example.org', ladici: false).stav,
        StavQrServeru.nepovolena,
      );
    });
  });

  group('pole Server', () {
    setUp(() => ServerConfig.nastavProTest(null));
    tearDown(() => ServerConfig.nastavProTest(null));

    Future<void> otevri(WidgetTester tester, String? qr) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: ServerPole(skenujQr: (_) async => qr),
          ),
        ),
      );
      await tester.pump();
    }

    String vstup(WidgetTester tester) => tester
        .widget<TextField>(find.byKey(const ValueKey('server-pole-vstup')))
        .controller!
        .text;

    testWidgets('a19_qr_vyplni_adresu_az_po_potvrzeni_2026_11_05',
        (tester) async {
      await otevri(tester, 'https://g.example.org/');
      await tester.tap(find.byKey(const ValueKey('server-pole-qr')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('server-qr-potvrzeni')), findsOneWidget);
      expect(find.textContaining('https://g.example.org'), findsWidgets);
      expect(vstup(tester), isEmpty, reason: 'před potvrzením nic');
      await tester.tap(find.byKey(const ValueKey('server-qr-pouzit')));
      await tester.pumpAndSettle();
      expect(vstup(tester), 'https://g.example.org');
      expect(ServerConfig.origin, isNull, reason: 'uloží až „Uložit“');
    });

    testWidgets('a19_qr_zrusit_nic_nevyplni_2026_11_05', (tester) async {
      await otevri(tester, 'https://g.example.org');
      await tester.tap(find.byKey(const ValueKey('server-pole-qr')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('server-qr-zrusit')));
      await tester.pumpAndSettle();
      expect(vstup(tester), isEmpty);
    });

    testWidgets('a19_qr_s_tokenem_rekne_proc_a_nevyplni_2026_11_05',
        (tester) async {
      await otevri(tester, 'https://g.example.org/?token=abc');
      await tester.tap(find.byKey(const ValueKey('server-pole-qr')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('server-qr-potvrzeni')), findsNothing);
      expect(find.byKey(const ValueKey('server-pole-chyba')), findsOneWidget);
      expect(vstup(tester), isEmpty);
    });

    testWidgets('a19_zruseny_sken_nic_neudela_2026_11_05', (tester) async {
      await otevri(tester, null);
      await tester.tap(find.byKey(const ValueKey('server-pole-qr')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('server-pole-chyba')), findsNothing);
      expect(vstup(tester), isEmpty);
    });
  });
}
