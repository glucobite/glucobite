/// ════════════════════════════════════════════════════════════════════════
/// U4-K (majitel 11. 10. 2026) — obrazovka „Import z AI": vložení odpovědi
/// chatu i s blokem ```json a textem okolo ⇒ náhled; položka „… (odhad)"
/// má žluté varování „Hodnoty jsou odhad AI — ověřte…" a ⛔ NEBLOKUJE
/// (zůstane zaškrtnutá).
///
/// „Dnes spadne" (HEAD před U4-K): text před blokem ⇒ `json_invalid`
/// (chyba souboru, žádný náhled); varování `odhad_ai` ani klíč
/// `t2cWarnAiEstimate` neexistovaly.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/meal_catalog_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart';

class _FakeApi extends MealCatalogApiClient {
  _FakeApi() : super(dio: Dio());

  int volani = 0;

  @override
  Future<VysledekImportu> importovat(
    Map<String, Object?> soubor, {
    required bool dryRun,
    List<int> doplnit = const [],
    String zdroj = kZdrojImportu, // U5-2: nový volitelný parametr
  }) async {
    volani++;
    return VysledekImportu(dryRun: dryRun, polozky: const []);
  }
}

final String _odpovedChatu = 'Tady je JSON pro GlucoBite:\n\n```json\n'
    '${jsonEncode({
      'format': 'glucobite-meal-catalog',
      'version': 1,
      'items': [
        {
          'name': 'Rohlík',
          'portion': 1,
          'unit': 'ks',
          'portion_grams': 43,
          'carbs_g': 24.5,
        },
        {
          'name': 'Guláš domácí (odhad)',
          'portion': 1,
          'unit': 'porce',
          'portion_grams': 300,
          'carbs_g': 20,
        },
      ],
    })}\n```\n\nU položek s (odhad) si hodnoty ověřte.';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
      '⭐ vlozena_odpoved_chatu_s_blokem_a_odhad_ma_zlute_varovani_2026_10_11',
      (tester) async {
    tester.view.physicalSize = const Size(1200, 3000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.getData') {
          return <String, Object?>{'text': _odpovedChatu};
        }
        return null;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemChannels.platform, null),
    );
    final api = _FakeApi();
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: MealCatalogImportPage(
          api: api,
          jidlaVTelefonu: () async =>
              (vsechna: const <String>[], bezServeru: const <String>[]),
          jeOnline: () => true,
          poImportu: () async {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('t2c_vlozit_schranka')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('t2c_chyba_souboru')), findsNothing);
    expect(find.byKey(const Key('t2c_import_nahled')), findsOneWidget);
    // Žluté varování jen u odhadu, vykání.
    expect(find.byKey(const Key('t2c_varovani_1_odhad_ai')), findsOneWidget);
    expect(find.byKey(const Key('t2c_varovani_0_odhad_ai')), findsNothing);
    final l10n = await AppLocalizations.delegate.load(const Locale('cs'));
    expect(find.text(l10n.t2cWarnAiEstimate), findsOneWidget);
    expect(l10n.t2cWarnAiEstimate, contains('ověřte'));
    // ⛔ Neblokuje: odhad je výchozí zaškrtnutý jako každá nová položka.
    final radek = tester.widget<CheckboxListTile>(
      find.byKey(const Key('t2c_radek_1')),
    );
    expect(radek.value, isTrue);
    expect(radek.onChanged, isNotNull);
    expect(api.volani, 0, reason: 'náhled je jen v telefonu');
  });
}
