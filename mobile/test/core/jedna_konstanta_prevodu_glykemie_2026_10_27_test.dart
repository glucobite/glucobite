// GlucoBite Open - VEREJNA NAHRADA testu (tools/export/nahrady-core.toml):
// bez kontrol zdrojaku ovladacu Libre NFC / BLE (ve verejne verzi nejsou).
// 🩸 Jedna konstanta převodu glykémie mg/dL ↔ mmol/L = 18,0 v celém mobilu.
//
// ⭐ Rozhodnutí majitele 27. 10. 2026 (doslova): „ok sjednot to na jednu
// konstantu" + volba „18,0 (Doporučeno)".
//
// „Dnes spadne → po opravě projde": dřív LibreLinkUp, Syai, část Libre BLE
// a nativní NFC (Kotlin) dělily 18,0182, Dexcom a nastavení 18,0 ⇒ 72 mg/dL
// bylo podle zdroje 4,00 nebo 3,996 mmol/L (a 9 mg/dL ze Syai propadlo pod
// mez 0,5, zatímco z Dexcomu ne).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/constants/glukoza_jednotky.dart';
import 'package:mobile/core/services/libre_link_up_glucose_parser.dart';
import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/user_settings_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('jedna_konstanta_18_vsude_2026_10_27', () {
    expect(kMgdlNaMmol, 18.0);
    expect(UserSettingsService.mgdlPerMmol, kMgdlNaMmol);
    expect(LibreLinkUpGlucoseParser.mgdlPerMmol, kMgdlNaMmol);
    expect(SyaiKlice.mgdlNaMmol, kMgdlNaMmol);
  });

  test('vsechny_zdroje_72_mgdl_je_4_mmol_2026_10_27', () async {
    // LibreLinkUp (mg/dL účet).
    final llu = LibreLinkUpGlucoseParser.parse(<String, dynamic>{
      'GlucoseUnits': 1,
      'ValueInMgPerDl': 72,
    });
    expect(llu!.valueMmol, 4.0);
    // LibreLinkUp (mmol účet), Abbott poslal i mg/dL ⇒ mg/dL / 18,0 (parita
    // s backendem); bez mg/dL ⇒ Abbottův `Value`.
    final lluMmol = LibreLinkUpGlucoseParser.parse(<String, dynamic>{
      'GlucoseUnits': 0,
      'Value': 4.1,
      'ValueInMgPerDl': 72,
    });
    expect(lluMmol!.valueMmol, 4.0);
    final lluBezMgdl = LibreLinkUpGlucoseParser.parse(<String, dynamic>{
      'GlucoseUnits': 0,
      'Value': 4.1,
    });
    expect(lluBezMgdl!.valueMmol, 4.1);
    // Nastavení / průvodce.
    expect(UserSettingsService.mgdlToMmol(72), 4.0);
    // Syai (fronta z broadcastu).
    final dir = await Directory.systemTemp.createTemp('prevod_');
    try {
      final ted = DateTime.now();
      await File('${dir.path}/${SyaiKlice.souborFronta}').writeAsString(
        '${jsonEncode(<String, Object?>{
              SyaiKlice.poleDate:
                  ted.subtract(const Duration(minutes: 1)).millisecondsSinceEpoch,
              SyaiKlice.poleSgv: 72,
              SyaiKlice.polePrijato: 1,
            })}\n',
      );
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky.single.hodnotaMmol, 4.0);
    } finally {
      await dir.delete(recursive: true);
    }
    // Dexcom: převod jde výhradně přes konstantu (zdroják).
    // (GlucoBite Open: ovladač Libre BLE ve veřejné verzi není.)
    final dexcom =
        File('lib/core/services/dexcom_share_service.dart').readAsStringSync();
    expect(dexcom, contains('final mmol = valueMgdl / kMgdlNaMmol;'));
    expect(72 / kMgdlNaMmol, 4.0);
  });

  test('zadna_jina_konstanta_prevodu_v_lib_ani_v_kotlinu_2026_10_27', () {
    // Literál 18,0182 / 18,018 nikde; dělení / násobení holou 18 jen
    // v jediném místě konstanty.
    final zakazane = RegExp(r'18\.018|[/*]\s*18(\.0+)?\b');
    final nalezy = <String>[];
    for (final f in Directory('lib').listSync(recursive: true)) {
      if (f is! File || !f.path.endsWith('.dart')) continue;
      final cesta = f.path.replaceAll(r'\', '/');
      if (cesta.endsWith('core/constants/glukoza_jednotky.dart')) continue;
      if (cesta.contains('/l10n/')) continue;
      final radky = f.readAsLinesSync();
      for (var i = 0; i < radky.length; i++) {
        final r = radky[i].trimLeft();
        if (r.startsWith('//')) continue;
        if (zakazane.hasMatch(r)) nalezy.add('$cesta:${i + 1}: $r');
      }
    }
    expect(nalezy, isEmpty);

    final kt = File(
      'android/app/src/main/kotlin/com/glucobite/mobile/MainActivity.kt',
    ).readAsStringSync();
    expect(kt, isNot(contains('18.0182')));
    // (GlucoBite Open: převod v Kotlinu byl jen v ovladači Libre NFC - ten tu není.)
  });
}
