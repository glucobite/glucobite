/// ════════════════════════════════════════════════════════════════════════
/// „TELEFON HLÁSÍ SERVERU STARÝ STAV" (nález z provozu 1. 9. 2026)
///
/// Dohled tvrdil o zdravém telefonu:
///   ⛔ „má vypnuté sledování na pozadí"  +  ✅ „služba běží"   (na TÉŽE kartě)
///   ⛔ „režim Nerušit může hypo alarm umlčet"
/// a poplach kvůli tomu chodil do Home Assistant celou noc dokola.
///
/// Dvě nezávislé příčiny, obě „reportér čte jiný zdroj než přepínač":
///
///  1. **Nerušit.** Most do tepu (`mh_dnd_*`) plnil VÝHRADNĚ start aplikace.
///     Přepnutí v Nastavení se do něj nepromítlo vůbec → server dostával
///     hodnotu z posledního startu appky, klidně týden starou.
///  2. **Monitoring.** Tep posílal `isMonitoringOn()`, což je runtime brána
///     s `?? false`. Chybějící klíč (= *nerozhodnuto*) tím odcházel jako
///     TVRZENÍ `false` = „uživatel vypnul".
///
/// A společná třetí vrstva: i správná hodnota by na server odešla až s
/// příštím background cyklem — jenže VYPNUTÍM monitoringu ten cyklus zaniká,
/// takže by se server o vypnutí nedozvěděl nikdy.
///
/// ⭐ Pravidlo, které tyhle testy hlídají: **co reportér neumí spolehlivě
/// zjistit, posílá jako „nevím" (`null`), NIKDY jako `false`.**
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';
import 'package:mobile/presentation/pages/settings/settings_page.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<SharedPreferences> prefsWith(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    SharedPreferences.resetStatic();
    return SharedPreferences.getInstance();
  }

  setUp(() async {
    await prefsWith(<String, Object>{});
  });

  // ───────────────────────────────────────────────────────────────────────
  group('monitoring: „nevím" ≠ „uživatel vypnul"', () {
    test('nerozhodnuto (klíč chybí) → do dohledu jde null, NE false', () async {
      final prefs = await prefsWith(<String, Object>{});

      expect(BackgroundCgmService.hasEnabledDecision(prefs), isFalse);
      expect(
        BackgroundCgmService.reportedMonitoringState(prefs),
        isNull,
        reason: 'chybějící klíč není rozhodnutí uživatele — nemáme co tvrdit',
      );
      // ⛔ Kontrola proti regresi: runtime brána si svoje `?? false` nechává,
      // tady jde jen o to, CO se hlásí ven.
      expect(BackgroundCgmService.isMonitoringOn(prefs), isFalse);
    });

    test('⛔ REGRESE: skutečně vypnutý monitoring se pozná jako vypnutý',
        () async {
      final prefs = await prefsWith(<String, Object>{'bgcgm_enabled': false});

      expect(
        BackgroundCgmService.reportedMonitoringState(prefs),
        isFalse,
        reason: 'tohle JE rozhodnutí uživatele a dohled ho musí vidět',
      );
    });

    test('zapnutý monitoring se hlásí jako zapnutý', () async {
      final prefs = await prefsWith(<String, Object>{'bgcgm_enabled': true});
      expect(BackgroundCgmService.reportedMonitoringState(prefs), isTrue);
    });

    test('„nevím" se v payloadu projeví CHYBĚJÍCÍM polem, ne `false`', () {
      final payload = MonitorHeartbeatReporter.buildPayload(
        const MonitorHeartbeatSnapshot(monitoringEnabled: null),
        deviceId: 'itest',
      );
      expect(payload.containsKey('monitoring_enabled'), isFalse);
      expect(payload['monitoring_enabled'], isNot(false));
    });

    test('přepínač v Nastavení a tep čtou TENTÝŽ klíč', () async {
      // Vnitřní rozpor na kartě pacienta („VYPNUTO uživatelem" + „služba
      // běží") vznikl tím, že obrazovka ukazovala `isRunning()`, kdežto tep
      // hlásil `bgcgm_enabled`. Klíč je od té doby jeden a veřejný.
      final prefs = await prefsWith(<String, Object>{
        BackgroundCgmService.prefKeyEnabled: true,
      });
      expect(BackgroundCgmService.reportedMonitoringState(prefs), isTrue);
      expect(BackgroundCgmService.prefKeyEnabled, 'bgcgm_enabled');
    });
  });

  // ───────────────────────────────────────────────────────────────────────
  group('změnová cesta: přepnutí se pošle BRZY, ne za 30 minut', () {
    const t0 = 1000000000000;
    const fpA = 'a';
    const fpB = 'b';

    test('vědomé přepnutí (force) prorazí i pětiminutovou brzdu', () {
      // Bez tohohle by se dohled o VYPNUTÍ monitoringu nedozvěděl NIKDY:
      // vypnutím zaniká smyčka, která tep posílá.
      expect(
        MonitorHeartbeatReporter.shouldSendNow(
          force: true,
          nowMs: t0 + 10 * 1000, // 10 sekund po posledním tepu
          lastSentAtMs: t0,
          lastFingerprint: fpA,
          currentFingerprint: fpB,
        ),
        isTrue,
      );
    });

    test('⛔ bez force zůstávají brzdy nedotčené (baterie)', () {
      bool at(int minutes, {required String fp}) =>
          MonitorHeartbeatReporter.shouldSendNow(
            force: false,
            nowMs: t0 + minutes * 60 * 1000,
            lastSentAtMs: t0,
            lastFingerprint: fpA,
            currentFingerprint: fp,
          );
      expect(at(1, fp: fpB), isFalse, reason: 'změna ne častěji než 1× za 5 min');
      expect(at(5, fp: fpB), isTrue);
      expect(at(25, fp: fpA), isFalse, reason: 'stabilní stav mlčí do 30 min');
      expect(at(30, fp: fpA), isTrue);
    });

    test('otisk se mění, když se změní stav monitoringu', () {
      final on = MonitorHeartbeatReporter.fingerprint(
        const MonitorHeartbeatSnapshot(monitoringEnabled: true),
      );
      final off = MonitorHeartbeatReporter.fingerprint(
        const MonitorHeartbeatSnapshot(monitoringEnabled: false),
      );
      final unknown = MonitorHeartbeatReporter.fingerprint(
        const MonitorHeartbeatSnapshot(),
      );
      expect(on, isNot(off));
      expect(off, isNot(unknown), reason: '„nevím" není totéž co „vypnuto"');
    });
  });

  // ───────────────────────────────────────────────────────────────────────
  group('Nerušit: most do tepu drží krok s přepínačem', () {
    test('zapnutí přepínače se do mostu propíše OKAMŽITĚ', () async {
      final prefs = await prefsWith(<String, Object>{});
      final platform = _FakeDndPlatform(granted: true);

      await AlarmDndService.setEnabled(true, platform: platform);

      await prefs.reload();
      expect(
        prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive),
        isTrue,
        reason: 'do 8/2026 tu zůstala hodnota z posledního STARTU aplikace',
      );
      expect(
        prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy),
        isTrue,
      );
    });

    test('vypnutí přepínače se propíše taky (doložené `false`)', () async {
      final prefs = await prefsWith(<String, Object>{});
      final platform = _FakeDndPlatform(granted: true);

      await AlarmDndService.setEnabled(true, platform: platform);
      await AlarmDndService.setEnabled(false, platform: platform);

      await prefs.reload();
      expect(
        prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive),
        isFalse,
        reason: 'uživatel bypass nechce — to JE fakt, ne „nevím"',
      );
    });

    test(
        '⛔ nedostupný nativní kanál → do mostu jde „nevím" (klíč chybí), '
        'NIKDY `false`', () async {
      final prefs = await prefsWith(<String, Object>{});

      final s = await AlarmDndService.refresh(platform: _ThrowingDndPlatform());

      // Fail-safe pro UI a volbu kanálu zůstává (alarm se pořád zobrazí)…
      expect(s.channelReady, isFalse);
      expect(s.lowChannelId, AlarmDndService.legacyLowChannelId);
      // …ale do dohledu se NIC netvrdí.
      expect(s.platformKnown, isFalse);
      expect(s.activeOrUnknown, isNull);
      expect(s.policyGrantedOrUnknown, isNull);

      await prefs.reload();
      expect(
        prefs.containsKey(MonitorHeartbeatReporter.prefDndBypassActive),
        isFalse,
        reason: 'tvrdit „Nerušit umlčí alarm" na základě mrtvého kanálu '
            'je poplach, který nejde umlčet',
      );
      expect(
        prefs.containsKey(MonitorHeartbeatReporter.prefPermDndPolicy),
        isFalse,
      );
    });

    test('kanál mlčí (vrátí null) = totéž jako výjimka: „nevím"', () async {
      final prefs = await prefsWith(<String, Object>{});

      final s = await AlarmDndService.refresh(platform: _SilentDndPlatform());

      expect(s.platformKnown, isFalse);
      expect(s.activeOrUnknown, isNull);
      await prefs.reload();
      expect(
        prefs.containsKey(MonitorHeartbeatReporter.prefDndBypassActive),
        isFalse,
      );
    });

    test('⛔ „uživatel to nechce" je fakt i při mrtvém kanálu', () async {
      // `wanted` se čte z prefs, ne z nativní strany — tady „nevím" nemá co
      // dělat, jinak by se dohledu ztratil legitimní ⛔ nález.
      final prefs =
          await prefsWith(<String, Object>{AlarmDndService.prefEnabled: false});

      final s = await AlarmDndService.refresh(platform: _ThrowingDndPlatform());
      expect(s.activeOrUnknown, isFalse);

      await prefs.reload();
      expect(
        prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive),
        isFalse,
      );
    });

    test('most nepřepisuje ostatní oprávnění (částečný zápis)', () async {
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermNotifications: true,
        MonitorHeartbeatReporter.prefPermBattery: true,
        MonitorHeartbeatReporter.prefPermExactAlarms: false,
      });

      await AlarmDndService.refresh(platform: _FakeDndPlatform(granted: true));

      await prefs.reload();
      expect(
        prefs.getBool(MonitorHeartbeatReporter.prefPermNotifications),
        isTrue,
      );
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermBattery), isTrue);
      expect(
        prefs.getBool(MonitorHeartbeatReporter.prefPermExactAlarms),
        isFalse,
      );
    });
  });

  // ───────────────────────────────────────────────────────────────────────
  group('Dexcom-only uživatel nesmí dostat Libre hlášku', () {
    test('server bez čerstvých dat má VLASTNÍ kód, ne „senzor neposílá data"',
        () {
      final label = bgMonitorErrorLabel('server_no_readings');
      expect(label.toLowerCase(), isNot(contains('libre')));
      expect(label.toLowerCase(), isNot(contains('senzor')));
      expect(label, contains('server'));
    });

    test('serverové kódy nikde nezmiňují Libre', () {
      for (final code in <String>[
        'server_no_readings',
        'server_pull_exception',
        'server_http_500',
        'push_http_502',
        'no_backend_token',
      ]) {
        expect(
          bgMonitorErrorLabel(code).toLowerCase(),
          isNot(contains('libre')),
          reason: '$code je o serverové cestě, ne o LibreLinkUpu',
        );
      }
    });

    test('libreovské kódy přiznají, že jde o LibreLinkUp cestu', () {
      // ⛔ Dřív se `llu_no_data` i `no_readings` překládaly jako „senzor
      // neposílá data" — u majitele s Dexcomem to ukazovalo na senzor, který
      // v telefonu nikdy nebyl.
      for (final code in <String>['llu_no_data', 'no_readings']) {
        final label = bgMonitorErrorLabel(code);
        expect(label, contains('LibreLinkUp'));
        expect(
          label.toLowerCase(),
          isNot(contains('senzor neposílá')),
          reason: '$code nesmí tvrdit poruchu senzoru',
        );
      }
    });

    test('zdroj čtení se pozná jen na POZITIVNÍ důkaz', () {
      expect(BackgroundCgmService.isDexcomSource('dexcom_g7'), isTrue);
      expect(BackgroundCgmService.isDexcomSource('DEXCOM_ONE_PLUS'), isTrue);
      // ⛔ Neznámý / chybějící zdroj NENÍ důkaz — zbytkové LLU zrcadlo se
      // na něj zahodit nesmí (mohl by to být Libre přes serverový poller).
      expect(BackgroundCgmService.isDexcomSource(null), isFalse);
      expect(BackgroundCgmService.isDexcomSource('server'), isFalse);
      expect(BackgroundCgmService.isDexcomSource('libre_api'), isFalse);
    });
  });
}

