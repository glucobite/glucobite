// V4-OPRAVY (revize V4, 26. 9. 2026) — staré tlačítko po aktualizaci
// (nález 1 + 7), staré „Odložit" o dny později (nález 6), přepnutí účtu
// × FGS isolate (nález 4) a „Upravit zbývající" beze změny (nález 9).
//
// ⭐ Každý ⭐ test na kódu PŘED opravou spadne — důvod je napsaný u testu.
// ⛔ Dávka se z notifikace NIKDY nevkládá (DK11: nic nezmizí potichu, ale
// ani nic nevznikne samo). ⛔ Alarmy glykémie se netýkají (jiná ID).
//
//     cd mobile && flutter test test/core/services/v4_opravy_notifikace_ucet_2026_09_26_test.dart
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/sensor_reminder_service.dart';
import 'package:mobile/core/utils/async_cache.dart';
import 'package:mobile/presentation/pages/insulin/insulin_pens_page.dart';

class _MockTrezor extends Mock implements FlutterSecureStorage {}

/// Brána na oko. [selzeShow] = zobrazení „nejde" (např. background isolate
/// bez inicializovaného pluginu). [poZruseni] = háček po `cancel(id)`.
class _Brana implements NotificationGateway {
  _Brana({this.selzeShow = false});

  bool selzeShow;
  final Map<int, NotificationSpec> shown = <int, NotificationSpec>{};
  final Map<int, DateTime> aktivni = <int, DateTime>{};
  final List<int> zruseno = <int>[];
  Future<void> Function(int id)? poZruseni;
  Future<void> Function(int id)? poNasazeni;

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    if (selzeShow) throw StateError('plugin v tomhle isolatu nejde');
    shown[id] = spec;
  }

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    aktivni[id] = fireAt;
    final h = poNasazeni;
    if (h != null) await h(id);
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    zruseno.add(id);
    aktivni.remove(id);
    final h = poZruseni;
    if (h != null) await h(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => aktivni.keys.toSet();
}

