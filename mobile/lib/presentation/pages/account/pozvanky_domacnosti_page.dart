/// ════════════════════════════════════════════════════════════════════════
/// 👪 VV-R1 B (29. 10. 2026) — pozvánky členů domácnosti (jen správce).
///
/// Majitel 28. 10. 2026: *„ohledne registrace a domacnosti -> prosim B ->
/// jednoznacne“*; zadání 27. 10.: *„aby si kazdy mohl pridat sam sebe a pka
/// i pripadne dalsi cleny "domacnosti"“*.
///
///   • vytvořit pozvánku (poznámka „pro koho") ⇒ kód + odkaz se ukážou
///     ⭐ JEDNOU v okně (kopírovat / sdílet); po zavření je appka už nemá;
///   • seznam se stavem (čeká / použitá / prošlá / zrušená);
///   • zrušení aktivní pozvánky s potvrzením.
///
/// ⛔ Kód ani odkaz se nelogují ani neukládají (žijí jen v okně).
/// ⛔ Nic z výpočtu dávky ani z alarmů. Člen = samostatný účet, ⛔ sdílení dat.
/// Návrh: `docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md`.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/data/remote/account_api_client.dart';
import 'package:mobile/data/remote/household_invites_api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Cesta stránky pozvánek.
const String kPozvankyDomacnostiRoute = '/household-invites';

/// Co ukázat v Účtu v sekci „Domácnost".
enum StavPozvanekUctu {
  /// Server pozvánky umí a uživatel je správce (nebo to nevíme ⇒ ukázat,
  /// 403 se přeloží na „jen správce").
  dostupne,

  /// Server řekl, že uživatel není správce.
  nejsteSpravce,

  /// Server pozvánky neumí (starší verze / modul vypnutý).
  serverNeumi,

  /// Moduly serveru neznáme (version-info se nepodařilo načíst).
  nezname,
}

/// Čistá funkce: sekce „Domácnost" v Účtu. [jeSpravce] = `is_admin`
/// z `/auth/me` (`null` = nevíme).
StavPozvanekUctu stavPozvanekUctu({
  required VersionInfoModuly moduly,
  required bool? jeSpravce,
}) {
  if (!moduly.znamo) return StavPozvanekUctu.nezname;
  if (moduly.pozvankyDomacnosti != true) return StavPozvanekUctu.serverNeumi;
  if (jeSpravce == false) return StavPozvanekUctu.nejsteSpravce;
  return StavPozvanekUctu.dostupne;
}

/// Datum a čas pro člověka (bez locale dat intl — cs/sk „5. 11. 2026 14:05",
/// en „11/5/2026 14:05").
String casPozvanky(DateTime? cas, AppLocalizations l10n) {
  if (cas == null) return l10n.vr1DatumNezname;
  final l = cas.toLocal();
  final hm = '${l.hour.toString().padLeft(2, '0')}:'
      '${l.minute.toString().padLeft(2, '0')}';
  if (l10n.localeName.startsWith('en')) {
    return '${l.month}/${l.day}/${l.year} $hm';
  }
  return '${l.day}. ${l.month}. ${l.year} $hm';
}

/// Věta pro chybu API pozvánek (⛔ syrový výpis ze serveru).
String textChybyPozvanek(
  Object e,
  AppLocalizations l10n, {
  required String obecna,
}) {
  if (e is DioException) {
    switch (e.response?.statusCode) {
      case 403:
        return l10n.vr1ChybaNeniSpravce;
      case 404:
        return l10n.vr1ServerNeumi;
    }
  }
  return obecna;
}

/// Sekce „Domácnost" v Účtu: položka „Pozvat člena domácnosti", nebo věta
/// proč tu není (DK11 — ⛔ potichu zmizet).
class PozvankyDomacnostiPolozka extends StatelessWidget {
  const PozvankyDomacnostiPolozka({super.key, required this.jeSpravce});

