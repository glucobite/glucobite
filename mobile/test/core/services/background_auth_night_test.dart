import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/background_monitor_watchdog.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';

/// ════════════════════════════════════════════════════════════════════════
/// AUTH-NIGHT (2026-08-30): NOČNÍ ALARMOVÁ CESTA NESMÍ SKONČIT TICHEM.
///
/// Kontext: majitel má jen Dexcom (Libre vypnutý). Bez LLU creds background
/// smyčka nečte ze senzoru přímo — dělá `GET /glucose/readings/` s backend
/// tokenem ze zabezpečeného úložiště. **Ten token je jediná věc, která
/// v noci stojí mezi ním a vyhodnocením hypoglykémie.**
///
/// Do 8/2026 se cyklus bez tokenu jen otočil a `return`nul:
///   * bez fetche, bez vyhodnocení prahů,
///   * `countAsFailure: false` → počítadlo chyb zůstalo na nule,
///   * pojistka mrtvého muže měla heartbeat z HORNÍ části cyklu, takže se
///     poslušně odsouvala o dalších 45 minut — donekonečna.
/// Uživatel se to dozvěděl až ráno, když appku otevřel.
///
/// Testy níž hlídají, že se každý z těch tří mechanismů chová opačně.
/// ════════════════════════════════════════════════════════════════════════
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  final t0 = DateTime(2026, 8, 30, 2, 15); // 2:15 v noci — ta pravá chvíle

  group('klasifikace „nemám použitelný backend token"', () {
    test('odhlášený uživatel = konfigurační stav (nezvyšuje počítadlo chyb)',
        () {
      final v = BackgroundCgmService.classifyMissingBackendToken(
        secureReadFailed: false,
      );
      expect(v.code, 'no_backend_token');
      expect(v.countAsFailure, isFalse);
    });

    test(
        '⛔ nečitelné úložiště = PORUCHA, ne konfigurace '
        '(tohle je ten reálný noční scénář: access i refresh token '
        'leží v TÉMŽE úložišti, takže když je nečitelné, je nečitelné obojí)',
        () {
      final v = BackgroundCgmService.classifyMissingBackendToken(
        secureReadFailed: true,
      );
      expect(v.code, 'secure_storage_unreadable');
      expect(
        v.countAsFailure,
        isTrue,
        reason: 'porucha se MUSÍ počítat do bg_consecutive_failures — jinak '
            'diagnostika i UI ukazují nulu a stav vypadá zdravě',
      );
    });

    test('oba stavy jsou ROZLIŠITELNÉ (dřív obojí = "no_backend_token")', () {
      final a = BackgroundCgmService.classifyMissingBackendToken(
        secureReadFailed: false,
      );
      final b = BackgroundCgmService.classifyMissingBackendToken(
        secureReadFailed: true,
      );
      expect(a.code, isNot(b.code));
    });
  });

  group('pojistka mrtvého muže se nasazuje AŽ PŘI DODÁNÍ dat', () {
    test('⛔ REGRESE: cyklus BEZ dat pojistku NEODSOUVÁ (jinak mlčí navěky)',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool('bgcgm_enabled', true);
      final gw = _FakeGateway();

      // Přesně ten cyklus, co spadl na nečitelném tokenu: otočil se, ale
      // nepřinesl ANI JEDEN bod a nevyhodnotil ANI JEDEN práh.
      await BackgroundCgmService.armWatchdogOnDelivery(
        prefs,
        const <Map<String, dynamic>>[],
        gateway: gw,
        now: t0,
      );

      expect(gw.scheduleCalls, 0);
      expect(
        BackgroundMonitorWatchdog.armedFor(prefs),
        isNull,
        reason: 'prázdný cyklus se NESMÍ tvářit jako zdraví — budík musí '
            'doběhnout a uživatele vzbudit',
      );
    });

    test('cyklus S daty pojistku odsune (zdravý stav = žádný poplach)',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool('bgcgm_enabled', true);
      final gw = _FakeGateway();

      await BackgroundCgmService.armWatchdogOnDelivery(
        prefs,
        _readings,
        gateway: gw,
        now: t0,
      );

      expect(gw.scheduleCalls, 1);
      expect(
        BackgroundMonitorWatchdog.armedFor(prefs),
        t0.add(BackgroundMonitorWatchdog.timeout),
      );
    });

    test('monitoring vypnutý uživatelem → nenasazovat (žádný planý poplach)',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool('bgcgm_enabled', false);
      final gw = _FakeGateway();

      await BackgroundCgmService.armWatchdogOnDelivery(
        prefs,
        _readings,
        gateway: gw,
        now: t0,
      );

      expect(gw.scheduleCalls, 0);
    });

    test('selhání plánovače nesmí shodit smyčku, kterou hlídá', () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool('bgcgm_enabled', true);

      await BackgroundCgmService.armWatchdogOnDelivery(
        prefs,
        _readings,
        gateway: _FakeGateway(throwOnSchedule: true),
        now: t0,
      );
      // Nesmí hodit; značka se nezapíše (nelžeme si, že hlídáme).
      expect(BackgroundMonitorWatchdog.armedFor(prefs), isNull);
    });
  });

  group('uživatel se to MUSÍ mít šanci dozvědět (text notifikace)', () {
    test('nečitelné úložiště → vlastní hláška, která říká, že alarmy neběží',
        () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: 1,
        tokenFaultCode: 'secure_storage_unreadable',
      );
      expect(n.body, contains('NEFUNGUJÍ'));
      expect(n.body, contains('zabezpečené přihlášení'));
      expect(
        n.title,
        isNot(contains('Senzor není připojený')),
        reason: 'senzor JE připojený — lhát o příčině by uživatele poslalo '
            'opravovat něco jiného',
      );
    });

    test('odhlášen (čitelné úložiště, jen tam nic není) → jiná hláška', () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: 1,
        tokenFaultCode: 'no_backend_token',
      );
      expect(n.body, contains('NEFUNGUJÍ'));
      expect(n.body, contains('přihlášen'));
    });

    test('token má PŘEDNOST před ostatními příznaky (je přísně horší stav)',
        () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: 1,
        loginFailedAt: 1,
        tokenUnavailableAt: 1,
        tokenFaultCode: 'secure_storage_unreadable',
      );
      expect(n.title, 'Alarmy se nevyhodnocují — otevřete GlucoBite');
    });

    test('bez tokenového příznaku zůstávají původní hlášky beze změny', () {
      expect(
        BackgroundCgmService.cgmDisconnectNotice(
          resetAt: 1,
          loginFailedAt: null,
          tokenUnavailableAt: null,
          tokenFaultCode: null,
        ).body,
        contains('Zabezpečené úložiště bylo resetováno'),
      );
      expect(
        BackgroundCgmService.cgmDisconnectNotice(
          resetAt: null,
          loginFailedAt: 1,
          tokenUnavailableAt: null,
          tokenFaultCode: null,
        ).body,
        contains('Dexcom'),
      );
      expect(
        BackgroundCgmService.cgmDisconnectNotice(
          resetAt: null,
          loginFailedAt: null,
          tokenUnavailableAt: null,
          tokenFaultCode: null,
        ).body,
        contains('Není přihlášený žádný senzor'),
      );
    });

    test('žádná varianta nesmí být prázdná (tichá notifikace = ticho)', () {
      for (final code in <String?>[
        null,
        'no_backend_token',
        'secure_storage_unreadable',
      ]) {
        for (final tok in <int?>[null, 1]) {
          final n = BackgroundCgmService.cgmDisconnectNotice(
            resetAt: null,
            loginFailedAt: null,
            tokenUnavailableAt: tok,
            tokenFaultCode: code,
          );
          expect(n.title.trim(), isNotEmpty);
          expect(n.body.trim(), isNotEmpty);
        }
      }
    });
  });
}

const _readings = <Map<String, dynamic>>[
  {
    'value': 3.4,
    'timestamp': '2026-08-30T00:10:00.000Z',
    'source': 'dexcom_share',
    'idempotency_key': 'dexcom_1',
  },
];

class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.throwOnSchedule = false});

  final bool throwOnSchedule;

  int scheduleCalls = 0;
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final List<int> shown = <int>[];

  @override
  Future<void> show(int id, NotificationSpec spec) async => shown.add(id);

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    if (throwOnSchedule) throw StateError('plánovač selhal (simulace)');
    scheduleCalls++;
    scheduled[id] = fireAt;
    return true;
  }

  @override
  Future<void> cancel(int id) async => scheduled.remove(id);

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
