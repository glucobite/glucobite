import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

void main() {
  test('accepts only a strictly newer non-future reading timestamp', () {
    final now = DateTime.utc(2026, 7, 11, 12);
    final last = now.subtract(const Duration(minutes: 5));
    final lastMs = last.millisecondsSinceEpoch;

    expect(
      BackgroundCgmService.isNewReadingTimestamp(
        now.subtract(const Duration(minutes: 1)),
        lastAcceptedMs: lastMs,
        now: now,
      ),
      isTrue,
    );
    expect(
      BackgroundCgmService.isNewReadingTimestamp(
        last,
        lastAcceptedMs: lastMs,
        now: now,
      ),
      isFalse,
    );
    expect(
      BackgroundCgmService.isNewReadingTimestamp(
        last.subtract(const Duration(seconds: 1)),
        lastAcceptedMs: lastMs,
        now: now,
      ),
      isFalse,
    );
    expect(
      BackgroundCgmService.isNewReadingTimestamp(
        now.add(const Duration(milliseconds: 1)),
        lastAcceptedMs: lastMs,
        now: now,
      ),
      isFalse,
    );
  });
}
