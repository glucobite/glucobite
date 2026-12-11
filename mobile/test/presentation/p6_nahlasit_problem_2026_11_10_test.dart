/// ════════════════════════════════════════════════════════════════════════
/// 🆘 P6 / F6 „Nahlásit problém" (RUN9b, 10. 11. 2026)
///
/// Majitel 10. 11. 2026 doslova: *„P6 -> o co jde? ze nejak v apce bude
/// moznost rovnou me hlasit problem? klidne ANO to je uzitecny prece"*.
/// Zadání: `docs/open-source-master-public-2026-10-16/A-opus/06-ISSUES-A-LOGY.md` §4.
///
/// CO SE HLÍDÁ
///   A. Balíček z podvržených „zlých" řádků logu ⛔ neobsahuje glykémii,
///      dávku, jídlo, jméno, e-mail, token, JWT, adresu serveru ani IP.
///   B. Obsahuje verzi appky, model telefonu, Android a anonymizovanou chybu.
///   C. Obrazovka ukáže **náhled** celého obsahu; odeslat jde až po
///      zaškrtnutí „prohlédl(a) jsem"; e-mail jde na jediný kontakt projektu
///      a nese přesně obsah náhledu.
///   D. ⛔ Žádné automatické spojení: stránka ani služba nepoužívají Dio /
///      http / ApiClient.
///   E. Vstup v Nastavení › Podpora + route.
///
///     cd mobile && flutter test test/presentation/p6_nahlasit_problem_2026_11_10_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/hlaseni_problemu.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/presentation/pages/diagnostics/nahlasit_problem_page.dart';

const _server = 'https://muj-server.example.org';

const _zleRadky = <String>[
  '10:00:00.000  [Sync] ERROR upload failed glucose=7.8 mmol/L',
  '10:00:01.000  Exception: bolus 4,5 U se neuložil',
  '10:00:02.000  ⛔ chyba: poznamka=cítím se blbě po obědě',
  '10:00:03.000  Exception: meal=Svíčková s knedlíkem failed',
  '10:00:04.000  ERROR login failed for jana.novakova@example.com',
  '10:00:05.000  ERROR Authorization: Bearer abc.def.ghi',
  '10:00:06.000  ERROR token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghijk',
  '10:00:07.000  DioException [connection error] $_server/api/v1/cgm',
  '10:00:08.000  SocketException: 192.168.1.23:443 refused',
  '10:00:09.000  ERROR reset token=Q2xhdWRl-smysleny-placeholder-0123456789abcdef',
  '10:00:10.000  Exception: name=Jana Nováková failed',
  '10:00:11.000  StateError: Bad state: No element (sync_service.dart:120)',
  '10:00:12.000  [Dashboard] vše v pořádku, nic se neděje',
];

const _zakazane = <String>[
  '7.8',
  'mmol',
  '4,5',
  'blbě',
  'Svíčková',
  'jana',
  'novakova',
  'Nováková',
  '@example.com',
  'abc.def.ghi',
  'eyJ',
  'muj-server',
  'example.org',
  '192.168',
  'Q2xhdWRl',
];

HlaseniProblemuVstup _vstup() => const HlaseniProblemuVstup(
      verzeAplikace: '1.45.0+59',
      sestaveni: 'release',
      vyrobce: 'samsung',
      model: 'SM-A356B',
      android: 'Android 14 (SDK 34)',
      logRadky: _zleRadky,
      adresaServeru: _server,
    );

