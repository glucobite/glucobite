/// ════════════════════════════════════════════════════════════════════════
/// 🔴 R1 — brána tokenu (vlna 27. 10. 2026, Q4, A1 / A2 / A3 / A6).
///
/// Majitel Q4: *„ok"* — číst CGM bez tokenu NAŠEHO serveru jen při poruše
/// úložiště nebo při síťové / 5xx / 429 chybě obnovy se zrcadlem refresh
/// tokenu; ⛔ odhlášen, ⛔ 401/403, ⛔ změna účtu během tiku.
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE" (stav 1.36): `_bgSyncCGM` při
/// `resolvedBackendToken == null` udělal `return` HNED po zápisu příznaku
/// — Libre se vůbec nepřečetlo a alarm nepřišel; obnova vracela jen `null`
/// (síť = odhlášení); `smiCistCgmBezTokenu`, `klasifikujObnovu` ani kontrola
/// `bg_account_key` neexistovaly.
///
/// ⚠️ Smyčka sama (5 600 řádků, pluginy) se v unit testu nespouští — testuje
/// se čistá rozhodovací logika + zapojení ve zdrojáku (vzor U11 / U12).
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

String get _src =>
    File('lib/core/services/background_cgm_service.dart').readAsStringSync();

/// Tělo statické metody `nazev` (od signatury po další `static ` na úrovni
/// třídy) — stačí na kontrolu pořadí volání.
String _telo(String nazev) {
  final s = _src;
  final i = s.indexOf('static Future<void> $nazev() async {');
  expect(i, greaterThanOrEqualTo(0), reason: '$nazev nenalezena');
  final konec = s.indexOf('\n  static ', i + 10);
  return s.substring(i, konec < 0 ? s.length : konec);
}

