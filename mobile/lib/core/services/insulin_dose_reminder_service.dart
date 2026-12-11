import 'dart:convert';
import 'dart:developer' as dev;

import 'package:flutter/foundation.dart' show ValueNotifier, immutable;
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/timezone.dart' as tz;

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart' show InsulinDoseRow;
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';

/// N7: Denní konfigurovatelná připomínka aplikace dávky inzulínu.
///
/// Nastavení (SharedPreferences):
///   - insulin_dose_reminder_enabled  (bool)
///   - insulin_dose_reminder_hour / _minute (int)
///   - insulin_dose_reminder_units    (double) — kolik U
///   - insulin_dose_reminder_type     (String) rapid|long
///   - insulin_dose_reminder_pen      (String?) penSerial nebo prázdné
///   - insulin_dose_reminder_after    (String) 'auto' | 'nfc'
///
/// ⭐ K3-4 / NEW19 + M17 (V4-A, 26. 9. 2026): notifikace NEMÁ akční tlačítka
/// („Uložit dávku" / „Načíst přes NFC" / „Odložit" pryč). Klepnutí otevře
/// zápis dávky, v režimu `nfc` NFC sken pera (`NotificationCenter.tapTargetFor`).
/// Dávka se z notifikace NIKDY nevkládá sama — dřívější auto-log (`_autoLogDose`
/// s časem „teď" a AKTUÁLNÍM nastavením) je pryč. Připomínka sama zůstává (K2-7).
///
/// ## N-ALARM (2026-08-07): opasek i kšandy
///
/// Do teď připomínku fírovala VÝHRADNĚ background smyčka
/// (`BackgroundCgmService._bgSyncCGM` → `_checkDailyDoseReminder`), protože se
/// věřilo, že `zonedSchedule` zabíjí Samsung/Android 16. Skutečnou příčinou
/// byl chybějící `ScheduledNotificationReceiver` v manifestu (detail
/// v [ExactAlarmScheduler]) — a smyčka je v Doze přiškrcená, takže připomínka
/// chodila reálně až o hodinu a půl později.
///
/// Nově tedy jedeme obojím:
///   * **budík** — přesný OS alarm (`exactAllowWhileIdle`) na příští výskyt,
///     nasazuje ho [checkAndReschedule] (start / změna nastavení) a udržuje
///     [ensureAlarmArmed] (volá ho i background smyčka, aby se budík obnovil,
///     i kdyby uživatel appku několik dní neotevřel),
///   * **smyčka** — `_checkDailyDoseReminder` zůstává pojistkou.
///
/// Deduplikace stojí na EXISTUJÍCÍM [kLastFiredDate] (nevymýšlíme druhý
/// mechanismus) + na „důkazu o doručení" z [ExactAlarmScheduler].
class InsulinDoseReminderService {
  InsulinDoseReminderService({
    FlutterLocalNotificationsPlugin? plugin,
    NotificationGateway? gateway,
  })  : _plugin = plugin ?? FlutterLocalNotificationsPlugin(),
        _gateway = gateway ?? PluginNotificationGateway(plugin);

  final FlutterLocalNotificationsPlugin _plugin;
  final NotificationGateway _gateway;

  static const int notifId = 4500;
  static const String channelId = 'insulin_dose_reminder';
  static const String channelName = 'Připomínka dávky inzulínu';
  static const String channelDesc =
      'Denní připomínka aplikace dávky inzulínu';

  // Prefs klíče.
  static const String kEnabled = 'insulin_dose_reminder_enabled';
  static const String kHour = 'insulin_dose_reminder_hour';
  static const String kMinute = 'insulin_dose_reminder_minute';
  static const String kUnits = 'insulin_dose_reminder_units';
  static const String kType = 'insulin_dose_reminder_type';
  static const String kPen = 'insulin_dose_reminder_pen';
  static const String kAfter = 'insulin_dose_reminder_after'; // auto|nfc
  /// ⛔ K3-4 / M17: STARÉ příznaky tlačítek „Uložit dávku" / „Odložit" (zapisoval
  /// je handler do V4-A). Dnes se jen jednorázově UKLÍZÍ v
  /// [checkPendingOnStartup] — ⛔ nikdy se z nich nevloží dávka.
  static const String kPendingSave = 'insulin_dose_pending_save';
  static const String kPendingSnooze = 'insulin_dose_pending_snooze';

  /// ⭐ M22 (V4-A): otisk OBSAHU nasazené série budíků ([contentFingerprint]).
  static const String kArmedFingerprint = 'insulin_dose_reminder_armed_fp';

  /// ⭐ M22 + K3-4: verze obsahu notifikace. Změna ⇒ všechny nasazené budíky
  /// se přenasadí (i ty, které starý build nasadil S TLAČÍTKY na týden dopředu).
  /// ⭐ B11 (2. 10. 2026): `b11-bez-prikazu-1` — nový text bez příkazu
  /// „Aplikuj X U" ⇒ přenasadí se i budíky zapečené týden dopředu.
  /// ⭐ U4 (11. 10. 2026): `u4-vykani-1` — text vyká (rozhodnutí majitele
  /// 8. 10.) ⇒ přenasadí se i budíky zapečené se starým tykacím textem.
  static const String specVersion = 'u4-vykani-1';

  /// ⭐ B11 (medicínský audit 2026-10, M-089): dnešní výskyt připomínky byl
  /// zrušen, protože se zapsala dávka stejného typu (a pera) v okně
  /// [oknoZruseni] před časem připomínky. Hodnota = JSON
  /// [ZruseniPripominky] (den + čas a velikost dávky + čas připomínky + typ).
  /// Platí JEN pro den v hodnotě a jen pro tentýž čas a typ připomínky —
  /// zítřek a další dny beze změny. Prefix `insulin_dose_` ⇒ maže ho i úklid
  /// při přepnutí účtu (M07).
  static const String kZrusenoDnes = 'insulin_dose_reminder_cancelled_date';

  /// ⭐ B11 / B36: jazyk textu připomínky (`cs` | `en` | `sk`). Zapisuje ho
  /// hlavní isolate při nasazení ([checkAndReschedule]) — budík i smyčka na
  /// pozadí lokalizace nemají. Chybí ⇒ česky (jako dosud).
  static const String kJazyk = 'insulin_dose_reminder_lang';

  /// ⭐ B11 (rozhodnutí majitele, kolo 12): okno, ve kterém zapsaná dávka
  /// ruší dnešní připomínku — [čas připomínky − 3 h, čas připomínky].
  static const Duration oknoZruseni = Duration(hours: 3);

  /// ⭐ B11: změna stavu „dnešní připomínka zrušena" (jen hlavní isolate) —
  /// poslouchá řádek na hlavní obrazovce.
  static final ValueNotifier<int> zmenaZruseni = ValueNotifier<int>(0);

  /// ⭐ K3-4 / M17 (DK11 „nic nezmizí potichu"): ID jednorázové informace
  /// „dávka z notifikace se neuložila" (7000+ je volné pásmo, 7001–7006 série).
  static const int notSavedInfoNotifId = 7010;

  /// ⭐ V4-OPRAVY (revize V4, nález 1): čas (ms), kdy uživatel po aktualizaci
  /// stiskl tlačítko „Uložit dávku" na STARÉ tile (budík nasazený buildem
  /// před V4-A; tlačítko mělo `opensUi:false`, takže se appka neotevřela).
  /// Zapisuje ho handler klepnutí ([zaznamenatStareTlacitko]) DŘÍV, než zkusí
  /// ukázat informaci 7010; úspěšné zobrazení ho smaže. Když zobrazení
  /// v pozadí nejde, ukáže informaci [uklidStarychPriznaku] při dalším
  /// otevření. ⛔ Dávka se z něj NIKDY nevkládá.
  /// Prefix `insulin_dose_` ⇒ maže ho i úklid při přepnutí účtu (M07).
  static const String kStareUlozitMs = 'insulin_dose_stare_ulozit_ms';

  /// V4-OPRAVY: `actionId` tlačítek STARÉ tile připomínky (build před V4-A).
  static const String staraAkceUlozit = 'dose_save';
  static const String staraAkceOdlozit = 'dose_snooze';
  // N7 (2026-06-18): den posledního cinknutí (YYYY-M-D) — brání duplicitě při
  // firování přes background loop. Snooze řeší 'insulin_dose_snooze_until_ms'.
  static const String kLastFiredDate = 'insulin_dose_reminder_last_fired_date';
  static const String kSnoozeUntilMs = 'insulin_dose_snooze_until_ms';

  /// N-ALARM: histId zapečený do payloadu budíku. Když notifikaci doručí budík
  /// (a smyčka to jen pozná), zapíše se do historie POD TÍMTO id, takže
  /// klepnutí na notifikaci ukáže právě ten záznam.
  static const String kAlarmHistId = 'insulin_dose_reminder_alarm_hist_id';

  /// Klíč nároku pro cross-isolate deduplikaci (viz [ExactAlarmScheduler]).
  static const String claimKey = 'insulin_dose';