void main() {
  final l10n = AppLocalizationsCs();

  group('A+B. obsah balíčku', () {
    final text =
        sestavHlaseniProblemu(_vstup(), ted: DateTime.utc(2026, 11, 10));

    for (final z in _zakazane) {
      test('⛔ neobsahuje „$z"', () {
        expect(text, isNot(contains(z)), reason: text);
      });
    }

    test('obsahuje verzi appky, telefon, Android a anonymizovanou chybu', () {
      expect(text, contains('app_version: 1.45.0+59'));
      expect(text, contains('phone: samsung SM-A356B'));
      expect(text, contains('android: Android 14 (SDK 34)'));
      expect(text, contains('StateError: Bad state: No element'));
      expect(text, contains('<server>'));
      expect(text, contains('<ip>'));
    });

    test('řádky bez chyby se nepřidávají', () {
      expect(text, isNot(contains('vše v pořádku')));
    });

    test('strop počtu chyb', () {
      final hodne = List<String>.generate(200, (i) => 'ERROR krok $i selhal');
      final c = chybyProHlaseni(hodne);
      expect(c.length, kHlaseniMaxChyb);
      expect(c.last, contains('199'));
    });
  });

  group('C. obrazovka', () {
    late List<Uri> emaily;
    late List<String> sdileno;

    Future<void> pump(WidgetTester t) async {
      emaily = [];
      sdileno = [];
      await t.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: NahlasitProblemPage(
            sestav: () async => sestavHlaseniProblemu(
              _vstup(),
              ted: DateTime.utc(2026, 11, 10),
            ),
            otevritEmail: (u) async {
              emaily.add(u);
              return true;
            },
            sdilet: (t, p) async => sdileno.add(t),
          ),
        ),
      );
      await t.pumpAndSettle();
    }

    testWidgets('náhled ukáže obsah, bez zaškrtnutí nejde odeslat', (t) async {
      await pump(t);
      expect(find.byKey(const Key('p6_nahled')), findsOneWidget);
      expect(find.textContaining('app_version: 1.45.0+59'), findsOneWidget);
      final email =
          t.widget<ButtonStyleButton>(find.byKey(const Key('p6_email')));
      expect(email.onPressed, isNull);
      await t.tap(find.byKey(const Key('p6_email')));
      await t.pumpAndSettle();
      expect(emaily, isEmpty);
    });

    testWidgets('po zaškrtnutí e-mail na kontakt projektu s obsahem náhledu',
        (t) async {
      await pump(t);
      await t.ensureVisible(find.byKey(const Key('p6_prohlednuto')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const Key('p6_prohlednuto')));
      await t.pumpAndSettle();
      await t.ensureVisible(find.byKey(const Key('p6_email')));
      await t.tap(find.byKey(const Key('p6_email')));
      await t.pumpAndSettle();
      expect(emaily, hasLength(1));
      final u = emaily.single;
      expect(u.scheme, 'mailto');
      expect(u.path, kKontaktProjektu);
      expect(kKontaktProjektu, 'lukas@glucobite.app');
      final body = Uri.decodeComponent(u.query);
      expect(body, contains('app_version: 1.45.0+59'));
      expect(body, contains(l10n.p6EmailUvod));
      for (final z in _zakazane) {
        expect(body, isNot(contains(z)));
      }
    });

    testWidgets('sdílení nese stejný obsah', (t) async {
      await pump(t);
      await t.ensureVisible(find.byKey(const Key('p6_prohlednuto')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const Key('p6_prohlednuto')));
      await t.pumpAndSettle();
      await t.ensureVisible(find.byKey(const Key('p6_sdilet')));
      await t.tap(find.byKey(const Key('p6_sdilet')));
      await t.pumpAndSettle();
      expect(sdileno, hasLength(1));
      expect(sdileno.single, contains('phone: samsung SM-A356B'));
    });
  });

  test('D. ⛔ žádné automatické spojení (Dio / http / ApiClient)', () {
    for (final p in [
      'lib/core/services/hlaseni_problemu.dart',
      'lib/presentation/pages/diagnostics/nahlasit_problem_page.dart',
    ]) {
      final src = File(p).readAsStringSync();
      for (final z in [
        'package:dio',
        'package:http',
        'ApiClient',
        'HttpClient',
      ]) {
        expect(src, isNot(contains(z)), reason: '$p: $z');
      }
    }
  });

  test('E. vstup v Nastavení › Podpora + route', () {
    final nast = File('lib/presentation/pages/settings/settings_page.dart')
        .readAsStringSync();
    expect(nast, contains("context.push('/nahlasit-problem')"));
    expect(nast, contains('l10n.p6Titulek'));
    final router = File('lib/core/router/app_router.dart').readAsStringSync();
    expect(router, contains("path: '/nahlasit-problem'"));
  });
}
