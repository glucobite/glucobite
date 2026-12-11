/// ════════════════════════════════════════════════════════════════════════
/// RUN6 (3. 11. 2026) — mobilní drobnosti z KONTROL run3 / run5:
///   * 🟡 R3-10  VV-S7 čte skutečný tvar chyby serveru `{"error": {…}}`;
///   * 🟡 R3-11  `build-apk.ps1` rozlišuje velikost písmen u `https://`
///               (jako Gradle regex) ⇒ `HTTPS://…` release zastaví;
///   * 🟡 R3-12  Syai: poškozený ŘÁDEK = „nevíme" + ⛔ smazat
///               (odložená fronta `zachrana_*` i starý díl fronty);
///   * ℹ️ K-RUN3-5 průvodce u Oury řekne, že ji server nemá nastavenou;
///   * 🔢 RUN5-NAL-4 důvod „0 U na stropu" na kartě dávky s čárkou.
///
/// Dnes spadne (každá skupina na svém místě), po opravě projde.
/// ⛔ Výpočet dávky, IOB ani alarmy se tu nemění.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/wearables_step.dart';
import 'package:mobile/presentation/widgets/oura_connection_tile.dart';

String _src(String cesta) => File(cesta).readAsStringSync();

/// GENERALKA-1: veřejný klon = bez `docs/BACKLOG.md` i bez nástroje exportu.
final bool _verejnyKlon =
    !File('../docs/BACKLOG.md').existsSync() && // export-t28: ok
        !File('../tools/export/export.py').existsSync(); // export-t28: ok

DioException _chyba503(Map<String, dynamic> data) {
  final req = RequestOptions(path: '/api/v1/oura/login-url');
  return DioException(
    requestOptions: req,
    response: Response<Map<String, dynamic>>(
      requestOptions: req,
      statusCode: 503,
      data: data,
    ),
  );
}

String _radek(int prijato) => jsonEncode(<String, dynamic>{
      'date': prijato,
      'sgv': 100,
      'prijato': prijato,
    });

