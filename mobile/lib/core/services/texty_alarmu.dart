// ⭐ U14 / E2 A (B13, rozhodnutí majitele 18. 10. 2026): TEXTY alarmů glykémie
// a ČESKÉ NÁZVY notifikačních kanálů na jednom místě.
//
// ⛔ Tenhle soubor mění jen to, co uživatel ČTE. ⛔ ID kanálů, důležitost,
// zvuk, podmínky, prahy ani časování alarmů tu NEJSOU a nesmí sem přibýt —
// žijí beze změny v `background_cgm_service.dart` (`checkGlucoseAlarm`,
// `_fireThresholdAlarm`). Hlídá `u14_e2_texty_alarmu_2026_10_18_test.dart`.
//
// Android: název a popis kanálu se po `createNotificationChannel` se STEJNÝM
// ID přepíše; důležitost už ne (proto ji tu ani nedefinujeme).
//
// Čistý Dart (bez Flutteru, bez pluginů) ⇒ stejný v hlavním i background
// isolátu. TODO l10n: alarmy jsou zatím jen česky (jako dosud).

/// `7,8` — česká desetinná čárka, jedno desetinné místo (E2: „desetinná čárka").
String alarmMmol(double v) => v.toStringAsFixed(1).replaceAll('.', ',');

/// `+0,12` / `-0,08` — rychlost změny (mmol/L/min) s čárkou.
String _rychlost(double v) =>
    '${v > 0 ? '+' : ''}${v.toStringAsFixed(2).replaceAll('.', ',')}';

/// Titulek + tělo jedné notifikace.
typedef TextAlarmu = ({String title, String body});

class TextyAlarmu {
  TextyAlarmu._();

  /// Prahový alarm (⬇️ nízká id 2 / ⬆️ vysoká id 1).
  /// Dřív „(pod práh 3.9)" / „(překročen práh 10.0)" ⇒ teď „(práh 3,9)".
  static TextAlarmu prahovy({
    required bool isLow,
    required double value,
    required double threshold,
  }) =>
      (
        title: isLow ? '⬇️ Nízká glykémie' : '⬆️ Vysoká glykémie',
        body: 'Aktuální hodnota: ${alarmMmol(value)} mmol/L '
            '(práh ${alarmMmol(threshold)})',
      );

  /// Trend „stoupá" (id 6). Dřív „📈 Glykémie stoupá" + „7.8 mmol/L (nad 6.5)"
  /// ⇒ „📈 Glykémie nad 6,5 a stoupá" + „7,8 mmol/L".
  static TextAlarmu stoupa({
    required double value,
    required double threshold,
  }) =>
      (
        title: '📈 Glykémie nad ${alarmMmol(threshold)} a stoupá',
        body: '${alarmMmol(value)} mmol/L',
      );

  /// Trend „klesá" (id 7). Dřív „📉 Glykémie klesá" + „4.2 mmol/L (pod 4.5)"
  /// ⇒ „📉 Glykémie pod 4,5 a klesá" + „4,2 mmol/L".
  static TextAlarmu klesa({
    required double value,
    required double threshold,
  }) =>
      (
        title: '📉 Glykémie pod ${alarmMmol(threshold)} a klesá',
        body: '${alarmMmol(value)} mmol/L',
      );

  /// ⏫ Rychlý vzestup (id 4) — titulek beze změny, jen čárka.
  static TextAlarmu rychlyVzestup({
    required double value,
    required double trend,
  }) =>
      (
        title: '⏫ Rychlý vzestup glykémie',
        body: '${alarmMmol(value)} mmol/L (${_rychlost(trend)}/min)',
      );

  /// ⏬ Rychlý pokles (id 5) — titulek beze změny, jen čárka.
  static TextAlarmu rychlyPokles({
    required double value,
    required double trend,
  }) =>
      (
        title: '⏬ Rychlý pokles glykémie',
        body: '${alarmMmol(value)} mmol/L (${_rychlost(trend)}/min)',
      );

