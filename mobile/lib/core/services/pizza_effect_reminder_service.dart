import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/utils/pizza_notification_text.dart'; // B8.3
import 'package:mobile/data/models/delayed_absorption.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/delayed_absorption_api_client.dart';

/// Dotaz na serverem přepočtenou druhou (pizza) dávku pro danou porci.
///
/// ⛔ Vrací to, co řekl SERVER — včetně `secondDoseBasis`. Rozhodnutí, jestli
/// se číslo smí použít, dělá [PizzaEffectReminderService], ať pravidlo žije na
/// jednom místě vedle pojistky, kterou chrání.
typedef SecondDoseLookup = Future<DelayedAbsorptionInfo?> Function({
  required int mealId,
  required double portion,
});

/// ⭐ B8.3 (medicínský audit 2026-10; NOC-OTAZKY B24, B27): stav v OKAMŽIKU
/// NAPLÁNOVÁNÍ pro text notifikace (`pizzaNotifikace`). Pozadí nemá databázi
/// ⇒ text se sestaví z těchto hodnot a nese čas měření. ⛔ Nic nepočítá dávku.
class PizzaTextKontext {
  /// Kdy byl stav zachycen (≈ zápis jídla / potvrzení návrhu).
  final DateTime zachyceno;

  /// Z kolika jídel číslo je (N, `second_dose_sample_count`).
  final int sampleCount;
  final double? usualMax;
  final bool aboveUsualMax;
  final double? tddAvg;
  final bool aboveTdd40;

  /// Věta „na čem číslo stojí" — použije se, když číslo NENÍ.
  final String? doseNote;
  final double? cgm;
  final String? cgmArrow;
  final DateTime? cgmTime;
  final double? iob;

  /// ⭐ B27: čas zápisu jídla (věta „jídlo zapsané zpětně").
  final DateTime? mealCreatedAt;

  /// `cs` / `en` / `sk` (B36).
  final String lang;

  const PizzaTextKontext({
    required this.zachyceno,
    this.sampleCount = 0,
    this.usualMax,
    this.aboveUsualMax = false,
    this.tddAvg,
    this.aboveTdd40 = false,
    this.doseNote,
    this.cgm,
    this.cgmArrow,
    this.cgmTime,
    this.iob,
    this.mealCreatedAt,
    this.lang = 'cs',
  });

  /// Z odpovědi serveru + stavu karty. [info] smí být `null` (ruční zadání).
  factory PizzaTextKontext.zInfo(
    DelayedAbsorptionInfo? info, {
    required DateTime zachyceno,
    double? cgm,
    String? cgmArrow,
    DateTime? cgmTime,
    double? iob,
    DateTime? mealCreatedAt,
    String lang = 'cs',
  }) =>
      PizzaTextKontext(
        zachyceno: zachyceno,
        sampleCount: info?.secondDoseSampleCount ?? 0,
        usualMax: info?.secondDoseUsualMax,
        aboveUsualMax: info?.secondDoseAboveUsualMax ?? false,
        tddAvg: info?.secondDoseTddAvg,
        aboveTdd40: info?.secondDoseAboveTdd40 ?? false,
        doseNote: info == null
            ? null
            : SecondDoseExplainer.sentence(
                basis: info.secondDoseBasis,
                sampleCount: info.secondDoseSampleCount,
                portionMultiplier: info.secondDosePortionMultiplier,
                measuredRange: info.secondDoseMeasuredPortionRange,
              ),
        cgm: cgm,
        cgmArrow: cgmArrow,
        cgmTime: cgmTime,
        iob: iob,
        mealCreatedAt: mealCreatedAt,
        lang: lang,
      );
}

/// M264a: Pizza Effect Reminder — naplánuje lokální notifikaci po jídle
/// s opožděným vstřebáváním (pizza efekt).
///
/// AUDIT v6: přepnuto z in-memory [Timer] na [zonedSchedule] (OS-level
/// AlarmManager), takže připomínka vyskočí i když je appka ZAVŘENÁ /
/// zabitá systémem — stejná cesta jako ostatní notifikace.
///
/// 2026-08-07 — PŘIPOMÍNKA BEZ JEDNOTEK
/// ------------------------------------
/// Pizza efekt smí nově pocházet i z RUČNÍHO ZADÁNÍ uživatele („tohle jídlo
/// mívá druhý vzestup po hodině"), protože automatická detekce potřebuje ≥3
/// vyhodnocené záznamy na jedno jídlo a u pizzy rozepsané po pizzeriích se
/// jich nikdy nedočká.
///
/// ⛔ Ruční zadání ale NESMÍ vyrobit počet jednotek — bolus kalkulačka je
/// klinické jádro projektu. Proto je [dose] nově NULLABLE:
/// když jednotky z měření nejsou, připomínka řekne „zkontrolujte se" a číslo
/// si nevymyslí. Zdroj (vy / aplikace) je vidět v textu.
///
/// Deduplikační logiku (fronta + `wasFired` + úklid stavu) tahle změna
/// NEMĚNÍ — jen se na ni napojuje.
///
/// 2026-09-02 — KOTVA ČASU + VAZBA NA ZÁZNAM JÍDLA
/// -----------------------------------------------
/// Dvě podezření majitele z reálného používání:
///
///  1. „Chodí ~2× později, než je nastaveno." V kódu žádný násobič není —
///     ale čas se počítal od **potvrzení doporučení** (`DateTime.now()`),
///     zatímco uživatel ho nastavuje jako „za jak dlouho **po jídle**" a jídlo
///     smí být zadané až 60 min zpětně (`quick_add_page` BUG-025). Kdo zadá
///     jídlo 40 min po dojedení s připomínkou 60 min, dostal ji 100 min po
///     jídle. Nově je kotvou ČAS JÍDLA ([computeFireAt]); když už termín
///     uplynul, připomínka přijde co nejdřív a dialog to řekne.
///
///  2. „Po úpravě porce zůstává dávka stejná." Připomínka neměla ŽÁDNOU vazbu
///     na záznam jídla: úprava času ji nepřeplánovala, smazání ji nezrušilo,
///     změna porce nechala staré číslo. Nově si pamatuje `localUuid` jídla,
///     jeho čas a porci ([onMealEventEdited], [onMealEventDeleted]).
///
/// ⛔ Číslo jednotek se tu NIKDY nepřepočítává — pochází ze serveru
/// (`avg_second_dose`) a bolus kalkulačka je klinické jádro
/// projektu. Když se po naplánování změní porce, appka číslo ZAHODÍ
/// a řekne „ověřte dávku" — radši žádné číslo než číslo, které bylo spočítané
/// pro jiný vstup.
///
/// 2026-09-02 (později týž den) — DRUHÁ DÁVKA UŽ ŠKÁLUJE S PORCÍ
/// -------------------------------------------------------------
/// Server nově `avg_second_dose` PŘEPOČÍTÁVÁ na zadanou porci (na výslovný
/// pokyn majitele; detaily `backend/services/meal_protocol_service.py`, blok
/// „NORMALIZACE DRUHÉ (pizza) DÁVKY"). Číslo, které sem dorazí, je tedy
/// správné PRO PORCI PLATNOU V OKAMŽIKU VÝPOČTU.
///
/// ⭐ Zahazování čísla při změně porce ([onMealEventEdited]) přesto ZŮSTÁVÁ
/// a ⛔ NESMÍ se zrušit. Důvody:
///   1. Přepočet je SERVEROVÝ. Mobil nové číslo nemá odkud vzít — a spočítat
///      si ho sám ⛔ NESMÍ (bezpečnostní meze, stropy i „mimo naměřený rozsah"
///      žijí na serveru). Zrušit zahazování by znamenalo nechat viset číslo
///      spočítané pro STAROU porci, tedy přesně tu chybu, kvůli které to
///      zahazování vzniklo — jen hůř viditelnou, protože by teď „vypadalo
///      přepočítaně".
///   2. Zahazování řeší i případy, které přepočet neřeší vůbec: uživatel může
///      porci změnit na takovou, pro kterou server číslo VĚDOMĚ NEVYDÁ (mimo
///      naměřený rozsah).
///
/// 2026-09-22 — PO ZMĚNĚ PORCE SE SERVERU ZNOVU ZEPTÁME
/// ----------------------------------------------------
/// Rozhodnutí majitele (16. 9. 2026): číslo se po změně porce nemá jen zahodit,
/// appka se má serveru ZNOVU ZEPTAT a číslo nahradit. Hotovo v
/// [onMealEventEdited] přes [_refreshSecondDoseFromServer].
///
/// ⛔ Matematika se tím NEMĚNÍ. Mobil si dávku ⛔ nepočítá — ptá se
/// `GET /api/v1/meals/{mealId}/delayed-absorption?portions=…`, což je TÁŽ
/// serverová funkce (`detect_delayed_absorption`) s TÝMŽ násobitelem
/// (`_resolve_portion_multiplier`), jakou použije `/bolus-calculator/suggest`
/// při zadání jídla. Mění se jen KDY se ptáme.
///
/// ⭐ Zahazování z bodů 1–2 výš ZŮSTALO NEDOTČENÉ a je PRVNÍ v pořadí:
///   1. připomínka se nejdřív přeplánuje BEZ čísla (dnešní chování, včetně
///      textu „ověřte dávku"),
///   2. teprve pak se jde na síť — takže offline, timeout ani pomalá odpověď
///      ⛔ nemůžou naplánování zdržet ani shodit (fail-open),
///   3. číslo se přijme JEN když ho server výslovně označí za přepočtené NA
///      TUTO porci ([SecondDoseBasis.scaledToPortion]). Jakákoli jiná odpověď
///      (`unscaled_*` = nepřepočteno, `hidden_*` = server ho vědomě nevydal)
///      ⛔ nechá připomínku bez čísla.
/// [doseNote] navíc už při plánování říká, NA ČEM to číslo stojí.
class PizzaEffectReminderService {
  PizzaEffectReminderService._();

