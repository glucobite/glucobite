import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:local_auth/local_auth.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/app_config.dart';
import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server“
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart'; // U9
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/services/vynucene_odhlaseni.dart';
import 'package:mobile/core/utils/server_error_message.dart' show serverNeodpovedel;
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart'
    show AuthRepositoryImpl, NeodeslaneZaznamyException;
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/server_pole.dart';
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart'
    show presunDoKaranteny, seberNeodeslane;

/// ⭐ P14 (O19, V1-C → V5-Z1): nabídnout „Zkusit znovu"?
///
/// Ano, když se automatické přihlášení NEPOVEDLO, ale přihlášení v telefonu
/// ZŮSTALO (dočasná chyba sítě / serveru — `tryAutoLogin` vrátil `false`
/// bez úklidu, M28) a appku NEodhlásil server (AUD-03 má vlastní kartu bez
/// tlačítka). Session i hlídání na pozadí běží, takže člověk nemusí znovu
/// psát heslo — stačí zkusit znovu, až bude síť.
bool loginNabidnoutZkusitZnovu({
  required bool autoLoginOk,
  required bool prihlaseniZustalo,
  required bool vynuceneOdhlaseni,
}) =>
    !autoLoginOk && prihlaseniZustalo && !vynuceneOdhlaseni;

/// 🔐 ZK-4 (Zkušebna Z, 27. 10. 2026, DK11): proč je vidět formulář po
/// DOČASNĚ nepovedené obnově, když v telefonu chybí access token?
///
/// Dřív se v tom stavu ukázal holý formulář bez věty (P14 karta jen když
/// access token zůstal) ⇒ člověk nevěděl, že ho appka NEODHLÁSILA a data
/// v telefonu zůstala. `true` = ukázat vysvětlující kartu (se „Zkusit znovu").
bool loginVysvetlitDocasnouObnovu({
  required bool autoLoginOk,
  required bool obnovaDocasneSelhala,
  required bool prihlaseniZustalo,
  required bool vynuceneOdhlaseni,
}) =>
    !autoLoginOk &&
    obnovaDocasneSelhala &&
    !prihlaseniZustalo &&
    !vynuceneOdhlaseni;

/// T1-15 / O15 A (29. 9. 2026): e-mail z právě dokončené registrace, kterým
/// se předvyplní přihlášení.
///
/// 🗣️ Tester: po registraci se musel přihlásit znovu a psát e-mail podruhé.
/// ⛔ Auto-login ne: server na registraci vrací 202 **bez tokenu** (a stejně
/// pro volný i obsazený e-mail) — to je kontrakt, který se nemění. Tady se
/// jen ušetří psaní.
///
/// Předává se přes statickou schránku (⛔ ne `extra` routy): routa `/login` se
/// staví jako `const LoginPage()` a přesměrování routeru `extra` nepřenáší.
/// 🪤 Na registraci se jde `pushNamed` ⇒ návrat `go('/login')` **znovu použije
/// tutéž** přihlašovací stránku (stejný klíč stránky, `initState` se nespustí).
/// Proto stránka schránku čte i přes [zmena], ⛔ nejen při vzniku.
/// ⭐ Jednorázové: [vyzvednout] schránku vyprázdní, ať se e-mail neobjeví
/// po odhlášení někoho jiného.
class LoginEmailPrefill {
  LoginEmailPrefill._();

  static String? _email;

  /// Tikne při každém [nastav] (poslouchá už otevřená přihlašovací stránka).
  static final ValueNotifier<int> zmena = ValueNotifier<int>(0);

  /// Zapamatuj e-mail (oříznutý; prázdný = nic).
  static void nastav(String email) {
    final e = email.trim();
    _email = e.isEmpty ? null : e;
    zmena.value++;
  }

  /// Vrať e-mail a zapomeň ho (`null` = nic k předvyplnění).
  static String? vyzvednout() {
    final e = _email;
    _email = null;
    return e;
  }
}

/// 🔴 U9: kam po ÚSPĚŠNÉM znovu přihlášení. Přišel-li odněkud (Přehled)
/// ⇒ zpět (`pop`); jinak (otevřeno z notifikace / odkazu) ⇒ Přehled.
/// Čistá funkce — testovatelné bez routeru.
String? znovuPrihlaseniCilPoUspechu({required bool lzeZpet}) =>
    lzeZpet ? null : '/dashboard';

