// 🗑️ Smazání účtu — upozornění + možnost exportu (majitel 28. 10. 2026:
// „mazani uctu bez exportu ok -> ale dat tam upozorneni ze se to deje
// a moznost aby si lidi data vyexportovali").
//
// „DNES SPADNE → PO OPRAVĚ PROJDE" (stav 3cb24358):
//   * varování (KROK 1) jmenovalo jen alarmy / historii / podklady / učení —
//     ⛔ neodeslané záznamy, ⛔ odloženou frontu Syai ani počty, ⛔ žádné
//     tlačítko exportu (jen odkaz „na předchozí obrazovce");
//   * neodeslané záznamy TOHOTO účtu se před smazáním nezmínily vůbec
//     (nabídka O-3 d jen pro karanténu / frontu Syai);
//   * když čtení počtů selhalo, nabídka se potichu přeskočila (⛔ „nevíme").
//
//     .\scripts\gb.ps1 mobil
import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/data_subject_api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/my_data_page.dart';

import 'my_data_page_test.dart' show FakeAuthRepository, FakeDataSubjectApi;

const _server = 'https://a.glucobite.example';

/// Databáze, ze které nejde přečíst počet neodeslaných ani karanténa.
class _PadajiciDb extends AppDatabase {
  _PadajiciDb() : super.forTesting(NativeDatabase.memory());

  @override
  Future<PocetNeodeslanych> pocetNeodeslanych({
    SharedPreferences? prefs,
    Directory? syaiSlozka,
  }) async =>
      throw StateError('disk I/O error');

