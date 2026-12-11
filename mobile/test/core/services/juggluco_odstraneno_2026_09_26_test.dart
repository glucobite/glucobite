/// ════════════════════════════════════════════════════════════════════════
/// V5-Z1 / NEW22 (26. 9. 2026) — most Juggluco je z aplikace ODSTRANĚNÝ.
///
/// ROZHODNUTÍ MAJITELE (O2 → odstranit, konec V1):
///   🗣️ „nepoužívám → možná bych to z aplikace kompletně vymazal s tím, že to
///   předej do backlogu jako ‚možná někdy'; … spojení na Libre i Dexcom jde
///   udělat velmi spolehlivě přímo."
///   Backlog: ⏸️ „Juggluco most — možná někdy" (`docs/BACKLOG.md`).
///
/// CO TEST HLÍDÁ
///   1. V Androidu není přijímač `glucodata.Minute` (manifest, Kotlin) ani
///      dotaz na balík `tk.glucodata`.
///   2. V Dartu není služba mostu, kanály `com.glucobite/juggluco*`, přepínač
///      v Nastavení ani jeho texty (l10n).
///   3. ⭐ Alarmová cesta a priorita: výběr prioritního senzoru Juggluco
///      nenabízí; uložená priorita „juggluco…" ⇒ bezpečný fallback
///      „priorita nevybrána" (V1 O1 c ⇒ výzva k volbě), ⛔ žádný pád.
///   4. ⭐ Historická data (`source = juggluco_bridge`) v lokální DB ZŮSTÁVAJÍ
///      (řadí se k Libre, štítek „Juggluco"), ale ⛔ neposílají se na server —
///      ten zdroj nezná (dnes 422 na CELOU dávku ⇒ zablokovaly by i ostatní
///      glykémie, DK11).
///
/// PROČ BY TO NA KÓDU PŘED 26. 9. SPADLO
///   * manifest obsahoval `.JugglucoBackgroundReceiver` + `glucodata.Minute`
///     + `<package android:name="tk.glucodata"/>`;
///   * existovaly `JugglucoBroadcastPlugin.kt`, `JugglucoBackgroundReceiver.kt`,
///     `juggluco_bridge_service.dart`, `_JugglucoBridgeTile`, klíče
///     `jugglucoSenderNote` / `jugglucoRejectedCount`;
///   * `GlucoseReadingDao.getPending` neměl parametr `bezZdroju` a
///     `CgmSourceRegistry.historickeZdrojeBezOdesilani` neexistoval
///     (kompilace) ⇒ push posílal i řádky `juggluco_bridge`.
///   * Skupina „priorita" je POJISTKA — prochází i dnes (Juggluco nikdy nebyl
///     samostatné ID v registru), hlídá, aby to tak zůstalo.
///
///     cd mobile && flutter test test/core/services/juggluco_odstraneno_2026_09_26_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection, Value;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';

/// Všechny soubory pod [adresar] s danými příponami (rekurzivně).
List<File> _soubory(String adresar, List<String> pripony) {
  final d = Directory(adresar);
  if (!d.existsSync()) return <File>[];
  return d
      .listSync(recursive: true)
      .whereType<File>()
      .where((f) => pripony.any((p) => f.path.endsWith(p)))
      .toList();
}