  /// Výzva k záznamu léčby (id 21). Text = U14 E1 (vykání), číslo s čárkou.
  static TextAlarmu zachrannaVyzva({required double value}) => (
        title: '🔴 Glykémie ${alarmMmol(value)} mmol/L',
        body: 'Léčíte hypoglykémii? Klikněte a zaznamenejte léčbu 🩹',
      );

  /// 🕐 Rizikové okno pro hypo (F5, id 33). ⭐ U15 / K-U14-2 (19. 10. 2026):
  /// dřív „(4.6 mmol/L)" s tečkou ⇒ teď čárka. Text jinak beze změny.
  static TextAlarmu rizikoveOkno({required double value}) => (
        title: '🕐 Rizikové okno pro hypo',
        body: 'Jste v rizikovém okně pro hypo a glykémie klesá '
            '(${alarmMmol(value)} mmol/L) — mrkněte na to. '
            '(Orientační signál, ne lékařská rada.)',
      );

  /// Tělo „Riziko hypoglykémie" (id 11). ⭐ U15 / B4 B (majitel 19. 10. 2026):
  /// když server pošle `cgm_age_min` a data jsou stará ≥ 5 min, přidá se
  /// „(data N min stará)". ⛔ Kdy a zda notifikace přijde, se tu neřeší.
  static String rizikoHypoTelo({required int score, double? cgmAgeMin}) {
    final stari = (cgmAgeMin != null && cgmAgeMin >= 5)
        ? ' (data ${cgmAgeMin.round()} min stará)'
        : '';
    return 'Skóre $score/100. Sledujte glykémii.$stari\n'
        'Toto není lékařský nástroj.';
  }

  /// Tělo kontroly po jídle z pozadí. ⭐ U15 / K-U14-2 (19. 10. 2026):
  /// dřív „CGM: 9.4 mmol/L" s tečkou ⇒ teď čárka. Text jinak beze změny.
  static String poJidleTelo({required String mealName, double? cgm}) =>
      'Jídlo: $mealName'
      '${cgm != null ? ' | CGM: ${alarmMmol(cgm)} mmol/L' : ''}';
}

/// `1,5 h` — stáří dat ve hodinách s čárkou (⭐ U15, dřív „1.5 h").
String hodinyCarkou(double minuty) =>
    '${(minuty / 60).toStringAsFixed(1).replaceAll('.', ',')} h';

/// ⭐ U14 / E2: české NÁZVY a POPISY kanálů. ⛔ Klíč = beze změny ID kanálu.
class NazvyKanalu {
  NazvyKanalu._();

  static const String monitorovaniNazev = 'Monitorování glykémie';
  static const String monitorovaniPopis =
      'Průběžné sledování glykémie na pozadí';

  static const String vysokaNazev = 'Vysoká glykémie — alarm';
  static const String vysokaPopis = 'Upozornění, když je glykémie nad prahem';

  static const String nizkaNazev = 'Nízká glykémie — alarm';
  static const String nizkaPopis = 'Upozornění, když je glykémie pod prahem';

  static const String ztrataSignaluNazev = 'Ztráta signálu';
  static const String ztrataSignaluPopis =
      'Upozornění, když ze senzoru nepřicházejí data';

  /// Mapování ID ⇒ název pro záložní založení kanálu přímo v `show()`
  /// (plugin kanál založí sám, když ještě neexistuje). Neznámé ID ⇒ ID samo
  /// (= chování před U14). ⛔ Mění se jen popisek, nikdy ID.
  static const Map<String, String> podleId = <String, String>{
    'cgm_foreground': monitorovaniNazev,
    'cgm_alarm_high': vysokaNazev,
    'cgm_alarm_low': nizkaNazev,
    'cgm_signal_lost': ztrataSignaluNazev,
  };

  static String nazev(String channelId) => podleId[channelId] ?? channelId;
}
