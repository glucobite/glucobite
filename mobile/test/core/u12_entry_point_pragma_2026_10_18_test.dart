/// ════════════════════════════════════════════════════════════════════════
/// U12 / K-U11-1 (18. 10. 2026) — vstupní body pro nativní kód musí mít
/// `@pragma('vm:entry-point')` tak, jak to Dart VM v release opravdu chce.
///
/// ROZHODNUTÍ MAJITELE 18. 10. 2026: „R1 - A" — jediná změna v alarmové
/// cestě je anotace třídy `BackgroundCgmService`.
///
/// PROČ: plugin `flutter_background_service_android` předá `onStart:` jako
/// handle; engine ho v novém isolátu dohledá (`callback_cache.cc` →
/// `Dart_GetClass`) a VM s `verify_entry_points` (výchozí `true`, platí
/// i v release) pustí STATICKOU METODU jen tehdy, když má pragma i její
/// TŘÍDA. Zkušebna U11 (B6): logcat „To access '…::BackgroundCgmService'
/// from native code, it must be annotated." ⇒ nativní služba běžela, ale
/// Dart smyčka (60s kontrola alarmů, 5min sync) se nikdy nespustila (B1).
///
/// CO TEST HLÍDÁ (obecně, ne jen jeden soubor): projde `mobile/lib`,
/// najde registrace callbacků, které spouští nativní strana v jiném isolátu
///   * `onStart:` / `onForeground:` / `onBackground:` / `onIosBackground:`
///     (flutter_background_service),
///   * `Workmanager().initialize(X)` (WorkManager),
///   * `onDidReceiveBackgroundNotificationResponse:` (notifikace na pozadí),
/// a pro každý ověří: top-level funkce s pragmou, NEBO statická metoda
/// s pragmou, jejíž TŘÍDA má pragmu taky. Uzávěr (lambda) neprojde nikdy.
///
/// DNES SPADNE (před U12): `BackgroundCgmService._onStart` má pragmu jen na
/// metodě, třída `BackgroundCgmService` ne. PO OPRAVĚ PROJDE.
///
///     cd mobile && flutter test test/core/u12_entry_point_pragma_2026_10_18_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

const String _pragma = "@pragma('vm:entry-point')";

/// Registrace: (soubor, název parametru, výraz za dvojtečkou).
class _Registrace {
  _Registrace(this.soubor, this.druh, this.vyraz);
  final String soubor;
  final String druh;
  final String vyraz;
  @override
  String toString() => '$soubor: $druh $vyraz';
}

/// Definice funkce / metody nalezená ve zdroji.
class _Definice {
  _Definice({
    required this.soubor,
    required this.nazev,
    required this.staticka,
    required this.maPragmu,
    required this.trida,
    required this.tridaMaPragmu,
  });
  final String soubor;
  final String nazev;
  final bool staticka;
  final bool maPragmu;
  final String? trida;
  final bool tridaMaPragmu;
}

