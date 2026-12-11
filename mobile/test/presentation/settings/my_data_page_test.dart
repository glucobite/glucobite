// Práva subjektu údajů v aplikaci: EXPORT dat a SMAZÁNÍ účtu.
//
// PROČ TENHLE TEST EXISTUJE
// -------------------------
// Server obojí uměl a zásady ochrany dat to uživateli slibovaly, ale v appce
// na to nevedlo nic. Když se to teď přidalo, musí platit dvě protichůdné věci
// zároveň:
//
//   • EXPORT je bezpečný → jde spustit jedním klepnutím a uživatel VIDÍ, že se
//     něco děje (server ho staví synchronně, u dlouhé historie to trvá).
//   • SMAZÁNÍ je nevratné → NESMÍ jít spustit omylem. Test proto ověřuje, že
//     samotné klepnutí na položku nic nesmaže, že se nejdřív ukáže, CO se
//     ztratí (alarmy, historie), a že se odešle teprve po opsání slova SMAZAT
//     a zadání hesla (step-up, který vyžaduje i server).
//
// A nakonec: po úspěšném smazání musí appka uklidit lokální data a odhlásit —
// jinak by „smazaná" data zůstala ležet v telefonu.
//
//     cd mobile && flutter test test/presentation/settings/my_data_page_test.dart
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/data/remote/data_subject_api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/my_data_page.dart';

/// Falešný klient — zaznamenává, CO se poslalo na server (a jestli vůbec).
class FakeDataSubjectApi extends DataSubjectApiClient {
  FakeDataSubjectApi() : super(dio: Dio());

  int exportCalls = 0;
  String? lastExportFormat;
  int deleteCalls = 0;
  String? lastPassword;
  int deactivateCalls = 0;

  /// Když je nastavená, `deleteAccount` ji vyhodí (simulace 401/429).
  Object? deleteError;

  @override
  Future<DataExportFile> exportAll({
    String format = 'zip',
    void Function(int received, int total)? onProgress,
  }) async {
    exportCalls++;
    lastExportFormat = format;
    onProgress?.call(1024, 2048);
    return const DataExportFile(bytes: [1, 2, 3], fileName: 'export.zip');
  }

  @override
  Future<void> deactivateAccount() async {
    deactivateCalls++;
  }

  @override
  Future<AccountDeleteResult> deleteAccount({required String password}) async {
    deleteCalls++;
    lastPassword = password;
    if (deleteError != null) throw deleteError!;
    return const AccountDeleteResult(totalRows: 42, filesDeleted: 3);
  }
}

/// Falešný AuthRepository — zajímá nás jen, jestli se po výmazu uklidilo.
class FakeAuthRepository implements AuthRepository {
  int purgeCalls = 0;
  int forceLogoutCalls = 0;

  @override
  Future<void> purgeLocalAccountData() async => purgeCalls++;

  @override
  Future<void> forceLogout() async => forceLogoutCalls++;

  @override
  Future<void> logout() async {}

  @override
  Future<void> login({required String email, required String password}) async {}

  @override
  Future<bool> tryAutoLogin() async => false;

  @override
  Future<bool> get isAuthenticated async => true;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late FakeDataSubjectApi api;
  late FakeAuthRepository auth;
  late String currentRoute;

  setUp(() async {
    api = FakeDataSubjectApi();
    auth = FakeAuthRepository();
    currentRoute = '/my-data';
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<DataSubjectApiClient>(api);
    GetIt.instance.registerSingleton<AuthRepository>(auth);
  });

  tearDown(() async => GetIt.instance.reset());

