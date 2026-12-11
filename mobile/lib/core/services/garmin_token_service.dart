import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// M144: Centralized management of Garmin CIQ device token.
///
/// B4 (audit 2026-07): token je 365denní JWT vázaný na účet. Ukládáme ho do
/// flutter_secure_storage (Android Keystore), NE do nešifrovaných
/// SharedPreferences. Read-path je jen v hlavním isolate (nastavovací
/// obrazovka + denní údržba přes GetIt) — na hodinky se token dostane tak, že
/// ho uživatel RUČNĚ zkopíruje z UI do CIQ widgetu, takže žádný background
/// isolate token nečte a secure storage plně stačí. Starý token uložený dřív
/// ve SharedPreferences se při prvním čtení jednorázově zmigruje.
/// Auto-renewal check: renews when <=30 days remain.
class GarminTokenService {
  GarminTokenService({required Dio dio, FlutterSecureStorage? secureStorage})
      : _dio = dio,
        _secureStorage = secureStorage ?? const FlutterSecureStorage();

  // B4: klíče v secure storage (dřív SharedPreferences).
  static const String _tokenKey = 'garmin_device_token';
  static const String _expiryKey = 'garmin_token_expiry';
  static const int _renewDaysBeforeExpiry = 30;
  static const int _tokenValidityDays = 365;

  final Dio _dio;
  final FlutterSecureStorage _secureStorage;

  // B4: jednorázová migrace ze SharedPreferences → secure storage (1×/proces).
  bool _legacyMigrationDone = false;

  /// B4: přesun starého tokenu ze SharedPreferences do secure storage.
  /// Idempotentní; po přesunu smaže nešifrované legacy klíče z prefs.
  Future<void> _migrateLegacyIfNeeded() async {
    if (_legacyMigrationDone) return;
    _legacyMigrationDone = true;
    try {
      final prefs = await SharedPreferences.getInstance();
      final legacyToken = prefs.getString(_tokenKey);
      if (legacyToken == null) return; // nic k migraci
      // Přenes jen když v secure storage ještě nic není (nepřepiš novější).
      final existing = await _secureStorage.read(key: _tokenKey);
      if (existing == null) {
        await _secureStorage.write(key: _tokenKey, value: legacyToken);
        final legacyExpiry = prefs.getString(_expiryKey);
        if (legacyExpiry != null) {
          await _secureStorage.write(key: _expiryKey, value: legacyExpiry);
        }
        debugPrint(
            '[GARMIN TOKEN] Legacy token migrated: prefs → secure storage',);
      }
      // Ať v nešifrovaných prefs nezůstane citlivý JWT.
      await prefs.remove(_tokenKey);
      await prefs.remove(_expiryKey);
    } catch (e) {
      debugPrint('[GARMIN TOKEN] Legacy migration skipped: $e');
    }
  }

  /// Get stored token (or null).
  Future<String?> getToken() async {
    await _migrateLegacyIfNeeded();
    try {
      return await _secureStorage.read(key: _tokenKey);
    } catch (e) {
      // Secure storage může být poškozené (BadPaddingException po restore/OS
      // update) — vzor AuthStorage: vrať null, uživatel token přegeneruje.
      debugPrint('[GARMIN TOKEN] Read token failed (corrupted?): $e');
      return null;
    }
  }

  /// Get token expiry date (or null).
  Future<DateTime?> getExpiry() async {
    await _migrateLegacyIfNeeded();
    try {
      final str = await _secureStorage.read(key: _expiryKey);
      return str != null ? DateTime.tryParse(str) : null;
    } catch (e) {
      debugPrint('[GARMIN TOKEN] Read expiry failed (corrupted?): $e');
      return null;
    }
  }

  /// Days until token expires (null if no token).
  Future<int?> getDaysUntilExpiry() async {
    final expiry = await getExpiry();
    if (expiry == null) return null;
    return expiry.difference(DateTime.now()).inDays;
  }

  /// Does token need renewal? (<=30 days remaining)
  Future<bool> needsRenewal() async {
    final days = await getDaysUntilExpiry();
    if (days == null) return false;
    return days <= _renewDaysBeforeExpiry;
  }

  /// Is token expired?
  Future<bool> isExpired() async {
    final days = await getDaysUntilExpiry();
    if (days == null) return true; // no token = expired
    return days <= 0;
  }

  /// Generate new 365-day token from backend.
  Future<String?> generateNewToken() async {
    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '/api/v1/auth/device-token',
        data: {
          'device_type': 'garmin_ciq',
          'device_name': 'Garmin Venu SQ 2',
        },
      );

      final token = response.data?['device_token'] as String?;
      if (token == null) return null;

      final daysFromServer = response.data?['expires_in_days'] as int? ?? _tokenValidityDays;
      final expiry = DateTime.now().add(Duration(days: daysFromServer));

      // B4: ukládej do secure storage (ne do nešifrovaných SharedPreferences).
      await _secureStorage.write(key: _tokenKey, value: token);
      await _secureStorage.write(
          key: _expiryKey, value: expiry.toIso8601String(),);
      _legacyMigrationDone = true; // čerstvý token → legacy migraci už neřeš

      debugPrint('[GARMIN TOKEN] New token generated, valid until: ${expiry.toIso8601String()}');
      return token;
    } catch (e) {
      debugPrint('[GARMIN TOKEN] Generation error: $e');
      return null;
    }
  }

  /// Check and auto-renew if needed. Returns true if renewed.
  Future<bool> checkAndRenewIfNeeded() async {
    if (!await needsRenewal()) return false;

    debugPrint('[GARMIN TOKEN] Approaching expiry, auto-renewing...');
    final newToken = await generateNewToken();
    return newToken != null;
  }

  /// B4/B7 (audit 2026-07): smaž device token při odhlášení.
  /// Volá se z AuthRepositoryImpl._forceCleanup — token je vázaný na účet, takže
  /// po odhlášení / přepnutí účtu nesmí zůstat platný pro starý účet. Maže
  /// secure storage i případné legacy kopie ve SharedPreferences.
  Future<void> clearToken() async {
    try {
      await _secureStorage.delete(key: _tokenKey);
      await _secureStorage.delete(key: _expiryKey);
    } catch (e) {
      debugPrint('[GARMIN TOKEN] clearToken (secure) error: $e');
    }
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_tokenKey);
      await prefs.remove(_expiryKey);
    } catch (_) {}
  }
}
