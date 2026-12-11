// ⭐ B30.2 fáze 1 (medicínský audit 2026-10, O6; 2. 10. 2026) — 🔬 karta
// „Náběh z tvých dat" v Nastavení → „Aktivní inzulin (pokročilé)".
//
// ⛔ NANEČISTO: karta jen UKAZUJE odhad doby náběhu (vrcholu účinku), který
// server spočítal z čistých korekcí uživatele. Žádné tlačítko „Použít" (to je
// fáze 2 s potvrzením uživatele), nic se neukládá a výpočet dávky ani
// aktivního inzulinu se nemění. Chybějící údaj = „nevím" (DK11), nikdy 0.
//
// Texty jsou tady (cs / sk / en) — karta se vykreslí i bez delegáta
// lokalizací (testy, náhled) ⇒ ⛔ žádné `AppLocalizations.of(context)!`.
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/remote/iob_nabeh_api_client.dart';

/// Řádky textu karty (čistá funkce — testovatelná bez widgetů).
///
/// [odhad] `null` + [chyba] `false` = pro tento inzulin se ještě nepočítalo;
/// [chyba] `true` = odhady se nepodařilo načíst.
List<String> textyNabehu(
  IobNabehOdhad? odhad, {
  required String jazyk,
  bool chyba = false,
}) {
  final en = jazyk == 'en';
  final sk = jazyk == 'sk';
  String t(String cs, String skText, String enText) =>
      en ? enText : (sk ? skText : cs);

  final hlavicka = t(
    '🔬 Náběh z vašich dat (jen pro informaci)',
    '🔬 Nábeh z vašich dát (len pre informáciu)',
    '🔬 Onset from your data (for information only)',
  );
  final paticka = t(
    'Výpočet dávky ani aktivního inzulinu se tím nemění.',
    'Výpočet dávky ani aktívneho inzulínu sa tým nemení.',
    'This does not change the dose or active insulin calculation.',
  );
  if (chyba) {
    return <String>[
      hlavicka,
      t(
        'Odhad se teď nepodařilo načíst — nevím.',
        'Odhad sa teraz nepodarilo načítať — neviem.',
        'Could not load the estimate right now — unknown.',
      ),
      paticka,
    ];
  }
  final o = odhad;
  if (o == null) {
    return <String>[
      hlavicka,
      t(
        'Pro tento inzulin se odhad zatím nepočítal.',
        'Pre tento inzulín sa odhad zatiaľ nepočítal.',
        'No estimate has been calculated for this insulin yet.',
      ),
      paticka,
    ];
  }
  final radky = <String>[hlavicka];
  switch (o.stav) {
    case 'malo_dat':
      radky.add(
        t(
          'Zatím nevím: ${o.nKorekci} čistých korekcí z ${o.nDni} dní '
              '(potřeba aspoň ${o.minKorekci} z ${o.minDni} různých dní).',
          'Zatiaľ neviem: ${o.nKorekci} čistých korekcií z ${o.nDni} dní '
              '(treba aspoň ${o.minKorekci} z ${o.minDni} rôznych dní).',
          'Not known yet: ${o.nKorekci} clean corrections from ${o.nDni} days '
              '(at least ${o.minKorekci} from ${o.minDni} different days needed).',
        ),
      );
    case 'nevim':
      radky.add(
        t(
          'Z ${o.nKorekci} korekcí se náběh spolehlivě určit nedá — nevím.',
          'Z ${o.nKorekci} korekcií sa nábeh spoľahlivo určiť nedá — neviem.',
          'The onset cannot be determined reliably from ${o.nKorekci} '
              'corrections — unknown.',
        ),
      );
    default:
      final fit = o.nabehFitMin;
      final od = o.intervalOdMin;
      final ddo = o.intervalDoMin;
      if (fit == null) {
        radky.add(t('Nevím.', 'Neviem.', 'Unknown.'));
        break;
      }
      final interval = (od != null && ddo != null)
          ? t(
              ' (95 %: $od–$ddo min)',
              ' (95 %: $od–$ddo min)',
              ' (95%: $od–$ddo min)',
            )
          : '';
      radky.add(
        t(
          'Z vašich ${o.nKorekci} korekcí (${o.nDni} dní) vychází vrchol účinku '
              '~$fit min$interval. Appka teď počítá s ${o.peakAktualniMin} min.',
          'Z vašich ${o.nKorekci} korekcií (${o.nDni} dní) vychádza vrchol '
              'účinku ~$fit min$interval. Appka teraz počíta s '
              '${o.peakAktualniMin} min.',
          'Your ${o.nKorekci} corrections (${o.nDni} days) suggest peak action '
              'at ~$fit min$interval. The app currently uses '
              '${o.peakAktualniMin} min.',
        ),
      );
      final navrh = o.navrhMin;
      if (o.stav == 'navrh' && navrh != null) {
        radky.add(
          t(
            'Podle pravidel by se později nabídlo $navrh min '
                '(o nejvýš 10 min za 4 týdny) — zatím se nic nemění.',
            'Podľa pravidiel by sa neskôr ponúklo $navrh min '
                '(o najviac 10 min za 4 týždne) — zatiaľ sa nič nemení.',
            'Under the rules, $navrh min would be offered later '
                '(at most 10 min per 4 weeks) — nothing changes for now.',
          ),
        );
      } else {
        radky.add(
          t(
            'Odhad nesvědčí pro změnu.',
            'Odhad nesvedčí pre zmenu.',
            'The estimate does not suggest a change.',
          ),
        );
      }
      if (o.rucniNastaveni) {
        radky.add(
          t(
            'Hodnoty jste si nastavili sami — appka je nikdy nepřepíše.',
            'Hodnoty ste si nastavili sami — appka ich nikdy neprepíše.',
            'You set these values yourself — the app will never overwrite them.',
          ),
        );
      }
  }
  final kdy = o.spocitano;
  if (kdy != null) {
    radky.add(
      t(
        'Spočítáno ${kdy.day}. ${kdy.month}. ${kdy.year}.',
        'Vypočítané ${kdy.day}. ${kdy.month}. ${kdy.year}.',
        'Calculated ${kdy.year}-${kdy.month.toString().padLeft(2, '0')}-'
            '${kdy.day.toString().padLeft(2, '0')}.',
      ),
    );
  }
  radky.add(paticka);
  return radky;
}

/// 🔬 Karta s odhadem náběhu (jen zobrazení, žádná akce).
class IobNabehKarta extends StatelessWidget {
  const IobNabehKarta({super.key, required this.odhad, this.chyba = false});

  static const Key kartaKey = Key('b30_2_nabeh_karta');

  final IobNabehOdhad? odhad;
  final bool chyba;

  @override
  Widget build(BuildContext context) {
    final jazyk =
        Localizations.maybeLocaleOf(context)?.languageCode ?? 'cs';
    final radky = textyNabehu(odhad, jazyk: jazyk, chyba: chyba);
    return Container(
      key: kartaKey,
      margin: const EdgeInsets.only(top: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: context.gb.infoTint,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: context.gb.info),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (var i = 0; i < radky.length; i++)
            Padding(
              padding: EdgeInsets.only(top: i == 0 ? 0 : 4),
              child: Text(
                radky[i],
                style: DT.font(
                  fontSize: i == 0 ? 14 : 13,
                  fontWeight: i == 0 ? FontWeight.w600 : FontWeight.w400,
                  color: i == radky.length - 1 ? context.gb.text3 : context.gb.text,
                ),
              ),
            ),
        ],
      ),
    );
  }
}
