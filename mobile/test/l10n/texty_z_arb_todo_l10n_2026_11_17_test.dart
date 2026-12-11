// ════════════════════════════════════════════════════════════════════════
// ⭐ l10n (17. 11. 2026): texty s `TODO l10n` přesunuté do ARB (cs / en /
// sk). ⛔ Česká podoba se NEMĚNÍ — ARB cs musí být byte po bytu stejná jako
// dosavadní česká konstanta / výstup helperu; en a sk mají vlastní překlad.
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/services/supply_monitor_service.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/profile/profile_page.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

Map<String, dynamic> _arb(String jazyk) =>
    jsonDecode(File('lib/l10n/app_$jazyk.arb').readAsStringSync())
        as Map<String, dynamic>;

const _noveKlice = <String>[
  'mealBolusZeroDoseFallback', 'mealKorekceRadek', 'mealUsdaFiberText',
  'mealGlucometerBox', 'mealInfoRowGlucometer', 'mealHistoryInformative',
  'mealCapTitleCritical', 'mealCapTitleWarning', 'mealCapTitleAdjusted',
  'mealHistoryNotEvaluated', 'mealHistorySuccess', 'mealHistoryLine',
  'mealHistoryCannotAssess', 'mealHistoryNegative', 'mealIsfUsed',
  'mealIobCapWarning', 'mealIobCapWarningWithIob', 'mealIobCapPrefilled',
  'mealIobCapPrefilledWithLimit', 'mealIobCapHide', 'mealIobCapShow',
  'mealGuardrailHintCapButton', 'mealNoDataGlucometerLine',
  'mealConflictTitle', 'mealConflictValues', 'mealConflictChoose',
  'mealConflictUseGlucometer', 'mealConflictUseCgm', 'mealNoGlucoseMeasure',
  'mealSavedOffline', 'mealHistoryOccurrencesButton',
  'mealNoHistoryOccurrences', 'mealHistoryOfThisMeal', 'mealNoOccurrencesYet',
  'mealShowAllWithChart', 'mealShowWithChart',
  'profileCorrectionTargetTitle', 'profileCorrectionTargetSource',
  'profileCorrectionTargetDesc', 'korekceNoServerResult', 'korekceCalcFailed',
  'lluMissingCredentialsMessage', 'lluPatientChoiceCancelledMessage',
  'lluSelectionRequiredError', 'lluPatientNotFoundError',
  'lluPatientMissingError', 'invalidPositiveNumber',
  'rescueDeletedElsewhereTitle', 'rescueDeletedElsewhereBody',
  'sensorGenericLabel', 'sensorReminderWhatLastDay', 'sensorReminderWhatDays',
  'sensorReminderTitleMulti', 'sensorReminderTitleLastDay',
  'sensorReminderTitleDays', 'sensorReminderBody', 'needleReminderTitle',
  'needleReminderBody', 'cartridgeChangeNotSavedTitle',
  'needleChangeNotSavedTitle', 'cartridgeChangeNotSavedBody',
  'needleChangeNotSavedBody', 'doseSnoozeNotConvertedTitle',
  'doseSnoozeNotConvertedBody', 'doseFromNotificationNotSavedTitle',
  'doseFromNotificationNotSavedBody',
  'privacyLoading', 'privacyErrorNotProvided', 'privacyErrorUnavailable',
  'privacyRetry', 'privacyController', 'privacyVersionUpdated',
];

final _placeholder = RegExp(r'\{(\w+)\}');

