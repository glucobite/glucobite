/// ════════════════════════════════════════════════════════════════════════
/// U6-1 + U6-2 (13. 10. 2026, přejímací test majitele — snímky obrazovky):
///
///   U6-1 🔴 centrální „+" (FAB shellu) překrýval obsah:
///        a) s otevřenou klávesnicí vyjel nad klávesnici doprostřed obsahu;
///        b) asistent / import / detail jídla / hledání otevřené z katalogu
///           (`Navigator.push` do navigátoru VĚTVE) ležely POD lištou a FABem.
///   U6-2 logo ChatGPT v uvítacím okně roztažené do šířky (AlertDialog
///        `icon` natáhne šířku; painter škáloval osy zvlášť).
///
/// Shell se tu staví jako v appce: vnější Scaffold s FABem `centerDocked`
/// a spodní lištou, uvnitř vlastní Navigator (= navigátor větve
/// StatefulShellRoute) s kořenovou stránkou.
///
/// DNES (před opravou) PADÁ: `nad_spodni_listou.dart` neexistuje; katalog
/// pushuje do navigátoru větve ⇒ FAB zůstává vidět nad asistentem / importem;
/// logo v dialogu má šířku dialogu; painter škáluje 64/21 × 32/21.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';
import 'dart:ui' as ui;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/asistent_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/pages/settings/chatgpt_sekce.dart';
import 'package:mobile/presentation/widgets/chatgpt_logo.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart';

class _MockApiClient extends Mock implements ApiClient {}

class _FakeSiwc implements SiwcSluzba {
  SiwcNastaveniAsistenta? nastaveni;

  @override
  Future<SiwcStav> stav() async => const SiwcNeprihlaseno();

  @override
  Future<SiwcNastaveniAsistenta?> nastaveniAsistenta() async => nastaveni;

  @override
  Future<void> ulozitNastaveniAsistenta({
    String? model,
    bool smazatModel = false,
    String? webSearch,
    bool? uvitaniZobrazeno,
  }) async {}

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeAsistent implements AsistentKatalogu {
  @override
  Future<int> zbyvaDotazu() async => 300;

  @override
  Future<Duration?> casDoDalsihoDotazu() async => null;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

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

const _fab = Key('u6_test_fab');
const _lista = Key('u6_test_lista');

/// Shell jako `MainScaffold`: FAB přes [fabMimoKlavesnici], obsah ve
/// vlastním navigátoru (= větev).
Widget _shell(Widget koren) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Builder(
        builder: (context) => Scaffold(
          body: Navigator(
            onGenerateRoute: (_) =>
                MaterialPageRoute<void>(builder: (_) => koren),
          ),
          floatingActionButton: fabMimoKlavesnici(
            context,
            FloatingActionButton(
              key: _fab,
              onPressed: () {},
              child: const Icon(Icons.add),
            ),
          ),
          floatingActionButtonLocation:
              FloatingActionButtonLocation.centerDocked,
          bottomNavigationBar: const SizedBox(
            key: _lista,
            height: 64,
            child: ColoredBox(color: Colors.black12),
          ),
        ),
      ),
    );

/// ⚠️ NE `pumpAndSettle` (kurzor / spinnery).
Future<void> _pumpPar(WidgetTester tester, [int n = 15]) async {
  for (var i = 0; i < n; i++) {
    await tester.pump(const Duration(milliseconds: 60));
  }
}

/// Canvas, který si zapíše `translate` / `scale` painteru loga.
class _ZaznamCanvas implements Canvas {
  final posuny = <Offset>[];
  final meritka = <Offset>[];

  @override
  void translate(double dx, double dy) => posuny.add(Offset(dx, dy));

  @override
  void scale(double sx, [double? sy]) => meritka.add(Offset(sx, sy ?? sx));

  @override
  void save() {}

  @override
  void restore() {}

