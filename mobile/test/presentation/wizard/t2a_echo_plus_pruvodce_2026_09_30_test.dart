/// ════════════════════════════════════════════════════════════════════════
/// T2-A (PŘEDAT balíku P č. 2 a 3, 30. 9. 2026) — NovoPen Echo Plus
/// v průvodci.
///
/// Dnes spadne:
///   • shrnutí průvodce v2 ukázalo u Echo Plus „ručně" (větev jen pro
///     `novopen6`),
///   • starý průvodce v1 měl Echo Plus „Podpora připravována" (`enabled:
///     false`, `onTap: () {}`).
///
///     cd mobile && flutter test test/presentation/wizard/t2a_echo_plus_pruvodce_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/pen_step.dart'
    show kPenTypeEchoPlus;
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart'
    show wizardV2SummaryPenLabel;

void main() {
  test('1) shrnutí v2: Echo Plus = „NovoPen Echo Plus", ne „ručně"', () async {
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    expect(
      wizardV2SummaryPenLabel(cs, kPenTypeEchoPlus),
      'NovoPen Echo Plus',
    );
    expect(wizardV2SummaryPenLabel(cs, 'novopen6'), 'NovoPen 6');
    expect(
      wizardV2SummaryPenLabel(cs, 'none'),
      cs.wizardV2SummaryManual,
    );
  });

  test('2) průvodce v1: Echo Plus volitelný, ⛔ „Podpora připravována"', () {
    // Zdrojová kontrola (průvodce v1 se v testech nepumpuje celý).
    final zdroj =
        File('lib/presentation/pages/wizard/wizard_page.dart').readAsStringSync();
    expect(zdroj.contains('wizardPenEchoPlusComingSoon'), isFalse);
    expect(zdroj.contains('cubit.setPenType(kPenTypeEchoPlus)'), isTrue);
    expect(zdroj.contains('penReadEchoPlusWarning'), isTrue);
  });
}
