import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart'
    show LoginEmailPrefill;
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart';

/// T1-14 (29. 9. 2026): nejdelší zvací kód, který server přijme
/// (`backend/schemas/auth.py`: `invite_code … max_length=64`). Generátor dává
/// vždy 16 znaků (`study_invite_service.py`: `token_urlsafe(12)`).
const int kZvaciKodMaxDelka = 64;

/// T1-14: vyčistí vložený zvací kód — ⭐ bílé znaky kdekoli (kód je URL-safe,
/// mezeru ani konec řádku nikdy neobsahuje) a uvozovky na krajích (kód se
/// často kopíruje ze zprávy „kód: „…“").
String vycistitZvaciKod(String raw) {
  var s = raw.replaceAll(RegExp(r'\s'), '');
  const uvozovky = '"\'„“”‚‘’«»`';
  while (s.isNotEmpty && uvozovky.contains(s[0])) {
    s = s.substring(1);
  }
  while (s.isNotEmpty && uvozovky.contains(s[s.length - 1])) {
    s = s.substring(0, s.length - 1);
  }
  return s;
}

/// ⭐ R3-8 (31. 10. 2026): je to věta serveru o prázdném serveru bez správce
/// (instalační kód / vyhrazený e-mail)? Server ji posílá v `error`.
/// ⭐ N-7 (3. 11. 2026): server ji volí podle `Accept-Language` i anglicky
/// a slovensky (`auth_service.py` `_ZPRAVY_PRVNI_SPRAVCE`) ⇒ poznat všechny
/// tři; bez hlavičky (starší appka) dál česky „nemá správce“.
bool jeVetaPrvnihoSpravce(String text) {
  final t = text.toLowerCase();
  return t.contains('nemá správce') || // cs
      t.contains('nemá správcu') || // sk
      t.contains('has no administrator'); // en
}

/// ⭐ VV-R1 B (29. 10. 2026): věta pro chybu registrace podle stavového kódu.
/// Vzor ZK-8 `textChybyPrihlaseni` — ⛔ syrový výpis, ⛔ ozvěna vloženého
/// kódu. [pozvanky] = server umí pozvánky domácnosti (`household_invites`);
/// bez nich (starší server) zůstává 403 / 404 jako dřív (věta ze serveru /
/// „registrace není dostupná").
/// Čistá funkce — testovatelná bez stránky.
String textChybyRegistrace(
  int? status,
  dynamic data, {
  required bool pozvanky,
  required bool sKodem,
  required AppLocalizations l10n,
}) {
  switch (status) {
    case 404:
      return pozvanky ? l10n.vr1ChybaBezKodu : l10n.registerUnavailable;
    case 403:
      // ⭐ R3-8 (31. 10. 2026, majitel „oprav všechny nálezy"): server
      // vysvětluje PROČ (prázdný server bez správce ⇒ instalační kód z logu
      // / kód teď neplatí / první účet je vyhrazený jinému e-mailu). Dřív
      // appka tu větu přebila vlastním „kód neplatný". Věta serveru má
      // přednost, ⛔ kód v ní server nikdy neopakuje; bez ní vlastní text.
      // ⚠️ Jen věty o prvním správci (`auth_service.py`
      // ZPRAVA_PRVNI_SPRAVCE_*, všechny „… server ještě nemá správce …").
      // Ostatní 403 (neplatná pozvánka) dál vlastními větami (VV-R1 B) —
      // obecná věta serveru by tam neřekla, co dělat.
      final zeServeru = serverMessageFrom(data);
      if (zeServeru != null && jeVetaPrvnihoSpravce(zeServeru)) {
        return zeServeru;
      }
      if (pozvanky) {
        return sKodem ? l10n.vr1ChybaKodNeplatny : l10n.vr1ChybaBezKodu;
      }
      return zeServeru ?? l10n.registerFailed;
    case 422:
      // T1-14: ⛔ serverová věta — ta cituje vložený text.
      if (_chybaZvacihoKodu(data)) return l10n.t1aRegisterInviteCodeTooLong;
      // Heslo: česká věta ze serveru (důvod policy), jinak naše.
      return serverMessageFrom(data) ?? l10n.vr1ChybaSlabeHeslo;
    case 429:
      return l10n.vr1ChybaLimit;
  }
  // T1-14 (29. 9. 2026): česká věta ze serveru (`message`, u 403 `error`).
  return serverMessageFrom(data) ?? l10n.registerFailed;
}

