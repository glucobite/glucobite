// 🌗 RUN8 B9 (5. 11. 2026) — kontrast VŠECH dvojic tokenů (popředí ×
// pozadí) v OBOU režimech, podle WCAG 2.x.
//
//  * text (malý)            ≥ 4,5 : 1
//  * velký text / ikony     ≥ 3 : 1
//
// ⭐ Světlý režim: bez výjimek (nová paleta je navržená tak, aby prošla).
// ⭐ Tmavý režim: od R6 (6. 11. 2026) také bez výjimek.
//
// „Dnes spadne": `GbColors`, `AccentPreset.lightPalette` neexistují.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// Kontrastní poměr podle WCAG 2.x (stejně jako `kontrast_2026_09_2x_test`).
/// Poloprůhledné popředí se nejdřív složí na pozadí.
double _kontrast(Color popredi, Color pozadi) {
  final p = popredi.a < 1 ? Color.alphaBlend(popredi, pozadi) : popredi;
  final la = p.computeLuminance();
  final lb = pozadi.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

const double _text = 4.5;
const double _velky = 3.0;

/// Jedna kontrolovaná dvojice.
class _Par {
  const _Par(this.jmeno, this.popredi, this.pozadi, this.minimum);
  final String jmeno;
  final Color popredi;
  final Color pozadi;
  final double minimum;
}

// R6 (majitel 6. 11. 2026 „Zesílit"): tři slabá místa tmavého tématu
// (červená na surface3 4,14, červená na vlastním nádechu 4,43, bílá na
// červeném tlačítku 3,38 : 1) zesílena ⇒ tmavý režim také BEZ výjimek.

List<_Par> _dvojice(GbColors c) {
  final plochy = <String, Color>{
    'bg': c.bg,
    'surface': c.surface,
    'surface2': c.surface2,
    'surface3': c.surface3,
  };
  final out = <_Par>[];

  // 1) Tři úrovně textu na všech plochách.
  for (final f in <String, Color>{
    'text': c.text,
    'text2': c.text2,
    'text3': c.text3,
  }.entries) {
    for (final p in plochy.entries) {
      out.add(_Par('${f.key} / ${p.key}', f.value, p.value, _text));
    }
  }

  // 2) Barevný text (glykémie, stavy) na všech plochách — číslo glykémie,
  //    „pod práh", varování na kartě dávky, odkazy.
  for (final f in <String, Color>{
    'gluIn': c.gluIn,
    'gluLow': c.gluLow,
    'gluHigh': c.gluHigh,
    'good': c.good,
    'warn': c.warn,
    'bad': c.bad,
    'info': c.info,
  }.entries) {
    for (final p in plochy.entries) {
      out.add(_Par('${f.key} / ${p.key}', f.value, p.value, _text));
    }
  }

  // 3) Zóna na vlastním podkladu (štítek „Nízko" na červeném nádechu …)
  //    a hlavní text na témže podkladu.
  for (final z in <String, List<Color>>{
    'gluIn': [c.gluIn, c.gluInTint],
    'gluLow': [c.gluLow, c.gluLowTint],
    'gluHigh': [c.gluHigh, c.gluHighTint],
    'bad': [c.bad, c.gluLowTint],
  }.entries) {
    final podklad = Color.alphaBlend(z.value[1], c.surface);
    out
      ..add(_Par('${z.key} na vlastním podkladu (tint)', z.value[0], podklad,
          _text,),)
      ..add(_Par('text na podkladu ${z.key}', c.text, podklad, _text));
  }

  // 3b) Odznaky `StatusBadge` (warn = text varování na žlutém nádechu,
  //     info = modrý text na modrém nádechu).
  out
    ..add(_Par('odznak warn / gluHighTint', c.warn,
        Color.alphaBlend(c.gluHighTint, c.surface), _text,),)
    ..add(_Par('odznak info / infoTint', c.info,
        Color.alphaBlend(c.infoTint, c.surface), _text,),)
    ..add(_Par('přepínač vypnutý: jezdec / kolejnice', c.knobOff, c.surface3,
        _velky,),);

  // 4) Informační pruh.
  out
    ..add(_Par('infoText / infoBg', c.infoText, c.infoBg, _text))
    ..add(_Par('text / infoBg', c.text, c.infoBg, _text))
    ..add(_Par('infoLine / infoBg (ikona, rámeček)', c.infoLine, c.infoBg,
        _velky,),)
    ..add(_Par('info podklad: text', c.text,
        Color.alphaBlend(c.infoTint, c.surface), _text,),);

  // 5) Plné stavové plochy (tlačítko „Léčit hypo", odznak v rozmezí).
  out
    ..add(_Par('onGood / good', c.onGood, c.good, _text))
    ..add(_Par('onBad / bad (tlačítko chyby)', c.onBad, c.bad, _text));

  return out;
}

/// Dvojice, které vznikají až v `ThemeData` (podle akcentu).
List<_Par> _dvojiceTematu(ThemeData t, GbColors c) {
  final s = t.colorScheme;
  final a = t.extension<AccentPalette>()!;
  final plochy = <String, Color>{
    'bg': c.bg,
    'surface': c.surface,
    'surface2': c.surface2,
  };
  return <_Par>[
    _Par('onPrimary / primary', s.onPrimary, s.primary, _text),
    _Par('onAccent / accentStrong (horní část přechodu)', a.onAccent,
        a.accentStrong, _text,),
    _Par('onAccent / accentPress', a.onAccent, a.accentPress, _text),
    _Par('onPrimaryContainer / primaryContainer (karta dávky)',
        s.onPrimaryContainer, s.primaryContainer, _text,),
    _Par('onSecondary / secondary', s.onSecondary, s.secondary, _text),
    _Par('onError / error', s.onError, s.error, _text),
    _Par('onTertiaryContainer / tertiaryContainer', s.onTertiaryContainer,
        s.tertiaryContainer, _text,),
    _Par('onSurface / surface', s.onSurface, s.surface, _text),
    _Par('onSurfaceVariant / surface', s.onSurfaceVariant, s.surface, _text),
    _Par('chip vybraný: text / akcent', a.onAccent, a.accent, _text),
    _Par('text na akcentním podkladu (accentTint2)', c.text,
        Color.alphaBlend(a.accentTint2, c.surface), _text,),
    // Akcent jako TEXT (TextButton, odkaz) a ikona seznamu.
    for (final p in plochy.entries)
      _Par('akcent jako text / ${p.key}', a.accent, p.value, _text),
    _Par('akcent jako ikona / surface3', a.accent, c.surface3, _velky),
    _Par('nevybraná navigace text3 / bg', c.text3, c.bg, _text),
  ];
}

void _over(List<_Par> pary, {required Set<String> vyjimky}) {
  for (final p in pary) {
    final pomer = _kontrast(p.popredi, p.pozadi);
    final minimum = vyjimky.contains(p.jmeno) ? _velky : p.minimum;
    expect(
      pomer,
      greaterThanOrEqualTo(minimum),
      reason: '${p.jmeno} = ${pomer.toStringAsFixed(2)} : 1 '
          '(minimum ${minimum.toStringAsFixed(1)})',
    );
  }
}

void main() {
  group('světlý režim — všechny dvojice bez výjimky', () {
    test('tokeny (text, glykémie, stavy, info pruh)', () {
      _over(_dvojice(GbColors.light), vyjimky: const {});
    });

    for (final preset in AccentPreset.values) {
      test('téma s akcentem ${preset.id}', () {
        final t = AppTheme.light(accent: preset.palette);
        _over(_dvojiceTematu(t, GbColors.light), vyjimky: const {});
      });
    }

    test('přepínač: nevybraný jezdec je vidět na kolejnici (≥ 3 : 1)', () {
      final t = AppTheme.light();
      final none = <WidgetState>{};
      final thumb = t.switchTheme.thumbColor!.resolve(none)!;
      final track = t.switchTheme.trackColor!.resolve(none)!;
      expect(_kontrast(thumb, track), greaterThanOrEqualTo(_velky));
    });
  });

  group('tmavý režim — všechny dvojice bez výjimky (R6)', () {
    test('tokeny (text, glykémie, stavy, info pruh)', () {
      _over(_dvojice(GbColors.dark), vyjimky: const {});
    });

    for (final preset in AccentPreset.values) {
      test('téma s akcentem ${preset.id}', () {
        final t = AppTheme.dark(accent: preset.palette);
        _over(_dvojiceTematu(t, GbColors.dark), vyjimky: const {});
      });
    }
  });
}
