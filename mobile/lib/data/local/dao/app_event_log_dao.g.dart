// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'app_event_log_dao.dart';

// ignore_for_file: type=lint
mixin _$AppEventLogDaoMixin on DatabaseAccessor<AppDatabase> {
  $AppEventLogsTableTable get appEventLogsTable =>
      attachedDatabase.appEventLogsTable;
  AppEventLogDaoManager get managers => AppEventLogDaoManager(this);
}

class AppEventLogDaoManager {
  final _$AppEventLogDaoMixin _db;
  AppEventLogDaoManager(this._db);
  $$AppEventLogsTableTableTableManager get appEventLogsTable =>
      $$AppEventLogsTableTableTableManager(
          _db.attachedDatabase, _db.appEventLogsTable);
}
