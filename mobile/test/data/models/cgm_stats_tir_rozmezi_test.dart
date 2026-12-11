// 📊 Popisek rozmezí TIR: ⭐ musí říkat rozmezí, ZE KTERÉHO číslo vzniklo.
//
// PROČ TENHLE SOUBOR EXISTUJE (2026-09-18)
// ----------------------------------------
// Backend 1.18.0 přestal počítat TIR z klinické konstanty 3,9–10,0 a začal ho
// počítat za CÍLEM PACIENTA (`_resolve_user_targets`). Zároveň k tomu do
// `/statistics/cgm-stats` přidal pole `tir_low` / `tir_high`.
//
// Od té chvíle je „TIR 72 %" bez uvedeného rozmezí ⛔ nesdělitelné číslo:
// 72 % v rozmezí 4,0–9,0 a 72 % v rozmezí 3,9–10,0 jsou dvě různé zprávy
// a pacient podle nich mění dávkování. ⚠️ Mobilní příloha té opravy
// (1.9.0+15) vyšla ⛔ bez jediného testu — sada zůstala na 1164 testech jako
// u 1.8.0+14, takže o `tirLow`/`tirHigh`/`tirRangeLabel` ⛔ neřekla nic.
//
// Sada hlídá obě strany:
//   • když server rozmezí POŠLE, popisek se staví Z NĚJ (to je oprava),
//   • když ho neposílá (starší backend), spadne se na 3,9–10,0 —
//     ⭐ ale JEN TEHDY (to je pojistka, aby fallback nepřebil skutečnost).
//
//     cd mobile && flutter test test/data/models/cgm_stats_tir_rozmezi_test.dart
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/statistics_models.dart';

/// Minimální odpověď `/statistics/cgm-stats`. Volitelná pole rozmezí se
/// přidávají zvlášť, aby šlo věrně napodobit i STARŠÍ server.
Map<String, dynamic> odpoved({Object? tirLow, Object? tirHigh}) => {
      'period_days': 14,
      'avg_glucose': 7.2,
      'sd_glucose': 2.1,
      'cv_percent': 29.0,
      'gmi_percent': 6.6,
      'gmi_mmolmol': 49.0,
      'tir_percent': 72.0,
      'tbr1_percent': 3.0,
      'tbr2_percent': 1.0,
      'tar1_percent': 20.0,
      'tar2_percent': 4.0,
      'total_readings': 3800,
      'sensor_active_percent': 96.0,
      if (tirLow != null) 'tir_low': tirLow,
      if (tirHigh != null) 'tir_high': tirHigh,
    };

void main() {
  // ───────────── popisek se staví z toho, co poslal server ─────────────

  group('⭐ popisek z mezí pacienta', () {
    test('server pošle tir_low/tir_high → popisek je STAVÍ Z NICH', () {
      final s = CGMStats.fromJson(odpoved(tirLow: 4.0, tirHigh: 9.0));

      expect(s.tirLow, 4.0);
      expect(s.tirHigh, 9.0);
      expect(s.tirRangeLabel, '4.0–9.0 mmol/L');
      expect(s.tirRangeLabel, isNot(contains('3.9')),
          reason: '⛔ tohle je přesně ta lež, kterou oprava odstraňuje: '
              'graf pro 4,0–9,0 a pod ním text „3.9–10.0".',);
    });

    test('⭐ přísnější cíl (těhotenství 3,5–7,8) projde beze změny', () {
      final s = CGMStats.fromJson(odpoved(tirLow: 3.5, tirHigh: 7.8));
      expect(s.tirRangeLabel, '3.5–7.8 mmol/L');
    });

    test('popisek má vždy jedno desetinné místo (⛔ ne „4–9 mmol/L")', () {
      final s = CGMStats.fromJson(odpoved(tirLow: 4, tirHigh: 9));
      expect(s.tirRangeLabel, '4.0–9.0 mmol/L');
    });
  });

  // ───────────── fallback existuje, ale JEN pro starý server ─────────────

  group('⚠️ starší server pole neposílá', () {
    test('chybí obě pole → spadne se na klinických 3,9–10,0', () {
      final s = CGMStats.fromJson(odpoved());

      expect(s.tirLow, 3.9);
      expect(s.tirHigh, 10.0);
      expect(s.tirRangeLabel, '3.9–10.0 mmol/L');
    });

    test('⛔ chybějící pole appku NESHODÍ (`as num?`, ne `as num`)', () {
      // Regrese: `(j['tir_low'] as num).toDouble()` by na starém backendu
      // shodilo celou obrazovku statistik. Fail-safe je tu schválně.
      expect(() => CGMStats.fromJson(odpoved()), returnsNormally);
    });

    test('⛔ explicitní null v JSONu se chová stejně jako chybějící klíč', () {
      final json = odpoved()
        ..['tir_low'] = null
        ..['tir_high'] = null;

      expect(CGMStats.fromJson(json).tirRangeLabel, '3.9–10.0 mmol/L');
    });

    test('⭐ fallback se NEPOUŽIJE, když server rozmezí poslal — '
        'ani když se náhodou rovná 3,9/10,0 jen z jedné strany', () {
      // Pacient s cílem 3,9–8,5: dolní mez je shodou okolností klinická,
      // horní ⛔ ne. Kdyby se fallback pletl do věci, horní by přeskočila
      // na 10,0 a popisek by zase lhal.
      final s = CGMStats.fromJson(odpoved(tirLow: 3.9, tirHigh: 8.5));
      expect(s.tirRangeLabel, '3.9–8.5 mmol/L');
    });
  });

  // ───────────── JSON dává jednou int, jednou double ─────────────

  group('⛔ parsování snese int i double', () {
    test('celá čísla z JSONu (`4` / `9`) se převedou na double', () {
      // 🪤 Python/FastAPI serializuje 4.0 jako `4.0`, ale ruční fixture,
      // proxy nebo cache to klidně pošle jako `4`. `as double` by spadlo
      // na „type int is not a subtype of double".
      final s = CGMStats.fromJson(odpoved(tirLow: 4, tirHigh: 9));

      expect(s.tirLow, 4.0);
      expect(s.tirLow, isA<double>());
      expect(s.tirHigh, isA<double>());
    });

    test('desetinná čísla z JSONu projdou beze změny', () {
      final s = CGMStats.fromJson(odpoved(tirLow: 3.9, tirHigh: 10.0));
      expect(s.tirLow, 3.9);
      expect(s.tirHigh, 10.0);
    });

    test('⭐ míchané typy v jedné odpovědi (int + double)', () {
      final s = CGMStats.fromJson(odpoved(tirLow: 4, tirHigh: 9.5));
      expect(s.tirRangeLabel, '4.0–9.5 mmol/L');
    });
  });

  // ───────────── konstruktor bez rozmezí ─────────────

  test('⚠️ výchozí hodnoty konstruktoru jsou 3,9/10,0 — '
      'jsou tu pro STARÝ SERVER, ⛔ ne jako „správná" hodnota', () {
    const s = CGMStats(
      periodDays: 14, avgGlucose: 7.2, sdGlucose: 2.1, cvPercent: 29,
      gmiPercent: 6.6, gmiMmolmol: 49, tirPercent: 72, tbr1Percent: 3,
      tbr2Percent: 1, tar1Percent: 20, tar2Percent: 4, totalReadings: 3800,
      sensorActivePercent: 96,
    );

    expect(s.tirRangeLabel, '3.9–10.0 mmol/L');
  });
}
