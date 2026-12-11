// 💍 POJISTKA: mrtvé spojení s Ourou ⛔ nesmí vypadat jako „✅ Připojeno".
//
// 🔴 NÁLEZ 11. 9. 2026 (revize backlogu proti kódu). Server hlásí mrtvé
// spojení **od 4. 9.**:
//     `backend/routers/oura.py:282`  → `"needs_reconnect": reconnect`
//     `backend/routers/oura.py:284`  → `"connection_state": "needs_reconnect"`
// a jeho vlastní komentář (`:266`) říká: *„jediná náprava je Odpojit →
// Připojit Oura Ring"*.
//
// ⛔ **Mobil to ale VŮBEC NEČETL.** `OuraStatus.fromJson` ten klíč neznal
// a dlaždice v Nastavení mohla nad mrtvým spojením dál ukazovat
// **„✅ Připojeno"** — přičemž z prstýnku ⛔ nechodilo nic.
//
// ⭐⭐ PRAVIDLO: *když server umí říct „je to rozbité", a klient se ho
// nezeptá, ⛔ není to chybějící funkce — je to obrazovka, která uklidňuje
// nad poruchou.* Táž nemoc jako věta o alarmech z 11. 9.
//
// ⚠️ TŘI STAVY, ⛔ NE DVA. `null` (starý backend) ⛔ NESMÍ spadnout na
// `false`: to by znamenalo tvrdit „spojení platí" nad stavem, o kterém
// appka ⛔ nic neví.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/remote/oura_api_client.dart';

void main() {
  group('OuraStatus.needsReconnect — tři stavy', () {
    test('🔴 server řekl `needs_reconnect: true` ⇒ true', () {
      final s = OuraStatus.fromJson({
        'connected': true,
        'needs_reconnect': true,
        'connection_state': 'needs_reconnect',
      });
      expect(s.needsReconnect, isTrue);
      expect(s.connected, isTrue,
          reason: '⭐ `connected` zůstává true — token existuje, ⛔ jen neplatí. '
              'Rozlišení „je nastaveno" × „funguje to" se ⛔ nesmí slít.',);
    });

    test('✅ server řekl `needs_reconnect: false` ⇒ false', () {
      final s = OuraStatus.fromJson({
        'connected': true,
        'needs_reconnect': false,
        'connection_state': 'ok',
      });
      expect(s.needsReconnect, isFalse);
    });

    test('❔ starý backend klíč neposlal ⇒ null, ⛔ NE false', () {
      // 🪤 Tohle je ta past. `json['needs_reconnect'] as bool? ?? false`
      // by vypadalo nevinně a ⛔ tvrdilo by „spojení platí" nad ❔ stavem.
      final s = OuraStatus.fromJson({'connected': true});
      expect(
        s.needsReconnect,
        isNull,
        reason: '⛔ Chybějící údaj se ⛔ NESMÍ číst jako „všechno v pořádku". '
            '⭐ `null` = ❔ nevíme.',
      );
    });

    test('⭐ záloha: když chybí `needs_reconnect`, rozhodne `connection_state`',
        () {
      // Server posílá obě pole. ⭐ Kdyby se někdy rozešla nebo jedno vypadlo,
      // klient se má pořád čeho chytit — ⛔ ale jen když to tam OPRAVDU je.
      expect(
        OuraStatus.fromJson({
          'connected': true,
          'connection_state': 'needs_reconnect',
        }).needsReconnect,
        isTrue,
      );
      expect(
        OuraStatus.fromJson({
          'connected': true,
          'connection_state': 'ok',
        }).needsReconnect,
        isFalse,
      );
    });
  });

  group('dlaždice v Nastavení to musí použít', () {
    // 🪤 Samotné pole v modelu nestačí — nález byl přesně ten, že server
    // údaj posílá a UI ho ⛔ nečte. ⇒ Hlídá se i **spotřeba**, ⛔ ne jen
    // existence.
    late String zdroj;

    setUpAll(() {
      final f = File('lib/presentation/widgets/oura_connection_tile.dart');
      expect(f.existsSync(), isTrue,
          reason: '⛔ Dlaždice nenalezena — `flutter test` se pouští z `mobile/`.',);
      // ⭐ Komentáře pryč: hlídá se KÓD, ⛔ ne to, co je o něm napsáno.
      // (Táž past jako u testu SnackBaru z 11. 9.)
      zdroj = f
          .readAsStringSync()
          .replaceAll(RegExp(r'/\*.*?\*/', dotAll: true), ' ')
          .replaceAll(RegExp(r'//[^\n]*'), ' ');
    });

    test('⛔ dlaždice se na `needsReconnect` opravdu ptá', () {
      expect(
        zdroj.contains('needsReconnect'),
        isTrue,
        reason: '🔴 Dlaždice `needsReconnect` ⛔ nečte ⇒ nad mrtvým spojením '
            'může dál ukazovat „✅ Připojeno". ⭐ Přesně tenhle stav byl '
            'nalezen 11. 9. 2026.',
      );
    });

    test('⭐ a mrtvé spojení má PŘEDNOST — rozhodne se PŘED SpO2', () {
      // 🪤 PRVNÍ VERZE TOHOHLE TESTU MĚŘILA ŠPATNOU VĚC (11. 9. 2026).
      // Porovnávala `indexOf('needsReconnect') < indexOf('spo2Authorized')`,
      // tedy **první výskyt textu** — ⛔ ne pořadí rozhodování. Spadla nad
      // kódem, který byl funkčně správný (deklarace proměnné `spo2` stála
      // nahoře, ale samotné rozhodnutí až za `needsReconnect`).
      // ⭐⭐ Poučení: *test má měřit CHOVÁNÍ, ⛔ ne rozmístění znaků.*
      // ⇒ Hledá se **předčasný návrat**, který ten stav doopravdy ukončí.
      final vzor = RegExp(
        r'needsReconnect\s*==\s*true\s*\)\s*\{\s*return',
        dotAll: true,
      );
      final m = vzor.firstMatch(zdroj);
      expect(
        m,
        isNotNull,
        reason: '⛔ Nenašel se předčasný návrat `if (…needsReconnect == true) '
            '{ return … }`.\n'
            '⭐ Mrtvé spojení musí ten stav **ukončit**, ⛔ ne jen obarvit '
            'odznáček — když nechodí nic, je detail o rozsahu oprávnění matoucí.\n'
            '⚠️ A musí to být `== true`, ⛔ ne `?? false`: `null` (starý '
            'backend) je ❔ nevíme, ⛔ ne porucha.',
      );
      expect(
        m!.start < zdroj.indexOf('spo2Authorized'),
        isTrue,
        reason: '⛔ Na `spo2Authorized` se sahá dřív, než se vyřídí mrtvé spojení.',
      );
    });
  });
}
