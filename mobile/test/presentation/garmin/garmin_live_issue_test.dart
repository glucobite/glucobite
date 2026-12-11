import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/presentation/pages/garmin/garmin_dashboard_page.dart';

/// Karta „živě z hodinek" na obrazovce Zdraví & Aktivita (2026-09-04).
///
/// ⛔ PRAVIDLO POZITIVNÍ DETEKCE: „nevíme" se nesmí tvářit jako „víme".
/// Do 2026-09 tady u KAŽDÉ chyby stálo „(spusťte Garmin widget)" — tedy
/// i když widget na zápěstí normálně běžel a jen selhala síť nebo server.
/// Uživatel pak hledal chybu na hodinkách, kde žádná nebyla.
///
///     cd mobile && flutter test test/presentation/garmin/garmin_live_issue_test.dart
DioException _http(int status) {
  final options = RequestOptions(path: '/api/v1/garmin-ciq/latest');
  return DioException(
    requestOptions: options,
    type: DioExceptionType.badResponse,
    response: Response<dynamic>(statusCode: status, requestOptions: options),
  );
}

void main() {
  group('classifyGarminLiveError', () {
    test('404 = server o uživateli nemá ani jeden vzorek', () {
      expect(classifyGarminLiveError(_http(404)), GarminLiveIssue.neverSent);
    });

    test('⛔ 500 NENÍ „hodinky nic neposlaly"', () {
      expect(classifyGarminLiveError(_http(500)), GarminLiveIssue.fetchFailed);
    });

    test('⛔ 401 (vypadlé přihlášení) taky ne', () {
      expect(classifyGarminLiveError(_http(401)), GarminLiveIssue.fetchFailed);
    });

    test('výpadek sítě bez odpovědi = nevíme', () {
      final offline = DioException(
        requestOptions: RequestOptions(path: '/api/v1/garmin-ciq/latest'),
        type: DioExceptionType.connectionError,
      );
      expect(classifyGarminLiveError(offline), GarminLiveIssue.fetchFailed);
    });

    test('libovolná jiná výjimka = nevíme', () {
      expect(
        classifyGarminLiveError(Exception('rozsypaný JSON')),
        GarminLiveIssue.fetchFailed,
      );
    });
  });

  group('garminLiveIssueLabel', () {
    test('404 pošle uživatele spustit widget', () {
      expect(
        garminLiveIssueLabel(GarminLiveIssue.neverSent),
        contains('Garmin widget'),
      );
    });

    test('⛔ selhané načtení NESMÍ svádět na widget', () {
      final label = garminLiveIssueLabel(GarminLiveIssue.fetchFailed);
      expect(label, contains('načíst'));
      expect(label.contains('widget'), isFalse);
    });

    test('⭐ obě věty se od sebe liší', () {
      expect(
        garminLiveIssueLabel(GarminLiveIssue.fetchFailed),
        isNot(garminLiveIssueLabel(GarminLiveIssue.neverSent)),
      );
    });

    test('bez zjištěné příčiny se drží původní (nejčastější) věta', () {
      expect(
        garminLiveIssueLabel(null),
        garminLiveIssueLabel(GarminLiveIssue.neverSent),
      );
    });
  });
}