String _payload(Map<String, Object> m) => jsonEncode(m);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 1 — stará tile „Uložit dávku" / „Vyměnil jsem…" po aktualizaci
  // ═════════════════════════════════════════════════════════════════════
  group('⭐ nález 1: staré tlačítko po aktualizaci ⇒ informace, ⛔ ne ticho',
      () {
    test(
        '⭐ „Uložit dávku" na staré tile (appka se neotevře) ⇒ HNED informace '
        '7010 „NEULOŽILA", ⛔ žádná dávka', () async {
      // Dnes by spadl: handler stisk jen zapamatoval jako klepnutí (TTL
      // 10 min) — žádný příznak, žádná informace ⇒ uživatel si myslí, že
      // dávku uložil; v deníku chybí, IOB je podhodnocené.
      final brana = _Brana();
      await handleNotificationTap(
        _payload(<String, Object>{'kind': 'insulin_dose', 'histId': 'h1'}),
        actionId: 'dose_save',
        gateway: brana,
        now: DateTime(2026, 9, 26, 20, 5),
      );

      final info = brana.shown[InsulinDoseReminderService.notSavedInfoNotifId];
      expect(info, isNotNull, reason: 'DK11: nic nezmizí potichu');
      expect(info!.title, contains('NEULOŽILA'));
      expect(info.body, contains('20:05'));
      expect(
        NotificationCenter.tapTargetFor(info.payload),
        NotifTapTarget.zapisDavky,
      );
      final prefs = await SharedPreferences.getInstance();
      // Ukázáno ⇒ příznak pryč (při dalším startu se neopakuje).
      expect(prefs.get(InsulinDoseReminderService.kStareUlozitMs), isNull);
      // ⛔ Starý příznak auto-logu dávky nevznikl.
      expect(prefs.get(InsulinDoseReminderService.kPendingSave), isNull);
    });

    test(
        '⭐ informaci nejde ukázat hned (background isolate) ⇒ příznak zůstane '
        'a informace přijde při dalším otevření appky', () async {
      // Dnes by spadl: žádný příznak ⇒ `uklidStarychPriznaku` nic nenajde.
      final vPozadi = _Brana(selzeShow: true);
      await handleNotificationTap(
        _payload(<String, Object>{'kind': 'insulin_dose'}),
        actionId: 'dose_save',
        gateway: vPozadi,
        now: DateTime(2026, 9, 26, 20, 5),
      );
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.get(InsulinDoseReminderService.kStareUlozitMs), isNotNull);

      final priOtevreni = _Brana();
      final bylo = await InsulinDoseReminderService.uklidStarychPriznaku(
        prefs,
        gateway: priOtevreni,
      );
      expect(bylo, isTrue);
      expect(
        priOtevreni.shown[InsulinDoseReminderService.notSavedInfoNotifId]
            ?.title,
        contains('NEULOŽILA'),
      );
      expect(prefs.get(InsulinDoseReminderService.kStareUlozitMs), isNull);
    });

    test('při dalším startu, kdy zobrazení pořád nejde, příznak ⛔ nezmizí',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        InsulinDoseReminderService.kStareUlozitMs: 1790000000000,
      });
      final prefs = await SharedPreferences.getInstance();
      await InsulinDoseReminderService.uklidStarychPriznaku(
        prefs,
        gateway: _Brana(selzeShow: true),
      );
      expect(prefs.get(InsulinDoseReminderService.kStareUlozitMs), isNotNull);
    });

    test('⭐ staré „Odložit" po aktualizaci ⇒ připomínka o 1 h od stisku',
        () async {
      // Dnes by spadl: stisk se jen zapamatoval jako klepnutí ⇒ o odložení
      // nikdo neví a večerní pomalý inzulin už nikdo nepřipomene.
      final stisk = DateTime(2026, 9, 26, 20, 5);
      await handleNotificationTap(
        _payload(<String, Object>{'kind': 'insulin_dose'}),
        actionId: 'dose_snooze',
        gateway: _Brana(),
        now: stisk,
      );
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(InsulinDoseReminderService.kSnoozeUntilMs),
        stisk.add(const Duration(hours: 1)).millisecondsSinceEpoch,
      );
    });

    test(
        '⭐ „Vyměnil jsem náplň" na staré tile ⇒ informace „NEZAPSALA" na '
        'VLASTNÍM ID (ne „Dochází…"), ⛔ náplň se nenuluje', () async {
      // Dnes by spadl: nic se neukáže (handler jen „klepnutí").
      final brana = _Brana();
      await handleNotificationTap(
        _payload(<String, Object>{'kind': 'insulin_low', 'penId': 'P1'}),
        actionId: 'cartridge_changed',
        gateway: brana,
      );
      final info = brana.shown[InsulinCartridgeReminderService.infoNaplnNotifId];
      expect(info?.title, contains('NEZAPSALA'));
      expect(
        NotificationCenter.tapTargetFor(info?.payload),
        NotifTapTarget.peroNaplin,
      );
      expect(
        brana.shown.containsKey(InsulinCartridgeReminderService.notifIdFor('P1')),
        isFalse,
      );
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getKeys().where((k) => k.contains('pending_action')),
        isEmpty,
        reason: '⛔ starý příznak, ze kterého se dřív nulovala náplň',
      );
    });

    test(
        '⭐ „Vyměnil jsem jehlu" v pozadí nejde ukázat ⇒ při otevření appky '
        'informace s názvem pera', () async {
      await handleNotificationTap(
        _payload(<String, Object>{'kind': 'insulin_needle', 'penId': 'P1'}),
        actionId: 'needle_changed',
        gateway: _Brana(selzeShow: true),
      );
      final prefs = await SharedPreferences.getInstance();
      final brana = _Brana();
      final pocet = await InsulinCartridgeReminderService.uklidStarychAkci(
        prefs,
        gateway: brana,
        pens: const <PenConfig>[
          PenConfig(penId: 'P1', name: 'Fiasp', insulinType: 'rapid'),
        ],
      );
      expect(pocet, 1);
      final info = brana.shown[InsulinCartridgeReminderService.infoJehlaNotifId];
      expect(info?.title, contains('jehly se NEZAPSALA'));
      expect(info?.body, contains('„Fiasp"'));
      expect(
        prefs.getKeys().where(
              (k) => k.startsWith(
                InsulinCartridgeReminderService.stareVymenaJehlaPrefix,
              ),
            ),
        isEmpty,
      );
    });

    test('staré „Odložit" u náplně se jen ignoruje (upozornění přijde dřív)',
        () async {
      final brana = _Brana();
      await handleNotificationTap(
        _payload(<String, Object>{'kind': 'insulin_low', 'penId': 'P1'}),
        actionId: 'snooze_tomorrow',
        gateway: brana,
      );
      expect(brana.shown, isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('insulin_low_snooze_P1'), isNull);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 7 — informace „NEZAPSALA" má vlastní ID
  // ═════════════════════════════════════════════════════════════════════
  test('⭐ nález 7: informace ze STARÉHO příznaku jde na vlastní ID', () async {
    // Dnes by spadl: šla na `notifIdFor(penId)` = tile „Dochází…", kterou
    // v tomtéž `checkPendingOnStartup` hned přepsal `evaluateAfterDose`.
    SharedPreferences.setMockInitialValues(<String, Object>{
      '${InsulinCartridgeReminderService.legacyLowActionPrefix}P1': 'changed',
    });
    final prefs = await SharedPreferences.getInstance();
    final brana = _Brana();
    await InsulinCartridgeReminderService.uklidStarychAkci(
      prefs,
      gateway: brana,
    );
    expect(
      brana.shown.keys,
      <int>[InsulinCartridgeReminderService.infoNaplnNotifId],
    );
    expect(
      InsulinCartridgeReminderService.infoNaplnNotifId,
      isNot(InsulinCartridgeReminderService.notifIdFor('P1')),
    );
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 6 — staré „Odložit" (příznak bez času) převedené o dny později
  // ═════════════════════════════════════════════════════════════════════
  group('nález 6: staré „Odložit" z příznaku bez času', () {
    test(
        '⭐ appka otevřena až DRUHÝ DEN v 10:00 (připomínka ve 20:00) ⇒ ⛔ žádná '
        'připomínka „aplikuj 10 U", jen informace', () async {
      // Dnes by spadl: odložení o 1 h od otevření ⇒ v 11:00 „aplikuj 10 U
      // (pomalý)" — v nezvyklou dobu, riziko DVOJÍ dávky pomalého inzulinu.
      SharedPreferences.setMockInitialValues(<String, Object>{
        InsulinDoseReminderService.kEnabled: true,
        InsulinDoseReminderService.kHour: 20,
        InsulinDoseReminderService.kMinute: 0,
        InsulinDoseReminderService.kPendingSnooze: true,
      });
      final prefs = await SharedPreferences.getInstance();
      final brana = _Brana();

      await InsulinDoseReminderService.uklidStarychPriznaku(
        prefs,
        gateway: brana,
        now: DateTime(2026, 9, 27, 10),
      );

      expect(prefs.getInt(InsulinDoseReminderService.kSnoozeUntilMs), isNull);
      expect(prefs.get(InsulinDoseReminderService.kPendingSnooze), isNull);
      expect(
        brana.shown[InsulinDoseReminderService.odlozeniNeprevedenoNotifId]
            ?.title,
        contains('NEPŘEVEDLA'),
      );
    });

    test('krátce po plánovaném čase (20:40) ⇒ odložení o 1 h jako dřív',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        InsulinDoseReminderService.kEnabled: true,
        InsulinDoseReminderService.kHour: 20,
        InsulinDoseReminderService.kMinute: 0,
        InsulinDoseReminderService.kPendingSnooze: true,
      });
      final prefs = await SharedPreferences.getInstance();
      final now = DateTime(2026, 9, 26, 20, 40);
      await InsulinDoseReminderService.uklidStarychPriznaku(
        prefs,
        gateway: _Brana(),
        now: now,
      );
      expect(
        prefs.getInt(InsulinDoseReminderService.kSnoozeUntilMs),
        now.add(const Duration(hours: 1)).millisecondsSinceEpoch,
      );
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 9 — „Upravit zbývající" → OK beze změny nesmí vynulovat dluh
  // ═════════════════════════════════════════════════════════════════════
  group('nález 9: dluh odečtu jen při skutečné korekci', () {
    const pen = PenConfig(
      penId: 'P1',
      name: 'Fiasp',
      insulinType: 'rapid',
      trackingEnabled: true,
      cartridgeFullU: 300,
      cartridgeRemainingU: 100,
    );

    test(
        '⭐ OK s nezměněnými 100 U ⇒ dluh se ⛔ nevynuluje (dluh 8 U, sken '
        'ho má odečíst ⇒ 92 U, ne 100 U)', () {
      // Dnes by spadl: `_onCorrectRemaining` nastavil příznak korekce
      // i bez změny hodnoty (a `opravitZbyvajici` neexistuje).
      final draft = PenCartridgeEditState(pen)..opravitZbyvajici(100);
      expect(draft.remainingU, 100);
      expect(draft.nulovatDluhPoUlozeni, isFalse);
    });

    test('skutečná korekce 100 → 120 U ⇒ dluh se vynuluje (O45 dál platí)',
        () {
      final draft = PenCartridgeEditState(pen)..opravitZbyvajici(120);
      expect(draft.remainingU, 120);
      expect(draft.nulovatDluhPoUlozeni, isTrue);
    });

    test('záporné číslo se ořízne na 0 (jako dřív)', () {
      final draft = PenCartridgeEditState(pen)..opravitZbyvajici(-5);
      expect(draft.remainingU, 0);
      expect(draft.nulovatDluhPoUlozeni, isTrue);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // Nález 4 — přepnutí účtu × FGS isolate (budík účtu A se znovu nasadí)
  // ═════════════════════════════════════════════════════════════════════
  group('⭐ nález 4: připomínka účtu A ⛔ nepřijde účtu B', () {
    Future<SharedPreferences> ucetA() async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 1,
        InsulinDoseReminderService.kEnabled: true,
        InsulinDoseReminderService.kHour: 20,
        InsulinDoseReminderService.kMinute: 0,
        InsulinDoseReminderService.kUnits: 10.0,
        InsulinDoseReminderService.kType: 'long',
      });
      return SharedPreferences.getInstance();
    }

    test(
        '⭐ úklid účtu proběhne PRÁVĚ během nasazování budíků (FGS) ⇒ na '
        'konci nevisí žádný budík účtu A', () async {
      // Dnes by spadl: `ensureAlarmArmed` po nasazení nic neověřoval ⇒
      // budíky 4500 + 7001–7006 účtu A zůstaly v AlarmManageru a účtu B
      // ve 20:00 přišlo „aplikuj 10 U".
      final prefs = await ucetA();
      final brana = _Brana();
      var uklizeno = false;
      brana.poNasazeni = (id) async {
        if (uklizeno || id != InsulinDoseReminderService.notifId) return;
        uklizeno = true;
        // Hlavní isolate právě smazal prefs účtu A a přihlásil účet B.
        for (final k in prefs.getKeys().toList()) {
          if (k.startsWith('insulin_dose_')) await prefs.remove(k);
        }
        await prefs.setInt(AccountScope.prefKeyActiveAccountUserId, 2);
      };

      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: brana,
        now: DateTime(2026, 9, 26, 12),
      );

      expect(uklizeno, isTrue);
      expect(brana.aktivni, isEmpty, reason: 'cizí připomínka nesmí viset');
    });

    test(
        '⭐ smyčka na pozadí při VYPNUTÉ připomínce zruší budíky, které '
        'ještě visí (nasazené v okně přepnutí)', () async {
      // Dnes by spadl: `_checkDailyDoseReminder` při `!enabled` jen
      // `return` ⇒ budík zůstal.
      final prefs = await ucetA();
      final brana = _Brana();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: brana,
        now: DateTime(2026, 9, 26, 12),
      );
      expect(brana.aktivni, isNotEmpty);
      // Úklid účtu smazal `insulin_dose_*` (markery budíků ne).
      for (final k in prefs.getKeys().toList()) {
        if (k.startsWith('insulin_dose_')) await prefs.remove(k);
      }

      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: brana,
        now: DateTime(2026, 9, 26, 12, 5),
      );

      expect(brana.aktivni, isEmpty);
    });

    test('bez stopy nasazení smyčka při vypnuté připomínce na platformu nesahá',
        () async {
      final prefs = await SharedPreferences.getInstance();
      final brana = _Brana();
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: brana,
        now: DateTime(2026, 9, 26, 12, 5),
      );
      expect(brana.zruseno, isEmpty, reason: 'baterie');
    });

    test(
        '⭐ FGS nasadí budík mezi prvním zrušením a smazáním prefs ⇒ úklid ho '
        'zruší ještě jednou', () async {
      // Dnes by spadl: úklid rušil budíky JEN jednou (před smazáním prefs)
      // ⇒ budík nasazený v mezeře zůstal viset.
      await ucetA();
      final brana = _Brana();
      var fgsNasadil = false;
      brana.poZruseni = (id) async {
        // Poslední krok PRVNÍHO rušení je pizza (30) — ještě před smazáním
        // prefs. FGS isolate se starými prefs (enabled=true) v tu chvíli
        // budík připomínky dávky znovu nasadí.
        if (fgsNasadil || id != 30) return;
        fgsNasadil = true;
        brana.aktivni[InsulinDoseReminderService.notifId] =
            DateTime(2026, 9, 26, 20);
      };
      final trezor = _MockTrezor();
      when(() => trezor.delete(key: any(named: 'key')))
          .thenAnswer((_) async {});
      PizzaEffectReminderService.gatewayOverride = brana;
      addTearDown(() {
        PizzaEffectReminderService.gatewayOverride = null;
        AsyncTtlCache.clear();
      });

      await AccountSwitchCleanup.smazOsobniNastaveni(
        trezor: trezor,
        brana: brana,
      );

      expect(fgsNasadil, isTrue);
      expect(
        brana.aktivni.containsKey(InsulinDoseReminderService.notifId),
        isFalse,
      );
      // ⛔ DK5: úklid pořád ruší jen ID připomínek, ne alarmy glykémie.
      expect(
        brana.zruseno.toSet(),
        <int>{4500, 7001, 7002, 7003, 7004, 7005, 7006, 7007, 42, 50, 51, 30},
      );
    });

    test(
        '⭐ nález 11: připomínka konce senzoru účtu A (fronta 6100+) po '
        'přepnutí zmizí', () async {
      // Dnes by spadl: úklid frontu senzoru nerušil ⇒ účtu B přišlo
      // „senzor končí za 1 den" na senzor předchozího člověka.
      await ucetA();
      final idSenzoru = SensorReminderService.notifIdFor(1);
      await ScheduledNotificationQueue.enqueue(
        id: idSenzoru,
        fireAt: DateTime(2026, 9, 30, 9),
        title: '⏳ Senzor končí za 1 den',
        body: 'Libre 3 účtu A',
        channelId: 'sensor_expiry',
        channelName: 'Senzor',
        gateway: _Brana(),
      );
      final trezor = _MockTrezor();
      when(() => trezor.delete(key: any(named: 'key')))
          .thenAnswer((_) async {});
      final brana = _Brana();
      PizzaEffectReminderService.gatewayOverride = brana;
      addTearDown(() {
        PizzaEffectReminderService.gatewayOverride = null;
        AsyncTtlCache.clear();
      });

      await AccountSwitchCleanup.smazOsobniNastaveni(
        trezor: trezor,
        brana: brana,
      );

      final prefs = await SharedPreferences.getInstance();
      final fronta = prefs.getString(ScheduledNotificationQueue.kQueueKey);
      final idVeFronte = fronta == null
          ? const <int>[]
          : <int>[
              for (final e in jsonDecode(fronta) as List<dynamic>)
                ((e as Map<String, dynamic>)['id'] as num).toInt(),
            ];
      expect(idVeFronte, isNot(contains(idSenzoru)));
    });
  });
}