  /// N-ALARM2 (2026-08-24): kolik výskytů držíme nasazených DOPŘEDU.
  ///
  /// 1 primární ([notifId]) + 6 následných ([followUpNotifId]) = celý týden.
  ///
  /// **Proč vůbec víc než jeden:** budík se do teď přenasazoval jen tam, kde
  /// se na příští výskyt někdo zeptal — tedy hlavně v background smyčce. Ta
  /// v Doze neproběhne, takže se budík na zítřek nenasadil a připomínka zase
  /// čekala na smyčku. Sedm výskytů znamená, že **budík na zítřek je nasazený
  /// už dnes** a týden bez otevření appky připomínky nerozbije.
  ///
  /// **Proč zrovna 7:** Android 12+ dovolí aplikaci nejvýš **500 souběžných
  /// alarmů** (AlarmManager: „Maximum limit of concurrent alarms 500 reached",
  /// `SCHEDULE_EXACT_ALARM`/`USE_EXACT_ALARM` na tom nic nemění). Sedm je
  /// ~1,4 % limitu; se všemi ostatními (pizza, tlak, senzor ×2, náplň per
  /// pero, kontrola u lékaře ×2) jsme pořád pod dvaceti. Nasazený alarm sám
  /// o sobě NIC nebudí — je to pasivní záznam v AlarmManageru, spotřebu
  /// ovlivní až vystřelení. Delší okno (30 dní) by k spolehlivosti nepřidalo
  /// nic navíc a jen by zvyšovalo šanci, že si nás všimne OEM „uspávač".
  static const int armWindowOccurrences = 7;

  /// Notif ID [index]-tého NÁSLEDNÉHO výskytu (index 1..6 → 7001..7006).
  ///
  /// ⚠️ ZÁMĚRNĚ **7000+**, ne `notifId + n`. Obsazená pásma:
  ///   * 4000–4999 docházející náplň (`4000 + hash(penId) % 1000`) — sem
  ///     nešťastně spadá i samotné `notifId` 4500 (a testovací 4502 /
  ///     diagnostická 4503), takže tudy vede tenká, ale existující cesta ke
  ///     kolizi. Tu NEZHORŠUJEME.
  ///   * 5000–5999 jehla, 6100+ konec životnosti senzoru,
  ///   * 30 pizza, 41 CGM odpojen, 42 tlak, 50/51 kontrola u lékaře,
  ///     321/322 proaktivní, 888 popředí služby.
  /// 7000+ je volné. Kolize by znamenala, že jedna notifikace PŘEPÍŠE druhou
  /// (stejné ID = jedna tile) — tedy zmeškanou připomínku.
  static int followUpNotifId(int index) => 7000 + index;

  // ── Sdílené (statické) stavební kameny ────────────────────────────────
  // Statické, protože je potřebuje i background isolate, kde GetIt neběží.

  /// Kdy má připomínka příště cinknout? `null` = vypnutá.
  ///
  /// Pravidla:
  ///  * běží-li „Odložit" (snooze), platí čas odložení,
  ///  * dnešní čas, pokud ještě NENASTAL,
  ///  * jinak zítřejší (na dnešek už je pozdě — dnešek doručí smyčka hned,
  ///    protože na něj nebude nasazený budík).
  static DateTime? nextFireAt(SharedPreferences prefs, DateTime now) {
    final list = nextFireAts(prefs, now);
    return list.isEmpty ? null : list.first;
  }

  /// [count] nejbližších výskytů (první je [nextFireAt]). Prázdný = vypnutá.
  ///
  /// Pravidla prvního výskytu jsou ZACHOVANÁ beze změny; následné jsou prostě
  /// tentýž čas v dalších dnech.
  ///
  /// ⚠️ Dny se počítají přes `DateTime(rok, měsíc, den + n, hodina, minuta)`,
  /// NE přes `add(Duration(days: n))` — jen tak zůstane připomínka na stejné
  /// hodině i přes změnu letního času (jinak by po přechodu chodila o hodinu
  /// jinak, což je přesně ta třída chyb, kterou tu řešíme).
  static List<DateTime> nextFireAts(
    SharedPreferences prefs,
    DateTime now, {
    int count = 1,
  }) {
    if (count <= 0) return const <DateTime>[];
    if (!(prefs.getBool(kEnabled) ?? false)) return const <DateTime>[];

    final out = <DateTime>[];

    // Běží-li „Odložit", je nejbližším výskytem čas odložení.
    final snoozeUntil = prefs.getInt(kSnoozeUntilMs) ?? 0;
    if (snoozeUntil > now.millisecondsSinceEpoch) {
      out.add(DateTime.fromMillisecondsSinceEpoch(snoozeUntil));
    }

    final hour = prefs.getInt(kHour) ?? 8;
    final minute = prefs.getInt(kMinute) ?? 0;
    DateTime dayAt(int offset) =>
        DateTime(now.year, now.month, now.day + offset, hour, minute);

    // Dnešek, pokud ještě NENASTAL a dnes se ještě necinkalo; jinak od zítřka
    // (na dnešek už je pozdě — doručí ho smyčka / záložní cesta hned).
    // ⭐ B11: dnešní výskyt zrušený zápisem dávky ⇒ taky od zítřka.
    var offset = now.isBefore(dayAt(0)) &&
            prefs.getString(kLastFiredDate) != dayKey(now) &&
            !dnesniZrusena(prefs, now)
        ? 0
        : 1;
    while (out.length < count) {
      out.add(dayAt(offset));
      offset++;
    }
    return out.length > count ? out.sublist(0, count) : out;
  }

  /// „YYYY-M-D" — formát [kLastFiredDate] (ZACHOVÁN beze změny kvůli datům,
  /// která už na zařízeních jsou).
  static String dayKey(DateTime d) => '${d.year}-${d.month}-${d.day}';

  /// Obsah notifikace. Sdílí ho budík i smyčka, aby se nemohly rozejít.
  static NotificationSpec buildSpec(
    SharedPreferences prefs, {
    String? payload,
  }) {
    final units = prefs.getDouble(kUnits) ?? 10.0;
    final type = prefs.getString(kType) ?? 'long';
    // ⭐ B11 (M-089): text je zapečený dny dopředu ⇒ ⛔ nesmí nic tvrdit
    // o stavu zápisu ani přikazovat „Aplikuj X U" (riziko dvojí dávky).
    final texty = textPripominky(
      jednotky: units,
      typ: type,
      jazyk: prefs.getString(kJazyk) ?? 'cs',
    );
    // ⭐ K3-4 / NEW19: BEZ akčních tlačítek. `kind: insulin_dose` v payloadu
    // MUSÍ zůstat — podle něj klepnutí otevře zápis dávky / NFC sken.
    return NotificationSpec(
      title: texty.title,
      body: texty.body,
      channelId: channelId,
      channelName: channelName,
      channelDesc: channelDesc,
      payload: payload,
    );
  }

  /// ⭐ M22: dávka do textu BEZ zaokrouhlení na celé jednotky.
  /// 7,5 → „7,5" (dřív „8"), 10 → „10", 7,25 → „7,25".
  static String formatUnits(double units) {
    if (units == units.roundToDouble()) return units.toStringAsFixed(0);
    var t = units.toStringAsFixed(2);
    while (t.endsWith('0')) {
      t = t.substring(0, t.length - 1);
    }
    return t.replaceAll('.', ',');
  }

  /// ⭐ M22: otisk všeho, co se „zapeče" do nasazeného budíku (verze obsahu |
  /// jednotky | typ | pero | režim | účet). Jiný otisk ⇒ celou sérii přenasadit.
  static String contentFingerprint(SharedPreferences prefs) => <Object?>[
        specVersion,
        prefs.getDouble(kUnits) ?? 10.0,
        prefs.getString(kType) ?? 'long',
        prefs.getString(kPen) ?? '',
        prefs.getString(kAfter) ?? 'auto',
        prefs.getInt(AccountScope.prefKeyActiveAccountUserId),
        // ⭐ B11 / B36: jiný jazyk textu ⇒ přenasadit.
        prefs.getString(kJazyk) ?? 'cs',
      ].join('|');

  // ── ⭐ B11 (medicínský audit 2026-10, M-089) ───────────────────────────

  /// Text připomínky (cs / en / sk). ⛔ Bez příkazu a bez tvrzení o zápisu —
  /// text je zapečený v budíku až týden dopředu (runbook B11 bod 2).
  static ({String title, String body}) textPripominky({
    required double jednotky,
    required String typ,
    String jazyk = 'cs',
  }) {
    final pomaly = typ == 'long';
    final u = formatUnits(jednotky);
    switch (jazyk) {
      case 'en':
        return (
          title: '💉 Reminder: ${u.replaceAll(',', '.')} U of '
              '${pomaly ? 'long-acting' : 'rapid-acting'} insulin',
          body: 'If you have already injected today\'s dose, do not inject '
              'anything more — just log it or scan the pen. If not, it\'s time.',
        );
      case 'sk':
        return (
          title: '💉 Pripomienka: $u U ${pomaly ? 'pomalého' : 'rýchleho'} '
              'inzulínu',
          body: 'Ak ste si dnešnú dávku už pichli, nič ďalšie nepichajte — '
              'len ju zapíšte alebo naskenujte pero. Ak nie, je čas.',
        );
      default:
        return (
          title: '💉 Připomínka: $u U ${pomaly ? 'pomalého' : 'rychlého'} '
              'inzulinu',
          body: 'Pokud jste si dnešní dávku už píchli, nic dalšího nepíchejte '
              '— jen ji zapište nebo naskenujte pero. Pokud ne, je čas.',
        );
    }
  }

