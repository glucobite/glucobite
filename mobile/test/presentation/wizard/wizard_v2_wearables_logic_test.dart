// Wizard v2 — krok „Máte hodinky nebo prsten?" (M-08), rozhodnutí CO POSLAT
// (audit F2 2026-09-09: nálezy W-3, N-6, N-3).
//
// 🔴 O co jde: dřív wizard poslal VŠECHNY tři klíče a `pause` („dočasně
// nehlídat", nastavené v hubu) tiše přepsal na `dont_use` — stejná třída chyby
// jako M3-003 (celý blob → reset prahů alarmů). Tady se hlídá pravidlo
// ⭐ „posílej JEN to, co uživatel opravdu změnil" na čisté logice bez
// widgetů, sítě a prefs.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_wearables_logic_test.dart
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/wearables_step.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

const _garmin = 'garmin';
const _oura = 'oura';
const _hc = 'health_connect';
const _keys = <String>[_garmin, _oura, _hc];

Map<String, String> _send({
  required Map<String, String?> baseline,
  required Set<String> checked,
  bool none = false,
  bool touched = true,
  Iterable<String> keys = _keys,
}) =>
    WearablesStepLogic.changesToSend(
      keys: keys,
      baseline: baseline,
      checked: checked,
      none: none,
      touched: touched,
    );