/// ⭐ ZK-8 (28. 10. 2026): věta pro chybu přihlášení z těla odpovědi.
/// Dřív `detail.toString()` ⇒ u 422 syrový seznam validace
/// (`[{type: value_error, loc: [body, email] …}]`). Teď (vzor
/// `register_page.dart` `_chybaZvacihoKodu`, převod `loc`):
///  • `detail` = seznam a některé `loc` obsahuje `email` ⇒ [neplatnyEmail];
///  • `detail` = jiný seznam / mapa ⇒ česká `message` ze serveru, jinak
///    [obecna] (⛔ syrový výpis);
///  • `detail` = věta (řetězec, např. 401) ⇒ beze změny jako dřív.
/// Čistá funkce — testovatelná bez stránky.
String textChybyPrihlaseni(
  dynamic data, {
  required String neplatnyEmail,
  required String obecna,
}) {
  if (data is! Map) return obecna;
  final detail = data['detail'];
  if (detail is List) {
    final email = detail.any((d) {
      if (d is! Map) return false;
      final loc = d['loc'];
      return loc is List && loc.contains('email');
    });
    if (email) return neplatnyEmail;
    final m = data['message'];
    return m is String && m.trim().isNotEmpty ? m.trim() : obecna;
  }
  if (detail is String && detail.trim().isNotEmpty) return detail.trim();
  final m = data['message'];
  if (m is String && m.trim().isNotEmpty) return m.trim();
  return obecna;
}

/// 🔒 MD-3 (29. 10. 2026): kód chyby přihlášení pro LOG — ⛔ tělo odpovědi
/// (vstup uživatele, `input`, `msg`). Jen strojové kódy:
///  • `detail` = seznam (422) ⇒ `validace:<type>,…` (pole `type`);
///  • `detail` / `code` = krátký strojový kód (`[a-z0-9_.-]`) ⇒ ten;
///  • jiná věta ⇒ `detail_text`; nic ⇒ `-`.
/// Čistá funkce — testovatelná bez stránky.
String kodChybyPrihlaseniProLog(dynamic data) {
  final kod = RegExp(r'^[a-z0-9_.\-]{1,64}$');
  if (data is! Map) return '-';
  final detail = data['detail'];
  if (detail is List) {
    final typy = <String>{
      for (final d in detail)
        if (d is Map && d['type'] is String && kod.hasMatch(d['type'] as String))
          d['type'] as String,
    };
    return 'validace:${typy.isEmpty ? '?' : typy.join(',')}';
  }
  final c = data['code'];
  if (c is String && kod.hasMatch(c)) return c;
  if (detail is String) {
    return kod.hasMatch(detail) ? detail : 'detail_text';
  }
  return '-';
}

class LoginPage extends StatefulWidget {
  const LoginPage({super.key, this.znovuPrihlaseni = false});

  /// 🔴 U9: `true` = otevřeno z [kZnovuPrihlaseniRoute]. ⛔ Žádné
  /// automatické přihlášení obnovou (to by jen prodloužilo starý token,
  /// a když server obnovu odmítá, nic by nevyřešilo) — rovnou formulář.
  /// Po přihlášení zpět, odkud člověk přišel.
  final bool znovuPrihlaseni;

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final _formKey = GlobalKey<FormState>();
  final _emailCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  bool _loading = false;
  bool _autoLoginAttempted = false;
  bool _biometricAvailable = false;

  /// 🔴 AUD-03: kdy appku odhlásil SERVER (⛔ ne uživatel). `null` = nestalo se.
  /// ⭐ Dokud tohle není `null`, **alarmy se nevyhodnocují** — a obrazovka
  /// to musí říct nahlas, ⛔ ne nechat člověka hádat.
  DateTime? _vynuceneOdhlaseniKdy;
  String? _error;

  /// ⭐ Q3 + d (vlna „Tvůj server"): poslední odmítnutí kvůli neodeslaným
  /// záznamům — nabídne „Zahodit neodeslané…" (c4).
  NeodeslaneZaznamyException? _odmitnutiNeodeslane;

  String _textOdmitnuti(NeodeslaneZaznamyException e) {
    final l10n = AppLocalizations.of(context)!;
    final server = e.puvodniServer ?? ServerConfig.origin ?? '?';
    return e.jinyServer
        ? l10n.vsNeodeslaneServer(e.pocet.popisCs(), server)
        : l10n.vsNeodeslaneUcet(e.pocet.popisCs(), server);
  }