  /// Řádek na hlavní obrazovce (runbook B11 bod 3, cs / en / sk).
  static String textZruseni(ZruseniPripominky z, {String jazyk = 'cs'}) {
    final u = formatUnits(z.jednotky);
    final kdy = _hhmm(z.casDavky);
    final pripominka = '${z.hodina.toString().padLeft(2, '0')}:'
        '${z.minuta.toString().padLeft(2, '0')}';
    switch (jazyk) {
      case 'en':
        return '✔ Dose ${u.replaceAll(',', '.')} U logged at $kdy — today\'s '
            'reminder ($pripominka) cancelled.';
      case 'sk':
        return '✔ Dávka $u U zapísaná o $kdy — dnešná pripomienka '
            '($pripominka) zrušená.';
      default:
        return '✔ Dávka $u U zapsána v $kdy — dnešní připomínka '
            '($pripominka) zrušena.';
    }
  }

  static String _hhmm(DateTime t) => '${t.hour.toString().padLeft(2, '0')}:'
      '${t.minute.toString().padLeft(2, '0')}';

  /// Platné zrušení DNEŠNÍHO výskytu, nebo `null`.
  ///
  /// Platí jen pro den [now] (zóna telefonu = zóna pacienta, rozhodnutí
  /// 22. 9. 2026) a jen pro tentýž čas a typ připomínky, pro který vzniklo —
  /// když uživatel čas / typ mezitím změní, připomínka zase přijde
  /// (radši připomínka navíc s neutrálním textem než vynechaný bazál).
  static ZruseniPripominky? dnesniZruseni(
    SharedPreferences prefs,
    DateTime now,
  ) {
    ZruseniPripominky? z;
    try {
      z = ZruseniPripominky.zJson(prefs.getString(kZrusenoDnes));
    } catch (_) {
      return null; // poškozená hodnota ⇒ nic nerušit (fail-open)
    }
    if (z == null) return null;
    if (z.den != dayKey(now)) return null;
    if (z.hodina != (prefs.getInt(kHour) ?? 8) ||
        z.minuta != (prefs.getInt(kMinute) ?? 0) ||
        z.typ != (prefs.getString(kType) ?? 'long')) {
      return null;
    }
    return z;
  }

  /// Je dnešní výskyt zrušený zápisem dávky? (Čte i smyčka na pozadí.)
  static bool dnesniZrusena(SharedPreferences prefs, DateTime now) =>
      dnesniZruseni(prefs, now) != null;

  /// Ruší dávka ([typ], [pero], [cas]) dnešní připomínku? ČISTÉ rozhodnutí
  /// podle runbooku B11 bod 1:
  ///  * připomínka zapnutá,
  ///  * typ dávky = `insulin_dose_reminder_type` (`long` | `rapid`),
  ///  * je-li nastavené pero (`insulin_dose_reminder_pen`), musí sedět i pero
  ///    (ruční zápis pero nemá ⇒ při nastaveném peru nezruší),
  ///  * ⭐ R7 (OPR-2, NOC-B11-03, 3. 10. 2026): připomínku typu `rapid` zruší
  ///    JEN dávka s nastaveným perem, které sedí. Bez nastaveného pera se
  ///    `rapid` připomínka neruší (rychlý inzulin se píchá i k jídlu a ke
  ///    korekci ⇒ nevíme, že šlo o připomínanou dávku) a přijde s neutrálním
  ///    textem. Typ `long` beze změny.
  ///  * čas dávky v okně [čas připomínky − 3 h, čas připomínky] TÉHOŽ dne,
  ///  * dnešní výskyt ještě NEPROBĚHL ([now] před časem připomínky a dnes se
  ///    ještě necinkalo) — jinak není co rušit.
  static bool rusiDnesniPripominku(
    SharedPreferences prefs, {
    required String typ,
    String? pero,
    required DateTime cas,
    required DateTime now,
  }) {
    if (!(prefs.getBool(kEnabled) ?? false)) return false;
    if (typ != (prefs.getString(kType) ?? 'long')) return false;
    final peroPripominky = prefs.getString(kPen)?.trim() ?? '';
    // ⭐ R7: `rapid` bez nastaveného pera ⇒ nerušit.
    if (typ == 'rapid' && peroPripominky.isEmpty) return false;
    if (peroPripominky.isNotEmpty && (pero?.trim() ?? '') != peroPripominky) {
      return false;
    }
    final hodina = prefs.getInt(kHour) ?? 8;
    final minuta = prefs.getInt(kMinute) ?? 0;
    final pripominka = DateTime(now.year, now.month, now.day, hodina, minuta);
    if (!now.isBefore(pripominka)) return false;
    if (prefs.getString(kLastFiredDate) == dayKey(now)) return false;
    final c = cas.toLocal();
    if (dayKey(c) != dayKey(pripominka)) return false;
    if (c.isBefore(pripominka.subtract(oknoZruseni))) return false;
    if (c.isAfter(pripominka)) return false;
    return true;
  }

  /// ⭐ B11: JEDNO místo volané ze všech cest uložení dávky (ruční zápis,
  /// sken NFC pera, nová dávka ze serveru). Když dávka splní
  /// [rusiDnesniPripominku], zruší JEN dnešní výskyt (OS budík i smyčku přes
  /// [kZrusenoDnes]) a sérii přenasadí od zítřka. Vrací `true`, když zrušila.
  ///
  /// ⛔ Glukózových alarmů se netýká (jiná ID). První zrušení dne platí —
  /// další dávka v okně ho nepřepíše.
  static Future<bool> poUlozeniDavky(
    SharedPreferences prefs, {
    required String typ,
    String? pero,
    required DateTime cas,
    required double jednotky,
    required NotificationGateway gateway,
    DateTime? now,
    String? idDavky,
  }) async {
    final at = now ?? DateTime.now();
    try {
      await prefs.reload();
    } catch (_) {
      // Nejde znovu načíst ⇒ rozhodni podle toho, co je v paměti.
    }
    if (dnesniZrusena(prefs, at)) return false; // už zrušeno (první platí)
    if (!rusiDnesniPripominku(prefs, typ: typ, pero: pero, cas: cas, now: at)) {
      return false;
    }
    final z = ZruseniPripominky(
      den: dayKey(at),
      casDavky: cas.toLocal(),
      jednotky: jednotky,
      hodina: prefs.getInt(kHour) ?? 8,
      minuta: prefs.getInt(kMinute) ?? 0,
      typ: prefs.getString(kType) ?? 'long',
      idDavky: idDavky, // OPR-1 bod 2: ať jde zrušení vrátit
    );
    await prefs.setString(kZrusenoDnes, z.doJson());
    // Série od zítřka ([nextFireAts] dnešek přeskočí). Primární budík jede
    // na tomtéž ID ⇒ přenasazení na zítřek dnešní budík nahradí.
    await ensureAlarmArmed(prefs, gateway: gateway, now: at, force: true);
    // Pojistka: když se primární budík přenasadit NEPOVEDLO (oprávnění…),
    // dnešní by v AlarmManageru zůstal ⇒ zrušit ho výslovně.
    final next = nextFireAt(prefs, at);
    if (next == null ||
        !ExactAlarmScheduler.isArmedFor(
          prefs,
          notifId,
          next.millisecondsSinceEpoch,
        )) {
      await gateway.cancel(notifId);
    }
    dev.log(
      '[DoseReminder] B11: dávka ${formatUnits(jednotky)} U v ${_hhmm(z.casDavky)} '
      '⇒ dnešní připomínka zrušena, série od zítřka',
    );
    return true;
  }

  /// Bezpečný obal pro cesty ukládání dávky (⛔ nikdy nehází, ⛔ nikdy
  /// nezablokuje uložení dávky). Při zrušení dá vědět hlavní obrazovce.
  static Future<void> poUlozeniDavkyBezpecne({
    required String typ,
    String? pero,
    required DateTime cas,
    required double jednotky,
    NotificationGateway? gateway,
    String? idDavky,
  }) async {
    try {
      // Levná pojistka (plný pull historie = tisíce dávek): rušit může jen
      // dávka z DNEŠKA ⇒ jiné dny bez čtení úložiště.
      if (dayKey(cas.toLocal()) != dayKey(DateTime.now())) return;
      final prefs = await SharedPreferences.getInstance();
      final zruseno = await poUlozeniDavky(
        prefs,
        typ: typ,
        pero: pero,
        cas: cas,
        jednotky: jednotky,
        gateway: gateway ?? PluginNotificationGateway(),
        idDavky: idDavky,
      );
      if (zruseno) zmenaZruseni.value++;
    } catch (e) {
      dev.log('[DoseReminder] B11 po uložení dávky selhalo: $e');
    }
  }

