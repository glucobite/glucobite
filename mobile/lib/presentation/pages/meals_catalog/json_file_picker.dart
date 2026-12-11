import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Vybraný soubor (jen obsah + zobrazovaný název; ⛔ žádná cesta).
@immutable
class VybranySoubor {
  const VybranySoubor({required this.nazev, required this.bajty});

  final String nazev;
  final Uint8List bajty;
}

/// Výběr souboru selhal. [kod]: `unavailable` (nativní část chybí — starší
/// build), `too_large` (> 1 MiB), `error`.
class ChybaVyberuSouboru implements Exception {
  const ChybaVyberuSouboru(this.kod);

  final String kod;

  @override
  String toString() => 'ChybaVyberuSouboru($kod)';
}

/// ⭐ T2-C (T1-34): výběr souboru `.json` pro import katalogu.
///
/// `file_picker` v projektu není (a pubspec je sdílený) ⇒ výběr jde přes
/// vlastní kanál `com.glucobite/json_file` (Android `ACTION_OPEN_DOCUMENT`,
/// `JsonFilePickerPlugin.kt`). Nativní strana čte nejvýš 1 MiB + 1 bajt —
/// větší soubor se do paměti vůbec nenačte.
/// Když kanál v buildu chybí (`MissingPluginException`), obrazovka nabídne
/// „Vložit ze schránky" — ⛔ nic nepadá.
abstract class VyberSouboruJson {
  /// `null` = uživatel výběr zrušil.
  Future<VybranySoubor?> vybrat();
}

class KanalVyberSouboruJson implements VyberSouboruJson {
  const KanalVyberSouboruJson();

  static const MethodChannel _kanal = MethodChannel('com.glucobite/json_file');

  @override
  Future<VybranySoubor?> vybrat() async {
    try {
      final r = await _kanal.invokeMethod<Object?>('pickJson');
      if (r == null) return null;
      if (r is! Map) throw const ChybaVyberuSouboru('error');
      final bajty = r['bytes'];
      if (bajty is! Uint8List) throw const ChybaVyberuSouboru('error');
      final nazev = r['name'];
      return VybranySoubor(nazev: nazev is String ? nazev : '', bajty: bajty);
    } on MissingPluginException {
      throw const ChybaVyberuSouboru('unavailable');
    } on PlatformException catch (e) {
      if (e.code == 'TOO_LARGE') throw const ChybaVyberuSouboru('too_large');
      if (e.code == 'NO_PICKER') throw const ChybaVyberuSouboru('unavailable');
      throw const ChybaVyberuSouboru('error');
    }
  }
}

/// ⭐ Vlna „Tvůj server" (§3.7 c1, O-2 varianta A, 27. 10. 2026): uložení
/// souboru `.json` na místo, které člověk SÁM vybere (systémové „Uložit
/// jako", `ACTION_CREATE_DOCUMENT`) — TRVALÁ kopie, ⛔ mezipaměť appky.
///
/// Vrací obsah souboru ZPĚTNĚ PŘEČTENÝ z disku (nativní strana ho po zápisu
/// znovu otevře) ⇒ volající porovná, že se uložilo přesně to, co měl.
/// `null` = uživatel ukládání zrušil. Chyby jako [ChybaVyberuSouboru]:
/// `unavailable`, `too_large` (> 1 MiB), `error`.
abstract class UlozeniSouboruJson {
  Future<VybranySoubor?> ulozit({
    required String nazev,
    required Uint8List bajty,
  });
}

class KanalUlozeniSouboruJson implements UlozeniSouboruJson {
  const KanalUlozeniSouboruJson();

  static const MethodChannel _kanal = MethodChannel('com.glucobite/json_file');

  @override
  Future<VybranySoubor?> ulozit({
    required String nazev,
    required Uint8List bajty,
  }) async {
    try {
      final r = await _kanal.invokeMethod<Object?>(
        'saveJson',
        <String, Object?>{'name': nazev, 'bytes': bajty},
      );
      if (r == null) return null;
      if (r is! Map) throw const ChybaVyberuSouboru('error');
      final zpet = r['bytes'];
      if (zpet is! Uint8List) throw const ChybaVyberuSouboru('error');
      final jmeno = r['name'];
      return VybranySoubor(nazev: jmeno is String ? jmeno : nazev, bajty: zpet);
    } on MissingPluginException {
      throw const ChybaVyberuSouboru('unavailable');
    } on PlatformException catch (e) {
      if (e.code == 'TOO_LARGE') throw const ChybaVyberuSouboru('too_large');
      if (e.code == 'NO_PICKER') throw const ChybaVyberuSouboru('unavailable');
      throw const ChybaVyberuSouboru('error');
    }
  }
}
