/// ════════════════════════════════════════════════════════════════════════
/// U5-7 (12. 10. 2026) — UI AI asistenta katalogu (Sign in with ChatGPT)
///
/// Rozhodnutí majitele 11. 10. 2026: asistent ve výchozím stavu ZAPNUTÝ;
/// Katalog jídel → „🤖 Zeptat se ChatGPT"; přihlášení / odhlášení
/// v Nastavení; tlačítko podle pravidel OpenAI „Continue with ChatGPT"
/// s oficiálním logem; ⛔ žádný štítek AI ve výběru pro dávku (hlídá test
/// U5-2 `vyber_pro_davku_nema_stitek_ai_staticky_2026_10_12`).
///
/// ⭐ Modelová situace: uživatel v katalogu klepne „Zeptat se ChatGPT",
///    napíše „Snickers", asistent navrhne 1 položku ⇒ otevře se náhled
///    importu se štítkem AI a tlačítkem „Uložit do katalogu (1)". „Zrušit"
///    ⇒ zpět v konverzaci, nic se neuložilo.
///
/// Dnes (před U5-7) padá: `ChatGptSekce`, `ContinueWithChatGptButton`,
/// `ChatGptLogo`, `AsistentPage`, `textSiwcDuvodu`, `textAsistentDuvodu`,
/// `ukazatUvitaniJednou` ani klíče `u5Err…` / `u5Siwc…` neexistují (test se
/// nezkompiluje); katalog nemá tlačítko „Zeptat se ChatGPT" a manifest nemá
/// dotaz na `CustomTabsService`.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_loopback.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/asistent_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/pages/settings/chatgpt_sekce.dart';
import 'package:mobile/presentation/widgets/chatgpt_logo.dart';

class _MockApiClient extends Mock implements ApiClient {}

// ───────────────────────────────────────────────────────────── podvrhy ──

class _FakeSiwc implements SiwcSluzba {
  _FakeSiwc({
    this.stavHodnota = const SiwcNeprihlaseno(),
    this.nastaveni = const SiwcNastaveniAsistenta(
      webSearch: 'nevime',
      uvitaniZobrazeno: true,
    ),
  });

  SiwcStav stavHodnota;
  SiwcNastaveniAsistenta? nastaveni;
  Completer<SiwcProfil>? prihlaseni;
  int zrusenoKrat = 0;
  int odhlasenoKrat = 0;
  int ulozenoUvitani = 0;

  @override
  Future<SiwcStav> stav() async => stavHodnota;

  @override
  Future<SiwcNastaveniAsistenta?> nastaveniAsistenta() async => nastaveni;

  @override
  Future<void> ulozitNastaveniAsistenta({
    String? model,
    bool smazatModel = false,
    String? webSearch,
    bool? uvitaniZobrazeno,
  }) async {
    final n = nastaveni;
    if (n == null) return;
    if (uvitaniZobrazeno != null) ulozenoUvitani++;
    nastaveni = SiwcNastaveniAsistenta(
      webSearch: webSearch ?? n.webSearch,
      uvitaniZobrazeno: uvitaniZobrazeno ?? n.uvitaniZobrazeno,
    );
  }

  @override
  Future<SiwcProfil> prihlasit({
    SiwcLoopbackTexty texty = const SiwcLoopbackTexty(),
  }) {
    final c = Completer<SiwcProfil>();
    prihlaseni = c;
    return c.future;
  }

  @override
  Future<void> zrusitPrihlaseni() async {
    zrusenoKrat++;
    final c = prihlaseni;
    if (c != null && !c.isCompleted) {
      c.completeError(const SiwcChyba(SiwcDuvod.zrusenoVAplikaci));
    }
  }

