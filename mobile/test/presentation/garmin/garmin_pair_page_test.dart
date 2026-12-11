import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/remote/garmin_pair_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/garmin/garmin_pair_page.dart';

/// Obrazovka „Připojit hodinky" po OTOČENÍ směru párování (2026-08-27)
/// a po ROZDĚLENÍ claimu na `/pair-lookup` + `/pair-confirm` (druhá vlna).
///
/// Hlídá věci, které se tady NESMÍ pokazit:
///   1. pole formátuje kód na `XXXX-XXXX` a nepustí do sebe matoucí znaky,
///   2. ⭐ po úspěšném `/pair-lookup` se VŽDY ptá potvrzovacím dialogem
///      s modelem hodinek (jediná obrana proti podstrčenému kódu),
///   3. ⭐⛔ „Zrušit" v dialogu NESMÍ zavolat `/pair-confirm` — to je JÁDRO
///      celé opravy; předtím se párování dokončilo dřív, než se appka zeptala,
///   4. neznámý model se ukáže SYROVĚ, ne jako „neznámé zařízení",
///   5. 400 / 429 / offline skončí českou větou, ne strojovým `invalid_code`,
///      a 400 z confirmu má vlastní hlášku (kód vypršel během dialogu),
///   6. na obrazovce je napsaná pětiminutová platnost kódu,
///   7. odpojení zařízení varuje před následkem předem,
///   8. ⭐ návod přiznává, že aplikace do hodinek zatím není ke stažení
///      (2026-09-04 — jinak je párování mrtvá volba u každého, kdo nemá
///      sideload od vývojáře).
///
///     cd mobile && flutter test test/presentation/garmin/garmin_pair_page_test.dart
class MockGarminPairApi extends Mock implements GarminPairApiClient {}

/// Pevný start, ať jsou očekávané časy v testu doslovné.
final _t0 = DateTime(2026, 8, 27, 10);

/// Odpověď lookupu s modelem hodinek. `pairing_id` je neprůhledná spojka —
/// obrazovka ji jen přenese do confirmu.
GarminPairLookup _lookup([String? model = 'venusq2']) => GarminPairLookup(
      deviceModel: model,
      expiresInSeconds: 248,
      pairingId: '3f2a',
    );

