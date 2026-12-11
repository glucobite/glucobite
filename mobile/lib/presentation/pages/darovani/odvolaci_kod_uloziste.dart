import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// F9 — kopie odvolacího kódu v zabezpečeném úložišti telefonu.
///
/// ⭐ Ukládá se AUTOMATICKY hned po zapnutí darování (majitel 23. 10. 2026,
/// Q4 „ano"); stránka stavu ho umí jen ZOBRAZIT. Po odvolání se maže.
/// ⛔ Kód se nikam neloguje. ⛔ Nesouvisí s alarmy ani výpočtem dávky.
///
/// ⚠️ Klíč [klic] patří k ÚČTU ⇒ je i v `AccountSwitchCleanup.trezorOsobni`
/// (přepnutí účtu ho smaže; hlídá test `darovani_odvolani_2026_10_23`).
class OdvolaciKodUloziste {
  OdvolaciKodUloziste({FlutterSecureStorage? trezor})
      : _trezor = trezor ?? const FlutterSecureStorage();

  final FlutterSecureStorage _trezor;

  static const String klic = 'donation_revocation_code';

  /// Uloží kód. Vrací `false` při chybě (⛔ nikdy nevyhazuje).
  Future<bool> uloz(String kod) async {
    try {
      await _trezor.write(key: klic, value: kod);
      return true;
    } catch (e) {
      debugPrint('[Darovani] ulozeni kodu selhalo: ${e.runtimeType}');
      return false;
    }
  }

  /// Uložený kód, nebo `null` (není / nejde přečíst).
  Future<String?> nacti() async {
    try {
      final v = await _trezor.read(key: klic);
      return v != null && v.isNotEmpty ? v : null;
    } catch (_) {
      return null;
    }
  }

  Future<bool> jeUlozen() async {
    try {
      final v = await _trezor.read(key: klic);
      return v != null && v.isNotEmpty;
    } catch (_) {
      return false;
    }
  }

  Future<void> smaz() async {
    try {
      await _trezor.delete(key: klic);
    } catch (e) {
      debugPrint('[Darovani] smazani kodu selhalo: ${e.runtimeType}');
    }
  }
}
