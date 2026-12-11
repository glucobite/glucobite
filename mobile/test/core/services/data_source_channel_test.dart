// M-03 (2026-09-10): výpadky zdrojů dat mají VLASTNÍ (sdílený) kanál.
//
// Hlášky „⚠️ {zdroj}: data nepřicházejí" a „📡 {zdroj}: data chybí"
// z `background_cgm_service.dart` chodily na `cgm_foreground` (kanál glykémie)
// a na `proactive_gentle` (tipy). Od M-03 jdou na `data_source_contradiction`
// („Zdroje dat") — kanál z 1.3.0, který už drží rozpor „data chodí, ač
// vypnuté". ⭐ Jeden kanál pro všechny provozní hlášky o zdrojích dat.
//
// 🔴 Nejdůležitější test tady je ten POSLEDNÍ: výčet existujících kanálů
//    (ID + důležitost) v `BackgroundCgmService.initialize()` musí být PŘESNĚ
//    takový, jaký byl před M-03. Appka v noci budí člověka při hypoglykémii —
//    změna ID nebo důležitosti alarmového kanálu by byla tichá katastrofa.
//
//     cd mobile && flutter test test/core/services/data_source_channel_test.dart
import 'dart:io';

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/data_source_contradiction_notifier.dart';
import 'package:mobile/core/services/notification_center.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('kanál „Zdroje dat" (data_source_contradiction)', () {
    test('ID je historické a NEZMĚNILO se (jinak by vznikl druhý kanál)', () {
      expect(
        DataSourceContradictionNotifier.channelId,
        'data_source_contradiction',
      );
      expect(
        DataSourceContradictionNotifier.channel.id,
        DataSourceContradictionNotifier.channelId,
      );
    });

    test('⛔ Importance.low, bez zvuku, bez vibrace', () {
      const ch = DataSourceContradictionNotifier.channel;
      expect(ch.importance, Importance.low);
      expect(ch.playSound, isFalse);
      expect(ch.enableVibration, isFalse);
    });

    test('název je společný pro výpadek i rozpor („Zdroje dat")', () {
      expect(DataSourceContradictionNotifier.channelName, 'Zdroje dat');
      expect(
        DataSourceContradictionNotifier.channel.name,
        DataSourceContradictionNotifier.channelName,
      );
    });

    test('⛔ není to alarmový kanál a ⛔ nepřebíjí Nerušit', () {
      const id = DataSourceContradictionNotifier.channelId;
      expect(AlarmDndService.dndBypassChannels.contains(id), isFalse);
      expect(AlarmDndService.isLowAlarmChannel(id), isFalse);
      expect(
        AlarmDndService.dndBypassChannels,
        <String>{AlarmDndService.bypassLowChannelId},
        reason: 'M-03 nesmělo rozšířit množinu kanálů s DND bypassem',
      );
    });

    test('historie notifikací zná štítek kanálu', () {
      expect(
        NotificationCenter.labelForType(
          DataSourceContradictionNotifier.channelId,
        ),
        'Zdroje dat',
      );
      // Štítky, kterými hlášky chodily dosud, zůstávají (fallback cesta).
      expect(NotificationCenter.labelForType('cgm_foreground'), 'Upozornění');
      expect(NotificationCenter.labelForType('proactive_gentle'), 'Tip');
    });

    test('ensureChannel bez nativní strany NEHÁZÍ a vrátí false (= fallback)',
        () async {
      // Na hostiteli testů (Windows/Linux) plugin Android implementaci
      // neresolvuje → `false`. To je přesně stav, ve kterém má
      // `_showDataSourceInfoNotification` poslat hlášku na kanál jako dosud.
      final ok = await DataSourceContradictionNotifier.ensureChannel(
        FlutterLocalNotificationsPlugin(),
      );
      expect(ok, isFalse);
    });
  });

  group('🔴 výčet existujících kanálů v BackgroundCgmService — beze změny', () {
    test('ID konstanty jsou přesně ty, co byly před M-03', () {
      // 🪤🪤 ⛔ TADY DŘÍV STÁLO `if (src == null) return;` — a to je přesně
      // ten druh testu, který **zezelená, i kdyby hlídaný kód zmizel**.
      // `_readBgService()` vrací null nejen „v sandboxu bez zdrojáků", ale
      // i když se `background_cgm_service.dart` přejmenuje nebo přesune —
      // tedy PRÁVĚ ve chvíli, kdy má test křičet. A hlídá alarmové kanály,
      // které v noci budí člověka při hypoglykémii.
      // ⭐ Nedostupný zdroják ⛔ NENÍ důkaz, že je všechno v pořádku.
      final src = _readBgService();
      if (src == null) {
        fail(
          'background_cgm_service.dart se nepodařilo přečíst ⇒ tenhle test '
          '⛔ NETVRDÍ NIC. Buď se soubor přesunul (⭐ oprav `_readBgService`), '
          'nebo běžíš mimo repo. ⛔ Ticho tady nesmí vypadat jako zelená.',
        );
      }

      const expectedConsts = <String>[
        "static const _foregroundChannelId = 'cgm_foreground';",
        "static const _alarmHighChannelId = 'cgm_alarm_high';",
        "static const _alarmLowChannelId = 'cgm_alarm_low';",
        "static const _signalLostChannelId = 'cgm_signal_lost';",
        "static const _rescuePromptChannelId = 'rescue_prompt';",
        "static const _nightHypoPatternChannelId = 'night_hypo_pattern_alert';",
        "static const _hypoPredictionChannelId = 'hypo_prediction_alert';",
        "static const _proactiveGentleChannelId = 'proactive_gentle';",
        "static const _proactiveHypoWindowChannelId = 'proactive_hypo_window';",
      ];
      for (final line in expectedConsts) {
        expect(src.contains(line), isTrue, reason: 'chybí/změněno: $line');
      }
      expect(AlarmDndService.legacyLowChannelId, 'cgm_alarm_low');
      expect(AlarmDndService.bypassLowChannelId, 'cgm_alarm_low_dnd');
      expect(BackgroundCgmService.hypoRiskChannelId, 'hypo_prediction_alert');
    });

    test('initialize() zakládá PŘESNĚ tyhle kanály s PŘESNĚ touhle důležitostí',
        () {
      final src = _readBgService();
      // ⛔ Viz výše: nedostupný zdroják = test netvrdí nic ⇒ ⛔ ne `return`.
      if (src == null) {
        fail('background_cgm_service.dart nelze přečíst ⇒ test netvrdí nic.');
      }

      // Každý `AndroidNotificationChannel(` v souboru → (1. argument,
      // importance). Non-greedy: vezme první `importance:` po konstruktoru,
      // a každý blok ho má.
      final re = RegExp(
        r'AndroidNotificationChannel\(\s*([^,\s]+),[\s\S]*?importance:\s*(Importance\.\w+)',
      );
      final found = <String, String>{
        for (final m in re.allMatches(src)) m.group(1)!: m.group(2)!,
      };

      // ⭐ Stav před M-03, opsaný z `initialize()` — ⛔ NEROZŠIŘOVAT bez
      //    vědomého rozhodnutí (kanál „Zdroje dat" se ZÁMĚRNĚ zakládá až
      //    před odesláním, přes `ensureChannel`, ne tady).
      const expected = <String, String>{
        '_foregroundChannelId': 'Importance.low',
        '_alarmHighChannelId': 'Importance.high',
        '_alarmLowChannelId': 'Importance.max',
        '_signalLostChannelId': 'Importance.defaultImportance',
        '_rescuePromptChannelId': 'Importance.high',
        '_nightHypoPatternChannelId': 'Importance.high',
        "'pizza_effect_reminder'": 'Importance.high',
        '_hypoPredictionChannelId': 'Importance.high',
        '_proactiveGentleChannelId': 'Importance.low',
        '_proactiveHypoWindowChannelId': 'Importance.high',
        "'appointment_reminder'": 'Importance.defaultImportance',
        'SupplyMonitorService.channelId': 'Importance.high',
      };
      expect(found, expected);
    });

    test('obě hlášky o zdrojích jdou přes fail-open helper, každá se SVÝM '
        'původním kanálem jako záchranou', () {
      final src = _readBgService();
      // ⛔ Viz výše: nedostupný zdroják = test netvrdí nic ⇒ ⛔ ne `return`.
      if (src == null) {
        fail('background_cgm_service.dart nelze přečíst ⇒ test netvrdí nic.');
      }

      // 1 definice + 3 volání. ⭐ Třetí volání přibylo VĚDOMĚ 25. 9. 2026
      // (NEW04 / K3-1): tichá hláška „Dexcom neměří 15 min — hlídám podle
      // Libre" jde na tentýž tichý kanál „Zdroje dat" (ne hypo kanál).
      // ⭐ Čtvrté volání přibylo VĚDOMĚ 27. 10. 2026 (vlna Syai, fáze 2):
      // varování „hodnoty nejsou úplně z aplikace Syai" (id 47, jen
      // VAROVÁNÍ, rozhodnutí majitele 25. 10.) jde na tentýž EXISTUJÍCÍ
      // tichý kanál „Zdroje dat" — ⛔ nový kanál.
      expect(
        '_showDataSourceInfoNotification('.allMatches(src).length,
        5,
      );
      expect(
        src.contains('id: syaiVarovaniNoticeId,'),
        isTrue,
        reason: 'vlna Syai: varování odesílatele na kanálu „Zdroje dat"',
      );
      expect(
        src.contains('id: preferredFallbackNoticeId,'),
        isTrue,
        reason: 'NEW04 (K3-1): hláška o přepnutí alarmů na druhý senzor',
      );
      expect(
        src.contains('fallbackChannelId: _foregroundChannelId,'),
        isTrue,
        reason: '„data nepřicházejí" chodila na cgm_foreground → fallback tam',
      );
      expect(
        src.contains('fallbackChannelId: _proactiveGentleChannelId,'),
        isTrue,
        reason: '„data chybí" chodila na proactive_gentle → fallback tam',
      );
      // Texty, ID ani cooldowny se neměnily.
      expect(src.contains("'⚠️ \$label: data nepřicházejí'"), isTrue);
      expect(src.contains("'📡 \$label: data chybí'"), isTrue);
      expect(src.contains('id: 300 + (key.hashCode % 50).abs(),'), isTrue);
      expect(src.contains('id: 340 + (source.hashCode % 30).abs(),'), isTrue);
    });
  });
}

String? _readBgService() {
  final pubspec = _findUp('pubspec.yaml');
  if (pubspec == null) return null;
  final sep = Platform.pathSeparator;
  final f = File(
    '${pubspec.parent.path}${sep}lib${sep}core${sep}services'
    '${sep}background_cgm_service.dart',
  );
  return f.existsSync() ? f.readAsStringSync() : null;
}

/// `flutter test` spouští z kořene balíčku, ale nespoléhej na to.
File? _findUp(String name) {
  var dir = Directory.current;
  for (var i = 0; i < 5; i++) {
    final f = File('${dir.path}${Platform.pathSeparator}$name');
    if (f.existsSync()) return f;
    final parent = dir.parent;
    if (parent.path == dir.path) break;
    dir = parent;
  }
  return null;
}
