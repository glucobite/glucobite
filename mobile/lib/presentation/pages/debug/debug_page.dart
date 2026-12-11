// GlucoBite Open - VEREJNA NAHRADA souboru
// mobile/lib/presentation/pages/debug/debug_page.dart (tools/export/nahrady-core.toml).
//
// Soukroma ladici stranka obsahuje pokusy s primym ctenim senzoru Libre pres
// NFC / BLE. Ty ve verejne verzi nejsou (rozhodnuti 4. 11. 2026), proto je tu
// jen informacni stranka. Trasa /debug je i tak jen ve vyvojarskem buildu.
import 'package:flutter/material.dart';

class DebugPage extends StatelessWidget {
  const DebugPage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Ladění')),
      body: const Padding(
        padding: EdgeInsets.all(24),
        child: Center(
          child: Text(
            'Vývojářské nástroje nejsou ve veřejné verzi aplikace k dispozici.',
            textAlign: TextAlign.center,
          ),
        ),
      ),
    );
  }
}