/// Nativní strana bez Androidu — odpovídá jasně (`true`/`false`).
class _FakeDndPlatform implements AlarmDndPlatform {
  _FakeDndPlatform({required this.granted});

  final bool granted;
  bool created = false;

  @override
  Future<bool?> isPolicyAccessGranted() async => granted;

  @override
  Future<bool?> openPolicyAccessSettings() async => true;

  @override
  Future<bool?> ensureBypassChannel() async {
    if (granted) created = true;
    return created;
  }

  @override
  Future<bool?> isBypassChannelReady() async => created;
}

/// Kanál není k dispozici (chybí plugin / background isolát) → výjimka.
class _ThrowingDndPlatform implements AlarmDndPlatform {
  @override
  Future<bool?> isPolicyAccessGranted() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool?> openPolicyAccessSettings() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool?> ensureBypassChannel() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool?> isBypassChannelReady() async =>
      throw StateError('nativní strana selhala (simulace)');
}

/// Kanál odpoví `null` (starší nativní implementace, jiný isolát) — nesmí se
/// to překlopit na `false`.
class _SilentDndPlatform implements AlarmDndPlatform {
  @override
  Future<bool?> isPolicyAccessGranted() async => null;

  @override
  Future<bool?> openPolicyAccessSettings() async => null;

  @override
  Future<bool?> ensureBypassChannel() async => null;

  @override
  Future<bool?> isBypassChannelReady() async => null;
}
