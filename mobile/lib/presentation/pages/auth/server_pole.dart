/// ════════════════════════════════════════════════════════════════════════
/// 📱 Pole „Server" na přihlašovací obrazovce (vlna „Tvůj server",
/// 27. 10. 2026, VV-B1). Ukazuje, ke kterému serveru se appka hlásí, a umí
/// ho změnit — ⭐ jen když jsou všechny záznamy odeslané (Q3, §3.7).
///
/// ⛔ Nic z výpočtu dávky ani z alarmů. Úklid „jako čerstvý telefon" dělá
/// až přihlášení k novému serveru (`AuthRepositoryImpl._reconcileAccount`).
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart';
import 'package:mobile/presentation/pages/auth/server_qr_skener_page.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';

/// Pole „Server" (adresa + „Změnit server").
class ServerPole extends StatefulWidget {
  const ServerPole({super.key, this.zakazano = false, this.skenujQr});

  /// Během přihlašování se server měnit nesmí.
  final bool zakazano;

  /// 📷 RUN8 A19 / VV-B12: načtení QR kódu (vrací surový text, `null` =
  /// zrušeno). `null` ⇒ skener ZXing ([ServerQrSkenerPage]). Jen pro testy.
  @visibleForTesting
  final Future<String?> Function(BuildContext context)? skenujQr;

  @override
  State<ServerPole> createState() => _ServerPoleState();
}

class _ServerPoleState extends State<ServerPole> {
  final _ctrl = TextEditingController();
  bool _upravuji = false;
  bool _pracuji = false;
  String? _chyba;
  PocetNeodeslanych? _neodeslane;

  /// Kam se měl server změnit, když to neodeslané záznamy odmítly (c3).
  String? _cil;

  @override
  void initState() {
    super.initState();
    _upravuji = ServerConfig.origin == null;
    _ctrl.text = ServerConfig.origin ?? '';
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  AppDatabase? get _db => GetIt.instance.isRegistered<AppDatabase>()
      ? GetIt.instance<AppDatabase>()
      : null;

  Future<PocetNeodeslanych> _pocitej() async {
    final db = _db;
    if (db == null) return PocetNeodeslanych.nic;
    return db.pocetNeodeslanych();
  }

  Future<void> _ulozit() async {
    final l10n = AppLocalizations.of(context)!;
    setState(() {
      _pracuji = true;
      _chyba = null;
      _neodeslane = null;
    });
    final v = await zmenServer(_ctrl.text, pocitej: _pocitej);
    if (!mounted) return;
    setState(() {
      _pracuji = false;
      switch (v.stav) {
        case StavZmenyServeru.ok:
        case StavZmenyServeru.bezeZmeny:
          _upravuji = false;
          _ctrl.text = ServerConfig.origin ?? _ctrl.text;
        case StavZmenyServeru.neplatna:
          _chyba = l10n.vsServerNeplatna;
        case StavZmenyServeru.nepovolena:
          _chyba = l10n.vsServerNepovolena;
        case StavZmenyServeru.neniGlucoBite:
          _chyba = l10n.vsServerNeniGlucoBite;
        case StavZmenyServeru.nedostupny:
          _chyba = l10n.vsServerNedostupny;
        case StavZmenyServeru.neodeslane:
          _neodeslane = v.pocet;
          _cil = v.origin;
          _chyba = l10n.vsNeodeslaneServer(
            v.pocet?.popisCs() ?? '',
            ServerConfig.origin ?? '?',
          );
      }
    });
    if (v.stav == StavZmenyServeru.ok) {
      ScaffoldMessenger.maybeOf(context)
          ?.showSnackBar(SnackBar(content: Text(l10n.vsServerUlozeno)));
    }
  }

  Future<void> _zahodit() async {
    final db = _db;
    final pocet = _neodeslane;
    if (db == null || pocet == null) return;
    final ok = await showZahoditNeodeslaneDialog(context, pocet);
    if (!ok || !mounted) return;
    await db.zahodNeodeslane();
    if (!mounted) return;
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      SnackBar(
        content: Text(AppLocalizations.of(context)!.vsZahoditHotovo),
      ),
    );
    setState(() {
      _neodeslane = null;
      _chyba = null;
    });
  }