  /// ⭐ §3.7 (c1): uložit neodeslané do souboru (ověřená trvalá kopie) —
  /// po uvolnění půjde přihlášení dokončit.
  Future<void> _exportovatNeodeslane() async {
    final uvolneno = await showExportNeodeslanychDialog(context);
    if (!uvolneno || !mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(AppLocalizations.of(context)!.vs2ExportUvolneno)),
    );
    setState(() {
      _odmitnutiNeodeslane = null;
      _error = null;
    });
  }

  /// ⭐ §3.7 (c3): jen když je cíl JINÝ SERVER (⛔ u přepnutí účtu na
  /// stejném serveru — jiný účet = jiný člověk). Záznamy do karantény.
  Future<void> _odeslatNaNovyServer() async {
    final e = _odmitnutiNeodeslane;
    final cil = ServerConfig.origin;
    if (e == null || !e.jinyServer || cil == null) return;
    if (!getIt.isRegistered<AppDatabase>()) return;
    final db = getIt<AppDatabase>();
    final sber = await seberNeodeslane(db);
    final zdroj = await zdrojVTelefonu();
    if (!mounted) return;
    final ok = await showOdeslatNaNovyServerDialog(
      context,
      sber: sber,
      puvodniServer: zdroj.server ?? e.puvodniServer ?? '?',
    );
    if (!ok || !mounted) return;
    try {
      await presunDoKaranteny(db, sber: sber, zdroj: zdroj, cilServer: cil);
    } catch (err) {
      if (!mounted) return;
      setState(
        () => _error = AppLocalizations.of(context)!.vs2ExportNejde('$err'),
      );
      return;
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(AppLocalizations.of(context)!.vs2NovyServerHotovo),
      ),
    );
    setState(() {
      _odmitnutiNeodeslane = null;
      _error = null;
    });
  }

  Future<void> _zahoditNeodeslane() async {
    final e = _odmitnutiNeodeslane;
    if (e == null || !getIt.isRegistered<AppDatabase>()) return;
    if (!await showZahoditNeodeslaneDialog(context, e.pocet)) return;
    await getIt<AppDatabase>().zahodNeodeslane();
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(AppLocalizations.of(context)!.vsZahoditHotovo)),
    );
    setState(() {
      _odmitnutiNeodeslane = null;
      _error = null;
    });
  }

  /// ⭐ P14: automatické přihlášení selhalo DOČASNĚ (přihlášení zůstalo).
  bool _docasnaChyba = false;
  bool _zkousimZnovu = false;

  /// 🔐 ZK-4: obnova selhala DOČASNĚ a access token v telefonu chybí ⇒
  /// karta s větou proč (nic se neodhlásilo, data zůstávají).
  bool _docasnaObnovaBezTokenu = false;

  /// ZK-4: poslední automatické přihlášení vypršelo (10 s) — taky dočasné.
  bool _autoLoginVyprsel = false;

  bool get _obnovaDocasne =>
      _autoLoginVyprsel || AuthRepositoryImpl.posledniObnovaDocasneSelhala;

  @override
  void initState() {
    super.initState();
    // T1-15: e-mail z právě dokončené registrace (jen předvyplnění).
    _predvyplnitEmail();
    LoginEmailPrefill.zmena.addListener(_predvyplnitEmail);
    if (widget.znovuPrihlaseni) {
      // 🔴 U9: rovnou formulář (biometrie se nabídne jako obvykle).
      _autoLoginAttempted = true;
      unawaited(_pripravitZnovuPrihlaseni());
    } else {
      _tryAutoLogin();
    }
  }

  /// 🔴 U9: v režimu znovu přihlášení jen zjisti, jestli jde biometrie
  /// (⛔ žádná obnova tokenem, ⛔ žádný automatický biometrický dialog —
  /// člověk sem přišel vědomě a vybere si sám).
  Future<void> _pripravitZnovuPrihlaseni() async {
    var biometrie = false;
    try {
      final settings = getIt<UserSettingsService>();
      biometrie = await settings.isBiometricAuthEnabled() &&
          await settings.getBiometricCredentials() != null;
    } catch (e) {
      debugPrint('[Login] relogin biometric check error: $e');
    }
    if (mounted) setState(() => _biometricAvailable = biometrie);
  }

  /// 🔴 U9: po úspěšném přihlášení. Běžně Přehled; při znovu přihlášení
  /// zpět, odkud člověk přišel.
  Future<void> _poPrihlaseni() async {
    if (!mounted) return;
    // ⭐ §3.7 c3 bod 3 (vlna „Tvůj server"): hned po přihlášení k NOVÉMU
    // serveru — „Patří vám záznamy ze starého serveru?" (blokující dialog,
    // MOJE). Bez karantény nic neukáže. ⛔ Chyba nikdy nezastaví přihlášení.
    try {
      await nabidnoutPrenosKaranteny(context);
    } catch (e) {
      debugPrint('[Login] nabidka karanteny selhala: $e');
    }
    if (!mounted) return;
    if (widget.znovuPrihlaseni) {
      final cil = znovuPrihlaseniCilPoUspechu(lzeZpet: context.canPop());
      if (cil == null) {
        context.pop();
      } else {
        context.go(cil);
      }
      return;
    }
    context.goNamed('dashboard');
  }

  /// T1-15: vezmi e-mail z [LoginEmailPrefill] (když nějaký čeká).
  void _predvyplnitEmail() {
    final email = LoginEmailPrefill.vyzvednout();
    if (email == null || !mounted) return;
    _emailCtrl.text = email;
  }

  Future<void> _tryAutoLogin() async {
    debugPrint('[Login] _tryAutoLogin started');
    final authRepo = getIt<AuthRepository>();
    try {
      // M100: Add 10s timeout to prevent indefinite spinner
      // 🪤 M28 (V1-C, 2026-09-25): `.timeout` původní Future NEZRUŠÍ —
      // `tryAutoLogin` může doběhnout až po ručním přihlášení. Bezpečné je to
      // díky generaci session (`AccountScope.generation`): `login()` ji zvýší
      // a pozdní pokus pak ⛔ nic neuklidí ani nepřepíše token. Dočasná chyba
      // sítě (timeout/5xx) navíc ⛔ nikdy nemaže přihlášení ani monitoring.
      final ok = await _autoLoginSLimitem(authRepo);
      if (ok && mounted) {
        context.goNamed('dashboard');
        return;
      }
    } catch (e) {
      debugPrint('[Login] tryAutoLogin error: $e');
      // Auto-login failed — show login form.
    }

    // Check if biometric is available and enabled.
    final settings = getIt<UserSettingsService>();
    bool canUseBiometric = false;
    try {
      final biometricEnabled = await settings.isBiometricAuthEnabled();
      final credentials = await settings.getBiometricCredentials();
      debugPrint(
        '[Login] biometricEnabled=$biometricEnabled, '
        'hasCredentials=${credentials != null}',
      );
      canUseBiometric = biometricEnabled && credentials != null;
    } catch (e) {
      debugPrint('[Login] biometric check error: $e');
    }

    // 🔴 AUD-03 zbytek (16. 9. 2026): proč tu vlastně je? Když ho odhlásil
    // SERVER (obnova 2× dostala 401/403), monitoring stojí a alarmy se
    // ⛔ nevyhodnocují. ⭐ Příznak přežívá restart appky i telefonu, takže
    // se to ⛔ nedá minout, ani když notifikaci mezitím smázl.
    // ⚠️ Fail-open: když se to nepodaří přečíst, banner se prostě neukáže —
    // ⛔ přihlášení kvůli tomu nikdy neblokujeme.
    DateTime? odhlasenoKdy;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      odhlasenoKdy = VynuceneOdhlaseni.kdy(prefs);
    } catch (e) {
      debugPrint('[Login] priznak vynuceneho odhlaseni nejde precist: $e');
    }

    // ⭐ P14: přihlášení v telefonu zůstalo (dočasná chyba) ⇒ „Zkusit znovu".
    final zustalo = await _prihlaseniZustalo(authRepo);
    final docasne = loginNabidnoutZkusitZnovu(
      autoLoginOk: false,
      prihlaseniZustalo: zustalo,
      vynuceneOdhlaseni: odhlasenoKdy != null,
    );
    // 🔐 ZK-4: access token chybí, obnova DOČASNĚ selhala ⇒ věta proč.
    final bezTokenu = loginVysvetlitDocasnouObnovu(
      autoLoginOk: false,
      obnovaDocasneSelhala: _obnovaDocasne,
      prihlaseniZustalo: zustalo,
      vynuceneOdhlaseni: odhlasenoKdy != null,
    );

    if (mounted) {
      setState(() {
        _vynuceneOdhlaseniKdy = odhlasenoKdy;
        _autoLoginAttempted = true;
        _biometricAvailable = canUseBiometric;
        _docasnaChyba = docasne;
        _docasnaObnovaBezTokenu = bezTokenu;
      });
    }

    // Auto-trigger biometric dialog if available (500ms delay for UX).
    if (canUseBiometric && mounted) {
      await Future<void>.delayed(const Duration(milliseconds: 500));
      if (mounted) await _tryBiometricLogin();
    }
  }

  /// `tryAutoLogin` s limitem 10 s (M100). Timeout = `false` (M28: původní
  /// Future doběhne sám a díky generaci session nic nepokazí).
  Future<bool> _autoLoginSLimitem(AuthRepository authRepo) async {
    _autoLoginVyprsel = false;
    final ok = await authRepo.tryAutoLogin().timeout(
      const Duration(seconds: 10),
      onTimeout: () {
        debugPrint('[Login] tryAutoLogin TIMED OUT after 10s');
        _autoLoginVyprsel = true; // ZK-4: dočasné (síť / server)
        return false;
      },
    );
    debugPrint('[Login] tryAutoLogin result=$ok');
    return ok;
  }

  /// ⭐ P14: je v telefonu pořád přihlášení? Fail-safe: chyba ⇒ `false`
  /// (tlačítko se neukáže, formulář funguje jako dřív).
  Future<bool> _prihlaseniZustalo(AuthRepository authRepo) async {
    try {
      return await authRepo.isAuthenticated;
    } catch (e) {
      debugPrint('[Login] isAuthenticated error: $e');
      return false;
    }
  }

  /// ⭐ P14: „Zkusit znovu" po dočasné chybě — znovu automatické přihlášení,
  /// bez hesla. Povede-li se ⇒ hlavní obrazovka.
  Future<void> _zkusitZnovu() async {
    if (_zkousimZnovu) return;
    setState(() => _zkousimZnovu = true);
    final authRepo = getIt<AuthRepository>();
    var ok = false;
    try {
      ok = await _autoLoginSLimitem(authRepo);
    } catch (e) {
      debugPrint('[Login] zkusit znovu: $e');
    }
    if (!mounted) return;
    if (ok) {
      context.goNamed('dashboard');
      return;
    }
    final zustalo = await _prihlaseniZustalo(authRepo);
    if (!mounted) return;
    setState(() {
      _zkousimZnovu = false;
      _docasnaChyba = loginNabidnoutZkusitZnovu(
        autoLoginOk: false,
        prihlaseniZustalo: zustalo,
        vynuceneOdhlaseni: _vynuceneOdhlaseniKdy != null,
      );
      _docasnaObnovaBezTokenu = loginVysvetlitDocasnouObnovu(
        autoLoginOk: false,
        obnovaDocasneSelhala: _obnovaDocasne,
        prihlaseniZustalo: zustalo,
        vynuceneOdhlaseni: _vynuceneOdhlaseniKdy != null,
      );
    });
  }

  Future<void> _tryBiometricLogin() async {
    debugPrint('[Login] _tryBiometricLogin started');
    final settings = getIt<UserSettingsService>();
    final biometricEnabled = await settings.isBiometricAuthEnabled();
    if (!biometricEnabled) return;

    final credentials = await settings.getBiometricCredentials();
    if (credentials == null) return;

    final localAuth = LocalAuthentication();
    try {
      final canCheck = await localAuth.canCheckBiometrics;
      final isDeviceSupported = await localAuth.isDeviceSupported();
      debugPrint('[Login] biometric canCheck=$canCheck, supported=$isDeviceSupported');
      if (!canCheck && !isDeviceSupported) return;
    } catch (e) {
      debugPrint('[Login] biometric capability check error: $e');
      return;
    }

    try {
      final authenticated = await localAuth.authenticate(
        localizedReason: 'Authenticate to access GlucoBite',
        options: const AuthenticationOptions(
          stickyAuth: true,
          biometricOnly: false,
        ),
      );
      debugPrint('[Login] biometric authenticate result=$authenticated');

      if (authenticated && mounted) {
        setState(() => _loading = true);
        try {
          final authRepo = getIt<AuthRepository>();
          // M100: Timeout on login after biometric
          await authRepo.login(
            email: credentials.email,
            password: credentials.password,
          ).timeout(
            const Duration(seconds: 15),
            onTimeout: () {
              throw TimeoutException('Login timed out');
            },
          );
          debugPrint('[Login] biometric login SUCCESS');
          getIt<SyncService>().sync();
          _poPrihlaseni();
          return;
        } on NeodeslaneZaznamyException catch (e) {
          // ⭐ Q3 + d / O-1: odmítnuto PŘED uložením tokenu — věta DK11.
          if (mounted) {
            setState(() {
              _loading = false;
              _odmitnutiNeodeslane = e;
              _error = _textOdmitnuti(e);
            });
          }
        } catch (e) {
          debugPrint('[Login] biometric login FAILED: $e');
          if (mounted) {
            setState(() {
              _loading = false;
              _error = 'Login failed: $e';
            });
          }
        }
      }
    } catch (e) {
      debugPrint('[Login] biometric auth error: $e');
      if (mounted) {
        setState(() => _error = null); // Don't show biometric cancel as error
      }
    }
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    debugPrint('[Login] _submit: button pressed');

    setState(() {
      _loading = true;
      _error = null;
      _odmitnutiNeodeslane = null;
    });

    try {
      debugPrint('[Login] _submit: sending login request...');
      final authRepo = getIt<AuthRepository>();
      await authRepo.login(
        email: _emailCtrl.text.trim(),
        password: _passwordCtrl.text,
      );
      debugPrint('[Login] _submit: login SUCCESS');

      // M20 ROOT CAUSE FIX: Always save credentials on form login,
      // so they're available when user later enables biometric auth.
      final settings = getIt<UserSettingsService>();
      await settings.setWasLoggedIn(true);
      await settings.saveBiometricCredentials(
        email: _emailCtrl.text.trim(),
        password: _passwordCtrl.text,
      );
      debugPrint('[Biometric] Credentials saved on form login');

      // BUG 1+5 fix: Trigger sync immediately after login (non-blocking).
      getIt<SyncService>().sync();

      _poPrihlaseni();
    } on NeodeslaneZaznamyException catch (e) {
      // ⭐ Q3 + d / O-1 (vlna „Tvůj server"): přihlášení jiného účtu /
      // k jinému serveru odmítnuto PŘED uložením tokenu — ⛔ obecná chyba
      // přihlášení, věta DK11 s počtem a cestou ven.
      if (mounted) {
        setState(() {
          _odmitnutiNeodeslane = e;
          _error = _textOdmitnuti(e);
        });
      }
    } on DioException catch (e) {
      debugPrint('[Login] DioException type: ${e.type}');
      debugPrint('[Login] DioException message: ${e.message}');
      debugPrint('[Login] DioException error: ${e.error}');
      // 🔒 MD-3 (29. 10. 2026): ⛔ tělo odpovědi do diagnostiky (u 422 je
      // v něm zadaný e-mail i v neplatném tvaru, který maskování nechytí)
      // ⇒ jen stavový kód a kód chyby.
      debugPrint(
        '[Login] DioException response: ${e.response?.statusCode} '
        '${kodChybyPrihlaseniProLog(e.response?.data)}',
      );
      debugPrint('[Login] DioException stack: ${e.stackTrace.toString().split('\n').take(5).join('\n')}');
      if (!mounted) return;
      final l10n = AppLocalizations.of(context)!;
      // 🐞 TP-7 (zkouška Tailscale 24. 11. 2026): server VŮBEC neodpověděl
      // (vypnutá VPN, výpadek sítě) ⇒ ⛔ „Zkontrolujte údaje" (člověk pak
      // hledá chybu v hesle) ⇒ věta o nedostupném serveru.
      // ⭐ ZK-8 (28. 10. 2026): 422 validace (`detail` = seznam) ⇒ lidská
      // věta (dřív syrové `[{type: value_error, loc: [body, email] …}]`).
      // Web 14. kolo 3.2 (25. 11. 2026): správné heslo, ale účet je
      // deaktivovaný ⇒ ⛔ „špatné údaje“, řekni, komu napsat.
      // Server přebaluje chyby do `error` (main.py); `detail` = holá FastAPI odpověď.
      final telo = e.response?.data;
      final detail = telo is Map ? (telo['error'] ?? telo['detail']) : null;
      final message = serverNeodpovedel(e)
          ? l10n.loginServerNedostupny
          : (e.response?.statusCode == 403 && detail == 'account_deactivated')
              ? l10n.loginUcetDeaktivovan
          : textChybyPrihlaseni(
              e.response?.data,
              neplatnyEmail: l10n.registerInvalidEmail,
              obecna: l10n.loginFailed,
            );
      setState(() => _error = message);
    } catch (e) {
      debugPrint('[Login] _submit: unexpected error: $e');
      if (mounted) {
        setState(() => _error = '$e');
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  /// Výsledek dialogu „Zapomenuté heslo" = „Mám kód" (není to e-mail).
  static const String _kMamKod = '\u0000mam-kod';

  Future<void> _showForgotPassword() async {
    final l10n = AppLocalizations.of(context)!;
    final emailController = TextEditingController();

    final result = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.forgotPasswordTitle),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(l10n.forgotPasswordDesc),
            const SizedBox(height: 16),
            TextField(
              controller: emailController,
              keyboardType: TextInputType.emailAddress,
              decoration: InputDecoration(
                labelText: l10n.email,
                border: const OutlineInputBorder(),
              ),
              autofocus: true,
            ),
          ],
        ),
        actions: [
          // ⭐ R2 (RUN9b, majitel 10. 11. 2026 „R2 - ano"): kód z e-mailu
          // nebo od správce serveru (`glucobite.py reset-heslo`) jde zadat
          // ručně — dřív jen otevřením odkazu (e-mail i stránka
          // `nginx/public/reset-password.html` „Mám kód" slibovaly).
          TextButton(
            key: const Key('forgot_mam_kod'),
            onPressed: () => Navigator.pop(ctx, _kMamKod),
            child: Text(l10n.forgotPasswordHaveCode),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, emailController.text.trim()),
            child: Text(l10n.forgotPasswordSend),
          ),
        ],
      ),
    );

    if (result == _kMamKod) {
      if (mounted) unawaited(context.push('/reset-password'));
      return;
    }
    if (result != null && result.isNotEmpty && mounted) {
      try {
        final dio = getIt<ApiClient>().dio;
        await dio.post(
          ApiConstants.requestResetPath,
          data: {'email': result},
        );
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(l10n.forgotPasswordSent)),
          );
        }
      } catch (_) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(l10n.forgotPasswordSent)),
          );
        }
      }
    }
  }

  @override
  void dispose() {
    LoginEmailPrefill.zmena.removeListener(_predvyplnitEmail);
    _emailCtrl.dispose();
    _passwordCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    if (!_autoLoginAttempted) {
      return const Scaffold(
        body: Center(child: CircularProgressIndicator()),
      );
    }

    return Scaffold(
      // 🔴 U9: znovu přihlášení má cestu zpět (Zpět = beze změny).
      appBar: widget.znovuPrihlaseni
          ? AppBar(title: Text(l10n.u9ReloginTitle))
          : null,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 32),
            child: Form(
              key: _formKey,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    l10n.appTitle,
                    style: Theme.of(context).textTheme.headlineLarge,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    l10n.loginTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 32),

                  // 🔴 AUD-03 zbytek (16. 9. 2026): odhlásil ho SERVER, ⛔ ne on.
                  // ⭐ Bez tohohle je přihlašovací obrazovka záhada — a přitom
                  // za ní stojí fakt, že se **nevyhodnocují noční hypo alarmy**.
                  // ⛔ Žádné tlačítko „zkusit znovu": obnova už 2× selhala,
                  // jediná cesta ven je vědomé přihlášení níž.
                  if (_vynuceneOdhlaseniKdy != null) ...[
                    Card(
                      color: Theme.of(context).colorScheme.errorContainer,
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Icon(
                                  Icons.gpp_maybe_outlined,
                                  color: Theme.of(context)
                                      .colorScheme
                                      .onErrorContainer,
                                ),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Text(
                                    l10n.loginForcedLogoutTitle,
                                    style: Theme.of(context)
                                        .textTheme
                                        .titleMedium
                                        ?.copyWith(
                                          fontWeight: FontWeight.w700,
                                          color: Theme.of(context)
                                              .colorScheme
                                              .onErrorContainer,
                                        ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            Text(
                              l10n.loginForcedLogoutBody,
                              style: Theme.of(context)
                                  .textTheme
                                  .bodyMedium
                                  ?.copyWith(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onErrorContainer,
                                  ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 24),
                  ],

                  // ⭐ P14 (O19): dočasná chyba sítě — přihlášení i hlídání
                  // na pozadí zůstaly, stačí zkusit znovu (bez hesla).
                  // 🔐 ZK-4: totéž, když access token chybí a obnova selhala
                  // DOČASNĚ — věta proč (nic se neodhlásilo, data zůstala).
                  if ((_docasnaChyba || _docasnaObnovaBezTokenu) &&
                      _vynuceneOdhlaseniKdy == null) ...[
                    Card(
                      key: ValueKey(
                        _docasnaChyba
                            ? 'login-docasna-chyba'
                            : 'login-docasna-obnova-bez-tokenu',
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              _docasnaChyba
                                  ? l10n.loginTemporaryError
                                  : l10n.vzkLoginObnovaDocasneSelhala,
                            ),
                            const SizedBox(height: 8),
                            Align(
                              alignment: Alignment.centerRight,
                              child: OutlinedButton.icon(
                                onPressed: _zkousimZnovu ? null : _zkusitZnovu,
                                icon: _zkousimZnovu
                                    ? const SizedBox(
                                        width: 16,
                                        height: 16,
                                        child: CircularProgressIndicator(
                                          strokeWidth: 2,
                                        ),
                                      )
                                    : const Icon(Icons.refresh),
                                label: Text(l10n.loginRetry),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 24),
                  ],

                  // 📱 „Tvůj server" (VV-B1): ke kterému serveru se hlásím;
                  // změna jen tady (odhlášený), s pojistkou neodeslaných.
                  ServerPole(zakazano: _loading),
                  const SizedBox(height: 16),

                  // Biometric login button — shown prominently if available.
                  if (_biometricAvailable) ...[
                    SizedBox(
                      width: double.infinity,
                      child: OutlinedButton.icon(
                        onPressed: _loading ? null : _tryBiometricLogin,
                        icon: const Icon(Icons.fingerprint, size: 28),
                        label: Text(l10n.settingsBiometricAuth),
                        style: OutlinedButton.styleFrom(
                          padding: const EdgeInsets.symmetric(vertical: 14),
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    Row(
                      children: [
                        const Expanded(child: Divider()),
                        Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 12),
                          child: Text(
                            l10n.loginPasswordFallback,
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ),
                        const Expanded(child: Divider()),
                      ],
                    ),
                    const SizedBox(height: 16),
                  ],

                  TextFormField(
                    controller: _emailCtrl,
                    keyboardType: TextInputType.emailAddress,
                    textInputAction: TextInputAction.next,
                    autofillHints: const [AutofillHints.email],
                    decoration: InputDecoration(
                      labelText: l10n.email,
                      prefixIcon: const Icon(Icons.email_outlined),
                    ),
                    validator: (v) =>
                        (v == null || v.trim().isEmpty) ? l10n.fieldRequired : null,
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _passwordCtrl,
                    obscureText: true,
                    textInputAction: TextInputAction.done,
                    autofillHints: const [AutofillHints.password],
                    decoration: InputDecoration(
                      labelText: l10n.password,
                      prefixIcon: const Icon(Icons.lock_outlined),
                    ),
                    validator: (v) =>
                        (v == null || v.isEmpty) ? l10n.fieldRequired : null,
                    onFieldSubmitted: (_) => _submit(),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 16),
                    Text(
                      _error!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  ],
                  if (_odmitnutiNeodeslane != null)
                    Wrap(
                      spacing: 4,
                      children: [
                        TextButton(
                          key: const ValueKey('login-export-neodeslane'),
                          onPressed: _loading ? null : _exportovatNeodeslane,
                          child: Text(l10n.vs2ExportTlacitko),
                        ),
                        if (_odmitnutiNeodeslane!.jinyServer)
                          TextButton(
                            key: const ValueKey('login-novy-server'),
                            onPressed: _loading ? null : _odeslatNaNovyServer,
                            child: Text(l10n.vs2NovyServerTlacitko),
                          ),
                        TextButton(
                          key: const ValueKey('login-zahodit-neodeslane'),
                          onPressed: _loading ? null : _zahoditNeodeslane,
                          style: TextButton.styleFrom(
                            foregroundColor:
                                Theme.of(context).colorScheme.error,
                          ),
                          child: Text(l10n.vsZahoditTlacitko),
                        ),
                      ],
                    ),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerRight,
                    child: TextButton(
                      onPressed: _showForgotPassword,
                      child: Text(l10n.forgotPasswordLink),
                    ),
                  ),
                  const SizedBox(height: 16),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      onPressed: _loading ? null : _submit,
                      child: _loading
                          ? const SizedBox(
                              width: 20,
                              height: 20,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                              ),
                            )
                          : Text(l10n.loginButton),
                    ),
                  ),
                  // K3 severka: vstup do registrace — jen když je zapnutý
                  // compile-time flag (jinak skryté; registrace není veřejná).
                  // ⭐ VV-B11: a zároveň podle serveru (modul `registration`
                  // z version-info). Starší server bez modulů ⇒ jako dřív.
                  ValueListenableBuilder<VersionInfoModuly>(
                    valueListenable: ServerConfig.moduly,
                    builder: (context, moduly, _) {
                      if (ukazatRegistraci(
                        flagBuildu: AppConfig.enableRegistration,
                        registraceNaServeru: moduly.registrace,
                        pozvankyNaServeru: moduly.pozvankyDomacnosti,
                      )) {
                        return Padding(
                          padding: const EdgeInsets.only(top: 8),
                          child: TextButton(
                            onPressed: _loading
                                ? null
                                : () => context.pushNamed('register'),
                            child: Text(l10n.registerLink),
                          ),
                        );
                      }
                      if (AppConfig.enableRegistration &&
                          moduly.registrace == false) {
                        return Padding(
                          padding: const EdgeInsets.only(top: 8),
                          child: Text(
                            l10n.vsRegistraceVypnuta,
                            key: const ValueKey('login-registrace-vypnuta'),
                            textAlign: TextAlign.center,
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        );
                      }
                      return const SizedBox.shrink();
                    },
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
