// 🔬 REPRODUKCE: ukáže se ten dialog na OPRAVDOVÉ obrazovce?
//
// PROČ
// ----
// 15. 9. 2026 se prokázalo tohle:
//   • server 409 `revoke_stops_data_collection` poslal (log, 6×),
//   • telefon měl nový kód (`app_version = 1.5.0+10`, `screen = consents`),
//   • tělo odpovědi bylo SPRÁVNÉ — appka si sama zapsala
//     `response_excerpt = keys: code,aktivni_integrace,zprava`,
//   • a dialog se přesto ⛔ neukázal; místo něj „Změnu se nepodařilo uložit".
//
// 🪤 Všechny dosavadní testy běžely pod úrovní obrazovky (klient, parsování).
// Tenhle jede přes **skutečnou `ConsentsPage`**, skutečné `Dio`
// a skutečnou odpověď serveru.
//
// ⚠️ CO TENHLE TEST **NEPOKRÝVÁ** (ať to nevypadá líp, než to je):
// `AuthInterceptor` (`QueuedInterceptor` — fronta + obnova tokenu) tu ⛔ není.
// 🪤 Zkoušel jsem ho 15. 9. doplnit: v testovacím prostředí se načtení
// obrazovky zasekne na kolečku, protože trezor (`flutter_secure_storage`)
// tam nemá nativní stranu. ⇒ Je to artefakt MĚŘIDLA, ⛔ ne nález.
// Dokud ho neumím postavit poctivě, ⭐ chyba schovaná v NĚM tudy projde —
// a tohle je jediné místo, kde je to napsané.
//
// ⭐⭐ PRAVIDLO: *Dokud to neumím vyrobit, neumím to opravit — a „už jsem to
// přečetl" ⛔ není reprodukce.*
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/remote/interceptors/error_telemetry_interceptor.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart';

const String _stavySouhlasu = '{"consents":['
    '{"purpose":"third_party_integrations","status":"granted"},'
    '{"purpose":"care_analytics","status":"granted"}'
    ']}';

// 🔴 SKUTECNY tvar po dratu (over eno 15. 9. 2026 cernou skrinkou).
// ⚠️ Router vyhazuje `HTTPException(detail={…})`, ALE globalni obsluzna
// rutina `backend/main.py:638` to prebali na `{"error": …}`.
// 🪤 Do 15. 9. tu stalo `{"detail": …}` — tvar, ktery jsem si VYMYSLEL.
// Testy byly zelene a appka 409 nepoznala.
// ⭐⭐ *Test proti tvaru, ktery si vymyslim, neoveruje server — overuje
// moji domnenku o nem.*
const String _odmitnuti409 = '{"error":{'
    '"code":"revoke_stops_data_collection",'
    '"aktivni_integrace":{"dexcom":1,"libre":0,"garmin":0,"oura":0},'
    '"zastavi_se":["Dexcom"],"nejiste":[],'
    '"zprava":"Odvoláním souhlasu se zastaví sběr dat."},'
    '"status_code":409}';

