// 🌐 Překlad rady „Co s tím?" u zdroje dat (2026-09-10).
//
// Server posílá `hint` (věta natvrdo česky) + `hint_key` (stabilní klíč).
// Appka PREFERUJE klíč a překládá ho sama (cs / en / sk); věta je fallback.
// ⛔ Uživatel nikdy nesmí vidět prázdný text ani samotný klíč.
//
//   cd mobile && flutter test test/presentation/health/data_source_hint_l10n_test.dart
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/health/data_source_hint_l10n.dart';

/// ⭐ Klíče, které server dnes posílá (`reconnect_hint_key` v
/// `backend/services/wearable_source_registry.py`). Držíme je tady OPSANÉ
/// záměrně: nový klíč na serveru = vědomé rozšíření tohohle seznamu +
/// větve v `localizedDataSourceHint` + tří ARB — ne tichý drift.
const _knownKeys = <String>[
  'oura_open_app',
  'garmin_check_widget',
  'health_connect_pull_refresh',
];

const _serverSentence = 'Prsten Oura je připojený, ale … (věta ze serveru)';

DataSource _src({String? hint, String? hintKey}) => DataSource.fromJson(
      <String, dynamic>{
        'key': 'oura',
        'label': 'Oura Ring',
        'state': 'stale',
        if (hint != null) 'hint': hint,
        if (hintKey != null) 'hint_key': hintKey,
      },
    );

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  group('localizedDataSourceHint — každý známý klíč má text ve VŠECH jazycích',
      () {
    for (final key in _knownKeys) {
      test('$key: cs / en / sk neprázdné a navzájem různé', () {
        final tCs = localizedDataSourceHint(cs, key);
        final tEn = localizedDataSourceHint(en, key);
        final tSk = localizedDataSourceHint(sk, key);
        expect(tCs, isNotNull, reason: 'cs chybí pro $key');
        expect(tEn, isNotNull, reason: 'en chybí pro $key');
        expect(tSk, isNotNull, reason: 'sk chybí pro $key');
        expect(tCs!.trim(), isNotEmpty);
        expect(tEn!.trim(), isNotEmpty);
        expect(tSk!.trim(), isNotEmpty);
        // ⛔ Zkopírovaná čeština do en/sk by prošla „není null" — proto
        // se hlídá i to, že jsou to OPRAVDU tři různé texty.
        expect(tEn, isNot(equals(tCs)), reason: 'en = cs pro $key');
        expect(tSk, isNot(equals(tCs)), reason: 'sk = cs pro $key');
        expect(tSk, isNot(equals(tEn)), reason: 'sk = en pro $key');
      });
    }

    test('přesné texty pro oura_open_app (cs / en / sk)', () {
      expect(
        localizedDataSourceHint(cs, 'oura_open_app'),
        'Prsten Oura je připojený, ale za sledované období nedorazila žádná '
        'data — obvykle pomůže otevřít aplikaci Oura (prsten nahrává do '
        'cloudu až po jejím otevření).',
      );
      expect(
        localizedDataSourceHint(en, 'oura_open_app'),
        'Your Oura ring is connected, but no data arrived for the tracked '
        'period — opening the Oura app usually helps (the ring uploads to '
        'the cloud only after the app is opened).',
      );
      expect(
        localizedDataSourceHint(sk, 'oura_open_app'),
        'Prsteň Oura je pripojený, ale za sledované obdobie neprišli žiadne '
        'dáta — zvyčajne pomôže otvoriť aplikáciu Oura (prsteň nahráva do '
        'cloudu až po jej otvorení).',
      );
    });
  });

  group('localizedDataSourceHint — neznámý klíč', () {
    test('⛔ neznámý / null / prázdný klíč ⇒ null (NE text jiného zdroje)',
        () {
      for (final raw in <String?>[null, '', 'whoop_open_app', 'OURA_OPEN_APP']) {
        expect(localizedDataSourceHint(cs, raw), isNull, reason: 'raw=$raw');
        expect(localizedDataSourceHint(en, raw), isNull, reason: 'raw=$raw');
        expect(localizedDataSourceHint(sk, raw), isNull, reason: 'raw=$raw');
      }
    });
  });

  group('effectiveDataSourceHint — klíč před větou, věta jako fallback', () {
    test('známý klíč ⇒ přeložený text v jazyce appky, ⛔ ne česká věta', () {
      final src = _src(hint: _serverSentence, hintKey: 'oura_open_app');
      expect(effectiveDataSourceHint(en, src), en.dataSourceHintOuraOpenApp);
      expect(effectiveDataSourceHint(sk, src), sk.dataSourceHintOuraOpenApp);
      expect(effectiveDataSourceHint(cs, src), cs.dataSourceHintOuraOpenApp);
      expect(effectiveDataSourceHint(en, src), isNot(equals(_serverSentence)));
    });

    test('neznámý klíč (nový wearable) ⇒ serverová věta', () {
      final src = _src(hint: _serverSentence, hintKey: 'whoop_open_app');
      expect(effectiveDataSourceHint(en, src), _serverSentence);
      expect(effectiveDataSourceHint(sk, src), _serverSentence);
    });

    test('bez klíče (starší server) ⇒ serverová věta = chování jako dřív', () {
      final src = _src(hint: _serverSentence);
      expect(src.hintKey, isNull);
      expect(effectiveDataSourceHint(en, src), _serverSentence);
      expect(effectiveDataSourceHint(cs, src), _serverSentence);
    });

    test('⛔ bez věty i bez klíče ⇒ null (tlačítko se nekreslí)', () {
      final src = _src();
      expect(effectiveDataSourceHint(cs, src), isNull);
      expect(effectiveDataSourceHint(en, src), isNull);
    });

    test('známý klíč bez věty ⇒ přeložený text (věta není podmínkou)', () {
      final src = _src(hintKey: 'garmin_check_widget');
      expect(src.hint, isNull);
      expect(
        effectiveDataSourceHint(sk, src),
        sk.dataSourceHintGarminCheckWidget,
      );
    });
  });
}
