// ⚖️🔴 POTVRZENÍ SDÍLENÍ — ⛔ odkaz ven nesmí vzniknout bez dokladu.
//
// ═══════════════════════════════════════════════════════════════════════════
// 🔴 PROČ TENHLE SOUBOR VZNIKL
// ═══════════════════════════════════════════════════════════════════════════
//
// Export reportu neměl do 18. 9. 2026 **ani jeden test** — přestože
// `buildGenerateBodyForDecision`, `shouldAskAboutUnusedSources` a
// `parseUnusedSourcesResponse` byly napsané jako čistě testovatelné funkce.
// ⭐⭐ *Testovatelná funkce, kterou nikdo netestuje, je jen dobře napsaná
// funkce.*
//
// A zrovna tudy teď vede **jediné místo v GlucoBite, kde vzniká cesta
// k datům VEN** — veřejný odkaz, který otevře kdokoli, kdo ho dostane.
//
// ═══════════════════════════════════════════════════════════════════════════
// ⚖️ CO SE ZMĚNILO (backend 1.20.0, APK 1.9.1+16)
// ═══════════════════════════════════════════════════════════════════════════
//
// Vydání odkazu bylo za TRVALÝM souhlasem `report_sharing`. Majitel rozhodl,
// že se potvrzuje **pokaždé znovu** ⇒ účel ze serveru zmizel a nahradilo ho
// pole `sharing_acknowledged` v těle požadavku.
//
// ⚠️ Server chybějící pole ⛔ neodmítne (kvůli starším APK) — zapíše na token
// ❔ NULL. ⇒ Kdyby ho appka neposílala, odkaz by vznikl **bez dokladu**.
// ⭐⭐ *Potvrzení, po kterém nezůstane stopa, ⛔ není potvrzení.*
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/presentation/widgets/export_unused_sources_dialog.dart';

UnusedSourceWithData _zdroj(String key) => UnusedSourceWithData(
      key: key,
      label: key,
      intent: 'dont_use',
      daysWithData: 3,
    );

