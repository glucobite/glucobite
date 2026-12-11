/// ════════════════════════════════════════════════════════════════════════
/// T2-C / T1-34 (29. 9. 2026) — obrazovka „Import z AI": soubor ⇒ náhled
/// (zaškrtávátka, duplicity, odmítnuté, žlutá varování) ⇒ `dry_run` ⇒
/// import ⇒ souhrn po položkách; offline ⛔ nic; export.
///
/// „Dnes spadne": obrazovka ani klient importu před T2-C neexistují.
///
///     cd mobile && flutter test test/presentation/katalog_import_stranka_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/json_file_picker.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart';

class _FakePicker implements VyberSouboruJson {
  _FakePicker(this.soubor, {this.chyba});

  final VybranySoubor? soubor;
  final ChybaVyberuSouboru? chyba;

  @override
  Future<VybranySoubor?> vybrat() async {
    if (chyba != null) throw chyba!;
    return soubor;
  }
}

/// Fake serveru: zaznamená volání a odpoví podle [odpovez].
class _FakeApi extends MealCatalogApiClient {
  _FakeApi(this.odpovez) : super(dio: Dio());

  final List<VysledekPolozky> Function(
    Map<String, Object?> soubor,
    bool dryRun,
    List<int> doplnit,
  ) odpovez;

  final volani = <({bool dryRun, int polozek, List<int> doplnit})>[];

  @override
  Future<VysledekImportu> importovat(
    Map<String, Object?> soubor, {
    required bool dryRun,
    List<int> doplnit = const [],
    String zdroj = kZdrojImportu, // U5-2: nový volitelný parametr
  }) async {
    final items = soubor['items']! as List;
    volani.add((dryRun: dryRun, polozek: items.length, doplnit: doplnit));
    return VysledekImportu(
      dryRun: dryRun,
      polozky: odpovez(soubor, dryRun, doplnit),
    );
  }
}

List<VysledekPolozky> vseVytvoreno(
  Map<String, Object?> soubor,
  bool dryRun,
  List<int> doplnit,
) {
  final items = soubor['items']! as List;
  return [
    for (var i = 0; i < items.length; i++)
      VysledekPolozky(
        index: i,
        stav: doplnit.contains(i) ? 'filled' : 'created',
        nazev: (items[i] as Map)['name'] as String,
      ),
  ];
}

VybranySoubor souborZ(Object doc, {String nazev = 'katalog.json'}) =>
    VybranySoubor(
      nazev: nazev,
      bajty: Uint8List.fromList(utf8.encode(jsonEncode(doc))),
    );

