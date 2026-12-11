// 🔴🔴 „ALARMY BĚŽÍ DÁL" JE PŘI CHYBĚJÍCÍCH DATECH **UKLIDŇUJÍCÍ LEŽ**
//
// NÁLEZ MAJITELE, 10. 9. 2026 — a je to ten nejcennější druh nálezu, protože
// kód se choval **přesně podle zadání** a přesto obrazovka mátla.
//
// Když se po výpadku Dexcom Share zavedl prázdný stav „Nemáme aktuální
// glykémii", stála v něm věta:
//
//     ⛔ „Upozornění na nízkou a vysokou glykémii běží dál."
//
// Technicky pravda — alarmová smyčka se opravdu točí a na zobrazovací bránu
// ⛔ nesahá (hlídá `cgm_display_gate_does_not_touch_alarms_test.dart`).
//
// 🔴 **Prakticky ale lež.** Majitel to shrnul přesně:
//     „když nevím CGM, nemůžu alarmovat prahy … nedostanou trigger, takže
//      nemůžou vystřelit … je zavádějící to tam psát, aby si nikdo nemyslel,
//      že ho apka pořád hlídá, když nehlídá, protože ani nemůže."
//
// ⇒ Smyčka běží, ale **nemá co vyhodnocovat**. Věta o „běžících upozorněních"
// tedy slibuje **ochranu, která v tu chvíli neexistuje**.
//
// ⭐⭐ PRAVIDLO, KTERÉ Z TOHO PLYNE (⛔ nejen pro tuhle obrazovku):
//     U appky pro diabetes 1. typu je **falešný pocit, že tě něco hlídá,
//     horší než přiznané „nehlídám"**. Uklidňující věta ⛔ nesmí být
//     odvozená od toho, že se něco *spouští* — jen od toho, že to *může
//     doopravdy zafungovat*.
//
// ⭐ A navazuje to na architekturu projektu: GlucoBite je **DOPLNĚK**.
// Když nemáme data, bezpečnost nese **nativní appka senzoru** — a přesně
// tam má text člověka poslat.
//
// ⛔ CO TENHLE TEST NEDĚLÁ: ⛔ nekontroluje, jestli alarmy technicky běží
// (to je práce `cgm_display_gate_does_not_touch_alarms_test.dart`).
// ⭐ Hlídá **co obrazovka SLIBUJE**.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Cesta k `mobile/l10n` ať test běží z libovolného pracovního adresáře.
File _arb(String locale) {
  var dir = Directory.current;
  for (var i = 0; i < 6; i++) {
    final kandidat = File('${dir.path}/lib/l10n/app_$locale.arb');
    if (kandidat.existsSync()) return kandidat;
    final rodic = dir.parent;
    if (rodic.path == dir.path) break;
    dir = rodic;
  }
  // ⛔ Nedostupný soubor NENÍ důkaz, že je všechno v pořádku.
  fail(
    'Nenašel jsem lib/l10n/app_$locale.arb — ⛔ tenhle test by pak netvrdil '
    'NIC. Oprav cestu, ⛔ nevypínej test.',
  );
}

String _klic(String locale, String klic) {
  final data = json.decode(_arb(locale).readAsStringSync()) as Map<String, dynamic>;
  final hodnota = data[klic];
  expect(
    hodnota,
    isA<String>(),
    reason: '⛔ Klíč $klic v app_$locale.arb chybí nebo není text.',
  );
  return hodnota as String;
}

void main() {
  const jazyky = ['cs', 'en', 'sk'];

  group('🔴 prázdný stav „stará glykémie" NESMÍ slibovat hlídání', () {
    /// ⭐ Fráze, které slibují **běžící ochranu**. ⛔ Není to seznam „všech
    /// uklidňujících slov" — jsou to přesně ty tvary, které v textu
    /// **opravdu byly** (10. 9. 2026), plus jejich nejbližší příbuzní.
    /// ⭐ Test, který chce hlídat všechno, nehlídá nic.
    const zakazane = <String>[
      // cs
      'běží dál', 'bezi dal', 'hlídáme', 'hlidame', 'hlídá dál', 'stále hlídá',
      'fungují dál', 'funguji dal',
      // sk
      'bežia ďalej', 'bezia dalej', 'strážime', 'sledujeme ďalej',
      // en
      'keep running', 'keeps running', 'still monitoring', 'we are watching',
      'continue to work', 'remain active',
    ];

    for (final jazyk in jazyky) {
      test('$jazyk — ⛔ neslibuje, že upozornění dál fungují', () {
        final veta = _klic(jazyk, 'cgmTooOldAlarmsNote');
        final male = veta.toLowerCase();
        final nalezeno = zakazane.where(male.contains).toList();
        expect(
          nalezeno,
          isEmpty,
          reason:
              '⛔ Věta pro prázdný stav („$veta") slibuje běžící ochranu, '
              'ale v tu chvíli NEJSOU ŽÁDNÉ HODNOTY, které by šlo vyhodnotit. '
              '⇒ Smyčka běží, ⛔ ale nemá co spustit. '
              '⭐ Falešný pocit bezpečí je u appky pro DM1 horší než přiznané '
              '„nehlídám". (Nález majitele 10. 9. 2026.)',
        );
      });

      test('$jazyk — ⭐ pošle člověka k appce senzoru', () {
        // ⭐ POZITIVNÍ půlka: nestačí, že věta nelže — musí říct, KDO tedy
        // bezpečnost v tu chvíli nese. GlucoBite je DOPLNĚK; při chybějících
        // datech je jediná skutečná ochrana nativní appka senzoru.
        final male = _klic(jazyk, 'cgmTooOldAlarmsNote').toLowerCase();
        expect(
          male.contains('senzor') || male.contains('sensor'),
          isTrue,
          reason:
              '⛔ Věta neodkazuje na aplikaci senzoru. ⭐ Když nemáme data, '
              'bezpečnost nese nativní appka (Dexcom / LibreLink) — a text '
              'tam musí člověka poslat, ⛔ ne ho nechat bez instrukce.',
        );
      });

      test('$jazyk — ⭐ přizná, že upozornit NEUMÍME', () {
        // ⭐ Nejdůležitější tvrzení: věta musí obsahovat ZÁPOR o naší
        // schopnosti upozornit. ⛔ Bez něj by mohla znít neutrálně
        // („upozornění jsou nastavená…") a čtenář si domyslí ochranu.
        final male = _klic(jazyk, 'cgmTooOldAlarmsNote').toLowerCase();
        const zapory = [
          'neumíme', 'neumime', 'nevieme', 'cannot', 'can not', "can't",
        ];
        expect(
          zapory.any(male.contains),
          isTrue,
          reason:
              '⛔ Věta nikde nepřiznává, že bez hodnot upozornit NEUMÍME. '
              '⭐ Přiznaná mezera je to jediné, co čtenáři brání spolehnout '
              'se na ochranu, která neexistuje.',
        );
      });
    }

    test('⭐ všechny tři jazyky mají svoji vlastní větu (⛔ žádná kopie)', () {
      // 🪤 Kdyby se do en/sk zkopírovala čeština, test výš by prošel
      // a uživatel by četl cizí jazyk. ⭐ Levná pojistka.
      final vety = {for (final j in jazyky) j: _klic(j, 'cgmTooOldAlarmsNote')};
      expect(
        vety.values.toSet().length,
        3,
        reason: '⛔ Dvě ze tří vět jsou shodné ⇒ někde zůstala kopie: $vety',
      );
    });
  });
}