Map<String, String> _zdroje() {
  final out = <String, String>{};
  for (final f in Directory('lib').listSync(recursive: true)) {
    if (f is! File || !f.path.endsWith('.dart')) continue;
    final p = f.path.replaceAll(r'\', '/');
    if (p.endsWith('.g.dart') || p.contains('/l10n/app_localizations')) {
      continue;
    }
    out[p] = f.readAsStringSync();
  }
  return out;
}

final RegExp _reParam = RegExp(
  r'\b(onStart|onForeground|onBackground|onIosBackground|'
  // Hodnota = identifikátor (i `Trida.metoda`) ukončený čárkou / závorkou /
  // koncem řádku. Text v řetězci („onStart: monitoring není…") neprojde.
  r'onDidReceiveBackgroundNotificationResponse)\s*:\s*'
  r'(?:([A-Za-z_][\w.]*)\s*[,)]|(\([^)]*\)\s*(?:async\s*)?(?:=>|\{)))',
);
final RegExp _reWorkmanager =
    RegExp(r'Workmanager\(\)\s*\.initialize\(\s*([^,\n)]+)');
List<_Registrace> _najdiRegistrace(Map<String, String> zdroje) {
  final out = <_Registrace>[];
  // Celý soubor najednou: hodnota bývá i na dalším řádku
  // (`onDidReceiveBackgroundNotificationResponse:\n  onBackground…`).
  bool vKomentari(String src, int offset) {
    final zacatek = src.lastIndexOf('\n', offset) + 1;
    return src.substring(zacatek, offset).trimLeft().startsWith('//');
  }

  zdroje.forEach((soubor, src) {
    for (final m in _reParam.allMatches(src)) {
      if (vKomentari(src, m.start)) continue;
      out.add(
        _Registrace(soubor, m.group(1)!, (m.group(2) ?? m.group(3)!).trim()),
      );
    }
    for (final m in _reWorkmanager.allMatches(src)) {
      if (vKomentari(src, m.start)) continue;
      out.add(_Registrace(soubor, 'Workmanager.initialize', m.group(1)!.trim()));
    }
  });
  return out;
}

/// Má deklarace na řádku [index] pragmu v bloku anotací / komentářů nad sebou?
bool _maPragmuNad(List<String> radky, int index) {
  for (var i = index - 1; i >= 0; i--) {
    final t = radky[i].trim();
    if (t.isEmpty) return false;
    if (t.startsWith(_pragma)) return true;
    if (t.startsWith('@') || t.startsWith('//')) continue;
    return false;
  }
  return false;
}

List<_Definice> _najdiDefinice(Map<String, String> zdroje, String nazev) {
  final out = <_Definice>[];
  final reDef = RegExp(
    r'^(\s*)(static\s+)?(?:Future<[^>]*>|void|[A-Za-z_][\w<>?]*)\s+' +
        RegExp.escape(nazev) +
        r'\s*\(',
  );
  final reTrida = RegExp(
    r'^(?:abstract\s+|final\s+|base\s+|sealed\s+)*class\s+([A-Za-z_]\w*)',
  );
  zdroje.forEach((soubor, src) {
    final radky = src.split('\n');
    for (var i = 0; i < radky.length; i++) {
      final m = reDef.firstMatch(radky[i]);
      if (m == null) continue;
      final odsazeni = m.group(1)!.length;
      final staticka = m.group(2) != null;
      String? trida;
      var tridaMaPragmu = false;
      if (odsazeni > 0) {
        for (var j = i - 1; j >= 0; j--) {
          final mt = reTrida.firstMatch(radky[j]);
          if (mt != null) {
            trida = mt.group(1);
            tridaMaPragmu = _maPragmuNad(radky, j);
            break;
          }
        }
      }
      out.add(_Definice(
        soubor: soubor,
        nazev: nazev,
        staticka: staticka,
        maPragmu: _maPragmuNad(radky, i),
        trida: trida,
        tridaMaPragmu: tridaMaPragmu,
      ),);
    }
  });
  return out;
}

/// Prázdný seznam = v pořádku; jinak popis, co chybí.
List<String> _zkontroluj(_Registrace r, Map<String, String> zdroje) {
  final vyraz = r.vyraz;
  if (vyraz.contains('(') || vyraz.contains('=>') || vyraz.contains('{')) {
    return ['$r — uzávěr nejde volat z nativního kódu; použij pojmenovanou '
        'funkci s pragmou'];
  }
  final nazev = vyraz.split('.').last.trim();
  final defs = _najdiDefinice(zdroje, nazev);
  if (defs.isEmpty) return ['$r — definice „$nazev" se v lib/ nenašla'];
  final chyby = <String>[];
  for (final d in defs) {
    if (!d.maPragmu) {
      chyby.add('$r — ${d.soubor}: „$nazev" nemá $_pragma');
    }
    if (d.trida != null) {
      if (!d.staticka) {
        chyby.add('$r — ${d.soubor}: „$nazev" je metoda instance třídy '
            '${d.trida}; nativní kód umí jen top-level nebo static');
      }
      if (!d.tridaMaPragmu) {
        chyby.add('$r — ${d.soubor}: třída ${d.trida} (kvůli static '
            '„$nazev") nemá $_pragma — Dart VM v release volání odmítne '
            '(„must be annotated")');
      }
    }
  }
  return chyby;
}

void main() {
  final zdroje = _zdroje();
  final registrace = _najdiRegistrace(zdroje);

  group('U12 K-U11-1 — vstupní body pro nativní kód (18. 10. 2026)', () {
    test('test_najde_vsechny_zname_registrace_2026_10_18', () {
      // Pojistka, ať test nemůže projít naprázdno (rozbitý regex = 0 nálezů).
      final vyrazy = registrace.map((r) => r.vyraz).toSet();
      expect(vyrazy, contains('_onStart'), reason: '$registrace');
      expect(vyrazy, contains('cgmWorkmanagerDispatcher'), reason: '$registrace');
      expect(
        vyrazy,
        contains('onBackgroundNotificationResponse'),
        reason: '$registrace',
      );
    });

    test(
        'test_kazdy_callback_z_nativniho_kodu_ma_pragmu_i_na_tride_2026_10_18',
        () {
      final chyby = <String>[
        for (final r in registrace) ..._zkontroluj(r, zdroje),
      ];
      expect(chyby, isEmpty, reason: chyby.join('\n'));
    });

    test('test_trida_background_cgm_service_ma_pragmu_2026_10_18', () {
      final src = zdroje['lib/core/services/background_cgm_service.dart']!;
      final radky = src.split('\n');
      final i = radky.indexWhere((l) => l.startsWith('class BackgroundCgmService '));
      expect(i, greaterThan(0));
      expect(_maPragmuNad(radky, i), isTrue);
      // Metoda `_onStart` pragmu má dál (dvojitá pojistka).
      final j = radky.indexWhere(
        (l) => l.contains('static void _onStart(ServiceInstance service)'),
      );
      expect(j, greaterThan(i));
      expect(_maPragmuNad(radky, j), isTrue);
    });

    test('test_kontrola_odhali_chybejici_pragmu_tridy_2026_10_18', () {
      // Samotná kontrola musí stav PŘED U12 opravdu chytit (dnes spadne).
      const pred = '''
class Sluzba {
  @pragma('vm:entry-point')
  static void _start(Object s) {}
  void nastav() { x(onStart: _start); }
}
''';
      final falesne = {'lib/x.dart': pred};
      final chyby = _zkontroluj(
        _Registrace('lib/x.dart', 'onStart', '_start'),
        falesne,
      );
      expect(chyby, hasLength(1));
      expect(chyby.single, contains('třída Sluzba'));
      final po = {'lib/x.dart': "@pragma('vm:entry-point')\n$pred"};
      expect(
        _zkontroluj(_Registrace('lib/x.dart', 'onStart', '_start'), po),
        isEmpty,
      );
    });
  });
}
