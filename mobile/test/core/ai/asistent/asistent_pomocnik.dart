// 🤖 U5-6 (12. 10. 2026): podvrhy pro testy AI asistenta katalogu —
// falešné Responses API (`MockClient.streaming`, nahrané SSE streamy
// rozsekané na malé kousky) + přihlášený profil SIWC v trezoru v paměti.
//
// ⛔ Žádná síť: vše na api.openai.com / auth.openai.com odchytí MockClient.

import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';

import '../siwc/siwc_pomocnik.dart';

/// Přihlášený profil (access token `AT_TAJNY_0`, platný hodinu).
Future<void> ulozPrihlasenyProfil(
  TrezorVPameti trezor, {
  String? model,
  String webSearch = 'nevime',
}) =>
    SiwcUloziste(trezor: trezor).ulozit(
      SiwcProfil(
        extAgentHostId: 'urn:uuid:11111111-2222-4333-8444-555555555555',
        clientId: 'oaiapp_test123',
        sub: 'user-abc',
        email: 'pacient@example.com',
        accessToken: 'AT_TAJNY_0',
        refreshToken: 'RT_TAJNY_0',
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 1)),
        scopes: SiwcKonstanty.scopes,
        model: model,
        webSearch: webSearch,
      ),
    );

Map<String, dynamic> profilVTrezoru(TrezorVPameti t) =>
    jsonDecode(t.data[SiwcUloziste.klic]!) as Map<String, dynamic>;

/// Jedna událost SSE (`event:` + `data:` + prázdný řádek).
String sse(Map<String, Object?> j) =>
    'event: ${j['type']}\ndata: ${jsonEncode(j)}\n\n';

String completed({List<Object?> output = const <Object?>[]}) => sse({
      'type': 'response.completed',
      'response': {'id': 'resp_1', 'status': 'completed', 'output': output},
    });

/// Volání `navrhni_polozky` rozsekané do 3 delt (bez `.done` s argumenty
/// ⇒ test opravdu skládá delty), pak `response.completed`.
String streamFunkce(String argumenty, {String jmeno = 'navrhni_polozky'}) {
  final t = argumenty.length ~/ 3;
  final casti = <String>[
    argumenty.substring(0, t),
    argumenty.substring(t, 2 * t),
    argumenty.substring(2 * t),
  ];
  return sse({'type': 'response.created', 'response': {'id': 'resp_1'}}) +
      sse({
        'type': 'response.output_item.added',
        'output_index': 0,
        'item': {
          'type': 'function_call',
          'id': 'fc_1',
          'call_id': 'call_1',
          'name': jmeno,
          'arguments': '',
        },
      }) +
      [
        for (final c in casti)
          sse({
            'type': 'response.function_call_arguments.delta',
            'item_id': 'fc_1',
            'output_index': 0,
            'delta': c,
          }),
      ].join() +
      completed();
}

/// Odpověď textem (delty), pak `response.completed`.
String streamTextu(String text) {
  final p = text.length ~/ 2;
  return sse({
        'type': 'response.output_text.delta',
        'output_index': 0,
        'delta': text.substring(0, p),
      }) +
      sse({
        'type': 'response.output_text.delta',
        'output_index': 0,
        'delta': text.substring(p),
      }) +
      completed();
}

Map<String, Object?> polozka(
  String name, {
  num portion = 1,
  String unit = 'ks',
  num? grams = 43,
  num? carbs = 24.5,
  num? kcal = 125,
  num? protein = 4.0,
  num? fat = 1.3,
  num? fiber = 1.2,
}) =>
    {
      'name': name,
      'portion': portion,
      'unit': unit,
      'portion_grams': grams,
      'carbs_g': carbs,
      'kcal': kcal,
      'protein_g': protein,
      'fat_g': fat,
      'fiber_g': fiber,
    };

String argumentyNavrhu(List<Map<String, Object?>> polozky, {String? pozn}) =>
    jsonEncode({'polozky': polozky, 'poznamka': pozn});

/// Bajty rozsekané po [velikost] — rozpůlí řádky i znaky UTF-8.
List<List<int>> rozsekat(String s, {int velikost = 7}) {
  final b = utf8.encode(s);
  return <List<int>>[
    for (var i = 0; i < b.length; i += velikost)
      b.sublist(i, i + velikost > b.length ? b.length : i + velikost),
  ];
}

/// Nastavená odpověď falešného Responses API.
class OdpovedApi {
  OdpovedApi.stream(String sse, {this.requestId = 'req_ok1'})
      : status = 200,
        telo = null,
        kousky = rozsekat(sse),
        proud = null;

  OdpovedApi.chyba(this.status, Object? json, {this.requestId = 'req_err1'})
      : telo = jsonEncode(json),
        kousky = null,
        proud = null;

  /// Nekonečný stream (zrušení / časový limit).
  OdpovedApi.visici(this.proud, {this.requestId = 'req_visi'})
      : status = 200,
        telo = null,
        kousky = null;

  final int status;
  final String? telo;
  final List<List<int>>? kousky;
  final Stream<List<int>>? proud;
  final String requestId;
}

/// Falešné api.openai.com (`/v1/models` + `/v1/responses`).
class FalesneResponses {
  final List<OdpovedApi> fronta = <OdpovedApi>[];
  final List<Map<String, dynamic>> tela = <Map<String, dynamic>>[];
  final List<String> autorizace = <String>[];
  int pocetModelu = 0;

  Map<String, Object?> modely = {
    'models': [
      {'slug': 'gpt-skryty-mini', 'visibility': 'hide'},
      {'slug': 'gpt-6.1-sol', 'display_name': 'GPT-6.1', 'visibility': 'list'},
      {'slug': 'gpt-6-mini', 'display_name': 'GPT-6 mini', 'visibility': 'list'},
    ],
  };

  MockClient klient() => MockClient.streaming((req, body) async {
        final url = req.url.toString();
        autorizace.add(req.headers['Authorization'] ?? '');
        if (url == AsistentKonstanty.modelsUrl) {
          pocetModelu++;
          return http.StreamedResponse(
            Stream<List<int>>.value(utf8.encode(jsonEncode(modely))),
            200,
          );
        }
        if (url == AsistentKonstanty.responsesUrl) {
          tela.add(jsonDecode(await body.bytesToString()) as Map<String, dynamic>);
          if (fronta.isEmpty) {
            return http.StreamedResponse(const Stream<List<int>>.empty(), 500);
          }
          final o = fronta.removeAt(0);
          final hlavicky = <String, String>{'x-request-id': o.requestId};
          if (o.telo != null) {
            return http.StreamedResponse(
              Stream<List<int>>.value(utf8.encode(o.telo!)),
              o.status,
              headers: hlavicky,
            );
          }
          return http.StreamedResponse(
            o.proud ?? Stream<List<int>>.fromIterable(o.kousky!),
            o.status,
            headers: {...hlavicky, 'content-type': 'text/event-stream'},
          );
        }
        return http.StreamedResponse(const Stream<List<int>>.empty(), 404);
      });
}