  final bool? jeSpravce;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ValueListenableBuilder<VersionInfoModuly>(
      valueListenable: ServerConfig.moduly,
      builder: (context, moduly, _) {
        final stav = stavPozvanekUctu(moduly: moduly, jeSpravce: jeSpravce);
        if (stav == StavPozvanekUctu.dostupne) {
          return ListTile(
            key: const ValueKey('pozvanky-polozka'),
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.group_add_outlined),
            title: Text(l10n.vr1PozvatTitulek),
            subtitle: Text(l10n.vr1PozvatPopis),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => context.push(kPozvankyDomacnostiRoute),
          );
        }
        final text = switch (stav) {
          StavPozvanekUctu.nejsteSpravce => l10n.vr1NejsteSpravce,
          StavPozvanekUctu.serverNeumi => l10n.vr1ServerNeumi,
          _ => l10n.vr1ServerNezname,
        };
        return ListTile(
          key: const ValueKey('pozvanky-nedostupne'),
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.info_outline),
          title: Text(text, style: Theme.of(context).textTheme.bodyMedium),
        );
      },
    );
  }
}

/// Stránka správy pozvánek.
class PozvankyDomacnostiPage extends StatefulWidget {
  const PozvankyDomacnostiPage({super.key, this.api, this.sdilejText});

  /// V testech falešné API. `null` ⇒ autentizované Dio appky.
  final HouseholdInvitesApi? api;

  /// Sdílení textu (v testech podvrh). `null` ⇒ systémové sdílení.
  final Future<void> Function(String text, String predmet)? sdilejText;

  @override
  State<PozvankyDomacnostiPage> createState() => _PozvankyDomacnostiPageState();
}

class _PozvankyDomacnostiPageState extends State<PozvankyDomacnostiPage> {
  final _poznamkaCtrl = TextEditingController();
  late final HouseholdInvitesApi _api = widget.api ??
      HouseholdInvitesApi(dio: getIt<AccountApiClient>().dio);

  List<PolozkaPozvanky>? _seznam;
  String? _chybaSeznamu;
  bool _nacitam = true;
  bool _vytvarim = false;
  final Set<int> _ruseni = <int>{};

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  @override
  void dispose() {
    _poznamkaCtrl.dispose();
    super.dispose();
  }

  void _snack(String text) {
    ScaffoldMessenger.maybeOf(context)
        ?.showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _nacti() async {
    setState(() {
      _nacitam = true;
      _chybaSeznamu = null;
    });
    try {
      final s = await _api.seznam();
      if (!mounted) return;
      setState(() {
        _seznam = s;
        _nacitam = false;
      });
    } catch (e) {
      if (!mounted) return;
      final l10n = AppLocalizations.of(context)!;
      setState(() {
        _chybaSeznamu = textChybyPozvanek(e, l10n, obecna: l10n.vr1ChybaNacist);
        _nacitam = false;
      });
    }
  }

  Future<void> _vytvor() async {
    final l10n = AppLocalizations.of(context)!;
    setState(() => _vytvarim = true);
    NovaPozvanka? nova;
    String? chyba;
    try {
      nova = await _api.vytvor(poznamka: _poznamkaCtrl.text);
    } catch (e) {
      chyba = e is DioException && e.response?.statusCode == 409
          ? l10n.vr1ChybaStrop
          : textChybyPozvanek(e, l10n, obecna: l10n.vr1ChybaVytvorit);
    }
    if (!mounted) return;
    setState(() => _vytvarim = false);
    final pozvanka = nova;
    if (pozvanka == null) {
      _snack(chyba ?? l10n.vr1ChybaVytvorit);
      return;
    }
    _poznamkaCtrl.clear();
    // ⭐ Kód žije jen v tomhle okně — po zavření ho appka nemá (⛔ stav
    // stránky, ⛔ úložiště, ⛔ log).
    await showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (_) => _NovaPozvankaDialog(
        pozvanka: pozvanka,
        sdilejText: widget.sdilejText,
      ),
    );
    if (mounted) await _nacti();
  }

