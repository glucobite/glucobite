// 🔎 KDO potvrzení sdílení tvrdí — verze appky jde s potvrzením (23. 9. 2026).
//
// ═══════════════════════════════════════════════════════════════════════════
// 🔴 PROČ TENHLE SOUBOR VZNIKL
// ═══════════════════════════════════════════════════════════════════════════
//
// Server si k potvrzení „vydávám veřejný odkaz ven" ukládal jen **čas**
// (`report_tokens.sharing_acknowledged_at`). ⛔ Nevěděl, **která verze appky**
// — a tedy **které znění věty** v `.arb` — potvrzení vydala. Pro auditní
// stopu čas stačí („někdo potvrdil tehdy"), pro doložení „potvrdil TOHLE
// znění" ⛔ ne.
//
// ⇒ Tělo `POST /export/generate` nese `sharing_ack_client` =
// `DeviceContext.knownAppVersion` — ⭐ **tentýž řetězec**, který appka už
// posílá v heartbeatu dohledu a v telemetrii chyb jako `app_version`.
// ⛔ Žádný nový mechanismus, ⛔ žádná ručně zrcadlená konstanta.
//
// ❔ FAIL-SAFE: verze ještě nezjištěná (`null`) ⇒ pole se VYNECHÁ, server
// zapíše NULL = *nevíme*. ⛔ Nikdy „unknown". ⛔ Export kvůli tomu nestojí.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/presentation/widgets/export_unused_sources_dialog.dart';

String _kodBezKomentaru(String cesta) => File(cesta)
    .readAsStringSync()
    .split('\n')
    .where((r) => !r.trimLeft().startsWith('//'))
    .join('\n');

void main() {
  group('sharing_ack_client v těle požadavku', () {
    test('verze appky jde s potvrzením', () {
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.include,
        const [],
        acknowledged: true,
        clientVersion: '1.9.2+17',
      );
      expect(body['sharing_acknowledged'], isTrue);
      expect(body['sharing_ack_client'], '1.9.2+17');
    });

    test('❔ neznámá verze ⇒ pole se VYNECHÁ, ⛔ ne „unknown"', () {
      // ⭐ Stejný vzor jako `error_telemetry.dart`: radši nic než náhrada,
      // která tvrdí, že něco víme. Server z chybějícího pole udělá NULL.
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.include,
        const [],
        acknowledged: true,
        clientVersion: null,
      );
      expect(body.containsKey('sharing_ack_client'), isFalse);
      expect(body['sharing_acknowledged'], isTrue,
          reason: '⛔ Chybějící verze ⛔ nesmí shodit potvrzení.',);
    });

    test('prázdná verze ⇒ pole se VYNECHÁ', () {
      for (final prazdna in ['', '   ']) {
        final body = buildGenerateBodyForDecision(
          ExportUnusedSourcesDecision.include,
          const [],
          acknowledged: true,
          clientVersion: prazdna,
        );
        expect(body.containsKey('sharing_ack_client'), isFalse,
            reason: '🔴 „$prazdna" by server dostal jako verzi.',);
      }
    });

    test('bez parametru je tělo na drátě jako dřív (zpětná kompatibilita)', () {
      final body = buildGenerateBodyForDecision(
        ExportUnusedSourcesDecision.include,
        const [],
        acknowledged: true,
      );
      expect(body.keys.toList(), ['sharing_acknowledged']);
    });
  });

  group('⭐ tentýž zdroj verze jako heartbeat', () {
    test('export_page bere verzi z DeviceContext.instance.resolve()', () {
      // 🪤 Kdyby někdo do těla dal ručně opsaný řetězec z pubspecu, po bumpu
      // verze by doklad tiše lhal. Proto se měří na ZDROJI, ne na hodnotě.
      final kod = _kodBezKomentaru(
        'lib/presentation/pages/export/export_page.dart',
      );
      expect(kod.contains('DeviceContext.instance.resolve()'), isTrue,
          reason: '🔴 export_page ⛔ nebere verzi z DeviceContext ⇒ server '
              'nedostane, KDO potvrzení tvrdí (nebo dostane konstantu).',);
      expect(kod.contains("device?['app_version']"), isTrue);
      expect(kod.contains('clientVersion:'), isTrue,
          reason: '🔴 Verze se zjistí, ⛔ ale do těla nejde.',);
    });

    test('heartbeat používá tentýž zdroj (vzor, ze kterého export čerpá)', () {
      final kod = _kodBezKomentaru(
        'lib/core/services/background_cgm_service.dart',
      );
      expect(kod.contains('DeviceContext.instance.resolve()'), isTrue);
      expect(kod.contains("appVersion: typed<String>(device?['app_version'])"),
          isTrue,
          reason: '⛔ Vzor, ze kterého export čerpá, zmizel — ověř, odkud '
              'se teď verze bere, a sjednoť.',);
    });
  });
}