/// `DioException` s daným stavovým kódem a tělem, jak ho vrací server.
DioException _http(int status, {Object? body, String? path}) {
  final options =
      RequestOptions(path: path ?? '/api/v1/garmin-ciq/pair-lookup');
  return DioException(
    requestOptions: options,
    type: DioExceptionType.badResponse,
    response: Response<dynamic>(
      statusCode: status,
      data: body,
      requestOptions: options,
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockGarminPairApi api;
  late DateTime now;

  setUp(() {
    api = MockGarminPairApi();
    now = _t0;
    // Seznam zařízení je prázdný — většina testů řeší kód, ne zařízení.
    when(() => api.listDevices())
        .thenAnswer((_) async => const <GarminDevice>[]);
    // Výchozí: potvrzení projde. Testy, které řeší chybu, si to přepíšou.
    when(() => api.confirmPairCode(any(), any())).thenAnswer(
      (_) async => const GarminPairConfirmation(deviceModel: 'venusq2'),
    );
  });

  Future<void> pumpPage(WidgetTester tester) async {
    // Obrazovka je delší než výchozí testovací plátno 800×600. Bez zvětšení
    // se spodní část (seznam zařízení) v ListView vůbec nepostaví a testy
    // padají na „widget nenalezen" místo na skutečné chybě.
    tester.view.physicalSize = const Size(1200, 2600);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    await tester.pumpWidget(
      MaterialApp(
        // R2 (APK 1.48.0): texty návodu jsou v .arb ⇒ česká lokalizace.
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: GarminPairPage(api: api, clock: () => now),
      ),
    );
    await tester.pump(); // dokonči `_loadDevices()`
  }

  /// Napiš kód do pole a klepni na „Spárovat".
  Future<void> enterAndSubmit(WidgetTester tester, String code) async {
    await tester.enterText(find.byType(TextField), code);
    await tester.pump();
    // Karta s návodem je nad polem — tlačítko může být pod okrajem obrazovky.
    await tester.ensureVisible(find.text('Spárovat'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Spárovat'));
    await tester.pump();
  }

  // ───────────────────────── vstupní pole ─────────────────────────

  testWidgets('pole doplní pomlčku a převede na velká písmena',
      (tester) async {
    await pumpPage(tester);

    await tester.enterText(find.byType(TextField), 'k7m4p2xq');
    await tester.pump();

    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      'K7M4-P2XQ',
    );
  });

  testWidgets('vložení kódu i s pomlčkou funguje (nesečtou se dvě)',
      (tester) async {
    await pumpPage(tester);

    await tester.enterText(find.byType(TextField), 'K7M4-P2XQ');
    await tester.pump();

    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      'K7M4-P2XQ',
    );
  });

  testWidgets('matoucí znaky (0 O 1 I L) se do pole vůbec nedostanou',
      (tester) async {
    await pumpPage(tester);

    // Abeceda serveru (`CODE_ALPHABET`) je nemá — v kódu nikdy nejsou,
    // takže není na co je „opravit"; pole je prostě nepřijme, bez hlášky.
    await tester.enterText(find.byType(TextField), 'K0O1ILM4P2XQ');
    await tester.pump();

    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      'KM4P-2XQ',
    );
  });

  testWidgets('neúplný kód se na server neposílá (rozpočet je 5 pokusů)',
      (tester) async {
    await pumpPage(tester);

    await tester.enterText(find.byType(TextField), 'K7M4');
    await tester.pump();

    // Tlačítko je zakázané → klepnutí nic nezavolá.
    await tester.tap(find.text('Spárovat'));
    await tester.pump();

    verifyNever(() => api.lookupPairCode(any()));
  });

  // ──────────────── ⭐ povinný potvrzovací krok ────────────────

  testWidgets('úspěšný lookup VŽDY ukáže potvrzovací dialog s modelem',
      (tester) async {
    when(() => api.lookupPairCode(any())).thenAnswer((_) async => _lookup());

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pumpAndSettle();

    // ⛔ Bez tohohle dialogu by šlo podstrčit kód z cizích hodinek.
    expect(find.text('Spárovat hodinky?'), findsOneWidget);
    expect(find.textContaining('Venu Sq 2'), findsOneWidget);
    expect(
      find.text(
        'Hodinky získají přístup k vašim údajům o glykémii a inzulinu.',
      ),
      findsOneWidget,
    );

    // Na drát jde očištěný osmiznakový tvar.
    verify(() => api.lookupPairCode('K7M4P2XQ')).called(1);
    // ⭐ Dokud uživatel neklepl, párování se NEDOKONČILO.
    verifyNever(() => api.confirmPairCode(any(), any()));

    // Potvrzení → teprve teď confirm, s `pairing_id` z lookupu beze změny.
    await tester.tap(find.widgetWithText(TextButton, 'Spárovat'));
    await tester.pumpAndSettle();

    verify(() => api.confirmPairCode('K7M4P2XQ', '3f2a')).called(1);
    expect(find.text('Spárovat hodinky?'), findsNothing);
    expect(find.textContaining('Venu Sq 2 — potvrzeno'), findsOneWidget);
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      '',
    );
  });

  testWidgets('neznámý model se ukáže SYROVĚ, ne jako „neznámé zařízení"',
      (tester) async {
    // Widget reálně posílá `partNumber` (Connect IQ marketingové jméno
    // nevystavuje), takže tohle je běžný, ne okrajový případ.
    // T1-25 (T2-A): číslo dílu Venu Sq 2 (006-B4115-00) má od 30. 9. název
    // ⇒ tady NEZNÁMÉ číslo dílu.
    when(() => api.lookupPairCode(any()))
        .thenAnswer((_) async => _lookup('006-B9999-00'));

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pumpAndSettle();

    expect(find.textContaining('006-B9999-00'), findsOneWidget);
    expect(find.textContaining('neznámé zařízení'), findsNothing);
  });

  testWidgets('chybějící model dialog nepřejde mlčky, ale varuje',
      (tester) async {
    when(() => api.lookupPairCode(any()))
        .thenAnswer((_) async => _lookup(null));

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pumpAndSettle();

    expect(find.text('Spárovat hodinky?'), findsOneWidget);
    expect(find.textContaining('hodinky model neuvedly'), findsOneWidget);
    expect(find.textContaining('nejde ověřit, čí jsou'), findsOneWidget);
  });

  // ══════════════════════════════════════════════════════════════════════
  //  ⭐⛔ JÁDRO CELÉ OPRAVY: „Zrušit" NESMÍ dokončit párování
  // ══════════════════════════════════════════════════════════════════════
  //
  // Se zrušeným `/pair-claim` se kód sváděl s účtem UŽ PŘI PRVNÍM VOLÁNÍ,
  // takže se obrazovka ptala až po dokončeném párování a „Zrušit" neodvolalo
  // nic — hodinky si token přes `/pair-poll` vyzvedly tak jako tak. Jediná
  // obrana proti podstrčenému kódu tím byla čistě kosmetická.
  //
  // ⛔ Kdyby tenhle test začal padat, znamená to, že se párování zase dokončuje
  //    bez souhlasu uživatele. NEOPRAVOVAT ho přepsáním očekávání.
  testWidgets('⭐ „Zrušit" v dialogu NEZAVOLÁ pair-confirm', (tester) async {
    when(() => api.lookupPairCode(any())).thenAnswer((_) async => _lookup());

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(TextButton, 'Zrušit'));
    await tester.pumpAndSettle();

    // ⭐ Tohle je ta pointa: na serveru se nic nesváže.
    verifyNever(() => api.confirmPairCode(any(), any()));
    // Lookup je read-only, takže proběhnout směl — a jen jednou.
    verify(() => api.lookupPairCode('K7M4P2XQ')).called(1);
  });

  testWidgets('zrušení řekne klidně, že se nic nestalo', (tester) async {
    when(() => api.lookupPairCode(any())).thenAnswer((_) async => _lookup());

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(TextButton, 'Zrušit'));
    await tester.pumpAndSettle();

    expect(
      find.text(
        'Párování jste zrušili. Kód se nepoužil a hodinky zůstávají '
        'nepřipojené.',
      ),
      findsOneWidget,
    );
    // ⛔ Regrese ze staré cesty: uživatel se NESMÍ posílat něco odpojovat,
    // když se na serveru nic nezměnilo.
    expect(find.textContaining('kód už server přijal'), findsNothing);
    expect(find.textContaining('odpojte je'), findsNothing);
    expect(find.textContaining('potvrzeno'), findsNothing);
    // Párovat jde hned znovu — obrazovka nezůstala zaseknutá v „Páruji…".
    expect(find.text('Spárovat'), findsOneWidget);
  });

  testWidgets('kód vypršelý mezi dialogem a potvrzením má vlastní hlášku',
      (tester) async {
    // Lookup prošel, takže kód před chvílí platil — uživatel jen dlouho četl
    // dialog. „Kód neplatí" by ho poslalo hledat překlep, který tam není.
    when(() => api.lookupPairCode(any())).thenAnswer((_) async => _lookup());
    when(() => api.confirmPairCode(any(), any())).thenThrow(
      _http(
        400,
        body: const <String, dynamic>{'detail': 'invalid_code'},
        path: '/api/v1/garmin-ciq/pair-confirm',
      ),
    );

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(TextButton, 'Spárovat'));
    await tester.pumpAndSettle();

    expect(
      find.text('Kód mezitím vypršel. Nechte si na hodinkách zobrazit nový.'),
      findsOneWidget,
    );
    // ⛔ Nepovedené potvrzení se NESMÍ tvářit jako úspěch.
    expect(find.textContaining('potvrzeno'), findsNothing);
    expect(find.textContaining('invalid_code'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  // ───────────────────────── chybové stavy ─────────────────────────

  testWidgets('400 invalid_code → česká věta, ne strojový kód', (tester) async {
    when(() => api.lookupPairCode(any())).thenThrow(
      _http(400, body: const <String, dynamic>{'detail': 'invalid_code'}),
    );

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pump();

    expect(
      find.text('Kód neplatí nebo vypršel. Nechte si na hodinkách zobrazit '
          'nový.'),
      findsOneWidget,
    );
    // ⚠️ Regrese, kterou to hlídá: `describeApiError` bere `detail` jako
    // hotovou větu, takže by uživatel jinak četl „invalid_code".
    expect(find.textContaining('invalid_code'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('429 → „Příliš mnoho pokusů" a obrazovka nespadne',
      (tester) async {
    when(() => api.lookupPairCode(any())).thenThrow(
      _http(429, body: const <String, dynamic>{'detail': 'too_many_attempts'}),
    );

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pump();

    expect(
      find.text('Příliš mnoho pokusů, zkuste to za chvíli.'),
      findsOneWidget,
    );
    // Fail-safe: stránka žije dál a jde to zkusit znovu.
    expect(find.text('Spárovat'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('offline se ukáže česky (ne DioException v UI)', (tester) async {
    when(() => api.lookupPairCode(any())).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/api/v1/garmin-ciq/pair-lookup'),
        type: DioExceptionType.connectionError,
      ),
    );

    await pumpPage(tester);
    await enterAndSubmit(tester, 'K7M4P2XQ');
    await tester.pump();

    expect(
      find.text(
        'Nejste připojeni k serveru. Zkontrolujte internet a zkuste to znovu.',
      ),
      findsOneWidget,
    );
  });

  // ───────────────────────────── návod ─────────────────────────────

  testWidgets('návod říká postup i pětiminutovou platnost', (tester) async {
    await pumpPage(tester);

    expect(
      // 🌐 R2 (APK 1.48.0): „widget GlucoBite", jako web i zbytek appky.
      find.text('Na hodinkách otevřete widget GlucoBite.'),
      findsOneWidget,
    );
    expect(
      find.text('Na displeji se zobrazí osmiznakový kód.'),
      findsOneWidget,
    );
    expect(find.textContaining('Opište ho sem'), findsOneWidget);
    // ⚠️ Nejčastější důvod neúspěšného párování — musí to tam být napsané.
    expect(find.textContaining('Kód platí 5 minut'), findsOneWidget);
    // 🌐 R2 (APK 1.48.0): dřív „aplikace / aplikaci GlucoBite" v hodinkách.
    expect(find.textContaining('aplikace GlucoBite'), findsNothing);
    expect(find.textContaining('aplikaci GlucoBite'), findsNothing);
    expect(find.textContaining('widget GlucoBite v hodinkách'), findsOneWidget);
  });

  // ⭐ 2026-09-04: poctivost k testerovi. Krok 1 říká „otevřete aplikaci
  // GlucoBite na hodinkách" — jenže tu aplikaci si dnes nikdo cizí nemá
  // odkud vzít (v obchodě Connect IQ NENÍ, beta je viditelná jen z účtu
  // vývojáře). Bez téhle věty vypadá párování jako funkce, kterou uživatel
  // má, a mlčky mu nefunguje. ⛔ Test smí zmizet až s publikací widgetu.
  testWidgets('⭐ návod přizná, že widget do hodinek nejde stáhnout',
      (tester) async {
    await pumpPage(tester);

    expect(
      find.textContaining('NENÍ v obchodě Connect IQ'),
      findsOneWidget,
    );
    // Musí padnout i to, že to není překážka pro zbytek appky — jinak by to
    // uživatel četl jako „aplikace mi nefunguje".
    expect(find.textContaining('funguje i bez'), findsOneWidget);
  });

  // ─────────────────────── spárovaná zařízení ───────────────────────

  testWidgets('odpojení zařízení se ptá a varuje před následkem',
      (tester) async {
    when(() => api.listDevices()).thenAnswer(
      (_) async => [
        GarminDevice(
          id: 7,
          deviceType: 'garmin_ciq',
          deviceModel: 'venusq2',
          lastSeenAt: now.subtract(const Duration(minutes: 4)),
        ),
      ],
    );
    when(() => api.revokeDevice(7)).thenAnswer((_) async {});

    await pumpPage(tester);

    // Seznam používá stejnou mapu názvů jako potvrzovací dialog.
    expect(find.text('Garmin Venu Sq 2'), findsOneWidget);
    // V4-C HUB03 (nález PLATI): `last_seen_at` se posouvá při každém
    // kontaktu hodinek, ne jen při odeslání dat ⇒ text „Naposledy se ozvalo"
    // (dřív „Naposledy poslalo data"). Viz `garminPosledniKontaktText`.
    expect(find.text('Naposledy se ozvalo před 4 min'), findsOneWidget);

    await tester.ensureVisible(find.text('Odpojit'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Odpojit'));
    await tester.pumpAndSettle();

    // ⚠️ Následek MUSÍ být v potvrzení, ne až v důsledku.
    expect(find.textContaining('přestanou posílat data'), findsOneWidget);

    // Po odpojení se seznam přenačte — teď už prázdný.
    when(() => api.listDevices())
        .thenAnswer((_) async => const <GarminDevice>[]);
    await tester.tap(find.widgetWithText(TextButton, 'Odpojit').last);
    await tester.pumpAndSettle();

    verify(() => api.revokeDevice(7)).called(1);
    expect(find.text('Zatím nejsou spárované žádné hodinky.'), findsOneWidget);
  });
}
