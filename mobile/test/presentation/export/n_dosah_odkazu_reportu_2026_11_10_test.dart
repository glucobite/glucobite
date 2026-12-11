// 🩺 RUN9b N (10. 11. 2026): odkaz na report pro lékaře × adresa serveru.
//
// Majitel 10. 11.: „kdyz to budeme mit treba pres tailscale -> bude mozne
// sdilet s doktorem ktery ligicky neni v nasi tailscale okdaz na report? …
// meli bychom liid na to v apce upozornovat … a ze teda lidi maji pro doktora
// pripravit PDF vysutp ktery mu poslou“.
//
// ⭐ Před opravou: `dosah_odkazu_reportu.dart` ani upozornění neexistovaly
// (test se nepřeloží). Po opravě: soukromá adresa ⇒ upozornění + kroky PDF
// přes tisk prohlížeče; veřejná ⇒ nic.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/utils/dosah_odkazu_reportu.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/export/upozorneni_dosahu_reportu.dart';

Widget _app(Widget child, {Locale locale = const Locale('cs')}) => MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

void main() {
  group('odhadDosahuOdkazuReportu — čistá funkce', () {
    const t = '/report/AbC123';
    final pripady = <String, DosahOdkazuReportu>{
      'https://glucobite.example.org$t': DosahOdkazuReportu.verejny,
      'https://glucobite.example.org:8443$t': DosahOdkazuReportu.verejny,
      'https://203.0.113.9$t': DosahOdkazuReportu.verejny,
      'https://100.64.0.1$t': DosahOdkazuReportu.tailnetIp,
      'https://100.101.102.103$t': DosahOdkazuReportu.tailnetIp,
      'https://100.127.255.254$t': DosahOdkazuReportu.tailnetIp,
      'https://100.128.0.1$t': DosahOdkazuReportu.verejny,
      'https://[fd7a:115c:a1e0::1]$t': DosahOdkazuReportu.tailnetIp,
      'https://glucobite.tail1234.ts.net$t': DosahOdkazuReportu.tsNet,
      'https://GLUCOBITE.TAIL1234.TS.NET.$t': DosahOdkazuReportu.tsNet,
      'https://192.168.1.20$t': DosahOdkazuReportu.domaciSit,
      'https://10.0.0.5$t': DosahOdkazuReportu.domaciSit,
      'https://172.16.0.1$t': DosahOdkazuReportu.domaciSit,
      'https://172.31.255.1$t': DosahOdkazuReportu.domaciSit,
      'https://172.32.0.1$t': DosahOdkazuReportu.verejny,
      'https://127.0.0.1:8443$t': DosahOdkazuReportu.domaciSit,
      'https://localhost$t': DosahOdkazuReportu.domaciSit,
      'https://nas.local$t': DosahOdkazuReportu.domaciSit,
      'https://glucobite.home.arpa$t': DosahOdkazuReportu.domaciSit,
      'https://nas$t': DosahOdkazuReportu.domaciSit,
      'https://[::1]$t': DosahOdkazuReportu.domaciSit,
      'https://[fd12:3456::1]$t': DosahOdkazuReportu.domaciSit,
      'https://[2001:db8::1]$t': DosahOdkazuReportu.verejny,
      t: DosahOdkazuReportu.bezAdresy,
      '': DosahOdkazuReportu.bezAdresy,
      '   ': DosahOdkazuReportu.bezAdresy,
    };
    pripady.forEach((url, ocekavany) {
      test('„$url“ ⇒ $ocekavany', () {
        expect(odhadDosahuOdkazuReportu(url), ocekavany);
      });
    });
    test('null ⇒ bezAdresy', () {
      expect(odhadDosahuOdkazuReportu(null), DosahOdkazuReportu.bezAdresy);
    });
  });

  group('UpozorneniDosahuReportu', () {
    testWidgets('veřejná adresa ⇒ žádné upozornění', (tester) async {
      await tester.pumpWidget(_app(const UpozorneniDosahuReportu(
          reportUrl: 'https://glucobite.example.org/report/x',),),);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('export_report_dosah_upozorneni')),
          findsNothing,);
    });

    testWidgets('Tailscale IP ⇒ upozornění + kroky PDF přes prohlížeč',
        (tester) async {
      await tester.pumpWidget(_app(const UpozorneniDosahuReportu(
          reportUrl: 'https://100.70.1.2/report/x',),),);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('export_report_dosah_upozorneni')),
          findsOneWidget,);
      expect(find.textContaining('nejspíš nedostane'), findsOneWidget);
      expect(find.textContaining('síti Tailscale'), findsOneWidget);
      expect(find.textContaining('Uložit jako PDF'), findsOneWidget);
    });

    testWidgets('*.ts.net ⇒ zmíní Funnel (pravdivě: veřejné jen s Funnel)',
        (tester) async {
      await tester.pumpWidget(_app(const UpozorneniDosahuReportu(
          reportUrl: 'https://gb.tail1234.ts.net/report/x',),),);
      await tester.pumpAndSettle();
      expect(find.textContaining('Funnel'), findsOneWidget);
    });

    testWidgets('domácí síť a chybějící adresa mají vlastní důvod',
        (tester) async {
      await tester.pumpWidget(_app(const UpozorneniDosahuReportu(
          reportUrl: 'https://192.168.0.10/report/x',),),);
      await tester.pumpAndSettle();
      expect(find.textContaining('domácí nebo místní síti'), findsOneWidget);
      await tester.pumpWidget(_app(const UpozorneniDosahuReportu(
          reportUrl: '/report/x',),),);
      await tester.pumpAndSettle();
      expect(find.textContaining('veřejnou adresu'), findsOneWidget);
    });

    for (final jazyk in ['en', 'sk']) {
      testWidgets('$jazyk: přeloženo (ne česky)', (tester) async {
        await tester.pumpWidget(_app(
            const UpozorneniDosahuReportu(
                reportUrl: 'https://100.70.1.2/report/x',),
            locale: Locale(jazyk),),);
        await tester.pumpAndSettle();
        expect(find.textContaining('nejspíš nedostane'), findsNothing);
        expect(find.textContaining('PDF'), findsWidgets);
      });
    }
  });

  group('Obrazovka Export', () {
    final zdroj = File('lib/presentation/pages/export/export_page.dart')
        .readAsStringSync();
    test('list „Report vygenerován“ ukazuje upozornění s odkazem ze serveru',
        () {
      expect(zdroj, contains('UpozorneniDosahuReportu(reportUrl: reportUrl)'));
    });
    test('⛔ vlastní PDF se nenabízí (server PDF nedělá, BUG-020 / U14 F5)',
        () {
      // `pdf_url` vede na HTML návod „Jak uložit jako PDF“, ne na soubor.
      expect(RegExp(r'launchUrl\(Uri\.parse\(pdfUrl').hasMatch(zdroj), isFalse);
    });
    test('upozornění nic neblokuje — „Sdílet odkaz“ zůstává', () {
      expect(zdroj, contains("'Sdílet odkaz'"));
    });
  });
}
