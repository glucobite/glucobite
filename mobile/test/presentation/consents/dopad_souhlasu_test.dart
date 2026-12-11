// ⚖️🔴 KDYŽ ŘEKNU NE, MUSÍ MI APPKA ŘÍCT PRAVDU.
//
// ═══════════════════════════════════════════════════════════════════════════
// 🔴 NÁLEZ Z 19. 9. 2026
// ═══════════════════════════════════════════════════════════════════════════
//
// Audit chování při odmítnutí souhlasu našel tři díry najednou:
//
// 1. 🔴 **Appka neuměla rozlišit „nedat" od „odvolat".** Znala jedinou větu
//    *„Odvolat a zastavit sběr"* — té ale rozumí ⛔ jen ten, kdo souhlas už
//    dal. Kdo ho nikdy nedal, ⛔ nemá co odvolávat.
// 2. 🔴 **Pět ze šesti přepínačů se vypínalo TIŠE.** Dialog se ukázal jen
//    u senzorů, protože ho vyvolávalo až 409 ze serveru.
// 3. 🔴🔴 **Chybějící souhlas se tvářil jako vypršené přihlášení.**
//    403 `consent_required:<účel>` spadlo do společné větve s 401 ⇒
//    *„Přihlášení vypršelo. Přihlaste se prosím znovu."*
//    ⇒ Člověk se odhlásí, přihlásí — a je to **pořád stejné**.
//
// ⭐⭐ *Hláška, která pošle člověka špatným směrem, je horší než žádná.*
//
// ⚠️ Díra 3 by se projevila **až v den, kdy se zapne `CONSENT_ENFORCED`** —
// a vypadala by jako porucha přihlášení, ⛔ ne jako chybějící souhlas.
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/presentation/pages/consents/dopad_souhlasu.dart';

/// ⭐ Účely tak, jak je zná server (`backend/models/consent_purpose.py`).
/// ⛔ Opsané schválně: kdyby se seznamy rozešly, ⭐ má to spadnout TADY,
/// ⛔ ne v appce u uživatele.
const _ucelyNaSeveru = <String>[
  'care_analytics',
  'model_training',
  'labs_docs_processing',
  'third_party_integrations',
  'crash_reports',
  'analytics_diagnostics',
];

/// 🔴 Účel s bezpečnostním dopadem. ⛔ U něj se ⛔ NESMÍ prosit.
const _ucelSenzory = 'third_party_integrations';

DioException _chyba403(dynamic telo) => DioException(
      requestOptions: RequestOptions(path: '/api/v1/glucose/readings/'),
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/glucose/readings/'),
        statusCode: 403,
        data: telo,
      ),
      type: DioExceptionType.badResponse,
    );

