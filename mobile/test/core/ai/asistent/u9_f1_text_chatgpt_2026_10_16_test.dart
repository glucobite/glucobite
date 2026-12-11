// 🔎 U9-F1-1 (16. 10. 2026, K-U8-2): text v appce o tom, co jde do ChatGPT,
// musí sedět s tělem požadavku.
//
// Modelová situace: v režimu „+ → Jídlo s AI" posílá appka v `instructions`
// i NÁZVY jídel z katalogu (U8-3, R5). Text v Nastavení a v uvítání ale
// tvrdil „jen text, který napíšete, a fotka" a úvod „Jídla s AI" názvy
// nezmiňoval ⇒ souhlas sliboval méně, než kód dělá.
//
// * (a) cs / en / sk: `u5SettingsExplain`, `u5WelcomeBody` a `u8AiIntro`
//   zmiňují názvy jídel z katalogu (a u5 texty dál „nikdy glykémie …
//   ani sacharidy z katalogu");
// * (b) tělo požadavku v režimu Jídlo s AI obsahuje názvy z katalogu
//   a ⛔ neobsahuje sacharidy ani porce položek katalogu;
// * (c) mimo režim Jídlo s AI názvy NEjdou (beze změny).
//
// Dnes (na 746ac739) padá (a): texty názvy z katalogu nezmiňují.
// (b) a (c) hlídají, že se kód NEZMĚNIL (projdou i dnes).
//
//     .\scripts\gb.ps1 mobil

import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/nutrition/hledani_jidel.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/l10n/app_localizations.dart';

const _nazvyZKatalogu = <String, String>{
  'cs': 'názvy jídel z vašeho katalogu',
  'en': 'names of the meals in your catalog',
  'sk': 'názvy jedál z vášho katalógu',
};

const _klicoveSlovo = <String, String>{
  'cs': 'katalog',
  'en': 'catalog',
  'sk': 'katalóg',
};

const _nikdySacharidy = <String, String>{
  'cs': 'nikdy glykémie, dávky ani sacharidy z katalogu',
  'en': 'never glucose values, doses or carbs from the catalog',
  'sk': 'nikdy glykémie, dávky ani sacharidy z katalógu',
};

MealEntity _j(
  int id,
  String nazev, {
  required double sacharidy,
  required double porce,
  required String jednotka,
  double? gramy,
}) =>
    MealEntity(
      id: id,
      name: nazev,
      defaultPortionUnit: jednotka,
      defaultPortionValue: porce,
      isFavorite: false,
      carbsGrams: sacharidy,
      portionGrams: gramy,
    );

final _katalog = <MealEntity>[
  _j(
    1,
    'Svíčková na smetaně',
    sacharidy: 73.4,
    porce: 2.75,
    jednotka: 'talířek',
    gramy: 312,
  ),
  _j(2, 'Kuskus s cizrnou babičky', sacharidy: 41.9, porce: 1.5, jednotka: 'miska', gramy: 287),
];

Map<String, dynamic> _telo({List<String> nazvy = const <String>[]}) =>
    jsonDecode(
      jsonEncode(
        sestavitTeloPozadavku(
          model: 'gpt-6-mini',
          textUzivatele: 'oběd',
          webSearch: true,
          nazvyKatalogu: nazvy,
        ),
      ),
    ) as Map<String, dynamic>;

void main() {
  group('(a) text o ChatGPT zmiňuje názvy z katalogu', () {
    for (final loc in const ['cs', 'en', 'sk']) {
      test('texty_zminuji_nazvy_z_katalogu_${loc}_2026_10_16', () {
        final l10n = lookupAppLocalizations(Locale(loc));
        final texty = <String, String>{
          'u5SettingsExplain': l10n.u5SettingsExplain,
          'u5WelcomeBody': l10n.u5WelcomeBody,
          'u8AiIntro': l10n.u8AiIntro,
        };
        texty.forEach((klic, text) {
          final m = text.toLowerCase();
          expect(m, contains(_klicoveSlovo[loc]), reason: '$loc/$klic');
          expect(m, contains(_nazvyZKatalogu[loc]), reason: '$loc/$klic');
        });
        for (final klic in const ['u5SettingsExplain', 'u5WelcomeBody']) {
          expect(
            texty[klic]!.toLowerCase(),
            contains(_nikdySacharidy[loc]),
            reason: '$loc/$klic',
          );
        }
      });
    }
  });

  group('(b) tělo požadavku v režimu Jídlo s AI', () {
    test('telo_obsahuje_nazvy_bez_sacharidu_a_porci_2026_10_16', () {
      final nazvy = nazvyProAi(_katalog);
      expect(nazvy, containsAll(<String>['Svíčková na smetaně', 'Kuskus s cizrnou babičky']));
      final t = _telo(nazvy: nazvy);
      final i = t['instructions'] as String;
      expect(i, contains('Svíčková na smetaně'));
      expect(i, contains('Kuskus s cizrnou babičky'));
      final cele = jsonEncode(t);
      for (final zakazane in const [
        '73.4',
        '73,4',
        '41.9',
        '41,9',
        '2.75',
        '2,75',
        '312',
        '287',
        'talířek',
        'miska',
      ]) {
        expect(cele.contains(zakazane), isFalse, reason: 'tělo má „$zakazane"');
      }
    });
  });

  group('(c) mimo režim Jídlo s AI', () {
    test('bez_rezimu_nazvy_nejdou_2026_10_16', () {
      final t = _telo();
      expect(t['instructions'], kInstrukceAsistenta);
      final cele = jsonEncode(t);
      expect(cele.contains('Svíčková na smetaně'), isFalse);
      expect(cele.contains('Kuskus s cizrnou babičky'), isFalse);
      expect(cele.contains('JÍDLA Z KATALOGU'), isFalse);
    });
  });
}
