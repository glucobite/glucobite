// 🔌 SYAI-HC (11. 11. 2026): stav čtení glykémie Syai z Health Connect.
//
// Proč: appka Syai posílá broadcast adresně jen do AndroidAPS (ověřeno na
// telefonu majitele 11. 11. 2026) ⇒ k nám nedojde. Do Health Connect ale
// glykémii zapisuje průběžně. Čte ji nativní `SyaiHealthConnect.kt` (vlastní
// vlákno v procesu appky, každou minutu, JEN záznamy `com.syai.tag`) a dává
// ji do STEJNÉ fronty jako broadcast ⇒ alarmy, server i kalkulačka beze změny.
//
// Tady je jen to, co potřebuje obrazovka: stav oprávnění, čas posledního
// čtení / měření a žádost o oprávnění. Kanál je jen v hlavním isolátu
// (obrazovka), ⛔ v monitorovací službě se nevolá — čtení běží nativně.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Stav čtení Syai z Health Connect (žádné hodnoty glykémie).
@immutable
class SyaiHcStav {
  const SyaiHcStav({
    required this.dostupne,
    required this.glukoza,
    required this.pozadi,
    this.pozadiUmi,
    this.posledniCteni,
    this.posledniMereni,
    this.chyba,
  });

  /// Health Connect je v telefonu k dispozici.
  final bool dostupne;

  /// Oprávnění číst glukózu (null = ❔ nevíme).
  final bool? glukoza;

  /// Oprávnění číst na pozadí (null = ❔ nevíme).
  final bool? pozadi;

  /// ⭐ RUN10 / SYAI-HC-S4: umí Health Connect v telefonu čtení na pozadí
  /// (`FEATURE_READ_HEALTH_DATA_IN_BACKGROUND`)? `false` ⇒ oprávnění nejde
  /// udělit vůbec (starý Health Connect) — „Povolit“ nemá smysl, je třeba
  /// Health Connect aktualizovat. null = ❔ nevíme (⛔ nikdy „neumí“ z chyby).
  final bool? pozadiUmi;

  /// Čtení na pozadí chybí, protože ho Health Connect v telefonu NEUMÍ.
  bool get pozadiNeumi => dostupne && pozadi != true && pozadiUmi == false;

  /// Kdy nativní čtenář naposledy četl (null = zatím nikdy).
  final DateTime? posledniCteni;

  /// Čas posledního měření, které v Health Connect našel.
  final DateTime? posledniMereni;

  /// Druh poslední chyby čtení (např. `SecurityException`), null = bez chyby.
  final String? chyba;

  /// Vše potřebné povoleno ⇒ hodnoty chodí i se zavřenou appkou.
  bool get vsePovoleno => dostupne && glukoza == true && pozadi == true;

  /// Má smysl nabídnout tlačítko „Povolit“.
  bool get nabidnoutPovoleni =>
      dostupne && (glukoza != true || (pozadi != true && !pozadiNeumi));

  static DateTime? _cas(Object? ms) {
    if (ms is! int || ms <= 0) return null;
    return DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true).toLocal();
  }

  static bool? _bool(Object? v) => v is bool ? v : null;

  /// Z mapy z kanálu (klíče viz `SyaiHealthConnect.stav` v Kotlinu).
  factory SyaiHcStav.zMapy(Map<Object?, Object?> m) {
    final chyba = m['chyba'];
    return SyaiHcStav(
      dostupne: m['dostupne'] == true,
      glukoza: _bool(m['glukoza']),
      pozadi: _bool(m['pozadi']),
      pozadiUmi: _bool(m['pozadi_umi']),
      posledniCteni: _cas(m['posledni_cteni_ms']),
      posledniMereni: _cas(m['posledni_mereni_ms']),
      chyba: chyba is String && chyba.isNotEmpty ? chyba : null,
    );
  }
}

/// Most k nativnímu čtenáři Syai z Health Connect.
class SyaiHealthConnect {
  SyaiHealthConnect({MethodChannel? kanal})
      : _kanal = kanal ?? const MethodChannel(kanalHc);

  /// Stejný kanál jako ostatní Health Connect (MainActivity.kt `HC_CHANNEL`).
  static const String kanalHc = 'com.glucobite.mobile/health_connect';
  static const String metodaStav = 'syaiHcStav';
  static const String metodaPozadat = 'syaiHcPozadat';

  final MethodChannel _kanal;

  /// Stav, nebo null = ❔ nejde zjistit (⛔ nikdy „nepovoleno“ z chyby).
  Future<SyaiHcStav?> stav() async {
    try {
      final m = await _kanal.invokeMethod<Map<Object?, Object?>>(metodaStav);
      if (m == null) return null;
      return SyaiHcStav.zMapy(m);
    } catch (e) {
      debugPrint('[Syai-HC] stav nejde zjistit: $e');
      return null;
    }
  }

  /// Otevře dialog Health Connect (glukóza + čtení na pozadí). Výsledek si
  /// obrazovka ověří novým [stav] — dialog umí vrátit i „nic se nestalo“.
  Future<void> pozadat() async {
    try {
      await _kanal.invokeMethod<Object?>(metodaPozadat);
    } catch (e) {
      debugPrint('[Syai-HC] žádost o oprávnění selhala: $e');
    }
  }
}
