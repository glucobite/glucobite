// 🔌 SYAI (vlna Syai, S1, 27. 10. 2026): ověření odesílatele = JEN VAROVÁNÍ.
//
// Rozhodnutí majitele 25. 10. 2026: hodnota ze Syai se BERE VŽDY; nesoulad
// (cizí odesílatel, chybějící / jiný podpis appky Syai, nevěrohodný rytmus)
// ⇒ jen pruh v appce + jedna notifikace při změně stavu, nejvýš 1× / 24 h.
//
// „Dnes spadne → po opravě projde": před S1 `syai_varovani.dart` neexistoval.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_varovani.dart';

final DateTime ted = DateTime(2026, 10, 27, 3, 0);
const String podpisSyai = 'ab12cd';

SyaiPolozka mereni({
  int minutZpet = 5,
  String? odesilatel,
  String? podpis = podpisSyai,
}) {
  final dateMs =
      ted.subtract(Duration(minutes: minutZpet)).millisecondsSinceEpoch;
  return SyaiPolozka(
    dateMs: dateMs,
    sgvMgdl: 100,
    hodnotaMmol: 100 / SyaiKlice.mgdlNaMmol,
    prijatoMs: dateMs,
    odesilatel: odesilatel,
    podpisSha256: podpis,
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('jen varování — hodnota se bere vždy', () {
    test('syai_cizi_podpis_jen_varuje_hodnota_bere_2026_10_27', () async {
      // Podvržený broadcast (shell / cizí appka) s věrohodnou hodnotou.
      final dir = await Directory.systemTemp.createTemp('syai_var_');
      addTearDown(() => dir.delete(recursive: true));
      final dateMs = ted.subtract(const Duration(minutes: 5));
      await File('${dir.path}/${SyaiKlice.souborFronta}').writeAsString(
        '${jsonEncode(<String, Object?>{
              'date': dateMs.millisecondsSinceEpoch,
              'sgv': 54,
              'odesilatel': 'com.shell',
              'podpis_sha256': null,
              'prijato': 1,
            })}\n',
      );
      final davka = await SyaiFronta.vyber(dir: dir, ted: ted);
      // ⭐ HODNOTA SE BERE (graf, alarmy, hodinky, dávka — jako Libre).
      expect(davka.polozky, hasLength(1));
      expect(davka.polozky.single.hodnotaMmol, closeTo(3.0, 0.01));

      final v = vyhodnotOvereni(
        polozky: davka.polozky,
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: '',
      );
      expect(v.varovani, isTrue);
      expect(
        v.duvody,
        containsAll(<SyaiDuvodVarovani>[
          SyaiDuvodVarovani.ciziOdesilatel,
          SyaiDuvodVarovani.appkaSyaiChybi,
        ]),
      );
    });

    test('syai_vse_v_poradku_bez_varovani_2026_10_27', () {
      final v = vyhodnotOvereni(
        polozky: <SyaiPolozka>[
          mereni(minutZpet: 10, odesilatel: SyaiKlice.balicekSyai),
          mereni(minutZpet: 5),
        ],
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: '',
      );
      expect(v.varovani, isFalse);
      expect(v.stav, SyaiKlice.stavOvereniOk);
      expect(v.otiskKUlozeni, isNull);
    });

    test('syai_otisk_se_ulozi_z_prvni_hodnoty_2026_10_27', () {
      final v = vyhodnotOvereni(
        polozky: <SyaiPolozka>[mereni(podpis: 'AB:12:CD')],
        ocekavanyOtisk: null,
        otiskZKonfigurace: '',
      );
      expect(v.varovani, isFalse);
      expect(v.otiskKUlozeni, 'ab12cd', reason: 'normalizovaný otisk');
    });

    test('syai_jiny_podpis_nez_ulozeny_varuje_2026_10_27', () {
      final v = vyhodnotOvereni(
        polozky: <SyaiPolozka>[mereni(podpis: 'ffff')],
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: '',
      );
      expect(v.duvody, <SyaiDuvodVarovani>{SyaiDuvodVarovani.jinyPodpis});
    });

    test('syai_otisk_z_konfigurace_ma_prednost_2026_10_27', () {
      final v = vyhodnotOvereni(
        polozky: <SyaiPolozka>[mereni()],
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: 'EE:EE',
      );
      expect(v.duvody, <SyaiDuvodVarovani>{SyaiDuvodVarovani.jinyPodpis});
      expect(v.otiskKUlozeni, isNull);
    });

    test('syai_odesilatel_null_samo_nevaruje_2026_10_27', () {
      // Android < 14 nebo appka Syai identitu nesdílí ⇒ nevíme ⇒ nic.
      final v = vyhodnotOvereni(
        polozky: <SyaiPolozka>[mereni()],
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: '',
      );
      expect(v.varovani, isFalse);
    });

    test('syai_neverohodny_rytmus_varuje_2026_10_27', () {
      // 3 různá měření během 3 minut (senzor měří à 5 min).
      final husto = vyhodnotOvereni(
        polozky: <SyaiPolozka>[
          mereni(minutZpet: 3),
          mereni(minutZpet: 2),
          mereni(minutZpet: 1),
        ],
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: '',
      );
      expect(husto.duvody, contains(SyaiDuvodVarovani.neverohodnyRytmus));
      // Běžná 5min kadence i backfill hodiny dat ⇒ v pořádku.
      final kadence = vyhodnotOvereni(
        polozky: <SyaiPolozka>[
          for (var m = 60; m >= 0; m -= 5) mereni(minutZpet: m),
        ],
        ocekavanyOtisk: podpisSyai,
        otiskZKonfigurace: '',
      );
      expect(kadence.varovani, isFalse);
    });
  });

  group('nespamovat (DK11)', () {
    test('syai_varovani_nespamuje_2026_10_27', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        SyaiKlice.prefZapnuto: true,
      });
      final prefs = await SharedPreferences.getInstance();
      const spatne = SyaiVysledekOvereni(
        duvody: <SyaiDuvodVarovani>{SyaiDuvodVarovani.ciziOdesilatel},
      );
      const dobre = SyaiVysledekOvereni(duvody: <SyaiDuvodVarovani>{});

      // 1. přechod do varování ⇒ notifikace.
      expect(
        await SyaiVarovaniStav.uloz(prefs: prefs, vysledek: spatne, ted: ted),
        isTrue,
      );
      expect(SyaiVarovaniStav.svitiVarovani(prefs), isTrue);
      // Trvá dál ⇒ nic.
      expect(
        await SyaiVarovaniStav.uloz(
          prefs: prefs,
          vysledek: spatne,
          ted: ted.add(const Duration(minutes: 5)),
        ),
        isFalse,
      );
      // Zpět OK a znovu varování do 24 h ⇒ ⛔ druhá notifikace (pruh svítí).
      await SyaiVarovaniStav.uloz(
        prefs: prefs,
        vysledek: dobre,
        ted: ted.add(const Duration(hours: 1)),
      );
      expect(SyaiVarovaniStav.svitiVarovani(prefs), isFalse);
      expect(
        await SyaiVarovaniStav.uloz(
          prefs: prefs,
          vysledek: spatne,
          ted: ted.add(const Duration(hours: 2)),
        ),
        isFalse,
      );
      expect(SyaiVarovaniStav.svitiVarovani(prefs), isTrue);
      // Po 24 h a nové změně stavu ⇒ zase smí.
      await SyaiVarovaniStav.uloz(
        prefs: prefs,
        vysledek: dobre,
        ted: ted.add(const Duration(hours: 25)),
      );
      expect(
        await SyaiVarovaniStav.uloz(
          prefs: prefs,
          vysledek: spatne,
          ted: ted.add(const Duration(hours: 26)),
        ),
        isTrue,
      );
    });

    test('syai_vypnuty_pruh_nesviti_2026_10_27', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        SyaiKlice.prefZapnuto: false,
        SyaiKlice.prefVarovaniStav: SyaiKlice.stavOvereniVarovani,
      });
      final prefs = await SharedPreferences.getInstance();
      expect(SyaiVarovaniStav.svitiVarovani(prefs), isFalse);
    });
  });
}