  /// ⭐ OPR-1 bod 2 (NOC-B11-01): je dávka ([idDavky], [cas], [jednotky])
  /// ta, která dnešní připomínku zrušila ([z])? Když obě strany mají id,
  /// rozhoduje id. Starý záznam (nebo cesta) bez id ⇒ shoda času (±1 s —
  /// databáze ukládá čas na sekundy) a jednotek.
  static bool jeDavkaZruseni(
    ZruseniPripominky z, {
    required String? idDavky,
    required DateTime cas,
    required double jednotky,
  }) {
    final zId = z.idDavky;
    if (zId != null && idDavky != null) return zId == idDavky;
    return z.casDavky.difference(cas).inMilliseconds.abs() < 1000 &&
        (z.jednotky - jednotky).abs() < 0.005;
  }

  /// ⭐ OPR-1 bod 2 (NOC-B11-01): JEDNO místo volané ze všech cest SMAZÁNÍ
  /// a OPRAVY dávky (ruční smazání, oprava času / typu / pera / jednotek,
  /// smazání a oprava ze synchronizace).
  ///
  /// Když jde o dávku, která dnešní připomínku zrušila ([jeDavkaZruseni];
  /// [puvodniCas] / [puvodniJednotky] = hodnoty PŘED změnou), a čas
  /// připomínky ještě nenastal, znovu vyhodnotí dnešní dávky PO změně
  /// ([nactiDnesniDavky]; smazaná tam už není, opravená má nové hodnoty)
  /// stejným pravidlem [rusiDnesniPripominku]:
  ///  * některá dál ruší ⇒ zrušení zůstane a převede se na ni (řádek na
  ///    Přehledu mluví o dávce, která opravdu existuje) — [VysledekZmenyDavky
  ///    .prevedeno];
  ///  * žádná ⇒ [kZrusenoDnes] pryč, budík zpět na dnešek
  ///    (`ensureAlarmArmed(force: true)`), řádek na Přehledu zmizí —
  ///    [VysledekZmenyDavky.vraceno].
  /// Prostřik se posuzuje STEJNĚ jako při zápisu ([poUlozeniDavky]) —
  /// otázka prostřiku čeká na rozhodnutí (NOC-PRESKOCENO B11-1).
  /// ⛔ Glukózových alarmů se netýká (jiná ID, smyčka jen čte klíč).
  static Future<VysledekZmenyDavky> poZmeneDavky(
    SharedPreferences prefs, {
    required String? idDavky,
    required DateTime puvodniCas,
    required double puvodniJednotky,
    required Future<List<DavkaProPripominku>> Function() nactiDnesniDavky,
    required NotificationGateway gateway,
    DateTime? now,
  }) async {
    final at = now ?? DateTime.now();
    try {
      await prefs.reload();
    } catch (_) {
      // Nejde znovu načíst ⇒ rozhodni podle toho, co je v paměti.
    }
    final z = dnesniZruseni(prefs, at);
    if (z == null) return VysledekZmenyDavky.nic;
    if (!jeDavkaZruseni(
      z,
      idDavky: idDavky,
      cas: puvodniCas,
      jednotky: puvodniJednotky,
    )) {
      return VysledekZmenyDavky.nic;
    }
    final pripominka = DateTime(at.year, at.month, at.day, z.hodina, z.minuta);
    if (!at.isBefore(pripominka)) return VysledekZmenyDavky.nic;

    final davky = await nactiDnesniDavky();
    for (final d in davky) {
      if (!rusiDnesniPripominku(
        prefs,
        typ: d.typ,
        pero: d.pero,
        cas: d.cas,
        now: at,
      )) {
        continue;
      }
      final nove = ZruseniPripominky(
        den: z.den,
        casDavky: d.cas.toLocal(),
        jednotky: d.jednotky,
        hodina: z.hodina,
        minuta: z.minuta,
        typ: z.typ,
        idDavky: d.id,
      );
      await prefs.setString(kZrusenoDnes, nove.doJson());
      return VysledekZmenyDavky.prevedeno;
    }

    await prefs.remove(kZrusenoDnes);
    // Dnešek zase v sérii ([nextFireAts] ho už nepřeskočí).
    await ensureAlarmArmed(prefs, gateway: gateway, now: at, force: true);
    dev.log(
      '[DoseReminder] OPR-1: dávka ${formatUnits(z.jednotky)} U '
      'v ${_hhmm(z.casDavky)} smazána / opravena ⇒ dnešní připomínka '
      'zase platí',
    );
    return VysledekZmenyDavky.vraceno;
  }