void main() {
  final cs = _arb('cs');
  final en = _arb('en');
  final sk = _arb('sk');
  final lcs = lookupAppLocalizations(const Locale('cs'));

  test('nové klíče jsou ve všech třech ARB se stejnými zástupci', () {
    for (final k in _noveKlice) {
      for (final (jazyk, a) in [('cs', cs), ('en', en), ('sk', sk)]) {
        expect(a[k], isA<String>(), reason: '$jazyk: $k');
      }
      Set<String> z(Map<String, dynamic> a) => _placeholder
          .allMatches(a[k] as String)
          .map((m) => m.group(1)!)
          .toSet();
      expect(z(en), z(cs), reason: 'en $k');
      expect(z(sk), z(cs), reason: 'sk $k');
    }
  });

  test('en se liší od cs (opravdu přeloženo) u textových klíčů', () {
    const stejneSmi = {'sensorReminderTitleMulti', 'privacyRetry'};
    for (final k in _noveKlice) {
      if (stejneSmi.contains(k)) continue;
      expect(en[k], isNot(cs[k]), reason: k);
    }
  });

  group('cs = dosavadní česká podoba (byte po bytu)', () {
    test('konstanty', () {
      expect(lcs.mealBolusZeroDoseFallback, kBolusZeroDoseFallback);
      expect(lcs.mealUsdaFiberText, kUsdaVlakninaText);
      expect(lcs.profileCorrectionTargetTitle, kKorekcniCilNadpis);
      expect(lcs.profileCorrectionTargetSource, kKorekcniCilZdroj);
      expect(lcs.invalidPositiveNumber, kNeplatneCisloHlaska);
      expect(lcs.lluPatientChoiceCancelledMessage,
          WizardCubit.lluPatientChoiceCancelled,);
      expect(lcs.sensorGenericLabel, 'Senzor');
    });

    test('helpery bez l10n = česky jako dřív', () {
      expect(korekceRadekText(8.0, 5.8), 'Korekce (8.0 → korekční cíl 5.8)');
      expect(korekceRadekText(8.0, null), 'Korekce (8.0 → korekční cíl ?)');
      expect(
        MealInsightCard.textZaporneHistorie(-1.0, jazyk: 'cs'),
        '📊 Z historie by vyšlo -1,0 U — jen pro informaci (málo podání), '
        'dávka se řídí výpočtem z gramů.',
      );
      expect(
        korekcniCilPopis(5.0),
        'Na tuhle hodnotu appka počítá každou korekci — po jídle, '
        'nalačno i v noci. Když ji nenastavíte, použije se střed vašeho '
        'cílového rozmezí (teď 5,0 mmol/L).',
      );
    });

    test('notifikace: česká znění beze změny', () {
      expect(lcs.needleReminderBody('NovoPen', '12', '10'),
          'Pero „NovoPen": 12 vpichů (limit 10). Tupá jehla bolí víc a hůř '
          'dávkuje — zvažte výměnu.',);
      expect(lcs.sensorReminderTitleDays('2'), '🩹 Senzoru zbývají 2 dny');
      expect(lcs.sensorReminderTitleMulti('Syai Tag', 'zbývá poslední den'),
          '🩹 Syai Tag — zbývá poslední den',);
      expect(lcs.doseFromNotificationNotSavedBody(' (8:05)'),
          // 1.51.0 („Názvy sjednotit“): „notifikace“ → „upozornění“
          'Tlačítko „Uložit dávku" v upozornění (8:05) appka už nemá, proto '
          'se nic nezapsalo. Pokud jste si dávku píchli, zapište ji prosím '
          'v appce — klepněte sem.',);
    });
  });

  test('helpery s l10n en ⇒ anglicky', () {
    final len = lookupAppLocalizations(const Locale('en'));
    expect(korekceRadekText(8.0, 5.8, l10n: len),
        'Correction (8.0 → correction target 5.8)',);
    expect(SensorSessionService.labelFor(null, l10n: len), 'Sensor');
    expect(SensorSessionService.labelFor('syai_tag', l10n: len), 'Syai Tag');
  });

  group('l10nProNotifikace bez GetIt', () {
    test('klíč zrcadla = SupplyMonitorService.kLangKey', () {
      expect(kZrcadloJazykaKlic, SupplyMonitorService.kLangKey);
    });

    test('bez zrcadla ⇒ čeština', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      expect((await l10nProNotifikace()).localeName, 'cs');
      expect(l10nBezKontextu().localeName, 'cs');
    });

    test('zrcadlo jazyka v prefs ⇒ ten jazyk; nepodporovaný ⇒ cs', () async {
      SharedPreferences.setMockInitialValues(
        <String, Object>{kZrcadloJazykaKlic: 'sk'},
      );
      expect((await l10nProNotifikace()).localeName, 'sk');
      SharedPreferences.setMockInitialValues(
        <String, Object>{kZrcadloJazykaKlic: 'de'},
      );
      expect((await l10nProNotifikace()).localeName, 'cs');
    });
  });
}