  /// ⭐ §3.7 (c1): uložit do souboru (trvalá kopie, ověřená zpětným
  /// čtením) — teprve pak se záznamy uvolní a server půjde změnit.
  Future<void> _exportovat() async {
    final uvolneno = await showExportNeodeslanychDialog(context, db: _db);
    if (!uvolneno || !mounted) return;
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      SnackBar(
        content: Text(AppLocalizations.of(context)!.vs2ExportUvolneno),
      ),
    );
    setState(() {
      _neodeslane = null;
      _chyba = null;
    });
  }

  /// ⭐ §3.7 (c3): jen při změně SERVERU — záznamy do karantény, ⛔ nic se
  /// neodešle, dokud se po přihlášení nepotvrdí „patří to mně" (MOJE).
  Future<void> _odeslatNaNovyServer() async {
    final db = _db;
    final cil = _cil;
    if (db == null || cil == null) return;
    final sber = await seberNeodeslane(db);
    final zdroj = await zdrojVTelefonu();
    if (!mounted) return;
    final ok = await showOdeslatNaNovyServerDialog(
      context,
      sber: sber,
      puvodniServer: zdroj.server ?? '?',
    );
    if (!ok || !mounted) return;
    try {
      await presunDoKaranteny(db, sber: sber, zdroj: zdroj, cilServer: cil);
    } catch (e) {
      if (!mounted) return;
      setState(() => _chyba = AppLocalizations.of(context)!.vs2ExportNejde('$e'));
      return;
    }
    if (!mounted) return;
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      SnackBar(
        content: Text(AppLocalizations.of(context)!.vs2NovyServerHotovo),
      ),
    );
    // Teď už nic neblokuje ⇒ dokonči změnu serveru (ověření adresy).
    _ctrl.text = cil;
    await _ulozit();
  }

  /// 📷 RUN8 A19 / VV-B12: QR kód s adresou serveru ⇒ kontrola
  /// ([adresaServeruZQr], ⛔ tajemství v QR) ⇒ POTVRZENÍ člověkem ⇒ adresa
  /// do pole. Uloží se až běžným „Uložit“ (ověření serveru i pojistka Q3).
  Future<void> _nacistQr() async {
    final l10n = AppLocalizations.of(context)!;
    final skenuj = widget.skenujQr ??
        (BuildContext c) => Navigator.of(c).push<String>(
              MaterialPageRoute<String>(
                builder: (_) => const ServerQrSkenerPage(),
              ),
            );
    final text = await skenuj(context);
    if (!mounted || text == null) return;
    final v = adresaServeruZQr(text);
    final origin = v.origin;
    if (v.stav != StavQrServeru.ok || origin == null) {
      setState(() {
        _chyba = switch (v.stav) {
          StavQrServeru.tajemstviNeboCesta => l10n.vsServerQrTajemstvi,
          StavQrServeru.nepovolena => l10n.vsServerNepovolena,
          _ => l10n.vsServerQrNeniAdresa,
        };
      });
      return;
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const ValueKey('server-qr-potvrzeni'),
        icon: const Icon(Icons.qr_code_2),
        title: Text(l10n.vsServerQrPotvrzeniTitulek),
        content: Text(l10n.vsServerQrPotvrzeniText(origin)),
        actions: [
          TextButton(
            key: const ValueKey('server-qr-zrusit'),
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.cancel),
          ),
          FilledButton(
            key: const ValueKey('server-qr-pouzit'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.vsServerQrPouzit),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() {
      _ctrl.text = origin;
      _chyba = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final origin = ServerConfig.origin;
    if (!_upravuji && origin != null) {
      return Row(
        key: const ValueKey('server-pole-zobrazeni'),
        children: [
          const Icon(Icons.dns_outlined, size: 18),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              '${l10n.vsServerLabel}: $origin',
              style: theme.textTheme.bodySmall,
              overflow: TextOverflow.ellipsis,
            ),
          ),
          TextButton(
            key: const ValueKey('server-pole-zmenit'),
            onPressed: widget.zakazano
                ? null
                : () => setState(() => _upravuji = true),
            child: Text(l10n.vsServerZmenit),
          ),
        ],
      );
    }
    return Column(
      key: const ValueKey('server-pole-uprava'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (origin == null) ...[
          Text(
            l10n.vsServerNeznamy,
            key: const ValueKey('server-pole-neznamy'),
            style: theme.textTheme.bodyMedium
                ?.copyWith(color: theme.colorScheme.error),
          ),
          const SizedBox(height: 8),
        ],
        TextField(
          key: const ValueKey('server-pole-vstup'),
          controller: _ctrl,
          enabled: !widget.zakazano && !_pracuji,
          keyboardType: TextInputType.url,
          autocorrect: false,
          decoration: InputDecoration(
            labelText: l10n.vsServerLabel,
            hintText: l10n.vsServerHint,
            // 📱 TP-4 (zkouška 24. 11. 2026): majitel nevěděl, že adresu
            // musí potvrdit tlačítkem — bez něj appka zůstane u starého
            // serveru a registrace / přihlášení jde jinam.
            helperText: l10n.vsServerNapoveda,
            helperMaxLines: 3,
            prefixIcon: const Icon(Icons.dns_outlined),
            // 📷 RUN8 A19 / VV-B12: adresa z QR kódu (po potvrzení).
            suffixIcon: IconButton(
              key: const ValueKey('server-pole-qr'),
              tooltip: l10n.vsServerQrTlacitko,
              icon: const Icon(Icons.qr_code_scanner),
              onPressed: widget.zakazano || _pracuji ? null : _nacistQr,
            ),
          ),
          onSubmitted: (_) => _ulozit(),
        ),
        if (_chyba != null) ...[
          const SizedBox(height: 8),
          Text(
            _chyba!,
            key: const ValueKey('server-pole-chyba'),
            style: TextStyle(color: theme.colorScheme.error),
          ),
        ],
        if (_neodeslane != null)
          Wrap(
            spacing: 4,
            children: [
              TextButton(
                key: const ValueKey('server-pole-export'),
                onPressed: _exportovat,
                child: Text(l10n.vs2ExportTlacitko),
              ),
              if (_cil != null)
                TextButton(
                  key: const ValueKey('server-pole-novy-server'),
                  onPressed: _odeslatNaNovyServer,
                  child: Text(l10n.vs2NovyServerTlacitko),
                ),
              TextButton(
                key: const ValueKey('server-pole-zahodit'),
                onPressed: _zahodit,
                style: TextButton.styleFrom(
                  foregroundColor: theme.colorScheme.error,
                ),
                child: Text(l10n.vsZahoditTlacitko),
              ),
            ],
          ),
        Align(
          alignment: Alignment.centerRight,
          child: OutlinedButton(
            key: const ValueKey('server-pole-ulozit'),
            onPressed: widget.zakazano || _pracuji ? null : _ulozit,
            child: _pracuji
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : Text(l10n.vsServerUlozit),
          ),
        ),
      ],
    );
  }
}

