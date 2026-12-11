import 'package:flutter/widgets.dart';

/// 🔄 Obnova CELÉ hlavní obrazovky po návratu z pozadí (bug majitele
/// 25. 10. 2026: „aby se hlavní obrazovka aktualizovala celá, ne jen CGM
/// a graf a IOB").
///
/// PROČ: appka zůstává mezi spuštěnými ⇒ `DashboardPage` se po návratu
/// NEPOSTAVÍ znovu. CGM, graf a IOB obnovuje bloc (`DashboardForegroundResumed`
/// + streamy z Driftu), ale karty, které si data načítají samy jen
/// v `initState` (Oura, nemoc, ranní zátěž, náplň pera, zásoby, „pizza
/// dávka?", řádek „dnešní připomínka zrušena", senzor, varování IOB,
/// záchranné sacharidy ve výpisu), visely se starými daty, dokud se appka
/// úplně nezavřela.
///
/// PRAVIDLA (⛔ neměnit bez rozmyslu):
///   * ⭐ Jen **popředí** — pozoruje životní cyklus UI isolatu.
///     ⛔ Nic z `BackgroundCgmService`, alarmů, notifikací ani výpočtu dávky
///     se tudy neřídí (karty jen ZOBRAZUJÍ).
///   * Obnova jen po **skutečném pobytu na pozadí** (`paused` / `hidden` /
///     `detached` → `resumed`). Systémový dialog (oprávnění, NFC) dává jen
///     `inactive` → `resumed` ⇒ ⛔ žádná obnova (žádná síťová smršť).
///   * **Brzda [kBrzda]** od posledního načtení / obnovy (karty mají navíc
///     vlastní cache — Oura TTL 90 s).
///   * Karta, které se obnova nepovede (offline / chyba), si ⭐ nechá
///     poslední data — ⛔ nic se nemaže potichu (DK11).
class ObnovaPrehledu with WidgetsBindingObserver {
  ObnovaPrehledu({DateTime Function()? hodiny, this.brzda = kBrzda})
      : _hodiny = hodiny ?? DateTime.now;

  /// Sdílená instance pro karty Přehledu.
  static final ObnovaPrehledu instance = ObnovaPrehledu();

  /// Nejvýš jedna obnova za tuto dobu.
  static const Duration kBrzda = Duration(seconds: 60);

  final Duration brzda;
  DateTime Function() _hodiny;

  /// Zvýší se při každé povolené obnově ⇒ přihlášené karty se přenačtou.
  final ValueNotifier<int> signal = ValueNotifier<int>(0);

  DateTime? _posledni;
  bool _bylNaPozadi = false;
  int _odberatelu = 0;
  bool _pozoruji = false;

  /// Karta se přihlásí k obnově. Prvním odběratelem se začne pozorovat
  /// životní cyklus appky.
  void prihlas(VoidCallback naObnovu) {
    signal.addListener(naObnovu);
    _odberatelu++;
    if (!_pozoruji) {
      WidgetsBinding.instance.addObserver(this);
      _pozoruji = true;
    }
  }

  /// Karta se odhlásí. Posledním odběratelem pozorování končí.
  void odhlas(VoidCallback naObnovu) {
    signal.removeListener(naObnovu);
    if (_odberatelu > 0) _odberatelu--;
    if (_odberatelu == 0 && _pozoruji) {
      WidgetsBinding.instance.removeObserver(this);
      _pozoruji = false;
    }
  }

  /// Karta se právě načetla (initState) ⇒ brzda běží od teď (studený start
  /// ani přestavba Přehledu nevyvolá hned další dotazy).
  void zaznamenejNacteni() {
    _posledni = _hodiny();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    switch (state) {
      case AppLifecycleState.paused:
      case AppLifecycleState.hidden:
      case AppLifecycleState.detached:
        _bylNaPozadi = true;
      case AppLifecycleState.inactive:
        break;
      case AppLifecycleState.resumed:
        if (!_bylNaPozadi) return;
        _bylNaPozadi = false;
        obnovPoNavratu();
    }
  }

  /// Pošle signál „obnov se", pokud uplynula brzda. Vrací `true`, když
  /// signál odešel. ⛔ Nikdy nevyhazuje.
  bool obnovPoNavratu() {
    final ted = _hodiny();
    final posledni = _posledni;
    // Hodiny šly dozadu (ruční změna času) ⇒ brzdu nebrat vážně.
    if (posledni != null &&
        !ted.isBefore(posledni) &&
        ted.difference(posledni) < brzda) {
      return false;
    }
    _posledni = ted;
    signal.value = signal.value + 1;
    return true;
  }

  /// Testy: podvržené hodiny (`null` = skutečný čas) a čistý stav brzdy.
  @visibleForTesting
  void nastavProTest({DateTime Function()? hodiny}) {
    _hodiny = hodiny ?? DateTime.now;
    _posledni = null;
    _bylNaPozadi = false;
  }

  /// Testy: kolik karet je přihlášeno.
  @visibleForTesting
  int get pocetOdberatelu => _odberatelu;
}

/// 🔄 Mixin pro karty Přehledu, které si data načítají samy: po návratu
/// appky z pozadí (viz [ObnovaPrehledu]) se zavolá [naObnovuPrehledu] —
/// ⭐ tatáž načítací metoda jako v `initState`.
///
/// ⛔ [naObnovuPrehledu] při chybě NESMÍ mazat poslední data (DK11).
mixin ObnovaPrehleduMixin<T extends StatefulWidget> on State<T> {
  /// Znovu načti data karty — stejnou cestou jako při otevření.
  void naObnovuPrehledu();

  @override
  void initState() {
    super.initState();
    ObnovaPrehledu.instance
      ..zaznamenejNacteni()
      ..prihlas(_poSignaluObnovy);
  }

  @override
  void dispose() {
    ObnovaPrehledu.instance.odhlas(_poSignaluObnovy);
    super.dispose();
  }

  void _poSignaluObnovy() {
    if (mounted) naObnovuPrehledu();
  }
}
