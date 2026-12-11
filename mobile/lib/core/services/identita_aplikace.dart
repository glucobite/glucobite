import 'package:flutter/services.dart';

/// RUN9-APP-ID varianta D (majitel 9. 11. 2026): ID aplikace (Android
/// `applicationId`) a SHA-256 otisk certifikátu, kterým je tahle instalace
/// podepsaná. Ukazuje se v Nastavení › O aplikaci.
///
/// ⭐ Veřejné sestavení má ID odvozené z otisku vlastního klíče
/// (`app.glucobite.k` + prvních 12 znaků otisku, malá písmena) — viz
/// `android/gradle/gb-application-id.gradle`. Instalace serveru stejný otisk
/// potřebuje do `assetlinks.json` (odkaz z e-mailu pro obnovu hesla).
///
/// ⛔ DK11: co se nezjistí, je `null` a obrazovka řekne „nevíme" — nic se
/// nedopočítává ani nehádá.
class IdentitaAplikace {
  const IdentitaAplikace({this.id, this.otisk});

  /// `packageName` běžící instalace (u ladicího buildu i s příponou).
  final String? id;

  /// SHA-256 otisk certifikátu podpisu, 64 malých hex znaků bez dvojteček.
  final String? otisk;

  static const nezjisteno = IdentitaAplikace();

  static final _hex64 = RegExp(r'^[0-9a-f]{64}$');

  /// Otisk ve tvaru, jaký vypisuje `keytool -list -v` a jaký patří do
  /// `assetlinks.json` (`AA:BB:…`). Neplatný / chybějící ⇒ `null`.
  String? get otiskSDvojteckami {
    final o = otisk;
    if (o == null || !_hex64.hasMatch(o)) return null;
    final dvojice = <String>[
      for (var i = 0; i < o.length; i += 2) o.substring(i, i + 2).toUpperCase(),
    ];
    return dvojice.join(':');
  }
}

/// Čte [IdentitaAplikace] z platformního kanálu
/// `com.glucobite/identita_aplikace` (Kotlin `IdentitaAplikacePlugin`).
class IdentitaAplikaceService {
  const IdentitaAplikaceService._();

  static const MethodChannel kanal =
      MethodChannel('com.glucobite/identita_aplikace');

  /// Nikdy nevyhodí: chybějící kanál (iOS, testy, starší nativní část) nebo
  /// chyba ⇒ [IdentitaAplikace.nezjisteno].
  static Future<IdentitaAplikace> nacti() async {
    try {
      final raw = await kanal.invokeMapMethod<String, Object?>('identita');
      if (raw == null) return IdentitaAplikace.nezjisteno;
      final id = raw['id'];
      final otisk = raw['otisk'];
      return IdentitaAplikace(
        id: id is String && id.isNotEmpty ? id : null,
        otisk: otisk is String && otisk.isNotEmpty ? otisk.toLowerCase() : null,
      );
    } catch (_) {
      return IdentitaAplikace.nezjisteno;
    }
  }
}