  static const _channelId = 'pizza_effect_reminder';
  static const _notifId = 30;
  static const _prefPendingDose = 'pizza_pending_dose';
  /// Zpoždění OD JÍDLA (min) — to, co uživatel nastavil / appka naměřila.
  /// Odklad („snooze") ho NEPŘEPISUJE, aby šlo po úpravě času jídla přeplánovat
  /// od správné kotvy.
  static const _prefPendingDelay = 'pizza_pending_delay_min';
  static const _prefPendingFireAt = 'pizza_pending_fire_at_ms';
  static const _prefPendingSuggestionId = 'pizza_pending_suggestion_id';
  /// `declared` / `detected` / `both` — ať i notifikace umí říct, čí je to údaj.
  static const _prefPendingSource = 'pizza_pending_source';
  /// Vazba na záznam jídla (2026-09-02): `meal_events.local_uuid`, čas jídla
  /// a porce, pro kterou byla připomínka naplánovaná.
  static const _prefPendingMealUuid = 'pizza_pending_meal_uuid';
  static const _prefPendingMealTime = 'pizza_pending_meal_time_ms';
  static const _prefPendingPortion = 'pizza_pending_portion';
  /// ⭐ V1-E / M46 (2026-09-25): název jídla — jen do textu opožděně
  /// doručeného plánu („po jídle <název> v hh:mm"). Volitelný.
  static const _prefPendingMealName = 'pizza_pending_meal_name';
  /// `true` = porce se po naplánování změnila → původní číslo se zahodilo.
  static const _prefPendingPortionChanged = 'pizza_pending_portion_changed';
  /// `true` (2026-09-22) = číslo v připomínce je NÁHRADA po změně porce —
  /// server ho vydal až pro NOVOU porci. ⛔ Musí přežít restart appky, jinak by
  /// `checkPendingOnStartup` přeplánoval tutéž připomínku s jiným textem.
  static const _prefPendingPortionRescaled = 'pizza_pending_portion_rescaled';
  static const _prefEnabled = 'pizza_effect_notifications';

  // ⭐ B8.3 (medicínský audit 2026-10; NOC-OTAZKY B24, B27): vstupy textu
  // notifikace z OKAMŽIKU NAPLÁNOVÁNÍ. Pozadí nemá databázi ⇒ záložní
  // varianta: text se sestaví při naplánování (a při každém přeplánování ze
  // stejných uložených hodnot) a nese ČAS MĚŘENÍ. ⛔ Smyčka alarmů se nemění.
  static const _prefPendingSampleCount = 'pizza_pending_sample_count';
  static const _prefPendingUsualMax = 'pizza_pending_usual_max';
  static const _prefPendingAboveUsualMax = 'pizza_pending_above_usual_max';
  static const _prefPendingTddAvg = 'pizza_pending_tdd_avg';
  static const _prefPendingAboveTdd40 = 'pizza_pending_above_tdd40';
  static const _prefPendingDoseNote = 'pizza_pending_dose_note';
  static const _prefPendingCgm = 'pizza_pending_cgm';
  static const _prefPendingCgmArrow = 'pizza_pending_cgm_arrow';
  static const _prefPendingCgmTime = 'pizza_pending_cgm_time_ms';
  static const _prefPendingIob = 'pizza_pending_iob';
  /// ⭐ B27: čas ZÁPISU jídla (≈ `created_at`) — věta „jídlo zapsané zpětně".
  static const _prefPendingMealCreatedAt = 'pizza_pending_meal_created_ms';
  static const _prefPendingLang = 'pizza_pending_lang';
  static const _prefPendingKontextAt = 'pizza_pending_kontext_at_ms';

  static const List<String> _kontextKeys = <String>[
    _prefPendingSampleCount,
    _prefPendingUsualMax,
    _prefPendingAboveUsualMax,
    _prefPendingTddAvg,
    _prefPendingAboveTdd40,
    _prefPendingDoseNote,
    _prefPendingCgm,
    _prefPendingCgmArrow,
    _prefPendingCgmTime,
    _prefPendingIob,
    _prefPendingMealCreatedAt,
    _prefPendingLang,
    _prefPendingKontextAt,
  ];

  static Future<void> _setOrRemoveDouble(
    SharedPreferences prefs,
    String key,
    double? v,
  ) async {
    if (v != null) {
      await prefs.setDouble(key, v);
    } else {
      await prefs.remove(key);
    }
  }

  static Future<void> _setOrRemoveInt(
    SharedPreferences prefs,
    String key,
    int? v,
  ) async {
    if (v != null) {
      await prefs.setInt(key, v);
    } else {
      await prefs.remove(key);
    }
  }

  static Future<void> _setOrRemoveString(
    SharedPreferences prefs,
    String key,
    String? v,
  ) async {
    if (v != null && v.isNotEmpty) {
      await prefs.setString(key, v);
    } else {
      await prefs.remove(key);
    }
  }