  @override
  Future<SiwcVysledekOdhlaseni> odhlasit() async {
    odhlasenoKrat++;
    stavHodnota = const SiwcNeprihlaseno();
    return const SiwcVysledekOdhlaseni(odvolaniPotvrzeno: true);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

typedef _Odpovidac = Future<AsistentOdpoved> Function(
  String text,
  ZruseniDotazu zruseni,
  void Function(String)? priTextu,
);

class _FakeAsistent implements AsistentKatalogu {
  _FakeAsistent(this.odpovidac);

  _Odpovidac odpovidac;
  int zbyva = AsistentKonstanty.maxDotazu; // 🟡 U6-3 (dřív 50)
  Duration? cas;
  final dotazy = <String>[];
  final historie = <List<AsistentTah>>[];
  int obnovenoPoLimitu = 0;

  @override
  Future<AsistentOdpoved> zeptatSe(
    String text, {
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) {
    dotazy.add(text);
    this.historie.add(historie);
    return odpovidac(text, zruseni ?? ZruseniDotazu(), priTextu);
  }

  @override
  Future<int> zbyvaDotazu() async => zbyva;

  @override
  Future<Duration?> casDoDalsihoDotazu() async => cas;

  @override
  void obnovitPoLimitu() => obnovenoPoLimitu++;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Map<String, Object?> _obalka(List<String> nazvy) => <String, Object?>{
      'format': kFormatKatalogu,
      'version': kVerzeKatalogu,
      'items': [
        for (final n in nazvy)
          <String, Object?>{
            'name': n,
            'portion': 1,
            'unit': 'ks',
            'portion_grams': 50,
            'carbs_g': 30,
          },
      ],
    };

AsistentOdpoved _navrh(List<String> nazvy, {int? celkem}) => AsistentOdpoved(
      model: 'gpt-test',
      text: 'Tady je návrh.',
      navrh: AsistentNavrh(
        dokument: _obalka(nazvy),
        pocetCelkem: celkem ?? nazvy.length,
        pocetPlatnych: nazvy.length,
      ),
    );

const _prihlasen = SiwcPrihlaseno(
  asistentPovolen: true,
  email: 'pacient-a@example.test',
  plan: 'plus',
);

Widget _wrap(Widget home, {Locale locale = const Locale('cs')}) => MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

/// ⚠️ NE `pumpAndSettle` (kurzor / spinnery plánují snímky donekonečna).
Future<void> _pumpPar(WidgetTester tester, [int n = 5]) async {
  for (var i = 0; i < n; i++) {
    await tester.pump(const Duration(milliseconds: 60));
  }
}

AppLocalizations _cs() => lookupAppLocalizations(const Locale('cs'));

_MockApiClient _prazdneApi() {
  final dio = Dio()
    ..interceptors.add(
      InterceptorsWrapper(
        onRequest: (o, h) => h.resolve(
          Response<List<dynamic>>(
            requestOptions: o,
            statusCode: 200,
            data: <dynamic>[],
          ),
        ),
      ),
    );
  final api = _MockApiClient();
  when(() => api.dio).thenReturn(dio);
  return api;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ────────────────────────────────────────────────────────────── logo ──
  group('U5-7 logo ChatGPT', () {
    test('logo_cesta_v_ramci_viewboxu_21x21_2026_10_12', () {
      final b = chatGptLogoPath().getBounds();
      expect(kChatGptLogoViewBox, 21);
      expect(b.left, greaterThanOrEqualTo(0));
      expect(b.top, greaterThanOrEqualTo(0));
      expect(b.right, lessThanOrEqualTo(21));
      expect(b.bottom, lessThanOrEqualTo(21));
      // Oficiální glyf: ≈ 1,76…19,24 × 1,84…19,16.
      expect(b.width, closeTo(17.48, 0.2));
      expect(b.height, closeTo(17.33, 0.2));
    });

    testWidgets('logo_se_vykresli_2026_10_12', (tester) async {
      await tester.pumpWidget(
        _wrap(
          const Scaffold(
            body: Center(child: ChatGptLogo(color: Color(0xFFFFFFFF))),
          ),
        ),
      );
      final box = tester.getSize(find.byType(ChatGptLogo));
      expect(box, const Size(21, 21));
      expect(
        find.descendant(
          of: find.byType(ChatGptLogo),
          matching: find.byType(CustomPaint),
        ),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });
  });

  // ──────────────────────────────────────────────────── texty důvodů ──
  group('U5-7 texty DK11 (cs / en / sk)', () {
    for (final loc in const ['cs', 'en', 'sk']) {
      test('kazdy_siwc_duvod_ma_text_${loc}_2026_10_12', () {
        final l10n = lookupAppLocalizations(Locale(loc));
        final texty = <String>{};
        for (final d in SiwcDuvod.values) {
          final t = textSiwcDuvodu(l10n, d);
          expect(t.trim(), isNotEmpty, reason: '$loc: ${d.name} bez textu');
          texty.add(t);
        }
        expect(texty.length, SiwcDuvod.values.length,
            reason: '$loc: každý důvod má vlastní větu',
        );
      });

      test('kazdy_asistent_duvod_ma_text_${loc}_2026_10_12', () {
        final l10n = lookupAppLocalizations(Locale(loc));
        final texty = <String>{};
        for (final d in AsistentDuvod.values) {
          final t = textAsistentDuvodu(l10n, d);
          expect(t.trim(), isNotEmpty, reason: '$loc: ${d.name} bez textu');
          texty.add(t);
        }
        expect(texty.length, AsistentDuvod.values.length,
            reason: '$loc: každý důvod má vlastní větu',
        );
      });
    }

    test('tlacitko_continue_with_chatgpt_neprelozene_2026_10_12', () {
      for (final loc in const ['cs', 'en', 'sk']) {
        expect(
          lookupAppLocalizations(Locale(loc)).u5ContinueWithChatgpt,
          'Continue with ChatGPT',
          reason: 'pravidla OpenAI: text tlačítka se nepřekládá',
        );
      }
    });

    test('doba_do_dalsiho_dotazu_2026_10_12', () {
      final l10n = _cs();
      expect(textDoby(l10n, const Duration(hours: 2, minutes: 5)), '2 h 5 min');
      expect(textDoby(l10n, const Duration(seconds: 61)), '2 min');
      expect(textDoby(l10n, Duration.zero), '1 min');
    });
  });

  // ───────────────────────────────────────────────── Nastavení sekce ──
  group('U5-7 Nastavení → ChatGPT', () {
    testWidgets('neprihlasen_tlacitko_logo_vysvetleni_2026_10_12',
        (tester) async {
      final siwc = _FakeSiwc();
      await tester.pumpWidget(
        _wrap(Scaffold(body: ListView(children: [ChatGptSekce(sluzba: siwc)]))),
      );
      await _pumpPar(tester);

      final l10n = _cs();
      expect(find.byKey(const Key('u5_continue_with_chatgpt')), findsOneWidget);
      expect(find.text('Continue with ChatGPT'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const Key('u5_continue_with_chatgpt')),
          matching: find.byType(ChatGptLogo),
        ),
        findsOneWidget,
        reason: 'oficiální logo v tlačítku',
      );
      expect(find.text(l10n.u5SettingsExplain), findsOneWidget);
      expect(find.byKey(const Key('u5_odhlasit')), findsNothing);
    });

    testWidgets('prihlasen_email_plan_odhlasit_2026_10_12', (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      await tester.pumpWidget(
        _wrap(Scaffold(body: ListView(children: [ChatGptSekce(sluzba: siwc)]))),
      );
      await _pumpPar(tester);

      final l10n = _cs();
      expect(find.text(l10n.u5SignedInAs('pacient-a@example.test')), findsOneWidget);
      expect(find.text(l10n.u5PlanLabel('plus')), findsOneWidget);
      expect(find.text(l10n.u5UsingChatgptPlan), findsOneWidget);
      expect(find.byKey(const Key('u5_continue_with_chatgpt')), findsNothing);

      await tester.tap(find.byKey(const Key('u5_odhlasit')));
      await _pumpPar(tester);
      expect(siwc.odhlasenoKrat, 1);
      expect(find.byKey(const Key('u5_continue_with_chatgpt')), findsOneWidget);
      expect(find.text(l10n.u5SignOutDone), findsOneWidget);
    });

    testWidgets('prihlasen_bez_opravneni_rekne_proc_2026_10_12',
        (tester) async {
      final siwc = _FakeSiwc(
        stavHodnota: const SiwcPrihlaseno(asistentPovolen: false),
      );
      await tester.pumpWidget(
        _wrap(Scaffold(body: ListView(children: [ChatGptSekce(sluzba: siwc)]))),
      );
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_chybi_opravneni')), findsOneWidget);
      expect(find.byKey(const Key('u5_continue_with_chatgpt')), findsOneWidget);
    });

    testWidgets('prihlasovani_zrusit_ukaze_duvod_2026_10_12', (tester) async {
      final siwc = _FakeSiwc();
      await tester.pumpWidget(
        _wrap(Scaffold(body: ListView(children: [ChatGptSekce(sluzba: siwc)]))),
      );
      await _pumpPar(tester);

      await tester.tap(find.byKey(const Key('u5_continue_with_chatgpt')));
      await _pumpPar(tester);
      final l10n = _cs();
      expect(find.text(l10n.u5SignInWaiting), findsOneWidget);

      await tester.tap(find.byKey(const Key('u5_prihlaseni_zrusit')));
      await _pumpPar(tester);
      expect(siwc.zrusenoKrat, 1);
      expect(find.text(l10n.u5SiwcZrusenoVAplikaci), findsOneWidget,
          reason: 'DK11: řekneme proč',
      );
      expect(find.byKey(const Key('u5_continue_with_chatgpt')), findsOneWidget);
    });

    testWidgets('po_prihlaseni_uvitani_jednou_2026_10_12', (tester) async {
      final siwc = _FakeSiwc(
        nastaveni: const SiwcNastaveniAsistenta(
          webSearch: 'nevime',
          uvitaniZobrazeno: false,
        ),
      );
      await tester.pumpWidget(
        _wrap(
          Scaffold(
            body: ListView(
              children: [
                ChatGptSekce(sluzba: siwc, otevritOdkaz: (_) async => true),
              ],
            ),
          ),
        ),
      );
      await _pumpPar(tester);
      await tester.tap(find.byKey(const Key('u5_continue_with_chatgpt')));
      await _pumpPar(tester);
      siwc.prihlaseni!.complete(
        const SiwcProfil(
          extAgentHostId: 'urn:uuid:test',
          email: 'pacient-a@example.test',
          accessToken: 'a',
          refreshToken: 'r',
          scopes: <String>[SiwcKonstanty.scopeDirect],
        ),
      );
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_uvitani')), findsOneWidget);
      await tester.tap(find.byKey(const Key('u5_uvitani_ok')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_uvitani')), findsNothing);
      expect(siwc.nastaveni!.uvitaniZobrazeno, isTrue);
      expect(find.byKey(const Key('u5_odhlasit')), findsOneWidget);
    });
  });

  // ─────────────────────────────────────────────────── uvítání jednou ──
  group('U5-7 uvítací okno', () {
    testWidgets('uvitani_jen_jednou_2026_10_12', (tester) async {
      final siwc = _FakeSiwc(
        nastaveni: const SiwcNastaveniAsistenta(
          webSearch: 'nevime',
          uvitaniZobrazeno: false,
        ),
      );
      final otevreno = <Uri>[];
      final vysledky = <bool>[];
      await tester.pumpWidget(
        _wrap(
          Scaffold(
            body: Builder(
              builder: (ctx) => TextButton(
                key: const Key('spoustec'),
                onPressed: () async => vysledky.add(
                  await ukazatUvitaniJednou(
                    ctx,
                    siwc,
                    otevrit: (u) async {
                      otevreno.add(u);
                      return true;
                    },
                  ),
                ),
                child: const Text('x'),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.byKey(const Key('spoustec')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_uvitani')), findsOneWidget);
      await tester.tap(find.byKey(const Key('u5_uvitani_vyuziti')));
      await _pumpPar(tester);
      expect(otevreno.single.toString(), AsistentKonstanty.spravovatVyuzitiUrl);
      await tester.tap(find.byKey(const Key('u5_uvitani_ok')));
      await _pumpPar(tester);
      expect(siwc.ulozenoUvitani, 1);

      await tester.tap(find.byKey(const Key('spoustec')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_uvitani')), findsNothing,
          reason: '⛔ znovu neukazovat',
      );
      expect(vysledky, [true, false]);
    });
  });

  // ────────────────────────────────────────────────── obrazovka Asistent ──
  group('U5-7 obrazovka Asistent', () {
    testWidgets('neprihlasen_vysvetli_a_vede_do_nastaveni_2026_10_12',
        (tester) async {
      final siwc = _FakeSiwc(
        stavHodnota: const SiwcNeprihlaseno(duvod: SiwcDuvod.relaceVyprsela),
      );
      final asistent = _FakeAsistent((_, __, ___) async => _navrh(['X']));
      var otevrenoPrihlaseni = 0;
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: siwc,
            otevritPrihlaseni: (_) async {
              otevrenoPrihlaseni++;
              siwc.stavHodnota = _prihlasen;
            },
          ),
        ),
      );
      await _pumpPar(tester);
      final l10n = _cs();
      expect(find.byKey(const Key('u5_asistent_neprihlasen')), findsOneWidget);
      expect(find.text(l10n.u5AssistantNeedsSignIn), findsOneWidget);
      expect(find.text(l10n.u5SiwcRelaceVyprsela), findsOneWidget);

      await tester.tap(find.byKey(const Key('u5_asistent_do_nastaveni')));
      await _pumpPar(tester);
      expect(otevrenoPrihlaseni, 1);
      expect(find.byKey(const Key('u5_asistent_konverzace')), findsOneWidget,
          reason: 'po přihlášení rovnou konverzace',
      );
    });

    testWidgets('odeslat_navrh_otevre_nahled_2026_10_12', (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      final asistent = _FakeAsistent((_, __, priTextu) async {
        priTextu?.call('Hledám…');
        return _navrh(['Snickers']);
      });
      final nahledy = <AsistentNavrh>[];
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: siwc,
            otevritNahled: (_, n) async => nahledy.add(n),
          ),
        ),
      );
      await _pumpPar(tester);

      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'Snickers',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);

      expect(asistent.dotazy, ['Snickers']);
      expect(nahledy, hasLength(1), reason: 'návrh ⇒ rovnou náhled');
      expect(
        (nahledy.single.dokument['items']! as List).single,
        containsPair('name', 'Snickers'),
      );
      // Návrh zůstane v konverzaci — dá se otevřít znovu.
      final l10n = _cs();
      expect(find.text(l10n.u5ReviewItems(1)), findsOneWidget);
      expect(find.text('Tady je návrh.'), findsOneWidget);

      // Druhý dotaz nese historii prvního.
      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'a rohlík',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      expect(asistent.historie.last, hasLength(2));
      expect(asistent.historie.last.first.jeUzivatel, isTrue);
      expect(asistent.historie.last.first.text, 'Snickers');
    });

    testWidgets('zastavit_zrusi_dotaz_2026_10_12', (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      final asistent = _FakeAsistent((_, zruseni, priTextu) async {
        priTextu?.call('Hledám…');
        await zruseni.kdyz;
        throw const AsistentChyba(AsistentDuvod.zruseno);
      });
      await tester.pumpWidget(
        _wrap(AsistentPage(asistent: asistent, siwc: siwc)),
      );
      await _pumpPar(tester);

      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'Snickers',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_asistent_zastavit')), findsOneWidget);
      expect(find.byKey(const Key('u5_asistent_ziva')), findsOneWidget);
      expect(find.text('Hledám…'), findsOneWidget);

      await tester.tap(find.byKey(const Key('u5_asistent_zastavit')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_asistent_zastavit')), findsNothing);
      expect(find.byKey(const Key('u5_asistent_odeslat')), findsOneWidget);
      expect(find.text(_cs().u5ErrZruseno), findsOneWidget);
    });

    testWidgets('limit_zbyva_a_cas_do_dalsiho_2026_10_12', (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      final asistent = _FakeAsistent((_, __, ___) async => _navrh(['X']))
        ..zbyva = 0
        ..cas = const Duration(hours: 2, minutes: 5);
      await tester.pumpWidget(
        _wrap(AsistentPage(asistent: asistent, siwc: siwc)),
      );
      await _pumpPar(tester);
      final l10n = _cs();
      final text = tester
          .widget<Text>(find.byKey(const Key('u5_asistent_limit')))
          .data!;
      // 🟡 U6-3: číslo z konstanty (dřív natvrdo 50).
      expect(
        text,
        contains(l10n.u5RemainingQueries(0, AsistentKonstanty.maxDotazu)),
      );
      expect(text, contains(l10n.u5NextQueryIn('2 h 5 min')));
      final odeslat = tester.widget<ButtonStyleButton>(
        find.byKey(const Key('u5_asistent_odeslat')),
      );
      expect(odeslat.onPressed, isNull, reason: 'limit vyčerpán ⇒ neodesílat');
    });

    testWidgets('limit_planu_spravovat_vyuziti_a_znovu_2026_10_12',
        (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      var pokus = 0;
      final asistent = _FakeAsistent((_, __, ___) async {
        pokus++;
        if (pokus == 1) {
          throw const AsistentChyba(
            AsistentDuvod.limitPlanu,
            requestId: 'req_123',
          );
        }
        return const AsistentOdpoved(model: 'm', text: 'Upřesněte porci.');
      });
      final odkazy = <Uri>[];
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: siwc,
            otevritOdkaz: (u) async {
              odkazy.add(u);
              return true;
            },
          ),
        ),
      );
      await _pumpPar(tester);
      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'Snickers',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);

      final l10n = _cs();
      expect(find.text(l10n.u5ErrLimitPlanu), findsOneWidget);
      expect(find.text(l10n.u5RequestId('req_123')), findsOneWidget);
      await tester.tap(find.byKey(const Key('u5_chyba_vyuziti_1')));
      await _pumpPar(tester);
      expect(odkazy.single.toString(), AsistentKonstanty.spravovatVyuzitiUrl);

      await tester.tap(find.byKey(const Key('u5_chyba_znovu_1')));
      await _pumpPar(tester);
      expect(asistent.obnovenoPoLimitu, 1, reason: 'ruční „Zkusit znovu"');
      expect(asistent.dotazy, ['Snickers', 'Snickers']);
      expect(find.text('Upřesněte porci.'), findsOneWidget);
    });

    testWidgets('prihlaseni_neplati_nabidne_prihlasit_znovu_2026_10_12',
        (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      final asistent = _FakeAsistent(
        (_, __, ___) async =>
            throw const AsistentChyba(AsistentDuvod.prihlaseniNeplati),
      );
      var prihlaseni = 0;
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: siwc,
            otevritPrihlaseni: (_) async => prihlaseni++,
          ),
        ),
      );
      await _pumpPar(tester);
      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'Snickers',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      expect(find.text(_cs().u5ErrPrihlaseniNeplati), findsOneWidget);
      expect(find.byKey(const Key('u5_chyba_znovu_1')), findsNothing);
      await tester.tap(find.byKey(const Key('u5_chyba_prihlasit_1')));
      await _pumpPar(tester);
      expect(prihlaseni, 1);
    });

    testWidgets('web_search_nedostupny_oznamit_jednou_2026_10_12',
        (tester) async {
      final siwc = _FakeSiwc(stavHodnota: _prihlasen);
      final asistent = _FakeAsistent(
        (_, __, ___) async => const AsistentOdpoved(
          model: 'm',
          text: 'Jakou porci?',
          webSearchNedostupny: true,
        ),
      );
      await tester.pumpWidget(
        _wrap(AsistentPage(asistent: asistent, siwc: siwc)),
      );
      await _pumpPar(tester);
      for (final t in const ['Snickers', '50 g']) {
        await tester.enterText(find.byKey(const Key('u5_asistent_pole')), t);
        await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
        await _pumpPar(tester);
      }
      expect(find.byKey(const Key('u5_web_nedostupny')), findsOneWidget);
    });
  });

  // ──────────────────────────────────── katalog → asistent → náhled ──
  group('U5-7 Katalog jídel → Zeptat se ChatGPT', () {
    late AppDatabase db;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      await GetIt.instance.reset();
      GetIt.instance
        ..registerSingleton<AppDatabase>(db)
        ..registerSingleton<ApiClient>(_prazdneApi());
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    testWidgets('tlacitko_vzdy_videt_neprihlasen_vede_do_nastaveni_2026_10_12',
        (tester) async {
      GetIt.instance
        ..registerSingleton<SiwcSluzba>(_FakeSiwc())
        ..registerSingleton<AsistentKatalogu>(
          _FakeAsistent((_, __, ___) async => _navrh(['X'])),
        );
      await tester.pumpWidget(_wrap(const MealsCatalogPage()));
      await _pumpPar(tester);

      final tlacitko = find.byKey(const Key('u5_katalog_zeptat_chatgpt'));
      expect(tlacitko, findsOneWidget, reason: 'asistent je výchozí ZAPNUTÝ');
      expect(find.text(_cs().u5AskChatgptButton), findsOneWidget);

      await tester.tap(tlacitko);
      await _pumpPar(tester);
      expect(find.byType(AsistentPage), findsOneWidget);
      expect(find.byKey(const Key('u5_asistent_neprihlasen')), findsOneWidget);

      await tester.tap(find.byKey(const Key('u5_asistent_do_nastaveni')));
      await _pumpPar(tester);
      expect(find.byType(ChatGptNastaveniPage), findsOneWidget);
      expect(find.byKey(const Key('u5_continue_with_chatgpt')), findsOneWidget);
    });

    testWidgets('navrh_otevre_nahled_zdroj_ai_a_zpet_do_konverzace_2026_10_12',
        (tester) async {
      GetIt.instance
        ..registerSingleton<SiwcSluzba>(_FakeSiwc(stavHodnota: _prihlasen))
        ..registerSingleton<AsistentKatalogu>(
          _FakeAsistent((_, __, ___) async => _navrh(['Snickers'])),
        );
      await tester.pumpWidget(_wrap(const MealsCatalogPage()));
      await _pumpPar(tester);
      await tester.tap(find.byKey(const Key('u5_katalog_zeptat_chatgpt')));
      await _pumpPar(tester);

      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'Snickers',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 100)),
      );
      await _pumpPar(tester);

      final stranka = tester.widget<MealCatalogImportPage>(
        find.byType(MealCatalogImportPage),
      );
      expect(stranka.zdroj, ZdrojImportu.ai);
      expect(find.byKey(const Key('t2c_import_nahled')), findsOneWidget);
      expect(find.byKey(const Key('u5_nahled_ai_pruh')), findsOneWidget);
      expect(find.text(_cs().u5SaveToCatalogButton('1')), findsOneWidget,
          reason: 'návrh §3.3 e',
      );

      await tester.tap(find.byKey(const Key('t2c_nahled_zrusit')));
      // Animace zavření stránky (route zůstává ve stromu, dokud nedoběhne).
      await _pumpPar(tester, 15);
      expect(find.byType(MealCatalogImportPage), findsNothing);
      expect(find.byKey(const Key('u5_asistent_konverzace')), findsOneWidget,
          reason: 'zpět z náhledu = zpět do konverzace',
      );
    });
  });

  // ──────────────────────────────────────────────────────── manifest ──
  test('manifest_custom_tabs_query_2026_10_12', () {
    final m = File('android/app/src/main/AndroidManifest.xml')
        .readAsStringSync();
    final queries = RegExp(r'<queries>([\s\S]*?)</queries>').firstMatch(m);
    expect(queries, isNotNull);
    expect(
      queries!.group(1),
      contains(
        'android:name="android.support.customtabs.action.CustomTabsService"',
      ),
      reason: 'Android 11+: bez dotazu appka Custom Tabs nevidí',
    );
  });
}