void main() {
  group('W-3 — posílá se jen rozdíl proti výchozímu stavu', () {
    test('bez dotyku se ⛔ neposílá nic (ani při prázdné cache)', () {
      expect(
        _send(baseline: const {}, checked: const {}, touched: false),
        isEmpty,
      );
      // …a ani když je něco předvyplněné zaškrtnuté ze serveru.
      expect(
        _send(
          baseline: const {_garmin: 'use', _oura: 'pause'},
          checked: const {_garmin, _oura},
          touched: false,
        ),
        isEmpty,
      );
    });

    test('nic nezaškrtnuto + bez „Nic z toho" + bez dotyku ⇒ nic', () {
      // „nevyjádřil se" ≠ „nepoužívám" — server rozlišuje null od dont_use.
      expect(
        _send(baseline: const {}, checked: const {}, touched: false),
        isEmpty,
      );
    });

    test('🔴 pause zůstane pause, když s ním uživatel nehne', () {
      // Uživatel má v hubu Oura = pause, Garmin = use; ve wizardu zaškrtne
      // navíc Health Connect. Oura ⛔ nesmí odejít jako dont_use.
      final out = _send(
        baseline: const {_garmin: 'use', _oura: 'pause'},
        checked: const {_garmin, _oura, _hc},
      );
      expect(out, <String, String>{_hc: 'use'});
      expect(out.containsKey(_oura), isFalse);
      expect(out.containsKey(_garmin), isFalse);
    });

    test('pause: odškrtnout a znovu zaškrtnout ⇒ pořád pause ⇒ nic', () {
      // Zaškrtnutý řádek s výchozím pause = „mám ho", ne povýšení na use.
      expect(
        WearablesStepLogic.desiredIntent(
          baseline: WearableIntent.pause,
          checked: true,
          none: false,
        ),
        WearableIntent.pause,
      );
      // 🪤 `keys: [_oura]` je tu ZÁMĚRNĚ (opraveno 2026-09-09). Původně se
      // spoléhalo na výchozí `_keys` (všechny tři) — jenže Garmin a Health
      // Connect mají v tomhle případě výchozí stav `null` a nejsou
      // zaškrtnuté, takže podle pravidla kroku ⭐ SPRÁVNĚ odešly jako
      // `dont_use`. Test tím tvrdil něco jiného, než se jmenoval, a padal na
      // cizích klíčích, ⛔ ne na tom, co měl hlídat.
      // ⇒ Tady se testuje CHOVÁNÍ JEDNOHO ŘÁDKU. „Nezaškrtnuté = nemám" má
      // vlastní test níž („čerstvý uživatel …").
      expect(
        _send(
          baseline: const {_oura: 'pause'},
          checked: const {_oura},
          keys: const [_oura],
        ),
        isEmpty,
      );
    });

    test('pause se přepíše JEN výslovným odškrtnutím', () {
      // 🪤 `keys: [_oura]` — viz komentář o řádek výš.
      expect(
        _send(
          baseline: const {_oura: 'pause'},
          checked: const {},
          keys: const [_oura],
        ),
        <String, String>{_oura: 'dont_use'},
      );
    });

    test('use → odškrtnout → zaškrtnout ⇒ stejné jako výchozí ⇒ nic', () {
      // 🪤 `keys: [_garmin]` — viz komentář výš.
      expect(
        _send(
          baseline: const {_garmin: 'use'},
          checked: const {_garmin},
          keys: const [_garmin],
        ),
        isEmpty,
      );
    });

    test('server už má vše dont_use a uživatel klepne „Nic z toho" ⇒ nic', () {
      expect(
        _send(
          baseline: const {_garmin: 'dont_use', _oura: 'dont_use', _hc: 'dont_use'},
          checked: const {},
          none: true,
        ),
        isEmpty,
      );
    });

    test('„Nic z toho" ⇒ dont_use u všech, kde to ještě není', () {
      final out = _send(
        baseline: const {_garmin: 'use', _oura: 'pause', _hc: 'dont_use'},
        checked: const {},
        none: true,
      );
      expect(out, <String, String>{_garmin: 'dont_use', _oura: 'dont_use'});
    });

    test('čerstvý uživatel (vše null) zaškrtne Garmin ⇒ ostatní dont_use', () {
      // Stávající sémantika kroku: nezaškrtnuté = „nemám" — null → dont_use
      // JE změna, tak se pošle. (Před dotykem se neposílá nic, viz výš.)
      final out = _send(baseline: const {}, checked: const {_garmin});
      expect(out, <String, String>{
        _garmin: 'use',
        _oura: 'dont_use',
        _hc: 'dont_use',
      });
    });

    test('rozdíl jen přes nabízené řádky (iOS bez Health Connect)', () {
      final out = _send(
        baseline: const {},
        checked: const {_garmin},
        keys: const [_garmin, _oura],
      );
      expect(out.containsKey(_hc), isFalse,
          reason: 'na iOS se za uživatele netvrdí „nepoužívám" u HC',);
    });
  });

  group('předvyplnění — co je zaškrtnuté', () {
    test('use i pause ⇒ zaškrtnuto; dont_use i null ⇒ ne', () {
      expect(WearablesStepLogic.isChecked(WearableIntent.use), isTrue);
      expect(WearablesStepLogic.isChecked(WearableIntent.pause), isTrue);
      expect(WearablesStepLogic.isChecked(WearableIntent.dontUse), isFalse);
      expect(WearablesStepLogic.isChecked(null), isFalse);
    });
  });

  group('N-6 — seznam zdrojů ze serveru', () {
    List<DataSource> serverList() => DataSource.listFromResponse(<String, dynamic>{
          'sources': <dynamic>[
            <String, dynamic>{'key': 'oura', 'label': 'Oura Ring', 'intent': 'pause'},
            <String, dynamic>{'key': 'garmin', 'label': 'Garmin', 'intent': null},
            <String, dynamic>{'key': 'health_connect', 'label': 'Health Connect'},
            // Nový wearable, o kterém tahle verze appky neví.
            <String, dynamic>{'key': 'whoop', 'label': 'Whoop'},
            // Duplicita – zahodit.
            <String, dynamic>{'key': 'oura', 'label': 'Oura dup'},
          ],
        });

    test('pořadí, popisky i neznámý zdroj se přebírají ze serveru', () {
      final rows = WearablesStepLogic.rowsFromServer(serverList(), isAndroid: true);
      expect(rows.map((r) => r.key).toList(),
          <String>['oura', 'garmin', 'health_connect', 'whoop'],);
      expect(rows.first.label, 'Oura Ring');
      expect(rows.last.label, 'Whoop');
    });

    test('na iOS se Health Connect nenabízí', () {
      final keys = WearablesStepLogic.rowsFromServer(
        serverList(),
        isAndroid: false,
      ).map((r) => r.key).toList();
      expect(keys, isNot(contains('health_connect')));
      expect(keys, contains('whoop'));
    });

    test('záloha (GET selhal) = jen tři známé klíče, HC jen na Androidu', () {
      expect(
        WearablesStepLogic.fallbackRows(isAndroid: true)
            .map((r) => r.key)
            .toList(),
        <String>['garmin', 'oura', 'health_connect'],
      );
      expect(
        WearablesStepLogic.fallbackRows(isAndroid: false)
            .map((r) => r.key)
            .toList(),
        <String>['garmin', 'oura'],
      );
    });

    test('krok je nepovinný → smí se z něj „Dokončit teď"', () {
      expect(const WearablesStep().optional, isTrue);
    });
  });
}