  /// ⭐ B8.3: uloží stav pro text (B24). `null` ⇒ smaže (nový plán bez stavu
  /// nesmí převzít CGM / maximum z jiného jídla).
  static Future<void> _ulozKontext(
    SharedPreferences prefs,
    PizzaTextKontext? k,
  ) async {
    if (k == null) {
      for (final key in _kontextKeys) {
        await prefs.remove(key);
      }
      return;
    }
    await prefs.setInt(_prefPendingKontextAt, k.zachyceno.millisecondsSinceEpoch);
    await prefs.setInt(_prefPendingSampleCount, k.sampleCount);
    await _setOrRemoveDouble(prefs, _prefPendingUsualMax, k.usualMax);
    await prefs.setBool(_prefPendingAboveUsualMax, k.aboveUsualMax);
    await _setOrRemoveDouble(prefs, _prefPendingTddAvg, k.tddAvg);
    await prefs.setBool(_prefPendingAboveTdd40, k.aboveTdd40);
    await _setOrRemoveString(prefs, _prefPendingDoseNote, k.doseNote);
    await _setOrRemoveDouble(prefs, _prefPendingCgm, k.cgm);
    await _setOrRemoveString(prefs, _prefPendingCgmArrow, k.cgmArrow);
    await _setOrRemoveInt(
      prefs,
      _prefPendingCgmTime,
      k.cgmTime?.millisecondsSinceEpoch,
    );
    await _setOrRemoveDouble(prefs, _prefPendingIob, k.iob);
    await _setOrRemoveInt(
      prefs,
      _prefPendingMealCreatedAt,
      k.mealCreatedAt?.millisecondsSinceEpoch,
    );
    await prefs.setString(_prefPendingLang, k.lang);
  }

  static DateTime? _ms(int? v) =>
      v != null ? DateTime.fromMillisecondsSinceEpoch(v) : null;

  /// ⭐ B8.3: titulek + text notifikace (`pizzaNotifikace`) z uloženého stavu.
  ///
  /// * číslo [dose] ze serveru, ⛔ tady se nepočítá; „Doporučeno" pryč,
  /// * bez čísla ⇒ proč (změna porce / ruční zadání / `SecondDoseExplainer`)
  ///   + „Rozhodni podle glykémie.",
  /// * [portionRescaled] ⇒ první řádek „Porce se změnila, přepočteno…",
  /// * Y (dávky po první dávce) ⇒ ⚠️ záložní varianta B24: v okamžiku
  ///   naplánování 0, řádek se neukáže (pozadí nemá databázi dávek).
  @visibleForTesting
  static PizzaNotifikace textyZPrefs(
    SharedPreferences prefs, {
    required double? dose,
    required DateTime fireAt,
    String? source,
    bool portionChanged = false,
    bool portionRescaled = false,
  }) {
    final kontextAt = _ms(prefs.getInt(_prefPendingKontextAt));
    final mealTime = _ms(prefs.getInt(_prefPendingMealTime));
    String? vysvetleni;
    if (dose == null) {
      if (portionChanged) {
        vysvetleni = 'Porce jídla se po naplánování změnila — původní číslo '
            'už neplatí.';
      } else if (source == 'declared') {
        // 1613 (28. 10. 2026): vykání bez rodu (rozhodnutí U3).
        vysvetleni = 'Podle vašeho zadání se po tomto jídle musíte '
            'kompenzovat znovu.';
      } else {
        vysvetleni = prefs.getString(_prefPendingDoseNote) ??
            'Aplikace u tohoto jídla zatím nemá naměřenou obvyklou dávku.';
      }
    }
    final n = pizzaNotifikace(
      ted: kontextAt ?? DateTime.now(),
      jidlo: prefs.getString(_prefPendingMealName),
      casJidla: mealTime,
      obvyklaDavka: dose,
      pocetJidel: prefs.getInt(_prefPendingSampleCount) ?? 0,
      cgm: prefs.getDouble(_prefPendingCgm),
      sipka: prefs.getString(_prefPendingCgmArrow),
      casCgm: _ms(prefs.getInt(_prefPendingCgmTime)),
      iob: prefs.getDouble(_prefPendingIob),
      // Osobní maximum a 40 % patří ČÍSLU, pro které byly spočítané —
      // po změně porce bez nového čísla se neukážou (dose == null).
      osobniMax: prefs.getDouble(_prefPendingUsualMax),
      nadOsobnimMax: prefs.getBool(_prefPendingAboveUsualMax) ?? false,
      tddAvg: prefs.getDouble(_prefPendingTddAvg),
      nadTdd40: prefs.getBool(_prefPendingAboveTdd40) ?? false,
      casZapisuJidla: _ms(prefs.getInt(_prefPendingMealCreatedAt)),
      obvyklyCas: mealTime != null
          ? mealTime.add(
              Duration(minutes: prefs.getInt(_prefPendingDelay) ?? 0),
            )
          : fireAt,
      vysvetleniBezCisla: vysvetleni,
      zPlanovani: true,
      sCgmRadkem: kontextAt != null,
      jazyk: prefs.getString(_prefPendingLang) ?? 'cs',
    );
    if (dose != null && portionRescaled) {
      return PizzaNotifikace(
        title: n.title,
        body: 'Porce se změnila, přepočteno serverem na novou porci.\n'
            '${n.body}',
      );
    }
    return n;
  }

  /// Nejmenší náskok připomínky před „teď". Budík i fronta chtějí okamžik
  /// v budoucnu (`scheduleExact` odmítne minulost, `drain` by minulost
  /// vystřelil hned — ale až v příštím cyklu smyčky).
  static const Duration minLead = Duration(minutes: 1);

  /// ⭐ V1-E / M46 — rozhodnutí D007 (24. 9. 2026): druhá část je PLÁN
  /// s kotvou v čase jídla, ne korekce. Když připomínka dorazí o víc než
  /// tuhle dobu po plánovaném okamžiku, text ji JASNĚ označí jako opožděně
  /// doručený plán („NEJDE o aktuální doporučení").
  ///
  /// ⛔ Tohle NENÍ expirace: číslo plánu zůstává, připomínka se doručí
  /// vždy — i po 48 h. Hodnota jen odděluje „běžné zpoždění smyčky"
  /// (grace budíku 3 min + cyklus ~5 min) od „tohle je starý plán".
  static const Duration lateDeliveryThreshold = Duration(minutes: 15);

  /// ⚠️ TVRDÁ MEZ pro dotaz na server po změně porce. Připomínka je v tu chvíli
  /// UŽ NAPLÁNOVANÁ (bez čísla), takže tohle čekání ⛔ nemůže zdržet notifikaci
  /// ani její záchrannou síť — zdrží jen dovření editačního listu.
  /// Krátká schválně: lepší připomínka bez čísla než uživatel koukající na
  /// zaseknuté tlačítko.
  static const Duration defaultServerLookupTimeout = Duration(seconds: 4);

  /// Proměnná JEN kvůli testům (aby nemusely reálně čekat 4 s).
  /// ⛔ V produkci se nepřepisuje — hodnota je [defaultServerLookupTimeout].
  @visibleForTesting
  static Duration serverLookupTimeout = defaultServerLookupTimeout;

  static final _notifications = FlutterLocalNotificationsPlugin();

  /// Testovací seam: podstrčená brána místo pluginu (plugin má privátní
  /// konstruktor a v unit testech shazuje `MissingPluginException`).
  /// V produkci `null` = `PluginNotificationGateway` (chování beze změny).
  @visibleForTesting
  static NotificationGateway? gatewayOverride;

  /// Testovací seam pro dotaz na server. V produkci `null` = [_serverLookup].
  @visibleForTesting
  static SecondDoseLookup? secondDoseLookupOverride;

  /// Produkční dotaz: TENTÝŽ endpoint a TÁŽ serverová matematika jako při
  /// zadání jídla. ⛔ Mobil tu nic nepočítá — jen se ptá a čte odpověď.
  static Future<DelayedAbsorptionInfo?> _serverLookup({
    required int mealId,
    required double portion,
  }) async {
    // GetIt se řeší až tady (ne v konstruktoru), ať se služba dá používat
    // i v testech a v background isolátu, kde kontejner nemusí být sestavený.
    final dio = GetIt.instance<ApiClient>().dio;
    return DelayedAbsorptionApiClient(dio: dio).get(
      mealId,
      portions: portion,
      timeout: serverLookupTimeout,
    );
  }

