// ⭐ RUN10 bod 4 (13. 11. 2026, majitel: „ano, body 1–4 souhlasím"):
// texty průvodce radily „Nastavení → Profil / Zásoby / Čím léčím
// hypoglykémii", „pero přidáte v Nastavení" apod. Ty obrazovky jsou ale
// v **Menu** (`menu_page.dart`: /profile, /insulin-pens, /supplies,
// /rescue-items). Co v Nastavení opravdu je (Souhlasy a soukromí dat,
// Moje data a účet, ChatGPT, Import neodeslaných, jazyk…) zůstává.
//
// „Dnes padá" (HEAD 4d7f4258e): app_cs.arb `wizardV2ProfileOptional`
// = „…doplníte i později v Nastavení → Profil.", en „Settings → Profile",
// sk „Nastaveniach → Profil"; `u12WizardNextNoPen` „…v Nastavení.".
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

Map<String, dynamic> _arb(String jazyk) =>
    jsonDecode(File('lib/l10n/app_$jazyk.arb').readAsStringSync())
        as Map<String, dynamic>;

/// Klíč → cesta, kterou text musí obsahovat (cs / en / sk).
const _ocekavane = <String, List<String>>{
  'wizardV2PenHow': [
    'Menu → Inzulínová pera', 'Menu → Insulin Pens', 'Menu → Inzulínové perá',
  ],
  'u12WizardNextNoPen': [
    'Menu → Inzulínová pera', 'Menu → Insulin Pens', 'Menu → Inzulínové perá',
  ],
  'wizardV2ProfileHow': [
    'Menu → Pacientský profil', 'Menu → Patient profile',
    'Menu → Pacientsky profil',
  ],
  'wizardV2ProfileOptional': [
    'Menu → Pacientský profil', 'Menu → Patient profile',
    'Menu → Pacientsky profil',
  ],
  'wizardV2ProfileIcrNoValue': [
    'Menu → Pacientský profil', 'Menu → Patient profile',
    'Menu → Pacientsky profil',
  ],
  'wizardV2ProfileIsfNoValue': [
    'Menu → Pacientský profil', 'Menu → Patient profile',
    'Menu → Pacientsky profil',
  ],
  'wizardV2ApptHow': [
    'Menu → Pacientský profil', 'Menu → Patient profile',
    'Menu → Pacientsky profil',
  ],
  'wizardV2SuppliesHow': ['Menu → Zásoby', 'Menu → Supplies', 'Menu → Zásoby'],
  'wizardV2RescueOptional': [
    'Menu → Čím léčím hypoglykémii',
    'Menu → What I treat hypoglycaemia with',
    'Menu → Čím liečim hypoglykémiu',
  ],
  'wizardV2RescueUnavailable': [
    'Menu → Čím léčím hypoglykémii',
    'Menu → What I treat hypoglycaemia with',
    'Menu → Čím liečim hypoglykémiu',
  ],
};

/// Obecné „cokoli z průvodce doladíte…" — průvodce nastavuje hlavně věci
/// z Menu (profil, senzor, pera, zásoby…), Nastavení je jen jedna položka
/// Menu ⇒ „v Menu".
const _obecneVMenu = [
  'wizardV2WelcomeIntro',
  'wizardV2SummaryHow',
  'wizardV2SummaryWarnHint',
  'wizardV2FinishEarlyHint',
  'wizardV2Next4',
];

/// Cesty do Nastavení, které NEEXISTUJÍ (obrazovky jsou v Menu).
final _spatneCesty = RegExp(
  r'(Nastavení|Nastaveniach|Settings) → '
  r'(Profil|Profile|Zásoby|Supplies|Čím léčím|Čím liečim|How I treat|'
  r'Inzulínov|Insulin [Pp]en|Senzor|Sensor)',
);

void main() {
  const jazyky = ['cs', 'en', 'sk'];

  group('Cesty v textech průvodce vedou do Menu (2026-11-13)', () {
    for (var i = 0; i < jazyky.length; i++) {
      final jazyk = jazyky[i];
      test('$jazyk: konkrétní obrazovky = Menu → …', () {
        final arb = _arb(jazyk);
        for (final e in _ocekavane.entries) {
          expect(
            arb[e.key] as String,
            contains(e.value[i]),
            reason: '$jazyk ${e.key}',
          );
        }
      });

      test('$jazyk: obecné „doladíte později" = v Menu', () {
        final arb = _arb(jazyk);
        for (final k in _obecneVMenu) {
          final text = arb[k] as String;
          expect(text, contains('Menu'), reason: '$jazyk $k');
          expect(
            text,
            isNot(matches(RegExp('Nastavení|Nastaveniach|Settings'))),
            reason: '$jazyk $k',
          );
        }
      });

      test('$jazyk: žádná neexistující cesta „Nastavení → Profil/Zásoby/…"',
          () {
        final arb = _arb(jazyk);
        final spatne = <String>[
          for (final e in arb.entries)
            if (!e.key.startsWith('@') &&
                e.value is String &&
                _spatneCesty.hasMatch(e.value as String))
              e.key,
        ];
        expect(spatne, isEmpty);
      });
    }

    test('co v Nastavení opravdu je, zůstává (Souhlasy, Moje data)', () {
      final cs = _arb('cs');
      expect(
        cs['t1aCgmConsentWithout'] as String,
        contains('Nastavení → Souhlasy a soukromí dat'),
      );
      expect(
        cs['privacyPolicyText'] as String,
        contains('Nastavení → Moje data a účet'),
      );
      expect(cs['wizardV2LanguageHow'] as String, contains('v Nastavení'));
    });
  });
}
