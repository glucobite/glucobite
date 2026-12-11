import 'dart:async';

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';

/// Kam se ukládají časy odeslaných dotazů. ⛔ Jen časy (ms od epochy) —
/// žádný text, token ani identita ⇒ smí do `shared_preferences`.
abstract class AsistentLimitUloziste {
  Future<List<int>> nacist();
  Future<void> ulozit(List<int> casy);
}

/// Výchozí úložiště: `shared_preferences` (⛔ žádná změna schématu Drift).
class AsistentLimitPrefs implements AsistentLimitUloziste {
  static const String klic = 'u5_asistent_dotazy_v1';

  @override
  Future<List<int>> nacist() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final s = prefs.getStringList(klic) ?? const <String>[];
      return s.map(int.tryParse).whereType<int>().toList();
    } catch (_) {
      return <int>[];
    }
  }

  @override
  Future<void> ulozit(List<int> casy) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(klic, casy.map((c) => '$c').toList());
  }
}

/// Úložiště v paměti (testy).
class AsistentLimitVPameti implements AsistentLimitUloziste {
  List<int> casy = <int>[];

  @override
  Future<List<int>> nacist() async => List<int>.of(casy);

  @override
  Future<void> ulozit(List<int> casy) async => this.casy = List<int>.of(casy);
}

/// 🤖 U5-6: místní pojistka — max [AsistentKonstanty.maxDotazu] dotazů za
/// klouzavých 24 h (rozhodnutí majitele 11. 10. 2026; chrání plán ChatGPT
/// uživatele před chybou / smyčkou). Počítá se každý ODESLANÝ dotaz.
class AsistentLimit {
  AsistentLimit({
    AsistentLimitUloziste? uloziste,
    DateTime Function()? hodiny,
    this.max = AsistentKonstanty.maxDotazu,
    this.okno = AsistentKonstanty.oknoLimitu,
  })  : _uloziste = uloziste ?? AsistentLimitPrefs(),
        _hodiny = hodiny ?? DateTime.now;

  final AsistentLimitUloziste _uloziste;
  final DateTime Function() _hodiny;
  final int max;
  final Duration okno;
  Future<void> _fronta = Future<void>.value();

  /// Časy v okně (starší zahozené; časy „v budoucnu" po posunu hodin také —
  /// pojistka nesmí zablokovat asistenta na dny).
  Future<List<int>> _platne() async {
    final ted = _hodiny().millisecondsSinceEpoch;
    final od = ted - okno.inMilliseconds;
    final casy = await _uloziste.nacist();
    return casy.where((c) => c > od && c <= ted).toList()..sort();
  }

  /// Kolik dotazů ještě zbývá.
  Future<int> zbyva() async {
    final n = (await _platne()).length;
    return n >= max ? 0 : max - n;
  }

  /// `null` = dotaz smí jít hned; jinak za jak dlouho.
  Future<Duration?> casDoDalsiho() async {
    final casy = await _platne();
    if (casy.length < max) return null;
    final ted = _hodiny().millisecondsSinceEpoch;
    // Uvolní se, až nejstarší z posledních `max` vypadne z okna.
    final uvolni = casy[casy.length - max] + okno.inMilliseconds;
    final ms = uvolni - ted;
    return Duration(milliseconds: ms < 1000 ? 1000 : ms);
  }

  /// Zkontroluje a ZAPOČÍTÁ dotaz (atomicky). Nad limitem hodí
  /// [AsistentChyba] s [AsistentDuvod.mistniLimit] a časem do dalšího.
  Future<void> zapocitat() {
    final c = Completer<void>();
    _fronta = _fronta.then((_) async {
      try {
        final za = await casDoDalsiho();
        if (za != null) {
          throw AsistentChyba(AsistentDuvod.mistniLimit, dalsiPokusZa: za);
        }
        final casy = await _platne()
          ..add(_hodiny().millisecondsSinceEpoch);
        await _uloziste.ulozit(casy);
        c.complete();
      } catch (e, s) {
        c.completeError(e, s);
      }
    });
    return c.future;
  }

  /// Jen kontrola (bez započtení) — hodí [AsistentDuvod.mistniLimit].
  Future<void> zkontrolovat() async {
    final za = await casDoDalsiho();
    if (za != null) {
      throw AsistentChyba(AsistentDuvod.mistniLimit, dalsiPokusZa: za);
    }
  }
}
