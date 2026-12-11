/// ⏱️ Parser bloku `lhuta` — ⭐ a **jedno tvrdé pravidlo**: když si nejsme
/// jistí, **mlčíme**.
///
/// 🔴 19. 9. 2026: appka se má dozvědět, že běží lhůta, a říct člověku, co
/// se stane. ⛔ Ale ⛔ NIKDY nesmí strašit zastavením, které server
/// ⛔ neudělá. ⭐⭐ *Věta, kterou kód neumí splnit, je lež — i když je to
/// hrozba.*
library;

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';

Map<String, dynamic> _odpoved(Map<String, dynamic>? lhuta) => <String, dynamic>{
      'consents': <dynamic>[],
      if (lhuta != null) 'lhuta': lhuta,
    };

const Map<String, dynamic> _plny = <String, dynamic>{
  'zapnuto': true,
  'lhuta_dnu': 10,
  'zastavitelne': ['model_training', 'crash_reports'],
  'nikdy_nezastavime': ['care_analytics', 'third_party_integrations'],
  'zbyva_dnu': {'model_training': 6, 'crash_reports': 3},
};

void main() {
  group('⛔ KDYŽ NEVÍME, MLČÍME', () {
    test('⛔ starší backend blok neposílá ⇒ vypnuto', () {
      final l = parseLhutaProTest(_odpoved(null));
      expect(l.zapnuto, isFalse);
      expect(l.maCoRict, isFalse);
    });

    test('🔴 `zapnuto` musí být DOSLOVNÉ true', () {
      // 🪤 `"true"`, `1`, `"1"` ⇒ ⛔ VYPNUTO. U věty, která někoho straší
      // zastavením, je jediné bezpečné výchozí chování **mlčet**.
      for (final divne in <dynamic>['true', 1, 'ano', 'True', {}]) {
        final l = parseLhutaProTest(_odpoved(<String, dynamic>{
          ..._plny,
          'zapnuto': divne,
        }),);
        expect(l.zapnuto, isFalse,
            reason: '🔴 `zapnuto: $divne` se vzalo jako ZAPNUTO ⇒ appka by '
                'hrozila zastavením nad neznámým tvarem odpovědi.',);
      }
    });

    test('⛔ rozbitý tvar ⇒ vypnuto, ⛔ ne pád', () {
      for (final divne in <dynamic>[null, 'text', 42, <dynamic>[]]) {
        expect(parseLhutaProTest(<String, dynamic>{'lhuta': divne}).zapnuto,
            isFalse,);
      }
      expect(parseLhutaProTest('nesmysl').zapnuto, isFalse);
    });

    test('⛔ zapnuto, ale bez čísel ⇒ ⛔ nemluvit', () {
      final l = parseLhutaProTest(_odpoved(const <String, dynamic>{
        'zapnuto': true,
        'lhuta_dnu': 10,
        'zbyva_dnu': <String, dynamic>{},
      }),);
      expect(l.zapnuto, isTrue);
      expect(l.maCoRict, isFalse,
          reason: '⛔ Nikdo nečeká ⇒ ⛔ není o čem mluvit.',);
    });
  });

  group('⭐ KDYŽ VÍME, ŘEKNEME TO PŘESNĚ', () {
    test('plný blok se přečte celý', () {
      final l = parseLhutaProTest(_odpoved(_plny));
      expect(l.zapnuto, isTrue);
      expect(l.lhutaDnu, 10);
      expect(l.zastavitelne, ['model_training', 'crash_reports']);
      expect(l.nikdyNezastavime,
          ['care_analytics', 'third_party_integrations'],);
      expect(l.zbyvaDnu, {'model_training': 6, 'crash_reports': 3});
      expect(l.maCoRict, isTrue);
    });

    test('🔴 `nejmeneDnu` bere NEJKRATŠÍ lhůtu', () {
      // ⚠️ Kdyby se bral průměr nebo první v pořadí, člověk by dostal
      // „zbývá 6 dní" a za tři dny by mu něco přestalo fungovat.
      expect(parseLhutaProTest(_odpoved(_plny)).nejmeneDnu, 3);
    });

    test('⛔ záporný odpočet se srovná na 0', () {
      // ⭐ „Zbývá -2 dny" ⛔ NENÍ odpočet. Po lhůtě se hlásí zastavení,
      // ⛔ ne záporné číslo.
      final l = parseLhutaProTest(_odpoved(<String, dynamic>{
        ..._plny,
        'zbyva_dnu': {'model_training': -2},
      }),);
      expect(l.zbyvaDnu['model_training'], 0);
    });

    test('⛔ nečíselná hodnota v odpočtu se přeskočí', () {
      final l = parseLhutaProTest(_odpoved(<String, dynamic>{
        ..._plny,
        'zbyva_dnu': {'model_training': 'brzy', 'crash_reports': 3},
      }),);
      expect(l.zbyvaDnu.containsKey('model_training'), isFalse,
          reason: '⛔ Raději o položku přijít než ukázat „zbývá brzy".',);
      expect(l.zbyvaDnu['crash_reports'], 3);
    });

    test('🔴 seznam „nikdy nezastavíme" ⛔ NESMÍ zmizet', () {
      // ⚠️ Bez něj appka ⛔ nemá čím říct, že alarmy běží dál — a člověk
      // si myslí, že přijde i o ně.
      final l = parseLhutaProTest(_odpoved(_plny));
      expect(l.nikdyNezastavime, contains('care_analytics'));
      expect(l.nikdyNezastavime, contains('third_party_integrations'));
    });

    test('⛔ appka nemá lhůtu natvrdo — vezme, co pošle server', () {
      // ⭐⭐ *Číslo, které někde žije podruhé, se dřív nebo později rozejde.*
      // (Přesně tak appka měsíce tvrdila „Platnost 7 dni" u 48h odkazu.)
      final l = parseLhutaProTest(_odpoved(<String, dynamic>{
        ..._plny,
        'lhuta_dnu': 30,
      }),);
      expect(l.lhutaDnu, 30);
    });
  });

  group('⭐ výchozí objekt je TICHÝ', () {
    test('`const LhutaObnoveni()` nic netvrdí', () {
      const l = LhutaObnoveni();
      expect(l.zapnuto, isFalse);
      expect(l.lhutaDnu, isNull);
      expect(l.zastavitelne, isEmpty);
      expect(l.nikdyNezastavime, isEmpty);
      expect(l.zbyvaDnu, isEmpty);
      expect(l.maCoRict, isFalse);
      expect(l.nejmeneDnu, isNull);
    });
  });
}