void main() {
  bool smi(
    VysledekObnovyNaPozadi o, {
    bool uloziste = false,
    bool zrcadlo = true,
    bool zmena = false,
  }) =>
      BackgroundCgmService.smiCistCgmBezTokenu(
        obnova: o,
        poruchaUloziste: uloziste,
        maZrcadloRefreshTokenu: zrcadlo,
        ucetSeZmenil: zmena,
      );

  group('A1 — kdy číst CGM bez tokenu', () {
    test('smycka_bez_tokenu_serveru_2026_10_27 — server dole (síť / 5xx) '
        '+ zrcadlo refresh tokenu ⇒ číst a alarmovat', () {
      expect(smi(VysledekObnovyNaPozadi.sit), isTrue);
      expect(smi(VysledekObnovyNaPozadi.sit, zrcadlo: false), isFalse);
    });

    test('smycka_odhlasen_nic_2026_10_27 — chybí refresh token ⇒ ⛔ číst', () {
      expect(smi(VysledekObnovyNaPozadi.bezRefreshTokenu), isFalse);
    });

    test('smycka_obnova_401_nic_2026_10_27 — server odhlásil ⇒ ⛔ číst', () {
      expect(smi(VysledekObnovyNaPozadi.odmitnuto), isFalse);
      expect(smi(VysledekObnovyNaPozadi.jinaChyba), isFalse);
    });

    test('smycka_porucha_uloziste_alarm_2026_10_27 — nečitelné úložiště ⇒ '
        'číst a alarmovat (příznak secure_storage_unreadable dál)', () {
      expect(smi(VysledekObnovyNaPozadi.uloziste), isTrue);
      expect(
        smi(VysledekObnovyNaPozadi.bezRefreshTokenu, uloziste: true),
        isTrue,
      );
      expect(
        BackgroundCgmService.classifyMissingBackendToken(
          secureReadFailed: true,
        ).code,
        'secure_storage_unreadable',
      );
    });

    test('změna účtu během tiku ⇒ ⛔ nikdy', () {
      expect(smi(VysledekObnovyNaPozadi.sit, zmena: true), isFalse);
      expect(smi(VysledekObnovyNaPozadi.uloziste, zmena: true), isFalse);
    });
  });

  group('A2 — výsledek obnovy jako typ', () {
    test('obnova_na_pozadi_rozlisi_sit_a_odmitnuti_2026_10_27', () {
      VysledekObnovyNaPozadi k(int? kod) =>
          BackgroundCgmService.klasifikujObnovu(httpStatus: kod);
      expect(k(200), VysledekObnovyNaPozadi.ok);
      expect(k(401), VysledekObnovyNaPozadi.odmitnuto);
      expect(k(403), VysledekObnovyNaPozadi.odmitnuto);
      expect(k(500), VysledekObnovyNaPozadi.sit);
      expect(k(503), VysledekObnovyNaPozadi.sit);
      expect(k(429), VysledekObnovyNaPozadi.sit);
      expect(k(null), VysledekObnovyNaPozadi.sit, reason: 'timeout / socket');
      expect(k(404), VysledekObnovyNaPozadi.jinaChyba);
      expect(
        BackgroundCgmService.klasifikujObnovu(chybiRefreshToken: true),
        VysledekObnovyNaPozadi.bezRefreshTokenu,
      );
      expect(
        BackgroundCgmService.klasifikujObnovu(
          chybiRefreshToken: true,
          poruchaUloziste: true,
        ),
        VysledekObnovyNaPozadi.uloziste,
      );
    });
  });

  group('zapojení v _bgSyncCGM', () {
    test('bez tokenu se NEkončí před čtením Libre; brána R1 rozhoduje', () {
      final t = _telo('_bgSyncCGM');
      expect(t, contains('smiCistCgmBezTokenu('));
      // 🔌 Vlna Syai (fáze 2, pokyn koordinátora): lokální zdroj = Libre
      // NEBO zapnuté Syai (Syai-only bez tokenu jinak nečte).
      expect(t, contains('if (!smi || !maLokalniZdroj) return;'));
      expect(t, contains('final bool maLokalniZdroj = hasLlu || syai.zapnuto;'));
      // Příznak „server" dál svítí (banner + notifikace beze změny).
      expect(t, contains('await _markBackendTokenUnavailable(prefs, verdict.code);'));
      // Push / serverové dotazy bez tokenu ⛔.
      expect(t, contains('if (backendToken == null || pushUrl == null) {'));
      expect(t, contains("if (serverToken == null) return 'no_backend_token';"));
      expect(t, isNot(contains('ApiConstants.baseUrl')));
    });

    test('pozadi_bez_adresy_libre_dal_2026_10_27 (A6) — kód '
        'no_server_configured, Libre přímo dál', () {
      final t = _telo('_bgSyncCGM');
      expect(
        t,
        contains("await _markBackendTokenUnavailable(prefs, 'no_server_configured');"),
      );
      expect(t, contains('final smi = backendUrl == null'));
      expect(t, contains("if (url == null) return 'no_server_configured';"));
    });

    test('pořadí: brána R1 je PŘED alarmy, push AŽ PO nich', () {
      final t = _telo('_bgSyncCGM');
      final brana = t.indexOf('smiCistCgmBezTokenu(');
      final alarm = t.indexOf('await checkGlucoseAlarm(');
      final push = t.indexOf('var pushResp = await doPush(backendToken);');
      expect(brana, greaterThan(0));
      expect(alarm, greaterThan(brana));
      expect(push, greaterThan(alarm));
    });
  });

  group('A3 — klíč účtu v izolátu (K-VLNA-4)', () {
    test('prepnuti_uctu_behem_tiku_bez_alarmu_2026_10_27', () {
      expect(
        ucetSeBehemVstupuZmenil(naZacatku: 'https://a|1', ted: 'https://a|2'),
        isTrue,
      );
      final t = _telo('_bgSyncCGM');
      final zachyceni = t.indexOf(
        'final ucetNaZacatku = ServerConfig.klicUctuIzolatu(prefs);',
      );
      final kontrola = t.indexOf('if (await ucetSeZmenil()) {');
      final alarm = t.indexOf('await checkGlucoseAlarm(');
      expect(zachyceni, greaterThan(0));
      expect(kontrola, greaterThan(zachyceni));
      expect(alarm, greaterThan(kontrola), reason: 'kontrola PŘED alarmem');
      expect(
        t,
        contains('} else if (await ucetSeZmenil()) {'),
        reason: 'kontrola i PŘED pushem',
      );
    });

    test('zmena_serveru_behem_tiku_bez_alarmu_2026_10_27', () {
      expect(
        ucetSeBehemVstupuZmenil(naZacatku: 'https://a|1', ted: 'https://b|'),
        isTrue,
      );
      expect(
        ucetSeBehemVstupuZmenil(naZacatku: 'https://a|1', ted: 'https://a|1'),
        isFalse,
      );
    });

    test('prepnuti_uctu_behem_kontroly_alarmu_bez_alarmu_2026_10_27 '
        '(60s časovač + WorkManager runAlarmCheckOnce)', () {
      final t = _telo('_checkAlarms');
      final zachyceni = t.indexOf(
        'final ucetNaZacatku = ServerConfig.klicUctuIzolatu(prefs);',
      );
      final kontrola = t.indexOf('if (ucetSeBehemVstupuZmenil(');
      final notifikace = t.indexOf('await _showNotification(');
      expect(zachyceni, greaterThan(0));
      expect(kontrola, greaterThan(zachyceni));
      expect(notifikace, greaterThan(kontrola));
      // WorkManager i FGS volají tytéž vstupy.
      expect(
        _src,
        contains('static Future<void> runBackgroundFetchOnce() => _bgSyncCGM();'),
      );
      expect(
        _src,
        contains('static Future<void> runAlarmCheckOnce() => _checkAlarms();'),
      );
    });
  });
}
