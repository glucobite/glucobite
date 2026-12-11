import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Z ručně vloženého textu vytáhne kód obnovy hesla (R2 „Mám kód", RUN9b).
///
/// Kód je dlouhý (`token_urlsafe(64)`, ~86 znaků) ⇒ lidé ho **vkládají ze
/// schránky** — z e-mailu nebo ze zprávy od správce serveru. Proto:
/// * ořízne mezery, tabulátory a odřádkování (i uprostřed — zalomený e-mail);
/// * snese vložení celého odkazu `glucobite://reset-password?token=…` nebo
///   `https://<server>/reset-password?token=…` a vezme jen `token`.
/// Prázdný výsledek ⇒ `null` (formulář řekne „vyplňte").
String? vytahniKodObnovy(String? vstup) {
  if (vstup == null) return null;
  final bezMezer = vstup.replaceAll(RegExp(r'\s+'), '');
  if (bezMezer.isEmpty) return null;
  if (bezMezer.contains('token=')) {
    final uri = Uri.tryParse(bezMezer);
    final zUri = uri?.queryParameters['token'];
    if (zUri != null && zUri.isNotEmpty) return zUri;
    // Neúplný odkaz (např. jen „?token=abc") — vezmi text za `token=`.
    final za = bezMezer.substring(bezMezer.indexOf('token=') + 6);
    final konec = za.indexOf('&');
    final kod = konec >= 0 ? za.substring(0, konec) : za;
    return kod.isEmpty ? null : kod;
  }
  return bezMezer;
}

/// Page shown when user taps deep link: glucobite://reset-password?token=...
///
/// ⭐ R2 (RUN9b, majitel 10. 11. 2026 „R2 - ano"): bez tokenu v odkazu (tlačítko
/// „Zapomenuté heslo → Mám kód") se navíc ukáže pole pro **ruční zadání kódu**
/// z e-mailu nebo od správce serveru (`deploy/glucobite.py reset-heslo`).
/// Stejná obrazovka, stejná pravidla hesla, stejný `POST /auth/reset-password`.
class ResetPasswordPage extends StatefulWidget {
  final String? token;
  const ResetPasswordPage({super.key, this.token});

  @override
  State<ResetPasswordPage> createState() => _ResetPasswordPageState();
}

class _ResetPasswordPageState extends State<ResetPasswordPage> {
  final _formKey = GlobalKey<FormState>();
  final _passwordCtrl = TextEditingController();
  final _confirmCtrl = TextEditingController();
  final _kodCtrl = TextEditingController();
  bool _loading = false;
  String? _error;
  bool _success = false;

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    // AUD8-047: hlášky byly natvrdo anglicky uprostřed české appky.
    // l10n se bere PŘED prvním awaitem (po awaitu už se context nesmí použít).
    final l10n = AppLocalizations.of(context)!;
    final token =
        _rucniKod ? vytahniKodObnovy(_kodCtrl.text) : widget.token;
    if (token == null || token.isEmpty) {
      setState(() => _error = l10n.resetPasswordInvalidToken);
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final dio = getIt<ApiClient>().dio;
      await dio.post(
        ApiConstants.resetPasswordPath,
        data: {
          'token': token,
          'new_password': _passwordCtrl.text,
        },
      );
      if (mounted) setState(() => _success = true);
    } on DioException catch (e) {
      final detail = e.response?.data;
      final text = detail is Map && detail.containsKey('detail')
          ? detail['detail'].toString()
          : null;
      String message;
      if (e.response?.statusCode == 400 && text != null) {
        // R2: server odpovídá anglicky („Reset token has expired." /
        // „Invalid or expired reset token.") ⇒ lidská věta v jazyce appky.
        message = text.toLowerCase().contains('has expired')
            ? l10n.resetPasswordCodeExpired
            : (_rucniKod
                ? l10n.resetPasswordCodeInvalid
                : l10n.resetPasswordInvalidToken);
      } else if (text != null) {
        // 422 = pravidla hesla (důvod ze serveru, autorita je server).
        message = text;
      } else {
        message = l10n.resetPasswordFailed;
      }
      if (mounted) setState(() => _error = message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  /// Bez tokenu z odkazu ⇒ uživatel kód zadává ručně (R2 „Mám kód").
  bool get _rucniKod => widget.token == null || widget.token!.trim().isEmpty;

  @override
  void dispose() {
    _passwordCtrl.dispose();
    _confirmCtrl.dispose();
    _kodCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    if (_success) {
      return Scaffold(
        body: SafeArea(
          child: Center(
            child: Padding(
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
                    l10n.resetPasswordSuccess,
                    style: Theme.of(context).textTheme.headlineSmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  FilledButton(
                    onPressed: () => context.go('/login'),
                    child: Text(l10n.loginButton),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text(l10n.resetPasswordTitle)),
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
                    _rucniKod
                        ? l10n.resetPasswordCodeDesc
                        : l10n.resetPasswordDesc,
                    style: Theme.of(context).textTheme.bodyLarge,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  if (_rucniKod) ...[
                    TextFormField(
                      key: const Key('reset_kod_pole'),
                      controller: _kodCtrl,
                      autocorrect: false,
                      enableSuggestions: false,
                      keyboardType: TextInputType.visiblePassword,
                      minLines: 1,
                      maxLines: 3,
                      decoration: InputDecoration(
                        labelText: l10n.resetPasswordCodeLabel,
                        helperText: l10n.resetPasswordCodeHint,
                        helperMaxLines: 3,
                        prefixIcon: const Icon(Icons.key_outlined),
                      ),
                      validator: (v) => vytahniKodObnovy(v) == null
                          ? l10n.fieldRequired
                          : null,
                    ),
                    const SizedBox(height: 16),
                  ],
                  TextFormField(
                    controller: _passwordCtrl,
                    obscureText: true,
                    decoration: InputDecoration(
                      labelText: l10n.resetPasswordNew,
                      prefixIcon: const Icon(Icons.lock_outlined),
                    ),
                    validator: (v) {
                      if (v == null || v.isEmpty) return l10n.fieldRequired;
                      // 🔴 OPRAVA 11. 9. 2026: bylo `< 6`, spravne je `< 8`.
                      //
                      // AUTORITA JE SERVER: `backend/utils/password_policy.py`
                      // ma `MIN_PASSWORD_LENGTH = 8` a vynucuje ji na VSECH
                      // trech cestach (registrace, reset, zmena hesla).
                      // Jeho vlastni docstring rika: "driv nejednotne: reset 6,
                      // change 8" - server se sjednotil, MOBIL ZUSTAL POZADU.
                      //
                      // Co to delalo uzivateli: heslo o 6-7 znacich proslo
                      // kontrolou v appce, odeslalo se - a server ho odmitl.
                      // Tedy formular, ktery rekne "OK" necemu, co pak neprojde.
                      //
                      // Blocklist ("heslo123", "password"...) zustava jen na
                      // serveru zamerne - klient nema duvod ho znat. Na ten
                      // pripad je 422 s duvodem spravna odpoved.
                      //
                      // Hlida `test/presentation/auth/heslo_minimum_sedi_se_serverem_test.dart`
                      if (v.length < 8) return l10n.resetPasswordMinLength;
                      return null;
                    },
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _confirmCtrl,
                    obscureText: true,
                    decoration: InputDecoration(
                      labelText: l10n.resetPasswordConfirm,
                      prefixIcon: const Icon(Icons.lock_outlined),
                    ),
                    validator: (v) {
                      if (v != _passwordCtrl.text) {
                        return l10n.resetPasswordMismatch;
                      }
                      return null;
                    },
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
                              child:
                                  CircularProgressIndicator(strokeWidth: 2),
                            )
                          : Text(l10n.resetPasswordSubmit),
                    ),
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
