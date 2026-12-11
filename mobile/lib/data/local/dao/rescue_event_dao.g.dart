// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'rescue_event_dao.dart';

// ignore_for_file: type=lint
mixin _$RescueEventDaoMixin on DatabaseAccessor<AppDatabase> {
  $RescueEventsTableTable get rescueEventsTable =>
      attachedDatabase.rescueEventsTable;
  RescueEventDaoManager get managers => RescueEventDaoManager(this);
}

class RescueEventDaoManager {
  final _$RescueEventDaoMixin _db;
  RescueEventDaoManager(this._db);
  $$RescueEventsTableTableTableManager get rescueEventsTable =>
      $$RescueEventsTableTableTableManager(
          _db.attachedDatabase, _db.rescueEventsTable);
}
