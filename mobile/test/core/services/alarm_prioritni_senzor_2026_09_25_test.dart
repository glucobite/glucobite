// ════════════════════════════════════════════════════════════════════════
// 🚨 V1-A (25. 9. 2026) — ALARMOVÉ JÁDRO NA POZADÍ + PRIORITNÍ SENZOR
//
// Rozhodnutí majitele:
//   K2-1: „pokud mám data ze dvou CGM → beru ten s prioritou na všechno
//          včetně alarmů"
//   K3-1: „ANO" — prioritní 15 min bez dat ⇒ alarmy podle druhého + JEDNOU
//          tichá hláška; návrat prioritního automaticky.
//   Q0 A: M02 (výjimka Abbottu ⇒ server), M03 (predikce jen z čerstvých bodů).
//
// ⭐ Každý test SIMULUJE NOC: telefon zamčený, appka zavřená — jediné, co
// běží, je background cyklus `_bgSyncCGM`. Jeho rozhodovací kroky jsou
// vytažené do čistých funkcí `BackgroundCgmService` (bez sítě, Androidu
// a notifikací), a ty se tu skládají přesně v pořadí, v jakém je skládá
// `_bgSyncCGM`:
//   1. LLU fetch přes `guardLluFetch` (M02),
//   2. `shouldPullServerForAlarm` ⇒ serverový pull (M01),
//   3. `selectAlarmSeries` ⇒ JEDEN zdroj pro prahy + trend (NEW03),
//   4. `preferredFallbackNoticeAction` ⇒ tichá hláška (NEW04),
//   5. `freshSeriesForPrediction` ⇒ predikce hypo id 31 (M03).
// Prahy samotné (brána per zdroj, max-age, edge-trigger) se NEMĚNILY —
// „low alarm přijde" tu znamená: do `checkGlucoseAlarm` dojde hodnota pod
// výchozím prahem 3,9 z uvedeného zdroje.
//
//     cd mobile && flutter test test/core/services/alarm_prioritni_senzor_2026_09_25_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/hypo_prediction_alert.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';

const String libreApi = 'libre_api'; // tak ukládá body LLU cesta pozadí
const String dexcomShare = 'dexcom_share';

const CgmSourcePreference preferDexcom = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'dexcom_share',
);
const CgmSourcePreference preferLibre = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'libre_linkup',
);

/// Noc — nejhorší čas na zmeškání.
final DateTime now = DateTime.utc(2026, 9, 25, 3);

/// Bod ve tvaru, v jakém ho `_bgSyncCGM` drží v `readings` (LLU i server).
Map<String, dynamic> bod(String source, double value, int minutesAgo) {
  final ts = now.subtract(Duration(minutes: minutesAgo));
  return <String, dynamic>{
    'value': value,
    'timestamp': ts.toIso8601String(),
    'source': source,
    'idempotency_key': '${source}_${ts.millisecondsSinceEpoch ~/ 1000}',
  };
}

bool jeLowAlarm(CgmAlarmSelection s) =>
    s.newest != null && s.newest!.value < PrefKeys.defaultLowThreshold;

