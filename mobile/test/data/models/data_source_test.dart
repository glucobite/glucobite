// Model „Moje zdroje dat" — W-4 (audit 2026-09): `since` ≠ `last_data_at`
// + „paradox" `receiving_anyway` (zdroj vypnutý, ale data chodí).
//
// 🔴 Starší server pole `last_data_at` / `receiving_anyway` neposílá →
// `lastDataAt == null`, `receivingAnyway == false` a ⛔ nikdy výjimka ani
// dosazení náhrady.
//
//   cd mobile && flutter test test/data/models/data_source_test.dart
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/data_source.dart';

void main() {
  group('DataSource.fromJson — lastDataAt (W-4)', () {
    test('parsuje last_data_at odděleně od since', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'label': 'Garmin',
        'state': 'ok',
        'since': '2026-02-20T10:00:00Z',
        'last_data_at': '2026-09-09T08:05:00Z',
      });
      expect(ds.since, DateTime.utc(2026, 2, 20, 10).toLocal());
      expect(ds.lastDataAt, DateTime.utc(2026, 9, 9, 8, 5).toLocal());
      expect(ds.lastDataAt, isNot(equals(ds.since)));
    });

    test('⛔ chybějící last_data_at ⇒ null, NE since, NE výjimka', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'label': 'Garmin',
        'state': 'ok',
        'since': '2026-02-20T10:00:00Z',
      });
      expect(ds.since, isNotNull);
      expect(ds.lastDataAt, isNull);
    });

    test('null / prázdný / nesmyslný last_data_at ⇒ null', () {
      for (final raw in <Object?>[null, '', '   ', 'včera', 42]) {
        // ⛔ Tady `const` BÝT NESMÍ: `raw` je proměnná cyklu, ⛔ ne konstanta.
        final ds = DataSource.fromJson(<String, dynamic>{
          'key': 'oura',
          'state': 'stale',
          'last_data_at': raw,
        });
        expect(ds.lastDataAt, isNull, reason: 'raw=$raw');
      }
    });

    test('copyWithIntent zachová lastDataAt', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'state': 'ok',
        'last_data_at': '2026-09-09T08:05:00Z',
      });
      final copy = ds.copyWithIntent(DataSourceIntent.pause);
      expect(copy.lastDataAt, ds.lastDataAt);
      expect(copy.intent, DataSourceIntent.pause);
    });
  });

  // „Paradox" (2026-09): `receiving_anyway` = zdroj vypnutý / na pauze, ale
  // data z něj chodí. ⛔ Bezpečná strana je `false` (radši rozpor neukázat,
  // než ho vymyslet) — starší server bez pole nesmí shodit novější appku.
  group('DataSource.fromJson — receivingAnyway (paradox)', () {
    test('chybějící pole ⇒ false (starší server)', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'state': 'not_used',
        'intent': 'dont_use',
      });
      expect(ds.receivingAnyway, isFalse);
      expect(ds.receivingNotice, DataSourceReceivingNotice.none);
    });

    test('⛔ nesmysl (null / "true" / 1 / []) ⇒ false, NE výjimka', () {
      for (final raw in <Object?>[null, 'true', 'ano', 1, <Object>[], 0.0]) {
        // ⛔ Tady `const` BÝT NESMÍ: `raw` je proměnná cyklu, ⛔ ne konstanta.
        final ds = DataSource.fromJson(<String, dynamic>{
          'key': 'garmin',
          'state': 'not_used',
          'intent': 'dont_use',
          'receiving_anyway': raw,
        });
        expect(ds.receivingAnyway, isFalse, reason: 'raw=$raw');
        expect(
          ds.receivingNotice,
          DataSourceReceivingNotice.none,
          reason: 'raw=$raw',
        );
      }
    });

    test('přesně true ⇒ true', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'state': 'not_used',
        'intent': 'dont_use',
        'receiving_anyway': true,
      });
      expect(ds.receivingAnyway, isTrue);
    });

    test('copyWithIntent příznak zachová (server-fakt, appka ho nemaže)', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'state': 'paused',
        'intent': 'pause',
        'receiving_anyway': true,
      });
      expect(ds.copyWithIntent(DataSourceIntent.dontUse).receivingAnyway, true);
      expect(ds.copyWithIntent(DataSourceIntent.use).receivingAnyway, true);
    });
  });

  group('DataSourceReceivingNotice.forSource — výběr textu', () {
    DataSource make({String? intent, bool? receiving, String state = 'ok'}) {
      // ⛔ Tady `const` BÝT NESMÍ: hodnoty jsou parametry funkce a je tu
      // podmíněný prvek (`if`) — ⛔ ani jedno není konstanta.
      return DataSource.fromJson(<String, dynamic>{
        'key': 'garmin',
        'label': 'Garmin',
        'state': state,
        if (intent != null) 'intent': intent,
        if (receiving != null) 'receiving_anyway': receiving,
      });
    }

    test('dont_use + receiving ⇒ whileNotUsed', () {
      expect(
        make(intent: 'dont_use', receiving: true, state: 'not_used')
            .receivingNotice,
        DataSourceReceivingNotice.whileNotUsed,
      );
    });

    test('pause + receiving ⇒ whilePaused', () {
      expect(
        make(intent: 'pause', receiving: true, state: 'paused').receivingNotice,
        DataSourceReceivingNotice.whilePaused,
      );
    });

    test('⛔ use + receiving ⇒ none (blok se nekreslí)', () {
      expect(
        make(intent: 'use', receiving: true).receivingNotice,
        DataSourceReceivingNotice.none,
      );
    });

    test('⛔ intent null / neznámý + receiving ⇒ none (nevíme, že je vypnutý)',
        () {
      expect(
        make(receiving: true).receivingNotice,
        DataSourceReceivingNotice.none,
      );
      expect(
        make(intent: 'snooze', receiving: true).receivingNotice,
        DataSourceReceivingNotice.none,
      );
    });

    test('dont_use / pause BEZ receiving ⇒ none', () {
      expect(
        make(intent: 'dont_use', state: 'not_used').receivingNotice,
        DataSourceReceivingNotice.none,
      );
      expect(
        make(intent: 'pause', receiving: false, state: 'paused')
            .receivingNotice,
        DataSourceReceivingNotice.none,
      );
    });

    test('optimistické „Zapnout" (copyWithIntent(use)) blok schová', () {
      final ds = make(intent: 'dont_use', receiving: true, state: 'not_used');
      expect(ds.receivingNotice, DataSourceReceivingNotice.whileNotUsed);
      expect(
        ds.copyWithIntent(DataSourceIntent.use).receivingNotice,
        DataSourceReceivingNotice.none,
      );
      // …a vrácení po chybě PUT blok obnoví (příznak se nezahodil).
      expect(
        ds
            .copyWithIntent(DataSourceIntent.use)
            .copyWithIntent(DataSourceIntent.dontUse)
            .receivingNotice,
        DataSourceReceivingNotice.whileNotUsed,
      );
    });
  });

  // 🌐 `hint_key` (2026-09-10): stabilní klíč rady, který si appka překládá
  // sama (cs/en/sk). Starší server ho neposílá ⇒ `null` a UI ukáže větu
  // `hint` — přesně jako do té doby. ⛔ Nikdy výjimka, ⛔ nikdy prázdný klíč.
  group('DataSource.fromJson — hintKey (i18n rady)', () {
    test('parsuje hint_key vedle hint (obojí přijde spolu)', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'oura',
        'label': 'Oura Ring',
        'state': 'stale',
        'hint': 'Prsten Oura je připojený, ale …',
        'hint_key': 'oura_open_app',
      });
      expect(ds.hint, 'Prsten Oura je připojený, ale …');
      expect(ds.hintKey, 'oura_open_app');
    });

    test('⛔ chybějící hint_key (starší server) ⇒ null, hint zůstává', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'garmin',
        'state': 'never_arrived',
        'hint': 'Hodinky Garmin jsou spárované, ale …',
      });
      expect(ds.hintKey, isNull);
      expect(ds.hint, 'Hodinky Garmin jsou spárované, ale …');
    });

    test('null / prázdný / ne-řetězec hint_key ⇒ null, NE výjimka', () {
      for (final raw in <Object?>[null, '', '   ', 42, <Object>[]]) {
        // ⛔ Tady `const` BÝT NESMÍ: `raw` je proměnná cyklu, ⛔ ne konstanta.
        final ds = DataSource.fromJson(<String, dynamic>{
          'key': 'oura',
          'state': 'stale',
          'hint_key': raw,
        });
        expect(ds.hintKey, isNull, reason: 'raw=$raw');
      }
    });

    test('ořízne mezery kolem klíče', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'oura',
        'state': 'stale',
        'hint_key': '  oura_open_app ',
      });
      expect(ds.hintKey, 'oura_open_app');
    });

    test('copyWithIntent zachová hintKey i hint', () {
      final ds = DataSource.fromJson(const <String, dynamic>{
        'key': 'oura',
        'state': 'stale',
        'hint': 'věta',
        'hint_key': 'oura_open_app',
      });
      final copy = ds.copyWithIntent(DataSourceIntent.pause);
      expect(copy.hintKey, 'oura_open_app');
      expect(copy.hint, 'věta');
    });
  });

  group('DataSourceIntent.fromWire — jediný výčet známých hodnot', () {
    test('známé hodnoty', () {
      expect(DataSourceIntent.fromWire('use'), DataSourceIntent.use);
      expect(DataSourceIntent.fromWire('dont_use'), DataSourceIntent.dontUse);
      expect(DataSourceIntent.fromWire('pause'), DataSourceIntent.pause);
    });

    test('neznámé / ne-řetězec ⇒ null (nikdy use ani dont_use)', () {
      expect(DataSourceIntent.fromWire('snooze'), isNull);
      expect(DataSourceIntent.fromWire(1), isNull);
      expect(DataSourceIntent.fromWire(null), isNull);
    });
  });
}
