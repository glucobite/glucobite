// 🌐 Z6 (web 24. 11. 2026, majitel „ano, udělej bod 3“): věta „V telefonu není
// přihlášený žádný senzor…“ (pruh na Přehledu + notifikace 41) přešla z kódu
// do ARB (cs / en / sk).
//
// ⛔ Česká znění se NESMÍ změnit ani o znak — web je cituje doslova a pruh
// podle začátku věty volí barvu (žlutá = informace, červená = alarmy neběží).
// Dnes spadne (klíče z6… neexistují) → po přesunu projde.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/cgm_bez_senzoru.dart';
import 'package:mobile/l10n/app_localizations.dart';

// Doslova dřívější natvrdo napsané texty (cgm_bez_senzoru.dart do 24. 11.).
const _pruhInfoCs =
    'V telefonu není přihlášený žádný senzor (Libre ani Dexcom) — hodnoty '
    'chodí jen ze serveru se zpožděním a alarmy se počítají z nich. '
    'Pro hodnoty v reálném čase se přihlaste: Menu → Senzor';
const _pruhPoplachCs = 'Není přihlášený žádný senzor (Libre ani Dexcom) — nefungují '
    'hodnoty v reálném čase ani alarmy. Přihlaste se: '
    'Menu → Senzor';
const _notifInfoCs = '$_pruhInfoCs.';
const _notifPoplachCs = 'Není přihlášený žádný senzor (Libre ani Dexcom) — nefungují '
    'hodnoty v reálném čase ani alarmy. '
    'Přihlaste se: Menu → Senzor.';

void main() {
  test('čeština beze změny (výchozí i s českým l10n)', () async {
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    for (final l in [null, cs]) {
      expect(
        textPruhuBezSenzoru(zdroje: 'Libre ani Dexcom', nedavnaData: true, l10n: l),
        _pruhInfoCs,
      );
      expect(
        textPruhuBezSenzoru(zdroje: 'Libre ani Dexcom', nedavnaData: false, l10n: l),
        _pruhPoplachCs,
      );
      expect(textNotifikaceBezSenzoru(nedavnaData: true, l10n: l), _notifInfoCs);
      expect(textNotifikaceBezSenzoru(nedavnaData: false, l10n: l), _notifPoplachCs);
      expect(
        spojZdrojeDoVety(const ['Libre', 'Dexcom', 'Syai'], l10n: l),
        'Libre, Dexcom ani Syai',
      );
    }
  });

  test('angličtina a slovenština: vlastní věta, žlutý pruh se pozná', () async {
    for (final jazyk in ['en', 'sk']) {
      final l = await AppLocalizations.delegate.load(Locale(jazyk));
      final zdroje = spojZdrojeDoVety(const ['Libre', 'Dexcom'], l10n: l);
      final info = textPruhuBezSenzoru(zdroje: zdroje, nedavnaData: true, l10n: l);
      final poplach =
          textPruhuBezSenzoru(zdroje: zdroje, nedavnaData: false, l10n: l);
      expect(info, isNot(contains('V telefonu není')), reason: jazyk);
      expect(info, contains('Libre'), reason: jazyk);
      expect(jePruhBezSenzoruInformativni(info), isTrue, reason: jazyk);
      expect(jePruhBezSenzoruInformativni(poplach), isFalse, reason: jazyk);
    }
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    expect(spojZdrojeDoVety(const ['Libre', 'Dexcom'], l10n: en), 'Libre or Dexcom');
  });

  test('česká informativní věta dál žlutá, poplašná dál červená', () {
    expect(jePruhBezSenzoruInformativni(_pruhInfoCs), isTrue);
    expect(jePruhBezSenzoruInformativni(_pruhPoplachCs), isFalse);
  });
}
