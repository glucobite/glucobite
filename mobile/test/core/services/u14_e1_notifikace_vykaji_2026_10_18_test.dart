// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E1 A (B9) — notifikace VYKAJÍ (rozhodnutí majitele 18. 10. 2026).
// Význam beze změny, ⛔ žádná nová rada.
//
// Dnes (před U14) by padlo: „Léčíš hypoglykémii? Klikni…", „Jsi v
// rizikovém okně…", „Sleduj vývoj…", „Dávku řídíš ty — zvaž…" atd.
// Po U14 projde.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/hypo_prediction_alert.dart';
import 'package:mobile/core/utils/pizza_notification_text.dart';

/// Soubory, ze kterých odcházejí notifikace (titulek / tělo / záznam
/// do historie notifikací).
const List<String> _soubory = <String>[
  'lib/core/services/background_cgm_service.dart',
  'lib/core/services/notification_service.dart',
  'lib/core/services/hypo_prediction_alert.dart',
  'lib/core/services/pizza_effect_reminder_service.dart',
  'lib/core/utils/pizza_notification_text.dart',
  'lib/data/remote/sync_service.dart',
  // U14 doplněk: zbytek tykání v UI (kalkulačka korekce, záložní text nemoci)
  'lib/presentation/pages/quick_add/bolus_calculator_cubit.dart',
  'lib/data/remote/oura_api_client.dart',
];

/// Tykavé obraty, které v notifikacích byly (U11 B9) — ⛔ už nikde.
const List<String> _tykani = <String>[
  'Léčíš hypoglykémii',
  'Klikni a zaznamenej',
  'Jsi v rizikovém',
  'jsi v rizikov',
  'kdy\\u017E jsi v',
  'mrkni na to',
  'Sleduj glykémii',
  'Sleduj vývoj',
  'se změř.',
  'Změř se a řiď',
  'Otevři appku',
  'Zkontroluj připojení',
  'zkontroluj připojení',
  'Zkop\\u00EDruj ho',
  'aplikace tvého senzoru, nech ',
  'rozhodni podle glykémie',
  'Rozhodni podle glykémie',
  'Dávku řídíš ty',
  'zvaž odložit',
  'tvoje dosavadní',
  'tvé průměrné',
  'zohledni to',
  'Rozhodni podľa',
  'riadiš ty',
  'tvoja doterajšia',
  'tvojej priemernej',
  'zohľadni to',
  'Pokud jsi \'\n',
  'zapiš léčbu',
  'Zkus to znovu',
  'rozhodni sám',
  'tvoje hodnota',
  'zkontroluj je v historii',
  'nevysazuj —',
  'Měř častěji',
];

String _bezKomentaru(String s) => s
    .replaceAll('\r\n', '\n')
    .split('\n')
    .where((l) => !l.trimLeft().startsWith('//'))
    .join('\n');

void main() {
  test('⛔ žádný tykavý obrat z B9 v kódu notifikací (mimo komentáře)', () {
    for (final f in _soubory) {
      final s = _bezKomentaru(File(f).readAsStringSync());
      for (final t in _tykani) {
        expect(s.contains(t), isFalse, reason: '„$t" v $f');
      }
    }
  });

  test('predikce hypo: „Sledujte vývoj … změřte" / „Změřte se a řiďte se"',
      () {
    final vysoko = HypoPredictionAlert.build(
      current: 10,
      ratePerMin: -0.33,
      iob: 2,
      hypoThreshold: 3.9,
      carbsAdviceMaxMmol: 6.5,
    )!;
    expect(vysoko.body,
        contains('Sledujte vývoj a v případě potřeby se změřte.'),);
    final prudce = HypoPredictionAlert.build(
      current: 6,
      ratePerMin: -0.15,
      hypoThreshold: 3.9,
      carbsAdviceMaxMmol: 6.5,
    )!;
    expect(prudce.body,
        contains('Změřte se a řiďte se svým plánem pro hypoglykémii.'),);
  });

  test('záložní senzor: „aplikace vašeho senzoru, nechte je zapnuté"', () {
    final n = BackgroundCgmService.preferredFallbackNotice(
      preferredLabel: 'Dexcom',
      activeLabel: 'Libre',
    );
    expect(n.body,
        contains('hlavní alarmy zajišťuje aplikace vašeho senzoru, nechte je '
            'zapnuté.'),);
  });

  test('pizza: cs i sk vykají, význam beze změny', () {
    final cs = pizzaNotifikace(
      ted: DateTime(2026, 10, 18, 18, 10),
      obvyklaDavka: 17,
      cgm: 4.2,
      casCgm: DateTime(2026, 10, 18, 18, 7),
      osobniMax: 12,
      nadOsobnimMax: true,
      tddAvg: 40,
      nadTdd40: true,
    );
    expect(cs.body, contains('Dávku řídíte vy — zvažte odložit o 15–30 min'));
    expect(cs.body, contains('Vyšší než vaše dosavadní druhá dávka'));
    expect(cs.body, contains('40 % vaší průměrné denní dávky'));
    final sk = pizzaNotifikace(
      ted: DateTime(2026, 10, 18, 18, 10),
      obvyklaDavka: null,
      jazyk: 'sk',
    );
    expect(sk.body, contains('Rozhodnite podľa glykémie.'));
  });
}