  /// Bezpečný obal [poZmeneDavky] (⛔ nikdy nehází, ⛔ nikdy nezablokuje
  /// smazání ani opravu dávky). Při změně dá vědět hlavní obrazovce.
  static Future<void> poZmeneDavkyBezpecne({
    required String? idDavky,
    required DateTime puvodniCas,
    required double puvodniJednotky,
    required Future<List<DavkaProPripominku>> Function() nactiDnesniDavky,
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    try {
      final at = now ?? DateTime.now();
      // Levná pojistka: zrušit mohla jen dávka z DNEŠKA.
      if (dayKey(puvodniCas.toLocal()) != dayKey(at)) return;
      final prefs = await SharedPreferences.getInstance();
      final v = await poZmeneDavky(
        prefs,
        idDavky: idDavky,
        puvodniCas: puvodniCas,
        puvodniJednotky: puvodniJednotky,
        nactiDnesniDavky: nactiDnesniDavky,
        gateway: gateway ?? PluginNotificationGateway(),
        now: at,
      );
      if (v != VysledekZmenyDavky.nic) zmenaZruseni.value++;
    } catch (e) {
      dev.log('[DoseReminder] OPR-1 po změně dávky selhalo: $e');
    }
  }

  /// [poZmeneDavkyBezpecne] pro řádek dávky z lokální databáze:
  /// [puvodni] = řádek PŘED smazáním / opravou, dnešní dávky čte z [dao].
  static Future<void> poZmeneDavkyRadkuBezpecne(
    InsulinDoseDao dao,
    InsulinDoseRow puvodni, {
    NotificationGateway? gateway,
    DateTime? now,
  }) =>
      poZmeneDavkyBezpecne(
        idDavky: puvodni.idempotencyKey,
        puvodniCas: puvodni.timestamp,
        puvodniJednotky: puvodni.amount,
        nactiDnesniDavky: () => dnesniDavkyZDao(dao, now: now),
        gateway: gateway,
        now: now,
      );

  /// Dnešní (nesmazané) dávky z [dao] pro [poZmeneDavky], od nejnovější.
  static Future<List<DavkaProPripominku>> dnesniDavkyZDao(
    InsulinDoseDao dao, {
    DateTime? now,
  }) async {
    final at = now ?? DateTime.now();
    final rows = await dao.getByTimeRange(
      from: DateTime(at.year, at.month, at.day),
      to: DateTime(at.year, at.month, at.day + 1),
    );
    return <DavkaProPripominku>[
      for (final r in rows)
        (
          id: r.idempotencyKey,
          typ: r.insulinType,
          pero: r.penSerial,
          cas: r.timestamp,
          jednotky: r.amount,
        ),
    ];
  }

  /// Nasaď (nebo obnov) přesné OS budíky na [armWindowOccurrences] příštích
  /// výskytů.
  ///
  /// Volá se z míst, o kterých VÍME, že proběhnou — start appky, návrat do
  /// popředí, změna nastavení, „Odložit" — a navíc z každého cyklu background
  /// smyčky (ta je od N-ALARM2 jen POJISTKA, ne jediný zdroj).
  ///
  /// Dokud sedí primární marker i série, neprovede se žádný platform call,
  /// takže ve smyčce je to prakticky zadarmo. **Nezavádí to nové periodické
  /// buzení**: nasazený alarm je pasivní záznam v AlarmManageru.
  static Future<void> ensureAlarmArmed(
    SharedPreferences prefs, {
    required NotificationGateway gateway,
    DateTime? now,
    bool force = false,
  }) async {
    final at = now ?? DateTime.now();
    // V4-OPRAVY (revize V4, nález 4): účet, pro který se nasazuje.
    final ucetPriNasazeni =
        prefs.getInt(AccountScope.prefKeyActiveAccountUserId);
    final occurrences =
        nextFireAts(prefs, at, count: armWindowOccurrences);
    if (occurrences.isEmpty) {
      await disarmAll(prefs, gateway);
      return;
    }

    final next = occurrences.first;
    // fireAtMs → notifId pro NÁSLEDNÉ výskyty (primární jede na `notifId`).
    final desired = <int, int>{};
    for (var i = 1; i < occurrences.length; i++) {
      desired[occurrences[i].millisecondsSinceEpoch] = followUpNotifId(i);
    }

    final old = ExactAlarmScheduler.armedSeries(prefs, notifId);
    final seriesMatches = old.length == desired.length &&
        desired.entries.every((e) => old[e.key]?.notifId == e.value);
    // ⭐ M22: časy sedí, ale OBSAH se mohl změnit (10 U → 7,5 U, pomalý →
    // rychlý, nový build bez tlačítek) ⇒ bez shody otisku nic „nesedí".
    final fingerprint = contentFingerprint(prefs);
    final fingerprintMatches =
        prefs.getString(kArmedFingerprint) == fingerprint;
    if (!force &&
        seriesMatches &&
        fingerprintMatches &&
        ExactAlarmScheduler.isArmedFor(
          prefs,
          notifId,
          next.millisecondsSinceEpoch,
        )) {
      return; // primární i série sedí — nic k dělání
    }

    // 0) ⚠️ DOROVNEJ ODCHÁZEJÍCÍ VÝSKYT, NEŽ MU PŘEPÍŠEŠ MARKER (2026-08-26).
    //
    // Primární výskyt jede pro dnešek i zítřek na TÉMŽE `notifId` (4500).
    // Jakmile `setArmed` níž přepíše `armed_4500` z „dnes 19:26" na
    // „zítra 19:26", **zmizí jediný důkaz, že ten dnešní budík vůbec byl** —
    // z `pendingAlarmIds()` už to nejde poznat, protože 4500 je zase pending,
    // ale kvůli zítřku.
    //
    // NAMĚŘENO 25. 8. 2026: budík doručil v 19:26, uživatel otevřel appku
    // v 19:27 (tedy UVNITŘ tříminutového `fallbackGrace`), `reconcileDelivered
    // Alarm` proto neudělal nic — a `ensureAlarmArmed` mezitím marker přepsal.
    // Při dalším otevření v 19:28 viděla smyčka „žádný budík nevisí" a
    // připomínku doručila PODRUHÉ.
    //
    // ⚠️ `grace: Duration.zero` je tu bezpečné, protože rozhodnutí zůstává
    // DŮKAZOVÉ, ne časové: `wasDelivered` označí den jen tehdy, když 4500
    // NENÍ mezi pending — a v tuhle chvíli ještě není znovu nasazené.
    //   * budík vystřelil  → zapíše se `kLastFiredDate` → smyčka mlčí ✅
    //   * budík NEvystřelil (OEM ho zabil) → 4500 mezi pending JE → reconcile
    //     nic neudělá → smyčka doručí sama ✅ (nikdy nic neumlčíme)
    //   * stav nezjistitelný → reconcile nic → fail-open jako dosud ✅
    final prevPrimaryMs =
        prefs.getInt('${ExactAlarmScheduler.armedPrefix}$notifId');
    if (prevPrimaryMs != null &&
        prevPrimaryMs != next.millisecondsSinceEpoch &&
        prevPrimaryMs <= at.millisecondsSinceEpoch) {
      await reconcileDeliveredAlarm(
        prefs,
        gateway: gateway,
        now: at,
        grace: Duration.zero,
      );
    }

    // 1) PRIMÁRNÍ (nejbližší) výskyt VŽDY první: na něm visí nejbližší
    //    doručení, takže se k němu musíme dostat i kdyby zbytek selhal.
    final histId = NotificationCenter.newId();
    final armed = await gateway.scheduleExact(
      notifId,
      next,
      buildSpec(
        prefs,
        payload: NotificationCenter.payloadFor(
          histId,
          base: <String, dynamic>{'kind': 'insulin_dose'},
        ),
      ),
    );
    if (armed) {
      await prefs.setString(kAlarmHistId, histId);
    }
    await ExactAlarmScheduler.setArmed(prefs, notifId, armed ? next : null);

    // 2) NÁSLEDNÉ výskyty. Co sedí, necháme být (žádný platform call);
    //    co už neplatí, zrušíme; co chybí, nasadíme.
    //
    // ⚠️ POZITIVNÍ DETEKCE (pravidlo projektu): při `force` se neptáme svého
    // vlastního markeru „myslím, že je nasazený", ale OS: `pendingAlarmIds()`.
    // Marker v prefs totiž přežije restart telefonu, obnovu zálohy i zásah
    // OEM „uspávače" — na rozdíl od samotného alarmu. `force` běží jen ze
    // startu appky / návratu do popředí / změny nastavení, takže je to jeden
    // levný platform call, ne nic periodického. `null` (nezjistitelné) =
    // fail-open: chováme se, jako by alarm byl v pořádku, a spoléháme na
    // smyčku.
    Set<int>? pending;
    if (force) pending = await gateway.pendingAlarmIds();

    final fresh = <int, ArmedOccurrence>{};
    for (final entry in old.entries) {
      if (desired[entry.key] != entry.value.notifId) {
        await gateway.cancel(entry.value.notifId);
      }
    }
    for (final entry in desired.entries) {
      final keep = old[entry.key];
      final stillArmed =
          pending == null || pending.contains(keep?.notifId ?? -1);
      if (keep != null &&
          keep.notifId == entry.value &&
          stillArmed &&
          fingerprintMatches) {
        fresh[entry.key] = keep;
        continue;
      }
      final followHistId = NotificationCenter.newId();
      final ok = await gateway.scheduleExact(
        entry.value,
        DateTime.fromMillisecondsSinceEpoch(entry.key),
        buildSpec(
          prefs,
          payload: NotificationCenter.payloadFor(
            followHistId,
            base: <String, dynamic>{'kind': 'insulin_dose'},
          ),
        ),
      );
      if (ok) fresh[entry.key] = ArmedOccurrence(entry.value, followHistId);
    }
    await ExactAlarmScheduler.setArmedSeries(prefs, notifId, fresh);
    await prefs.setString(kArmedFingerprint, fingerprint);
    dev.log(
      '[DoseReminder] budík na $next: ${armed ? "nasazen" : "NEJDE"}; '
      'následných ${fresh.length}/${desired.length}',
    );

    // ⭐ V4-OPRAVY (revize V4, nález 4): přepnutí účtu během nasazování.
    // FGS isolate mohl načíst prefs ještě PŘED úklidem účtu (enabled=true
    // účtu A) a budíky nasadit AŽ PO tom, co je úklid zrušil ⇒ účtu B by
    // jednou přišlo „aplikuj 10 U" účtu A. Proto po nasazení prefs znovu
    // přečíst: připomínka mezitím vypnutá / smazaná, nebo jiný účet ⇒ cizí
    // budíky hned zrušit. (Úklid účtu navíc ruší pevná ID ještě jednou PO
    // smazání prefs — `AccountSwitchCleanup` — takže okno je zavřené z obou
    // stran.) ⛔ Alarmů glykémie se to netýká (jiná ID).
    try {
      await prefs.reload();
    } catch (_) {
      // Nejde znovu načíst ⇒ rozhodni podle toho, co je v paměti.
    }
    if (!patriAktivnimuUctu(prefs, ucetPriNasazeni)) {
      await zrusVseVcetnePevnychId(prefs, gateway);
      dev.log(
        '[DoseReminder] během nasazení se změnil účet / připomínka zmizela '
        '⇒ budíky zrušeny',
      );
    }
  }

  /// V4-OPRAVY (nález 4): smí se připomínka nasadit / doručit? Jen když je
  /// pořád zapnutá a aktivní účet je tentýž, pro který se začalo
  /// ([ucetPriNasazeni]).
  static bool patriAktivnimuUctu(
    SharedPreferences prefs,
    int? ucetPriNasazeni,
  ) =>
      (prefs.getBool(kEnabled) ?? false) &&
      prefs.getInt(AccountScope.prefKeyActiveAccountUserId) ==
          ucetPriNasazeni;

  /// Všechna pevná ID série (primární + 7001–7007) — nezávisle na markerech
  /// v prefs (ty mohl mezitím smazat úklid účtu).
  static List<int> vsechnaIdSerie() => <int>[
        notifId,
        for (var i = 1; i <= armWindowOccurrences; i++) followUpNotifId(i),
      ];

  /// [disarmAll] + zrušení všech pevných ID (i když markery v prefs chybí).
  /// Každé ID zvlášť a fail-open.
  static Future<void> zrusVseVcetnePevnychId(
    SharedPreferences prefs,
    NotificationGateway gateway,
  ) async {
    try {
      await disarmAll(prefs, gateway);
    } catch (e) {
      dev.log('[DoseReminder] disarmAll selhalo: $e');
    }
    for (final id in vsechnaIdSerie()) {
      try {
        await gateway.cancel(id);
      } catch (_) {
        // fail-open: další ID zkusit i tak
      }
    }
  }

  /// V4-OPRAVY (revize V4, nález 4): připomínka je VYPNUTÁ (nebo ji smazal
  /// úklid při přepnutí účtu), ale v prefs ještě visí stopa nasazených budíků
  /// ⇒ zrušit je. Volá smyčka na pozadí při `!enabled` — dřív tam jen
  /// `return` a budík nasazený v okně přepnutí účtu zůstal viset.
  /// Bez stopy ⇒ ⛔ žádné volání platformy (baterie).
  static Future<void> uklidPoVypnuti(
    SharedPreferences prefs,
    NotificationGateway gateway,
  ) async {
    if (prefs.getBool(kEnabled) ?? false) return;
    final stopa =
        prefs.getInt('${ExactAlarmScheduler.armedPrefix}$notifId') != null ||
            ExactAlarmScheduler.armedSeries(prefs, notifId).isNotEmpty ||
            prefs.getString(kArmedFingerprint) != null;
    if (!stopa) return;
    await zrusVseVcetnePevnychId(prefs, gateway);
    dev.log('[DoseReminder] připomínka vypnutá, ale budíky visely ⇒ zrušeny');
  }

  /// Zruš VŠECHNY nasazené budíky připomínky (primární + sérii) a zapomeň je.
  static Future<void> disarmAll(
    SharedPreferences prefs,
    NotificationGateway gateway,
  ) async {
    await gateway.cancel(notifId);
    for (final occ in ExactAlarmScheduler.armedSeries(prefs, notifId).values) {
      await gateway.cancel(occ.notifId);
    }
    await ExactAlarmScheduler.setArmedSeries(
      prefs,
      notifId,
      <int, ArmedOccurrence>{},
    );
    await ExactAlarmScheduler.setArmed(prefs, notifId, null);
    await prefs.remove(kArmedFingerprint);
  }

  /// N-ALARM2: „budík už vystřelil" — dorovnání v HLAVNÍM isolatu.
  ///
  /// Když připomínku doručí OS budík, **Dart u toho neběží**: [kLastFiredDate]
  /// zůstane nezapsané a jediná stopa je, že notifikace zmizela ze seznamu
  /// „pending" ([ExactAlarmScheduler.wasDelivered]). Kdyby se pak nejdřív
  /// přeplánovalo (start appky / návrat do popředí / změna nastavení), marker
  /// by se přepsal na zítřek — a smyčka by dnešek doručila ZNOVU.
  ///
  /// Tahle metoda tu stopu přečte DŘÍV, než ji cokoli přepíše, a napojí se na
  /// EXISTUJÍCÍ deduplikaci: zapíše [kLastFiredDate] (resp. uklidí snooze)
  /// a dopíše historii pod `histId` zapečeným v payloadu budíku. Používá TÝŽ
  /// nárok ([claimKey]) jako smyčka, takže se s ní nemůže poprat.
  ///
  /// Fail-open: nejde-li stav zjistit (`pendingAlarmIds() == null`) nebo budík
  /// ještě VISÍ, **neudělá nic** — den se neoznačí a doručení zůstává na
  /// smyčce / záložní cestě. Nikdy tedy nemůže připomínku umlčet.
  ///
  /// Vrací `true`, pokud něco dorovnala.
  /// [grace] — jak dlouho po termínu se ještě čeká, než se výskyt považuje za
  /// „měl vystřelit". Výchozí [ExactAlarmScheduler.fallbackGrace] (3 min) kryje
  /// jitter OEM budíků. `Duration.zero` se používá JEN z [ensureAlarmArmed],
  /// kde se výskyt stejně chystá zaniknout — tam se nečeká na čas, ale čte se
  /// důkaz („visí ještě mezi pending?").
  static Future<bool> reconcileDeliveredAlarm(
    SharedPreferences prefs, {
    required NotificationGateway gateway,
    DateTime? now,
    Duration? grace,
  }) async {
    if (!(prefs.getBool(kEnabled) ?? false)) return false;
    final at = now ?? DateTime.now();
    final nowMs = at.millisecondsSinceEpoch;

    // Kandidáti = nasazené výskyty, jejichž čas už minul (+ grace na jitter).
    final candidates = <int, ArmedOccurrence>{};
    final primaryMs =
        prefs.getInt('${ExactAlarmScheduler.armedPrefix}$notifId');
    if (primaryMs != null) {
      candidates[primaryMs] =
          ArmedOccurrence(notifId, prefs.getString(kAlarmHistId));
    }
    candidates.addAll(ExactAlarmScheduler.armedSeries(prefs, notifId));

    final graceMs =
        (grace ?? ExactAlarmScheduler.fallbackGrace).inMilliseconds;
    final due = candidates.entries
        .where((e) => nowMs >= e.key + graceMs)
        .toList()
      ..sort((a, b) => a.key.compareTo(b.key));
    if (due.isEmpty) return false;

    final pending = await gateway.pendingAlarmIds();
    if (pending == null) return false; // nezjistitelné → radši nic

    var handled = false;
    for (final e in due) {
      if (!ExactAlarmScheduler.wasDelivered(pending, e.value.notifId)) {
        continue; // budík pořád VISÍ = nedoručil → nech to smyčce
      }
      final snoozeUntil = prefs.getInt(kSnoozeUntilMs) ?? 0;
      final isSnooze = snoozeUntil == e.key;
      final firedAt = DateTime.fromMillisecondsSinceEpoch(e.key);
      // Už to někdo dorovnal (smyčka) → jen ukliď evidenci.
      final alreadyMarked =
          !isSnooze && prefs.getString(kLastFiredDate) == dayKey(firedAt);
      if (alreadyMarked) {
        await ExactAlarmScheduler.forgetOccurrence(prefs, notifId, e.key);
        continue;
      }
      final claimed = await ExactAlarmScheduler.tryClaim(
        prefs,
        key: claimKey,
        stamp: e.key,
      );
      if (!claimed) continue; // doručení eviduje jiný isolate
      try {
        // ⚠️ Snooze se do [kLastFiredDate] NEZAPISUJE — stejně jako to nedělá
        // smyčka (`_deliverDoseReminder` s `markDay: null`). Snooze přes
        // půlnoc by jinak umlčel připomínku NÁSLEDUJÍCÍHO dne.
        if (isSnooze) {
          await prefs.remove(kSnoozeUntilMs);
        } else {
          await prefs.setString(kLastFiredDate, dayKey(firedAt));
        }
        final histId = e.value.histId ?? NotificationCenter.newId();
        final spec = buildSpec(prefs);
        await NotificationCenter.record(
          id: histId,
          type: channelId,
          title: spec.title,
          body: spec.body,
          payload: NotificationCenter.payloadFor(
            histId,
            base: <String, dynamic>{'kind': 'insulin_dose'},
          ),
        );
        await ExactAlarmScheduler.forgetOccurrence(prefs, notifId, e.key);
        handled = true;
        dev.log('[DoseReminder] budík $firedAt doručil → dedup marker zapsán');
      } catch (err) {
        dev.log('[DoseReminder] reconcileDeliveredAlarm selhalo: $err');
      } finally {
        await ExactAlarmScheduler.releaseClaim(prefs, claimKey);
      }
    }
    return handled;
  }

  // ── Instanční API (hlavní isolate) ────────────────────────────────────

  /// Naplánuj / přeplánuj denní připomínku podle aktuálního nastavení.
  Future<void> checkAndReschedule() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    final enabled = prefs.getBool(kEnabled) ?? false;
    if (!enabled) {
      // Vypnuto → zruš JAK budíky, TAK případnou visící tile.
      await _gateway.cancel(notifId);
      await prefs.remove(kLastFiredDate);
      await disarmAll(prefs, _gateway);
      return;
    }
    // ⭐ B11 / B36: jazyk textu pro budík i smyčku (pozadí lokalizace nemá).
    // Best-effort: chyba ⇒ zůstane poslední známý / čeština.
    try {
      if (GetIt.instance.isRegistered<UserSettingsService>()) {
        final jazyk =
            await GetIt.instance<UserSettingsService>().getLanguage();
        if (const <String>['cs', 'en', 'sk'].contains(jazyk) &&
            prefs.getString(kJazyk) != jazyk) {
          await prefs.setString(kJazyk, jazyk);
        }
      }
    } catch (e) {
      dev.log('[DoseReminder] jazyk připomínky nezjištěn: $e');
    }
    // N-ALARM2: NEJDŘÍV přečti stopu „budík už vystřelil", teprve pak smíme
    // markery přepsat. Bez tohohle pořadí by návrat do popředí pár minut po
    // cinknutí smazal důkaz o doručení a smyčka by připomínku poslala podruhé.
    await reconcileDeliveredAlarm(prefs, gateway: _gateway);
    // ⚠️ ZDE SE UŽ NEVOLÁ `cancel(notifId)`.
    //   * Přeplánování téhož ID přes `scheduleExact` starý AlarmManager alarm
    //     nahrazuje samo (týž PendingIntent), takže na to `cancel` nebyl
    //     potřeba.
    //   * Zato `cancel` zavíral i ZOBRAZENOU notifikaci — takže když uživatel
    //     otevřel appku kvůli tomu, že mu připomínka cinkla, připomínka mu
    //     před očima zmizela nepřečtená. Doručení má přednost.
    await ensureAlarmArmed(prefs, gateway: _gateway, force: true);
  }

