// 🔌 SYAI — pojistky před SYAI-2 (KONTROLA vlny Syai, 27. 10. 2026):
// B-2 (push jen na server s `cgm_syai`), D-6 (barva a pořadí pruhu Přehledu),
// ZK-7 (příznak „žádný živý zdroj" i z pozadí).
//
// „Dnes spadne → po opravě projde":
//   * B-2: push Syai posunul kurzor po JAKÉMKOLI 200/201 — i když server
//     položky odmítl (`unknown_source`) ⇒ po upgradu serveru se hodnoty už
//     nikdy neodeslaly; `syai_server_podpora.dart` neexistoval;
//   * D-6: varování „odesílatel" svítilo ČERVENĚ, (d) „Dexcom není přihlášen"
//     zakrylo varování Syai, (c) bez ohledu na chodící hodnoty;
//   * ZK-7: `cgm_no_live_source_at` zapisoval JEN Přehled ⇒ id 41 „Syai
//     neposílá" v noci jen na pozadí nepřišla.
// ⛔ Alarm ztráty signálu (id 3), texty / kanály notifikací beze změny.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/cgm_bez_senzoru.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_krok_pozadi.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/syai/syai_server_podpora.dart';
import 'package:mobile/core/services/syai/syai_texty.dart';

final String _bg =
    File('lib/core/services/background_cgm_service.dart').readAsStringSync();