void main() {
  group('tělo požadavku na vytvoření odkazu', () {
    test('potvrzení jde ven i když se nic nevynechává', () {
      // 🔴 TOHLE JE TA ZMĚNA. Dřív se při „Zahrnout" neposílalo tělo vůbec
      // (`null`) ⇒ odkaz by dnes vznikl bez dokladu o potvrzení.
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.include,
        const [],
        acknowledged: true,
      );
      expect(body['sharing_acknowledged'], isTrue);
      expect(
        body.containsKey('exclude_sources'),
        isFalse,
        reason: '⛔ Nic se nevynechává ⇒ klíč tam nemá co dělat.',
      );
    });

    test('vynechání i potvrzení jdou ven společně', () {
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.exclude,
        [_zdroj('garmin'), _zdroj('oura')],
        acknowledged: true,
      );
      expect(body['sharing_acknowledged'], isTrue);
      expect(body['exclude_sources'], <String>['garmin', 'oura']);
    });

    test('⛔ nepotvrzeno se pošle jako false, ⛔ ne jako chybějící pole', () {
      // ⭐ Rozdíl je zásadní: `false` server ODMÍTNE (422, token nevznikne),
      // chybějící pole vezme jako ❔ *nevíme* a odkaz VYTVOŘÍ.
      // ⇒ Kdyby appka místo `false` pole vynechala, odmítnutí by se tiše
      // změnilo v souhlas.
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.include,
        const [],
        acknowledged: false,
      );
      expect(body.containsKey('sharing_acknowledged'), isTrue);
      expect(body['sharing_acknowledged'], isFalse);
    });

    test('⛔ zrušený dialog nevyrobí vynechání z nepozornosti', () {
      // ⚠️ `cancelled` sem nemá dorazit (volající má export nespustit).
      // ⭐ Kdyby přece, ⛔ NESMÍ z toho vzniknout `exclude_sources`.
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.cancelled,
        [_zdroj('garmin')],
        acknowledged: true,
      );
      expect(body.containsKey('exclude_sources'), isFalse);
    });

    test('prázdný seznam při „Vynechat" nevyrobí prázdné pole', () {
      // 🪤 `{"exclude_sources": []}` by server dostal jako „nic nevynechávej",
      // ⛔ ale v repu by to vypadalo jako vědomá volba. ⭐ Raději klíč vůbec.
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.exclude,
        const [],
        acknowledged: true,
      );
      expect(body.containsKey('exclude_sources'), isFalse);
      expect(body['sharing_acknowledged'], isTrue);
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // ⏱️ PLATNOST ODKAZU — ⛔ NIKDY natvrdo
  // ═════════════════════════════════════════════════════════════════════════
  //
  // 🔴 NÁLEZ 19. 9. 2026 (majitel, screenshot z telefonu): v dialogu po
  // vygenerování stálo natvrdo **„Platnost 7 dni"**. Server ale zkrátil TTL
  // veřejného odkazu ze 168 h na **48 h** už při červencovém auditu
  // (AUD7-005). ⇒ Appka **měsíce tvrdila 7 dní** u odkazu, který umřel za dva.
  //
  // 🪤 A nejhorší na tom: nový text v předexportním dialogu psal 48 h, takže
  // si **jedna obrazovka odporovala sama se sebou**.
  //
  // ⭐⭐ *Číslo, které někde žije podruhé, se dřív nebo později rozejde.*
  group('platnost odkazu se bere ZE SERVERU', () {
    test('⛔ v kódu není natvrdo žádný počet dní ani hodin', () {
      final zdroj = File(
        'lib/presentation/pages/export/export_page.dart',
      ).readAsStringSync();
      // ⭐ Hledá se v KÓDU, ⛔ ne v komentářích — ty o nálezu mluvit musí.
      final kod = zdroj
          .split('\n')
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');
      for (final lez in ['Platnost 7 dni', 'Platnost 7 dní', 'Platí 48 hodin']) {
        expect(
          kod.contains(lez),
          isFalse,
          reason: '🔴 „$lez" je natvrdo v kódu. ⛔ Platnost určuje SERVER '
              '(`expires_at`), ⭐ appka ji jen zobrazuje.',
        );
      }
      expect(
        kod.contains('expires_at'),
        isTrue,
        reason: '⛔ Appka vůbec nečte `expires_at` ⇒ platnost si zase '
            'vymýšlí.',
      );
    });

    test('⭐ slib o zneplatnění má KRYTÍ v kódu', () {
      // 🔴🔴 Do 19. 9. 2026 text slíbil „zneplatnit v seznamu vydaných
      // odkazů" a ⛔ ten seznam v appce NEBYL. Dneska je — a tenhle test
      // hlídá, že věta a obrazovka ⛔ nikdy nezmizí jedna bez druhé.
      //
      // ⭐⭐ *Věta, kterou kód neumí splnit, je lež — a v potvrzení úkonu
      // je to horší než mlčení.*
      //
      // 🪤 ⛔ Netestuje se přesné znění (to se přepisuje). Testuje se
      // **implikace**: slibuješ zrušení ⇒ musí existovat cesta, jak ho
      // provést. Proto se měří na SLOVESE, ⛔ ne na formulaci.
      final zdroj = File(
        'lib/presentation/pages/export/export_page.dart',
      ).readAsStringSync();
      final kod = zdroj
          .split('\n')
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');

      final slibuje = kod.contains('Zrušit ho můžete') ||
          kod.contains('Vydané odkazy');
      if (!slibuje) return; // ⭐ Nic neslibuje ⇒ ⛔ není co krýt.

      expect(
        kod.contains('VydaneOdkazyPage'),
        isTrue,
        reason: '🔴 Potvrzení slibuje zrušení odkazu, ale export_page ⛔ nikam '
            'na `VydaneOdkazyPage` nevede. ⭐ Buď slib vyhoď, nebo vrať cestu.',
      );
      expect(
        kod.contains('export_vydane_odkazy_tile'),
        isTrue,
        reason: '🔴 Vstup do seznamu zmizel z obrazovky ⇒ slib v potvrzení '
            'je zase nesplnitelný.',
      );
    });

    test('⭐ obrazovka seznamu opravdu umí zneplatnit', () {
      // 🪤 Slib kryje cesta — ale cesta musí ⭐ **něco dělat**. Kdyby
      // `zneplatni()` přestalo volat revoke, obrazovka by vypadala stejně
      // a ⛔ mlčky by nic nezrušila. *Tiché selhání je horší než chyba.*
      final repo = File(
        'lib/data/repositories/vydane_odkazy_repository.dart',
      ).readAsStringSync();
      expect(repo.contains('/revoke'), isTrue,
          reason: '🔴 `zneplatni()` ⛔ nevolá revoke endpoint.',);

      final obrazovka = File(
        'lib/presentation/pages/export/vydane_odkazy_page.dart',
      ).readAsStringSync();
      expect(obrazovka.contains('_repo.zneplatni('), isTrue,
          reason: '🔴 Tlačítko „Zneplatnit" ⛔ nevolá repozitář.',);
    });

    test('⭐ URL se ukládá hned po vytvoření — jinak ji už nikdo nedostane', () {
      // 🔒 Server drží token jen jako SHA-256 otisk ⇒ plaintext odkaz vidí
      // appka ⭐ JEDINKRÁT. Kdyby tenhle zápis vypadl, seznam by šel
      // načíst, ale ⛔ „Sdílet" by nešlo nikdy u ničeho.
      final zdroj = File(
        'lib/presentation/pages/export/export_page.dart',
      ).readAsStringSync();
      final kod = zdroj
          .split('\n')
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');
      expect(kod.contains('zapamatujUrl('), isTrue,
          reason: '🔴 Po `POST /export/generate` se URL ⛔ neukládá. '
              'Server ji ⛔ znovu ukázat NEUMÍ.',);
    });
  });

  group('kdy se appka vůbec ptá na nepoužívané zdroje', () {
    test('prázdný seznam ⇒ ⛔ žádný dialog', () {
      // ⭐ Nejdůležitější větev: koho se to netýká, ⛔ nesmí poznat,
      // že tahle funkce existuje.
      expect(shouldAskAboutUnusedSources(const []), isFalse);
    });

    test('neprázdný seznam ⇒ zeptat se', () {
      expect(shouldAskAboutUnusedSources([_zdroj('garmin')]), isTrue);
    });
  });
}
