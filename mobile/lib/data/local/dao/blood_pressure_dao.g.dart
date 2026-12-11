// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'blood_pressure_dao.dart';

// ignore_for_file: type=lint
mixin _$BloodPressureDaoMixin on DatabaseAccessor<AppDatabase> {
  $BloodPressureTableTable get bloodPressureTable =>
      attachedDatabase.bloodPressureTable;
  BloodPressureDaoManager get managers => BloodPressureDaoManager(this);
}

class BloodPressureDaoManager {
  final _$BloodPressureDaoMixin _db;
  BloodPressureDaoManager(this._db);
  $$BloodPressureTableTableTableManager get bloodPressureTable =>
      $$BloodPressureTableTableTableManager(
          _db.attachedDatabase, _db.bloodPressureTable);
}
