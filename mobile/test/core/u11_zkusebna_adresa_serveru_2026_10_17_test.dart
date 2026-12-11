/// ════════════════════════════════════════════════════════════════════════
/// U11 Zkušebna (17. 10. 2026) — podmínka auditora Z-B: zkušební APK pro
/// emulátor míří na zkušební server, skutečná appka (release) tam, kam chce
/// majitel.
///
/// ⭐ PŘEPSÁNO 27. 10. 2026 (vlna „Tvůj server", Q1, K-VLNA-10) — ⛔ smazáno
/// nebylo. Smysl zůstává: *„release jen tam, kam chce majitel; zkušební APK
/// nikdy na produkci"*. Nový kontrakt (runbook §3.2, tvrzení N1–N7):
///   N1 build-apk.ps1 (release) vždy předá `--dart-define-from-file=
///      <kořen>\glucobite.config.json`, ⛔ `--dart-define=GB_API_BASE_URL`;
///      chybí / neplatný soubor ⇒ build STOP (⛔ výchozí adresa);
///   N2 release kontrola adresy odmítne http://, 10.0.2.2, localhost,
///      127.0.0.1;
///   N3 zkusebna/build-zkusebni-apk.ps1 NEČTE glucobite.config.json a dál
///      předává GB_API_BASE_URL=http://10.0.2.2:18765 (debug + `.zkusebna`);
///   N4 v mobile/lib není produkční doména ani jednou;
///   N5 `String.fromEnvironment('GB_API_BASE_URL')` čte jen server_config.dart;
///   N6 beze změny z U11: applicationId, podpis release, cleartext jen
///      v debug a jen 10.0.2.2 (skupina „Android" níž);
///   N7 build zapíše otisk originu (⛔ doménu) a porovná ho s minulým buildem.
///
/// PROČ BY TO NA KÓDU PŘED 27. 10. SPADLO
///   * `ApiConstants.baseUrl` měl produkční doménu jako `defaultValue` (N4);
///   * build-apk.ps1 nepředával žádný `--dart-define-from-file` (N1, N7);
///   * alarmová smyčka padala na adresu z buildu i po změně serveru.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/config/server_config.dart';

import '../_otisky_majitele.dart' as om;

/// ⭐ F0 A (majitel 3. 11. 2026): doména majitele jen jako osolené otisky
/// (⛔ hodnota v testu, `test/_otisky_majitele.dart`); adresa pro otisk
/// originu je vymyšlená.
const String _produkce = 'https://server.example.test';
const Set<String> _domena = {om.domena, om.domenaBezTld};

String _cti(String cesta) => File(cesta).readAsStringSync();

/// GENERALKA-1 (19. 11. 2026): veřejný klon (bez `docs/BACKLOG.md` a bez
/// nástroje exportu, jako K7-34) nenese soukromé nástroje majitele
/// `mobile/build-apk.ps1` a `zkusebna/`. Jejich kontroly se tam přeskočí
/// S DŮVODEM; veřejný builder `scripts/sestav-apk.ps1` hlídá test
/// „N1-veřejně" (běží všude). ⛔ V soukromém repu se nepřeskakuje nic —
/// chybějící soubor tam test shodí.
final bool _verejnyKlon =
    !File('../docs/BACKLOG.md').existsSync() && // export-t28: ok
        !File('../tools/export/export.py').existsSync(); // export-t28: ok

/// Důvod přeskočení ve veřejném klonu (jinak `false` = test běží).
Object _jenSoukrome(String soubor) => _verejnyKlon
    ? 'veřejný klon: soukromý $soubor není součástí exportu '
        '(veřejný builder hlídá test „N1-veřejně: scripts/sestav-apk.ps1")'
    : false;

/// Obsah bloku `nazev { … }` (první výskyt od [od]) podle párování závorek.
String _blok(String text, String nazev, {int od = 0}) {
  final i = text.indexOf(RegExp('\\b$nazev\\s*\\{'), od);
  expect(i, greaterThanOrEqualTo(0), reason: 'blok $nazev nenalezen');
  final start = text.indexOf('{', i);
  var hloubka = 0;
  for (var j = start; j < text.length; j++) {
    if (text[j] == '{') hloubka++;
    if (text[j] == '}') {
      hloubka--;
      if (hloubka == 0) return text.substring(start + 1, j);
    }
  }
  fail('blok $nazev neuzavřen');
}

