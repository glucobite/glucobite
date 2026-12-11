// GlucoBite Open - VEREJNA NAHRADA testu (tools/export/nahrady-core.toml):
// bez kontrol zdrojaku ovladacu Libre NFC / BLE (ve verejne verzi nejsou).
// 🔍 KONTROLA run po vlně (28. 10. 2026) — opravy 29. 10. 2026:
//   R-1  id 41 „Syai neposílá" bez hystereze (blikání),
//   MD-1 žlutá věta „Ostatní hodnoty CGM zatím chodí…" mohla lhát (DK11),
//   MD-2 UID / sériové číslo senzoru majitele v kódu, MAC do logu,
//   MD-3 tělo 422 (i s e-mailem) do diagnostiky,
//   MD-4 prahy rychlosti na 1 místo (0,02 ⇒ „0,0"),
//   MD-5 pruh karantény na Přehledu bez limitu 3 s,
//   MD-6 volba CGM × glukometr bez varování IOB (pero / karanténa),
//   V-4  trvalé selhání zápisu Syai do DB se nikde neukázalo.
//
// „Dnes spadne → po opravě projde". ⛔ Výpočet dávky, IOB, prahy, kanály,
// ID ani TEXTY alarmů (id 1/2/3) se nemění; id 41 = jen načasování.
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/syai/syai_do_db.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/syai/syai_texty.dart';
import 'package:mobile/core/utils/log_redaction.dart';
import 'package:mobile/core/utils/mmol_text.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_syai_page.dart';
import 'package:mobile/presentation/pages/notifications/notifications_page.dart';
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';

String _src(String p) => File(p).readAsStringSync();

