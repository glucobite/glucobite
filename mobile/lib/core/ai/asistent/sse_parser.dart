import 'dart:convert';

import 'package:flutter/foundation.dart';

/// 🤖 U5-6 (12. 10. 2026): jedna událost Server-Sent Events.
@immutable
class SseUdalost {
  const SseUdalost({required this.data, this.event});

  /// Řádek `event:` (u Responses API typ události), může chybět.
  final String? event;

  /// Spojené řádky `data:` (víc řádků spojených `\n`).
  final String data;

  /// ⛔ Bez obsahu (může nést text modelu).
  @override
  String toString() => 'SseUdalost(${event ?? '-'})';
}

/// 🤖 U5-6: bajty streamu → události SSE (návrh U5 §2.5).
///
/// * bajty → `utf8.decoder` (znak rozpůlený mezi bloky se složí správně),
/// * → `LineSplitter` (řádek rozpůlený mezi bloky, `\n` i `\r\n`),
/// * událost končí prázdným řádkem; `event:` + `data:` (víc `data:` spojit
///   `\n`); komentáře (`:`), `id:` a `retry:` se ignorují,
/// * `data: [DONE]` se ignoruje,
/// * nedokončená událost na konci streamu (bez prázdného řádku) se ⛔
///   zahodí — podle specifikace SSE; „spojení se přerušilo" pak pozná
///   volající podle chybějícího `response.completed`.
///
/// Neplatné UTF-8 ⇒ chyba streamu (`FormatException`).
Stream<SseUdalost> parsovatSse(Stream<List<int>> bajty) async* {
  String? event;
  final data = <String>[];
  await for (final radek
      in bajty.transform(utf8.decoder).transform(const LineSplitter())) {
    if (radek.isEmpty) {
      if (data.isNotEmpty) {
        final spojeno = data.join('\n');
        if (spojeno.trim() != '[DONE]') {
          yield SseUdalost(event: event, data: spojeno);
        }
      }
      event = null;
      data.clear();
      continue;
    }
    if (radek.startsWith(':')) continue;
    final dvojtecka = radek.indexOf(':');
    final pole = dvojtecka < 0 ? radek : radek.substring(0, dvojtecka);
    var hodnota = dvojtecka < 0 ? '' : radek.substring(dvojtecka + 1);
    if (hodnota.startsWith(' ')) hodnota = hodnota.substring(1);
    switch (pole) {
      case 'event':
        event = hodnota;
      case 'data':
        data.add(hodnota);
      default:
        // `id`, `retry` a neznámá pole — nepotřebujeme.
        break;
    }
  }
}