  /// DEBUG (bez adb): naplánuj JEDNORÁZOVOU testovací připomínku za [sec] s.
  /// Vrátí lidský výsledek (čas + tz + případná chyba) k zobrazení v UI.
  Future<String> scheduleTestInSeconds(int sec) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final fireAt = DateTime.now().add(Duration(seconds: sec));
      final tzTime = tz.TZDateTime.from(fireAt, tz.local);
      const testTitle = '💉 TEST připomínky dávky';
      // ⭐ B11: i diagnostický test ukazuje nový text bez příkazu.
      final testBody = '${buildSpec(prefs).body} [test]';
      await _plugin.zonedSchedule(
        notifId + 2,
        testTitle,
        testBody,
        tzTime,
        NotificationDetails(
          android: AndroidNotificationDetails(
            channelId,
            channelName,
            channelDescription: channelDesc,
            importance: Importance.high,
            priority: Priority.high,
            // N-READ (2026-08): i diagnostická notifikace je rozbalitelná.
            styleInformation: NotificationCenter.bigText(testTitle, testBody),
          ),
        ),
        androidScheduleMode: AndroidScheduleMode.exactAllowWhileIdle,
        uiLocalNotificationDateInterpretation:
            UILocalNotificationDateInterpretation.absoluteTime,
      );
      final hh = tzTime.hour.toString().padLeft(2, '0');
      final mm = tzTime.minute.toString().padLeft(2, '0');
      final ss = tzTime.second.toString().padLeft(2, '0');
      return 'Naplánováno na $hh:$mm:$ss (tz=${tz.local.name}). Počkejte ~1 min.';
    } catch (e) {
      return 'CHYBA plánování: $e';
    }
  }

  /// DEBUG (bez adb): PLNÁ diagnostika notifikací. Vyžádá oprávnění, zjistí
  /// jejich stav, pošle OKAMŽITOU notifikaci na kanálu připomínky a naplánuje
  /// jednu za 60 s. Z výsledku poznáme, KTERÁ vrstva selhává:
  ///   - okamžitá NE        → kanál/oprávnění blokované
  ///   - okamžitá ANO, 60s NE → plánovač/alarm (dřív: chybějící
  ///     `ScheduledNotificationReceiver` v manifestu — opraveno 2026-08-07;
  ///     zbývající podezřelí jsou OEM „uspávače" typu Samsung/MIUI)
  Future<String> runNotificationDiagnostics() async {
    final sb = StringBuffer();
    try {
      final android = _plugin.resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin>();
      if (android == null) {
        return 'Diagnostika je dostupná jen na Androidu.';
      }

      // 1) Vyžádej oprávnění (idempotentní) + zjisti stav.
      await android.requestNotificationsPermission();
      await android.requestExactAlarmsPermission();
      final notifEnabled = await android.areNotificationsEnabled();
      final canExact = await android.canScheduleExactNotifications();

      sb.writeln('• Upozornění povolená: ${notifEnabled ?? "?"}');
      sb.writeln('• Přesné alarmy povolené: ${canExact ?? "?"}');
      sb.writeln('• Časové pásmo: ${tz.local.name}');

      // N-ALARM: co je právě NASAZENÉ jako přesný budík. Prázdný seznam
      // v době, kdy má být připomínka zapnutá, = budík se nenasadil.
      final pending = await _gateway.pendingAlarmIds();
      sb.writeln(
        '• Nasazené budíky: ${pending == null ? "nezjistitelné" : (pending.isEmpty ? "žádné" : pending.join(", "))}',
      );
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final armedMs = prefs.getInt('${ExactAlarmScheduler.armedPrefix}$notifId');
      sb.writeln(
        '• Budík připomínky dávky: ${armedMs == null ? "není" : DateTime.fromMillisecondsSinceEpoch(armedMs).toString()}',
      );

      // N-READ (2026-08): styl se liší podle textu → details per notifikaci.
      NotificationDetails detailsFor(String title, String body) =>
          NotificationDetails(
            android: AndroidNotificationDetails(
              channelId,
              channelName,
              channelDescription: channelDesc,
              importance: Importance.high,
              priority: Priority.high,
              styleInformation: NotificationCenter.bigText(title, body),
            ),
          );

      // 2) OKAMŽITÁ notifikace na stejném kanálu — test kanálu.
      const immTitle = '🔔 OKAMŽITÝ test';
      const immBody = 'Vidíte-li tohle HNED, kanál připomínky funguje.';
      await _plugin.show(
        notifId + 3,
        immTitle,
        immBody,
        detailsFor(immTitle, immBody),
      );
      sb.writeln('• Okamžité upozornění odesláno (čekejte HNED).');

      // 3) NAPLÁNOVANÁ za 60 s — test plánovače / přesného alarmu.
      final fireAt = DateTime.now().add(const Duration(seconds: 60));
      final tzTime = tz.TZDateTime.from(fireAt, tz.local);
      const schTitle = '💉 NAPLÁNOVANÝ test (60 s)';
      const schBody = 'Vidíte-li tohle za minutu, plánovaná upozornění fungují.';
      await _plugin.zonedSchedule(
        notifId + 2,
        schTitle,
        schBody,
        tzTime,
        detailsFor(schTitle, schBody),
        androidScheduleMode: AndroidScheduleMode.exactAllowWhileIdle,
        uiLocalNotificationDateInterpretation:
            UILocalNotificationDateInterpretation.absoluteTime,
      );
      final hh = tzTime.hour.toString().padLeft(2, '0');
      final mm = tzTime.minute.toString().padLeft(2, '0');
      final ss = tzTime.second.toString().padLeft(2, '0');
      sb.writeln('• Naplánováno na $hh:$mm:$ss (za 60 s).');
    } catch (e) {
      sb.writeln('CHYBA: $e');
    }
    return sb.toString();
  }

  Future<void> cancel() async {
    await _gateway.cancel(notifId);
    final prefs = await SharedPreferences.getInstance();
    await disarmAll(prefs, _gateway);
    dev.log('[DoseReminder] cancelled');
  }

  /// Dorovnání při startu / foreground.
  ///
  /// ⭐ K3-4 / NEW19 + M17 (Q2c): tlačítka „Uložit dávku / Načíst přes NFC /
  /// Odložit" už nejsou. Tady se jen JEDNORÁZOVĚ uklidí jejich staré příznaky:
  ///  * [kPendingSave] ⇒ ⛔ ŽÁDNÁ dávka se nevloží (dřív `_autoLogDose` vložil
  ///    dávku s časem „teď" a AKTUÁLNÍM nastavením — klik v 8:00, otevření
  ///    v 10:15 ⇒ 10 U „v 10:15" ⇒ špatné IOB k obědu). Místo toho jedna
  ///    informativní notifikace (DK11 — nic nezmizí potichu), že se dávka
  ///    neuložila a ať ji uživatel zapíše; klepnutí vede na zápis dávky.
  ///  * [kPendingSnooze] (staré „Odložit") ⇒ ⚖️ převede se na odložení o 1 h
  ///    OD TEĎ (připomínka navíc = bezpečnější než zmeškaná dávka pomalého
  ///    inzulinu; dávku to nevkládá).
  ///
  /// Vrací vždy `false` (dřív `true` = „otevři NFC sken"). Signatura zůstává
  /// kvůli volajícím (`dashboard_page.dart` — úprava ve V4-D,
  /// `background_cgm_service.dart`).
  Future<bool> checkPendingOnStartup() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();

    // N-ALARM2: PRVNÍ krok — přečti stopu „budík už vystřelil". Musí to být
    // dřív než `checkAndReschedule()`, který markery přepisuje.
    await reconcileDeliveredAlarm(prefs, gateway: _gateway);

    await uklidStarychPriznaku(prefs, gateway: _gateway);

    // Po startu vždy zajisti, že je naplánováno (idempotentní).
    await checkAndReschedule();
    return false;
  }

  /// ⭐ V4-OPRAVY (revize V4, nález 1): uživatel stiskl tlačítko na STARÉ
  /// tile připomínky (budík nasazený buildem před V4-A visí v AlarmManageru,
  /// dokud ho nový build nepřenasadí). Volá handler klepnutí — i v background
  /// isolatu ⇒ ⛔ žádný Drift / GetIt, jen SharedPreferences + brána.
  ///
  /// * „Uložit dávku" ([staraAkceUlozit]) ⇒ ⛔ dávka se NEVKLÁDÁ. Nejdřív se
  ///   trvale zapíše [kStareUlozitMs] (nic nezmizí, ani když isolate hned
  ///   skončí), pak se hned zkusí ukázat informace 7010 „Dávka z notifikace
  ///   se NEULOŽILA — zapiš ji". Povedlo se ⇒ příznak pryč; nepovedlo ⇒
  ///   ukáže ji [uklidStarychPriznaku] při dalším otevření appky.
  /// * „Odložit" ([staraAkceOdlozit]) ⇒ připomínka o 1 h od STISKU (přesně
  ///   jako dřív). Budík nasadí nejbližší `ensureAlarmArmed` (smyčka / start),
  ///   smyčka ji doručí i bez budíku. Dávku to nevkládá.
  static Future<void> zaznamenatStareTlacitko(
    SharedPreferences prefs,
    String actionId, {
    required NotificationGateway gateway,
    DateTime? now,
  }) async {
    final at = now ?? DateTime.now();
    if (actionId == staraAkceOdlozit) {
      final until = at.add(const Duration(hours: 1)).millisecondsSinceEpoch;
      final dosud = prefs.getInt(kSnoozeUntilMs) ?? 0;
      if (until > dosud) await prefs.setInt(kSnoozeUntilMs, until);
      dev.log('[DoseReminder] staré „Odložit" ⇒ připomínka o 1 h od stisku');
      return;
    }
    if (actionId != staraAkceUlozit) return;
    await prefs.setInt(kStareUlozitMs, at.millisecondsSinceEpoch);
    final ukazano = await _ukazInfoNeulozeno(gateway, stisknuto: at);
    if (ukazano) await prefs.remove(kStareUlozitMs);
    dev.log(
      '[DoseReminder] staré „Uložit dávku" ⇒ ŽÁDNÁ dávka; informace '
      '${ukazano ? "ukázána hned" : "počká na otevření appky"}',
    );
  }

  /// V4-OPRAVY (revize V4, nález 6): staré „Odložit" (příznak bez času) se
  /// převede na připomínku jen do tohoto okna po posledním plánovaném čase.
  static const Duration staraOdlozeniOkno = Duration(hours: 3);

  /// V4-OPRAVY: ID informace „odložená připomínka se nepřevedla".
  static const int odlozeniNeprevedenoNotifId = 7013;

  /// Poslední plánovaný čas připomínky ≤ [now] (dnes, jinak včera).
  static DateTime posledniPlanovanyCas(SharedPreferences prefs, DateTime now) {
    final hour = prefs.getInt(kHour) ?? 8;
    final minute = prefs.getInt(kMinute) ?? 0;
    final dnes = DateTime(now.year, now.month, now.day, hour, minute);
    return dnes.isAfter(now)
        ? DateTime(now.year, now.month, now.day - 1, hour, minute)
        : dnes;
  }

  static Future<void> _ukazInfoOdlozeniNeprevedeno(
    NotificationGateway gateway,
  ) async {
    final l = await l10nProNotifikace();
    final title = l.doseSnoozeNotConvertedTitle;
    final body = l.doseSnoozeNotConvertedBody;
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'insulin_dose'},
    );
    try {
      await gateway.show(
        odlozeniNeprevedenoNotifId,
        NotificationSpec(
          title: title,
          body: body,
          channelId: channelId,
          channelName: channelName,
          channelDesc: channelDesc,
          payload: payload,
        ),
      );
    } catch (e) {
      dev.log('[DoseReminder] info „odložení nepřevedeno" selhalo: $e');
    }
    await NotificationCenter.record(
      id: histId,
      type: channelId,
      title: title,
      body: body,
      payload: payload,
    );
  }

  /// Informace 7010 „dávka z notifikace se NEULOŽILA". Vrací `true`, když
  /// ji brána přijala (⛔ nikdy nehází).
  static Future<bool> _ukazInfoNeulozeno(
    NotificationGateway gateway, {
    DateTime? stisknuto,
  }) async {
    final kdy = stisknuto == null
        ? ''
        : ' (${stisknuto.hour}:${stisknuto.minute.toString().padLeft(2, '0')})';
    final l = await l10nProNotifikace();
    final title = l.doseFromNotificationNotSavedTitle;
    final body = l.doseFromNotificationNotSavedBody(kdy);
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'insulin_dose'},
    );
    try {
      await gateway.show(
        notSavedInfoNotifId,
        NotificationSpec(
          title: title,
          body: body,
          channelId: channelId,
          channelName: channelName,
          channelDesc: channelDesc,
          payload: payload,
        ),
      );
    } catch (e) {
      dev.log('[DoseReminder] info „neuloženo" selhalo: $e');
      return false;
    }
    await NotificationCenter.record(
      id: histId,
      type: channelId,
      title: title,
      body: body,
      payload: payload,
    );
    return true;
  }

  /// ⭐ K3-4 / M17: úklid starých příznaků tlačítek (statické kvůli testu).
  ///
  /// ⛔ Nikdy nevkládá dávku. Vrací `true`, když našel „Uložit dávku", které
  /// se neprovedlo (a ukázal o tom informaci).
  ///
  /// V4-OPRAVY: navíc [kStareUlozitMs] (stisk staré tile PO aktualizaci,
  /// informaci se nepodařilo ukázat hned) ⇒ informace 7010; příznak se smaže
  /// až po úspěšném zobrazení (nic nezmizí potichu).
  static Future<bool> uklidStarychPriznaku(
    SharedPreferences prefs, {
    required NotificationGateway gateway,
    DateTime? now,
  }) async {
    var stareTlacitko = false;
    final stisk = prefs.get(kStareUlozitMs);
    if (stisk != null) {
      stareTlacitko = true;
      final ukazano = await _ukazInfoNeulozeno(
        gateway,
        stisknuto:
            stisk is int ? DateTime.fromMillisecondsSinceEpoch(stisk) : null,
      );
      if (ukazano) await prefs.remove(kStareUlozitMs);
    }
    if (prefs.get(kPendingSnooze) != null) {
      // V4-REVIZE: `get == true`, ne `getBool` — hodnota jiného typu ze
      // starého buildu by hodila TypeError dřív, než se smaže `kPendingSave`.
      final bylo = prefs.get(kPendingSnooze) == true;
      await prefs.remove(kPendingSnooze);
      if (bylo) {
        final at = now ?? DateTime.now();
        // V4-OPRAVY (revize V4, nález 6): kdy bylo „Odložit" stisknuto, starý
        // příznak neví. Převést na připomínku má smysl jen krátce po
        // plánovaném čase; o hodiny/dny později by „aplikuj 10 U (pomalý)"
        // v nezvyklou dobu hrozilo DVOJÍ dávkou ⇒ jen informace.
        if (at.difference(posledniPlanovanyCas(prefs, at)) <=
            staraOdlozeniOkno) {
          final until = at.add(const Duration(hours: 1));
          await prefs.setInt(kSnoozeUntilMs, until.millisecondsSinceEpoch);
        } else {
          await _ukazInfoOdlozeniNeprevedeno(gateway);
        }
      }
    }
    final save = prefs.get(kPendingSave);
    if (save == null) return stareTlacitko;
    await prefs.remove(kPendingSave);
    if (save != true) return stareTlacitko;
    await _ukazInfoNeulozeno(gateway);
    dev.log(
      '[DoseReminder] K3-4: starý příznak „Uložit dávku" uklizen '
      '— ŽÁDNÁ dávka nevložena',
    );
    return true;
  }
}