  /// Naplánování BEZ dialogu — pro testy a pro volající, kteří už mají
  /// souhlas uživatele. Stejná cesta jako po „Ano" v [showReminderDialog].
  @visibleForTesting
  static Future<void> scheduleForTest({
    required double? dose,
    required int delayMin,
    required DateTime? mealTime,
    required DateTime now,
    int? suggestionId,
    String? source,
    String? mealEventLocalUuid,
    double? portion,
    String? mealName,
    PizzaTextKontext? kontext,
  }) =>
      _scheduleReminder(
        dose: dose,
        delayMin: delayMin,
        fireAt: computeFireAt(mealTime: mealTime, delayMin: delayMin, now: now),
        suggestionId: suggestionId,
        source: source,
        mealEventLocalUuid: mealEventLocalUuid,
        mealTime: mealTime,
        portion: portion,
        mealName: mealName,
        kontext: kontext,
      );

  /// Kdy má připomínka přijít.
  ///
  /// Kotva je ČAS JÍDLA ([mealTime]); bez něj [now] (chování jako dřív).
  /// Když termín už uplynul (jídlo zadané zpětně), vrací `now + [minLead]` —
  /// připomínka přijde co nejdřív, ne nikdy.
  ///
  /// Čistá funkce kvůli testům; jednotky: [delayMin] jsou MINUTY.
  @visibleForTesting
  static DateTime computeFireAt({
    required DateTime? mealTime,
    required int delayMin,
    required DateTime now,
  }) {
    final anchor = mealTime ?? now;
    final fireAt = anchor.add(Duration(minutes: delayMin));
    final earliest = now.add(minLead);
    return fireAt.isBefore(earliest) ? earliest : fireAt;
  }

