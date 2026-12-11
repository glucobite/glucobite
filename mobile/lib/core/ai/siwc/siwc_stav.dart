import 'package:mobile/core/ai/siwc/siwc_chyba.dart';

/// 🤖 U5-3/5: stav přihlášení k ChatGPT pro obrazovky (U5-7).
///
/// ⛔ Žádný stav nenese token. E-mail jen pro „Přihlášen jako …".
sealed class SiwcStav {
  const SiwcStav();
}

/// Nepřihlášeno. [duvod] ≠ `null` ⇒ odhlásilo nás něco jiného než uživatel
/// (DK11: obrazovka řekne proč, např. [SiwcDuvod.relaceVyprsela]).
final class SiwcNeprihlaseno extends SiwcStav {
  const SiwcNeprihlaseno({this.duvod, this.kod, this.znamyUcet = false});

  final SiwcDuvod? duvod;
  final String? kod;

  /// V telefonu je vydaný `client_id` ⇒ přihlášení nevytvoří novou aplikaci
  /// v ChatGPT (uvítání se znovu neukazuje).
  final bool znamyUcet;
}

/// Probíhá přihlášení (prohlížeč je otevřený, čeká se na návrat).
final class SiwcPrihlasuje extends SiwcStav {
  const SiwcPrihlasuje();
}

/// Přihlášeno.
final class SiwcPrihlaseno extends SiwcStav {
  const SiwcPrihlaseno({
    required this.asistentPovolen,
    this.email,
    this.plan,
  });

  final String? email;
  final String? plan;

  /// `false` ⇒ účet nemá `chatgpt.tokens.use.direct` — přihlášení zůstává,
  /// ale asistent ⛔ nesmí volat OpenAI (DK11: [SiwcDuvod.chybiOpravneni]).
  final bool asistentPovolen;
}

/// Poslední pokus (přihlášení / odhlášení) skončil chybou.
final class SiwcChybaStav extends SiwcStav {
  const SiwcChybaStav(this.duvod, {this.kod});

  final SiwcDuvod duvod;
  final String? kod;
}