String _telo(String nazev) {
  final i = _bg.indexOf('static Future<void> $nazev(');
  expect(i, greaterThanOrEqualTo(0), reason: '$nazev nenalezena');
  final konec = _bg.indexOf('\n  static ', i + 10);
  return _bg.substring(i, konec < 0 ? _bg.length : konec);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('B-2: push Syai jen na server, který Syai zná', () {
    test('version_info_bez_modules_neposilat_2026_10_27', () {
      // Starý server: GlucoBite, ale bez `modules` ⇒ ⛔ posílat.
      expect(
        syaiPodporaZVersionInfo(<String, Object?>{
          'min_supported_version': '1.0.0',
        }),
        isFalse,
      );
      expect(
        syaiPodporaZVersionInfo(<String, Object?>{
          'min_supported_version': '1.0.0',
          'modules': <String, Object?>{'registration': true},
        }),
        isFalse,
      );
      expect(
        syaiPodporaZVersionInfo(
          '{"min_supported_version":"1.0.0","modules":{"cgm_syai":true}}',
        ),
        isTrue,
      );
      // Není to GlucoBite server ⇒ nevíme.
      expect(syaiPodporaZVersionInfo('<html>'), isNull);
      expect(syaiPodporaZVersionInfo(<String, Object?>{}), isNull);
    });

    test('odpoved_201_s_unknown_source_kurzor_stoji_2026_10_27', () {
      expect(
        syaiOdmitnutNeznamyZdroj(
          '{"accepted":0,"duplicate":0,"rejected_items":'
          '[{"index":0,"reason":"x","code":"unknown_source","permanent":true}]}',
        ),
        isTrue,
      );
      expect(
        syaiOdmitnutNeznamyZdroj(
          '{"accepted":2,"rejected_unknown_source_count":1}',
        ),
        isTrue,
      );
      expect(
        syaiOdmitnutNeznamyZdroj('{"accepted":3,"rejected_items":[]}'),
        isFalse,
      );
      expect(syaiOdmitnutNeznamyZdroj(''), isFalse);
    });

    test('ulozena_podpora_plati_jen_pro_tentyz_server_a_cas_2026_10_27',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final p = await SharedPreferences.getInstance();
      final ted = DateTime(2026, 10, 27, 12);
      await SyaiServerPodpora.uloz(
        p,
        origin: 'https://a.example',
        podporuje: true,
        ted: ted,
      );
      final a = SyaiServerPodpora.zPrefs(p, 'https://a.example');
      expect(a?.podporuje, isTrue);
      expect(a!.platiK(ted.add(const Duration(hours: 5))), isTrue);
      expect(a.platiK(ted.add(const Duration(hours: 7))), isFalse);
      expect(SyaiServerPodpora.zPrefs(p, 'https://b.example'), isNull);
      expect(SyaiKlice.prefKlice, contains(SyaiKlice.prefServerPodpora));
      expect(SyaiKlice.prefKlice, contains(SyaiKlice.prefStavPushe));
    });

    test('push_syai_overi_server_pred_odeslanim_a_kurzor_az_po_kontrole_2026_10_27',
        () {
      final t = _telo('_bgPushSyai');
      final over = t.indexOf('_bgSyaiServerPodporuje(prefs, url)');
      final post = t.indexOf('.post(');
      final odmitnuti = t.indexOf('syaiOdmitnutNeznamyZdroj(resp.body)');
      final kurzor = t.indexOf('SyaiFronta.posunKurzor');
      expect(over, greaterThan(0));
      expect(post, greaterThan(over), reason: 'ověřit PŘED odesláním');
      expect(odmitnuti, greaterThan(post));
      expect(kurzor, greaterThan(odmitnuti), reason: 'kurzor AŽ po kontrole');
      // Bez podpory ⇒ návrat PŘED odesláním (kurzor stojí).
      final navrat = t.indexOf('if (podpora != true)');
      expect(navrat, inExclusiveRange(over, post));
    });

    test('alarm_syai_nezavisi_na_pushi_2026_10_27', () {
      // Výběr alarmu bere `syai.proAlarm` (fronta) — push je až za ním.
      final i = _bg.indexOf('static Future<void> _bgSyncCGM(');
      final t = _bg.substring(i);
      final alarm = t.indexOf('[...readings, ...alarmExtra, ...syai.proAlarm]');
      final push = t.indexOf('await _bgPushSyai(');
      expect(alarm, greaterThan(0));
      expect(push, greaterThan(alarm));
    });
  });

  group('D-6: pruh Syai na Přehledu', () {
    test('varovani_odesilatel_je_informativni_zlute_2026_10_27', () {
      expect(jeSyaiPruhInformativni(kSyaiVarovaniOdesilatel), isTrue);
      final page = File('lib/presentation/pages/dashboard/dashboard_page.dart')
          .readAsStringSync();
      expect(page, contains('jeSyaiPruhInformativni(message)'));
    });

    test('syai_mlci_a_jine_hodnoty_chodi_zlute_jinak_cervene_2026_10_27', () {
      final cervena = textSyaiNedodava(SyaiStavPripojeni.mlci)!;
      final zluta =
          textSyaiNedodava(SyaiStavPripojeni.mlci, jineHodnotyChodi: true)!;
      expect(jeSyaiPruhInformativni(cervena), isFalse);
      expect(jeSyaiPruhInformativni(zluta), isTrue);
      expect(jePruhBezSenzoruInformativni(cervena), isFalse);
      // Výchozí text (notifikace id 41 z pozadí) BEZE ZMĚNY.
      expect(
        cervena,
        endsWith('Dokud hodnoty nepřijdou, nemůže z nich GlucoBite hlídat '
            'alarmy'),
      );
      expect(
        textSyaiNedodava(SyaiStavPripojeni.nicNeprislo, jineHodnotyChodi: true),
        endsWith(kSyaiDovetekJineHodnotyChodi),
      );
    });

    test('dexcom_neprihlasen_pred_syai_a_c_zohledni_nedavna_data_2026_10_27',
        () {
      final b = File('lib/presentation/pages/dashboard/dashboard_bloc.dart')
          .readAsStringSync();
      final i = b.indexOf('Future<String?> _detectCgmSourceWarning()');
      final t = b.substring(i, b.indexOf('static String _agoShort', i));
      final dexcom = t.indexOf("sensorType == 'dexcom' && !dexConnected");
      final syaiC4 = t.lastIndexOf('textSyaiNedodava(');
      final odesilatel = t.indexOf('SyaiVarovaniStav.svitiVarovani(prefs)');
      expect(dexcom, greaterThan(0));
      expect(syaiC4, greaterThan(dexcom), reason: '(d) PŘED Syai');
      expect(odesilatel, greaterThan(dexcom));
      // (c): Syai věta dostává `nedavnaData`.
      expect(t, contains('jineHodnotyChodi: jineNezSyai')); // MD-1 (29. 10.)
    });
  });

  group('ZK-7: „žádný živý zdroj" i z pozadí', () {
    test('pravdivostni_tabulka_zadny_zivy_zdroj_2026_10_27', () {
      // Syai vypnuté ⇒ pozadí nic (ostatní uživatelé beze změny).
      expect(
        zadnyZivyZdrojZPozadi(
          syaiZapnuto: false,
          syaiZive: false,
          libreZive: false,
          dexcomZrcadlo: false,
        ),
        isNull,
      );
      // Syai mlčí, Libre ne, Dexcom prokazatelně ne ⇒ zapsat.
      expect(
        zadnyZivyZdrojZPozadi(
          syaiZapnuto: true,
          syaiZive: false,
          libreZive: false,
          dexcomZrcadlo: false,
        ),
        isTrue,
      );
      // Dexcom neznámý (zrcátko chybí) ⇒ ⛔ nic netvrdit.
      expect(
        zadnyZivyZdrojZPozadi(
          syaiZapnuto: true,
          syaiZive: false,
          libreZive: false,
          dexcomZrcadlo: null,
        ),
        isNull,
      );
      // Cokoli žije ⇒ smazat.
      for (final (s, l, d) in <(bool, bool, bool?)>[
        (true, false, false),
        (false, true, null),
        (false, false, true),
      ]) {
        expect(
          zadnyZivyZdrojZPozadi(
            syaiZapnuto: true,
            syaiZive: s,
            libreZive: l,
            dexcomZrcadlo: d,
          ),
          isFalse,
        );
      }
    });

    test('syai_zive_z_kroku_i_bez_zapisu_prefs_2026_10_27', () async {
      final ted = DateTime(2026, 10, 27, 3);
      SharedPreferences.setMockInitialValues(<String, Object>{
        SyaiKlice.prefZapnuto: true,
        SyaiKlice.prefZapnutoOd:
            ted.subtract(const Duration(days: 1)).millisecondsSinceEpoch,
        SyaiKlice.prefPosledniHodnotaTs:
            ted.subtract(const Duration(hours: 1)).millisecondsSinceEpoch,
      });
      final p = await SharedPreferences.getInstance();
      expect(
        syaiZiveVKroku(
          prefs: p,
          krok: const SyaiKrokPozadi(zapnuto: true),
          ted: ted,
        ),
        isFalse,
      );
      expect(
        syaiZiveVKroku(
          prefs: p,
          krok: SyaiKrokPozadi(
            zapnuto: true,
            nejnovejsiMereniMs:
                ted.subtract(const Duration(minutes: 3)).millisecondsSinceEpoch,
          ),
          ted: ted,
        ),
        isTrue,
      );
    });

    test('pozadi_zapise_priznak_pred_predcasnymi_navraty_2026_10_27', () {
      final i = _bg.indexOf('static Future<void> _bgSyncCGM(');
      final t = _bg.substring(i);
      final krok = t.indexOf('nactiKrokSyai(prefs: prefs, ted: DateTime.now())');
      final zapis = t.indexOf('zadnyZivyZdrojZPozadi(');
      final r1 = t.indexOf('if (!smi || !maLokalniZdroj) return;');
      expect(krok, greaterThan(0));
      expect(zapis, greaterThan(krok));
      expect(r1, greaterThan(zapis), reason: 'tichá noc = předčasný návrat');
      // Zrcátko Dexcomu píše Přehled.
      final b = File('lib/presentation/pages/dashboard/dashboard_bloc.dart')
          .readAsStringSync();
      expect(b, contains('PrefKeys.cgmDexcomLiveMirror'));
      // ⛔ text / kanál id 41 beze změny: notifikace dál přes
      // `_checkCgmSourceDisconnected` s kanálem ztráty signálu.
      expect(_bg, contains('id: 41,\n      channelId: _signalLostChannelId,'));
    });
  });
}