void main() {
  // ═════════════════════════════════════════════════════════════════════════
  // A — ⭐ KAŽDÝ ÚČEL MÁ POPSANÝ DOPAD (pozitivní detekce)
  // ═════════════════════════════════════════════════════════════════════════

  group('dopad je popsaný u každého účelu', () {
    test('žádný účel ze serveru nechybí', () {
      final chybi =
          _ucelyNaSeveru.where((u) => dopadPro(u) == null).toList();
      expect(
        chybi,
        isEmpty,
        reason: '⛔ Tyhle účely nemají popsaný dopad: $chybi. ⇒ Uživatel by '
            'u nich vypínal něco, o čem mu appka neřekne ani slovo. '
            'Doplň do `dopad_souhlasu.dart`.',
      );
    });

    test('⛔ appka nepopisuje účel, který server nezná', () {
      // 🪤 Obrácená strana téhož: text pro neexistující účel je mrtvý a
      // ⭐ nikdo by si toho nevšiml.
      final navic = kDopadySouhlasu.keys
          .where((u) => !_ucelyNaSeveru.contains(u))
          .toList();
      expect(navic, isEmpty, reason: '⛔ Účely, které server nezná: $navic');
    });

    test('⛔ žádný text není prázdný ani odbytý', () {
      for (final u in _ucelyNaSeveru) {
        final d = dopadPro(u)!;
        expect(d.bezSouhlasu.trim().length, greaterThan(60), reason: u);
        expect(d.priOdvolani.trim().length, greaterThan(60), reason: u);
        expect(d.nadpisOdvolani.trim(), isNotEmpty, reason: u);
      }
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // B — 🔴 „NEDAT" A „ODVOLAT" JSOU DVĚ RŮZNÉ VĚTY
  // ═════════════════════════════════════════════════════════════════════════

  group('nedat ≠ odvolat', () {
    test('⛔ nejsou to dvě kopie téhož textu', () {
      for (final u in _ucelyNaSeveru) {
        final d = dopadPro(u)!;
        expect(
          d.bezSouhlasu,
          isNot(equals(d.priOdvolani)),
          reason: '⛔ `$u` má u „nedat" i „odvolat" doslova týž text ⇒ '
              'jedna ze dvou situací je popsaná špatně.',
        );
      }
    });

    test('⛔ text pro „nemám zapnuto" nemluví o odvolání', () {
      // 🔴 JÁDRO NÁLEZU 1: kdo souhlas nikdy nedal, ⛔ nemá co odvolávat.
      // Slovo „odvoláním" mu tvrdí, že něco ruší — ⭐ přitom jen nezačíná.
      for (final u in _ucelyNaSeveru) {
        final text = dopadPro(u)!.bezSouhlasu.toLowerCase();
        for (final zakazane in ['odvolán', 'odvolat', 'zrušíte', 'přijdete o']) {
          expect(
            text.contains(zakazane),
            isFalse,
            reason: '⛔ `$u` má v textu pro VYPNUTÝ stav slovo „$zakazane". '
                '⭐ Ten člověk o nic nepřišel — jen to zatím nezapnul.',
          );
        }
      }
    });

    test('⭐ text pro odvolání mluví o změně, ⛔ ne o stavu', () {
      for (final u in _ucelyNaSeveru) {
        final text = dopadPro(u)!.priOdvolani.toLowerCase();
        expect(
          text.contains('odvolán'),
          isTrue,
          reason: '⛔ `$u` v dialogu odvolání vůbec neříká, že jde o odvolání.',
        );
      }
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // C — ⚖️ HRANICE: ⛔ žádný nátlak, ⛔ žádný rozpor s právním textem
  // ═════════════════════════════════════════════════════════════════════════

  group('svobodný souhlas', () {
    test('🔴 u senzorů se ⛔ NEPROSÍ', () {
      // ⚖️ Senzory jsou jediný účel s bezpečnostním dopadem (alarmy).
      // Prosba „budeme rádi" by u něj byla nátlak na bezpečnostní volbu —
      // a souhlas podmíněný ztrátou bezpečnostní funkce nemusí být
      // svobodně udělený (GDPR čl. 7 odst. 4).
      final d = dopadPro(_ucelSenzory)!;
      expect(d.prosba, isNull,
          reason: '🔴 U senzorů ⛔ nesmí být prosba — je to nátlak na '
              'bezpečnostní rozhodnutí.',);
      expect(d.doporucujeme, isFalse);
    });

    test('🔴 u tréninku modelů se ⛔ netvrdí ztráta funkce', () {
      // ⚠️ Serverový PRÁVNÍ text říká doslova: „Odvoláním nezískáte ani
      // neztratíte žádnou funkci aplikace." ⇒ Kdyby appka tvrdila opak,
      // odporovala by tomu, na co člověk kývá. ⛔ To je u souhlasu ta
      // nejhorší možná vada.
      final d = dopadPro('model_training')!;
      final vse = '${d.bezSouhlasu} ${d.priOdvolani}'.toLowerCase();
      expect(
        vse.contains('neztrácíte') || vse.contains('nic nechybí'),
        isTrue,
        reason: '⛔ Chybí věta, že se žádná funkce neztrácí ⇒ appka by si '
            'odporovala s právním textem na serveru.',
      );
      expect(d.prosba, isNotNull,
          reason: '⭐ Tady prosba PATŘÍ — člověk pomáhá ostatním.',);
    });

    test('⛔ nikde se nestraší a nepodmiňuje', () {
      for (final u in _ucelyNaSeveru) {
        final d = dopadPro(u)!;
        final vse = '${d.bezSouhlasu} ${d.priOdvolani} ${d.prosba ?? ""}'
            .toLowerCase();
        for (final zakazane in [
          'musíte souhlasit',
          'jinak nemůžete aplikaci',
          'bez souhlasu aplikaci nepoužijete',
        ]) {
          expect(vse.contains(zakazane), isFalse,
              reason: '⛔ `$u` podmiňuje používání appky souhlasem.',);
        }
      }
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // D — 🔴🔴 CHYBĚJÍCÍ SOUHLAS ⛔ NENÍ VYPRŠENÉ PŘIHLÁŠENÍ
  // ═════════════════════════════════════════════════════════════════════════

  group('403 consent_required', () {
    test('⛔ NEŘEKNE „přihlaste se znovu"', () {
      // 🔴 TENHLE TEST JE JÁDRO NÁLEZU 3.
      final hlaska = describeApiError(
        _chyba403(<String, dynamic>{'detail': 'consent_required:care_analytics'}),
        fallback: 'Nepovedlo se.',
      );
      expect(
        hlaska.toLowerCase().contains('přihlas'),
        isFalse,
        reason: '🔴 Chybějící souhlas se tváří jako vypršené přihlášení ⇒ '
            'člověk se odhlásí, přihlásí a nic se nezmění.',
      );
    });

    test('⭐ řekne PROČ, CO to odemkne a KAM jít', () {
      final hlaska = describeApiError(
        _chyba403(<String, dynamic>{'detail': 'consent_required:care_analytics'}),
        fallback: 'Nepovedlo se.',
      );
      expect(hlaska.toLowerCase(), contains('souhlas'));
      expect(hlaska, contains('Analýza dat pro vaši péči'));
      expect(hlaska, contains('Nastavení'),
          reason: '⛔ Bez cesty k nápravě je to jen konstatování.',);
    });

    test('pozná účel v obou tvarech těla, které backend posílá', () {
      for (final telo in <dynamic>[
        <String, dynamic>{'detail': 'consent_required:model_training'},
        <String, dynamic>{'message': 'consent_required:model_training'},
        <String, dynamic>{
          'detail': <String, dynamic>{'code': 'consent_required:model_training'},
        },
        'consent_required:model_training',
      ]) {
        expect(consentRequiredPurpose(_chyba403(telo)), 'model_training',
            reason: '⛔ Tvar $telo se nepoznal.',);
      }
    });

    test('⛔ obyčejné 403 zůstane „přihlaste se znovu"', () {
      // 🪤 POJISTKA POD TESTEM VÝŠ: kdyby se nově KAŽDÉ 403 hlásilo jako
      // chybějící souhlas, rozbila by se hláška o vypršené relaci.
      //
      // ⚠️ Tělo je schválně BEZ čitelné hlášky. Kdyby v něm bylo třeba
      // `detail: "Not authenticated"`, vzal by ho `serverMessageFrom` a
      // vrátil ho doslova — ⭐ tohle je existující chování a ⛔ netestuje se
      // tu. Měří se ⛔ jen to, že se 403 nespolklo do souhlasové větve.
      final hlaska = describeApiError(
        _chyba403(<String, dynamic>{}),
        fallback: 'Nepovedlo se.',
      );
      expect(hlaska.toLowerCase(), contains('přihlas'));
    });

    test('⛔ neznámý účel: ⛔ nevymýšlí název, ⭐ ale cestu řekne', () {
      final hlaska = describeApiError(
        _chyba403(<String, dynamic>{'detail': 'consent_required:ucel_z_budoucna'}),
        fallback: 'Nepovedlo se.',
      );
      expect(hlaska, isNot(contains('ucel_z_budoucna')));
      expect(hlaska, contains('Nastavení'));
    });
  });
}