/// T1-14: 422 kvůli zvacímu kódu (pole `field` ze serveru nebo `loc`
/// v seznamu `detail`).
bool _chybaZvacihoKodu(dynamic data) {
  if (data is! Map) return false;
  if (data['field'] == 'invite_code') return true;
  final detail = data['detail'];
  if (detail is! List) return false;
  return detail.any((d) {
    if (d is! Map) return false;
    final loc = d['loc'];
    return loc is List && loc.contains('invite_code');
  });
}

/// ⭐ VV-R1 B: co říct o serveru z odkazu pozvánky (`server=`).
enum NabidkaServeruZOdkazu {
  /// Odkaz server neuvádí, nebo je to ten nastavený ⇒ nic neukazovat.
  zadna,

  /// Adresa v odkazu není adresa serveru ⇒ ignorovat a říct to.
  neplatna,

  /// Jiný server než nastavený ⇒ nabídnout přepnutí (s potvrzením).
  jiny,
}

/// Čistá funkce: porovná `server=` z odkazu s nastaveným serverem.
NabidkaServeruZOdkazu nabidkaServeru(String? zOdkazu, String? nastaveny) {
  if (zOdkazu == null || zOdkazu.trim().isEmpty) {
    return NabidkaServeruZOdkazu.zadna;
  }
  final cil = normalizujOrigin(zOdkazu);
  if (cil == null) return NabidkaServeruZOdkazu.neplatna;
  if (cil == nastaveny) return NabidkaServeruZOdkazu.zadna;
  return NabidkaServeruZOdkazu.jiny;
}

/// K3 severka: self-service registrace účtu.
///
/// Volá `POST /api/v1/auth/register` přes [AuthApi] — endpoint je
/// **neenumerující** (server vrací 202 pro nový i existující e-mail, BEZ tokenu)
/// a záměrně NEautologinuje. Po úspěchu tedy zobrazíme potvrzení a navedeme
/// uživatele na přihlášení (po loginu ho router přesměruje do wizardu).
///
/// Vstup na tuhle obrazovku je z [LoginPage] jen když je zapnutý
/// `AppConfig.enableRegistration`; server ji navíc drží za vlastním flagem
/// (vypnutá → 404, ošetřeno níže). Styl kopíruje `reset_password_page.dart`
/// (plain Material + Theme + l10n, NE ds/ komponenty).
class RegisterPage extends StatefulWidget {
  const RegisterPage({
    super.key,
    this.kodPozvanky,
    this.serverZOdkazu,
    this.jePrihlaseno,
    this.zmenServerFn,
  });

  /// ⭐ VV-R1 B: kód z odkazu `glucobite://register?invite_code=…`.
  final String? kodPozvanky;

  /// ⭐ VV-R1 B: `server=` z odkazu pozvánky. ⛔ Nikdy se nepoužije sám —
  /// jen nabídka „Přepnout na tento server" s potvrzením (tok „Tvůj server").
  final String? serverZOdkazu;

  /// Je appka přihlášená? (v testech podvrh). Přihlášená appka server
  /// nemění (`zmenServer` je jen pro odhlášenou appku).
  final Future<bool> Function()? jePrihlaseno;

  /// Změna serveru (v testech podvrh). `null` ⇒ [zmenServer] s pojistkou Q3.
  final Future<VysledekZmenyServeru> Function(String origin)? zmenServerFn;

  @override
  State<RegisterPage> createState() => _RegisterPageState();
}

class _RegisterPageState extends State<RegisterPage> {
  final _formKey = GlobalKey<FormState>();
  final _emailCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  final _confirmCtrl = TextEditingController();
  // Studijní režim (invite-only): jednorázový zvací kód od koordinátora studie.
  // Ve veřejném režimu se nechá prázdný (server ho ignoruje); ve `study_mode` je
  // povinný — bez něj server vrátí 403 s hláškou.
  final _inviteCtrl = TextEditingController();
  bool _loading = false;
  String? _error;
  bool _success = false;

