// ════════════════════════════════════════════════════════════════════════
// 🧬 F9 „Darování dat" (23. 10. 2026) — ⛔ darování nesahá na alarmy
// ani na výpočet dávky (spec H-1, H-3).
//
// Dnes spadne (složka `darovani/` neexistuje ⇒ žádný soubor ke kontrole)
// → po implementaci projde. Kontroluje se ZDROJÁK: žádný soubor F9 nesmí
// importovat službu na pozadí (alarmy), notifikace ani nic s dávkou.
// ⭐ Darování ⛔ nikdy za zámkem alarmu a alarm ⛔ nikdy za zámkem darování.
//
//     cd mobile && flutter test test/presentation/darovani/darovani_nesaha_na_alarmy_2026_10_23_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

const List<String> _zakazane = <String>[
  'background_',
  'notification',
  'notifikac',
  'bolus',
  'iob',
  'alarm',
  'app_database',
  'drift',
];

List<File> _souboryF9() {
  final out = <File>[];
  final dir = Directory('lib/presentation/pages/darovani');
  if (dir.existsSync()) {
    out.addAll(
      dir
          .listSync(recursive: true)
          .whereType<File>()
          .where((f) => f.path.endsWith('.dart')),
    );
  }
  for (final p in [
    'lib/data/remote/donation_api_client.dart',
    'lib/data/models/donation_models.dart',
  ]) {
    final f = File(p);
    if (f.existsSync()) out.add(f);
  }
  return out;
}

void main() {
  test('soubory F9 existují (jinak by test nic nehlídal)_2026_10_23', () {
    final s = _souboryF9();
    expect(
      s.length,
      greaterThanOrEqualTo(8),
      reason: 'darovani/** + klient + modely',
    );
  });

  test('žádný import alarmů, notifikací, dávky ani Driftu_2026_10_23', () {
    final importRe = RegExp(r'''^\s*(import|export)\s+['"]([^'"]+)['"]''');
    final nalezy = <String>[];
    for (final f in _souboryF9()) {
      final radky = f.readAsLinesSync();
      for (var i = 0; i < radky.length; i++) {
        final m = importRe.firstMatch(radky[i]);
        if (m == null) continue;
        final cesta = m.group(2)!.toLowerCase();
        for (final z in _zakazane) {
          if (cesta.contains(z)) nalezy.add('${f.path}:${i + 1} → $cesta');
        }
      }
    }
    expect(nalezy, isEmpty, reason: nalezy.join('\n'));
  });
}
