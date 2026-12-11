/// ════════════════════════════════════════════════════════════════════════
/// ⭐ Vlna „Tvůj server" (27. 10. 2026) — ServerConfig: normalizace, migrace
/// Q2 z 1.36, zrcadlo pro izolát (A4), migrace z izolátu se značkou (O-4),
/// pozadí po aktualizaci bez otevření appky (K-VLNA-3), version-info (B10).
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE" (stav 1.36): `server_config.dart`
/// neexistoval, `bg_backend_url` nikdo nezapisoval (pozadí padalo na adresu
/// z buildu i po změně serveru), identita účtu neměla server.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/account_scope.dart';

const _build = 'https://glucobite.example';
const _vlastni = 'https://muj-server.example';

Future<SharedPreferences> _prefs(Map<String, Object> v) async {
  SharedPreferences.setMockInitialValues(v);
  return SharedPreferences.getInstance();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  tearDown(() => ServerConfig.nastavProTest(null));

  group('normalizujOrigin', () {
    test('malá písmena, bez lomítka, bez výchozího portu', () {
      expect(normalizujOrigin(' HTTPS://Muj-Server.Example/ '), _vlastni);
      expect(normalizujOrigin('https://muj-server.example:443'), _vlastni);
      expect(
        normalizujOrigin('https://muj-server.example:8443'),
        '$_vlastni:8443',
      );
      expect(normalizujOrigin('http://10.0.2.2:18765'), 'http://10.0.2.2:18765');
    });

    test('⛔ cesta, dotaz, jméno v adrese, jiné schéma, prázdné', () {
      for (final v in [
        'https://x.example/api',
        'https://x.example/?a=1',
        'https://jmeno:heslo@x.example',
        'ftp://x.example',
        'x.example',
        '',
        null,
      ]) {
        expect(normalizujOrigin(v), isNull, reason: '$v');
      }
    });

    test('klíč účtu a opsaný klíč AccountScope sedí', () {
      expect(klicUctu(_vlastni, 7), '$_vlastni|7');
      expect(
        ServerConfigKlice.activeAccountUserId,
        AccountScope.prefKeyActiveAccountUserId,
      );
    });
  });

  group('Q2 — migrace z 1.36 (hlavní izolát)', () {
    test('aktualizace_z_1_36_bez_wipu_2026_10_27 — přihlášený bez uloženého '
        'serveru ⇒ adresa z buildu, zrcadlo, klíč účtu, značka', () async {
      final p = await _prefs({ServerConfigKlice.activeAccountUserId: 1});
      final v = await ServerConfig.migrujPokudTreba(
        p,
        zIzolatu: false,
        zBuildu: '$_build/',
      );
      expect(v, VysledekMigraceServeru.provedena);
      expect(p.getString(ServerConfigKlice.origin), _build);
      expect(p.getString(ServerConfigKlice.bgBackendUrl), _build);
      expect(p.getString(ServerConfigKlice.bgAccountKey), '$_build|1');
      expect(p.getString(ServerConfigKlice.activeAccountServer), _build);
      expect(p.getBool(ServerConfigKlice.migraceV1), isTrue);
      expect(p.getInt(ServerConfigKlice.activeAccountUserId), 1);
    });

    test('idempotentní: se značkou nic nepřepíše', () async {
      final p = await _prefs({
        ServerConfigKlice.activeAccountUserId: 1,
        ServerConfigKlice.migraceV1: true,
        ServerConfigKlice.origin: _vlastni,
      });
      final v = await ServerConfig.migrujPokudTreba(
        p,
        zIzolatu: false,
        zBuildu: _build,
      );
      expect(v, VysledekMigraceServeru.uzProbehla);
      expect(p.getString(ServerConfigKlice.origin), _vlastni);
    });

    test('build bez adresy ⇒ ⛔ nic se nezapíše ani nesmaže (DK11)', () async {
      final p = await _prefs({ServerConfigKlice.activeAccountUserId: 1});
      final v = await ServerConfig.migrujPokudTreba(
        p,
        zIzolatu: false,
        zBuildu: '',
      );
      expect(v, VysledekMigraceServeru.bezAdresy);
      expect(p.getBool(ServerConfigKlice.migraceV1), isNull);
      expect(p.getInt(ServerConfigKlice.activeAccountUserId), 1);
    });

    test('nacti: adresa do paměti (bez konfigurace v testu ⇒ null)', () async {
      final p = await _prefs({ServerConfigKlice.origin: _vlastni});
      await ServerConfig.nacti(prefs: p);
      expect(ServerConfig.origin, _vlastni);
      expect(ServerConfig.baseUrlProDio, _vlastni);
    });
  });

  group('A4 / O-4 — zrcadlo pro izolát', () {
    test('zrcadlo_adresy_pro_pozadi_2026_10_27 — uložení serveru zapíše '
        'bg_backend_url a klíč „server bez účtu"', () async {
      final p = await _prefs({
        ServerConfigKlice.bgAccountKey: '$_build|1',
      });
      await ServerConfig.ulozOrigin('$_vlastni/', prefs: p);
      expect(p.getString(ServerConfigKlice.bgBackendUrl), _vlastni);
      expect(p.getString(ServerConfigKlice.bgAccountKey), '$_vlastni|');
      expect(p.getBool(ServerConfigKlice.migraceV1), isTrue);
      expect(ServerConfig.origin, _vlastni);
    });

    test('izolat_nemigruje_po_zmene_serveru_2026_10_27 — se značkou a bez '
        'adresy ⇒ null (⛔ adresa z buildu, ⛔ požadavek)', () async {
      final p = await _prefs({
        ServerConfigKlice.activeAccountUserId: 1,
        ServerConfigKlice.migraceV1: true,
        ServerConfigKlice.bgBackendUrl: '',
      });
      final a = await ServerConfig.adresaProIzolat(p, zBuildu: _build);
      expect(a, isNull);
      expect(p.getString(ServerConfigKlice.bgBackendUrl), '');
    });

    test('aktualizace_bez_otevreni_appky_pozadi_alarmuje_2026_10_27 — izolát '
        'bez klíče účtu se chová jako 1.36 a migraci dokončí', () async {
      // Appka po aktualizaci ještě neotevřena: klíč účtu chybí.
      expect(
        ucetSeBehemVstupuZmenil(naZacatku: null, ted: '$_build|1'),
        isFalse,
        reason: 'chybějící klíč ⛔ nesmí umlčet alarm',
      );
      final p = await _prefs({ServerConfigKlice.activeAccountUserId: 1});
      final a = await ServerConfig.adresaProIzolat(p, zBuildu: _build);
      expect(a, _build);
      expect(p.getString(ServerConfigKlice.bgAccountKey), '$_build|1');
      expect(p.getBool(ServerConfigKlice.migraceV1), isTrue);
    });

    test('izolát bez účtu nic nemigruje, adresa jako 1.36', () async {
      final p = await _prefs({});
      final a = await ServerConfig.adresaProIzolat(p, zBuildu: _build);
      expect(a, _build);
      expect(p.getBool(ServerConfigKlice.migraceV1), isNull);
      expect(p.getString(ServerConfigKlice.bgAccountKey), isNull);
    });
  });

  group('VV-B10 — version-info', () {
    test('moduly jen bool; starší server bez modules ⇒ neznámo', () {
      final m = VersionInfoModuly.zJson({
        'min_supported_version': '1.0.0',
        'modules': {'registration': false, 'oura': true, 'divne': 'x'},
      });
      expect(m.znamo, isTrue);
      expect(m.registrace, isFalse);
      expect(m.modul('oura'), isTrue);
      expect(m.modul('divne'), isNull);
      final stary = VersionInfoModuly.zJson({'min_supported_version': '1'});
      expect(stary.znamo, isFalse);
      expect(stary.registrace, isNull);
    });

    test('GlucoBite server pozná podle min_supported_version', () {
      expect(jeOdpovedGlucoBite({'min_supported_version': '1.0.0'}), isTrue);
      expect(jeOdpovedGlucoBite({'status': 'ok'}), isFalse);
      expect(jeOdpovedGlucoBite('<html>'), isFalse);
    });
  });
}
