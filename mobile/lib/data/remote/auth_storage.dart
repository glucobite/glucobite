import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';

/// Auth token storage with BadPaddingException resilience.
///
/// If secure storage is corrupted (e.g., after backup restore, OS update),
/// reads throw PlatformException/BadPaddingException. Instead of crashing,
/// we clear corrupted keys and return null — user must re-login.
class AuthStorage {
  AuthStorage({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  Future<void> saveAccessToken(String token) async {
    await _storage.write(key: AuthSecureKeys.accessToken, value: token);
    await _storage.write(
      key: AuthSecureKeys.lastLogin,
      value: DateTime.now().toUtc().toIso8601String(),
    );
    await _deleteLegacyPlaintextMirrors();
  }

  /// C1/GB-017: ulož REFRESH token do Keystore-backed secure storage, ať ho
  /// background isolate může použít na POST /auth/refresh (obnova backend access
  /// tokenu po 60min expiraci). Volá AuthRepositoryImpl po loginu/refreshi,
  /// protože refresh token je HttpOnly cookie v cookie jar (AuthStorage k němu
  /// přímý přístup nemá). best-effort — selhání nesmí shodit login.
  Future<void> saveBackgroundRefreshToken(String refreshToken) async {
    try {
      await _storage.write(
        key: AuthSecureKeys.backgroundRefreshToken,
        value: refreshToken,
      );
      await _deleteLegacyPlaintextMirrors();
    } catch (_) {}
  }

  /// 🍪 U9-F1-2 (16. 10. 2026, K-U9-2): zrcadlo refresh tokenu pro
  /// `AuthApi.refresh` v popředí, když cookie jar cookie nemá (zahodil ji
  /// po `max_age` z loginu, i když server platnost mezitím posunul).
  /// best-effort: chyba čtení ⇒ `null` (obnova pak běží jako dřív, jen
  /// s cookie jarem). ⛔ Nic nemaže — úklid po chybě čtení řeší
  /// [getAccessToken]. Odhlášení zrcadlo maže v [clearAll].
  Future<String?> getBackgroundRefreshToken() async {
    try {
      return await _storage.read(key: AuthSecureKeys.backgroundRefreshToken);
    } catch (e) {
      debugPrint('[AuthStorage] Read background refresh token failed: $e');
      return null;
    }
  }

  Future<String?> getAccessToken() async {
    try {
      final migratedAccess = await _migrateLegacyPlaintextMirrors();
      return migratedAccess ??
          await _storage.read(key: AuthSecureKeys.accessToken);
    } catch (e) {
      debugPrint('[AuthStorage] Read access_token failed: $e');
      await _uklidPoChybeCteni(e, 'access_token');
      return null;
    }
  }

  Future<DateTime?> getLastLoginTime() async {
    try {
      final raw = await _storage.read(key: AuthSecureKeys.lastLogin);
      if (raw == null) return null;
      return DateTime.tryParse(raw);
    } catch (e) {
      debugPrint('[AuthStorage] Read last_login failed: $e');
      await _uklidPoChybeCteni(e, 'last_login_timestamp');
      return null;
    }
  }

  Future<bool> isLoggedInWithin(Duration duration) async {
    final lastLogin = await getLastLoginTime();
    if (lastLogin == null) return false;
    return DateTime.now().toUtc().difference(lastLogin) < duration;
  }

  Future<void> clearAll() async {
    await _storage.delete(key: AuthSecureKeys.accessToken);
    await _storage.delete(key: AuthSecureKeys.lastLogin);
    await _storage.delete(key: AuthSecureKeys.backgroundRefreshToken);
    // GB-017: smaž i případné legacy plaintext tokeny ze SharedPreferences.
    // Bez toho by background isolate (background_cgm_service._bgSyncCGM) po
    // odhlášení dál volal chráněné endpointy (/glucose/readings/,
    // /statistics/hypo-risk, /post-meal-alerts/pending) STARÝM tokenem, dokud
    // nevyprší — a při přepnutí účtu by krátce zapisoval pod starý účet. Po
    // smazání narazí smyčka na `backendToken == null` a hned se ukončí (viz
    // _bgSyncCGM, které na začátku každého ticku dělá prefs.reload()).
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(AuthSecureKeys.legacyBackgroundAccessToken);
      // Smaž i legacy REFRESH token — jinak by po
      // odhlášení background isolate stále uměl obnovit backend token a dál
      // pushovat pod starým účtem.
      await prefs.remove(AuthSecureKeys.legacyBackgroundRefreshToken);
      // 🔴 U9: datum platnosti patří zrušenému přihlášení (⛔ varování
      // „vyprší za X dní" by jinak strašilo po dalším přihlášení).
      await prefs.remove(PrefKeys.serverPrihlaseniVyprsiAt);
    } catch (_) {}
  }

  Future<String?> _migrateLegacyPlaintextMirrors() async {
    SharedPreferences? prefs;
    try {
      prefs = await SharedPreferences.getInstance();
      final legacyAccess =
          prefs.getString(AuthSecureKeys.legacyBackgroundAccessToken);
      final legacyRefresh =
          prefs.getString(AuthSecureKeys.legacyBackgroundRefreshToken);
      var access = await _storage.read(key: AuthSecureKeys.accessToken);
      if (legacyAccess != null && access == null) {
        await _storage.write(
          key: AuthSecureKeys.accessToken,
          value: legacyAccess,
        );
        access = legacyAccess;
      }
      if (legacyRefresh != null &&
          await _storage.read(key: AuthSecureKeys.backgroundRefreshToken) ==
              null) {
        await _storage.write(
          key: AuthSecureKeys.backgroundRefreshToken,
          value: legacyRefresh,
        );
      }
      return access;
    } catch (e) {
      debugPrint('[AuthStorage] Legacy token migration failed: $e');
      return null;
    } finally {
      if (prefs != null) {
        await prefs.remove(AuthSecureKeys.legacyBackgroundAccessToken);
        await prefs.remove(AuthSecureKeys.legacyBackgroundRefreshToken);
      }
    }
  }

  Future<void> _deleteLegacyPlaintextMirrors() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(AuthSecureKeys.legacyBackgroundAccessToken);
      await prefs.remove(AuthSecureKeys.legacyBackgroundRefreshToken);
    } catch (_) {}
  }

  /// 🔴🔴 AUD-04 (14. 9. 2026): úklid po NEÚSPĚŠNÉM ČTENÍ tokenu.
  ///
  /// ## Co tu bylo do 14. 9. a proč to byl ten nejhorší nález auditu
  ///
  /// Stálo tu `await _storage.deleteAll()`. To ⛔ **není** „smaž auth klíče" —
  /// je to „vyprázdni CELÝ trezor", který v téhle appce sdílí **všechno**:
  ///
  /// | co zmizelo               | následek                                  |
  /// |--------------------------|-------------------------------------------|
  /// | `db_sqlcipher_key`¹      | 🔴 DB nešla otevřít ⇒ **fyzicky smazána** |
  /// | `llu_*`, `dexcom_*`      | 🔴 **CGM odpojeno** ⇒ konec alarmů        |
  /// | `alarm_*` prahy a spínače| 🔴 alarmy zpět na tovární hodnoty         |
  /// | `libre3_*` UID/PIN/patch | 🔴 ztráta spárování senzoru               |
  /// | `pen_configs`, biometrie | 🟡 nastavení pryč                         |
  ///
  /// ¹ Od V1-F může klíč DB ležet i ve slotu `db_sqlcipher_key_v<n>`.
  /// ⛔ Ani jeden z nich nepatří do `AuthSecureKeys.vsechnyAuthKlice`.
  ///
  /// A spouštěč byl `catch (e)` — **jakákoli** výjimka — na cestě, která běží
  /// při **každém odchozím požadavku**. Jedna přechodná chyba trezoru tedy
  /// stačila na nevratnou ztrátu nenasyncovaných dat i nočních alarmů.
  ///
  /// ## ⭐⭐ Dvě pravidla, která se tím zamykají
  ///
  /// 1. *Úklid po chybě smí sáhnout jen na to, co jmenuje.* Sdílené úložiště
  ///    ⛔ nemá „moje" a „cizí" část — `deleteAll()` bere i to, o čem volající
  ///    vůbec neví, že existuje.
  /// 2. *Úklid je trest — a trest patří jen k PROKÁZANÉMU provinění.* Stejná
  ///    nesymetrie jako u AUD-03: špatně zahozená přechodná chyba = jeden
  ///    neúspěšný požadavek; špatně zahozený stav = ztracená data a noc
  ///    bez alarmů. ⇒ ⭐ Co si nejsme jistí, **neuklízíme**.
  ///
  /// ⚠️ Původní komentář tvrdil, že širší mazání je bezpečnější, „aby
  /// nezůstal viset opravdu poškozený stav". To platí jen o auth klíčích —
  /// ⛔ o šifrovacím klíči DB a o přihlášení k senzoru neuvažoval vůbec.
  ///
  /// Trvalý příznak `secureStorageResetAt` (⇒ banner + notifikace) zůstává;
  /// leží v SharedPreferences, takže reset trezoru přežije.
  Future<void> _uklidPoChybeCteni(Object chyba, String klic) async {
    // 🔒 PRAVIDLO 2: uklízí se JEN při prokázané poruše trezoru.
    // `PlatformException` = nativní vrstva (Keystore / EncryptedSharedPrefs)
    // řekla, že to nejde rozšifrovat — typicky `BadPaddingException` po
    // obnově ze zálohy nebo po výměně telefonu. Cokoli jiného (timeout,
    // souběh, chyba v našem kódu) je ❔ NEVÍME ⇒ ⛔ nesahat.
    if (chyba is! PlatformException) {
      debugPrint(
        '[AuthStorage] cteni "$klic" selhalo, ale ⛔ NENI to porucha trezoru '
        '(${chyba.runtimeType}) -> ⛔ NIC NEMAZU, vracim null',
      );
      return;
    }
    await _smazJenAuthKlice();
  }

  /// 🔒 Smaže **jmenovitě** auth klíče. ⛔ Nikdy `deleteAll()`.
  ///
  /// Každý klíč zvlášť v `try`, ať jeden nemazatelný nezablokuje ostatní.
  Future<void> _smazJenAuthKlice() async {
    for (final klic in AuthSecureKeys.vsechnyAuthKlice) {
      try {
        await _storage.delete(key: klic);
      } catch (e) {
        debugPrint('[AuthStorage] delete("$klic") selhalo: $e');
      }
    }
    await _deleteLegacyPlaintextMirrors();
    debugPrint(
      '[AuthStorage] auth klice smazany (jmenovite) -> nutne nove prihlaseni. '
      '⭐ Klic DB, CGM prihlaseni ani prahy alarmu se ⛔ NEDOTKLO.',
    );
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(
        PrefKeys.secureStorageResetAt,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (_) {
      // Příznak je diagnostika — nikdy nesmí shodit přihlašovací cestu.
    }
  }
}