  Future<void> _zrus(PolozkaPozvanky p) async {
    final l10n = AppLocalizations.of(context)!;
    final popis = (p.poznamka?.trim().isNotEmpty ?? false)
        ? p.poznamka!.trim()
        : l10n.vr1BezPoznamky;
    final ano = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.vr1ZrusitTitulek),
        content: Text(l10n.vr1ZrusitText(popis)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.vr1Ponechat),
          ),
          FilledButton(
            key: const ValueKey('pozvanka-zrusit-potvrdit'),
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(ctx).colorScheme.error,
            ),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.vr1ZrusitAno),
          ),
        ],
      ),
    );
    if (ano != true || !mounted) return;
    setState(() => _ruseni.add(p.id));
    String zprava;
    try {
      await _api.zrus(p.id);
      zprava = l10n.vr1Zruseno;
    } catch (e) {
      final status = e is DioException ? e.response?.statusCode : null;
      zprava = switch (status) {
        409 => l10n.vr1ChybaUzPouzita,
        404 => l10n.vr1ChybaNeexistuje,
        _ => textChybyPozvanek(e, l10n, obecna: l10n.vr1ChybaZrusit),
      };
    }
    if (!mounted) return;
    setState(() => _ruseni.remove(p.id));
    _snack(zprava);
    await _nacti();
  }

  String _stavText(PolozkaPozvanky p, AppLocalizations l10n) =>
      switch (p.stav) {
        StavPozvanky.aktivni => l10n.vr1StavAktivni(casPozvanky(p.platiDo, l10n)),
        StavPozvanky.pouzita => l10n.vr1StavPouzita(casPozvanky(p.pouzito, l10n)),
        StavPozvanky.prosla => l10n.vr1StavProsla(casPozvanky(p.platiDo, l10n)),
        StavPozvanky.zrusena => l10n.vr1StavZrusena(casPozvanky(p.zruseno, l10n)),
        StavPozvanky.neznamy => l10n.vr1StavNeznamy,
      };

  Widget _seznamWidget(AppLocalizations l10n) {
    if (_nacitam && _seznam == null) {
      return const Padding(
        padding: EdgeInsets.all(24),
        child: Center(child: CircularProgressIndicator()),
      );
    }
    final chyba = _chybaSeznamu;
    if (chyba != null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            chyba,
            key: const ValueKey('pozvanky-chyba'),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
          Align(
            alignment: Alignment.centerRight,
            child: TextButton(
              onPressed: _nacti,
              child: Text(l10n.vr1ZkusitZnovu),
            ),
          ),
        ],
      );
    }
    final seznam = _seznam ?? const <PolozkaPozvanky>[];
    if (seznam.isEmpty) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Text(l10n.vr1SeznamPrazdny),
      );
    }
    return Column(
      children: [
        for (final p in seznam)
          ListTile(
            key: ValueKey('pozvanka-${p.id}'),
            contentPadding: EdgeInsets.zero,
            leading: Icon(
              p.stav == StavPozvanky.aktivni
                  ? Icons.mail_outline
                  : p.stav == StavPozvanky.pouzita
                      ? Icons.how_to_reg_outlined
                      : Icons.block_outlined,
            ),
            title: Text(
              (p.poznamka?.trim().isNotEmpty ?? false)
                  ? p.poznamka!.trim()
                  : l10n.vr1BezPoznamky,
            ),
            subtitle: Text(_stavText(p, l10n)),
            trailing: p.stav == StavPozvanky.aktivni
                ? TextButton(
                    key: ValueKey('pozvanka-zrusit-${p.id}'),
                    onPressed: _ruseni.contains(p.id) ? null : () => _zrus(p),
                    child: Text(l10n.vr1ZrusitTlacitko),
                  )
                : null,
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.vr1StrankaTitulek)),
      body: RefreshIndicator(
        onRefresh: _nacti,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(l10n.vr1StrankaPopis, style: theme.textTheme.bodyMedium),
            const SizedBox(height: 16),
            TextField(
              key: const ValueKey('pozvanka-poznamka'),
              controller: _poznamkaCtrl,
              maxLength: 120,
              enabled: !_vytvarim,
              textCapitalization: TextCapitalization.sentences,
              decoration: InputDecoration(
                labelText: l10n.vr1PoznamkaLabel,
                hintText: l10n.vr1PoznamkaHint,
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 8),
            FilledButton.icon(
              key: const ValueKey('pozvanka-vytvorit'),
              onPressed: _vytvarim ? null : _vytvor,
              icon: _vytvarim
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.group_add_outlined),
              label: Text(l10n.vr1Vytvorit),
            ),
            const SizedBox(height: 24),
            Text(l10n.vr1SeznamNadpis, style: theme.textTheme.titleMedium),
            const SizedBox(height: 8),
            _seznamWidget(l10n),
          ],
        ),
      ),
    );
  }
}

