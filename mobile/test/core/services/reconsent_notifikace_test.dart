/// 🔔 Tři připomínky, a pak ticho — ⭐ a ⛔ nikdy naprázdno.
///
/// 🔴 Vzniklo 19. 9. 2026 z věty majitele: *„aby se to nestalo jakoby
/// náhodou někomu :-("*.
///
/// Testuje se ⭐ **čistý výpočet** `ReconsentNotifikace.naplanuj` — ⛔ bez
/// pluginu, bez prefs, s **předaným časem**.
/// ⭐⭐ *Test, který drží pravdu jen v den, kdy byl napsán, ⛔ není pojistka.*
library;

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/reconsent_notifikace.dart';
import 'package:mobile/data/models/consent_info.dart';

final DateTime _ted = DateTime(2026, 9, 19, 9);

LhutaObnoveni _lhuta({
  bool zapnuto = true,
  int? lhutaDnu = 10,
  Map<String, int> zbyva = const {'model_training': 10},
  List<String> zastavitelne = const ['model_training'],
}) =>
    LhutaObnoveni(
      zapnuto: zapnuto,
      lhutaDnu: lhutaDnu,
      zastavitelne: zastavitelne,
      nikdyNezastavime: const ['care_analytics', 'third_party_integrations'],
      zbyvaDnu: zbyva,
    );

List<PlanovanaPripominka> _plan(LhutaObnoveni l, {DateTime? ted}) =>
    ReconsentNotifikace.naplanuj(
      lhuta: l,
      ted: ted ?? _ted,
      nazvyUcelu: const ['Trénink modelu (anonymně)'],
    );

