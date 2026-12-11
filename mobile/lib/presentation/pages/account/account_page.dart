// U4/D1 (2026-07): AccountPage — ÚČET / IDENTITA.
//
// Oddělená obrazovka od „Pacientského profilu" (klinický: ICR/ISF/cíle/tz…).
// Sem vede jméno uživatele nahoře v menu; klinický profil zůstává na první
// položce menu. Obsah:
//   • jméno, příjmení, adresa  → user_profiles (přes ProfileRepository /profile)
//   • email                    → jen zobrazení (login identita, /auth/me)
//   • změna hesla              → POST /auth/change-password (AccountApiClient)
//
// Identitní pole leží na user_profiles, takže je čteme/ukládáme přes existující
// ProfileRepository (generický Map) — žádná nová datová vrstva. Heslo/email řeší
// AccountApiClient (autentizované Dio).
import 'package:flutter/material.dart';

import 'package:dio/dio.dart';

import 'package:mobile/data/remote/account_api_client.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/account/overeni_emailu.dart';
import 'package:mobile/presentation/pages/account/pozvanky_domacnosti_page.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

class AccountPage extends StatefulWidget {
  const AccountPage({super.key});

  @override
  State<AccountPage> createState() => _AccountPageState();
}

class _AccountPageState extends State<AccountPage> {
  final _formKey = GlobalKey<FormState>();
  final _firstNameCtrl = TextEditingController();
  final _lastNameCtrl = TextEditingController();
  final _addressCtrl = TextEditingController();

  String? _email;

  /// ⭐ VV-R1 B: `is_admin` z `/auth/me` (`null` = nevíme ⇒ položku ukázat,
  /// 403 přeloží stránka pozvánek).
  bool? _jeSpravce;