void main() {
  // ═══════════════════════════════════════════════════════════════ R3-10
  group('🟡 R3-10 — VV-S7 a skutečný tvar chyby', () {
    test('r3_10_obal_error_z_main_handleru_2026_11_03', () {
      // Přesně to, co vrací `main.http_exception_handler` pro
      // `HTTPException(503, detail={"reason_code": …, "message": …})`.
      final e = _chyba503(<String, dynamic>{
        'error': <String, dynamic>{
          'reason_code': 'oura_not_configured',
          'message': 'Oura není na tomto serveru nastavená.',
        },
        'status_code': 503,
      });
      expect(jeChybaOuraNenastavena(e), isTrue);
    });

    test('r3_10_starsi_tvar_detail_a_cizi_chyba_2026_11_03', () {
      expect(
        jeChybaOuraNenastavena(
          _chyba503(<String, dynamic>{
            'detail': <String, dynamic>{'reason_code': 'oura_not_configured'},
          }),
        ),
        isTrue,
      );
      expect(
        jeChybaOuraNenastavena(
          _chyba503(<String, dynamic>{'error': 'Service Unavailable'}),
        ),
        isFalse,
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════ R3-11
  // GENERALKA-1 (19. 11. 2026): soukromý `mobile/build-apk.ps1` ve veřejném
  // klonu (bez `docs/BACKLOG.md` a nástroje exportu, jako K7-34) není ⇒ jeho
  // kontrola se tam přeskočí S DŮVODEM; Gradle + regex (veřejné) běží všude.
  // ⛔ V soukromém repu se nepřeskakuje — chybějící soubor test shodí.
  test('r3_11_build_apk_https_rozlisuje_velikost_pismen_2026_11_03', () {
    final ps = _src('build-apk.ps1');
    expect(
      ps,
      contains(r"$GbUrl -cnotmatch '\Ahttps://[A-Za-z0-9.-]+(:[0-9]{1,5})?\z'"),
    );
    expect(ps, isNot(contains(r"$GbUrl -notmatch '\Ahttps://")));
  }, skip: _verejnyKlon
      ? 'veřejný klon: soukromý mobile/build-apk.ps1 není součástí exportu '
          '(Gradle část hlídá r3_11_gradle_https_rozlisuje_velikost_pismen)'
      : false,);

  test('r3_11_gradle_https_rozlisuje_velikost_pismen_2026_11_19', () {
    // Stejné pravidlo jako Gradle (rozlišuje velikost písmen).
    expect(
      _src('android/app/build.gradle.kts'),
      contains(r'Regex("^https://([A-Za-z0-9.-]+)(:[0-9]{1,5})?$")'),
    );
    // Regex jako v PowerShellu s `-cnotmatch`: velké HTTPS neprojde.
    final vzor = RegExp(r'^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$');
    expect(vzor.hasMatch('https://glucobite.example'), isTrue);
    expect(vzor.hasMatch('HTTPS://glucobite.example'), isFalse);
  });

  // ═══════════════════════════════════════════════════════════════ R3-12
  group('🟡 R3-12 — Syai: poškozený řádek ⛔ zmizí potichu', () {
    late Directory dir;

    setUp(() {
      dir = Directory.systemTemp.createTempSync('gb_r3_12_');
    });

    tearDown(() {
      try {
        dir.deleteSync(recursive: true);
      } catch (_) {}
    });

    test('r3_12_zachrana_s_poskozenym_radkem_nevime_a_nesmaze_2026_11_03',
        () {
      const jmeno = '${SyaiKlice.predponaZachrany}1_fronta.jsonl';
      File('${dir.path}${Platform.pathSeparator}$jmeno').writeAsStringSync(
        '${_radek(1000)}\n{"date": 2000, "sgv": rozbit\n${_radek(3000)}\n',
      );
      final z = SyaiNastaveni.nactiZachranuSNecitelnymi(dir);
      expect(z.necitelne, <String>[jmeno], reason: 'DK11 „nevíme"');
      expect(z.polozky.length, 2, reason: 'čitelná měření se nabídnou dál');
      expect(SyaiNastaveni.zachranaKeSmazaniSync(dir), isEmpty);
    });

    test('r3_12_zachrana_bez_poskozeni_beze_zmeny_2026_11_03', () {
      const jmeno = '${SyaiKlice.predponaZachrany}2_fronta.jsonl';
      File('${dir.path}${Platform.pathSeparator}$jmeno')
          .writeAsStringSync('${_radek(1000)}\n\n${_radek(3000)}\n');
      final z = SyaiNastaveni.nactiZachranuSNecitelnymi(dir);
      expect(z.necitelne, isEmpty);
      expect(SyaiNastaveni.zachranaKeSmazaniSync(dir), <String>[jmeno]);
    });

    test('r3_12_stary_dil_s_poskozenym_radkem_se_nesmaze_2026_11_03',
        () async {
      final ted = DateTime(2026, 11, 3, 12);
      final stary =
          ted.subtract(const Duration(days: 3)).millisecondsSinceEpoch;
      void dil(int n, String obsah) =>
          File('${dir.path}${Platform.pathSeparator}${SyaiFronta.jmenoDilu(n)}')
              .writeAsStringSync(obsah);
      dil(1, '${_radek(stary)}\nrozbity radek\n');
      dil(2, '${_radek(stary + 1)}\n');
      dil(3, '${_radek(stary + 2)}\n');
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: stary + 100,
        kurzorDb: stary + 100,
      );
      // Díl 1 (poškozený řádek) zůstává, díl 2 (čitelný, potvrzený) se
      // smaže jako dřív, díl 3 (nejvyšší) nikdy.
      expect(r.smazano, 1);
      expect(await SyaiFronta.cislaDilu(dir), <int>[3, 1]);
    });
  });

  // ════════════════════════════════════════════════════════════ K-RUN3-5
  test('k_run3_5_pruvodce_oura_bez_modulu_rekne_proc_2026_11_03', () {
    const bez = VersionInfoModuly(<String, bool>{'oura': false});
    const s = VersionInfoModuly(<String, bool>{'oura': true});
    expect(
      WearablesStepLogic.ouraNenastavenaUradku(
        key: WearableSourceIds.oura,
        moduly: bez,
      ),
      isTrue,
    );
    expect(
      WearablesStepLogic.ouraNenastavenaUradku(
        key: WearableSourceIds.oura,
        moduly: s,
      ),
      isFalse,
    );
    // Starší server (modul neznámý) ⇒ beze změny.
    expect(
      WearablesStepLogic.ouraNenastavenaUradku(
        key: WearableSourceIds.oura,
        moduly: VersionInfoModuly.neznamo,
      ),
      isFalse,
    );
    expect(
      WearablesStepLogic.ouraNenastavenaUradku(
        key: WearableSourceIds.garmin,
        moduly: bez,
      ),
      isFalse,
    );
    expect(
      _src('lib/presentation/pages/wizard/v2/steps/wearables_step.dart'),
      contains('l10n.ouraNotConfiguredOnServer'),
    );
  });

  // ══════════════════════════════════════════════════════════ RUN5-NAL-4
  test('nal_4_duvod_nuly_na_karte_s_carkou_2026_11_03', () {
    final karta = _src('lib/presentation/widgets/meal_insight_card.dart');
    expect(
      karta,
      contains(
        'desetinnaCarkaVTextuUi(\n'
        '                            context,\n'
        '                            s.iobStrop!.duvodNuly,',
      ),
    );
    // Starý průvodce: cíl glykémie do věty `wizardTarget*` s čárkou.
    final pruvodce = _src('lib/presentation/pages/wizard/wizard_page.dart');
    for (final f in <String>['Low', 'High']) {
      expect(
        pruvodce,
        isNot(
          contains(
            'l10n.wizardTarget$f(\n'
            '                  state.glucoseTarget$f.toStringAsFixed',
          ),
        ),
      );
      expect(
        pruvodce,
        contains(
          'desetinnaCarkaVTextuUi(\n'
          '                    context,\n'
          '                    state.glucoseTarget$f.toStringAsFixed',
        ),
      );
    }
  });
}
