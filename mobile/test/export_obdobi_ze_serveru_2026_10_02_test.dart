/// ════════════════════════════════════════════════════════════════════════
/// B31.4 (2. 10. 2026, M-155) — OBDOBÍ V DIALOGU PŘED REPORTEM ZE SERVERU
///
/// PROČ TENHLE TEST EXISTUJE
/// Dialog „📊 Report pokryje období" počítal data z kalendáře TELEFONU,
/// server ale okno reportu počítá ze ZÓNY V PROFILU. V jiné zóně (cesta)
/// se dialog a report rozcházely. Oprava: appka se ptá `GET /export/period`
/// (stejná funkce okna jako report) a jen když server neodpoví, použije datum
/// z telefonu — a ⛔ potichu to neudělá (DK11), řekne, že je orientační.
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE": před B31.4 funkce `reportPeriodText`
/// ani `fetchReportPeriodFailOpen` neexistovaly (test se nezkompiluje).
///
/// CO SE HLÍDÁ
///   1. Server vrátí období ⇒ dialog ukáže PŘESNĚ data ze serveru, i když
///      by kalendář telefonu dal jiný den.
///   2. Server neodpoví / vrátí nesmysl ⇒ datum z telefonu + věta
///      „orientačně podle data v telefonu".
///   3. Záložní výpočet je kalendářní (přes změnu času správně).
///   4. Fetch je fail-open: chyba sítě ⇒ `null`, ⛔ nevyhazuje.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/presentation/pages/export/export_page.dart';

void main() {
  test('obdobi_ze_serveru_ma_prednost_pred_telefonem_2026_10_02', () {
    // Telefon je v jiné zóně: u něj už je 2. 10., profil (Praha) je 1. 10.
    final text = reportPeriodText(
      server: {
        'days': 14,
        'timezone': 'Europe/Prague',
        'date_from': '2026-09-17',
        'date_to': '2026-09-30',
      },
      now: DateTime(2026, 10, 2, 1),
      days: 14,
    );
    expect(text, '17.09.2026 – 30.09.2026');
    expect(text.contains('orientačně'), isFalse);
  });

  test('bez_serveru_datum_z_telefonu_s_poznamkou_2026_10_02', () {
    final text = reportPeriodText(server: null, now: DateTime(2026, 10, 2, 9), days: 14);
    expect(text.startsWith('18.09.2026 – 01.10.2026'), isTrue);
    expect(text.contains('orientačně podle data v telefonu'), isTrue);
  });

  test('nesmyslna_odpoved_serveru_je_jako_zadna_2026_10_02', () {
    final text = reportPeriodText(
      server: {'date_from': 'xx', 'date_to': null},
      now: DateTime(2026, 10, 2, 9),
      days: 7,
    );
    expect(text.startsWith('25.09.2026 – 01.10.2026'), isTrue);
    expect(text.contains('orientačně'), isTrue);
  });

  test('zalozni_vypocet_kalendarni_pres_zmenu_casu_2026_10_02', () {
    // 27. 10. 2026 po změně času (25. 10.) — 14 dní zpět = 13. 10.
    final text = reportPeriodText(server: null, now: DateTime(2026, 10, 27, 0, 30), days: 14);
    expect(text.startsWith('13.10.2026 – 26.10.2026'), isTrue);
  });

  test('fetch_je_fail_open_pri_chybe_site_2026_10_02', () async {
    final dio = Dio();
    dio.interceptors.add(InterceptorsWrapper(
      onRequest: (o, h) => h.reject(DioException(requestOptions: o)),
    ),);
    expect(await fetchReportPeriodFailOpen(dio, days: 14), isNull);
  });

  test('fetch_vrati_obdobi_ze_serveru_2026_10_02', () async {
    final dio = Dio();
    String? path;
    Object? days;
    dio.interceptors.add(InterceptorsWrapper(
      onRequest: (o, h) {
        path = o.path;
        days = o.queryParameters['days'];
        h.resolve(Response<Map<String, dynamic>>(
          requestOptions: o,
          statusCode: 200,
          data: {'date_from': '2026-09-03', 'date_to': '2026-09-30'},
        ),);
      },
    ),);
    final res = await fetchReportPeriodFailOpen(dio, days: 28);
    expect(path, '/api/v1/export/period');
    expect(days, 28);
    expect(res?['date_from'], '2026-09-03');
  });
}
