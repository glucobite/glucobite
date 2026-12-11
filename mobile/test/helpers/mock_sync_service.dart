import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/remote/sync_outcome.dart';
import 'package:mobile/data/remote/sync_service.dart';

/// SDÍLENÝ mock [SyncService].
///
/// Stejný důvod jako u `mock_user_settings_service.dart`: `SyncService` má
/// hodně getterů/streamů a každý nový (např. `outcomeStream`, `lastSyncAttempt`
/// z auditu O-02/AUD7-010) rozbil naráz víc testů. Defaulty tady = „sync nikdy
/// neběžel, nic nevisí".
///
/// Pravidlo: nový veřejný getter/stream v `SyncService` → přidej sem default.
class MockSyncService extends Mock implements SyncService {}

/// Mock, který se tváří jako čerstvě vytvořený SyncService (nikdy nesyncoval).
MockSyncService createMockSyncService() {
  final mock = MockSyncService();
  stubSyncServiceDefaults(mock);
  return mock;
}

void stubSyncServiceDefaults(MockSyncService m) {
  when(() => m.isSyncing).thenReturn(false);
  when(() => m.syncingStream).thenAnswer((_) => const Stream<bool>.empty());
  when(() => m.lastSyncTime).thenReturn(null);
  when(() => m.lastSyncStream)
      .thenAnswer((_) => const Stream<DateTime?>.empty());
  when(() => m.lastSyncAttempt).thenReturn(null);
  when(() => m.lastCompletedWasPartial).thenReturn(false);
  when(() => m.lastOutcome).thenReturn(null);
  when(() => m.serverSupportsChangeFeedV2).thenReturn(null);
  when(() => m.outcomeStream)
      .thenAnswer((_) => const Stream<SyncOutcome>.empty());
  // `startListening()` / `dispose()` vracejí void — nestubované metody vrací
  // v mocktail null a void ho zahodí, takže stub nepotřebují.
  when(() => m.loadLastSync()).thenAnswer((_) async {});
  when(() => m.sync(glucoseLookback: any(named: 'glucoseLookback')))
      .thenAnswer((_) async => const SyncResult());
}
