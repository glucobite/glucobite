import 'dart:convert';
import 'dart:developer' as dev;

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';

import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/sensor_session_service.dart';

/// Notifikace „senzoru končí životnost" — s předstihem 2 dny a 1 den.
///
/// Návrh: `docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md` §3b
/// („To je přesně ono, proč se to dělá.")
///
/// ⚠️ CESTA: notifikace se **plánují do [ScheduledNotificationQueue]**, kterou
/// vystřeluje background loop (`BackgroundCgmService._bgSyncCGM`, à ~5 min) —
/// stejná spolehlivá cesta jako docházející náplň pera a připomínka tlaku.
/// ZÁMĚRNĚ se nesahá do glukózových alarmů ani do CGM pipeline: tahle služba
/// jen zapisuje položky do fronty v SharedPreferences a nic jiného.
///
/// ⚠️ ŽÁDNÁ AKČNÍ TLAČÍTKA. „Vyměnil jsem senzor" by z notifikace muselo
/// zapsat session + nabídnout odečet zásob, jenže odečet se MUSÍ ptát
/// (fail-safe = neodečíst) a to z background isolatu nejde. Klepnutí na
/// notifikaci proto jen otevře appku.
///
/// ⚠️ SOUBĚŽNÉ SENZORY (8/2026): běží-li Libre i Dexcom zároveň, dostane
/// **každý svoji připomínku na vlastním ID** — viz [notifIdFor].
///
/// ═══════════════════════════════════════════════════════════════════════
/// ⚠️ VĚDOMĚ NEOPRAVENO: připomínka nezná „živost" senzoru
///
/// Připomínka „senzoru zbývají 2 dny" se plánuje pro **každou zaznamenanou
/// běžící session**, bez ohledu na to, jestli z ní reálně chodí data. Kdo si
/// senzor sundá a výměnu nezaznamená, dostane budík na senzor, který nenosí.
/// Ztlumit to pravidlem [SensorSessionService.isSupersededByLiveSensor] jde
/// jen zdánlivě — posouzeno znovu 2026-08-28 a **neděláme to**:
///
///  1. **Rozhodnutí by muselo padnout v čase VYSTŘELENÍ, ne plánování.**
///     Ve chvíli, kdy se připomínka plánuje (uživatel zadá výměnu), senzor
///     ještě měří — mrtvý je až o 12 dní později. Gate při plánování by tedy
///     ten případ minul. Vystřelení řeší [ScheduledNotificationQueue.drain],
///     což je SPOLEČNÁ doručovací cesta pro všechny časované notifikace
///     (N-ALARM: přesný OS budík + záložní smyčka, cross-isolate nároky,
///     write-ahead `fired` markery). Podmíněné mlčení uvnitř téhle cesty je
///     přesně ten druh zásahu, po kterém tiše zmizí i něco jiného.
///  2. **Periodické přeplánování to nespraví, rozbije.** [rescheduleAll]
///     začíná [cancelAll] a `ScheduledNotificationQueue.cancel` zavírá i UŽ
///     ZOBRAZENOU notifikaci. Volat to pravidelně (třeba při každém načtení
///     dashboardu) by uživateli mazalo připomínku z lišty dřív, než si jí
///     všimne. Proto se přeplánovává jen po VĚDOMÉ změně (úprava session)
///     a po obnově ze serveru — viz volající.
///  3. **Cena chyby je nesymetrická.** Falešná připomínka = šum. Ztracená
///     připomínka = uživatel zůstane bez senzoru. Dokud nemáme gate, který
///     se nedá splést, platí hlasitější varianta.
///
/// Co ten šum reálně tlumí: přeteklá session už žádnou notifikaci neplánuje
/// (oba prahy jsou v minulosti, viz `fireAt.isAfter(now)`), takže „budíky
/// donekonečna" nehrozí — jde nejvýš o dvě upozornění na konci životnosti
/// senzoru, který uživatel nenosí. Zbytek řeší UI: dashboard takový senzor
/// vůbec nezobrazí a hub u něj mlčí o výměně.
///
/// Otevřené v `docs/BACKLOG.md` (SENZ-2).
/// ═══════════════════════════════════════════════════════════════════════
class SensorReminderService {
  const SensorReminderService();