/// Okno s kódem — ⭐ jediné místo, kde je kód vidět.
class _NovaPozvankaDialog extends StatelessWidget {
  const _NovaPozvankaDialog({required this.pozvanka, this.sdilejText});

  final NovaPozvanka pozvanka;
  final Future<void> Function(String text, String predmet)? sdilejText;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final scheme = Theme.of(context).colorScheme;
    final datum = casPozvanky(pozvanka.platiDo, l10n);
    void snack(String t) => ScaffoldMessenger.maybeOf(context)
        ?.showSnackBar(SnackBar(content: Text(t)));

    Future<void> kopiruj(String text) async {
      await Clipboard.setData(ClipboardData(text: text));
      snack(l10n.vr1Zkopirovano);
    }

    Future<void> sdilej() async {
      final text = l10n.vr1SdiletText(pozvanka.kod, pozvanka.odkaz, datum);
      final f = sdilejText;
      if (f != null) {
        await f(text, l10n.vr1SdiletPredmet);
      } else {
        await Share.share(text, subject: l10n.vr1SdiletPredmet);
      }
    }

    return AlertDialog(
      title: Text(l10n.vr1KodJenTedTitulek),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(l10n.vr1KodJenTedText(datum)),
            const SizedBox(height: 16),
            SelectableText(
              pozvanka.kod,
              key: const ValueKey('pozvanka-kod'),
              textAlign: TextAlign.center,
              style: TextStyle(
                fontFamily: 'monospace',
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: scheme.primary,
              ),
            ),
            if (pozvanka.odkaz.isNotEmpty) ...[
              const SizedBox(height: 8),
              SelectableText(
                pozvanka.odkaz,
                key: const ValueKey('pozvanka-odkaz'),
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
            const SizedBox(height: 12),
            Wrap(
              alignment: WrapAlignment.center,
              spacing: 8,
              runSpacing: 8,
              children: [
                OutlinedButton.icon(
                  key: const ValueKey('pozvanka-kopirovat-kod'),
                  onPressed: () => kopiruj(pozvanka.kod),
                  icon: const Icon(Icons.copy),
                  label: Text(l10n.vr1KopirovatKod),
                ),
                if (pozvanka.odkaz.isNotEmpty)
                  OutlinedButton.icon(
                    key: const ValueKey('pozvanka-kopirovat-odkaz'),
                    onPressed: () => kopiruj(pozvanka.odkaz),
                    icon: const Icon(Icons.link),
                    label: Text(l10n.vr1KopirovatOdkaz),
                  ),
                OutlinedButton.icon(
                  key: const ValueKey('pozvanka-sdilet'),
                  onPressed: sdilej,
                  icon: const Icon(Icons.share),
                  label: Text(l10n.vr1Sdilet),
                ),
              ],
            ),
          ],
        ),
      ),
      actions: [
        FilledButton(
          key: const ValueKey('pozvanka-zavrit'),
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.vr1ZavritKod),
        ),
      ],
    );
  }
}
