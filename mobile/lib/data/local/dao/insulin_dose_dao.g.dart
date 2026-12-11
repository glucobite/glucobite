// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'insulin_dose_dao.dart';

// ignore_for_file: type=lint
mixin _$InsulinDoseDaoMixin on DatabaseAccessor<AppDatabase> {
  $InsulinDosesTableTable get insulinDosesTable =>
      attachedDatabase.insulinDosesTable;
  InsulinDoseDaoManager get managers => InsulinDoseDaoManager(this);
}

class InsulinDoseDaoManager {
  final _$InsulinDoseDaoMixin _db;
  InsulinDoseDaoManager(this._db);
  $$InsulinDosesTableTableTableManager get insulinDosesTable =>
      $$InsulinDosesTableTableTableManager(
          _db.attachedDatabase, _db.insulinDosesTable);
}
