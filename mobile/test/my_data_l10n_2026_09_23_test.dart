/// ════════════════════════════════════════════════════════════════════════
/// 🌍 „Moje data a účet" — texty už ⛔ NEJSOU natvrdo česky (23. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// `my_data_page.dart` měla všechny texty zadrátované v kódu. Je to přitom
/// obrazovka s NEVRATNOU operací (smazání účtu) — cizojazyčnému testerovi by
/// se ukázalo varování, kterému nerozumí, a přesto by po něm chtělo opsat
/// slovo a zadat heslo. ⛔ To je horší než chybějící překlad.
///
/// Texty jsou nově v `app_{cs,en,sk}.arb` pod prefixem `myData…`.
///
/// CO SE HLÍDÁ
///   A. Všechny tři jazyky mají KAŽDÝ klíč vyplněný a ⛔ žádný nezůstal
///      v češtině tam, kde má být překlad (kontroluje se přes hotové
///      `AppLocalizations`, ⛔ ne přes soubory).
///   B. 🔒 [kDeleteConfirmWord] ⛔ NENÍ přeložené: je to KONTROLNÍ ŘETĚZEC
///      (porovnává se s ním vstup), ⛔ ne text. Ve všech jazycích se opisuje
///      totéž slovo a text ho ukazuje.
///   C. Obrazovka v `en` ⛔ neukáže ani jeden český text (dřív ukázala
///      všechny) a pořád drží třístupňovou pojistku proti omylu.
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `myDataDeleteWarningTitle` v `app_en.arb` ponechán česky → A, C.
///   * `kDeleteConfirmWord` nahrazen `l10n.…` → B.
///   * `Text('Moje data a účet')` vráceno natvrdo → C.
///
///     cd mobile && flutter test test/my_data_l10n_2026_09_23_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/data/remote/data_subject_api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/my_data_page.dart';

class TichyApi extends DataSubjectApiClient {
  TichyApi() : super(dio: Dio());

  @override
  Future<DataExportFile> exportAll({
    String format = 'zip',
    void Function(int received, int total)? onProgress,
  }) async =>
      const DataExportFile(bytes: [1], fileName: 'export.zip');

  @override
  Future<void> deactivateAccount() async {}

  @override
  Future<AccountDeleteResult> deleteAccount({required String password}) async =>
      const AccountDeleteResult(totalRows: 1, filesDeleted: 0);
}

class TichyAuth implements AuthRepository {
  @override
  Future<void> purgeLocalAccountData() async {}
  @override
  Future<void> forceLogout() async {}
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

  setUp(() async {
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<DataSubjectApiClient>(TichyApi());
    GetIt.instance.registerSingleton<AuthRepository>(TichyAuth());
  });

  tearDown(() async => GetIt.instance.reset());

  // ─────────────────────────── A + B: samotné texty ───────────────────────

  group('A — trojice jazyků je úplná', () {
    /// Vybrané texty obrazovky — po jednom z každé skupiny (nadpisy, dlaždice,
    /// průběh, chyby, varování, potvrzení).
    List<String> texty(AppLocalizations l) => [
          l.myDataTitle,
          l.myDataSectionExport,
          l.myDataExportZipTitle,
          l.myDataExportZipSubtitle,
          l.myDataExportJsonTitle,
          l.myDataExportJsonSubtitle,
          l.myDataExportNote,
          l.myDataQuarantineNote('3,4 MB'),
          l.myDataSectionAccount,
          l.myDataDeactivateTileTitle,
          l.myDataDeactivateTileSubtitle,
          l.myDataDeleteTileTitle,
          l.myDataDeleteTileSubtitle,
          l.myDataExportProgressBuilding,
          l.myDataExportProgressDownloading('1,0'),
          l.myDataExportProgressDownloadingOf('1,0', '2,0'),
          l.myDataExportShareSubject,
          l.myDataExportDone('3 kB'),
          l.myDataExportFailed('timeout'),
          l.myDataDeactivateDialogTitle,
          l.myDataDeactivateDialogBody,
          l.myDataDeactivateDialogConfirm,
          l.myDataDeactivateFailed('timeout'),
          l.myDataDeleteProgress,
          l.myDataDeleteDone(42, 3),
          l.myDataDeleteErrorWrongPassword,
          l.myDataDeleteErrorTooManyAttempts,
          l.myDataDeleteErrorMissingConfirmation,
          l.myDataDeleteErrorGeneric('timeout'),
          l.myDataErrorConnection,
          l.myDataDeleteWarningTitle,
          l.myDataDeleteWarningIntro,
          l.myDataDeleteWarningAlarmsTitle,
          l.myDataDeleteWarningAlarmsBody,
          l.myDataDeleteWarningHistoryTitle,
          l.myDataDeleteWarningHistoryBody,
          l.myDataDeleteWarningDoctorTitle,
          l.myDataDeleteWarningDoctorBody,
          l.myDataDeleteWarningLearnedTitle,
          l.myDataDeleteWarningLearnedBody,
          l.myDataDeleteWarningRecommendation,
          l.myDataDeleteWarningContinue,
          l.myDataDeleteConfirmTitle,
          l.myDataDeleteConfirmPrompt(kDeleteConfirmWord),
          l.myDataDeleteConfirmWordLabel(kDeleteConfirmWord),
          l.myDataDeleteConfirmPasswordLabel,
          l.myDataDeleteConfirmSubmit,
        ];

    for (final kod in ['cs', 'en', 'sk']) {
      test('$kod — žádný text není prázdný', () {
        final l = lookupAppLocalizations(Locale(kod));
        for (final t in texty(l)) {
          expect(t.trim(), isNotEmpty);
        }
      });
    }

    test('en ⛔ nekopíruje češtinu (kromě značky a kontrolního slova)', () {
      final cs = texty(lookupAppLocalizations(const Locale('cs')));
      final en = texty(lookupAppLocalizations(const Locale('en')));

      for (var i = 0; i < cs.length; i++) {
        expect(en[i], isNot(equals(cs[i])), reason: 'index $i zůstal česky');
      }
      // Nejtypičtější česká písmena v anglickém textu = zapomenutý překlad.
      expect(en.join(' '), isNot(matches(RegExp('[ěščřžýáíéůúňťď]'))));
    });

    test('sk je opravdu slovenština, ⛔ ne zkopírovaná čeština', () {
      final cs = lookupAppLocalizations(const Locale('cs'));
      final sk = lookupAppLocalizations(const Locale('sk'));

      // ⚠️ ZÁMĚRNĚ ⛔ NE „všechno se musí lišit": slovenština a čeština mají
      // spoustu slov shodných („Účet", „Vaše heslo") a vynucovat rozdíl by
      // nutilo psát nesmysly. Hlídají se věty, kde se jazyky prokazatelně
      // liší — když se v nich objeví čeština, je to zapomenutý překlad.
      expect(sk.myDataTitle, isNot(cs.myDataTitle));
      expect(sk.myDataExportZipTitle, isNot(cs.myDataExportZipTitle));
      expect(sk.myDataDeleteTileTitle, isNot(cs.myDataDeleteTileTitle));
      expect(sk.myDataDeleteWarningTitle, isNot(cs.myDataDeleteWarningTitle));
      expect(sk.myDataDeleteWarningIntro, isNot(cs.myDataDeleteWarningIntro));
      expect(sk.myDataDeleteConfirmSubmit, isNot(cs.myDataDeleteConfirmSubmit));
      expect(sk.myDataDeleteErrorWrongPassword,
          isNot(cs.myDataDeleteErrorWrongPassword),);
    });
  });

