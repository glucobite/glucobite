// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'glucose_reading_dao.dart';

// ignore_for_file: type=lint
mixin _$GlucoseReadingDaoMixin on DatabaseAccessor<AppDatabase> {
  $GlucoseReadingsTableTable get glucoseReadingsTable =>
      attachedDatabase.glucoseReadingsTable;
  GlucoseReadingDaoManager get managers => GlucoseReadingDaoManager(this);
}

class GlucoseReadingDaoManager {
  final _$GlucoseReadingDaoMixin _db;
  GlucoseReadingDaoManager(this._db);
  $$GlucoseReadingsTableTableTableManager get glucoseReadingsTable =>
      $$GlucoseReadingsTableTableTableManager(
          _db.attachedDatabase, _db.glucoseReadingsTable);
}
