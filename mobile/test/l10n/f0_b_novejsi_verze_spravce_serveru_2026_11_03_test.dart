// ⭐ F0 skupina B (3. 11. 2026) — věta „novější verze“ bez jména majitele.
//
// Majitel 3. 11. 2026: B „ano“ — text `aboutNewerVersionAvailable` jmenoval
// majitele jako toho, kdo vydává APK ⇒ „Zeptejte se správce svého serveru …“
// (cs; en / sk obdobně, vykání). ⛔ Texty alarmů beze změny.
// ℹ️ Řádek v O aplikaci od B7 (27. 10. 2026) ukazuje `vsNovejsiVerzeSpravce`
// (už bez jména); tenhle klíč se v UI nepoužívá, ale ARB i vygenerované
// soubory jdou do veřejného repa ⇒ jméno ven nesmí ani tak.
//
// „Dnes padá“: všech 7 souborů l10n nese jméno majitele (otisk) a věta je
// stará. Po opravě projde. ⛔ Hodnota jména v testu není (otisky, F0 A).
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';

import '../_otisky_majitele.dart' as om;

/// GENERALKA-1 (19. 11. 2026), stejně jako K7-34 v backendu
/// (`test_f0_strazni_testy_otisky_2026_11_03.py`): veřejný klon nemá
/// `docs/BACKLOG.md` ani nástroj exportu ⇒ tam se ověří OPAK (sůl opravdu
/// chybí, pomocník je ve veřejném režimu a nic nenajde). V soukromém repu
/// beze změny: sůl MUSÍ být (`master`), jinak test padá. ⛔ Nic se nepřeskakuje.
final bool _verejnyKlon =
    !File('../docs/BACKLOG.md').existsSync() && // export-t28: ok
        !File('../tools/export/export.py').existsSync(); // export-t28: ok

void main() {
  test('b_veta_novejsi_verze_odkazuje_na_spravce_serveru_2026_11_03', () {
    expect(
      lookupAppLocalizations(const Locale('cs')).aboutNewerVersionAvailable,
      'Je k dispozici novější verze. Zeptejte se správce svého serveru na nové APK.',
    );
    expect(
      lookupAppLocalizations(const Locale('en')).aboutNewerVersionAvailable,
      'A newer version is available. Ask your server administrator for the new APK.',
    );
    expect(
      lookupAppLocalizations(const Locale('sk')).aboutNewerVersionAvailable,
      'Je k dispozícii novšia verzia. Opýtajte sa správcu svojho servera na novú APK.',
    );
  });

  test('b_jmeno_majitele_nikde_v_l10n_2026_11_03', () {
    final soubory = Directory('lib/l10n')
        .listSync()
        .whereType<File>()
        .where((f) => f.path.endsWith('.arb') || f.path.endsWith('.dart'))
        .toList();
    expect(soubory.length, greaterThanOrEqualTo(7));
    if (_verejnyKlon) {
      expect(
        File('../tools/export/otisky-majitele-sul.txt').existsSync(), // export-t28: ok
        isFalse,
        reason: '⛔ sůl otisků ve veřejném repu',
      );
      expect(om.rezim(), 'verejne');
    } else {
      expect(om.rezim(), 'master', reason: 'soukromé repo musí mít sůl otisků');
    }
    for (final f in soubory) {
      final nalezene = om.najdi(f.readAsStringSync(), {om.jmeno, om.prijmeni});
      expect(nalezene, isEmpty, reason: '${f.path}: ${om.popis(nalezene)}');
    }
  });

  test('b_viditelny_radek_dal_bez_jmena_2026_11_03', () {
    final tile =
        File('lib/presentation/widgets/newer_version_tile.dart').readAsStringSync();
    expect(tile, contains('l10n.vsNovejsiVerzeSpravce'));
  });

  test('a_pomocnik_otisku_najde_podvrzenou_hodnotu_2026_11_03', () {
    if (_verejnyKlon) {
      // Veřejný klon: bez soli pomocník nic neotiskne ani nenajde (opak
      // masteru); dělení na kousky platí stejně.
      expect(om.otisk('Podvrzeny-Server.Example.TEST'), isNull);
      expect(
        om.najdi("url = 'https://podvrzeny-server.example.test:8443/x'",
            {om.jmeno, om.prijmeni},),
        isEmpty,
      );
      expect(om.kousky('a.b.c'), containsAll(<String>['a', 'a.b', 'b.c', 'c']));
      return;
    }
    // Mutace bez skutečné hodnoty (shoda s Python pomocníkem hlídá backend).
    final o = om.otisk('Podvrzeny-Server.Example.TEST')!;
    expect(om.najdi("url = 'https://podvrzeny-server.example.test:8443/x'", {o}),
        {o},);
    expect(om.najdi('https://jiny.example.test', {o}), isEmpty);
    expect(om.kousky('a.b.c'), containsAll(<String>['a', 'a.b', 'b.c', 'c']));
  });
}
