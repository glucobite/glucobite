import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

/// Regrese k `llu_http_400` (2026-08-16).
///
/// Background isolate posílal na `/llu/connections/{id}/graph` request BEZ
/// hlavičky `account-id` (SHA-256 z `user.id`). Abbott takový dotaz odmítá
/// **HTTP 400** — tedy „špatně poskládaný request", ne „špatné údaje" (to je
/// 401). Foreground [LibreLinkUpService] i serverový poller hlavičku posílají
/// odjakživa; rozbitá byla jen tahle třetí cesta, a všimlo si toho až to, že
/// majitel přešel z Dexcomu zpátky na Libre (s Dexcomem se background LLU
/// větev vůbec nepoužije).
///
/// Test hlídá TVAR requestu, ne HTTP — proto je čistý a rychlý.
void main() {
  group('lluGraphHeaders', () {
    test('posílá account-id — bez něj Abbott vrací HTTP 400', () {
      final h = BackgroundCgmService.lluGraphHeaders(
        token: 'tok',
        accountId: 'a' * 64,
        loginId: 'user@example.com',
      );

      expect(h['account-id'], 'a' * 64);
      expect(h['login-id'], 'user@example.com');
      expect(h['Authorization'], 'Bearer tok');
    });

    test('product i User-Agent hlásí TÉHOŽ klienta (iOS)', () {
      final h = BackgroundCgmService.lluGraphHeaders(token: 'tok');

      // Dřív tu bylo product: llu.android vs. User-Agent iPhone — zbytečná
      // odchylka od cesty, o které víme, že Abbottovi prochází.
      expect(h['product'], 'llu.ios');
      expect(h['User-Agent'], contains('iPhone'));
      // Verze musí sedět s LibreLinkUpService i se serverovým pollerem.
      expect(h['version'], '4.16.0');
      expect(h['User-Agent'], contains('4.16.0'));
    });

    test('User-Agent NESMÍ prozradit Dart — Abbott by request odmítl', () {
      final ua = BackgroundCgmService.lluGraphHeaders(token: 'tok')['User-Agent']!;
      expect(ua.toLowerCase(), isNot(contains('dart')));
    });

    test('chybějící/prázdné identifikátory se vynechají, ne posílají prázdné',
        () {
      final h = BackgroundCgmService.lluGraphHeaders(
        token: 'tok',
        accountId: '',
        loginId: null,
      );
      expect(h.containsKey('account-id'), isFalse);
      expect(h.containsKey('login-id'), isFalse);
    });
  });
}