/// ⭐ OPR-1 bod 2 (NOC-B11-01): dnešní dávka pro nové vyhodnocení zrušení
/// připomínky po smazání / opravě jiné dávky.
typedef DavkaProPripominku = ({
  String? id,
  String typ,
  String? pero,
  DateTime cas,
  double jednotky,
});

/// ⭐ OPR-1 bod 2: výsledek [InsulinDoseReminderService.poZmeneDavky].
enum VysledekZmenyDavky {
  /// Změněná dávka připomínku nerušila (nebo už je po čase připomínky).
  nic,

  /// Zrušení zůstává — drží ho jiná (nebo opravená) dávka.
  prevedeno,

  /// Zrušení vráceno — připomínka dnes zase přijde.
  vraceno,
}

/// ⭐ B11 (M-089): záznam „dnešní připomínka zrušena zápisem dávky"
/// ([InsulinDoseReminderService.kZrusenoDnes]).
@immutable
class ZruseniPripominky {
  const ZruseniPripominky({
    required this.den,
    required this.casDavky,
    required this.jednotky,
    required this.hodina,
    required this.minuta,
    required this.typ,
    this.idDavky,
  });

  /// ⭐ OPR-1 bod 2 (NOC-B11-01): identita dávky, která připomínku zrušila
  /// = `idempotencyKey` lokálního řádku dávky (unikátní; u ručního zápisu
  /// = lokální UUID, u skenu pera klíč pera, u dávky ze serveru klíč
  /// serveru). `null` = starý záznam (před OPR-1) ⇒ dávka se pozná podle
  /// shody času a jednotek.
  final String? idDavky;