  static const String channelId = 'sensor_expiry';
  static const String channelName = 'Konec životnosti senzoru';
  static const String channelDesc =
      'Upozornění pár dní před koncem životnosti CGM senzoru';

  /// Začátek vyhrazeného pásma ID (6100–6999). Obsazená pásma jinde:
  /// 4000–4999 náplň pera (vč. 4500 připomínky dávky), 5000–5999 jehla,
  /// 5200+ docházející zásoby, 7000+ následné výskyty připomínky dávky,
  /// 30/41/42/50/51/321/322/888 jednotlivé.
  static const int _baseNotifId = 6100;

  /// Rozestup ID mezi SLOTY souběžných senzorů.
  ///
  /// ⚠️ MUSÍ být větší než největší práh v `notifyDaysBefore` (dnes 2), jinak
  /// by ID sousedních slotů splynula a jedna připomínka by přepsala druhou
  /// (stejné ID = jedna tile = zmeškaná výměna). 10 dává rezervu i kdyby
  /// prahy přibyly (např. 3 dny předem).
  static const int slotStride = 10;

  /// Kolik souběžných senzorů dostane připomínky.
  ///
  /// Strop je tu kvůli [cancelAll], které naslepo čistí CELÉ pásmo — s větším
  /// číslem by každá změna dělala zbytečné desítky platform callů. Reálně jsou
  /// v provozu dva (Libre + Dexcom); 6 je pohodlná rezerva a i s ní se vejdeme
  /// do 6100–6162, tedy hluboko pod 7000.
  static const int maxTrackedSensors = 6;

  /// Stabilní ID notifikace: [slot] = pořadí souběžného senzoru (0..
  /// [maxTrackedSensors]−1), [daysBefore] = práh předstihu.
  ///
  /// ⚠️ Slot 0 dává 6101/6102 — přesně ta ID, na kterých připomínka jezdila
  /// před souběžnými senzory. Kdo má senzor jeden, má tedy i po aktualizaci
  /// TOTÉŽ ID: už nasazený budík se korektně nahradí místo aby zůstal viset.
  static int notifIdFor(int daysBefore, {int slot = 0}) =>
      _baseNotifId + slot * slotStride + daysBefore;

  /// Přeplánuj upozornění podle [session] (jeden senzor).
  ///
  /// Tenká obálka nad [rescheduleAll] — zůstává kvůli volajícím, kteří o
  /// souběžných senzorech nevědí. ⚠️ Volá se přes ni jen tehdy, když opravdu
  /// běží jediný senzor: seznam je zdroj pravdy a [rescheduleAll] všechno
  /// ostatní v pásmu ruší.
  Future<void> reschedule(SensorSession? session) => rescheduleAll(
        session == null ? const <SensorSession>[] : <SensorSession>[session],
      );