  /// ⭐ VV-R1 B: stav nabídky serveru z odkazu.
  late NabidkaServeruZOdkazu _nabidka;
  bool? _prihlaseno;
  bool _prepinam = false;
  String? _serverZprava;

  @override
  void initState() {
    super.initState();
    final kod = widget.kodPozvanky;
    if (kod != null) _inviteCtrl.text = vycistitZvaciKod(kod);
    _nabidka = nabidkaServeru(widget.serverZOdkazu, ServerConfig.origin);
    if (_nabidka == NabidkaServeruZOdkazu.jiny) _zjistiPrihlaseni();
  }

  /// Druhý odkaz pozvánky, když už je registrace otevřená (stejná stránka,
  /// jiný kód) ⇒ převzít nový kód / server.
  @override
  void didUpdateWidget(covariant RegisterPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    final kod = widget.kodPozvanky;
    if (kod != null && kod != oldWidget.kodPozvanky) {
      _inviteCtrl.text = vycistitZvaciKod(kod);
    }
    if (widget.serverZOdkazu != oldWidget.serverZOdkazu) {
      _nabidka = nabidkaServeru(widget.serverZOdkazu, ServerConfig.origin);
      _serverZprava = null;
      if (_nabidka == NabidkaServeruZOdkazu.jiny) _zjistiPrihlaseni();
    }
  }

  Future<void> _zjistiPrihlaseni() async {
    bool v;
    try {
      final f = widget.jePrihlaseno;
      if (f != null) {
        v = await f();
      } else {
        v = getIt.isRegistered<AuthRepository>() &&
            await getIt<AuthRepository>().isAuthenticated;
      }
    } catch (_) {
      v = true; // nevíme ⇒ radši nepřepínat (⛔ server pod účtem)
    }
    if (mounted) setState(() => _prihlaseno = v);
  }

  Future<PocetNeodeslanych> _pocitejNeodeslane() async {
    if (!getIt.isRegistered<AppDatabase>()) return PocetNeodeslanych.nic;
    return getIt<AppDatabase>().pocetNeodeslanych();
  }