void main() {
  group('⛔ NEHROZIT NAPRÁZDNO', () {
    test('🔴 vypnutá varianta C ⇒ ⛔ ŽÁDNÁ notifikace', () {
      // ⭐⭐ *Věta, kterou kód neumí splnit, je lež — i když je to hrozba.*
      // Dokud server nezastavuje, „za 5 dní vám zastavíme" ⛔ NENÍ pravda.
      expect(_plan(_lhuta(zapnuto: false)), isEmpty);
    });

    test('❔ lhůta není stanovená ⇒ ⛔ nic', () {
      expect(_plan(_lhuta(lhutaDnu: null)), isEmpty);
    });

    test('⛔ nikdo nečeká na potvrzení ⇒ ⛔ nic', () {
      expect(_plan(_lhuta(zbyva: const {})), isEmpty);
    });

    test('⛔ už je po lhůtě ⇒ ⛔ NEPŘIPOMÍNAT', () {
      // ⭐ Zastavení se hlásí jinudy (dialog + trvalý pásek).
      // Připomínka by v tu chvíli byla ⛔ jen otravování.
      expect(_plan(_lhuta(zbyva: const {'model_training': 0})), isEmpty);
    });
  });

  group('🔇 STROP — tři, a pak už nikdy', () {
    test('⛔ nikdy víc než tři', () {
      expect(ReconsentNotifikace.maxPripominek, 3);
      for (final zbyva in [10, 9, 7, 5, 3, 1]) {
        final plan = _plan(_lhuta(zbyva: {'model_training': zbyva}));
        expect(plan.length, lessThanOrEqualTo(3),
            reason: '🔴 Při zbývajících $zbyva dnech vzniklo '
                '${plan.length} připomínek. ⚖️ Donekonečna opakovaná výzva '
                'není svobodně udělený souhlas.',);
      }
    });

    test('⭐ na začátku lhůty vzniknou právě tři', () {
      final plan = _plan(_lhuta(zbyva: const {'model_training': 10}));
      expect(plan.length, 3);
      expect(plan.map((p) => p.poradi).toList(), [1, 2, 3]);
    });

    test('⭐ pozdě v lhůtě už jen ty, které nestihly minout', () {
      // Zbývají 3 dny ⇒ půlka (5. den) už minula ⇒ zbývá 1. a 3.
      final plan = _plan(_lhuta(zbyva: const {'model_training': 3}));
      expect(plan.map((p) => p.poradi).toList(), [1, 3]);
    });
  });

  group('⏱️ ČASOVÁNÍ', () {
    test('⭐ připomínky jdou v čase po sobě', () {
      final plan = _plan(_lhuta());
      for (var i = 1; i < plan.length; i++) {
        expect(plan[i].fireAt.isAfter(plan[i - 1].fireAt), isTrue,
            reason: '🔴 Připomínky se v čase míjejí.',);
      }
    });

    test('🔴 ⛔ NIKDY v noci — poledne, ⛔ ne 3 ráno', () {
      // ⭐ Noční buzení je vyhrazené glykémii, ⛔ ne administrativě.
      final plan = _plan(_lhuta(), ted: DateTime(2026, 9, 19, 3, 15));
      for (final p in plan.skip(1)) {
        expect(p.fireAt.hour, 12,
            reason: '🔴 Notifikace o souhlasu v ${p.fireAt.hour} h. '
                '⛔ Budit kvůli administrativě se NESMÍ.',);
      }
    });

    test('⭐ poslední připomínka padne na poslední den lhůty', () {
      // ⭐ „Zbývá 10 dní" ⇒ poslední den je za 10 dní (tehdy `zbyva == 0`).
      // ⚠️ Zastavení přijde až DEN POTÉ — práh je ostře větší (`dnu > lhuta`).
      final plan = _plan(_lhuta(zbyva: const {'model_training': 10}));
      final posledni = plan.firstWhere((p) => p.poradi == 3);
      expect(posledni.fireAt.difference(_ted).inDays, 10,
          reason: '🔴 Poslední připomínka nesedí na poslední den lhůty.',);
    });

    test('⭐ druhá připomínka padne do půlky lhůty', () {
      final plan = _plan(_lhuta(zbyva: const {'model_training': 10}));
      final druha = plan.firstWhere((p) => p.poradi == 2);
      expect(druha.fireAt.difference(_ted).inDays, 5);
    });

    test('⛔ lhůta se ⛔ nebere natvrdo — kratší lhůta posune i půlku', () {
      // ⭐ Lhůta je SERVEROVÁ. Kdyby appka měla „5 dní" natvrdo, rozešlo
      // by se to. *Číslo, které někde žije podruhé, se rozejde.*
      final plan = ReconsentNotifikace.naplanuj(
        lhuta: _lhuta(lhutaDnu: 4, zbyva: const {'model_training': 4}),
        ted: _ted,
        nazvyUcelu: const ['Trénink modelu'],
      );
      final druha = plan.firstWhere((p) => p.poradi == 2);
      expect(druha.fireAt.difference(_ted).inDays, 2);
    });
  });

  group('📝 CO V NICH STOJÍ', () {
    test('🔴 prostřední a poslední JMENUJÍ, co se pozastaví', () {
      final plan = _plan(_lhuta());
      for (final p in plan.where((p) => p.poradi > 1)) {
        expect(p.body, contains('Trénink modelu'),
            reason: '🔴 Notifikace ⛔ neříká, CO se pozastaví. '
                '⭐⭐ Souhlas, u kterého jsme zamlčeli následek, '
                '⛔ není informovaný souhlas.',);
      }
    });

    test('🔴 všechny říkají, že ALARMY BĚŽÍ DÁL', () {
      // ⚠️ Bez téhle věty si člověk myslí, že přijde i o alarmy — a začne
      // appce nedůvěřovat v tom jediném, na čem opravdu záleží.
      final plan = _plan(_lhuta());
      for (final p in plan) {
        final vse = '${p.title} ${p.body}'.toLowerCase();
        expect(
          vse.contains('glykémii') || vse.contains('obnoví'),
          isTrue,
          reason: '🔴 Připomínka #${p.poradi} ⛔ neuklidňuje ohledně alarmů '
              'ani neříká, že jde všechno vrátit.',
        );
      }
    });

    test('⭐ poslední slibuje, že už otravovat nebudeme', () {
      // ⚖️ A je to slib, který kód ⭐ opravdu drží (strop + značka).
      final plan = _plan(_lhuta());
      final posledni = plan.firstWhere((p) => p.poradi == 3);
      expect(posledni.body.toLowerCase(), contains('poslední'));
    });

    test('⭐ bez názvů účelů se ⛔ nevymýšlí — řekne se obecně', () {
      final plan = ReconsentNotifikace.naplanuj(
        lhuta: _lhuta(),
        ted: _ted,
        nazvyUcelu: const [],
      );
      final druha = plan.firstWhere((p) => p.poradi == 2);
      expect(druha.body, contains('některé zpracování'));
    });

    test('⛔ kanál ⛔ NENÍ alarmový', () {
      // ⭐ Kanál pro glykémii se ⛔ nesmí ředit administrativou — jinak si
      // ho člověk ztlumí a přijde i o to důležité.
      expect(ReconsentNotifikace.channelId, isNot('glucose_alerts'));
      expect(ReconsentNotifikace.channelId, 'reconsent_lhuta');
    });

    test('⛔ ID se nesrazí s jinými notifikacemi', () {
      expect(ReconsentNotifikace.baseNotificationId,
          isNot(NotificationIdyKtereUzExistuji.postMeal),);
      expect(ReconsentNotifikace.baseNotificationId, greaterThan(7000));
    });
  });
}

/// ⭐ Jen pro čitelnost testu výš — ⛔ ne produkční kód.
class NotificationIdyKtereUzExistuji {
  const NotificationIdyKtereUzExistuji._();
  static const int postMeal = 1000;
}
