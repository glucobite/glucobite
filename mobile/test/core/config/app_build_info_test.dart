import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/config/app_build_info.dart';

/// ⭐ **Pojistka proti tichému rozjezdu verze.**
///
/// Do 2. 9. 2026 byla verze zapsaná na pěti místech ve čtyřech souborech
/// a **dvě z nich se opravdu rozešla**: crash reporter a diagnostika hlásily
/// `1.0.1+2`, ale obrazovka Nastavení a Debug jen `1.0.1`. Tester tedy četl
/// jiné číslo, než jaké šlo do dohledu — a při hledání poruchy to lhalo
/// oběma směry.
///
/// Teď je zdroj jediný ([AppBuildInfo]) a tenhle test hlídá, že se **nerozejde
/// s `pubspec.yaml`**. ⇒ Když někdo příště zvedne verzi jen na jednom místě,
/// spadnou testy, ne tester.
void main() {
  group('AppBuildInfo × pubspec.yaml', () {
    late String pubspecVersion; // celý řetězec za `version:`, např. `1.0.1+2`

    setUpAll(() {
      final file = _findPubspec();
      expect(
        file,
        isNotNull,
        reason: 'pubspec.yaml se nenašel — test nemá co porovnávat',
      );
      final line = file!
          .readAsLinesSync()
          .map((l) => l.trimRight())
          // ⛔ Nesmí chytit `version:` zanořené pod závislostí — bere se jen
          // klíč na nulovém odsazení, tedy verze balíčku.
          .firstWhere(
            (l) => RegExp(r'^version:\s*\S').hasMatch(l),
            orElse: () => '',
          );
      expect(line, isNotEmpty, reason: 'v pubspec.yaml chybí klíč `version:`');
      pubspecVersion = line.split(':')[1].trim();
    });

    test('semver jádro sedí s `version:` v pubspec.yaml', () {
      expect(
        AppBuildInfo.version,
        equals(pubspecVersion.split('+').first),
        reason: 'AppBuildInfo.version se rozešel s pubspec.yaml — '
            'při bumpu se mění OBĚ místa (pubspec.yaml + app_build_info.dart)',
      );
    });

    test('build číslo (+N) sedí s `version:` v pubspec.yaml', () {
      final parts = pubspecVersion.split('+');
      expect(
        parts.length,
        equals(2),
        reason: 'APK musí mít VŽDY build číslo `+N` — Android podle něj pozná '
            'aktualizaci a v dohledu se bez něj neodliší, kdo co má',
      );
      expect(
        AppBuildInfo.build,
        equals(parts[1]),
        reason: 'AppBuildInfo.build se rozešel s pubspec.yaml',
      );
    });

    test('fullVersion je přesně to, co je v pubspec.yaml', () {
      expect(AppBuildInfo.fullVersion, equals(pubspecVersion));
    });

    test('display je fullVersion (release) nebo fullVersion+"-dev" (debug)', () {
      // Testy běží v debug módu (kDebugMode == true), takže se očekává `-dev`.
      // Podmínka se ale píše obecně, aby test nelhal, kdyby se sada někdy
      // pustila v profile/release.
      expect(
        AppBuildInfo.display,
        anyOf(
          equals(AppBuildInfo.fullVersion),
          equals('${AppBuildInfo.fullVersion}-dev'),
        ),
      );
      expect(AppBuildInfo.display, startsWith(AppBuildInfo.fullVersion));
    });

    test('patička menu ukazuje SKUTEČNOU verzi, ⛔ ne označení designu', () {
      // 🪤 8. 9. 2026: pod menu stálo natvrdo `'GlucoBite · V3'`.
      //
      // `V3` bylo označení DESIGNU (tmavý motiv, nové rozvržení) — ⛔ jenže
      // na patičce pod menu to nikdo jinak než jako verzi nepřečte.
      // ⇒ Uživatel četl „V3", zatímco appka byla `1.1.0+3`. **Čtvrté číslo,
      // které se tvářilo jako verze a bylo jediné špatně.**
      //
      // ⛔ Test výš (`zrcadla verze`) tohle NECHYTIL a chytit nemohl:
      // hledá řetězce ve tvaru semveru, a `'GlucoBite · V3'` semver není.
      // ⇒ Tenhle test hlídá to druhé — že se na místě, kde uživatel čeká
      // verzi, opravdu ptáme AppBuildInfo.
      final lib = _findLibDir();
      if (lib == null) return; // sandbox bez zdrojáků → nic netvrdit
      final menu = File(
        '${lib.path}${Platform.pathSeparator}presentation'
        '${Platform.pathSeparator}pages'
        '${Platform.pathSeparator}menu'
        '${Platform.pathSeparator}menu_page.dart',
      );
      if (!menu.existsSync()) return;
      final text = menu.readAsStringSync();

      expect(
        text.contains('AppBuildInfo.display'),
        isTrue,
        reason: 'Patička v menu musí brát verzi z AppBuildInfo — '
            '⛔ ne z konstanty, kterou nikdo neaktualizuje.',
      );
      expect(
        text.contains("'GlucoBite · V3'"),
        isFalse,
        reason: '⛔ Označení designu na místě verze. Uživatel to přečte '
            'jako verzi aplikace a bude to jediné číslo, které nesedí.',
      );
    });

    test('zrcadla verze v lib/ zmizela — číslo je JEN v AppBuildInfo', () {
      final lib = _findLibDir();
      if (lib == null) return; // sandbox bez zdrojáků → nic netvrdit
      final needle = RegExp(r"'\d+\.\d+\.\d+(\+\d+)?(-dev)?'");
      final offenders = <String>[];
      for (final f in lib.listSync(recursive: true).whereType<File>()) {
        if (!f.path.endsWith('.dart')) continue;
        if (f.path.endsWith('app_build_info.dart')) continue; // zdroj pravdy
        if (f.path.contains('${Platform.pathSeparator}l10n${Platform.pathSeparator}')) {
          continue; // generované překlady
        }
        final text = f.readAsStringSync();
        for (final m in needle.allMatches(text)) {
          // Zajímají jen řetězce, které vypadají jako VERZE TÉHLE APLIKACE.
          if (m.group(0) == "'${AppBuildInfo.version}'" ||
              m.group(0) == "'${AppBuildInfo.fullVersion}'" ||
              m.group(0) == "'${AppBuildInfo.display}'") {
            offenders.add('${f.path}: ${m.group(0)}');
          }
        }
      }
      expect(
        offenders,
        isEmpty,
        reason: 'Verze aplikace se v kódu znovu zrcadlí. ⛔ Jediné místo je '
            'AppBuildInfo:\n${offenders.join('\n')}',
      );
    });
  });
}

File? _findPubspec() => _findUp('pubspec.yaml');
Directory? _findLibDir() {
  final marker = _findUp('pubspec.yaml');
  if (marker == null) return null;
  final lib = Directory('${marker.parent.path}${Platform.pathSeparator}lib');
  return lib.existsSync() ? lib : null;
}

/// `flutter test` spouští z kořene balíčku, ale nespoléhej na to — projdi
/// pár úrovní nahoru.
File? _findUp(String name) {
  var dir = Directory.current;
  for (var i = 0; i < 5; i++) {
    final f = File('${dir.path}${Platform.pathSeparator}$name');
    if (f.existsSync()) return f;
    final parent = dir.parent;
    if (parent.path == dir.path) break;
    dir = parent;
  }
  return null;
}
