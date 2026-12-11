import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/presentation/pages/quick_add/carbs_scaler.dart';

void main() {
  test('scales a valid catalog portion', () {
    expect(scaleCarbsGramsForBolus(50, 100, 30), 15);
  });

  test('rejects values above 500g instead of clamping', () {
    expect(
      () => scaleCarbsGramsForBolus(600, 1, 1),
      throwsA(isA<CarbsValidationException>()),
    );
  });

  test('rejects NaN and infinities', () {
    for (final value in [double.nan, double.infinity, double.negativeInfinity]) {
      expect(
        () => scaleCarbsGramsForBolus(value, 1, 1),
        throwsA(isA<CarbsValidationException>()),
      );
    }
  });
}
