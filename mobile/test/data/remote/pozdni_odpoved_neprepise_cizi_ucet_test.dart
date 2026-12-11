// 🔴 AUD-06: pozdní odpověď účtu A ⛔ NESMÍ přepsat záměry účtu B
//
// ## Co se dělo
//
// `DataSourcesApiClient` zapisoval cache záměrů **hned po `await dio.get()`**
// ⛔ bez kontroly, komu ta odpověď patří. Mezi odesláním požadavku a jeho
// doručením se ale uživatel může odhlásit a přihlásit jako někdo jiný.
// `WearableIntentCache.clear()` přitom čeká jen na `_inFlight` **reload
// z prefs**, ⛔ ne na běžící HTTP požadavek.
//
// ⇒ Účet B dostal do cache **záměry účtu A**.
//
// ## ⭐⭐ Co to NENÍ
//
// ⛔ **Alarmů se to netýká** a kód to garantuje na třech místech
// (`wearable_intent_gate.dart`, `pref_keys.dart:227-228`, hlavička
// `data_sources_api_client.dart`): hypo cesta ten klíč ⛔ nikdy nečte.
// Ověřeno i grepem — `dataSourceIntentsCache` se v `background_cgm_service`
// ⛔ nevyskytuje.
// ⇒ Dopad byla **skrytá karta Garminu** a potlačená dohledová upozornění.
//
// ## Směr opravy
//
// ⭐ Zápis se odmítne **jen při PROKÁZANÉ neshodě** (obě id známe a liší se).
// ⛔ Když se účet nedá zjistit, zapisuje se jako dřív.
// ⭐⭐ PRAVIDLO: *Trest patří jen k prokázanému provinění* — odmítat zápis
// při každém zaškobrtnutí prefs by featuru tiše vypnulo.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/data/remote/data_sources_api_client.dart';

/// Minimální zdroj se záměrem — ⭐ tvar bereme z produkčního parseru,
/// ⛔ nesestavujeme ho ručně (to byla chyba, která nás stála 15. 9.).
List<DataSource> _zdroje(Map<String, String> zameryPodleKlice) {
  return DataSource.listFromResponse(<String, dynamic>{
    'sources': [
      for (final e in zameryPodleKlice.entries)
        <String, dynamic>{
          'key': e.key,
          'label': e.key,
          'intent': e.value,
        },
    ],
  });
}

Map<String, String> _cache(SharedPreferences prefs) {
  final raw = prefs.getString(PrefKeys.dataSourceIntentsCache);
  if (raw == null) return const <String, String>{};
  return (jsonDecode(raw) as Map).cast<String, String>();
}

void main() {
  late SharedPreferences prefs;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    prefs = await SharedPreferences.getInstance();
  });

  group('🪤 pojistky pod ostatními testy', () {
    test('⭐ parser opravdu vyrobí zdroj se záměrem', () {
      // ⛔ Kdyby `_zdroje` vracelo prázdno, všechny testy níž by tvrdily
      // „cache je prázdná" a ⛔ neověřovaly by nic.
      final s = _zdroje(<String, String>{'garmin': 'dont_use'});
      expect(s, hasLength(1));
      expect(s.single.key, 'garmin');
      expect(s.single.intent, isNotNull);
    });

    test('⭐ bez kontroly účtu se zapisuje jako dřív (⛔ žádná regrese)',
        () async {
      await DataSourcesApiClient.cacheIntents(
        _zdroje(<String, String>{'garmin': 'dont_use'}),
      );
      expect(_cache(prefs), <String, String>{'garmin': 'dont_use'});
    });
  });

  group('🔴 pozdní odpověď', () {
    test('🔴🔴 účet se mezitím PŘEPNUL ⇒ zápis se ODMÍTNE', () async {
      // Odpověď patří účtu 1…
      const ucetPred = 1;
      // …ale mezitím se přihlásil účet 2.
      await AccountScope().setActiveAccountUserId(2);

      await DataSourcesApiClient.cacheIntents(
        _zdroje(<String, String>{'garmin': 'dont_use'}),
        ucetPredPozadavkem: ucetPred,
      );

      expect(
        _cache(prefs),
        isEmpty,
        reason: '🔴 Kdyby se to zapsalo, uvidi novy clovek SKRYTOU kartu '
            'Garminu podle zameru NEKOHO JINEHO.',
      );
    });

    test('✅ týž účet ⇒ zapíše se normálně', () async {
      await AccountScope().setActiveAccountUserId(1);

      await DataSourcesApiClient.cacheIntents(
        _zdroje(<String, String>{'oura': 'pause'}),
        ucetPredPozadavkem: 1,
      );

      expect(_cache(prefs), <String, String>{'oura': 'pause'});
    });

    test('⭐ účet se NEDÁ zjistit ⇒ zapisuje se (⛔ netrestáme za nejistotu)',
        () async {
      // ⛔ Nikdo `setActiveAccountUserId` nezavolal ⇒ `getStored…` vrátí null.
      await DataSourcesApiClient.cacheIntents(
        _zdroje(<String, String>{'garmin': 'use'}),
        ucetPredPozadavkem: 1,
      );

      expect(
        _cache(prefs),
        <String, String>{'garmin': 'use'},
        reason: '⛔ Odmitat zapis pokazde, kdyz se ucet neda precist, by '
            'featuru TISE vyplo. ⭐ Trest patri jen k PROKAZANEMU provineni.',
      );
    });

    test('⭐ zápis ⛔ NESAHÁ na jiné klíče v prefs', () async {
      // 🪤 SharedPreferences commitují celou mapu — proto se smí psát JEN
      // tenhle jeden klíč. Kdyby zápis vzal víc, přepsal by třeba prahy.
      await prefs.setInt(PrefKeys.vynuceneOdhlaseniAt, 123);
      await AccountScope().setActiveAccountUserId(1);

      await DataSourcesApiClient.cacheIntents(
        _zdroje(<String, String>{'garmin': 'use'}),
        ucetPredPozadavkem: 1,
      );

      expect(prefs.getInt(PrefKeys.vynuceneOdhlaseniAt), 123);
    });
  });

  group('🛡️ obě cesty ke kontrole opravdu vedou', () {
    test('⭐ GET i PUT předávají účet do cacheIntents', () {
      // ⛔ Bez tohohle by stačilo, aby někdo doplnil třetí volání bez
      // kontroly — a díra se vrátí jinou cestou.
      const cesta = 'lib/data/remote/data_sources_api_client.dart';
      final zdroj = _precti(cesta);
      final pocet = 'ucetPredPozadavkem:'.allMatches(zdroj).length;
      expect(
        pocet,
        greaterThanOrEqualTo(2),
        reason: '⛔ V $cesta musi kontrolu predavat OBE volani '
            '(fetchDataSources i setIntents).',
      );
    });
  });
}

String _precti(String cesta) {
  final f = File(cesta);
  expect(f.existsSync(), isTrue, reason: '⛔ Nenasel jsem $cesta.');
  return f.readAsStringSync();
}