void main() {
  // ─────────────────────────────────────────────────────────────────────
  group('Android — žádný přijímač Juggluco', () {
    test('AndroidManifest: bez receiveru, akce glucodata.Minute i tk.glucodata',
        () {
      final manifest =
          File('android/app/src/main/AndroidManifest.xml').readAsStringSync();
      // Pozitivní kontrola: čteme opravdu manifest appky.
      expect(manifest, contains('<application'));
      expect(manifest, isNot(contains('JugglucoBackgroundReceiver')));
      expect(manifest, isNot(contains('glucodata.Minute')));
      expect(manifest, isNot(contains('tk.glucodata')));
    });

    test('Kotlin: soubory mostu smazané a nikdo na ně neodkazuje', () {
      const kt = 'android/app/src/main/kotlin/com/glucobite/mobile';
      expect(File('$kt/MainActivity.kt').existsSync(), isTrue);
      expect(File('$kt/JugglucoBroadcastPlugin.kt').existsSync(), isFalse);
      expect(File('$kt/JugglucoBackgroundReceiver.kt').existsSync(), isFalse);

      final kotlin = _soubory('android/app/src/main', <String>['.kt', '.java']);
      expect(kotlin, isNotEmpty);
      for (final f in kotlin) {
        final s = f.readAsStringSync();
        expect(s, isNot(contains('JugglucoBroadcastPlugin')), reason: f.path);
        expect(s, isNot(contains('JugglucoBackgroundReceiver')),
            reason: f.path,);
        expect(s, isNot(contains('com.glucobite/juggluco')), reason: f.path);
        expect(s, isNot(contains('glucodata.Minute')), reason: f.path);
      }
    });

    test('úklid po starší verzi: app-private cache se smaže', () {
      final main = File(
        'android/app/src/main/kotlin/com/glucobite/mobile/MainActivity.kt',
      ).readAsStringSync();
      expect(main, contains('deleteSharedPreferences("juggluco_cache")'));
    });
  });

  // ─────────────────────────────────────────────────────────────────────
  group('Dart — žádný kód mostu', () {
    test('služba mostu neexistuje a lib/ na most nikde neodkazuje', () {
      expect(
        File('lib/core/services/juggluco_bridge_service.dart').existsSync(),
        isFalse,
      );
      final dart = _soubory('lib', <String>['.dart']);
      expect(dart, isNotEmpty);
      for (final f in dart) {
        final s = f.readAsStringSync();
        for (final zakazane in <String>[
          'JugglucoBridgeService',
          'juggluco_bridge_service',
          'com.glucobite/juggluco',
          'isJugglucoBridgeEnabled',
          'setJugglucoBridgeEnabled',
          '_JugglucoBridgeTile',
          'JugglucoSenderWarning',
          'jugglucoSenderNote',
          'jugglucoRejectedCount',
        ]) {
          expect(s, isNot(contains(zakazane)),
              reason: '${f.path} obsahuje $zakazane',);
        }
      }
    });

    test('Nastavení: sekce „Zdroj CGM — Juggluco bridge" zmizela', () {
      final s = File('lib/presentation/pages/settings/settings_page.dart')
          .readAsStringSync();
      expect(s, contains('class SettingsPage')); // pozitivní kontrola
      expect(s, isNot(contains("title: 'Zdroj CGM — Juggluco bridge'")));
    });

    test('l10n: klíče mostu nejsou v žádném ARB (cs/en/sk shodně)', () {
      for (final k in <String>['cs', 'en', 'sk']) {
        final arb = jsonDecode(
          File('lib/l10n/app_$k.arb').readAsStringSync(),
        ) as Map<String, dynamic>;
        expect(arb, contains('cgmSupplementNote'), reason: k); // pozitivní
        expect(arb.containsKey('jugglucoSenderNote'), isFalse, reason: k);
        expect(arb.containsKey('jugglucoRejectedCount'), isFalse, reason: k);
        expect(arb.containsKey('@jugglucoRejectedCount'), isFalse, reason: k);
      }
    });

    test('úklid klíče přepínače v trezoru přežívá (kód, který uklízí)', () {
      final s = File('lib/core/services/account_switch_cleanup.dart')
          .readAsStringSync();
      expect(s, contains("'juggluco_bridge_enabled'"));
    });
  });

  // ─────────────────────────────────────────────────────────────────────
  group('⭐ Priorita senzoru a alarmy — Juggluco se nenabízí, fallback', () {
    test('registr (= volby priority i alarmový výběr) nemá ID Juggluco', () {
      final ids = CgmSourceRegistry.catalog.map((d) => d.id).toList();
      expect(ids, containsAll(<String>['libre_linkup', 'dexcom_share']));
      for (final id in ids) {
        expect(id.toLowerCase(), isNot(contains('juggluco')));
      }
      for (final d in CgmSourceRegistry.catalog) {
        expect(d.label.toLowerCase(), isNot(contains('juggluco')));
      }
      expect(CgmSourceRegistry.byId('juggluco_bridge'), isNull);
      expect(CgmSourceRegistry.byId('juggluco'), isNull);
    });

    test('uložená priorita „juggluco" ⇒ „nevybráno" (ne pád) ⇒ výzva k volbě',
        () async {
      for (final ulozeno in <String>['juggluco_bridge', 'juggluco']) {
        SharedPreferences.resetStatic();
        SharedPreferences.setMockInitialValues(<String, Object>{
          PrefKeys.cgmPriorityMode: 'prefer',
          PrefKeys.cgmPreferredSource: ulozeno,
        });
        final prefs = await SharedPreferences.getInstance();
        final pref = await CgmSourcePreference.load(prefs);
        expect(pref.isLatest, isTrue, reason: ulozeno);
        expect(pref.preferredLabel, isNull, reason: ulozeno);

        // Stejný fallback pro kopii ze serveru.
        final zeServeru = CgmSourcePreference.fromJson(<String, Object?>{
          'mode': 'prefer',
          'preferred': ulozeno,
        });
        expect(zeServeru.isLatest, isTrue, reason: ulozeno);

        // V1 O1 c: dva senzory s daty + priorita nevybraná ⇒ zeptat se.
        expect(
          CgmPriorityPrompt.decide(
            preference: pref,
            freshSourceIds: const <String>['libre_linkup', 'dexcom_share'],
            now: DateTime(2026, 9, 26, 3),
          ),
          CgmPriorityPromptMode.ask,
          reason: ulozeno,
        );
      }
    });

    test('historický řádek juggluco_bridge se dál řadí k Libre (graf/statistiky)',
        () {
      expect(
        CgmSourceRegistry.forSourceValue('juggluco_bridge')?.id,
        'libre_linkup',
      );
      expect(
        CgmSourceRegistry.historickeZdrojeBezOdesilani,
        contains('juggluco_bridge'),
      );
      // ⛔ Aktivní zdroje se z pushe NIKDY nevyřazují.
      for (final d in CgmSourceRegistry.catalog) {
        for (final v in d.sourceValues) {
          if (v == 'juggluco_bridge') continue;
          expect(
            CgmSourceRegistry.historickeZdrojeBezOdesilani,
            isNot(contains(v)),
            reason: v,
          );
        }
      }
    });
  });

  // ─────────────────────────────────────────────────────────────────────
  group('⭐ Historická data: zůstanou v telefonu, na server nejdou', () {
    late AppDatabase db;
    late GlucoseReadingDao dao;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dao = GlucoseReadingDao(db);
    });

    tearDown(() async {
      await db.close();
    });

    Future<void> vloz(String uuid, String source, int minut) async {
      final ts = DateTime(2026, 9, 26, 2).add(Duration(minutes: minut));
      await dao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: uuid,
          userId: 1,
          value: 5.5,
          timestamp: ts,
          source: source,
          syncStatus: const Value('pending'),
          createdAtLocal: ts,
          updatedAtLocal: ts,
        ),
      );
    }

    test('push vybere jen Libre; řádek Juggluco zůstane v DB jako pending',
        () async {
      await vloz('j1', 'juggluco_bridge', 0);
      await vloz('l1', 'libre_api', 5);

      final kOdeslani = await dao.getPending(
        bezZdroju: CgmSourceRegistry.historickeZdrojeBezOdesilani,
      );
      expect(kOdeslani.map((r) => r.localUuid), <String>['l1']);

      // ⛔ Nic se nemaže ani nepřepisuje.
      final j = await dao.findByLocalUuid('j1');
      expect(j, isNotNull);
      expect(j!.source, 'juggluco_bridge');
      expect(j.syncStatus, 'pending');
      expect(j.isDeleted, isFalse);

      // Bez filtru (jiní volající) beze změny.
      expect(await dao.getPending(), hasLength(2));
    });

    test('staré řádky Juggluco nezaberou limit a nevytlačí nové glykémie',
        () async {
      await vloz('j1', 'juggluco_bridge', 0);
      await vloz('j2', 'juggluco_bridge', 1);
      await vloz('j3', 'juggluco_bridge', 2);
      await vloz('d1', 'dexcom_share', 10);

      final kOdeslani = await dao.getPending(
        limit: 2,
        bezZdroju: CgmSourceRegistry.historickeZdrojeBezOdesilani,
      );
      expect(kOdeslani.map((r) => r.localUuid), <String>['d1']);
    });

    test('SyncService posílá glykémie přes filtr historických zdrojů', () {
      final s = File('lib/data/remote/sync_service.dart').readAsStringSync();
      final i = s.indexOf('Future<int> _pushGlucoseReadings(');
      expect(i, greaterThan(0));
      final telo = s.substring(i, i + 900);
      expect(
        telo,
        contains('bezZdroju: CgmSourceRegistry.historickeZdrojeBezOdesilani'),
      );
    });
  });
}