  @override
  void drawPath(ui.Path path, Paint paint) {}

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  // ────────────────────────────────────────────── U6-1 a) klávesnice ──
  group('U6-1 FAB a klávesnice', () {
    testWidgets('fab_schovany_kdyz_je_otevrena_klavesnice_2026_10_13',
        (tester) async {
      addTearDown(tester.view.reset);
      await tester.pumpWidget(_shell(const Scaffold(body: TextField())));
      await _pumpPar(tester, 3);
      expect(find.byKey(_fab), findsOneWidget, reason: 'bez klávesnice FAB je');

      tester.view.viewInsets = const FakeViewPadding(bottom: 900);
      // Scaffold FAB odebírá s krátkou animací (≈ 200 ms).
      await _pumpPar(tester, 10);
      expect(
        find.byKey(_fab),
        findsNothing,
        reason: 'FAB nesmí vyjet nad klávesnici doprostřed obsahu',
      );

      tester.view.resetViewInsets();
      await _pumpPar(tester, 10);
      expect(find.byKey(_fab), findsOneWidget, reason: 'po zavření zpět');
    });
  });

  // ─────────────────────────────── U6-1 b) podstránky přes celou obrazovku ──
  group('U6-1 podstránky nad lištou a FABem', () {
    testWidgets('otevrit_pres_celou_obrazovku_zakryje_fab_a_vrati_vysledek'
        '_2026_10_13', (tester) async {
      String? vysledek;
      await tester.pumpWidget(
        _shell(
          Scaffold(
            body: Builder(
              builder: (context) => TextButton(
                key: const Key('otevrit'),
                onPressed: () async {
                  vysledek = await otevritPresCelouObrazovku<String>(
                    context,
                    (ctx) => Scaffold(
                      body: TextButton(
                        key: const Key('zavrit'),
                        onPressed: () => Navigator.pop(ctx, 'ulozeno'),
                        child: const Text('PODSTRANKA'),
                      ),
                    ),
                  );
                },
                child: const Text('KOREN'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.byKey(const Key('otevrit')));
      await _pumpPar(tester);
      expect(find.text('PODSTRANKA'), findsOneWidget);
      expect(find.byKey(_fab), findsNothing);
      expect(find.byKey(_lista), findsNothing);

      await tester.tap(find.byKey(const Key('zavrit')));
      await _pumpPar(tester);
      expect(vysledek, 'ulozeno', reason: 'pop(result) se vrací jako dřív');
      expect(find.text('KOREN'), findsOneWidget);
      expect(find.byKey(_fab), findsOneWidget);
    });

    group('z katalogu jídel', () {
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
          ..registerSingleton<ApiClient>(_prazdneApi())
          ..registerSingleton<SiwcSluzba>(_FakeSiwc())
          ..registerSingleton<AsistentKatalogu>(_FakeAsistent());
      });

      tearDown(() async {
        await GetIt.instance.reset();
        await db.close();
      });

      testWidgets('asistent_a_nastaveni_prekryji_fab_2026_10_13',
          (tester) async {
        await tester.pumpWidget(_shell(const MealsCatalogPage()));
        await _pumpPar(tester, 5);
        expect(find.byKey(_fab), findsOneWidget);

        await tester.tap(find.byKey(const Key('u5_katalog_zeptat_chatgpt')));
        await _pumpPar(tester);
        expect(find.byType(AsistentPage), findsOneWidget);
        expect(find.byKey(_fab), findsNothing, reason: 'FAB přes asistenta');
        expect(find.byKey(_lista), findsNothing);

        await tester.tap(find.byKey(const Key('u5_asistent_do_nastaveni')));
        await _pumpPar(tester);
        expect(find.byType(ChatGptNastaveniPage), findsOneWidget);
        expect(find.byKey(_fab), findsNothing);

        // Systémové Zpět ⇒ asistent ⇒ katalog s FABem.
        await tester.binding.handlePopRoute();
        await _pumpPar(tester);
        expect(find.byType(ChatGptNastaveniPage), findsNothing);
        expect(find.byType(AsistentPage), findsOneWidget);
        await tester.binding.handlePopRoute();
        await _pumpPar(tester);
        expect(find.byType(AsistentPage), findsNothing);
        expect(find.byType(MealsCatalogPage), findsOneWidget);
        expect(find.byKey(_fab), findsOneWidget);
      });

      testWidgets('import_z_ai_prekryje_fab_2026_10_13', (tester) async {
        await tester.pumpWidget(_shell(const MealsCatalogPage()));
        await _pumpPar(tester, 5);
        await tester.tap(find.byKey(const Key('t2c_katalog_menu')));
        await _pumpPar(tester);
        await tester.tap(find.byKey(const Key('t2c_menu_import')));
        await _pumpPar(tester);
        expect(find.byType(MealCatalogImportPage), findsOneWidget);
        expect(find.byKey(_fab), findsNothing, reason: 'FAB přes import');
      });
    });

    test('vsechny_podstranky_katalogu_jdou_pres_celou_obrazovku_2026_10_13',
        () {
      // Detail jídla a hledání potravin se z katalogu otevírají stejně
      // (detail potřebuje data a služby fotek ⇒ hlídáme zdrojem).
      final katalog = File(
        'lib/presentation/pages/meals_catalog/meals_catalog_page.dart',
      ).readAsStringSync();
      expect(katalog.contains('Navigator.push<'), isFalse);
      expect(
        katalog,
        contains('otevritPresCelouObrazovku<void>(\n'
            '                            context,\n'
            '                            (_) => FoodDetailPage('),
      );
      expect(
        katalog,
        contains('otevritPresCelouObrazovku<dynamic>(\n'
            '      context,\n'
            '      (_) => const FoodSearchPage(),'),
      );
      final asistent = File(
        'lib/presentation/pages/meals_catalog/asistent_page.dart',
      ).readAsStringSync();
      expect(asistent.contains('Navigator.push<'), isFalse);
      final quickAdd = File(
        'lib/presentation/pages/quick_add/quick_add_page.dart',
      ).readAsStringSync();
      expect(quickAdd.contains('Navigator.push<'), isFalse);
      final shell = File(
        'lib/presentation/widgets/main_scaffold.dart',
      ).readAsStringSync();
      expect(shell, contains('fabMimoKlavesnici(context, _Fab('));
    });
  });

  // ─────────────────────────────────────────────────────── U6-2 logo ──
  group('U6-2 logo ChatGPT nezkreslené', () {
    testWidgets('logo_v_uvitacim_okne_je_ctverec_32_2026_10_13',
        (tester) async {
      final siwc = _FakeSiwc()
        ..nastaveni = const SiwcNastaveniAsistenta(
          webSearch: 'nevime',
          uvitaniZobrazeno: false,
        );
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                key: const Key('ukazat'),
                onPressed: () => ukazatUvitaniJednou(context, siwc),
                child: const Text('X'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.byKey(const Key('ukazat')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_uvitani')), findsOneWidget);
      final platno = find.descendant(
        of: find.byType(ChatGptLogo),
        matching: find.byType(CustomPaint),
      );
      expect(platno, findsOneWidget);
      expect(tester.getSize(platno), const Size(32, 32));
      expect(tester.takeException(), isNull);
      await tester.tap(find.byKey(const Key('u5_uvitani_ok')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_uvitani')), findsNothing);
    });

    test('painter_meritko_stejne_v_obou_osach_a_na_stred_2026_10_13', () {
      final canvas = _ZaznamCanvas();
      ChatGptLogoPainter(const Color(0xFF000000))
          .paint(canvas, const Size(64, 32));
      const s = 32 / kChatGptLogoViewBox;
      expect(canvas.meritka, hasLength(1));
      expect(canvas.meritka.single.dx, closeTo(s, 1e-9));
      expect(canvas.meritka.single.dy, closeTo(s, 1e-9));
      // vycentrované: (64 − 32) / 2 = 16 vodorovně, 0 svisle
      final posun = canvas.posuny.fold(Offset.zero, (a, b) => a + b);
      expect(posun.dx, closeTo(16, 1e-9));
      expect(posun.dy, closeTo(0, 1e-9));
    });
  });
}
