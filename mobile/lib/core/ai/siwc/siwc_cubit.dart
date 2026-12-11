import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_loopback.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';

/// 🤖 U5-3/5: stav přihlášení k ChatGPT pro obrazovky (U5-7: Nastavení →
/// „🤖 AI asistent", obrazovka Asistent).
///
/// Začíná ve [SiwcNeprihlaseno]; [nacist] přečte uložený stav.
/// ⛔ Žádný stav nenese token.
class SiwcCubit extends Cubit<SiwcStav> {
  SiwcCubit(this._sluzba) : super(const SiwcNeprihlaseno());

  final SiwcSluzba _sluzba;

  /// Výsledek posledního odhlášení (UI řekne „odvolání nepotvrzeno").
  SiwcVysledekOdhlaseni? posledniOdhlaseni;

  Future<void> nacist() async {
    final s = await _sluzba.stav();
    if (!isClosed) emit(s);
  }

  /// „Continue with ChatGPT". Chyba ⇒ [SiwcChybaStav] s důvodem (DK11).
  Future<void> prihlasit({
    SiwcLoopbackTexty texty = const SiwcLoopbackTexty(),
  }) async {
    if (state is SiwcPrihlasuje) return;
    emit(const SiwcPrihlasuje());
    try {
      final p = await _sluzba.prihlasit(texty: texty);
      if (!isClosed) emit(SiwcSluzba.stavZProfilu(p));
    } on SiwcChyba catch (e) {
      if (!isClosed) emit(SiwcChybaStav(e.duvod, kod: e.kod));
    } catch (_) {
      if (!isClosed) {
        emit(const SiwcChybaStav(SiwcDuvod.neocekavanaOdpoved));
      }
    }
  }

  /// Tlačítko „Zrušit" během čekání na prohlížeč.
  Future<void> zrusit() => _sluzba.zrusitPrihlaseni();

  Future<void> odhlasit() async {
    try {
      posledniOdhlaseni = await _sluzba.odhlasit();
    } catch (_) {
      posledniOdhlaseni =
          const SiwcVysledekOdhlaseni(odvolaniPotvrzeno: false);
    }
    await nacist();
  }

  /// Úplné zapomenutí účtu (např. po [SiwcDuvod.jinyUcet]).
  Future<void> zapomenout() async {
    try {
      posledniOdhlaseni = await _sluzba.zapomenoutVse();
    } catch (_) {
      posledniOdhlaseni =
          const SiwcVysledekOdhlaseni(odvolaniPotvrzeno: false);
    }
    await nacist();
  }
}