  /// Show confirmation dialog and schedule reminder if user agrees.
  ///
  /// [suggestedSecondDose] je `null`, když pro jídlo neexistují NAMĚŘENÉ
  /// jednotky (typicky ruční zadání bez dostatku dat). Připomínka pak vyzve
  /// jen ke kontrole — číslo se nehádá.
  ///
  /// [mealTime] = čas jídla (kotva připomínky); [mealEventLocalUuid] a
  /// [portion] = vazba na záznam jídla kvůli přeplánování / zrušení.
  ///
  /// [doseNote] (2026-09-02) = věta „NA ČEM to číslo stojí"
  /// (`SecondDoseExplainer.sentence`). ⛔ Číslo jednotek bez kontextu je
  /// u inzulinu horší než žádné číslo — a věta se ukazuje i tehdy, když
  /// [suggestedSecondDose] je `null`, protože pak vysvětluje PROČ.
  static Future<void> showReminderDialog(
    BuildContext context, {
    required double? suggestedSecondDose,
    required int delayMin,
    required int? suggestionId,
    String? source,
    DateTime? mealTime,
    String? mealEventLocalUuid,
    double? portion,
    String? doseNote,
    String? mealName,
    PizzaTextKontext? kontext,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    if (!(prefs.getBool(_prefEnabled) ?? true)) return;

    final now = DateTime.now();
    final fireAt = computeFireAt(
      mealTime: mealTime,
      delayMin: delayMin,
      now: now,
    );
    final overdue = mealTime != null &&
        mealTime.add(Duration(minutes: delayMin)).isBefore(now.add(minLead));

    if (!context.mounted) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Row(
          children: [
            Text('🍕', style: TextStyle(fontSize: 24)),
            SizedBox(width: 8),
            Expanded(child: Text('Pizza efekt', style: TextStyle(fontSize: 16))),
          ],
        ),
        content: Text(
          '${_sourceSentence(source)}\n'
          '${_timingSentence(
            delayMin: delayMin,
            mealTime: mealTime,
            fireAt: fireAt,
            overdue: overdue,
          )}\n'
          // ⭐ B8.3: „obvyklá", ne „doporučeno".
          '${suggestedSecondDose != null ? 'Obvyklá druhá dávka podle '
              // 🔢 N10 kolo 2: čárka podle jazyka (jen zobrazení).
              'naměřených dat: ~${mmolUi(ctx, suggestedSecondDose)} U.\n' : ''}'
          // ⭐ 2026-09-02: čím je to číslo podložené — kolik záznamů, jaká
          // porce, jestli se přepočítávalo. A když číslo NENÍ, tak proč.
          '${doseNote != null ? '$doseNote\n' : ''}'
          '\nNastavit připomínku?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Ne'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Ano'),
          ),
        ],
      ),
    );

    if (confirmed == true) {
      await _scheduleReminder(
        dose: suggestedSecondDose,
        delayMin: delayMin,
        fireAt: fireAt,
        suggestionId: suggestionId,
        source: source,
        mealEventLocalUuid: mealEventLocalUuid,
        mealTime: mealTime,
        portion: portion,
        mealName: mealName,
        kontext: kontext,
      );
    }
  }

  static String _hhmm(DateTime t) =>
      '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  /// Věta o čase — říká KONKRÉTNÍ hodinu, aby šlo na telefonu porovnat,
  /// kdy připomínka měla přijít a kdy přišla.
  static String _timingSentence({
    required int delayMin,
    required DateTime? mealTime,
    required DateTime fireAt,
    required bool overdue,
  }) {
    if (mealTime == null) {
      return 'Za ~$delayMin min (v ${_hhmm(fireAt)}) se budete muset '
          'zkontrolovat znovu.';
    }
    if (overdue) {
      return 'Jídlo je zadané na ${_hhmm(mealTime)} a $delayMin min od něj už '
          'uplynulo — připomínka přijde hned (v ${_hhmm(fireAt)}).';
    }
    return '$delayMin min po jídle (${_hhmm(mealTime)}), tedy v '
        '${_hhmm(fireAt)}, se budete muset zkontrolovat znovu.';
  }

  /// Odkud ten údaj je. Musí být vidět všude, kde se pizza efekt zobrazuje —
  /// „vy jste to zadal(a)" a „appka to naměřila" nejsou zaměnitelná tvrzení.
  static String _sourceSentence(String? source) {
    switch (source) {
      case 'declared':
        // 1613: vykání bez rodu (U3).
        return 'U tohoto jídla máte zadáno, že má druhý vzestup.';
      case 'both':
        return 'Toto jídlo má druhý vzestup — vaše zadání i měření se shodují.';
      case 'detected':
        return 'Aplikace u tohoto jídla naměřila druhý vzestup.';
      default:
        return 'Toto jídlo má pizza efekt.';
    }
  }

  /// Schedule the reminder (stores state + OS zonedSchedule).
  ///
  /// [fireAt] je už spočítaný okamžik ([computeFireAt]); [delayMin] je
  /// zpoždění OD JÍDLA, které se ukládá kvůli pozdějšímu přeplánování.
  /// [keepMealLink] = `true` zachová uloženou vazbu na jídlo (odklad,
  /// přeplánování) místo přepsání parametry.
  static Future<void> _scheduleReminder({
    required double? dose,
    required int delayMin,
    required DateTime fireAt,
    required int? suggestionId,
    String? source,
    String? mealEventLocalUuid,
    DateTime? mealTime,
    double? portion,
    String? mealName,
    bool portionChanged = false,
    bool portionRescaled = false,
    bool keepMealLink = false,
    PizzaTextKontext? kontext,
    bool? keepKontext,
  }) async {
    final prefs = await SharedPreferences.getInstance();

    // ⭐ B8.3: stav pro text. Nový plán bez stavu ⇒ smazat (cizí CGM ani
    // maximum se nesmí přenést); přeplánování téhož jídla ⇒ ponechat.
    if (kontext != null) {
      await _ulozKontext(prefs, kontext);
    } else if (!(keepKontext ?? keepMealLink)) {
      await _ulozKontext(prefs, null);
    }

    // Bez naměřených jednotek se klíč MAŽE — kdyby zůstal starý, připomínka by
    // uvedla číslo z jiného jídla.
    if (dose != null) {
      await prefs.setDouble(_prefPendingDose, dose);
    } else {
      await prefs.remove(_prefPendingDose);
    }
    if (source != null) {
      await prefs.setString(_prefPendingSource, source);
    } else {
      await prefs.remove(_prefPendingSource);
    }
    await prefs.setInt(_prefPendingDelay, delayMin);
    await prefs.setInt(_prefPendingFireAt, fireAt.millisecondsSinceEpoch);
    if (suggestionId != null) {
      await prefs.setInt(_prefPendingSuggestionId, suggestionId);
    }
    if (!keepMealLink) {
      // Vazba na jídlo: buď celá, nebo žádná (stará vazba na jiné jídlo by
      // po úpravě TOHO jídla přeplánovala připomínku k něčemu jinému).
      if (mealEventLocalUuid != null) {
        await prefs.setString(_prefPendingMealUuid, mealEventLocalUuid);
      } else {
        await prefs.remove(_prefPendingMealUuid);
      }
      if (mealTime != null) {
        await prefs.setInt(_prefPendingMealTime, mealTime.millisecondsSinceEpoch);
      } else {
        await prefs.remove(_prefPendingMealTime);
      }
      if (portion != null) {
        await prefs.setDouble(_prefPendingPortion, portion);
      } else {
        await prefs.remove(_prefPendingPortion);
      }
      if (mealName != null && mealName.trim().isNotEmpty) {
        await prefs.setString(_prefPendingMealName, mealName.trim());
      } else {
        await prefs.remove(_prefPendingMealName);
      }
    }
    if (portionChanged) {
      await prefs.setBool(_prefPendingPortionChanged, true);
    } else {
      await prefs.remove(_prefPendingPortionChanged);
    }
    // ⛔ Příznak se váže na ČÍSLO. Bez čísla nemá co vysvětlovat a musí zmizet,
    // ať se po dalším zahození neukáže věta o přepočtu k prázdnu.
    if (portionRescaled && dose != null) {
      await prefs.setBool(_prefPendingPortionRescaled, true);
    } else {
      await prefs.remove(_prefPendingPortionRescaled);
    }

    await _scheduleOsNotification(
      dose,
      fireAt,
      source,
      portionChanged: portionChanged,
      portionRescaled: portionRescaled,
    );
  }

  // ⭐ B8.3 (2. 10. 2026): dřívější `_notificationTitle` / `_notificationBody`
  // („🍕 Pizza efekt — čas na druhou dávku!", „Doporučeno: X U") nahradil
  // `textyZPrefs` → čistá `pizzaNotifikace` (runbook B8.3: „obvyklá" místo
  // „doporučeno", odečet, CGM s časem měření, poznámka při CGM < 4,5,
  // zpětně zapsané jídlo, osobní maximum, 40 % TDD).

  static String _dayHhmm(DateTime t) => '${t.day}. ${t.month}. ${_hhmm(t)}';

  /// ⭐ V1-E / M46 (D007): titulek opožděně doručeného plánu. ⛔ Neříká
  /// „čas na druhou dávku" — to by ze starého plánu dělalo pokyn pro teď.
  @visibleForTesting
  static String lateNotificationTitle() =>
      '🍕 Pizza efekt — plán druhé dávky (doručeno opožděně)'; // TODO l10n

  /// ⭐ V1-E / M46 (D007): text opožděně doručeného plánu.
  ///
  /// „Plán z <den hh:mm> po jídle <název> v <hh:mm>: druhá část X U —
  /// doručeno opožděně, NEJDE o aktuální doporučení, rozhodni podle glykémie."
  ///
  /// * [fireAt] = plánovaný okamžik druhé části (den + čas plánu),
  /// * [mealTime] / [mealName] = kotva plánu; chybí-li, část se vynechá
  ///   (nic se nedomýšlí),
  /// * ⛔ číslo [dose] ZŮSTÁVÁ (D007: žádné zahazování ani expirace) —
  ///   jen už se nevydává za „Doporučeno".
  @visibleForTesting
  static String lateNotificationBody({
    required double? dose,
    required DateTime fireAt,
    DateTime? mealTime,
    String? mealName,
    bool portionChanged = false,
    bool portionRescaled = false,
    // 🔢 N10 kolo 2: jazyk z kontextu plánu (`_prefPendingLang`) jen pro
    // desetinnou čárku; text je zatím česky (TODO l10n) ⇒ výchozí 'cs'.
    String jazyk = 'cs',
  }) {
    final name = (mealName != null && mealName.trim().isNotEmpty)
        ? ' ${mealName.trim()}'
        : '';
    final String meal;
    if (mealTime != null) {
      meal = ' po jídle$name v ${_hhmm(mealTime)}';
    } else if (name.isNotEmpty) {
      meal = ' po jídle$name';
    } else {
      meal = '';
    }
    final String part;
    if (dose != null) {
      part = 'druhá část ${mmolText(dose, jazyk)} U'
          '${portionRescaled ? ' (přepočteno serverem na novou porci)' : ''}';
    } else if (portionChanged) {
      part = 'druhá část bez čísla (porce se po naplánování změnila)';
    } else {
      part = 'druhá část bez naměřeného čísla';
    }
    // TODO l10n
    return 'Plán z ${_dayHhmm(fireAt)}$meal: $part — doručeno opožděně, '
        'NEJDE o aktuální doporučení, rozhodněte podle glykémie.';
  }

  /// ⭐ V4-A / O4 (PREDAT P8, D007): text pro OS BUDÍK. Budík doručí Android
  /// bez Dartu — po restartu telefonu ho plugin přenasadí a prošlý pustí hned
  /// s tímhle textem, takže se „opožděně" musí umět označit SÁM: nese čas
  /// plánu a větu, že pozdější doručení NENÍ aktuální doporučení. Číslo
  /// zůstává (D007, žádná expirace). Smyčka dál používá běžný / opožděný text.
  @visibleForTesting
  static String alarmNotificationBody({
    required String body,
    required DateTime fireAt,
  }) =>
      '$body\n⏰ Plán na ${_dayHhmm(fireAt)}. Přišlo-li to později (třeba po '
      'restartu telefonu), je to doručeno opožděně — NEJDE o aktuální '
      'doporučení, rozhodněte podle glykémie.'; // TODO l10n

  /// Doručuje se [fireAt] o víc než [lateDeliveryThreshold] později?
  @visibleForTesting
  static bool isLateDelivery({required DateTime fireAt, required DateTime now}) =>
      now.difference(fireAt) >= lateDeliveryThreshold;

  /// 2026-06-18: naplánuj přes jednotnou frontu (background loop ji vystřelí).
  /// Samsung/Android 16 zabíjí zonedSchedule i ve foregroundu → stejná
  /// spolehlivá cesta jako glukózové alarmy.
  static Future<void> _scheduleOsNotification(
    double? dose,
    DateTime fireDt,
    String? source, {
    bool portionChanged = false,
    bool portionRescaled = false,
  }) async {
    // V1-E / M46: kotva plánu pro případný opožděný text (smyčka ho použije
    // až při doručení o víc než [lateDeliveryThreshold] po termínu).
    final prefs = await SharedPreferences.getInstance();
    final mealTimeMs = prefs.getInt(_prefPendingMealTime);
    // ⭐ B8.3: text sestavený PŘI NAPLÁNOVÁNÍ (B24 záložní varianta).
    // ⛔ `enqueue` se stejným id 30 = náhrada; ostatní id beze změny.
    final texty = textyZPrefs(
      prefs,
      dose: dose,
      fireAt: fireDt,
      source: source,
      portionChanged: portionChanged,
      portionRescaled: portionRescaled,
    );
    final body = texty.body;
    await ScheduledNotificationQueue.enqueue(
      id: _notifId,
      fireAt: fireDt,
      title: texty.title,
      body: body,
      channelId: _channelId,
      channelName: 'Pizza efekt',
      gateway: gatewayOverride,
      // V4-A / O4 (P8): budík nese čas plánu + větu o opožděném doručení.
      alarmBody: alarmNotificationBody(body: body, fireAt: fireDt),
      // V4-A / M49 (Q15 A): vypnuté pizza notifikace ⇒ smyčka nedoručí.
      enabledPrefKey: _prefEnabled,
      // ⭐ O105 → B (V4-20): `kind` i v budíku / smyčce ⇒ klepnutí vede rovnou
      // na zápis dávky (`NotificationCenter.tapTargetFor`). Nic se samo neuloží.
      payload: jsonEncode(<String, dynamic>{
        'kind': NotificationCenter.kindPizzaEffect,
      }),
      lateAfter: lateDeliveryThreshold,
      lateTitle: lateNotificationTitle(),
      lateBody: lateNotificationBody(
        dose: dose,
        fireAt: fireDt,
        mealTime: mealTimeMs != null
            ? DateTime.fromMillisecondsSinceEpoch(mealTimeMs)
            : null,
        mealName: prefs.getString(_prefPendingMealName),
        portionChanged: portionChanged,
        portionRescaled: portionRescaled,
        jazyk: prefs.getString(_prefPendingLang) ?? 'cs',
      ),
    );
  }

  /// Fire the notification immediately (overdue fallback on startup).
  ///
  /// V1-E / M46: text (běžný × opožděný) volí volající; zobrazení jde přes
  /// [NotificationGateway] (v produkci tentýž plugin, v testech podvrh).
  static Future<void> _fireNotification({
    required String title,
    required String body,
  }) async {
    // N-READ (2026-08): rozbalitelný text + histId v payloadu + historie.
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': NotificationCenter.kindPizzaEffect},
    );
    final gw = gatewayOverride ?? PluginNotificationGateway(_notifications);
    await gw.show(
      _notifId,
      NotificationSpec(
        title: title,
        body: body,
        channelId: _channelId,
        channelName: 'Pizza efekt',
        importance: 'high',
        vibrate: true,
        payload: payload,
      ),
    );
    await NotificationCenter.record(
      id: histId,
      type: _channelId,
      title: title,
      body: body,
      payload: payload,
    );
    // N-ALARM (2026-08-07): dřív tu bylo `_clearPending()`, které přes
    // `ScheduledNotificationQueue.cancel(..., plugin: ...)` volalo
    // `plugin.cancel(30)` — tedy ZAVŘELO notifikaci, kterou jsme o dva řádky
    // výš právě ukázali. Uklízíme proto jen STAV, ne zobrazenou notifikaci.
    await _clearPendingState();
  }

  /// Snooze: reschedule +15 min.
  static Future<void> snooze() async {
    final prefs = await SharedPreferences.getInstance();
    // 2026-08-07: stav připomínky drží `fireAt`, NE dávka — připomínka bez
    // naměřených jednotek je legitimní a odložit se musí dát taky.
    if (prefs.getInt(_prefPendingFireAt) == null) return;
    await _scheduleReminder(
      dose: prefs.getDouble(_prefPendingDose),
      // Odklad NEMĚNÍ zpoždění od jídla — to se drží pro přeplánování.
      delayMin: prefs.getInt(_prefPendingDelay) ?? 15,
      fireAt: DateTime.now().add(const Duration(minutes: 15)),
      suggestionId: prefs.getInt(_prefPendingSuggestionId),
      source: prefs.getString(_prefPendingSource),
      portionChanged: prefs.getBool(_prefPendingPortionChanged) ?? false,
      portionRescaled: prefs.getBool(_prefPendingPortionRescaled) ?? false,
      keepMealLink: true,
    );
  }

  /// Záznam jídla, na které je připomínka navázaná, se změnil (čas / porce).
  ///
  ///  * jiné jídlo nebo už doručená připomínka → nic,
  ///  * změna ČASU → přeplánuje se od nového času jídla se STEJNÝM zpožděním
  ///    (`enqueue` se stejným id = náhrada, ne druhá připomínka),
  ///  * změna PORCE → číslo jednotek se ZAHODÍ (bylo spočítané pro jinou
  ///    porci) a připomínka řekne „ověřte dávku". ⛔ Nepřepočítává se —
  ///    přepočet dávky je matematika kalkulačky, ne tohoto souboru.
  ///    ⭐ 2026-09-22: PO zahození se ještě zeptáme SERVERU na číslo pro novou
  ///    porci ([_refreshSecondDoseFromServer]) a když ho vydá, nahradíme jím
  ///    prázdno. ⛔ Pořadí je závazné — zahodit NAPŘED, ptát se POTOM.
  ///
  /// [mealId] = ⭐ SERVEROVÉ id katalogového jídla (`meals.server_id`), protože
  /// se jím ptá `GET /api/v1/meals/{mealId}/…`. ⛔ NE lokální `meal_events.
  /// meal_id` — ten je lokální PK katalogu a jeho číslo může na serveru patřit
  /// JINÉMU jídlu (FOOD05, Q12). Převod dělá [serverMealIdProZaznam]. Bez něj
  /// (nebo ≤ 0) se chová přesně jako do 2026-09-22: číslo se jen zahodí.
  ///
  /// Best-effort: volající to obaluje `try/catch`, úprava jídla nesmí spadnout
  /// kvůli připomínce.
  static Future<void> onMealEventEdited({
    required String localUuid,
    required DateTime newEventTime,
    required double newPortion,
    int? mealId,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    if (prefs.getString(_prefPendingMealUuid) != localUuid) return;
    final fireAtMs = prefs.getInt(_prefPendingFireAt);
    if (fireAtMs == null) return;
    final now = DateTime.now();
    if (now.millisecondsSinceEpoch >= fireAtMs) return; // už doručeno / po termínu

    final delayMin = prefs.getInt(_prefPendingDelay);
    if (delayMin == null) return; // stará verze stavu bez zpoždění → nesahat

    final storedPortion = prefs.getDouble(_prefPendingPortion);
    final portionChanged = (prefs.getBool(_prefPendingPortionChanged) ?? false) ||
        (storedPortion != null && (storedPortion - newPortion).abs() > 1e-6);

    final storedMealTimeMs = prefs.getInt(_prefPendingMealTime);
    final timeChanged = storedMealTimeMs == null ||
        storedMealTimeMs != newEventTime.millisecondsSinceEpoch;

    if (!portionChanged && !timeChanged) return; // nic podstatného

    final fireAt = timeChanged
        ? computeFireAt(mealTime: newEventTime, delayMin: delayMin, now: now)
        : DateTime.fromMillisecondsSinceEpoch(fireAtMs);

    // ⭐ KROK 1 — ZÁCHRANNÁ SÍŤ NAPŘED. Připomínka visí okamžitě a při změněné
    // porci BEZ čísla, přesně jako do 2026-09-22. Od téhle chvíle už v žádném
    // stavu (prefs ani fronta) neleží staré číslo pro novou porci — i kdyby
    // appku hned potom někdo zabil, nebo síť nikdy neodpověděla.
    await _scheduleReminder(
      dose: portionChanged ? null : prefs.getDouble(_prefPendingDose),
      delayMin: delayMin,
      fireAt: fireAt,
      suggestionId: prefs.getInt(_prefPendingSuggestionId),
      source: prefs.getString(_prefPendingSource),
      mealEventLocalUuid: localUuid,
      mealTime: newEventTime,
      portion: newPortion,
      mealName: prefs.getString(_prefPendingMealName),
      portionChanged: portionChanged,
      // ⭐ B8.3: totéž jídlo ⇒ stav pro text (CGM při naplánování, čas
      // zápisu) zůstává.
      keepKontext: true,
    );
    debugPrint(
      '[Pizza] jídlo upraveno → přeplánováno na $fireAt '
      '(čas=${timeChanged ? "změněn" : "stejný"}, '
      'porce=${portionChanged ? "změněna → bez čísla" : "stejná"})',
    );

    // ⭐ KROK 2 — teprve TEĎ síť. Rozhodnutí majitele 16. 9. 2026: po změně
    // porce se serveru ZNOVU ZEPTAT místo toho, aby číslo jen zmizelo.
    // ⛔ Jen při změně porce — při pouhém posunu času je číslo dál platné
    // a není se na co ptát.
    if (portionChanged && mealId != null && mealId > 0) {
      await _refreshSecondDoseFromServer(
        mealId: mealId,
        localUuid: localUuid,
        portion: newPortion,
        delayMin: delayMin,
        fireAt: fireAt,
      );
    }
  }

  /// ⭐ FOOD05 / Q12 A (V2a-M2, 2026-09-25): SERVEROVÉ id katalogového jídla
  /// pro záznam jídla — nebo `null` = „nejasné, druhou dávku NENABÍZET".
  ///
  /// Proč: `meal_events.meal_id` býval dvojí. Lokálně zadané jídlo nese
  /// lokální PK katalogu, jídlo stažené ze serveru neslo SERVEROVÉ `meal_id`.
  /// Historie pak poslala lokální číslo do `/meals/{id}` ⇒ rýže (lokálně 1,
  /// na serveru 7) se ptala na serverové jídlo 1 = PIZZU ⇒ druhá dávka 4 U
  /// z cizího jídla. Sync nově ukládá lokální PK (a záporné číslo = serverové
  /// id, jehož jídlo ještě v katalogu není), ale staré záznamy zůstávají
  /// nejasné, dokud je sync znovu nestáhne.
  ///
  /// Pravidla (⛔ nic se nehádá):
  ///  * `eventMealId < 0` ⇒ serverové id `-eventMealId` (značka ze syncu),
  ///  * `eventMealId == 0` ⇒ `null`,
  ///  * jinak dva výklady čísla: jako lokální PK ([jakoLokalniId] = řádek
  ///    `meals.id == eventMealId`) a jako serverové id ([jakoServeroveId] =
  ///    řádek `meals.server_id == eventMealId`). Platí jen výklad, jehož jídlo
  ///    se JMENUJE jako záznam (`meal_name_snapshot`, bez ohledu na velikost
  ///    písmen a okrajové mezery). Sedí-li oba na RŮZNÁ jídla, nebo žádný ⇒
  ///    `null` (Q12 A: nenabízet, dokud to uživatel nepřiřadí).
  static int? serverMealIdProZaznam({
    required int eventMealId,
    required String mealNameSnapshot,
    ({int localId, int? serverId, String name})? jakoLokalniId,
    ({int localId, int? serverId, String name})? jakoServeroveId,
  }) {
    if (eventMealId < 0) return -eventMealId;
    if (eventMealId == 0) return null;
    String norm(String s) => s.trim().toLowerCase();
    final jmeno = norm(mealNameSnapshot);
    if (jmeno.isEmpty) return null;

    final lokalni = jakoLokalniId;
    final lokalniSid = lokalni?.serverId;
    final lokalniSedi = lokalni != null &&
        lokalniSid != null &&
        lokalniSid > 0 &&
        norm(lokalni.name) == jmeno;

    final serverove = jakoServeroveId;
    final serveroveSedi = serverove != null &&
        serverove.serverId == eventMealId &&
        norm(serverove.name) == jmeno;

    if (lokalniSedi && serveroveSedi) {
      // Týž řádek (lokální PK == serverové id) je jednoznačný; dvě různá
      // jídla stejného jména ne.
      return lokalni.localId == serverove.localId ? lokalniSid : null;
    }
    if (lokalniSedi) return lokalniSid;
    if (serveroveSedi) return eventMealId;
    return null;
  }

  /// Zeptá se SERVERU na druhou (pizza) dávku pro NOVOU porci a jen když ji
  /// server vydá pro TUTO porci, doplní ji do už naplánované připomínky.
  ///
  /// ⛔ NIC tu nepočítá. Volá `GET /meals/{mealId}/delayed-absorption?portions=`
  /// — tutéž serverovou funkci, ze které číslo pochází při zadání jídla.
  ///
  /// ⚠️ FAIL-OPEN, a to dvakrát:
  ///   * připomínka je naplánovaná UŽ PŘED voláním (viz [onMealEventEdited]),
  ///     takže offline / timeout / 500 / pomalá odpověď ⛔ nemůžou nic zdržet
  ///     ani shodit — nanejvýš se nic nedoplní,
  ///   * jakákoli výjimka se spolkne (`catch (_)`) a stav zůstane ten bezpečný
  ///     (bez čísla, s textem „ověřte dávku").
  ///
  /// ⛔ PROČ SE ČÍSLO PŘIJME JEN U `scaled_to_portion`: každá jiná hodnota
  /// `second_dose_basis` znamená, že to číslo NENÍ pro tuhle porci —
  /// `unscaled_*` je starý nepřepočtený průměr (přesně ta chyba, kvůli které
  /// zahazování vzniklo) a `hidden_*` je číslo, které server VĚDOMĚ nevydal
  /// (porce mimo naměřený rozsah, nad absolutní pojistkou, prakticky nula).
  static Future<void> _refreshSecondDoseFromServer({
    required int mealId,
    required String localUuid,
    required double portion,
    required int delayMin,
    required DateTime fireAt,
  }) async {
    DelayedAbsorptionInfo? view;
    try {
      final lookup = secondDoseLookupOverride ?? _serverLookup;
      view = await lookup(mealId: mealId, portion: portion)
          .timeout(serverLookupTimeout);
    } catch (e) {
      // Sem spadne offline, timeout, 401, 500 i rozsypaná odpověď.
      debugPrint(
        '[Pizza] server neodpověděl na druhou dávku → zůstává bez čísla: $e',
      );
      return;
    }
    if (view == null) return;

    // ⭐ B8.4: přepočteno na porci je i `scaled_above_usual_max` (číslo se
    // ukáže s upozorněním „vyšší než tvoje dosavadní").
    if (!SecondDoseBasis.isScaled(view.secondDoseBasis)) {
      debugPrint(
        '[Pizza] server nevydal číslo pro tuhle porci '
        '(basis=${view.secondDoseBasis}) → zůstává bez čísla',
      );
      return;
    }
    final dose = view.avgSecondDose;
    if (dose == null || !dose.isFinite || dose <= 0) return;

    // Mezitím mohl uživatel porci změnit ZNOVU, jídlo smazat, nebo mohla
    // připomínka vyjít. Stav se proto načte ZNOVU a doplní se jen tehdy,
    // když pořád sedí na to, na co jsme se ptali.
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    if (prefs.getString(_prefPendingMealUuid) != localUuid) return;
    final storedPortion = prefs.getDouble(_prefPendingPortion);
    if (storedPortion == null || (storedPortion - portion).abs() > 1e-6) return;
    final wantedFireAt = fireAt.millisecondsSinceEpoch;
    if (prefs.getInt(_prefPendingFireAt) != wantedFireAt) return;
    if (DateTime.now().millisecondsSinceEpoch >= wantedFireAt) return;

    // ⭐ B8.4: osobní maximum, 40 % TDD a počet jídel patří NOVÉMU číslu.
    await prefs.setInt(_prefPendingSampleCount, view.secondDoseSampleCount);
    await _setOrRemoveDouble(prefs, _prefPendingUsualMax, view.secondDoseUsualMax);
    await prefs.setBool(_prefPendingAboveUsualMax, view.secondDoseAboveUsualMax);
    await _setOrRemoveDouble(prefs, _prefPendingTddAvg, view.secondDoseTddAvg);
    await prefs.setBool(_prefPendingAboveTdd40, view.secondDoseAboveTdd40);

    // `portionChanged: false` = číslo UŽ pro tuhle porci platí, takže text
    // „původní číslo už neplatí" zmizí a připomínka řekne obvyklou dávku.
    await _scheduleReminder(
      dose: dose,
      delayMin: delayMin,
      fireAt: fireAt,
      suggestionId: prefs.getInt(_prefPendingSuggestionId),
      source: prefs.getString(_prefPendingSource),
      portionRescaled: true,
      keepMealLink: true,
    );
    debugPrint('[Pizza] server vydal druhou dávku pro novou porci → $dose U');
  }

  /// Záznam jídla, na které je připomínka navázaná, byl smazán → připomínka
  /// nemá důvod a ruší se (stav, budík, fronta i případná zobrazená tile).
  static Future<void> onMealEventDeleted(String localUuid) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    if (prefs.getString(_prefPendingMealUuid) != localUuid) return;
    await cancelReminder();
    debugPrint('[Pizza] jídlo smazáno → připomínka zrušena');
  }

  /// Check on app startup: fire if overdue, else re-ensure OS schedule.
  ///
  /// V1-E / M46 (D007): [now] jen kvůli testům. Opožděné doručení (o víc než
  /// [lateDeliveryThreshold]) dostane text „plán z … — doručeno opožděně,
  /// NEJDE o aktuální doporučení"; číslo plánu zůstává, ⛔ žádná expirace.
  static Future<void> checkPendingOnStartup({DateTime? now}) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    final fireAt = prefs.getInt(_prefPendingFireAt);
    final dose = prefs.getDouble(_prefPendingDose);   // smí být null
    final source = prefs.getString(_prefPendingSource);
    final portionChanged = prefs.getBool(_prefPendingPortionChanged) ?? false;
    final portionRescaled = prefs.getBool(_prefPendingPortionRescaled) ?? false;
    if (fireAt == null) return;

    // ⭐ V4-A / M49 (Q15 A): preferenci kontrolovat i PŘI DORUČENÍ. Vypnuté
    // pizza notifikace ⇒ nic nedoručit ani nepřenasadit, jen uklidit.
    if (!(prefs.getBool(_prefEnabled) ?? true)) {
      await cancelReminder();
      return;
    }

    final nowDt = now ?? DateTime.now();
    final nowMs = nowDt.millisecondsSinceEpoch;
    if (nowMs >= fireAt) {
      // N-ALARM (2026-08-07): dřív se tady připomínka vystřelila ZNOVU při
      // každém startu appky, protože `pizza_pending_*` nikdo neuklidil poté,
      // co ji doručila fronta/budík. Teď se nejdřív zeptáme, jestli už
      // doručená byla — a když ano, jen uklidíme.
      if (ScheduledNotificationQueue.wasFired(prefs, _notifId, fireAt)) {
        await _clearPendingState();
        return;
      }
      // Overdue — fire immediately + clear.
      final fireAtDt = DateTime.fromMillisecondsSinceEpoch(fireAt);
      final mealTimeMs = prefs.getInt(_prefPendingMealTime);
      if (isLateDelivery(fireAt: fireAtDt, now: nowDt)) {
        await _fireNotification(
          title: lateNotificationTitle(),
          body: lateNotificationBody(
            dose: dose,
            fireAt: fireAtDt,
            mealTime: mealTimeMs != null
                ? DateTime.fromMillisecondsSinceEpoch(mealTimeMs)
                : null,
            mealName: prefs.getString(_prefPendingMealName),
            portionChanged: portionChanged,
            portionRescaled: portionRescaled,
            jazyk: prefs.getString(_prefPendingLang) ?? 'cs',
          ),
        );
      } else {
        final texty = textyZPrefs(
          prefs,
          dose: dose,
          fireAt: fireAtDt,
          source: source,
          portionChanged: portionChanged,
          portionRescaled: portionRescaled,
        );
        await _fireNotification(title: texty.title, body: texty.body);
      }
    } else {
      // Still pending — re-ensure OS schedule (idempotent).
      await _scheduleOsNotification(
        dose,
        DateTime.fromMillisecondsSinceEpoch(fireAt),
        source,
        portionChanged: portionChanged,
        portionRescaled: portionRescaled,
      );
    }
  }

  static Future<void> _removePendingKeys(SharedPreferences prefs) async {
    await prefs.remove(_prefPendingDose);
    await prefs.remove(_prefPendingDelay);
    await prefs.remove(_prefPendingFireAt);
    await prefs.remove(_prefPendingSuggestionId);
    await prefs.remove(_prefPendingSource);
    await prefs.remove(_prefPendingMealUuid);
    await prefs.remove(_prefPendingMealTime);
    await prefs.remove(_prefPendingPortion);
    await prefs.remove(_prefPendingPortionChanged);
    await prefs.remove(_prefPendingPortionRescaled);
    await prefs.remove(_prefPendingMealName);
    // ⭐ B8.3: stav pro text notifikace.
    for (final key in _kontextKeys) {
      await prefs.remove(key);
    }
  }

  /// Úklid stavu PO doručení — fronta + budík, ale zobrazenou notifikaci
  /// nechá být (uživatel si ji má přečíst).
  static Future<void> _clearPendingState() async {
    final prefs = await SharedPreferences.getInstance();
    await ScheduledNotificationQueue.forget(_notifId, prefs: prefs);
    await _removePendingKeys(prefs);
  }

  /// Zrušení připomínky na přání — smaže stav, budík I zobrazenou notifikaci.
  static Future<void> cancelReminder() async {
    await ScheduledNotificationQueue.cancel(
      _notifId,
      plugin: _notifications,
      gateway: gatewayOverride,
    );
    final prefs = await SharedPreferences.getInstance();
    await _removePendingKeys(prefs);
  }

  /// ⭐ V4-A / M49 — rozhodnutí Q15 A: uživatel v Nastavení VYPNUL pizza
  /// notifikace ⇒ zrušit i už naplánovanou připomínku (stav, fronta, OS budík
  /// i případnou tile). Dřív se jen uložila preference a potvrzená připomínka
  /// ve 21:30 přišla stejně.
  ///
  /// Vrací čas zrušené (ještě nedoručené) připomínky, aby to appka mohla
  /// říct („Zrušena i dnešní připomínka ve 21:30"); `null` = žádná nečekala.
  static Future<DateTime?> onNotificationsDisabled() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    final fireAtMs = prefs.getInt(_prefPendingFireAt);
    final uzDoruceno = fireAtMs != null &&
        ScheduledNotificationQueue.wasFired(prefs, _notifId, fireAtMs);
    await cancelReminder();
    if (fireAtMs == null || uzDoruceno) return null;
    return DateTime.fromMillisecondsSinceEpoch(fireAtMs);
  }

  /// ⭐ M49 (Q15 A): hláška po vypnutí — „Zrušena i dnešní připomínka ve
  /// 21:30" (zítra ⇒ „zítřejší", jinak s datem).
  static String textZrusenePripominky(DateTime fireAt, DateTime now) {
    final den = DateTime(fireAt.year, fireAt.month, fireAt.day)
        .difference(DateTime(now.year, now.month, now.day))
        .inDays;
    // „ve 21:30 / ve 3:00 / ve 12:00", ale „v 8:30 / v 19:00".
    const ve = <int>{2, 3, 4, 12, 13, 14, 20, 21, 22, 23};
    final predlozka = ve.contains(fireAt.hour) ? 've' : 'v';
    final kdy = den <= 0
        ? 'dnešní připomínka $predlozka ${_hhmm(fireAt)}'
        : den == 1
            ? 'zítřejší připomínka $predlozka ${_hhmm(fireAt)}'
            : 'připomínka ${_dayHhmm(fireAt)}';
    return 'Zrušena i $kdy.'; // TODO l10n
  }

  /// Get pending suggestion ID (for override tracking).
  static Future<int?> getPendingSuggestionId() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getInt(_prefPendingSuggestionId);
  }
}
