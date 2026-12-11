class CarbsValidationException implements Exception {
  const CarbsValidationException(this.message);

  final String message;

  @override
  String toString() => message;
}

/// Scale catalog carbs to the selected portion without ever clamping a
/// clinically meaningful input (GB-008).
double? scaleCarbsGramsForBolus(
  double? catalogCarbs,
  double defaultPortion,
  double portions,
) {
  if (catalogCarbs == null) return null;
  if (!catalogCarbs.isFinite ||
      !defaultPortion.isFinite ||
      !portions.isFinite) {
    throw const CarbsValidationException(
      'Sacharidy musí být konečné číslo.',
    );
  }

  final basis = defaultPortion > 0.01 ? defaultPortion : 1.0;
  final scaled = catalogCarbs * (portions / basis);
  if (!scaled.isFinite || scaled <= 0 || scaled > 500) {
    throw const CarbsValidationException(
      'Sacharidy musí být větší než 0 a nejvýše 500 g.',
    );
  }
  return scaled;
}