/// ⭐ §3.7 (c4): potvrzení zahození opsáním slova ZAHODIT. Vrací `true`,
/// jen když člověk slovo opsal a potvrdil.
Future<bool> showZahoditNeodeslaneDialog(
  BuildContext context,
  PocetNeodeslanych pocet,
) async {
  final ok = await showDialog<bool>(
    context: context,
    builder: (_) => ZahoditNeodeslaneDialog(pocet: pocet),
  );
  return ok ?? false;
}

/// Dialog c4 (vydělený kvůli testům).
class ZahoditNeodeslaneDialog extends StatefulWidget {
  const ZahoditNeodeslaneDialog({super.key, required this.pocet});

  final PocetNeodeslanych pocet;

  @override
  State<ZahoditNeodeslaneDialog> createState() =>
      _ZahoditNeodeslaneDialogState();
}

class _ZahoditNeodeslaneDialogState extends State<ZahoditNeodeslaneDialog> {
  final _ctrl = TextEditingController();

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final error = Theme.of(context).colorScheme.error;
    final opsano = slovoZahoditOpsano(_ctrl.text);
    return AlertDialog(
      icon: Icon(Icons.delete_forever_outlined, color: error),
      title: Text(l10n.vsZahoditTitulek),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.vsZahoditText(widget.pocet.popisCs())),
            if (widget.pocet.telemetrie > 0) ...[
              const SizedBox(height: 8),
              Text(l10n.vsZahoditTelemetrie(widget.pocet.telemetrie)),
            ],
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('zahodit-slovo'),
              controller: _ctrl,
              autocorrect: false,
              decoration: const InputDecoration(hintText: kSlovoZahodit),
              onChanged: (_) => setState(() {}),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          key: const ValueKey('zahodit-potvrdit'),
          onPressed: opsano ? () => Navigator.pop(context, true) : null,
          style: TextButton.styleFrom(foregroundColor: error),
          child: Text(l10n.vsZahoditPotvrdit),
        ),
        FilledButton(
          autofocus: true,
          onPressed: () => Navigator.pop(context, false),
          child: Text(l10n.cancel),
        ),
      ],
    );
  }
}
