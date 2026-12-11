/// ════════════════════════════════════════════════════════════════════════
/// 🟡 K-R5-14 N-3 (3. 11. 2026) — Léčba hypo: seznam se nevymění pod prstem.
///
/// PROČ: N5 (31. 10.) po doběhnutí refreshe katalogu překreslí dialog
/// položkami ze serveru, ⛔ jen když člověk ještě nic nevybral. Prst
/// PŘILOŽENÝ na tlačítko počtu („2") se ale nepočítal ⇒ refresh, který
/// dorazil mezi přiložením a puštěním, vyměnil vybranou položku a uložily
/// by se kusy JINÉ položky (jiné gramy), než člověk viděl.
///
/// Dnes spadne (seznam se vymění na „Glukózové tablety"), po opravě projde.
/// Bez dotyku se dialog překreslí dál (N5 beze změny).
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart';

import '../helpers/mock_sync_service.dart';

class _MockConnectivity extends Mock implements ConnectivityService {}

class _MockRescueApi extends Mock implements RescueItemsApiClient {}

Widget _lokalizovane(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

typedef _Odpoved = ({
  List<Map<String, dynamic>> items,
  List<Map<String, dynamic>> suggestions,
});

const _Odpoved _katalog = (
  items: <Map<String, dynamic>>[
    <String, dynamic>{
      'item_key': 'glucose_tablet',
      'name': 'Glukózové tablety',
      'unit_label': 'tableta',
      'grams_per_unit': 4,
      'carb_type': 'glucose',
      'is_default': true,
    },
  ],
  suggestions: <Map<String, dynamic>>[],
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _MockRescueApi api;
  late Completer<_Odpoved> odpoved;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = _MockRescueApi();
    odpoved = Completer<_Odpoved>();
    when(() => api.putAll(any())).thenAnswer(
      (_) async => const <Map<String, dynamic>>[],
    );
    when(api.list).thenAnswer((_) => odpoved.future);
    final connectivity = _MockConnectivity();
    when(() => connectivity.isOnline).thenReturn(false);
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);
    GetIt.instance.registerSingleton<AccountScope>(AccountScope());
    GetIt.instance.registerSingleton<ConnectivityService>(connectivity);
    GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
    GetIt.instance.registerSingleton<RescueCatalogService>(
      RescueCatalogService(api: api),
    );
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  Future<void> otevri(WidgetTester tester) async {
    await tester.pumpWidget(
      _lokalizovane(const Scaffold(body: RescueDialog(cgmValue: 3.2))),
    );
    await tester.pump();
    await tester.pump();
    expect(find.text('Kostky cukru'), findsOneWidget);
  }

  /// Refresh katalogu po `complete`: ⛔ `pumpAndSettle` (bez animace se
  /// vrátí hned a asynchronní práce služby by nedoběhla) ⇒ střídat skutečné
  /// čekání a pumpu s posunem času.
  Future<void> dorovnej(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 20)),
      );
      await tester.pump(const Duration(milliseconds: 200));
    }
  }

  testWidgets('prst_na_tlacitku_seznam_se_nevymeni_2026_11_03',
      (tester) async {
    await otevri(tester);
    // Prst přiložený na „2" (ještě nepuštěný).
    final prst = await tester.startGesture(
      tester.getCenter(find.widgetWithText(ElevatedButton, '2')),
    );
    await tester.pump();

    odpoved.complete(_katalog); // refresh dorazí právě teď
    await dorovnej(tester);

    expect(find.text('Kostky cukru'), findsOneWidget,
        reason: 'pod prstem se seznam nesmí vyměnit',
    );
    expect(find.text('Glukózové tablety'), findsNothing);
    await prst.cancel();
    await tester.pumpAndSettle();
  });

  testWidgets('bez_dotyku_se_dialog_prekresli_jako_driv_2026_11_03',
      (tester) async {
    await otevri(tester);
    odpoved.complete(_katalog);
    await dorovnej(tester);
    expect(find.text('Glukózové tablety'), findsOneWidget);
    expect(find.text('Kostky cukru'), findsNothing);
  });
}