  /// ⭐ R3-9: `email_verified` z `/auth/me` (`null` = starší server / nevíme
  /// ⇒ nic neukazovat; `false` ⇒ věta + „Poslat ověřovací e-mail znovu").
  bool? _emailOveren;
  bool _loading = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _firstNameCtrl.dispose();
    _lastNameCtrl.dispose();
    _addressCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    // Identitní pole z profilu (user_profiles).
    try {
      final profile = await getIt<ProfileRepository>().getProfile();
      if (profile != null) {
        _firstNameCtrl.text = profile['first_name']?.toString() ?? '';
        _lastNameCtrl.text = profile['last_name']?.toString() ?? '';
        _addressCtrl.text = profile['address']?.toString() ?? '';
      }
    } catch (_) {
      // best-effort — necháme prázdné, uživatel může vyplnit.
    }
    // Email = login identita (jen zobrazení).
    try {
      final me = await getIt<AccountApiClient>().getMe();
      _email = me['email']?.toString();
      final admin = me['is_admin'];
      _jeSpravce = admin is bool ? admin : null;
      final overen = me['email_verified'];
      _emailOveren = overen is bool ? overen : null;
    } catch (_) {
      // Bez emailu jen skryjeme řádek — zbytek obrazovky funguje.
    }
    if (mounted) setState(() => _loading = false);
  }

  Future<void> _saveIdentity() async {
    if (!_formKey.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() => _saving = true);
    try {
      // Prázdné pole pošleme jako prázdný řetězec → backend ho normalizuje na
      // NULL (viz ProfileUpdateRequest.blank_to_none).
      await getIt<ProfileRepository>().updateProfile({
        'first_name': _firstNameCtrl.text.trim(),
        'last_name': _lastNameCtrl.text.trim(),
        'address': _addressCtrl.text.trim(),
      });
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(l10n.accountSaved),
          backgroundColor: SemanticColors.snackUspechTmavy,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(l10n.accountSaveFailed(_friendlyError(e, l10n))),
          backgroundColor: SemanticColors.snackChyba,
        ),
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Vytáhne čitelnou hlášku ze serverové chyby (Dio → detail), jinak generická.
  static String _friendlyError(Object e, AppLocalizations l10n) {
    if (e is DioException) {
      final data = e.response?.data;
      if (data is Map && data['detail'] != null) {
        return data['detail'].toString();
      }
      if (data is String && data.isNotEmpty) return data;
      return l10n.myDataErrorConnection;
    }
    return e.toString();
  }

  /// ⭐ R3-9: server řekl „už ověřený" ⇒ schovat výzvu a říct to.
  void _poOvereniEmailu() {
    if (!mounted) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() => _emailOveren = true);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(l10n.r39UzOvereno)),
    );
  }

  Future<void> _openChangePassword() async {
    await showDialog<void>(
      context: context,
      builder: (_) => const _ChangePasswordDialog(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.accountTitle),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : Form(
              key: _formKey,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  _SectionHeader(l10n.accountIdentitySection),
                  TextFormField(
                    controller: _firstNameCtrl,
                    textCapitalization: TextCapitalization.words,
                    decoration: InputDecoration(
                      labelText: l10n.wizardV2ProfileFirstName,
                      hintText: l10n.accountFirstNameHint,
                      border: const OutlineInputBorder(),
                    ),
                    validator: (v) {
                      if (v != null && v.trim().length > 100) {
                        return l10n.accountMaxChars(100);
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: _lastNameCtrl,
                    textCapitalization: TextCapitalization.words,
                    decoration: InputDecoration(
                      labelText: l10n.wizardV2ProfileLastName,
                      hintText: l10n.accountLastNameHint,
                      border: const OutlineInputBorder(),
                    ),
                    validator: (v) {
                      if (v != null && v.trim().length > 100) {
                        return l10n.accountMaxChars(100);
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: _addressCtrl,
                    textCapitalization: TextCapitalization.sentences,
                    maxLines: 2,
                    decoration: InputDecoration(
                      labelText: l10n.accountAddress,
                      hintText: l10n.accountAddressHint,
                      border: const OutlineInputBorder(),
                    ),
                    validator: (v) {
                      if (v != null && v.trim().length > 255) {
                        return l10n.accountMaxChars(255);
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 20),

                  _SectionHeader(l10n.accountLoginSection),
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.email_outlined),
                    title: Text(l10n.email),
                    subtitle: Text(
                      _email ?? l10n.accountUnavailable,
                      style: TextStyle(
                        color: _email != null
                            ? Theme.of(context).colorScheme.primary
                            : context.gb.text3,
                      ),
                    ),
                  ),
                  // ⭐ R3-9 (3. 11. 2026): neověřený e-mail ⇒ poslat znovu.
                  if (_emailOveren == false)
                    OvereniEmailuPolozka(
                      odeslat: getIt<AccountApiClient>().resendVerification,
                      poOvereni: _poOvereniEmailu,
                    ),
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.lock_outline),
                    title: Text(l10n.password),
                    subtitle: const Text('••••••••'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: _openChangePassword,
                  ),
                  const SizedBox(height: 20),

                  // ⭐ VV-R1 B (29. 10. 2026): pozvánky členů domácnosti.
                  _SectionHeader(l10n.vr1SekceDomacnost),
                  PozvankyDomacnostiPolozka(jeSpravce: _jeSpravce),
                  const SizedBox(height: 24),

                  // ─── Privacy info (mirror ProfilePage) ───
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: context.gb.infoBg,
                      borderRadius: BorderRadius.circular(8),
                      border: Border(
                        left: BorderSide(color: context.gb.infoLine, width: 3),
                      ),
                    ),
                    child: Text(
                      l10n.accountPrivacyNote,
                      style: TextStyle(
                        fontSize: 12,
                        color: context.gb.infoText,
                      ),
                    ),
                  ),
                  const SizedBox(height: 20),

                  ElevatedButton.icon(
                    onPressed: _saving ? null : _saveIdentity,
                    icon: _saving
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.save_outlined),
                    label: Text(
                      _saving ? l10n.wizardV2ProfileSaving : l10n.accountSave,
                    ),
                    style: ElevatedButton.styleFrom(
                      minimumSize: const Size.fromHeight(48),
                    ),
                  ),
                  const SizedBox(height: 32),
                ],
              ),
            ),
    );
  }
}