final Map<String, Object?> kSoubor = {
  'format': 'glucobite-meal-catalog',
  'version': 1,
  'items': [
    {'name': 'Rohlík', 'portion': 1, 'unit': 'ks', 'carbs_g': 24.5},
    {'name': 'Knedlík', 'portion': 1, 'unit': 'ks', 'carbs_g': 20},
    {'name': '<script>x</script>', 'portion': 1, 'unit': 'ks'},
    {
      'name': 'Rýže',
      'portion': 100,
      'unit': 'g',
      'carbs_g': 28,
      'protein_g': 2.7,
      'fat_g': 0.3,
      'kcal': 400,
    },
  ],
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<void> pumpStranku(
    WidgetTester tester, {
    required VyberSouboruJson picker,
    required MealCatalogApiClient api,
    bool online = true,
    List<String> vTelefonu = const ['Knedlík'],
    void Function()? poImportu,
  }) async {
    tester.view.physicalSize = const Size(1200, 3000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: MealCatalogImportPage(
          // Nový stav pro každé pumpnutí (jinak by chyba z minula zůstala).
          key: UniqueKey(),
          api: api,
          vyberSouboru: picker,
          jidlaVTelefonu: () async =>
              (vsechna: vTelefonu, bezServeru: const <String>[]),
          jeOnline: () => online,
          poImportu: () async => poImportu?.call(),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> vybrat(WidgetTester tester) async {
    await tester.tap(find.byKey(const Key('t2c_vybrat_soubor')));
    await tester.pumpAndSettle();
  }

  testWidgets('⭐ náhled: nové zaškrtnuté, duplicita ne, odmítnuté s důvodem, '
      'žluté varování', (tester) async {
    final api = _FakeApi(vseVytvoreno);
    await pumpStranku(tester, picker: _FakePicker(souborZ(kSoubor)), api: api);
    await vybrat(tester);

    expect(find.byKey(const Key('t2c_import_nahled')), findsOneWidget);
    CheckboxListTile radek(int i) =>
        tester.widget<CheckboxListTile>(find.byKey(Key('t2c_radek_$i')));
    expect(radek(0).value, isTrue);
    expect(radek(1).value, isFalse, reason: 'duplicita: výchozí přeskočit');
    expect(radek(1).onChanged, isNotNull, reason: 'jde zaškrtnout = doplnit');
    expect(radek(2).value, isFalse);
    expect(radek(2).onChanged, isNull, reason: 'odmítnutou nejde vybrat');
    expect(radek(3).value, isTrue);
    expect(find.byKey(const Key('t2c_duplicita_1')), findsOneWidget);
    expect(find.byKey(const Key('t2c_odmitnuto_2')), findsOneWidget);
    // ⛔ HTML se nikdy nevykreslí — jen jako prostý text.
    expect(find.text('<script>x</script>'), findsOneWidget);
    // Žluté varování: ks bez gramů u Rohlíku, kcal nesedí u Rýže.
    expect(find.byKey(const Key('t2c_varovani_0_ks_bez_gramu')), findsOneWidget);
    expect(find.byKey(const Key('t2c_varovani_3_kcal_nesedi')), findsOneWidget);
    expect(api.volani, isEmpty, reason: 'náhled je jen v telefonu');
  });

  testWidgets('⭐ import: nejdřív dry_run, pak ostře; zaškrtnutá duplicita = '
      'doplnit; souhrn po položkách; pak sync', (tester) async {
    final api = _FakeApi(vseVytvoreno);
    var sync = 0;
    await pumpStranku(
      tester,
      picker: _FakePicker(souborZ(kSoubor)),
      api: api,
      poImportu: () => sync++,
    );
    await vybrat(tester);
    await tester.tap(find.byKey(const Key('t2c_radek_1'))); // Knedlík: doplnit
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('t2c_importovat')));
    await tester.pumpAndSettle();

    expect(api.volani.map((v) => v.dryRun), [true, false]);
    expect(api.volani.first.polozek, 3, reason: 'Rohlík, Knedlík, Rýže');
    expect(api.volani.last.doplnit, [1]);
    expect(find.byKey(const Key('t2c_import_souhrn')), findsOneWidget);
    // Souhrn má řádek pro KAŽDOU položku souboru (i odmítnutou).
    for (var i = 0; i < 4; i++) {
      expect(find.byKey(Key('t2c_souhrn_$i')), findsOneWidget);
    }
    expect(sync, 1);
  });

  testWidgets('⭐ server by položku odmítl ⇒ zeptá se; „Zpět" ⇒ nic se '
      'nezapíše', (tester) async {
    final api = _FakeApi((soubor, dryRun, doplnit) {
      final v = vseVytvoreno(soubor, dryRun, doplnit);
      return [
        v.first,
        for (final x in v.skip(1))
          VysledekPolozky(
            index: x.index,
            stav: 'rejected',
            nazev: x.nazev,
            kodDuvodu: 'carbs_over_user_limit',
          ),
      ];
    });
    await pumpStranku(tester, picker: _FakePicker(souborZ(kSoubor)), api: api);
    await vybrat(tester);
    await tester.tap(find.byKey(const Key('t2c_importovat')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('t2c_kontrola_serverem')), findsOneWidget);
    await tester.tap(find.text('Zpět').last);
    await tester.pumpAndSettle();
    expect(api.volani.map((v) => v.dryRun), [true], reason: '⛔ žádný zápis');
    expect(find.byKey(const Key('t2c_import_nahled')), findsOneWidget);
  });

  testWidgets('⭐ offline ⇒ import nejde, ⛔ žádný požadavek', (tester) async {
    final api = _FakeApi(vseVytvoreno);
    await pumpStranku(
      tester,
      picker: _FakePicker(souborZ(kSoubor)),
      api: api,
      online: false,
    );
    await vybrat(tester);
    await tester.tap(find.byKey(const Key('t2c_importovat')));
    await tester.pumpAndSettle();
    expect(api.volani, isEmpty);
    expect(find.byKey(const Key('t2c_import_nahled')), findsOneWidget);
    expect(find.textContaining('Bez připojení'), findsOneWidget);
  });

  testWidgets('soubor bez .json / zlý JSON / 501 položek ⇒ hláška, ⛔ náhled '
      'se neukáže', (tester) async {
    final api = _FakeApi(vseVytvoreno);
    await pumpStranku(
      tester,
      picker: _FakePicker(souborZ(kSoubor, nazev: 'katalog.txt')),
      api: api,
    );
    await vybrat(tester);
    expect(find.byKey(const Key('t2c_chyba_souboru')), findsOneWidget);
    expect(find.byKey(const Key('t2c_import_nahled')), findsNothing);

    await pumpStranku(
      tester,
      picker: _FakePicker(
        VybranySoubor(
          nazev: 'a.json',
          bajty: Uint8List.fromList(utf8.encode('{nejde')),
        ),
      ),
      api: api,
    );
    await vybrat(tester);
    expect(find.byKey(const Key('t2c_chyba_souboru')), findsOneWidget);

    await pumpStranku(
      tester,
      picker: _FakePicker(
        souborZ({
          ...kSoubor,
          'items': List.filled(
            501,
            {'name': 'X y', 'portion': 1, 'unit': 'ks'},
          ),
        }),
      ),
      api: api,
    );
    await vybrat(tester);
    expect(find.textContaining('501'), findsOneWidget);
    expect(api.volani, isEmpty);
  });

  testWidgets('výběr souboru v buildu chybí ⇒ nabídne schránku, ⛔ nepadá',
      (tester) async {
    await pumpStranku(
      tester,
      picker: _FakePicker(
        null,
        chyba: const ChybaVyberuSouboru('unavailable'),
      ),
      api: _FakeApi(vseVytvoreno),
    );
    await vybrat(tester);
    expect(find.textContaining('Vložit ze schránky'), findsWidgets);
    expect(find.byKey(const Key('t2c_import_uvod')), findsOneWidget);
  });

  test('⭐ export: klient vrátí formát v1 jako JSON text', () async {
    final dio = Dio()
      ..interceptors.add(
        InterceptorsWrapper(
          onRequest: (o, h) => h.resolve(
            Response<Object?>(
              requestOptions: o,
              statusCode: 200,
              data: <String, dynamic>{
                'format': 'glucobite-meal-catalog',
                'version': 1,
                'exported_at': '2026-09-29T20:00:00Z',
                'items': <dynamic>[],
              },
            ),
          ),
        ),
      );
    final text = await MealCatalogApiClient(dio: dio).exportovat();
    final doc = jsonDecode(text) as Map<String, dynamic>;
    expect(doc['format'], kFormatKatalogu);
    expect(overitObalku(doc), isEmpty);
  });

  test('⭐ import klient: dry_run + fill_empty v query, chyba 422 ⇒ kód '
      'serveru', () async {
    final zaznam = <RequestOptions>[];
    final dio = Dio()
      ..interceptors.add(
        InterceptorsWrapper(
          onRequest: (o, h) {
            zaznam.add(o);
            if (o.queryParameters['dry_run'] == 'false') {
              return h.reject(
                DioException(
                  requestOptions: o,
                  type: DioExceptionType.badResponse,
                  response: Response<Object?>(
                    requestOptions: o,
                    statusCode: 422,
                    data: <String, dynamic>{
                      'error': 'too_many_items',
                      'message': '…',
                      'status_code': 422,
                    },
                  ),
                ),
              );
            }
            return h.resolve(
              Response<Object?>(
                requestOptions: o,
                statusCode: 200,
                data: <String, dynamic>{
                  'dry_run': true,
                  'summary': <String, dynamic>{},
                  'items': [
                    {'index': 0, 'name': 'Rohlík', 'status': 'created'},
                  ],
                },
              ),
            );
          },
        ),
      );
    final api = MealCatalogApiClient(dio: dio);
    final soubor = {
      'format': kFormatKatalogu,
      'version': 1,
      'items': <Object?>[],
    };
    final v = await api.importovat(soubor, dryRun: true, doplnit: [0, 3]);
    expect(v.polozky.single.stav, 'created');
    expect(zaznam.single.path, MealCatalogApiClient.importPath);
    expect(zaznam.single.queryParameters['fill_empty'], [0, 3]);
    await expectLater(
      api.importovat(soubor, dryRun: false),
      throwsA(
        isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', 'too_many_items'),
      ),
    );
  });
}