  Future<void> pumpPage(WidgetTester tester) async {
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
    router.routerDelegate.addListener(() {
      currentRoute =
          router.routerDelegate.currentConfiguration.uri.toString();
    });
    // 23. 9. 2026: obrazovka je převedená na `l10n` ⇒ test musí dodat
    // delegáty a ZÁMĚRNĚ češtinu — tenhle soubor hlídá KONKRÉTNÍ českou
    // formulaci varování („nenávratně", „DEAKTIVACI"), ⛔ ne jen klíče.
    await tester.pumpWidget(
      MaterialApp.router(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    );
    await tester.pumpAndSettle();
  }

  // ═══════════════════════════════════════════════════════════ EXPORT

  testWidgets('export je na jedno klepnutí a ukáže průběh', (tester) async {
    await pumpPage(tester);

    await tester.tap(find.byKey(const Key('my_data_export_zip')));
    // ⚠️ NE `pumpAndSettle`: dokud export běží, točí se indikátor (nekonečná
    // animace) a zápis souboru/sdílení jde přes platformní kanály, které
    // v testu nedoběhnou. Zajímá nás start operace a viditelný průběh.
    await tester.pump();

    // Uživatel VIDÍ, že se něco děje — ne zamrzlá obrazovka.
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(find.textContaining('Stahuji'), findsOneWidget);

    // Export je bezpečná operace — bez potvrzování a bez hesla.
    expect(api.exportCalls, 1);
    expect(api.lastExportFormat, 'zip');
    expect(api.deleteCalls, 0);
  });

  // ══════════════════════════════════════════════════════════ SMAZÁNÍ

  testWidgets('klepnutí na „smazat účet" samo o sobě NIC nesmaže',
      (tester) async {
    await pumpPage(tester);

    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await tester.pumpAndSettle();

    // Ukáže se VAROVÁNÍ, ne akce.
    expect(find.byKey(const Key('delete_warning_dialog')), findsOneWidget);
    expect(api.deleteCalls, 0);

    // A dá se z něj bez následků odejít.
    await tester.tap(find.text('Zrušit'));
    await tester.pumpAndSettle();
    expect(api.deleteCalls, 0);
    expect(auth.purgeCalls, 0);
  });

  testWidgets('varování jmenuje, co se ztratí — alarmy i historie',
      (tester) async {
    await pumpPage(tester);
    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await tester.pumpAndSettle();

    // ⛔ U diabetika to není „účet". Musí být napsané, o co přijde.
    expect(find.textContaining('alarmy'), findsWidgets);
    expect(find.textContaining('Glykémie'), findsWidgets);
    expect(find.textContaining('nenávratně'), findsWidgets);
    // A nabídne vratnou alternativu + export předem.
    expect(find.textContaining('DEAKTIVACI'), findsWidgets);
    expect(find.textContaining('vyexportujte'), findsWidgets);
  });

  testWidgets('bez opsaného slova a hesla nejde smazání odeslat',
      (tester) async {
    await pumpPage(tester);
    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('delete_warning_continue')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('delete_confirm_dialog')), findsOneWidget);

    // a) prázdné → tlačítko neaktivní
    final submit = tester.widget<TextButton>(
      find.byKey(const Key('delete_confirm_submit')),
    );
    expect(submit.onPressed, isNull);

    // b) jen slovo (bez hesla) → pořád neaktivní
    await tester.enterText(
      find.byKey(const Key('delete_confirm_word_field')),
      kDeleteConfirmWord,
    );
    await tester.pumpAndSettle();
    expect(
      tester
          .widget<TextButton>(find.byKey(const Key('delete_confirm_submit')))
          .onPressed,
      isNull,
    );

    // c) špatné slovo + heslo → pořád neaktivní
    await tester.enterText(
      find.byKey(const Key('delete_confirm_word_field')),
      'smazat prosim',
    );
    await tester.enterText(
      find.byKey(const Key('delete_confirm_password_field')),
      'tajneheslo',
    );
    await tester.pumpAndSettle();
    expect(
      tester
          .widget<TextButton>(find.byKey(const Key('delete_confirm_submit')))
          .onPressed,
      isNull,
    );

    // Ani jedna z variant nesměla nic poslat na server.
    expect(api.deleteCalls, 0);
  });

  testWidgets('po opsání slova + hesle se smaže, uklidí a odhlásí',
      (tester) async {
    await pumpPage(tester);
    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('delete_warning_continue')));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const Key('delete_confirm_word_field')),
      kDeleteConfirmWord,
    );
    await tester.enterText(
      find.byKey(const Key('delete_confirm_password_field')),
      'tajneheslo',
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('delete_confirm_submit')));
    await tester.pumpAndSettle();

    // 1) server dostal heslo (step-up)
    expect(api.deleteCalls, 1);
    expect(api.lastPassword, 'tajneheslo');
    // 2) lokální data uklizená (DB, tokeny, fotky, CGM creds)
    expect(auth.purgeCalls, 1);
    // 3) uživatel je odhlášený na přihlašovací obrazovce
    expect(currentRoute, '/login');
  });

  testWidgets('špatné heslo: účet zůstává a uživatel to pozná',
      (tester) async {
    api.deleteError = DioException(
      requestOptions: RequestOptions(path: '/api/v1/account'),
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/account'),
        statusCode: 401,
      ),
    );
    await pumpPage(tester);
    await tester.tap(find.byKey(const Key('my_data_delete_account')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('delete_warning_continue')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('delete_confirm_word_field')),
      kDeleteConfirmWord,
    );
    await tester.enterText(
      find.byKey(const Key('delete_confirm_password_field')),
      'spatne',
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('delete_confirm_submit')));
    await tester.pumpAndSettle();

    // ⛔ nic se neuklidilo, uživatel zůstal přihlášený
    expect(auth.purgeCalls, 0);
    expect(currentRoute, '/my-data');
    expect(find.textContaining('NEBYL smazán'), findsOneWidget);
  });
}