  @override
  Future<List<Map<String, Object?>>> radkyKaranteny() async =>
      throw StateError('disk I/O error');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late FakeDataSubjectApi api;
  late Directory syai;
  late AppDatabase db;
  final ted = DateTime.now().toUtc();

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      AccountScope.prefKeyActiveAccountUserId: 1,
      ServerConfigKlice.activeAccountServer: _server,
    });
    ServerConfig.nastavProTest(_server);
    api = FakeDataSubjectApi();
    syai = Directory.systemTemp.createTempSync('smazani_uctu_syai_');
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<DataSubjectApiClient>(api);
    GetIt.instance.registerSingleton<AuthRepository>(FakeAuthRepository());
  });

  tearDown(() async {
    SyaiNastaveni.slozkaZnamaProTest = null;
    ServerConfig.nastavProTest(null);
    await GetIt.instance.reset();
    await db.close();
    if (syai.existsSync()) syai.deleteSync(recursive: true);
  });

  /// Odložená fronta Syai `zachrana_<n>_fronta…` se [kolik] měřeními.
  void zachrana(String n, int kolik) {
    final b = StringBuffer();
    for (var i = 0; i < kolik; i++) {
      b.writeln(jsonEncode(<String, Object?>{
        'date': ted
            .subtract(Duration(minutes: 30 + 5 * i))
            .millisecondsSinceEpoch,
        'sgv': 100 + i,
        'odesilatel': null,
        'podpis_sha256': 'ab',
        'prijato': 10 + i,
      },),);
    }
    File('${syai.path}/${SyaiKlice.predponaZachrany}${n}_'
            '${SyaiKlice.souborFronta}')
        .writeAsStringSync(b.toString());
  }

  /// Nechá doběhnout skutečné I/O (soubory, DB) a překreslí.
  ///
  /// 🧪 N10 kolo 2 (31. 10. 2026): s [az] čeká, dokud se widget neukáže
  /// (nejvýš ~3 s skutečného času). Dřív pevných ~180 ms — při zatíženém
  /// běhu celé sady (paralelní testy) skutečné I/O souhrnu před smazáním
  /// (DB + soubory fronty Syai + karanténa) občas nestihlo ⇒ dialog ještě
  /// nebyl ⇒ náhodný pád. ⛔ Očekávání beze změny — jen se počká na I/O.
  Future<void> dobehni(WidgetTester tester, {Finder? az}) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 30)),
      );
      await tester.pump(const Duration(milliseconds: 50));
    }
    if (az == null) return;
    for (var i = 0; i < 100 && az.evaluate().isEmpty; i++) {
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 30)),
      );
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Future<void> otevri(WidgetTester tester) async {
    final router = GoRouter(
      initialLocation: '/my-data',
      routes: [
        GoRoute(path: '/my-data', builder: (_, __) => const MyDataPage()),
        GoRoute(
          path: '/login',
          builder: (_, __) => const Scaffold(body: Text('LOGIN')),
        ),
      ],
    );
    await tester.pumpWidget(
      MaterialApp.router(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    );
    await dobehni(tester);
  }

  String text(WidgetTester tester, String klic) =>
      tester.widget<Text>(find.byKey(Key(klic))).data ?? '';

  testWidgets(
      'smazani_uctu_varovani_ukaze_pocty_export_i_frontu_syai_a_smaze_jen_vyjmenovane_2026_10_28',
      (tester) async {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    GetIt.instance.registerSingleton<AppDatabase>(db);
    SyaiNastaveni.slozkaZnamaProTest = syai;
    await tester.runAsync(() async {
      await db.into(db.insulinDosesTable).insert(
            InsulinDosesTableCompanion.insert(
              localUuid: 'dv-1',
              userId: 1,
              amount: 4.5,
              insulinType: 'rapid',
              insulinName: 'Fiasp',
              timestamp: ted.subtract(const Duration(hours: 2)),
              source: 'manual',
              idempotencyKey: 'dv-klic-1',
              syncStatus: const Value('pending'),
              createdAtLocal: ted,
              updatedAtLocal: ted,
            ),
          );
    });
    zachrana('1', 2);

    await otevri(tester);
    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await dobehni(tester, az: find.byKey(const ValueKey('smazani-karantena')));
    // O-3 (d): fronta Syai ⇒ nejdřív nabídka uložení; „Pokračovat" dál.
    expect(find.byKey(const ValueKey('smazani-karantena')), findsOneWidget);
    await tester.tap(
      find.byKey(const ValueKey('smazani-karantena-pokracovat')),
    );
    await dobehni(tester, az: find.byKey(const Key('delete_warning_dialog')));

    // ⭐ Varování: co je jen v telefonu, s počty.
    expect(find.byKey(const Key('delete_warning_dialog')), findsOneWidget);
    expect(text(tester, 'delete_warning_local_neodeslane'), contains('1 dávka'));
    expect(
      text(tester, 'delete_warning_local_syai'),
      contains('počet hodnot: 2'),
    );
    // ⭐ RUN8 B2 (majitel 5. 11. 2026 „B2 a“): ⛔ „smažou se“ — appka po
    // smazání účtu nabídne kopii, nebo smazání PO POTVRZENÍ.
    expect(text(tester, 'delete_warning_local_syai'), contains('nabídne'));
    expect(
      text(tester, 'delete_warning_irreversible'),
      contains('nejde vrátit'),
    );
    // ⭐ Export PŘED potvrzením: ZIP ze serveru + neodeslané (M5).
    expect(find.byKey(const Key('delete_warning_export_zip')), findsOneWidget);
    expect(
      find.byKey(const Key('delete_warning_export_unsent')),
      findsOneWidget,
    );

    // Export neodeslaných = existující dialog M5, pak zpět na varování.
    await tester.ensureVisible(
      find.byKey(const Key('delete_warning_export_unsent')),
    );
    await tester.tap(find.byKey(const Key('delete_warning_export_unsent')));
    await dobehni(tester);
    expect(
      find.byKey(const ValueKey('smazani-export-neodeslanych')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('export-co')), findsOneWidget);
    expect(find.byKey(const ValueKey('export-uvolnit')), findsNothing,
        reason: '⛔ před smazáním účtu nic z telefonu neuvolňovat',);
    await tester.tap(find.text('Zavřít'));
    await dobehni(tester, az: find.byKey(const Key('delete_warning_dialog')));
    expect(find.byKey(const Key('delete_warning_dialog')), findsOneWidget);
    expect(api.deleteCalls, 0);

    // Fronta, která přibude AŽ po varování (RUN8 B2: i ta se nabídne).
    zachrana('9', 1);

    // „Pokračovat" bez exportu → opsat slovo + heslo → smazat.
    await tester.tap(find.byKey(const Key('delete_warning_continue')));
    await dobehni(tester);
    await tester.enterText(
      find.byKey(const Key('delete_confirm_word_field')),
      kDeleteConfirmWord,
    );
    await tester.enterText(
      find.byKey(const Key('delete_confirm_password_field')),
      'tajneheslo',
    );
    await tester.pump();
    await tester.tap(find.byKey(const Key('delete_confirm_submit')));
    await dobehni(tester);

    expect(api.deleteCalls, 1);
    // ⭐ RUN8 B2: po smazání účtu ⛔ nic samo — nabídka „Uložit kopii /
    // Nechat v telefonu / Smazat…“; „Nechat“ ⇒ obě fronty zůstávají.
    await dobehni(tester, az: find.byKey(const ValueKey('po-smazani-zbytek')));
    expect(find.byKey(const ValueKey('po-smazani-zbytek')), findsOneWidget);
    expect(SyaiNastaveni.seznamZachranySync(syai), hasLength(2),
        reason: '⛔ smazání bez ptaní',);
    await tester.tap(find.byKey(const ValueKey('po-smazani-nechat')));
    await dobehni(tester);
    expect(SyaiNastaveni.seznamZachranySync(syai), hasLength(2));
  });

  testWidgets('smazani_uctu_selhani_poctu_rekne_nevime_2026_10_28',
      (tester) async {
    db = _PadajiciDb();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    SyaiNastaveni.slozkaZnamaProTest = null; // složka Syai neznámá

    await otevri(tester);
    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await dobehni(tester, az: find.byKey(const Key('delete_warning_dialog')));

    // ⛔ tiché nic: varování se ukáže a řekne „nevíme".
    expect(find.byKey(const Key('delete_warning_dialog')), findsOneWidget);
    expect(text(tester, 'delete_warning_local_neodeslane'), contains('nevíme'));
    expect(text(tester, 'delete_warning_local_karantena'), contains('nevíme'));
    expect(text(tester, 'delete_warning_local_syai'), contains('nevíme'));
    expect(
      find.byKey(const Key('delete_warning_export_unsent')),
      findsOneWidget,
      reason: 'nevíme ⇒ uložení pro jistotu nabídnout',
    );

    // Uložení neodeslaných nejde ⇒ dialog to řekne (⛔ tiché nic).
    await tester.ensureVisible(
      find.byKey(const Key('delete_warning_export_unsent')),
    );
    await tester.tap(find.byKey(const Key('delete_warning_export_unsent')));
    await dobehni(tester, az: find.byKey(const ValueKey('export-zprava')));
    expect(find.byKey(const ValueKey('export-zprava')), findsOneWidget);
    expect(find.textContaining('uložit nejde'), findsOneWidget);
    expect(api.deleteCalls, 0);
  });
}
