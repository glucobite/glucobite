/// ════════════════════════════════════════════════════════════════════════
/// 📷 RUN8 A19 / VV-B12 (5. 11. 2026): skener QR kódu s ADRESOU serveru.
///
/// Stejný skener jako u potravin (ZXing, `flutter_zxing`), jen QR kódy.
/// Vrátí SUROVÝ text prvního platného QR (`Navigator.pop(text)`); co s ním,
/// rozhodne pole „Server“ (`adresaServeruZQr` + potvrzení člověkem).
/// ⛔ Nic neukládá, nic neposílá. DK11: když se kamera nespustí, řekne proč
/// (věty sdílí se skenerem potravin).
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_zxing/flutter_zxing.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart'
    show popisChybyKamery;

class ServerQrSkenerPage extends StatefulWidget {
  const ServerQrSkenerPage({super.key});

  @override
  State<ServerQrSkenerPage> createState() => _ServerQrSkenerPageState();
}

class _ServerQrSkenerPageState extends State<ServerQrSkenerPage> {
  static const _limitStartuKamery = Duration(seconds: 15);

  bool _hotovo = false;
  bool _kameraOhlasena = false;
  String? _chybaKamery;
  Timer? _hlidacStartu;

  @override
  void initState() {
    super.initState();
    _hlidacStartu = Timer(_limitStartuKamery, () {
      if (!mounted || _kameraOhlasena) return;
      setState(
        () => _chybaKamery =
            popisChybyKamery(AppLocalizations.of(context)!, null),
      );
    });
  }

  @override
  void dispose() {
    _hlidacStartu?.cancel();
    super.dispose();
  }

  void _onKamera(Object? controller, Exception? chyba) {
    if (!mounted) return;
    _kameraOhlasena = true;
    _hlidacStartu?.cancel();
    if (controller != null && chyba == null) {
      if (_chybaKamery != null) setState(() => _chybaKamery = null);
      return;
    }
    setState(
      () => _chybaKamery =
          popisChybyKamery(AppLocalizations.of(context)!, chyba),
    );
  }

  void _onScan(Code code) {
    if (_hotovo || !code.isValid) return;
    final text = code.text;
    if (text == null || text.isEmpty) return;
    _hotovo = true;
    Navigator.pop(context, text);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final chyba = _chybaKamery;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.vsServerQrTitulek)),
      body: Stack(
        children: [
          ReaderWidget(
            onScan: _onScan,
            onControllerCreated: _onKamera,
            codeFormat: Format.qrCode,
            cropPercent: 0,
            tryHarder: true,
            showScannerOverlay: false,
            showGallery: false,
            showToggleCamera: false,
            showFlashlight: true,
            actionButtonsAlignment: Alignment.topCenter,
            actionButtonsPadding: const EdgeInsets.all(16),
          ),
          Align(
            alignment: Alignment.bottomCenter,
            child: Card(
              margin: const EdgeInsets.all(16),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  chyba ?? l10n.vsServerQrNapoveda,
                  key: const ValueKey('server-qr-napoveda'),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