  /// ⭐ VV-R1 B: přepnutí na server z odkazu — jen po potvrzení a přes
  /// stávající tok „Tvůj server" (https, pojistka Q3, ověření version-info).
  Future<void> _prepnoutServer() async {
    final l10n = AppLocalizations.of(context)!;
    final cil = normalizujOrigin(widget.serverZOdkazu);
    if (cil == null) return;
    final ano = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.vr1PrepnoutTitulek),
        content: Text(l10n.vr1PrepnoutText(cil)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.cancel),
          ),
          FilledButton(
            key: const ValueKey('registrace-prepnout-potvrdit'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.vr1PrepnoutAno),
          ),
        ],
      ),
    );
    if (ano != true || !mounted) return;
    setState(() {
      _prepinam = true;
      _serverZprava = null;
    });
    VysledekZmenyServeru v;
    try {
      final f = widget.zmenServerFn;
      v = f != null
          ? await f(cil)
          : await zmenServer(cil, pocitej: _pocitejNeodeslane);
    } catch (_) {
      v = VysledekZmenyServeru(StavZmenyServeru.nedostupny, origin: cil);
    }
    if (!mounted) return;
    setState(() {
      _prepinam = false;
      switch (v.stav) {
        case StavZmenyServeru.ok:
        case StavZmenyServeru.bezeZmeny:
          _nabidka = NabidkaServeruZOdkazu.zadna;
          _serverZprava = l10n.vsServerUlozeno;
        case StavZmenyServeru.neplatna:
          _serverZprava = l10n.vsServerNeplatna;
        case StavZmenyServeru.nepovolena:
          _serverZprava = l10n.vsServerNepovolena;
        case StavZmenyServeru.neniGlucoBite:
          _serverZprava = l10n.vsServerNeniGlucoBite;
        case StavZmenyServeru.nedostupny:
          _serverZprava = l10n.vsServerNedostupny;
        case StavZmenyServeru.neodeslane:
          _serverZprava = l10n.vsNeodeslaneServer(
            v.pocet?.popisCs() ?? '',
            ServerConfig.origin ?? '?',
          );
      }
    });
  }

  Widget _kartaServeru(BuildContext context, AppLocalizations l10n) {
    final zprava = _serverZprava;
    final children = <Widget>[];
    switch (_nabidka) {
      case NabidkaServeruZOdkazu.zadna:
        break;
      case NabidkaServeruZOdkazu.neplatna:
        children.add(
          Text(
            l10n.vr1OdkazServerNeplatny,
            key: const ValueKey('registrace-server-neplatny'),
          ),
        );
      case NabidkaServeruZOdkazu.jiny:
        final cil = normalizujOrigin(widget.serverZOdkazu) ?? '';
        final aktualni = ServerConfig.origin;
        children.add(
          Text(
            aktualni == null
                ? l10n.vr1OdkazServerZadny(cil)
                : l10n.vr1OdkazServerJiny(cil, aktualni),
            key: const ValueKey('registrace-server-jiny'),
          ),
        );
        if (_prihlaseno == true) {
          children
            ..add(const SizedBox(height: 8))
            ..add(Text(l10n.vr1OdkazServerPrihlaseno));
        } else if (_prihlaseno == false) {
          children.add(
            Align(
              alignment: Alignment.centerRight,
              child: OutlinedButton(
                key: const ValueKey('registrace-prepnout-server'),
                onPressed: _prepinam || _loading ? null : _prepnoutServer,
                child: _prepinam
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : Text(l10n.vr1OdkazServerPrepnout),
              ),
            ),
          );
        }
    }
    if (zprava != null) {
      if (children.isNotEmpty) children.add(const SizedBox(height: 8));
      children.add(
        Text(zprava, key: const ValueKey('registrace-server-zprava')),
      );
    }
    if (children.isEmpty) return const SizedBox.shrink();
    return Card(
      margin: const EdgeInsets.only(bottom: 16),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        ),
      ),
    );
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;

    setState(() {
      _loading = true;
      _error = null;
    });

    final kod = vycistitZvaciKod(_inviteCtrl.text);
    try {
      await getIt<AuthApi>().register(
        email: _emailCtrl.text.trim(),
        password: _passwordCtrl.text,
        // studie / pozvánka domácnosti; prázdné = ignoruje se. T1-14.
        inviteCode: kod,
      );
      // T1-15 / O15 A: přihlášení si e-mail předvyplní (⛔ bez auto-loginu —
      // server vrací 202 bez tokenu, kontrakt se nemění).
      LoginEmailPrefill.nastav(_emailCtrl.text);
      if (mounted) setState(() => _success = true);
    } on DioException catch (e) {
      if (!mounted) return;
      final l10n = AppLocalizations.of(context)!;
      // 🔴 T1-14: ⛔ `detail.toString()` (syrový seznam validace i s ozvěnou
      // vloženého textu). ⭐ VV-R1 B: 403/404/422/429 vlastními větami.
      // 🐞 TP-7: server neodpověděl (VPN / síť) ⇒ ⛔ „registrace selhala".
      final message = serverNeodpovedel(e)
          ? l10n.loginServerNedostupny
          : textChybyRegistrace(
        e.response?.statusCode,
        e.response?.data,
        pozvanky: ServerConfig.moduly.value.pozvankyDomacnosti == true,
        sKodem: kod.isNotEmpty,
        l10n: l10n,
      );
      setState(() => _error = message);
    } catch (_) {
      if (mounted) {
        setState(() => _error = AppLocalizations.of(context)!.registerFailed);
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  void dispose() {
    _emailCtrl.dispose();
    _passwordCtrl.dispose();
    _confirmCtrl.dispose();
    _inviteCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final pozvanky = ServerConfig.moduly.value.pozvankyDomacnosti == true;

    if (_success) {
      return Scaffold(
        appBar: AppBar(title: Text(l10n.registerTitle)),
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.symmetric(horizontal: 32),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    Icons.check_circle_outline,
                    size: 72,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                  const SizedBox(height: 24),
                  Text(
                    l10n.registerSuccessTitle,
                    style: Theme.of(context).textTheme.headlineSmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 12),
                  Text(
                    l10n.registerSuccessBody,
                    style: Theme.of(context).textTheme.bodyLarge,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      onPressed: () => context.go('/login'),
                      child: Text(l10n.loginButton),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text(l10n.registerTitle)),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 32),
            child: Form(
              key: _formKey,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  _kartaServeru(context, l10n),
                  Text(
                    l10n.registerDesc,
                    style: Theme.of(context).textTheme.bodyLarge,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  TextFormField(
                    controller: _emailCtrl,
                    keyboardType: TextInputType.emailAddress,
                    textInputAction: TextInputAction.next,
                    autofillHints: const [AutofillHints.email],
                    decoration: InputDecoration(
                      labelText: l10n.email,
                      prefixIcon: const Icon(Icons.email_outlined),
                    ),
                    validator: (v) {
                      if (v == null || v.trim().isEmpty) {
                        return l10n.fieldRequired;
                      }
                      final value = v.trim();
                      if (!value.contains('@') || !value.contains('.')) {
                        return l10n.registerInvalidEmail;
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _passwordCtrl,
                    obscureText: true,
                    textInputAction: TextInputAction.next,
                    autofillHints: const [AutofillHints.newPassword],
                    decoration: InputDecoration(
                      labelText: l10n.password,
                      // 📱 TP-4 (zkouška 24. 11. 2026): pravidlo hesla
                      // DOPŘEDU — majitel narazil až na odmítnutí serveru.
                      helperText: l10n.registerPasswordHelper,
                      helperMaxLines: 3,
                      prefixIcon: const Icon(Icons.lock_outlined),
                    ),
                    validator: (v) {
                      if (v == null || v.isEmpty) return l10n.fieldRequired;
                      // Klient si ověří min. délku (8, dle serverové policy);
                      // blocklist + zbytek policy vynucuje server (422 s důvodem).
                      if (v.length < 8) return l10n.registerPasswordMinLength;
                      return null;
                    },
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _confirmCtrl,
                    obscureText: true,
                    textInputAction: TextInputAction.next,
                    decoration: InputDecoration(
                      labelText: l10n.passwordConfirm,
                      prefixIcon: const Icon(Icons.lock_outlined),
                    ),
                    validator: (v) {
                      if (v != _passwordCtrl.text) {
                        return l10n.resetPasswordMismatch;
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 16),
                  // Studijní režim (invite-only): zvací kód od studie. Nepovinné
                  // v UI (veřejná reg ho nepotřebuje); server enforce-uje ve
                  // study_mode. D1-5 (2026-09-21): texty přes l10n — do té doby
                  // natvrdo česky, takže EN/SK uživatel viděl české pole.
                  TextFormField(
                    controller: _inviteCtrl,
                    textInputAction: TextInputAction.done,
                    // ⭐ VV-R1 B: server s pozvánkami domácnosti ⇒ „Kód
                    // pozvánky (od správce serveru)"; starší server jako dřív.
                    decoration: InputDecoration(
                      labelText: pozvanky
                          ? l10n.vr1KodPozvankyLabel
                          : l10n.registerInviteCodeLabel,
                      helperText: pozvanky
                          ? l10n.vr1KodPozvankyHelper
                          : l10n.registerInviteCodeHelper,
                      helperMaxLines: 4,
                      prefixIcon: const Icon(Icons.vpn_key_outlined),
                    ),
                    // T1-14: příliš dlouhý kód ⛔ neposílat (server by vrátil
                    // syrovou chybu validace) — říct česky, co s tím.
                    validator: (v) =>
                        vycistitZvaciKod(v ?? '').length > kZvaciKodMaxDelka
                            ? l10n.t1aRegisterInviteCodeTooLong
                            : null,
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
                  const SizedBox(height: 24),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      onPressed: _loading ? null : _submit,
                      child: _loading
                          ? const SizedBox(
                              width: 20,
                              height: 20,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : Text(l10n.registerButton),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextButton(
                    onPressed:
                        _loading ? null : () => context.go('/login'),
                    child: Text(l10n.registerHaveAccount),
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