/// Server na oko — rozlišuje GET stavů od POST odvolání.
class _Server implements HttpClientAdapter {
  final List<String> volani = <String>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    volani.add('${options.method} ${options.path}');
    final jeOdvolani = options.path.contains('/revoke');
    if (!jeOdvolani) {
      return ResponseBody.fromString(
        _stavySouhlasu,
        200,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );
    }
    // Potvrzené odvolání projde, nepotvrzené narazí na 409.
    final telo = options.data;
    final potvrzeno =
        telo is Map && telo['potvrzuji_vypnuti_sberu'] == true;
    if (potvrzeno) {
      return ResponseBody.fromString(
        '{"purpose":"third_party_integrations","status":"revoked"}',
        200,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );
    }
    return ResponseBody.fromString(
      _odmitnuti409,
      409,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  late _Server server;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    server = _Server();
    final dio = Dio(BaseOptions(
      baseUrl: 'https://example.invalid',
      contentType: 'application/json',
    ),);
    dio.httpClientAdapter = server;
    // ⚠️ Produkcni interceptor. Bez nej by tenhle test merl JINOU cestu,
    // nez jakou jede telefon — a presne tim se 15. 9. minuly cil vsechny
    // predchozi testy.
    dio.interceptors.add(ErrorTelemetryInterceptor());

    await GetIt.I.reset();
    GetIt.I.registerSingleton<ConsentsRepository>(
      ConsentsRepository(
        apiClient: ConsentsApiClient(dio: dio),
        // 🪤 V4-F2 (M57): `getSnapshot` teď zrcadlí souhlas s pády do
        // `CrashReporter.instance` ⇒ zápis do trezoru. Ten v `testWidgets`
        // nemá nativní stranu a ⛔ nespadne, ale VISÍ ⇒ obrazovka navždy na
        // kolečku (stejná past jako `AuthInterceptor` výš). Zrcadlo tu ⛔ není
        // předmět měření — hlídá ho `nastaveni_souhlasy_2026_09_2x_test.dart`.
        // Viz `docs/audit-realizace-2026-09-25/vlny/zaznamy/V4-TESTY-OPRAVA.md`.
        crashConsentMirror: (_) async {},
      ),
    );
  });

  tearDown(() async {
    await GetIt.I.reset();
  });

  Future<void> otevriObrazovku(WidgetTester tester) async {
    await tester.pumpWidget(const MaterialApp(home: ConsentsPage()));
    await tester.pumpAndSettle();
  }

  /// Najde prepinac u integraci. ⚠️ MUSI se k nemu dorolovat — `ListView`
  /// stavi polozky lenive, takze ctvrta karta v testovacim okne jeste
  /// neexistuje. 🪤 Bez tohohle test hlasi „obrazovka se nevykreslila",
  /// coz je ⛔ chyba MERIDLA, ne appky.
  Future<Finder> prepinacIntegraci(WidgetTester tester) async {
    final popisek = find.text('Propojení s dalšími službami');
    await tester.scrollUntilVisible(popisek, 250);
    await tester.pumpAndSettle();
    return find.ancestor(of: popisek, matching: find.byType(SwitchListTile));
  }

  testWidgets('🔴 TA REPRODUKCE: vypnutí integrací ukáže dialog', (t) async {
    await otevriObrazovku(t);

    final prepinac = await prepinacIntegraci(t);
    expect(prepinac, findsOneWidget,
        reason: '⛔ Obrazovka se nevykreslila, jak čekám — test měří něco '
            'jiného, než si myslím.',);

    await t.tap(prepinac);
    await t.pumpAndSettle();

    expect(
      find.text('Odvoláním se zastaví sběr dat'),
      findsOneWidget,
      reason: '🔴🔴 TOHLE je ta chyba z 15. 9.: server 409 poslal, tělo bylo '
          'správné, a dialog se přesto neukázal. Volání na server: '
          '${server.volani}',
    );
    // ⭐ A musí v něm být KONKRÉTNÍ zdroj, ⛔ ne obecné „opravdu chcete?".
    expect(find.textContaining('Dexcom'), findsWidgets);
    // ⚠️ A ta nejdůležitější věta.
    expect(find.textContaining('noční alarmy'), findsOneWidget);
  });

  testWidgets('⭐ Zrušit = přepínač zpět a ⛔ ŽÁDNÁ chybová hláška', (t) async {
    await otevriObrazovku(t);
    final prepinac = await prepinacIntegraci(t);
    await t.tap(prepinac);
    await t.pumpAndSettle();

    await t.tap(find.widgetWithText(TextButton, 'Zrušit'));
    await t.pumpAndSettle();

    expect(find.byType(SnackBar), findsNothing,
        reason: '⛔ Zrušení NENÍ chyba. Chybová hláška po „Zrušit" je lež.',);
    final s = t.widget<SwitchListTile>(prepinac);
    expect(s.value, isTrue, reason: '⛔ Přepínač se měl vrátit zpět.');
    // ⛔ Potvrzení se NESMĚLO odeslat.
    expect(
      server.volani.where((v) => v.contains('/revoke')).length,
      1,
      reason: '🔴 Po „Zrušit" ⛔ nesmí odejít druhý požadavek.',
    );
  });

  testWidgets('✅ Potvrzení odešle příznak a odvolání projde', (t) async {
    await otevriObrazovku(t);
    final prepinac = await prepinacIntegraci(t);
    await t.tap(prepinac);
    await t.pumpAndSettle();

    await t.tap(find.widgetWithText(TextButton, 'Odvolat a zastavit sběr'));
    await t.pumpAndSettle();

    expect(
      server.volani.where((v) => v.contains('/revoke')).length,
      2,
      reason: '⛔ Po potvrzení musí odejít druhý požadavek s příznakem.',
    );
    expect(find.byType(SnackBar), findsNothing,
        reason: '⛔ Povedené odvolání ⛔ není chyba.',);
    final s = t.widget<SwitchListTile>(prepinac);
    expect(s.value, isFalse);
  });
}