Iterable<File> _dartVLib() => Directory('lib')
    .listSync(recursive: true)
    .whereType<File>()
    .where((f) => f.path.endsWith('.dart'));

void main() {
  group('U11 Z-B → vlna „Tvůj server" — adresa serveru (N1–N5, N7)', () {
    test('bez konfigurace je výchozí adresa PRÁZDNÁ ⇒ appka chce server '
        '(⛔ produkce natvrdo)', () {
      expect(ServerConfig.vychoziZBuildu, isNull);
    });

    test('N4: v mobile/lib není produkční doména ani jednou', () {
      final nalezy = <String>[
        for (final f in _dartVLib())
          if (om.najdi(f.readAsStringSync(), _domena).isNotEmpty) f.path,
      ];
      expect(nalezy, isEmpty);
    });

    test('N5: GB_API_BASE_URL čte jen server_config.dart', () {
      final nalezy = <String>[
        for (final f in _dartVLib())
          if (f.readAsStringSync().contains("'GB_API_BASE_URL'"))
            f.path.replaceAll(r'\', '/'),
      ];
      expect(nalezy, ['lib/core/config/server_config.dart']);
    });

    test('N1-veřejně: scripts/sestav-apk.ps1 předá jen '
        '--dart-define-from-file z glucobite.config.json a bez něj STOP', () {
      final ps = _cti('../scripts/sestav-apk.ps1');
      expect(
        ps,
        contains(
          'flutter build apk --release '
          '--dart-define-from-file=../glucobite.config.json',
        ),
      );
      expect(ps, isNot(contains('--dart-define=GB_API_BASE_URL')));
      expect(
        ps,
        contains(
          r"if (-not (Test-Path (Join-Path $Repo 'glucobite.config.json'))) "
          r'{ Die "Chybi glucobite.config.json',
        ),
      );
    });

    test('N1: build-apk.ps1 předá jen --dart-define-from-file '
        'z glucobite.config.json a bez souboru končí STOP', () {
      final ps = _cti('build-apk.ps1');
      expect(ps, contains("Join-Path \$RepoRoot 'glucobite.config.json'"));
      expect(ps, contains(r'--dart-define-from-file=$GbConfigPath'));
      expect(ps, contains(r'flutter build apk --release $GbDartDefine'));
      expect(
        ps,
        contains(
          r'flutter build apk --release --target-platform android-arm64 '
          r'$GbDartDefine',
        ),
      );
      expect(ps, isNot(contains('--dart-define=GB_API_BASE_URL')));
      expect(ps, contains(r'if (-not (Test-Path $GbConfigPath)) {'));
      expect(ps, contains('Die "glucobite.config.json nenalezen'));
    }, skip: _jenSoukrome('mobile/build-apk.ps1'),);

    test('N2: build-apk.ps1 odmítne http, 10.0.2.2, localhost, 127.0.0.1',
        () {
      final ps = _cti('build-apk.ps1');
      // BU-7 (29. 10. 2026): kotvy \A … \z — koncové \n už neprojde.
      expect(ps, contains(r"'\Ahttps://[A-Za-z0-9.-]+(:[0-9]{1,5})?\z'"));
      expect(
        ps,
        contains(r"'^https://(10\.0\.2\.2|localhost|127\.0\.0\.1)(:|$)'"),
      );
    }, skip: _jenSoukrome('mobile/build-apk.ps1'),);

    test('N2: appka v release odmítne http, 10.0.2.2, localhost, 127.0.0.1',
        () {
      // Stejné pravidlo v appce (pole „Server" v release).
      for (final a in [
        'http://glucobite.example',
        'https://10.0.2.2:18765',
        'https://localhost',
        'https://127.0.0.1:8443',
      ]) {
        expect(
          jePovolenyUzivatelskyOrigin(normalizujOrigin(a)!, ladici: false),
          isFalse,
          reason: a,
        );
      }
      expect(
        jePovolenyUzivatelskyOrigin('https://glucobite.example', ladici: false),
        isTrue,
      );
    });

    test('N3: zkušební build nečte glucobite.config.json a míří na 10.0.2.2',
        () {
      final ps = _cti('../zkusebna/build-zkusebni-apk.ps1'); // export-t28: ok
      expect(ps, isNot(contains('glucobite.config.json')));
      expect(ps, isNot(contains('dart-define-from-file')));
      expect(ps, contains("[string]\$Adresa = 'http://10.0.2.2:18765'"));
      expect(ps, contains('--dart-define=GB_API_BASE_URL=\$Adresa'));
      expect(ps, contains('flutter build apk --debug'));
    }, skip: _jenSoukrome('zkusebna/build-zkusebni-apk.ps1'),);

    test('N7: build zapíše a porovná OTISK originu (⛔ doménu)', () {
      final ps = _cti('build-apk.ps1');
      expect(ps, contains(r"Join-Path $RepoRoot 'logs\apk-otisk-originu.txt'"));
      expect(ps, contains(r'($GbMinulyOtisk -ne $GbOtisk)'));
      expect(ps, contains(r"$env:GB_POVOLIT_ZMENU_SERVERU -ne '1'"));
      expect(ps, contains(r'Set-Content -Path $GbOtiskSoubor -Value $GbOtisk'));
    }, skip: _jenSoukrome('mobile/build-apk.ps1'),);

    test('N7: otisk originu v appce (sha256, 12 znaků, ⛔ doména)', () {
      // Otisk = stejný algoritmus jako v appce (sha256, 12 znaků).
      expect(otiskOriginu(_produkce), hasLength(12));
      expect(otiskOriginu(_produkce), isNot(contains('server')));
    });

    test('alarmová smyčka: adresa jen ze ServerConfig, ⛔ vlastní fallback',
        () {
      final src = _cti('lib/core/services/background_cgm_service.dart');
      expect(src, isNot(contains('ApiConstants.baseUrl')));
      expect(src, isNot(contains('_prefBackendUrl) ??')));
      expect(
        'await ServerConfig.adresaProIzolat(prefs)'.allMatches(src).length,
        2,
      );
    });
  });

  group('U11 Z-B — Android: release beze změny, zkušebna jen debug', () {
    final gradle = _cti('android/app/build.gradle.kts');

    test('defaultConfig: applicationId z konfigurace / z otisku klíče', () {
      // VV-B8 (28. 10. 2026): applicationId z glucobite.config.json
      // (GB_APPLICATION_ID). RUN9-APP-ID (9. 11. 2026, varianta D): bez
      // klíče už NE com.glucobite.mobile, ale ID z otisku podpisového klíče
      // (android/gradle/gb-application-id.gradle; chování ověřuje skutečný Gradle
      // v scripts/tests/test_run9_app_id_varianta_d_2026_11_09.py).
      expect(
        _blok(gradle, 'defaultConfig'),
        contains('applicationId = gbApplicationId'),
      );
      expect(gradle, contains('apply(from = "../gradle/gb-application-id.gradle")'));
      expect(
        gradle,
        isNot(contains('val gbVychoziApplicationId = "com.glucobite.mobile"')),
      );
    });

    test('release: podpis přes signingConfigs „release", bez přípony', () {
      final buildTypes = _blok(gradle, 'buildTypes');
      final release = _blok(buildTypes, 'release');
      expect(release, contains('signingConfigs.getByName("release")'));
      expect(release, isNot(contains('applicationIdSuffix')));
      expect(release, isNot(contains('debuggable')));
    });

    test('přípona .zkusebna jen v debug a jen jednou', () {
      final debug = _blok(_blok(gradle, 'buildTypes'), 'debug');
      expect(debug, contains('applicationIdSuffix = ".zkusebna"'));
      expect('applicationIdSuffix'.allMatches(gradle).length, 1);
      expect(gradle, isNot(contains('productFlavors')));
    });

    test('hlavní manifest: název GlucoBite, cleartext nepovolen', () {
      final m = _cti('android/app/src/main/AndroidManifest.xml');
      expect(m, contains('android:label="GlucoBite"'));
      expect(m, isNot(contains('ZKUŠEBNA')));
      expect(m, isNot(contains('usesCleartextTraffic')));
      expect(
        m,
        contains('android:networkSecurityConfig="@xml/network_security_config"'),
      );
    });

    test('hlavní network config: cleartext zakázán, žádná výjimka', () {
      final c = _cti('android/app/src/main/res/xml/network_security_config.xml');
      expect(c, contains('cleartextTrafficPermitted="false"'));
      expect(c, isNot(contains('cleartextTrafficPermitted="true"')));
      expect(c, isNot(contains('10.0.2.2')));
    });

    test('debug network config: http jen na 10.0.2.2', () {
      final c =
          _cti('android/app/src/debug/res/xml/network_security_config.xml');
      expect('cleartextTrafficPermitted="true"'.allMatches(c).length, 1);
      final domeny = RegExp(r'<domain[^>]*>([^<]+)</domain>')
          .allMatches(c)
          .map((m) => m.group(1)!.trim())
          .toList();
      expect(domeny, ['10.0.2.2']);
      expect(c, contains('<base-config cleartextTrafficPermitted="false">'));
    });

    test('debug manifest: viditelně jiný název GlucoBite ZKUŠEBNA', () {
      final m = _cti('android/app/src/debug/AndroidManifest.xml');
      expect(m, contains('android:label="GlucoBite ZKUŠEBNA"'));
      expect(m, contains('tools:replace="android:label"'));
      expect(m, isNot(contains('usesCleartextTraffic')));
    });

    test('profile source set nemá vlastní network config (= hlavní)', () {
      expect(
        File('android/app/src/profile/res/xml/network_security_config.xml')
            .existsSync(),
        isFalse,
      );
    });
  });

  // ⭐ A2 / VV-B5 (29. 10. 2026): záložní host App Linku v gradlu byla
  // doména majitele ⇒ neutrální `glucobite.example`; komentáře v manifestu
  // bez domény. Dnes spadne (gradle + manifest ji mají) → po opravě projde.
  group('A2 — v mobile/android není produkční doména', () {
    const pripony = <String>[
      '.kts',
      '.gradle',
      '.xml',
      '.kt',
      '.java',
      '.pro',
      '.properties',
    ];
    bool vynechat(String cesta) {
      final c = cesta.replaceAll(r'\', '/');
      return c.contains('/build/') ||
          c.contains('/.gradle/') ||
          c.contains('/.cxx/') ||
          c.endsWith('local.properties') ||
          c.endsWith('key.properties');
    }

    test('a2_android_bez_produkcni_domeny_2026_10_29', () {
      final nalezy = <String>[
        for (final f in Directory('android')
            .listSync(recursive: true)
            .whereType<File>()
            .where((f) => pripony.any(f.path.endsWith))
            .where((f) => !vynechat(f.path)))
          if (om.najdi(f.readAsStringSync(), _domena).isNotEmpty) f.path,
      ];
      expect(nalezy, isEmpty);
    });

    test('a2_zalozni_host_app_linku_je_neutralni_2026_10_29', () {
      final g = _cti('android/app/build.gradle.kts');
      expect(g, contains('val gbVychoziAppLinkHost = "glucobite.example"'));
      // Release host dál z konfigurace (GB_API_BASE_URL), stejný tvar jako
      // kontrola v build-apk.ps1 ⇒ pro majitele beze změny.
      expect(g, contains('gbConfig["GB_API_BASE_URL"]'));
      expect(g, contains(r'Regex("^https://([A-Za-z0-9.-]+)(:[0-9]{1,5})?$")'));
      final m = _cti('android/app/src/main/AndroidManifest.xml');
      expect(m, contains(r'android:host="${gbAppLinkHost}"'));
    });
  });
}