  /// Den zrušení — formát [InsulinDoseReminderService.dayKey] („YYYY-M-D").
  final String den;

  /// Čas zapsané dávky (místní čas).
  final DateTime casDavky;

  /// Velikost zapsané dávky (U).
  final double jednotky;

  /// Čas zrušené připomínky.
  final int hodina;
  final int minuta;

  /// Typ připomínky (`long` | `rapid`).
  final String typ;

  String doJson() => jsonEncode(<String, Object>{
        'den': den,
        'cas_davky_ms': casDavky.millisecondsSinceEpoch,
        'u': jednotky,
        'hodina': hodina,
        'minuta': minuta,
        'typ': typ,
        if (idDavky != null) 'id': idDavky!,
      });

  /// `null` = žádný záznam. Poškozený záznam hodí výjimku (volající ji
  /// převede na „nezrušeno").
  static ZruseniPripominky? zJson(String? raw) {
    if (raw == null || raw.isEmpty) return null;
    final m = jsonDecode(raw) as Map<String, dynamic>;
    return ZruseniPripominky(
      den: m['den'] as String,
      casDavky:
          DateTime.fromMillisecondsSinceEpoch((m['cas_davky_ms'] as num).toInt()),
      jednotky: (m['u'] as num).toDouble(),
      hodina: (m['hodina'] as num).toInt(),
      minuta: (m['minuta'] as num).toInt(),
      typ: m['typ'] as String,
      idDavky: m['id'] is String ? m['id'] as String : null,
    );
  }
}

// V6-Z (PREDAT V4-2): mrtvý kód po K3-4 smazán — `consumePendingNfc()` (starý
// příznak uklízí `uklidStarychPriznaku` výš) a most `InsulinCartridgeBridge`
// (`onDoseLogged`; auto-log dávky z připomínky už neexistuje, nikdo ho nevolal).