class _SectionHeader extends StatelessWidget {
  const _SectionHeader(this.title);
  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 8, bottom: 8),
      child: Text(
        title,
        style: Theme.of(context).textTheme.titleSmall?.copyWith(
              color: Theme.of(context).colorScheme.primary,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.5,
            ),
      ),
    );
  }
}

/// Dialog pro změnu hesla — 3 pole (současné, nové, potvrzení). Volá
/// POST /auth/change-password. Hesla nikdy nezapisuje do logu ani úložiště.
class _ChangePasswordDialog extends StatefulWidget {
  const _ChangePasswordDialog();

  @override
  State<_ChangePasswordDialog> createState() => _ChangePasswordDialogState();
}

class _ChangePasswordDialogState extends State<_ChangePasswordDialog> {
  final _formKey = GlobalKey<FormState>();
  final _currentCtrl = TextEditingController();
  final _newCtrl = TextEditingController();
  final _confirmCtrl = TextEditingController();
  bool _obscure = true;
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
    _currentCtrl.dispose();
    _newCtrl.dispose();
    _confirmCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() => _error = null);
    if (!_formKey.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() => _submitting = true);
    try {
      await getIt<AccountApiClient>().changePassword(
        currentPassword: _currentCtrl.text,
        newPassword: _newCtrl.text,
      );
      if (!mounted) return;
      // Zachyť messenger PŘED pop — po zavření dialogu je jeho context neplatný.
      final messenger = ScaffoldMessenger.of(context);
      Navigator.of(context).pop();
      messenger.showSnackBar(
        SnackBar(
          content: Text(l10n.accountPasswordChanged),
          backgroundColor: SemanticColors.snackUspechTmavy,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = _AccountPageState._friendlyError(e, l10n);
        _submitting = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      title: Text(l10n.accountChangePasswordTitle),
      content: Form(
        key: _formKey,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextFormField(
                controller: _currentCtrl,
                obscureText: _obscure,
                decoration: InputDecoration(
                  labelText: l10n.accountCurrentPassword,
                  border: const OutlineInputBorder(),
                ),
                validator: (v) => (v == null || v.isEmpty)
                    ? l10n.accountCurrentPasswordRequired
                    : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _newCtrl,
                obscureText: _obscure,
                decoration: InputDecoration(
                  labelText: l10n.resetPasswordNew,
                  helperText: l10n.accountPasswordMinHint,
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    icon: Icon(
                      _obscure ? Icons.visibility_off : Icons.visibility,
                    ),
                    onPressed: () => setState(() => _obscure = !_obscure),
                  ),
                ),
                validator: (v) {
                  if (v == null || v.length < 8) {
                    return l10n.accountPasswordTooShort;
                  }
                  if (v == _currentCtrl.text) {
                    return l10n.accountPasswordMustDiffer;
                  }
                  return null;
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _confirmCtrl,
                obscureText: _obscure,
                decoration: InputDecoration(
                  labelText: l10n.accountNewPasswordAgain,
                  border: const OutlineInputBorder(),
                ),
                validator: (v) =>
                    v != _newCtrl.text ? l10n.resetPasswordMismatch : null,
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(
                  _error!,
                  style: TextStyle(color: context.gb.bad, fontSize: 13),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _submitting ? null : () => Navigator.of(context).pop(),
          child: Text(l10n.cancel),
        ),
        ElevatedButton(
          onPressed: _submitting ? null : _submit,
          child: _submitting
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : Text(l10n.accountChangePasswordButton),
        ),
      ],
    );
  }
}