void main() {
  // ══════════════════════════════════════════════════════════════════════
  group('⭐ M01 + NEW03 — noc, priorita Dexcom, LLU funguje', () {
    test(
        '⭐ NOC: priorita Dexcom, zamčený telefon, LLU vrací Libre 5,0, server '
        'má Dexcom 3,2 (4 min) ⇒ low alarm se sourceId dexcom_share', () {
      final llu = [
        bod(libreApi, 5.0, 3),
        bod(libreApi, 5.0, 2),
        bod(libreApi, 5.0, 1),
      ];
      // Krok 2: LLU uspělo, ale prioritní Dexcom leží jen na serveru ⇒
      // pozadí MUSÍ stáhnout i server. (Dřív se server volal JEN když LLU
      // selhalo — `if (!fromServer) { fetchFromLlu … fallbackToServer }`.)
      expect(
        BackgroundCgmService.shouldPullServerForAlarm(
          preferDexcom,
          llu,
          now: now,
        ),
        isTrue,
      );
      // Server (since = teď − 20 min): Dexcom 3,2 před 4 min + 3 novější Libre.
      final server = [
        bod(dexcomShare, 3.2, 4),
        bod(libreApi, 5.0, 3),
        bod(libreApi, 5.0, 2),
        bod(libreApi, 5.0, 1),
      ];
      final sel = BackgroundCgmService.selectAlarmSeries(
        [...llu, ...server],
        preference: preferDexcom,
        now: now,
      );
      expect(sel.sourceId, 'dexcom_share');
      expect(sel.newest!.value, 3.2);
      expect(jeLowAlarm(sel), isTrue,
          reason: 'K2-1: prioritní Dexcom 3,2 MUSÍ dojít k prahům — dřív ho '
              'pozadí při fungujícím LLU vůbec nestáhlo.',);
    });

    test('serverový pull pro alarm bere okno since = teď − 20 min, ne limit=3',
        () {
      final uris = BackgroundCgmService.serverReadingsUris(
        'https://example.invalid',
        now,
      );
      final okno = uris.first;
      expect(okno.path, '/api/v1/glucose/readings/');
      expect(
        DateTime.parse(okno.queryParameters['since']!),
        now.subtract(const Duration(minutes: 20)),
      );
      expect(okno.queryParameters['newest_first'], 'true');
      expect(okno.queryParameters['limit'], isNot('3'),
          reason: 'limit=3 vracel u dvou senzorů jen 3 body Libre',);
      // Záloha pro zamrzlý senzor (prázdné okno) = dřívější chování.
      expect(uris.last.queryParameters['limit'], '3');
    });

    test('varianta: LLU OK + server timeout ⇒ Libre alarmy dál fungují', () {
      // Serverový pull selhal ⇒ `alarmExtra` zůstal prázdný; výběr má jen
      // LLU data a hlídá podle Libre (fail-open, nic neztichne).
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod(libreApi, 3.4, 2), bod(libreApi, 3.2, 1)],
        preference: preferDexcom,
        now: now,
      );
      expect(sel.sourceId, 'libre_linkup');
      expect(sel.newest!.value, 3.2);
      expect(jeLowAlarm(sel), isTrue);
    });

    test(
        '⭐ VĚDOMÝ DŮSLEDEK K3-1 (DK2): priorita Dexcom, Dexcom 5,5 (2 min) + '
        'Libre 3,2 ⇒ ŽÁDNÝ low alarm', () {
      // Majitel K2-1: „beru ten s prioritou na všechno včetně alarmů";
      // K3-1: „ANO". GlucoBite je doplněk (DK1) — hlavní alarmy zajišťuje
      // aplikace senzoru. Do 25. 9. 2026 by tady low alarm z Libre přišel.
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 3.3, 2),
          bod(libreApi, 3.2, 1),
          bod(dexcomShare, 5.5, 2),
        ],
        preference: preferDexcom,
        now: now,
      );
      expect(sel.sourceId, 'dexcom_share');
      expect(sel.newest!.value, 5.5);
      expect(jeLowAlarm(sel), isFalse,
          reason: 'DK2 — jediná vědomá výjimka z DK5 „nic neztišit"',);
      expect(sel.series.every((r) => r.source == dexcomShare), isTrue,
          reason: 'do alarmu nevstupuje ani jeden bod neprioritního senzoru',);
    });

    test('Dexcom-only (bez LLU): server vrací jen Dexcom ⇒ alarm z Dexcomu', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod(dexcomShare, 3.6, 5), bod(dexcomShare, 3.1, 0)],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.sourceId, 'dexcom_share');
      expect(jeLowAlarm(sel), isTrue);
    });

    test('jen neznámý zdroj (legacy) ⇒ vyhodnotí se nejnovější bod jako dřív',
        () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod('server', 3.5, 3), bod('server', 3.0, 1)],
        preference: preferDexcom,
        now: now,
      );
      expect(sel.sourceId, isNull, reason: '→ brána `_legacy`');
      expect(sel.newest!.value, 3.0);
      expect(jeLowAlarm(sel), isTrue);
    });

    test(
        '⭐ V1-REVIZE N1: serverový bod „z budoucnosti" (+60 min, chyba zóny) '
        'nesmí zablokovat alarm z LLU 3,2', () {
      // Dnes (před opravou N1) by bod +60 min vyhrál jako nejnovější, brána
      // `isNewReadingTimestamp` by ho zahodila a v cyklu by se nevyhodnotilo
      // nic — hodinu bez alarmu.
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 3.4, 2),
          bod(libreApi, 3.2, 1),
          bod(libreApi, 5.0, -60),
        ],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.newest!.value, 3.2);
      expect(jeLowAlarm(sel), isTrue);
      expect(
        sel.series.any((r) => r.timestamp.isAfter(now)),
        isFalse,
        reason: 'bod z budoucnosti do výběru pro alarm nepatří',
      );
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ M02 — výjimka Abbottu přepne cyklus na server', () {
    Future<(String?, List<String>)> spust(
      Future<String?> Function() fetch,
    ) async {
      final zaznam = <String>[];
      final code = await BackgroundCgmService.guardLluFetch(
        fetch,
        onException: (c) async => zaznam.add(c),
      );
      return (code, zaznam);
    }

    test(
        '⭐ NOC: LLU hodí TimeoutException ⇒ llu_timeout ⇒ server ⇒ alarm 3,2 '
        'přijde', () async {
      final (code, zaznam) = await spust(
        () async => throw TimeoutException('Abbott neodpověděl do 15 s'),
      );
      expect(code, 'llu_timeout');
      expect(zaznam, ['llu_timeout'],
          reason: 'kód zůstane v diagnostice (lluFallbackCode)',);
      // Kód ≠ null ⇒ `_bgSyncCGM` volá `fallbackToServer(code)`; server vrátí
      // Dexcom 3,2 ⇒ výběr pro alarm.
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod(dexcomShare, 3.2, 4)],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(jeLowAlarm(sel), isTrue);
      expect(sel.newest!.value, 3.2);
    });

    test('⭐ LLU vrátí nevalidní JSON (<html>) ⇒ llu_parse', () async {
      final (code, zaznam) = await spust(() async {
        jsonDecode('<html>502 Bad Gateway</html>');
        return null;
      });
      expect(code, 'llu_parse');
      expect(zaznam, ['llu_parse']);
    });

    test('LLU vrátí JSON jiného tvaru (TypeError při castu) ⇒ llu_parse',
        () async {
      final (code, _) = await spust(() async {
        final Object telo = jsonDecode('{"data": "nesmysl"}');
        final data = (telo as Map<String, dynamic>)['data'];
        return (data as Map<String, dynamic>)['graphData'] as String?;
      });
      expect(code, 'llu_parse');
    });

    test('síť (SocketException / ClientException) ⇒ llu_network', () async {
      final (a, _) = await spust(
        () async => throw const SocketException('Network is unreachable'),
      );
      final (b, _) = await spust(
        () async => throw http.ClientException('Connection closed'),
      );
      expect(a, 'llu_network');
      expect(b, 'llu_network');
    });

    test('regrese: úspěch i běžný kód chyby projdou beze změny', () async {
      final (ok, z1) = await spust(() async => null);
      final (http400, z2) = await spust(() async => 'llu_http_400');
      expect(ok, isNull);
      expect(http400, 'llu_http_400');
      expect(z1, isEmpty);
      expect(z2, isEmpty, reason: 'běžné kódy si fetchFromLlu zapisuje sám');
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ M03 — predikce hypo (id 31) jen z čerstvých bodů', () {
    final jedna = DateTime.utc(2026, 9, 25, 1);
    // Senzor zamrzl v 1:00 na klesajících hodnotách (à 5 min, −0,3).
    final zamrzle = <CgmRowLike>[
      for (var i = 0; i < 5; i++)
        CgmRowLike(
          source: dexcomShare,
          value: 4.4 + 0.3 * i,
          timestamp: jedna.subtract(Duration(minutes: 5 * i)),
        ),
    ];

    HypoPredictionAlert? predikce(List<CgmRowLike> sp) {
      final rate = trendRateMmolPerMin(
        [for (final r in sp) r.timestamp],
        [for (final r in sp) r.value],
      );
      if (rate == null) return null;
      return HypoPredictionAlert.build(
        current: sp.first.value,
        ratePerMin: rate,
        hypoThreshold: PrefKeys.defaultLowThreshold,
        carbsAdviceMaxMmol: PrefKeys.defaultRisingThreshold,
      );
    }

    test('kontrola testu: z TĚCH bodů by predikce „2,6, sněz ~5 g" vyšla', () {
      // Tohle dělal kód do 25. 9. 2026 (`sp = [...readings]`, celé /graph).
      final a = predikce(zamrzle);
      expect(a, isNotNull);
      // 🔢 Z5 (28. 10. 2026): notifikace s desetinnou čárkou (jen formát).
      expect(a!.title, contains('2,6'));
      expect(a.carbsGrams, 5);
    });

    test(
        '⭐ NOC: senzor zamrzl v 1:00, čas 3:00 ⇒ ŽÁDNÁ predikce „hrozí hypo '
        '2,6, sněz 5 g"', () {
      final sp = BackgroundCgmService.freshSeriesForPrediction(
        zamrzle,
        now: now,
        maxAge: const Duration(minutes: PrefKeys.defaultSignalLossMinutes),
      );
      expect(sp, isEmpty,
          reason: '2 h staré body nejsou „teď" — < 3 čerstvé body ⇒ mlčí',);
    });

    test('regrese: tytéž body čerstvé (0–20 min) ⇒ predikce jako dřív', () {
      final cerstve = <CgmRowLike>[
        for (final r in zamrzle)
          CgmRowLike(
            source: r.source,
            value: r.value,
            timestamp: r.timestamp.add(const Duration(hours: 2)),
          ),
      ];
      final sp = BackgroundCgmService.freshSeriesForPrediction(
        cerstve,
        now: now,
        maxAge: const Duration(minutes: PrefKeys.defaultSignalLossMinutes),
      );
      expect(sp.length, 4, reason: 'bod před 20 min je za prahem 15 min');
      expect(predikce(sp), isNotNull);
    });

    test('jen 2 čerstvé body ⇒ mlčí („nevím")', () {
      final sp = BackgroundCgmService.freshSeriesForPrediction(
        [
          CgmRowLike(source: dexcomShare, value: 4.4, timestamp: now),
          CgmRowLike(
            source: dexcomShare,
            value: 4.7,
            timestamp: now.subtract(const Duration(minutes: 5)),
          ),
        ],
        now: now,
        maxAge: const Duration(minutes: 15),
      );
      expect(sp, isEmpty);
    });

    test('míchání Libre + Dexcom nedá trend — predikce bere jen vybraný zdroj',
        () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 6.0, 3),
          bod(dexcomShare, 5.0, 5),
          bod(libreApi, 6.0, 2),
          bod(dexcomShare, 4.4, 0),
          bod(libreApi, 6.1, 1),
        ],
        preference: preferDexcom,
        now: now,
      );
      final sp = BackgroundCgmService.freshSeriesForPrediction(
        sel.series,
        now: now,
        maxAge: const Duration(minutes: 15),
      );
      expect(sel.series.every((r) => r.source == dexcomShare), isTrue);
      expect(sp, isEmpty,
          reason: 'Dexcom má jen 2 body; body Libre se NESMÍ dopočítat',);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ NEW04 / K3-1 — prioritní 15 min bez dat', () {
    test(
        '⭐ NOC: Dexcom 16 min bez dat + Libre 3,2 ⇒ low alarm z Libre + 1× '
        'tichá hláška; další cyklus bez opakování; Dexcom zpět ⇒ alarmy '
        'z Dexcomu', () {
      var shown = false; // příznak v prefs (`bg_alarm_pref_fallback_from`)

      // ── cyklus 1 (3:00) ──
      final llu1 = [bod(libreApi, 3.4, 2), bod(libreApi, 3.2, 1)];
      expect(
        BackgroundCgmService.shouldPullServerForAlarm(
          preferDexcom,
          llu1,
          now: now,
        ),
        isTrue,
      );
      final c1 = BackgroundCgmService.selectAlarmSeries(
        [...llu1, bod(dexcomShare, 5.8, 16)],
        preference: preferDexcom,
        now: now,
      );
      expect(c1.sourceId, 'libre_linkup');
      expect(jeLowAlarm(c1), isTrue, reason: 'K3-1: alarmy podle druhého');
      expect(c1.fellBack, isTrue);
      final a1 = BackgroundCgmService.preferredFallbackNoticeAction(
        preference: preferDexcom,
        selection: c1,
        alreadyShown: shown,
        // VINT-05 (Q-C4 A, 28. 9.): čerstvost zálohy = práh brány alarmu.
        now: now,
        maxAgeMinutes: PrefKeys.defaultSignalLossMinutes,
      );
      expect(a1, PreferredFallbackNoticeAction.show);
      shown = true;

      // ── cyklus 2 (3:05) — Dexcom pořád mlčí ⇒ hláška se NEopakuje ──
      final t2 = now.add(const Duration(minutes: 5));
      final c2 = BackgroundCgmService.selectAlarmSeries(
        [bod(libreApi, 3.1, -4), bod(dexcomShare, 5.8, 16)],
        preference: preferDexcom,
        now: t2,
      );
      expect(c2.sourceId, 'libre_linkup');
      expect(
        BackgroundCgmService.preferredFallbackNoticeAction(
          preference: preferDexcom,
          selection: c2,
          alreadyShown: shown,
          now: t2,
          maxAgeMinutes: PrefKeys.defaultSignalLossMinutes,
        ),
        PreferredFallbackNoticeAction.none,
      );

      // ── cyklus 3 (3:10) — Dexcom zase měří ⇒ automatický návrat ──
      final t3 = now.add(const Duration(minutes: 10));
      final c3 = BackgroundCgmService.selectAlarmSeries(
        [bod(libreApi, 3.0, -9), bod(dexcomShare, 4.6, -9)],
        preference: preferDexcom,
        now: t3,
      );
      expect(c3.sourceId, 'dexcom_share');
      expect(c3.newest!.value, 4.6);
      expect(jeLowAlarm(c3), isFalse, reason: 'DK2: zpět podle prioritního');
      final a3 = BackgroundCgmService.preferredFallbackNoticeAction(
        preference: preferDexcom,
        selection: c3,
        alreadyShown: shown,
        now: t3,
        maxAgeMinutes: PrefKeys.defaultSignalLossMinutes,
      );
      expect(a3, PreferredFallbackNoticeAction.reset);
    });

    test('prioritní Libre mlčí ⇒ pozadí stáhne server (Dexcom); živý ⇒ ne', () {
      expect(
        BackgroundCgmService.shouldPullServerForAlarm(
          preferLibre,
          [bod(libreApi, 6.0, 16)],
          now: now,
        ),
        isTrue,
      );
      expect(
        BackgroundCgmService.shouldPullServerForAlarm(
          preferLibre,
          [bod(libreApi, 6.0, 1)],
          now: now,
        ),
        isFalse,
      );
    });

    test('režim „nejnovější" hlášku nikdy neukáže', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod(libreApi, 3.2, 1), bod(dexcomShare, 5.0, 30)],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(
        BackgroundCgmService.preferredFallbackNoticeAction(
          preference: CgmSourcePreference.defaults,
          selection: sel,
          alreadyShown: false,
          now: now,
          maxAgeMinutes: PrefKeys.defaultSignalLossMinutes,
        ),
        PreferredFallbackNoticeAction.none,
      );
    });

    test('text hlášky: kdo neměří, podle čeho hlídám, GlucoBite je doplněk', () {
      final n = BackgroundCgmService.preferredFallbackNotice(
        preferredLabel: 'Dexcom',
        activeLabel: 'Libre',
      );
      expect(n.title, 'Dexcom neměří 15 min — hlídám podle Libre');
      expect(n.body, contains('doplněk'));
      expect(n.body, contains('vrátím'));
    });

    test('ID tiché hlášky se nekryje s žádným alarmem', () {
      const alarmy = <int>{1, 2, 3, 4, 5, 6, 7, 11, 21, 22, 31, 33, 41, 43};
      expect(
        alarmy.contains(BackgroundCgmService.preferredFallbackNoticeId),
        isFalse,
      );
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  // 🆕 O1 → c (25. 9. 2026) — majitel doslova *„jednoznačně C"*:
  // priorita NENÍ nastavená (režim „nejnovější", výchozí) a čerstvá data
  // (≤ 15 min) mají dva senzory ⇒ alarmy hlídají OBA, každý přes svou
  // bránu (jako před V1). Výjimka DK2 platí jen s NASTAVENOU prioritou.
  // „Low alarm přijde" = mezi `alarmTargets` (co `_bgSyncCGM` pošle do
  // `checkGlucoseAlarm`) je bod pod výchozím prahem 3,9 z daného zdroje.
  group('⭐ O1 → c — priorita nenastavená + dva čerstvé senzory', () {
    List<CgmAlarmSelection> lowTargets(CgmAlarmSelection s) =>
        s.alarmTargets.where(jeLowAlarm).toList();

    test(
        'kontrola testu: jediný výběr (chování V1-A/K2-1) by hypo z Dexcomu '
        'neviděl', () {
      // Přesně to, co `_bgSyncCGM` do O1 vyhodnocoval: `alarmSelection.series`
      // = JEN nejnovější zdroj. Dokládá, že ⭐ test níž umí spadnout.
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 5.0, 3),
          bod(libreApi, 5.0, 2),
          bod(libreApi, 5.0, 1),
          bod(dexcomShare, 3.2, 4),
        ],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.sourceId, 'libre_linkup');
      expect(jeLowAlarm(sel), isFalse);
    });

    test(
        '⭐ NOC: režim nejnovější, Libre 5,0 (1 min) + Dexcom 3,2 (4 min) ⇒ '
        'low alarm z Dexcomu PŘIJDE', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 5.0, 3),
          bod(libreApi, 5.0, 2),
          bod(libreApi, 5.0, 1),
          bod(dexcomShare, 3.7, 9),
          bod(dexcomShare, 3.2, 4),
        ],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.evaluatesAll, isTrue);
      expect(
        sel.allFreshSources.toSet(),
        <String>{'libre_linkup', 'dexcom_share'},
      );
      final low = lowTargets(sel);
      expect(low, hasLength(1),
          reason: 'O1 → c: bez nastavené priority se hypo z Dexcomu NESMÍ '
              'ztratit za novějším Libre 5,0',);
      expect(low.single.sourceId, 'dexcom_share',
          reason: '→ brána per zdroj `dexcom_share`, jako před V1',);
      expect(low.single.newest!.value, 3.2);
      expect(low.single.series.every((r) => r.source == dexcomShare), isTrue,
          reason: 'trend Dexcomu jen z bodů Dexcomu',);
      // Libre se vyhodnotí taky (5,0 ⇒ bez low alarmu) — nic se neztiší.
      expect(
        sel.alarmTargets.map((t) => t.sourceId).toSet(),
        <String>{'libre_linkup', 'dexcom_share'},
      );
      // Pořadí: nejnižší hodnota poslední (trendové hlášky se stejným ID
      // se přepisují ⇒ vidět zůstane ta nebezpečnější).
      expect(sel.alarmTargets.last.sourceId, 'dexcom_share');
      // Tichá hláška NEW04 se v tomhle režimu neposílá (není prioritní).
      expect(
        BackgroundCgmService.preferredFallbackNoticeAction(
          preference: CgmSourcePreference.defaults,
          selection: sel,
          alreadyShown: false,
          now: now,
          maxAgeMinutes: PrefKeys.defaultSignalLossMinutes,
        ),
        PreferredFallbackNoticeAction.none,
      );
    });

    test('trend každého zdroje se počítá jen z jeho řady (nikdy smíchaný)', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 6.0, 3),
          bod(libreApi, 6.0, 2),
          bod(libreApi, 6.0, 1),
          bod(dexcomShare, 4.4, 10),
          bod(dexcomShare, 3.8, 5),
          bod(dexcomShare, 3.2, 0),
        ],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      for (final t in sel.alarmTargets) {
        final zdroje = t.series.map((r) => r.source).toSet();
        expect(zdroje, hasLength(1), reason: '${t.sourceId}: $zdroje');
      }
    });

    test('režim nejnovější + jen Libre 3,2 ⇒ alarm z Libre (DK2, beze změny)',
        () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod(libreApi, 3.4, 2), bod(libreApi, 3.2, 1)],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.evaluatesAll, isFalse);
      expect(sel.alarmTargets, hasLength(1));
      expect(sel.alarmTargets.single.sourceId, 'libre_linkup');
      expect(lowTargets(sel), hasLength(1));
    });

    test(
        'režim nejnovější, Dexcom 3,2 je 16 min starý ⇒ čerstvý je jen Libre '
        '⇒ jen Libre (starý bod neřídí alarm)', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [bod(libreApi, 5.0, 1), bod(dexcomShare, 3.2, 16)],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      expect(sel.evaluatesAll, isFalse);
      expect(sel.alarmTargets.single.sourceId, 'libre_linkup');
    });

    test(
        '⭐ K3-1 beze změny: priorita Dexcom + Libre 3,2 + Dexcom 5,5 ⇒ ŽÁDNÝ '
        'low alarm', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 3.3, 2),
          bod(libreApi, 3.2, 1),
          bod(dexcomShare, 5.5, 2),
        ],
        preference: preferDexcom,
        now: now,
      );
      expect(sel.evaluatesAll, isFalse,
          reason: 'DK2: s NASTAVENOU prioritou se hlídá jen prioritní',);
      expect(sel.alarmTargets, hasLength(1));
      expect(sel.alarmTargets.single.sourceId, 'dexcom_share');
      expect(lowTargets(sel), isEmpty);
    });

    test('predikce v režimu „oba" nemíchá senzory — každá řada z jednoho', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 6.0, 3),
          bod(dexcomShare, 5.0, 10),
          bod(libreApi, 6.0, 2),
          bod(dexcomShare, 4.7, 5),
          bod(libreApi, 6.1, 1),
          bod(dexcomShare, 4.4, 0),
        ],
        preference: CgmSourcePreference.defaults,
        now: now,
      );
      final rady = BackgroundCgmService.predictionSeriesForAlarm(
        sel,
        now: now,
        maxAge: const Duration(minutes: PrefKeys.defaultSignalLossMinutes),
      );
      expect(rady, hasLength(2));
      for (final sp in rady) {
        expect(sp.map((r) => r.source).toSet(), hasLength(1),
            reason: 'predikce ze směsi dvou senzorů je nesmysl (M03)',);
        expect(sp.length, 3);
      }
      final dex = rady.firstWhere((sp) => sp.first.source == dexcomShare);
      expect(dex.map((r) => r.value).toList(), <double>[4.4, 4.7, 5.0]);
    });

    test('predikce s nastavenou prioritou = jediná řada prioritního (V1-A)', () {
      final sel = BackgroundCgmService.selectAlarmSeries(
        [
          bod(libreApi, 6.0, 3),
          bod(dexcomShare, 5.0, 10),
          bod(libreApi, 6.0, 2),
          bod(dexcomShare, 4.7, 5),
          bod(libreApi, 6.1, 1),
          bod(dexcomShare, 4.4, 0),
        ],
        preference: preferDexcom,
        now: now,
      );
      final rady = BackgroundCgmService.predictionSeriesForAlarm(
        sel,
        now: now,
        maxAge: const Duration(minutes: PrefKeys.defaultSignalLossMinutes),
      );
      expect(rady, hasLength(1));
      expect(rady.single.every((r) => r.source == dexcomShare), isTrue);
    });

    test(
        '⭐ popředí: režim nejnovější, poller Dexcomu dostane 3,2 (4 min), '
        'v DB je novější Libre 5,0 ⇒ Dexcom ALARMUJE, trend jen z Dexcomu', () {
      final libreRows = <CgmRowLike>[
        for (final m in [3, 2, 1])
          CgmRowLike(
            source: libreApi,
            value: 5.0,
            timestamp: now.subtract(Duration(minutes: m)),
          ),
      ];
      final dexcomPred = CgmRowLike(
        source: dexcomShare,
        value: 3.8,
        timestamp: now.subtract(const Duration(minutes: 9)),
      );
      final d = ForegroundCgmAlarm.decide(
        pollerSourceId: 'dexcom_share',
        pollerSourceValue: dexcomShare,
        readingValue: 3.2,
        readingTimestamp: now.subtract(const Duration(minutes: 4)),
        recentRows: <CgmRowLike>[...libreRows, dexcomPred],
        now: now,
      );
      expect(d.drives, isTrue,
          reason: 'dnes by rozhodl nejnovější Libre ⇒ Dexcom by mlčel',);
      final jenDexcom = <CgmRowLike>[
        CgmRowLike(
          source: dexcomShare,
          value: 3.2,
          timestamp: now.subtract(const Duration(minutes: 4)),
        ),
        dexcomPred,
      ];
      expect(
        d.trend,
        ForegroundCgmAlarm.trendFromSeries(
          jenDexcom,
          now.subtract(const Duration(minutes: 4)),
        ),
        reason: 'trend z řady Dexcomu, ⛔ ne z řady Libre',
      );
      // A Libre poller ve stejné chvíli alarmuje taky (za Libre).
      final l = ForegroundCgmAlarm.decide(
        pollerSourceId: 'libre_linkup',
        pollerSourceValue: libreApi,
        readingValue: 5.0,
        readingTimestamp: now.subtract(const Duration(minutes: 1)),
        recentRows: <CgmRowLike>[...libreRows, dexcomPred],
        now: now,
      );
      expect(l.drives, isTrue);
    });

    test('popředí s prioritou Dexcom: Libre poller 3,2 dál NEalarmuje (DK2)',
        () {
      final d = ForegroundCgmAlarm.decide(
        pollerSourceId: 'libre_linkup',
        pollerSourceValue: libreApi,
        readingValue: 3.2,
        readingTimestamp: now.subtract(const Duration(minutes: 1)),
        recentRows: <CgmRowLike>[
          CgmRowLike(
            source: dexcomShare,
            value: 5.5,
            timestamp: now.subtract(const Duration(minutes: 2)),
          ),
        ],
        preference: preferDexcom,
        now: now,
      );
      expect(d.drives, isFalse);
    });
  });
}