const int _min = 60 * 1000;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═══════════════════════════════════════════════════════════════════
  group('R-1: hystereze id 41', () {
    // t0 = příznak „žádný živý zdroj" zapsán (Syai mlčí > 15 min).
    const t0 = 1000 * 60 * _min;

    Id41Krok k({
      int? bezZivehoOd,
      int? oznameno,
      int? ziveOd,
      bool jiny = false,
      required int ted,
    }) =>
        BackgroundCgmService.id41Krok(
          jinyPriznak: jiny,
          bezZivehoZdrojeOdMs: bezZivehoOd,
          oznamenoAtMs: oznameno,
          ziveOdMs: ziveOd,
          nowMs: ted,
        );

    test('priznak_16_min_zobrazit_zpet_5_min_nerusit_zive_10_min_zrusit_2026_10_29',
        () {
      // Příznak trvá teprve 5 min ⇒ ⛔ hned zobrazit (dnes: zobrazit).
      expect(k(bezZivehoOd: t0, ted: t0 + 5 * _min), Id41Krok.nic);
      // Příznak 16 min ⇒ zobrazit.
      const zobrazeno = t0 + 16 * _min;
      expect(k(bezZivehoOd: t0, ted: zobrazeno), Id41Krok.zobrazit);
      // Zdroj zase živý 5 min ⇒ ⛔ zrušit (dnes: zrušit hned ⇒ blikání).
      const zive = zobrazeno + _min;
      expect(
        k(oznameno: zobrazeno, ziveOd: zive, ted: zive + 5 * _min),
        Id41Krok.nic,
      );
      // Trvale živé 10 min ⇒ zrušit.
      expect(
        k(oznameno: zobrazeno, ziveOd: zive, ted: zive + 10 * _min),
        Id41Krok.zrusit,
      );
      // Ostatní příznaky (token, reset, Dexcom) dál hned — ⛔ zpoždění.
      expect(k(jiny: true, ted: t0), Id41Krok.zobrazit);
    });

    test('pozadi_a_prehled_zachovaji_prvni_cas_priznaku_2026_10_29', () {
      final bg = _src('lib/core/services/background_cgm_service.dart');
      final i = bg.indexOf('static Future<void> _checkCgmSourceDisconnected(');
      final t = bg.substring(i, bg.indexOf('\n  static ', i + 10));
      expect(t, contains('bezZivehoZdrojeOdMs: noLiveSourceAt'));
      expect(t, contains('ziveOdMs: ziveOd'));
      expect(t, contains('PrefKeys.cgmId41ZiveOd'));
      // Text, kanál, id beze změny.
      expect(t, contains('id: 41,\n      channelId: _signalLostChannelId,'));
      // Přehled zapisuje jen PRVNÍ čas (jinak by příznak věčně omlazoval).
      final d = _src('lib/presentation/pages/dashboard/dashboard_bloc.dart');
      expect(
        d,
        contains('if (prefs.getInt(PrefKeys.cgmNoLiveSourceAt) == null) {'),
      );
      expect(
        _src('lib/core/services/account_switch_cleanup.dart'),
        contains('PrefKeys.cgmId41ZiveOd'),
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('MD-1: „ostatní hodnoty chodí" jen z jiného zdroje a čerstvé', () {
    final ted = DateTime(2026, 10, 29, 3);
    int pred(int m) => ted.subtract(Duration(minutes: m)).millisecondsSinceEpoch;

    test('jen_syai_20_min_cervena_jiny_zdroj_cerstvy_zluta_2026_10_29', () {
      // Jen Syai: poslední hodnota = Syai před 20 min ⇒ ⛔ žlutá.
      final jenSyai = jineHodnotyNezSyaiChodi(
        posledniMereniMs: pred(20),
        syaiPosledniMs: pred(20),
        ted: ted,
      );
      expect(jenSyai, isFalse, reason: 'dnes: 30min okno ⇒ žlutá lež');
      final text = textSyaiNedodava(
        SyaiStavPripojeni.mlci,
        jineHodnotyChodi: jenSyai,
      )!;
      expect(jeSyaiPruhInformativni(text), isFalse, reason: 'červená');
      // Jiný zdroj (server / Dexcom) před 4 min ⇒ žlutá (pravda).
      expect(
        jineHodnotyNezSyaiChodi(
          posledniMereniMs: pred(4),
          syaiPosledniMs: pred(20),
          ted: ted,
        ),
        isTrue,
      );
      // Jiný zdroj, ale před 20 min (kadence CGM, ⛔ 30 min) ⇒ červená.
      expect(
        jineHodnotyNezSyaiChodi(
          posledniMereniMs: pred(20),
          syaiPosledniMs: pred(40),
          ted: ted,
        ),
        isFalse,
      );
      // Nevíme nic ⇒ červená.
      expect(
        jineHodnotyNezSyaiChodi(
          posledniMereniMs: null,
          syaiPosledniMs: null,
          ted: ted,
        ),
        isFalse,
      );
    });

    test('prehled_pouziva_jine_nez_syai_v_obou_mistech_2026_10_29', () {
      final d = _src('lib/presentation/pages/dashboard/dashboard_bloc.dart');
      expect('jineHodnotyNezSyaiChodi('.allMatches(d).length, 2);
      expect(d, isNot(contains('jineHodnotyChodi: nedavnaData')));
      expect(d, isNot(contains('jineHodnotyChodi: maNedavnaCgmData(')));
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('MD-2: identifikátory senzoru ⛔ v kódu, MAC maskovaně', () {
    // ⛔ Hodnoty se tu necitují — hledá se VZOR.
    final uidBajty = RegExp(
      r'0x([0-9A-Fa-f]{2}),\s*0x([0-9A-Fa-f]{2}),\s*0x([0-9A-Fa-f]{2}),\s*'
      r'0x([0-9A-Fa-f]{2}),\s*0x([0-9A-Fa-f]{2}),\s*0x([0-9A-Fa-f]{2}),\s*'
      r'0x07,\s*0x[eE]0',
    );
    final uidText = RegExp(
      r'([0-9A-Fa-f]{2})[ :]([0-9A-Fa-f]{2})[ :]([0-9A-Fa-f]{2})[ :]'
      r'([0-9A-Fa-f]{2})[ :]([0-9A-Fa-f]{2})[ :]([0-9A-Fa-f]{2})[ :]07[ :][eE]0',
    );
    final serie = RegExp(r'\b[03]M[0-9A-Z]{9}\b');

    bool nuly(Match m) =>
        List<int>.generate(6, (i) => i + 1).every((i) => m.group(i) == '00');

    test('zadne_uid_ani_seriove_cislo_senzoru_v_lib_a_android_2026_10_29', () {
      final soubory = <File>[
        ...Directory('lib')
            .listSync(recursive: true)
            .whereType<File>()
            .where((f) => f.path.endsWith('.dart')),
        ...Directory('android/app/src')
            .listSync(recursive: true)
            .whereType<File>()
            .where((f) => f.path.endsWith('.kt') || f.path.endsWith('.xml')),
      ];
      expect(soubory, isNotEmpty);
      final nalezy = <String>[];
      for (final f in soubory) {
        final s = f.readAsStringSync();
        for (final m in uidBajty.allMatches(s)) {
          if (!nuly(m)) nalezy.add('${f.path} (UID bajty)');
        }
        for (final m in uidText.allMatches(s)) {
          if (!nuly(m)) nalezy.add('${f.path} (UID text)');
        }
        if (serie.hasMatch(s)) nalezy.add('${f.path} (sériové číslo)');
      }
      expect(nalezy, isEmpty, reason: 'dnes: ladicí stránka, ovladač, Kotlin');
    });

    test('mac_do_logu_maskovane_2026_10_29', () {
      expect(maskMac('AA:BB:CC:DD:EE:F1'), 'XX:XX:XX:XX:XX:F1');
      expect(maskMac('aa-bb-cc-dd-ee-0f'), 'XX:XX:XX:XX:XX:0F');
      expect(maskMac('nesmysl'), 'mac#?');
      expect(maskMac(null), 'mac#—');
      // (GlucoBite Open: kontroly zdrojáku ovladače Libre BLE a ladicí
      // stránky vypuštěny - ve veřejné verzi nejsou.)
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('MD-3: chyba přihlášení do logu bez těla odpovědi', () {
    test('kod_chyby_bez_emailu_a_vstupu_2026_10_29', () {
      final telo = <String, dynamic>{
        'detail': [
          {
            'type': 'value_error',
            'loc': ['body', 'email'],
            'msg': 'value is not a valid email address',
            'input': 'jan.novak(at)example',
          },
        ],
      };
      final kod = kodChybyPrihlaseniProLog(telo);
      expect(kod, 'validace:value_error');
      expect(kod, isNot(contains('jan.novak')));
      expect(
        kodChybyPrihlaseniProLog(<String, dynamic>{'detail': 'invalid_credentials'}),
        'invalid_credentials',
      );
      expect(
        kodChybyPrihlaseniProLog(<String, dynamic>{'detail': 'Špatné heslo pro x@example.com'}),
        'detail_text',
      );
      expect(kodChybyPrihlaseniProLog(null), '-');
      final login = _src('lib/presentation/pages/auth/login_page.dart');
      expect(login, isNot(contains(r'${e.response?.data}')));
      expect(login, contains('kodChybyPrihlaseniProLog(e.response?.data)'));
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  test('md4_prahy_rychlosti_na_2_mista_2026_10_29', () {
    expect(mistaPrahuNotifikace('mmol/L/min'), 2);
    expect(mistaPrahuNotifikace('mmol/L'), 1);
    expect(mmolText(0.02, 'cs', mista: mistaPrahuNotifikace('mmol/L/min')),
        '0,02',);
    final n = _src('lib/presentation/pages/notifications/notifications_page.dart');
    expect(n, contains('mmolUi(context, value, mista: mistaPrahuNotifikace(suffix))'));
  });

  // ═══════════════════════════════════════════════════════════════════
  testWidgets('md5_pruh_karanteny_po_3_s_nevime_2026_10_29', (tester) async {
    final nikdy = Completer<KarantenaSouhrn>();
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: KarantenaPruh(nactiProTest: () => nikdy.future)),
      ),
    );
    await tester.pump();
    expect(find.byKey(const ValueKey('karantena-pruh-nevime')), findsNothing);
    await tester.pump(kLimitNacitaniKaranteny);
    expect(
      find.byKey(const ValueKey('karantena-pruh-nevime')),
      findsOneWidget,
      reason: 'dnes: pruh mlčí bez konce',
    );
    // Přijde-li výsledek později, „nevíme" zmizí.
    nikdy.complete(KarantenaSouhrn.prazdna);
    await tester.pump(const Duration(milliseconds: 50));
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.byKey(const ValueKey('karantena-pruh-nevime')), findsNothing);
  });

  // ═══════════════════════════════════════════════════════════════════
  test('md6_volba_cgm_glukometr_ma_varovani_iob_2026_10_29', () {
    final karta = _src('lib/presentation/widgets/meal_insight_card.dart');
    final od = karta.indexOf('Widget _buildGlukometrKonflikt(');
    expect(od, greaterThan(0));
    final po = karta.indexOf('\n  Widget ', od + 10);
    final telo = karta.substring(od, po < 0 ? karta.length : po);
    expect(telo, contains('const PenUnknownIobWarning()'));
    expect(telo, contains('const KarantenaDavkyIobVarovani()'));
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V-4: selhání zápisu Syai do DB ⛔ potichu', () {
    test('diagnostika_od_kdy_a_kolik_pak_smazat_2026_10_29', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final p = await SharedPreferences.getInstance();
      final t1 = DateTime(2026, 10, 29, 2);
      await SyaiDoDb.zapisDiagnostikuZapisu(p, chyba: true, nezapsano: 3, ted: t1);
      await SyaiDoDb.zapisDiagnostikuZapisu(
        p,
        chyba: true,
        nezapsano: 5,
        ted: t1.add(const Duration(minutes: 5)),
      );
      // Od kdy = PRVNÍ selhání; kolik = poslední pokus.
      expect(p.getInt(SyaiKlice.prefDbZapisChybaOd), t1.millisecondsSinceEpoch);
      expect(p.getInt(SyaiKlice.prefDbZapisChybaPocet), 5);
      expect(
        vyberDiagnostikuSyai(
          fronta: null,
          stavPushe: null,
          dbZapisChybaOdMs: p.getInt(SyaiKlice.prefDbZapisChybaOd),
        ),
        contains(SyaiDiagnostikaRadek.dbZapisSelhava),
      );
      // Zápis zase funguje ⇒ řádek zmizí.
      await SyaiDoDb.zapisDiagnostikuZapisu(p, chyba: false, nezapsano: 0, ted: t1);
      expect(p.getInt(SyaiKlice.prefDbZapisChybaOd), isNull);
      expect(p.getInt(SyaiKlice.prefDbZapisChybaPocet), isNull);
      expect(
        vyberDiagnostikuSyai(fronta: null, stavPushe: null),
        isNot(contains(SyaiDiagnostikaRadek.dbZapisSelhava)),
      );
      // Úklid při přepnutí účtu / vypnutí Syai je bere.
      expect(SyaiKlice.prefKlice, contains(SyaiKlice.prefDbZapisChybaOd));
      expect(SyaiKlice.prefKlice, contains(SyaiKlice.prefDbZapisChybaPocet));
    });

    test('preved_zapisuje_diagnostiku_a_stranka_ji_ukazuje_2026_10_29', () {
      final db = _src('lib/core/services/syai/syai_do_db.dart');
      expect(db, contains('chyba: chybaZapisu != null,'));
      final page = _src('lib/presentation/pages/cgm/sensor_syai_page.dart');
      expect(page, contains('l10n.vzkSyaiDbZapisSelhava('));
      expect(page, contains('SyaiKlice.prefDbZapisChybaOd'));
    });
  });
}