  group('B — 🔒 kontrolní slovo se ⛔ NEPŘEKLÁDÁ', () {
    test('ve všech jazycích se opisuje totéž a text ho ukáže', () {
      expect(kDeleteConfirmWord, 'SMAZAT');

      for (final kod in ['cs', 'en', 'sk']) {
        final l = lookupAppLocalizations(Locale(kod));
        expect(l.myDataDeleteConfirmPrompt(kDeleteConfirmWord),
            contains(kDeleteConfirmWord),
            reason: '$kod: uživatel musí vidět, CO má opsat',);
        expect(l.myDataDeleteConfirmWordLabel(kDeleteConfirmWord),
            contains(kDeleteConfirmWord),);
      }
    });
  });

  // ─────────────────────── C: obrazovka v cizím jazyce ────────────────────

  group('C — obrazovka v angličtině', () {
    late String currentRoute;

    Future<void> pumpPage(WidgetTester tester, String kod) async {
      currentRoute = '/my-data';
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
        currentRoute = router.routerDelegate.currentConfiguration.uri.toString();
      });
      await tester.pumpWidget(
        MaterialApp.router(
          locale: Locale(kod),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      );
      await tester.pumpAndSettle();
    }

    testWidgets('nadpisy a dlaždice jsou anglicky, ⛔ ne česky',
        (tester) async {
      await pumpPage(tester, 'en');
      final en = lookupAppLocalizations(const Locale('en'));
      final cs = lookupAppLocalizations(const Locale('cs'));

      expect(find.text(en.myDataTitle), findsOneWidget);
      expect(find.text(en.myDataExportZipTitle), findsOneWidget);
      expect(find.text(en.myDataDeleteTileTitle), findsOneWidget);

      expect(find.text(cs.myDataTitle), findsNothing);
      expect(find.text(cs.myDataDeleteTileTitle), findsNothing);
      expect(currentRoute, '/my-data');
    });

    testWidgets('varování před smazáním je anglicky a pojistka drží dál',
        (tester) async {
      await pumpPage(tester, 'en');
      final en = lookupAppLocalizations(const Locale('en'));

      await tester.tap(find.byKey(const Key('my_data_delete_account')));
      await tester.pumpAndSettle();

      expect(find.text(en.myDataDeleteWarningTitle), findsOneWidget);
      // 🪤 `_Bullet` sází „• $title" ⇒ `find.text` by netrefilo.
      expect(find.textContaining(en.myDataDeleteWarningAlarmsTitle), findsWidgets,
          reason: '⛔ i anglicky musí být napsané, že přestanou alarmy',);

      await tester.tap(find.byKey(const Key('delete_warning_continue')));
      await tester.pumpAndSettle();

      // ⛔ Jazyk ⛔ NESMÍ oslabit třístupňovou pojistku: bez opsaného slova
      // (které je ve všech jazycích stejné) je tlačítko pořád neaktivní.
      expect(find.byKey(const Key('delete_confirm_dialog')), findsOneWidget);
      expect(
        tester
            .widget<TextButton>(find.byKey(const Key('delete_confirm_submit')))
            .onPressed,
        isNull,
      );

      await tester.enterText(
        find.byKey(const Key('delete_confirm_word_field')),
        kDeleteConfirmWord,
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
        isNotNull,
        reason: 'stejné slovo funguje i v angličtině',
      );
    });
  });
}