  /// Přeplánuj upozornění pro VŠECHNY běžící senzory. Volá se po KAŽDÉ změně
  /// (výměna, přidání druhého senzoru, úprava času/délky, smazání).
  ///
  /// Prahy v minulosti se přeskakují (zpětné zadání staré výměny nesmí
  /// vystřelit notifikaci hned).
  ///
  /// Pořadí slotů je dané ČASEM NASAZENÍ vzestupně (nejstarší senzor = slot 0),
  /// takže přidání druhého senzoru nepřehází ID tomu prvnímu. I kdyby se
  /// pořadí změnilo, [cancelAll] napřed vyčistí celé pásmo, takže po sobě
  /// nezůstane osiřelý budík.
  Future<void> rescheduleAll(List<SensorSession> sessions) async {
    await cancelAll();

    final active = sessions.where((s) => s.isActive).toList()
      ..sort((a, b) {
        final byStart = a.startedAt.compareTo(b.startedAt);
        return byStart != 0 ? byStart : a.id.compareTo(b.id);
      });
    if (active.isEmpty) return;
    if (active.length > maxTrackedSensors) {
      // Nemlčet o tom — radši ať je v logu vidět, že se na něčí připomínku
      // nedostalo, než aby to zmizelo beze stopy.
      dev.log(
        '[Sensor] ${active.length} běžících senzorů > $maxTrackedSensors slotů '
        '— připomínky dostane jen prvních $maxTrackedSensors',
      );
    }

    final now = DateTime.now();
    final l = await l10nProNotifikace();
    // Název senzoru se do textu píše, jen když jich běží víc. S jedním je
    // znění připomínky bit po bitu stejné jako dřív (zpětná kompatibilita).
    final multi = active.length > 1;

    for (var slot = 0;
        slot < active.length && slot < maxTrackedSensors;
        slot++) {
      final session = active[slot];
      final days = SensorSessionService.clampDuration(session.durationDays);
      // ⚠️ Konec bereme z evaluate(), ne vlastním sečtením — ať se připomínka
      // nemůže rozejít s tím, co ukazuje karta (byly to dva výpočty téhož).
      final endsAt = SensorSessionService.evaluate(session).endsAt;
      final label =
          SensorSessionService.labelFor(session.sensorType, l10n: l);

      for (final before in SensorSessionService.notifyDaysBefore) {
        if (before >= days) {
          // Předstih delší než celá životnost → upozornění by padlo před
          // nasazení senzoru. Přeskoč.
          continue;
        }
        final fireAt = endsAt.subtract(Duration(days: before));
        if (!fireAt.isAfter(now)) continue; // práh už minul

        final what = before == 1
            ? l.sensorReminderWhatLastDay
            : l.sensorReminderWhatDays('$before');
        final title = multi
            ? l.sensorReminderTitleMulti(label, what)
            : (before == 1
                ? l.sensorReminderTitleLastDay
                : l.sensorReminderTitleDays('$before'));
        // ⚠️ Datum I HODINA. Notifikace „zbývá poslední den" s pouhým datem
        // svádí k počítání po kalendářních dnech a rozchází se s odpočtem na
        // kartě (ten jede v celých 24 h). S hodinou to sedí na obojí.
        final body = l.sensorReminderBody(_fmtDateTime(endsAt));

        await ScheduledNotificationQueue.enqueue(
          id: notifIdFor(before, slot: slot),
          fireAt: fireAt,
          title: title,
          body: body,
          channelId: channelId,
          channelName: channelName,
          channelDesc: channelDesc,
          // Informativní, ne kritické — nesmí to působit jako glukózový alarm.
          importance: 'default',
          vibrate: false,
          payload: jsonEncode(<String, dynamic>{
            'kind': 'sensor_expiry',
            // Ať je z historie notifikací poznat, KTERÝ senzor to hlásil.
            'session_id': session.id,
          }),
        );
        dev.log(
          '[Sensor] slot $slot ($label): notifikace za $before d '
          'naplánována na $fireAt (id ${notifIdFor(before, slot: slot)})',
        );
      }
    }
  }

  /// Zruš všechny naplánované připomínky senzoru (výměna / smazání session).
  ///
  /// ⚠️ Čistí CELÉ vyhrazené pásmo, ne jen aktuálně použité sloty. Kdyby se
  /// čistily jen ty, po ukončení druhého senzoru by jeho budík zůstal viset a
  /// uživateli by přišla připomínka na senzor, který už nemá.
  Future<void> cancelAll({FlutterLocalNotificationsPlugin? plugin}) async {
    for (var slot = 0; slot < maxTrackedSensors; slot++) {
      for (final before in SensorSessionService.notifyDaysBefore) {
        await ScheduledNotificationQueue.cancel(
          notifIdFor(before, slot: slot),
          plugin: plugin,
        );
      }
    }
  }

  static String _fmtDateTime(DateTime d) {
    String two(int n) => n.toString().padLeft(2, '0');
    return '${d.day}. ${d.month}. ${d.year} v ${two(d.hour)}:${two(d.minute)}';
  }
}
