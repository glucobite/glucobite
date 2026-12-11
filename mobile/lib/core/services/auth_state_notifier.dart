import 'package:flutter/foundation.dart';

/// AUDIT-FIX 2026-06 #5: Globální signál auth stavu.
///
/// Problém: po finálním 401 (refresh selhal) interceptor jen vyčistil
/// storage, ale GoRouter `redirect` se vyhodnocuje pouze při navigační
/// události → uživatel zůstal viset na dashboardu s padajícími requesty.
///
/// Řešení: tento ChangeNotifier je registrován v DI (injection.dart) a
/// předán GoRouteru jako `refreshListenable` (app_router.dart). Jakákoli
/// změna auth stavu (login, logout, force-logout po selhání refreshe
/// v AuthRepositoryImpl) okamžitě přehodnotí `redirect` → nepřihlášený
/// uživatel je spolehlivě přesměrován na /login.
class AuthStateNotifier extends ChangeNotifier {
  bool _isAuthenticated = false;

  /// Aktuální (synchronní) auth stav — zdroj pravdy zůstává AuthStorage,
  /// tohle je jen notifikační zrcadlo pro router.
  bool get isAuthenticated => _isAuthenticated;

  /// Nastaví auth stav; notifikuje posluchače jen při skutečné změně.
  void setAuthenticated(bool value) {
    if (_isAuthenticated == value) return;
    _isAuthenticated = value;
    debugPrint('[AuthState] isAuthenticated → $value');
    notifyListeners();
  }
}
