// E1 (2026-08): opakované ověřování stavu se stropem.
//
// PROČ: po návratu z OAuth v prohlížeči appka čekala natvrdo 3 s a stav
// načetla JEDNOU (`Future.delayed(3s)` + `_loadStatus()`). Pomalejší
// přihlášení = server ještě token nedopsal = úspěšné připojení se tvářilo
// jako selhání. Čekání proto rozdělíme na krátké pokusy až do stropu.
//
// Fail-open: vypršení stropu znamená „zatím se nepotvrdilo", NE „selhalo" —
// o tom rozhoduje volající podle návratové hodnoty `false`.
import 'dart:async';

/// Volá [probe], dokud nevrátí `true` nebo dokud nevyprší [timeout].
///
/// - první pokus proběhne HNED (bez čekání) — když je stav potvrzený rovnou,
///   uživatel nečeká ani vteřinu;
/// - mezi pokusy se čeká [interval];
/// - [isActive] (typicky `() => mounted`) umí polling předčasně ukončit;
///   po jeho `false` se vrací `false` a nic dalšího se nevolá;
/// - výjimka z [probe] se bere jako „zatím ne" a poll pokračuje — chyba sítě
///   uprostřed přihlašování nesmí ověřování zabít.
///
/// Vrací `true` JEN při prokazatelném potvrzení.
Future<bool> pollUntil({
  required Future<bool> Function() probe,
  required Duration interval,
  required Duration timeout,
  bool Function()? isActive,
  Future<void> Function(Duration)? sleep,
}) async {
  final delay = sleep ?? ((d) => Future<void>.delayed(d));
  final deadline = DateTime.now().add(timeout);

  while (isActive?.call() ?? true) {
    bool ok;
    try {
      ok = await probe();
    } catch (_) {
      ok = false;
    }
    if (!(isActive?.call() ?? true)) return false;
    if (ok) return true;
    if (!DateTime.now().isBefore(deadline)) return false;
    await delay(interval);
  }
  return false;
}
