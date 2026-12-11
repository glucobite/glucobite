/// M149: IOB timeline point from GET /api/v1/iob/timeline.
/// Paired with CGM value for correlation analysis.
class IOBPoint {
  final DateTime timestamp;
  final double iobValue;
  final double? cgmValue;
  final int? activeDoses;

  const IOBPoint({
    required this.timestamp,
    required this.iobValue,
    this.cgmValue,
    this.activeDoses,
  });

  factory IOBPoint.fromJson(Map<String, dynamic> j) => IOBPoint(
        timestamp: DateTime.parse(j['timestamp'] as String).toLocal(),
        iobValue: (j['iob_value'] as num).toDouble(),
        cgmValue:
            j['cgm_value'] != null ? (j['cgm_value'] as num).toDouble() : null,
        activeDoses: j['active_doses'] as int?,
      );
}
