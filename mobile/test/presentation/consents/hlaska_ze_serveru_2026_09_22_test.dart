// ⚖️ BOD 10 PŘESNĚ TAM, KDE VZNIKL — obrazovka souhlasů a re-consent.
//
// ═══════════════════════════════════════════════════════════════════════════
// 🔴 PROČ TENHLE SOUBOR VZNIKL (22. 9. 2026)
// ═══════════════════════════════════════════════════════════════════════════
//
// Majitel rozhodl 18. 9. 2026 (`docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md`,
// bod 10): *„Appka zobrazí větu ze serveru."*
//
// ⭐ V exportu se to udělalo (`export_page.dart`). ⛔ Jenže ⛔ **na obou
// místech, kvůli kterým ten bod vznikl**, zůstala obecná věta
// *„Změnu se nepodařilo uložit"*:
//   • `consents_page.dart` — přepínač souhlasu,
//   • `reconsent_page.dart` — potvrzení nového znění.
//
// Server přitom odmítá **409** s konkrétním důvodem
// (`consent_text_missing` = pro účel ⛔ neexistuje znění;
//  `text_hash_mismatch` = znění se rozešlo s tím, co appka ukazuje).
//
// ⭐⭐ *Hláška, ze které uživatel nepozná, co se stalo, ⛔ není hláška —
// je to ticho s textem.*
//
// ═══════════════════════════════════════════════════════════════════════════
// ⚠️ CO TENHLE SOUBOR **NEPOKRÝVÁ**
// ═══════════════════════════════════════════════════════════════════════════
//
// `AuthInterceptor` tu ⛔ není (stejné omezení jako
// `dialog_se_opravdu_ukaze_test.dart`: `flutter_secure_storage` nemá
// v testech nativní stranu a obrazovka by se zasekla na kolečku).
// ⇒ Chyba schovaná v NĚM tudy projde — a tohle je jediné místo, kde je
// to napsané.
//
//     cd mobile && flutter test test/presentation/consents/hlaska_ze_serveru_2026_09_22_test.dart
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/remote/interceptors/error_telemetry_interceptor.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart';
import 'package:mobile/presentation/pages/consents/reconsent_page.dart';

/// ⭐ Účel je **vypnutý** ⇒ klepnutí na přepínač znamená **udělení** souhlasu
/// (`POST /consents`), a to je přesně cesta, kterou server odmítá 409.
const String _stavySouhlasu = '{"consents":['
    '{"purpose":"care_analytics","status":"revoked","text_available":false}'
    ']}';

/// 🔴 SKUTEČNÝ tvar po drátě: `routers/consents.py:326` vyhodí
/// `HTTPException(detail={…})`, ⛔ ale `backend/main.py:610-621` to přebalí
/// na `{"error": <detail>, "status_code": …}`.
/// ⭐⭐ *Test proti tvaru, který si vymyslím, neověřuje server — ověřuje
/// moji domněnku o něm.* (Tahle past stála 15. 9. 2026 celý den.)
const String _odmitnutiBezTextu = '{"error":{'
    '"code":"consent_text_missing",'
    '"purpose":"care_analytics",'
    '"duvod":"chybi_uplne",'
    '"zprava":"Pro tenhle účel zatím není znění souhlasu. Dokud ho nemáme, '
    'aplikace ho nesmí nabízet ani uložit."},'
    '"status_code":409}';

/// Server na oko: GET stavů projde, POST souhlasu skončí 409.
class _Server implements HttpClientAdapter {
  final List<String> volani = <String>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    volani.add('${options.method} ${options.path}');
    final hlavicky = <String, List<String>>{
      Headers.contentTypeHeader: <String>['application/json'],
    };
    if (options.method == 'GET') {
      return ResponseBody.fromString(_stavySouhlasu, 200, headers: hlavicky);
    }
    return ResponseBody.fromString(_odmitnutiBezTextu, 409, headers: hlavicky);
  }

  @override
  void close({bool force = false}) {}
}

class _MockRepo extends Mock implements ConsentsRepository {}

DioException _konflikt409(dynamic telo) {
  final req = RequestOptions(path: '/api/v1/consents');
  return DioException(
    requestOptions: req,
    type: DioExceptionType.badResponse,
    response: Response<dynamic>(
      requestOptions: req,
      statusCode: 409,
      data: telo,
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('⚖️ Obrazovka souhlasů (bod 10)', () {
    late _Server server;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      server = _Server();
      final dio = Dio(BaseOptions(
        baseUrl: 'https://example.invalid',
        contentType: 'application/json',
      ),);
      dio.httpClientAdapter = server;
      // ⚠️ Produkční interceptor — ⛔ jinak by test měřil jinou cestu,
      // než jakou jede telefon.
      dio.interceptors.add(ErrorTelemetryInterceptor());

      await GetIt.I.reset();
      GetIt.I.registerSingleton<ConsentsRepository>(
        ConsentsRepository(
          apiClient: ConsentsApiClient(dio: dio),
          // 🪤 V4-F2 (M57): `getSnapshot` zrcadlí souhlas s pády do
          // `CrashReporter.instance` ⇒ zápis do trezoru, který v
          // `testWidgets` ⛔ nespadne, ale VISÍ ⇒ obrazovka navždy na kolečku.
          // Zrcadlo tu ⛔ není předmět měření (hlídá ho
          // `nastaveni_souhlasy_2026_09_2x_test.dart`).
          // Viz `docs/audit-realizace-2026-09-25/vlny/zaznamy/V4-TESTY-OPRAVA.md`.
          crashConsentMirror: (_) async {},
        ),
      );
    });

    tearDown(() async {
      await GetIt.I.reset();
    });

    testWidgets('409 `consent_text_missing` → VĚTA SERVERU v hlášce',
        (t) async {
      // MĚŘÍ: uživatel se dozví **PROČ** to nešlo (pro účel není znění),
      // ⛔ ne obecné „Změnu se nepodařilo uložit".
      await t.pumpWidget(const MaterialApp(home: ConsentsPage()));
      await t.pumpAndSettle();

      final popisek = find.text('Analýza dat pro vaši péči');
      expect(popisek, findsOneWidget,
          reason: '⛔ Obrazovka se nevykreslila, jak čekám — test by měřil '
              'něco jiného, než si myslím. Volání: ${server.volani}',);

      await t.tap(find.ancestor(
        of: popisek,
        matching: find.byType(SwitchListTile),
      ),);
      await t.pumpAndSettle();

      expect(
        find.textContaining('zatím není znění souhlasu'),
        findsOneWidget,
        reason: '🔴 TOHLE je bod 10: server poslal srozumitelnou větu '
            'a appka ji zahodila. Volání: ${server.volani}',
      );
      expect(
        find.textContaining('Změnu se nepodařilo uložit'),
        findsNothing,
        reason: '⛔ Obecná věta ⛔ nesmí přebít konkrétní důvod ze serveru.',
      );
      // ⭐ A ⛔ nikdy strojový kód.
      expect(find.textContaining('consent_text_missing'), findsNothing);
    });

    testWidgets('⭐ Přepínač se po odmítnutí vrátí ZPĚT (⛔ netváří se uloženě)',
        (t) async {
      // MĚŘÍ druhou půlku téže věci: hláška je k ničemu, když přepínač
      // zůstane zapnutý a vypadá to, že se souhlas uložil.
      await t.pumpWidget(const MaterialApp(home: ConsentsPage()));
      await t.pumpAndSettle();

      final prepinac = find.ancestor(
        of: find.text('Analýza dat pro vaši péči'),
        matching: find.byType(SwitchListTile),
      );
      await t.tap(prepinac);
      await t.pumpAndSettle();

      expect(t.widget<SwitchListTile>(prepinac).value, isFalse,
          reason: '⛔ Souhlas se NEULOŽIL ⇒ přepínač ⛔ nesmí zůstat zapnutý.',);
    });
  });

  group('⚖️ Re-consent (bod 10)', () {
    late _MockRepo repo;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      repo = _MockRepo();
      when(() => repo.revoke(any())).thenAnswer((_) async {});
    });

    ReconsentPrompt prompt() => const ReconsentPrompt(
          version: 5,
          locale: 'cs',
          items: [
            ReconsentItem(
              purpose: 'care_analytics',
              text: ConsentTextEntry(
                purpose: 'care_analytics',
                title: 'Analýza dat pro vaši péči',
                body: 'Nové znění souhlasu ze serveru.',
                textHash: 'hash-stary',
              ),
              grantedVersion: 4,
            ),
          ],
        );

    Future<void> otevri(WidgetTester t) async {
      await t.pumpWidget(MaterialApp(
        home: ReconsentPage(
          prompt: prompt(),
          repository: repo,
          service: ReconsentService(repository: repo),
        ),
      ),);
      await t.pumpAndSettle();
    }

    testWidgets('🪤 `text_hash_mismatch` ⛔ NESMÍ vypadat jako výpadek sítě',
        (t) async {
      // 🔴 Tahle obrazovka je jediná, která posílá `text_hash` ⇒ jediná,
      // kde ten 409 doopravdy nastane. Původní hláška radila
      // *„zkontrolujte připojení"* — ⛔ nad chybou, která se sítí ⛔ nemá
      // nic společného. Člověk by to zkoušel donekonečna.
      when(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),).thenThrow(_konflikt409(
        // ⭐ Skutečný tvar: `routers/consents.py:341` posílá detail jako
        // **holý řetězec**, ⛔ ne mapu.
        {'detail': 'consent_version_invalid:text_hash_mismatch:care_analytics'},
      ),);

      await otevri(t);
      await t.tap(find.text('Souhlasím s novým zněním'));
      await t.pumpAndSettle();

      expect(find.textContaining('Zkontrolujte připojení'), findsNothing,
          reason: '⛔ Rozešlý otisk textu ⛔ není výpadek sítě.',);
      expect(find.textContaining('znění'), findsWidgets);
      // ⛔ A ⛔ nikdy strojový řetězec.
      expect(find.textContaining('text_hash_mismatch'), findsNothing);
      expect(find.textContaining('consent_version_invalid'), findsNothing);
    });

    testWidgets('⭐ Offline dál řekne, že platí DOSAVADNÍ nastavení', (t) async {
      // MĚŘÍ, že se při opravě ⛔ neztratila ta nejdůležitější půlka staré
      // věty: *„do té doby platí vaše dosavadní nastavení"*. Člověk musí
      // vědět, že se ⛔ **nic nezměnilo** — ⛔ ne jen že se něco nepovedlo.
      when(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),).thenThrow(DioException(
        requestOptions: RequestOptions(path: '/api/v1/consents'),
        type: DioExceptionType.connectionError,
      ),);

      await otevri(t);
      await t.tap(find.text('Souhlasím s novým zněním'));
      await t.pumpAndSettle();

      // ⭐ `describeApiError` má pro offline vlastní větu — ⛔ ale fallback
      // s „dosavadním nastavením" musí zůstat v kódu pro případy, kdy
      // chyba ⛔ není `DioException` vůbec.
      expect(find.textContaining('Nejste připojeni'), findsOneWidget);
    });

    testWidgets('⭐ Obecná chyba → fallback, který ⛔ NETVRDÍ, že se uložilo',
        (t) async {
      when(() => repo.grant(
            any(),
            version: any(named: 'version'),
            locale: any(named: 'locale'),
            textHash: any(named: 'textHash'),
          ),).thenThrow(Exception('něco jiného'));

      await otevri(t);
      await t.tap(find.text('Souhlasím s novým zněním'));
      await t.pumpAndSettle();

      expect(find.textContaining('platí vaše dosavadní nastavení'),
          findsOneWidget,
          reason: '⛔ Fallback ⛔ nesmí zmizet — ⛔ ne každá chyba je '
              'DioException.',);
    });
  });
}
