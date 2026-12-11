// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'app_database.dart';

// ignore_for_file: type=lint
class $MealCategoriesTableTable extends MealCategoriesTable
    with TableInfo<$MealCategoriesTableTable, MealCategoriesTableData> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $MealCategoriesTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _idMeta = const VerificationMeta('id');
  @override
  late final GeneratedColumn<int> id = GeneratedColumn<int>(
      'id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _nameMeta = const VerificationMeta('name');
  @override
  late final GeneratedColumn<String> name = GeneratedColumn<String>(
      'name', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _nameNormalizedMeta =
      const VerificationMeta('nameNormalized');
  @override
  late final GeneratedColumn<String> nameNormalized = GeneratedColumn<String>(
      'name_normalized', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _colorMeta = const VerificationMeta('color');
  @override
  late final GeneratedColumn<String> color = GeneratedColumn<String>(
      'color', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('#888888'));
  static const VerificationMeta _iconMeta = const VerificationMeta('icon');
  @override
  late final GeneratedColumn<String> icon = GeneratedColumn<String>(
      'icon', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('🍽️'));
  static const VerificationMeta _sortOrderMeta =
      const VerificationMeta('sortOrder');
  @override
  late final GeneratedColumn<int> sortOrder = GeneratedColumn<int>(
      'sort_order', aliasedName, false,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultValue: const Constant(0));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        id,
        serverId,
        name,
        nameNormalized,
        color,
        icon,
        sortOrder,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'meal_categories';
  @override
  VerificationContext validateIntegrity(
      Insertable<MealCategoriesTableData> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('id')) {
      context.handle(_idMeta, id.isAcceptableOrUnknown(data['id']!, _idMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('name')) {
      context.handle(
          _nameMeta, name.isAcceptableOrUnknown(data['name']!, _nameMeta));
    } else if (isInserting) {
      context.missing(_nameMeta);
    }
    if (data.containsKey('name_normalized')) {
      context.handle(
          _nameNormalizedMeta,
          nameNormalized.isAcceptableOrUnknown(
              data['name_normalized']!, _nameNormalizedMeta));
    } else if (isInserting) {
      context.missing(_nameNormalizedMeta);
    }
    if (data.containsKey('color')) {
      context.handle(
          _colorMeta, color.isAcceptableOrUnknown(data['color']!, _colorMeta));
    }
    if (data.containsKey('icon')) {
      context.handle(
          _iconMeta, icon.isAcceptableOrUnknown(data['icon']!, _iconMeta));
    }
    if (data.containsKey('sort_order')) {
      context.handle(_sortOrderMeta,
          sortOrder.isAcceptableOrUnknown(data['sort_order']!, _sortOrderMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {id};
  @override
  MealCategoriesTableData map(Map<String, dynamic> data,
      {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return MealCategoriesTableData(
      id: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      name: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}name'])!,
      nameNormalized: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}name_normalized'])!,
      color: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}color'])!,
      icon: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}icon'])!,
      sortOrder: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}sort_order'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $MealCategoriesTableTable createAlias(String alias) {
    return $MealCategoriesTableTable(attachedDatabase, alias);
  }
}

class MealCategoriesTableData extends DataClass
    implements Insertable<MealCategoriesTableData> {
  final int id;
  final int? serverId;
  final String name;
  final String nameNormalized;
  final String color;
  final String icon;
  final int sortOrder;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const MealCategoriesTableData(
      {required this.id,
      this.serverId,
      required this.name,
      required this.nameNormalized,
      required this.color,
      required this.icon,
      required this.sortOrder,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['id'] = Variable<int>(id);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['name'] = Variable<String>(name);
    map['name_normalized'] = Variable<String>(nameNormalized);
    map['color'] = Variable<String>(color);
    map['icon'] = Variable<String>(icon);
    map['sort_order'] = Variable<int>(sortOrder);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  MealCategoriesTableCompanion toCompanion(bool nullToAbsent) {
    return MealCategoriesTableCompanion(
      id: Value(id),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      name: Value(name),
      nameNormalized: Value(nameNormalized),
      color: Value(color),
      icon: Value(icon),
      sortOrder: Value(sortOrder),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory MealCategoriesTableData.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return MealCategoriesTableData(
      id: serializer.fromJson<int>(json['id']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      name: serializer.fromJson<String>(json['name']),
      nameNormalized: serializer.fromJson<String>(json['nameNormalized']),
      color: serializer.fromJson<String>(json['color']),
      icon: serializer.fromJson<String>(json['icon']),
      sortOrder: serializer.fromJson<int>(json['sortOrder']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'id': serializer.toJson<int>(id),
      'serverId': serializer.toJson<int?>(serverId),
      'name': serializer.toJson<String>(name),
      'nameNormalized': serializer.toJson<String>(nameNormalized),
      'color': serializer.toJson<String>(color),
      'icon': serializer.toJson<String>(icon),
      'sortOrder': serializer.toJson<int>(sortOrder),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  MealCategoriesTableData copyWith(
          {int? id,
          Value<int?> serverId = const Value.absent(),
          String? name,
          String? nameNormalized,
          String? color,
          String? icon,
          int? sortOrder,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      MealCategoriesTableData(
        id: id ?? this.id,
        serverId: serverId.present ? serverId.value : this.serverId,
        name: name ?? this.name,
        nameNormalized: nameNormalized ?? this.nameNormalized,
        color: color ?? this.color,
        icon: icon ?? this.icon,
        sortOrder: sortOrder ?? this.sortOrder,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  MealCategoriesTableData copyWithCompanion(MealCategoriesTableCompanion data) {
    return MealCategoriesTableData(
      id: data.id.present ? data.id.value : this.id,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      name: data.name.present ? data.name.value : this.name,
      nameNormalized: data.nameNormalized.present
          ? data.nameNormalized.value
          : this.nameNormalized,
      color: data.color.present ? data.color.value : this.color,
      icon: data.icon.present ? data.icon.value : this.icon,
      sortOrder: data.sortOrder.present ? data.sortOrder.value : this.sortOrder,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('MealCategoriesTableData(')
          ..write('id: $id, ')
          ..write('serverId: $serverId, ')
          ..write('name: $name, ')
          ..write('nameNormalized: $nameNormalized, ')
          ..write('color: $color, ')
          ..write('icon: $icon, ')
          ..write('sortOrder: $sortOrder, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(id, serverId, name, nameNormalized, color,
      icon, sortOrder, createdAtLocal, updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is MealCategoriesTableData &&
          other.id == this.id &&
          other.serverId == this.serverId &&
          other.name == this.name &&
          other.nameNormalized == this.nameNormalized &&
          other.color == this.color &&
          other.icon == this.icon &&
          other.sortOrder == this.sortOrder &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class MealCategoriesTableCompanion
    extends UpdateCompanion<MealCategoriesTableData> {
  final Value<int> id;
  final Value<int?> serverId;
  final Value<String> name;
  final Value<String> nameNormalized;
  final Value<String> color;
  final Value<String> icon;
  final Value<int> sortOrder;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const MealCategoriesTableCompanion({
    this.id = const Value.absent(),
    this.serverId = const Value.absent(),
    this.name = const Value.absent(),
    this.nameNormalized = const Value.absent(),
    this.color = const Value.absent(),
    this.icon = const Value.absent(),
    this.sortOrder = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  MealCategoriesTableCompanion.insert({
    this.id = const Value.absent(),
    this.serverId = const Value.absent(),
    required String name,
    required String nameNormalized,
    this.color = const Value.absent(),
    this.icon = const Value.absent(),
    this.sortOrder = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : name = Value(name),
        nameNormalized = Value(nameNormalized),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<MealCategoriesTableData> custom({
    Expression<int>? id,
    Expression<int>? serverId,
    Expression<String>? name,
    Expression<String>? nameNormalized,
    Expression<String>? color,
    Expression<String>? icon,
    Expression<int>? sortOrder,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (id != null) 'id': id,
      if (serverId != null) 'server_id': serverId,
      if (name != null) 'name': name,
      if (nameNormalized != null) 'name_normalized': nameNormalized,
      if (color != null) 'color': color,
      if (icon != null) 'icon': icon,
      if (sortOrder != null) 'sort_order': sortOrder,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  MealCategoriesTableCompanion copyWith(
      {Value<int>? id,
      Value<int?>? serverId,
      Value<String>? name,
      Value<String>? nameNormalized,
      Value<String>? color,
      Value<String>? icon,
      Value<int>? sortOrder,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return MealCategoriesTableCompanion(
      id: id ?? this.id,
      serverId: serverId ?? this.serverId,
      name: name ?? this.name,
      nameNormalized: nameNormalized ?? this.nameNormalized,
      color: color ?? this.color,
      icon: icon ?? this.icon,
      sortOrder: sortOrder ?? this.sortOrder,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (id.present) {
      map['id'] = Variable<int>(id.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (name.present) {
      map['name'] = Variable<String>(name.value);
    }
    if (nameNormalized.present) {
      map['name_normalized'] = Variable<String>(nameNormalized.value);
    }
    if (color.present) {
      map['color'] = Variable<String>(color.value);
    }
    if (icon.present) {
      map['icon'] = Variable<String>(icon.value);
    }
    if (sortOrder.present) {
      map['sort_order'] = Variable<int>(sortOrder.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('MealCategoriesTableCompanion(')
          ..write('id: $id, ')
          ..write('serverId: $serverId, ')
          ..write('name: $name, ')
          ..write('nameNormalized: $nameNormalized, ')
          ..write('color: $color, ')
          ..write('icon: $icon, ')
          ..write('sortOrder: $sortOrder, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $MealsTableTable extends MealsTable
    with TableInfo<$MealsTableTable, MealsTableData> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $MealsTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _idMeta = const VerificationMeta('id');
  @override
  late final GeneratedColumn<int> id = GeneratedColumn<int>(
      'id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _nameMeta = const VerificationMeta('name');
  @override
  late final GeneratedColumn<String> name = GeneratedColumn<String>(
      'name', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _categoryIdMeta =
      const VerificationMeta('categoryId');
  @override
  late final GeneratedColumn<int> categoryId = GeneratedColumn<int>(
      'category_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _defaultPortionUnitMeta =
      const VerificationMeta('defaultPortionUnit');
  @override
  late final GeneratedColumn<String> defaultPortionUnit =
      GeneratedColumn<String>('default_portion_unit', aliasedName, false,
          type: DriftSqlType.string,
          requiredDuringInsert: false,
          defaultValue: const Constant('porce'));
  static const VerificationMeta _defaultPortionValueMeta =
      const VerificationMeta('defaultPortionValue');
  @override
  late final GeneratedColumn<double> defaultPortionValue =
      GeneratedColumn<double>('default_portion_value', aliasedName, false,
          type: DriftSqlType.double,
          requiredDuringInsert: false,
          defaultValue: const Constant(1.0));
  static const VerificationMeta _carbsGramsMeta =
      const VerificationMeta('carbsGrams');
  @override
  late final GeneratedColumn<double> carbsGrams = GeneratedColumn<double>(
      'carbs_grams', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _isFavoriteMeta =
      const VerificationMeta('isFavorite');
  @override
  late final GeneratedColumn<bool> isFavorite = GeneratedColumn<bool>(
      'is_favorite', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("is_favorite" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _isActiveMeta =
      const VerificationMeta('isActive');
  @override
  late final GeneratedColumn<bool> isActive = GeneratedColumn<bool>(
      'is_active', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("is_active" IN (0, 1))'),
      defaultValue: const Constant(true));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _kcalMeta =
      const VerificationMeta('kcal');
  @override
  late final GeneratedColumn<double> kcal = GeneratedColumn<double>(
      'kcal', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _proteinGMeta =
      const VerificationMeta('proteinG');
  @override
  late final GeneratedColumn<double> proteinG = GeneratedColumn<double>(
      'protein_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _fatGMeta =
      const VerificationMeta('fatG');
  @override
  late final GeneratedColumn<double> fatG = GeneratedColumn<double>(
      'fat_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _fiberGMeta =
      const VerificationMeta('fiberG');
  @override
  late final GeneratedColumn<double> fiberG = GeneratedColumn<double>(
      'fiber_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _portionGramsMeta =
      const VerificationMeta('portionGrams');
  @override
  late final GeneratedColumn<double> portionGrams = GeneratedColumn<double>(
      'portion_grams', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _sourceMeta =
      const VerificationMeta('source');
  @override
  late final GeneratedColumn<String> source = GeneratedColumn<String>(
      'source', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  @override
  List<GeneratedColumn> get $columns => [
        id,
        serverId,
        name,
        categoryId,
        defaultPortionUnit,
        defaultPortionValue,
        carbsGrams,
        isFavorite,
        isActive,
        createdAtLocal,
        updatedAtLocal,
        kcal,
        proteinG,
        fatG,
        fiberG,
        portionGrams,
        source
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'meals';
  @override
  VerificationContext validateIntegrity(Insertable<MealsTableData> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('id')) {
      context.handle(_idMeta, id.isAcceptableOrUnknown(data['id']!, _idMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('name')) {
      context.handle(
          _nameMeta, name.isAcceptableOrUnknown(data['name']!, _nameMeta));
    } else if (isInserting) {
      context.missing(_nameMeta);
    }
    if (data.containsKey('category_id')) {
      context.handle(
          _categoryIdMeta,
          categoryId.isAcceptableOrUnknown(
              data['category_id']!, _categoryIdMeta));
    }
    if (data.containsKey('default_portion_unit')) {
      context.handle(
          _defaultPortionUnitMeta,
          defaultPortionUnit.isAcceptableOrUnknown(
              data['default_portion_unit']!, _defaultPortionUnitMeta));
    }
    if (data.containsKey('default_portion_value')) {
      context.handle(
          _defaultPortionValueMeta,
          defaultPortionValue.isAcceptableOrUnknown(
              data['default_portion_value']!, _defaultPortionValueMeta));
    }
    if (data.containsKey('carbs_grams')) {
      context.handle(
          _carbsGramsMeta,
          carbsGrams.isAcceptableOrUnknown(
              data['carbs_grams']!, _carbsGramsMeta));
    }
    if (data.containsKey('is_favorite')) {
      context.handle(
          _isFavoriteMeta,
          isFavorite.isAcceptableOrUnknown(
              data['is_favorite']!, _isFavoriteMeta));
    }
    if (data.containsKey('is_active')) {
      context.handle(_isActiveMeta,
          isActive.isAcceptableOrUnknown(data['is_active']!, _isActiveMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    if (data.containsKey('kcal')) {
      context.handle(
          _kcalMeta, kcal.isAcceptableOrUnknown(data['kcal']!, _kcalMeta));
    }
    if (data.containsKey('protein_g')) {
      context.handle(
          _proteinGMeta, proteinG.isAcceptableOrUnknown(data['protein_g']!, _proteinGMeta));
    }
    if (data.containsKey('fat_g')) {
      context.handle(
          _fatGMeta, fatG.isAcceptableOrUnknown(data['fat_g']!, _fatGMeta));
    }
    if (data.containsKey('fiber_g')) {
      context.handle(
          _fiberGMeta, fiberG.isAcceptableOrUnknown(data['fiber_g']!, _fiberGMeta));
    }
    if (data.containsKey('portion_grams')) {
      context.handle(
          _portionGramsMeta, portionGrams.isAcceptableOrUnknown(data['portion_grams']!, _portionGramsMeta));
    }
    if (data.containsKey('source')) {
      context.handle(
          _sourceMeta, source.isAcceptableOrUnknown(data['source']!, _sourceMeta));
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {id};
  @override
  MealsTableData map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return MealsTableData(
      id: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      name: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}name'])!,
      categoryId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}category_id']),
      defaultPortionUnit: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}default_portion_unit'])!,
      defaultPortionValue: attachedDatabase.typeMapping.read(
          DriftSqlType.double,
          data['${effectivePrefix}default_portion_value'])!,
      carbsGrams: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}carbs_grams']),
      isFavorite: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_favorite'])!,
      isActive: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_active'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
      kcal: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}kcal']),
      proteinG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}protein_g']),
      fatG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}fat_g']),
      fiberG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}fiber_g']),
      portionGrams: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}portion_grams']),
      source: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}source']),
    );
  }

  @override
  $MealsTableTable createAlias(String alias) {
    return $MealsTableTable(attachedDatabase, alias);
  }
}

class MealsTableData extends DataClass implements Insertable<MealsTableData> {
  final int id;
  final int? serverId;
  final String name;
  final int? categoryId;
  final String defaultPortionUnit;
  final double defaultPortionValue;
  final double? carbsGrams;
  final bool isFavorite;
  final bool isActive;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  final double? kcal;
  final double? proteinG;
  final double? fatG;
  final double? fiberG;
  final double? portionGrams;
  final String? source;
  const MealsTableData(
      {required this.id,
      this.serverId,
      required this.name,
      this.categoryId,
      required this.defaultPortionUnit,
      required this.defaultPortionValue,
      this.carbsGrams,
      required this.isFavorite,
      required this.isActive,
      required this.createdAtLocal,
      required this.updatedAtLocal,
      this.kcal,
      this.proteinG,
      this.fatG,
      this.fiberG,
      this.portionGrams,
      this.source});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['id'] = Variable<int>(id);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['name'] = Variable<String>(name);
    if (!nullToAbsent || categoryId != null) {
      map['category_id'] = Variable<int>(categoryId);
    }
    map['default_portion_unit'] = Variable<String>(defaultPortionUnit);
    map['default_portion_value'] = Variable<double>(defaultPortionValue);
    if (!nullToAbsent || carbsGrams != null) {
      map['carbs_grams'] = Variable<double>(carbsGrams);
    }
    map['is_favorite'] = Variable<bool>(isFavorite);
    map['is_active'] = Variable<bool>(isActive);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    if (!nullToAbsent || kcal != null) {
      map['kcal'] = Variable<double>(kcal);
    }
    if (!nullToAbsent || proteinG != null) {
      map['protein_g'] = Variable<double>(proteinG);
    }
    if (!nullToAbsent || fatG != null) {
      map['fat_g'] = Variable<double>(fatG);
    }
    if (!nullToAbsent || fiberG != null) {
      map['fiber_g'] = Variable<double>(fiberG);
    }
    if (!nullToAbsent || portionGrams != null) {
      map['portion_grams'] = Variable<double>(portionGrams);
    }
    if (!nullToAbsent || source != null) {
      map['source'] = Variable<String>(source);
    }
    return map;
  }

  MealsTableCompanion toCompanion(bool nullToAbsent) {
    return MealsTableCompanion(
      id: Value(id),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      name: Value(name),
      categoryId: categoryId == null && nullToAbsent
          ? const Value.absent()
          : Value(categoryId),
      defaultPortionUnit: Value(defaultPortionUnit),
      defaultPortionValue: Value(defaultPortionValue),
      carbsGrams: carbsGrams == null && nullToAbsent
          ? const Value.absent()
          : Value(carbsGrams),
      isFavorite: Value(isFavorite),
      isActive: Value(isActive),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
      kcal: kcal == null && nullToAbsent
          ? const Value.absent()
          : Value(kcal),
      proteinG: proteinG == null && nullToAbsent
          ? const Value.absent()
          : Value(proteinG),
      fatG: fatG == null && nullToAbsent
          ? const Value.absent()
          : Value(fatG),
      fiberG: fiberG == null && nullToAbsent
          ? const Value.absent()
          : Value(fiberG),
      portionGrams: portionGrams == null && nullToAbsent
          ? const Value.absent()
          : Value(portionGrams),
      source: source == null && nullToAbsent
          ? const Value.absent()
          : Value(source),
    );
  }

  factory MealsTableData.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return MealsTableData(
      id: serializer.fromJson<int>(json['id']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      name: serializer.fromJson<String>(json['name']),
      categoryId: serializer.fromJson<int?>(json['categoryId']),
      defaultPortionUnit:
          serializer.fromJson<String>(json['defaultPortionUnit']),
      defaultPortionValue:
          serializer.fromJson<double>(json['defaultPortionValue']),
      carbsGrams: serializer.fromJson<double?>(json['carbsGrams']),
      isFavorite: serializer.fromJson<bool>(json['isFavorite']),
      isActive: serializer.fromJson<bool>(json['isActive']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
      kcal: serializer.fromJson<double?>(json['kcal']),
      proteinG: serializer.fromJson<double?>(json['proteinG']),
      fatG: serializer.fromJson<double?>(json['fatG']),
      fiberG: serializer.fromJson<double?>(json['fiberG']),
      portionGrams: serializer.fromJson<double?>(json['portionGrams']),
      source: serializer.fromJson<String?>(json['source']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'id': serializer.toJson<int>(id),
      'serverId': serializer.toJson<int?>(serverId),
      'name': serializer.toJson<String>(name),
      'categoryId': serializer.toJson<int?>(categoryId),
      'defaultPortionUnit': serializer.toJson<String>(defaultPortionUnit),
      'defaultPortionValue': serializer.toJson<double>(defaultPortionValue),
      'carbsGrams': serializer.toJson<double?>(carbsGrams),
      'isFavorite': serializer.toJson<bool>(isFavorite),
      'isActive': serializer.toJson<bool>(isActive),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
      'kcal': serializer.toJson<double?>(kcal),
      'proteinG': serializer.toJson<double?>(proteinG),
      'fatG': serializer.toJson<double?>(fatG),
      'fiberG': serializer.toJson<double?>(fiberG),
      'portionGrams': serializer.toJson<double?>(portionGrams),
      'source': serializer.toJson<String?>(source),
    };
  }

  MealsTableData copyWith(
          {int? id,
          Value<int?> serverId = const Value.absent(),
          String? name,
          Value<int?> categoryId = const Value.absent(),
          String? defaultPortionUnit,
          double? defaultPortionValue,
          Value<double?> carbsGrams = const Value.absent(),
          bool? isFavorite,
          bool? isActive,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal,
          Value<double?> kcal = const Value.absent(),
          Value<double?> proteinG = const Value.absent(),
          Value<double?> fatG = const Value.absent(),
          Value<double?> fiberG = const Value.absent(),
          Value<double?> portionGrams = const Value.absent(),
          Value<String?> source = const Value.absent()}) =>
      MealsTableData(
        id: id ?? this.id,
        serverId: serverId.present ? serverId.value : this.serverId,
        name: name ?? this.name,
        categoryId: categoryId.present ? categoryId.value : this.categoryId,
        defaultPortionUnit: defaultPortionUnit ?? this.defaultPortionUnit,
        defaultPortionValue: defaultPortionValue ?? this.defaultPortionValue,
        carbsGrams: carbsGrams.present ? carbsGrams.value : this.carbsGrams,
        isFavorite: isFavorite ?? this.isFavorite,
        isActive: isActive ?? this.isActive,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
        kcal: kcal.present ? kcal.value : this.kcal,
        proteinG: proteinG.present ? proteinG.value : this.proteinG,
        fatG: fatG.present ? fatG.value : this.fatG,
        fiberG: fiberG.present ? fiberG.value : this.fiberG,
        portionGrams: portionGrams.present ? portionGrams.value : this.portionGrams,
        source: source.present ? source.value : this.source,
      );
  MealsTableData copyWithCompanion(MealsTableCompanion data) {
    return MealsTableData(
      id: data.id.present ? data.id.value : this.id,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      name: data.name.present ? data.name.value : this.name,
      categoryId:
          data.categoryId.present ? data.categoryId.value : this.categoryId,
      defaultPortionUnit: data.defaultPortionUnit.present
          ? data.defaultPortionUnit.value
          : this.defaultPortionUnit,
      defaultPortionValue: data.defaultPortionValue.present
          ? data.defaultPortionValue.value
          : this.defaultPortionValue,
      carbsGrams:
          data.carbsGrams.present ? data.carbsGrams.value : this.carbsGrams,
      isFavorite:
          data.isFavorite.present ? data.isFavorite.value : this.isFavorite,
      isActive: data.isActive.present ? data.isActive.value : this.isActive,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
      kcal: data.kcal.present ? data.kcal.value : this.kcal,
      proteinG: data.proteinG.present ? data.proteinG.value : this.proteinG,
      fatG: data.fatG.present ? data.fatG.value : this.fatG,
      fiberG: data.fiberG.present ? data.fiberG.value : this.fiberG,
      portionGrams: data.portionGrams.present ? data.portionGrams.value : this.portionGrams,
      source: data.source.present ? data.source.value : this.source,
    );
  }

  @override
  String toString() {
    return (StringBuffer('MealsTableData(')
          ..write('id: $id, ')
          ..write('serverId: $serverId, ')
          ..write('name: $name, ')
          ..write('categoryId: $categoryId, ')
          ..write('defaultPortionUnit: $defaultPortionUnit, ')
          ..write('defaultPortionValue: $defaultPortionValue, ')
          ..write('carbsGrams: $carbsGrams, ')
          ..write('isFavorite: $isFavorite, ')
          ..write('isActive: $isActive, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal, ')
          ..write('kcal: $kcal, ')
          ..write('proteinG: $proteinG, ')
          ..write('fatG: $fatG, ')
          ..write('fiberG: $fiberG, ')
          ..write('portionGrams: $portionGrams, ')
          ..write('source: $source')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      id,
      serverId,
      name,
      categoryId,
      defaultPortionUnit,
      defaultPortionValue,
      carbsGrams,
      isFavorite,
      isActive,
      createdAtLocal,
      updatedAtLocal,
      kcal,
      proteinG,
      fatG,
      fiberG,
      portionGrams,
      source);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is MealsTableData &&
          other.id == this.id &&
          other.serverId == this.serverId &&
          other.name == this.name &&
          other.categoryId == this.categoryId &&
          other.defaultPortionUnit == this.defaultPortionUnit &&
          other.defaultPortionValue == this.defaultPortionValue &&
          other.carbsGrams == this.carbsGrams &&
          other.isFavorite == this.isFavorite &&
          other.isActive == this.isActive &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal &&
          other.kcal == this.kcal &&
          other.proteinG == this.proteinG &&
          other.fatG == this.fatG &&
          other.fiberG == this.fiberG &&
          other.portionGrams == this.portionGrams &&
          other.source == this.source);
}

class MealsTableCompanion extends UpdateCompanion<MealsTableData> {
  final Value<int> id;
  final Value<int?> serverId;
  final Value<String> name;
  final Value<int?> categoryId;
  final Value<String> defaultPortionUnit;
  final Value<double> defaultPortionValue;
  final Value<double?> carbsGrams;
  final Value<bool> isFavorite;
  final Value<bool> isActive;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  final Value<double?> kcal;
  final Value<double?> proteinG;
  final Value<double?> fatG;
  final Value<double?> fiberG;
  final Value<double?> portionGrams;
  final Value<String?> source;
  const MealsTableCompanion({
    this.id = const Value.absent(),
    this.serverId = const Value.absent(),
    this.name = const Value.absent(),
    this.categoryId = const Value.absent(),
    this.defaultPortionUnit = const Value.absent(),
    this.defaultPortionValue = const Value.absent(),
    this.carbsGrams = const Value.absent(),
    this.isFavorite = const Value.absent(),
    this.isActive = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
    this.kcal = const Value.absent(),
    this.proteinG = const Value.absent(),
    this.fatG = const Value.absent(),
    this.fiberG = const Value.absent(),
    this.portionGrams = const Value.absent(),
    this.source = const Value.absent(),
  });
  MealsTableCompanion.insert({
    this.id = const Value.absent(),
    this.serverId = const Value.absent(),
    required String name,
    this.categoryId = const Value.absent(),
    this.defaultPortionUnit = const Value.absent(),
    this.defaultPortionValue = const Value.absent(),
    this.carbsGrams = const Value.absent(),
    this.isFavorite = const Value.absent(),
    this.isActive = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
    this.kcal = const Value.absent(),
    this.proteinG = const Value.absent(),
    this.fatG = const Value.absent(),
    this.fiberG = const Value.absent(),
    this.portionGrams = const Value.absent(),
    this.source = const Value.absent(),
  })  : name = Value(name),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<MealsTableData> custom({
    Expression<int>? id,
    Expression<int>? serverId,
    Expression<String>? name,
    Expression<int>? categoryId,
    Expression<String>? defaultPortionUnit,
    Expression<double>? defaultPortionValue,
    Expression<double>? carbsGrams,
    Expression<bool>? isFavorite,
    Expression<bool>? isActive,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
    Expression<double>? kcal,
    Expression<double>? proteinG,
    Expression<double>? fatG,
    Expression<double>? fiberG,
    Expression<double>? portionGrams,
    Expression<String>? source,
  }) {
    return RawValuesInsertable({
      if (id != null) 'id': id,
      if (serverId != null) 'server_id': serverId,
      if (name != null) 'name': name,
      if (categoryId != null) 'category_id': categoryId,
      if (defaultPortionUnit != null)
        'default_portion_unit': defaultPortionUnit,
      if (defaultPortionValue != null)
        'default_portion_value': defaultPortionValue,
      if (carbsGrams != null) 'carbs_grams': carbsGrams,
      if (isFavorite != null) 'is_favorite': isFavorite,
      if (isActive != null) 'is_active': isActive,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
      if (kcal != null) 'kcal': kcal,
      if (proteinG != null) 'protein_g': proteinG,
      if (fatG != null) 'fat_g': fatG,
      if (fiberG != null) 'fiber_g': fiberG,
      if (portionGrams != null) 'portion_grams': portionGrams,
      if (source != null) 'source': source,
    });
  }

  MealsTableCompanion copyWith(
      {Value<int>? id,
      Value<int?>? serverId,
      Value<String>? name,
      Value<int?>? categoryId,
      Value<String>? defaultPortionUnit,
      Value<double>? defaultPortionValue,
      Value<double?>? carbsGrams,
      Value<bool>? isFavorite,
      Value<bool>? isActive,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal,
      Value<double?>? kcal,
      Value<double?>? proteinG,
      Value<double?>? fatG,
      Value<double?>? fiberG,
      Value<double?>? portionGrams,
      Value<String?>? source}) {
    return MealsTableCompanion(
      id: id ?? this.id,
      serverId: serverId ?? this.serverId,
      name: name ?? this.name,
      categoryId: categoryId ?? this.categoryId,
      defaultPortionUnit: defaultPortionUnit ?? this.defaultPortionUnit,
      defaultPortionValue: defaultPortionValue ?? this.defaultPortionValue,
      carbsGrams: carbsGrams ?? this.carbsGrams,
      isFavorite: isFavorite ?? this.isFavorite,
      isActive: isActive ?? this.isActive,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      kcal: kcal ?? this.kcal,
      proteinG: proteinG ?? this.proteinG,
      fatG: fatG ?? this.fatG,
      fiberG: fiberG ?? this.fiberG,
      portionGrams: portionGrams ?? this.portionGrams,
      source: source ?? this.source,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (id.present) {
      map['id'] = Variable<int>(id.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (name.present) {
      map['name'] = Variable<String>(name.value);
    }
    if (categoryId.present) {
      map['category_id'] = Variable<int>(categoryId.value);
    }
    if (defaultPortionUnit.present) {
      map['default_portion_unit'] = Variable<String>(defaultPortionUnit.value);
    }
    if (defaultPortionValue.present) {
      map['default_portion_value'] =
          Variable<double>(defaultPortionValue.value);
    }
    if (carbsGrams.present) {
      map['carbs_grams'] = Variable<double>(carbsGrams.value);
    }
    if (isFavorite.present) {
      map['is_favorite'] = Variable<bool>(isFavorite.value);
    }
    if (isActive.present) {
      map['is_active'] = Variable<bool>(isActive.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    if (kcal.present) {
      map['kcal'] = Variable<double>(kcal.value);
    }
    if (proteinG.present) {
      map['protein_g'] = Variable<double>(proteinG.value);
    }
    if (fatG.present) {
      map['fat_g'] = Variable<double>(fatG.value);
    }
    if (fiberG.present) {
      map['fiber_g'] = Variable<double>(fiberG.value);
    }
    if (portionGrams.present) {
      map['portion_grams'] = Variable<double>(portionGrams.value);
    }
    if (source.present) {
      map['source'] = Variable<String>(source.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('MealsTableCompanion(')
          ..write('id: $id, ')
          ..write('serverId: $serverId, ')
          ..write('name: $name, ')
          ..write('categoryId: $categoryId, ')
          ..write('defaultPortionUnit: $defaultPortionUnit, ')
          ..write('defaultPortionValue: $defaultPortionValue, ')
          ..write('carbsGrams: $carbsGrams, ')
          ..write('isFavorite: $isFavorite, ')
          ..write('isActive: $isActive, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal, ')
          ..write('kcal: $kcal, ')
          ..write('proteinG: $proteinG, ')
          ..write('fatG: $fatG, ')
          ..write('fiberG: $fiberG, ')
          ..write('portionGrams: $portionGrams, ')
          ..write('source: $source')
          ..write(')'))
        .toString();
  }
}

class $MealEventsTableTable extends MealEventsTable
    with TableInfo<$MealEventsTableTable, MealEventRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $MealEventsTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _localUuidMeta =
      const VerificationMeta('localUuid');
  @override
  late final GeneratedColumn<String> localUuid = GeneratedColumn<String>(
      'local_uuid', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: true,
      defaultConstraints: GeneratedColumn.constraintIsAlways('UNIQUE'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _mealIdMeta = const VerificationMeta('mealId');
  @override
  late final GeneratedColumn<int> mealId = GeneratedColumn<int>(
      'meal_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _mealNameSnapshotMeta =
      const VerificationMeta('mealNameSnapshot');
  @override
  late final GeneratedColumn<String> mealNameSnapshot = GeneratedColumn<String>(
      'meal_name_snapshot', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _categorySnapshotMeta =
      const VerificationMeta('categorySnapshot');
  @override
  late final GeneratedColumn<String> categorySnapshot = GeneratedColumn<String>(
      'category_snapshot', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _portionValueMeta =
      const VerificationMeta('portionValue');
  @override
  late final GeneratedColumn<double> portionValue = GeneratedColumn<double>(
      'portion_value', aliasedName, false,
      type: DriftSqlType.double, requiredDuringInsert: true);
  static const VerificationMeta _portionUnitMeta =
      const VerificationMeta('portionUnit');
  @override
  late final GeneratedColumn<String> portionUnit = GeneratedColumn<String>(
      'portion_unit', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _eventTimeMeta =
      const VerificationMeta('eventTime');
  @override
  late final GeneratedColumn<DateTime> eventTime = GeneratedColumn<DateTime>(
      'event_time', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _noteMeta = const VerificationMeta('note');
  @override
  late final GeneratedColumn<String> note = GeneratedColumn<String>(
      'note', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _isDeletedMeta =
      const VerificationMeta('isDeleted');
  @override
  late final GeneratedColumn<bool> isDeleted = GeneratedColumn<bool>(
      'is_deleted', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("is_deleted" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _nutritionCarbsGMeta =
      const VerificationMeta('nutritionCarbsG');
  @override
  late final GeneratedColumn<double> nutritionCarbsG = GeneratedColumn<double>(
      'nutrition_carbs_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _nutritionKcalMeta =
      const VerificationMeta('nutritionKcal');
  @override
  late final GeneratedColumn<double> nutritionKcal = GeneratedColumn<double>(
      'nutrition_kcal', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _nutritionProteinGMeta =
      const VerificationMeta('nutritionProteinG');
  @override
  late final GeneratedColumn<double> nutritionProteinG = GeneratedColumn<double>(
      'nutrition_protein_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _nutritionFatGMeta =
      const VerificationMeta('nutritionFatG');
  @override
  late final GeneratedColumn<double> nutritionFatG = GeneratedColumn<double>(
      'nutrition_fat_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _nutritionFiberGMeta =
      const VerificationMeta('nutritionFiberG');
  @override
  late final GeneratedColumn<double> nutritionFiberG = GeneratedColumn<double>(
      'nutrition_fiber_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        localUuid,
        serverId,
        userId,
        mealId,
        mealNameSnapshot,
        categorySnapshot,
        portionValue,
        portionUnit,
        eventTime,
        note,
        isDeleted,
        syncStatus,
        createdAtLocal,
        updatedAtLocal,
        nutritionCarbsG,
        nutritionKcal,
        nutritionProteinG,
        nutritionFatG,
        nutritionFiberG
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'meal_events';
  @override
  VerificationContext validateIntegrity(Insertable<MealEventRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('local_uuid')) {
      context.handle(_localUuidMeta,
          localUuid.isAcceptableOrUnknown(data['local_uuid']!, _localUuidMeta));
    } else if (isInserting) {
      context.missing(_localUuidMeta);
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('meal_id')) {
      context.handle(_mealIdMeta,
          mealId.isAcceptableOrUnknown(data['meal_id']!, _mealIdMeta));
    } else if (isInserting) {
      context.missing(_mealIdMeta);
    }
    if (data.containsKey('meal_name_snapshot')) {
      context.handle(
          _mealNameSnapshotMeta,
          mealNameSnapshot.isAcceptableOrUnknown(
              data['meal_name_snapshot']!, _mealNameSnapshotMeta));
    } else if (isInserting) {
      context.missing(_mealNameSnapshotMeta);
    }
    if (data.containsKey('category_snapshot')) {
      context.handle(
          _categorySnapshotMeta,
          categorySnapshot.isAcceptableOrUnknown(
              data['category_snapshot']!, _categorySnapshotMeta));
    }
    if (data.containsKey('portion_value')) {
      context.handle(
          _portionValueMeta,
          portionValue.isAcceptableOrUnknown(
              data['portion_value']!, _portionValueMeta));
    } else if (isInserting) {
      context.missing(_portionValueMeta);
    }
    if (data.containsKey('portion_unit')) {
      context.handle(
          _portionUnitMeta,
          portionUnit.isAcceptableOrUnknown(
              data['portion_unit']!, _portionUnitMeta));
    } else if (isInserting) {
      context.missing(_portionUnitMeta);
    }
    if (data.containsKey('event_time')) {
      context.handle(_eventTimeMeta,
          eventTime.isAcceptableOrUnknown(data['event_time']!, _eventTimeMeta));
    } else if (isInserting) {
      context.missing(_eventTimeMeta);
    }
    if (data.containsKey('note')) {
      context.handle(
          _noteMeta, note.isAcceptableOrUnknown(data['note']!, _noteMeta));
    }
    if (data.containsKey('is_deleted')) {
      context.handle(_isDeletedMeta,
          isDeleted.isAcceptableOrUnknown(data['is_deleted']!, _isDeletedMeta));
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    if (data.containsKey('nutrition_carbs_g')) {
      context.handle(
          _nutritionCarbsGMeta, nutritionCarbsG.isAcceptableOrUnknown(data['nutrition_carbs_g']!, _nutritionCarbsGMeta));
    }
    if (data.containsKey('nutrition_kcal')) {
      context.handle(
          _nutritionKcalMeta, nutritionKcal.isAcceptableOrUnknown(data['nutrition_kcal']!, _nutritionKcalMeta));
    }
    if (data.containsKey('nutrition_protein_g')) {
      context.handle(
          _nutritionProteinGMeta, nutritionProteinG.isAcceptableOrUnknown(data['nutrition_protein_g']!, _nutritionProteinGMeta));
    }
    if (data.containsKey('nutrition_fat_g')) {
      context.handle(
          _nutritionFatGMeta, nutritionFatG.isAcceptableOrUnknown(data['nutrition_fat_g']!, _nutritionFatGMeta));
    }
    if (data.containsKey('nutrition_fiber_g')) {
      context.handle(
          _nutritionFiberGMeta, nutritionFiberG.isAcceptableOrUnknown(data['nutrition_fiber_g']!, _nutritionFiberGMeta));
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  MealEventRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return MealEventRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      localUuid: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}local_uuid'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      mealId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}meal_id'])!,
      mealNameSnapshot: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}meal_name_snapshot'])!,
      categorySnapshot: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}category_snapshot']),
      portionValue: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}portion_value'])!,
      portionUnit: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}portion_unit'])!,
      eventTime: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}event_time'])!,
      note: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}note']),
      isDeleted: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_deleted'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
      nutritionCarbsG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}nutrition_carbs_g']),
      nutritionKcal: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}nutrition_kcal']),
      nutritionProteinG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}nutrition_protein_g']),
      nutritionFatG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}nutrition_fat_g']),
      nutritionFiberG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}nutrition_fiber_g']),
    );
  }

  @override
  $MealEventsTableTable createAlias(String alias) {
    return $MealEventsTableTable(attachedDatabase, alias);
  }
}

class MealEventRow extends DataClass implements Insertable<MealEventRow> {
  final int localId;
  final String localUuid;
  final int? serverId;
  final int userId;
  final int mealId;
  final String mealNameSnapshot;
  final String? categorySnapshot;
  final double portionValue;
  final String portionUnit;
  final DateTime eventTime;
  final String? note;
  final bool isDeleted;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  final double? nutritionCarbsG;
  final double? nutritionKcal;
  final double? nutritionProteinG;
  final double? nutritionFatG;
  final double? nutritionFiberG;
  const MealEventRow(
      {required this.localId,
      required this.localUuid,
      this.serverId,
      required this.userId,
      required this.mealId,
      required this.mealNameSnapshot,
      this.categorySnapshot,
      required this.portionValue,
      required this.portionUnit,
      required this.eventTime,
      this.note,
      required this.isDeleted,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal,
      this.nutritionCarbsG,
      this.nutritionKcal,
      this.nutritionProteinG,
      this.nutritionFatG,
      this.nutritionFiberG});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    map['local_uuid'] = Variable<String>(localUuid);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['meal_id'] = Variable<int>(mealId);
    map['meal_name_snapshot'] = Variable<String>(mealNameSnapshot);
    if (!nullToAbsent || categorySnapshot != null) {
      map['category_snapshot'] = Variable<String>(categorySnapshot);
    }
    map['portion_value'] = Variable<double>(portionValue);
    map['portion_unit'] = Variable<String>(portionUnit);
    map['event_time'] = Variable<DateTime>(eventTime);
    if (!nullToAbsent || note != null) {
      map['note'] = Variable<String>(note);
    }
    map['is_deleted'] = Variable<bool>(isDeleted);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    if (!nullToAbsent || nutritionCarbsG != null) {
      map['nutrition_carbs_g'] = Variable<double>(nutritionCarbsG);
    }
    if (!nullToAbsent || nutritionKcal != null) {
      map['nutrition_kcal'] = Variable<double>(nutritionKcal);
    }
    if (!nullToAbsent || nutritionProteinG != null) {
      map['nutrition_protein_g'] = Variable<double>(nutritionProteinG);
    }
    if (!nullToAbsent || nutritionFatG != null) {
      map['nutrition_fat_g'] = Variable<double>(nutritionFatG);
    }
    if (!nullToAbsent || nutritionFiberG != null) {
      map['nutrition_fiber_g'] = Variable<double>(nutritionFiberG);
    }
    return map;
  }

  MealEventsTableCompanion toCompanion(bool nullToAbsent) {
    return MealEventsTableCompanion(
      localId: Value(localId),
      localUuid: Value(localUuid),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      mealId: Value(mealId),
      mealNameSnapshot: Value(mealNameSnapshot),
      categorySnapshot: categorySnapshot == null && nullToAbsent
          ? const Value.absent()
          : Value(categorySnapshot),
      portionValue: Value(portionValue),
      portionUnit: Value(portionUnit),
      eventTime: Value(eventTime),
      note: note == null && nullToAbsent ? const Value.absent() : Value(note),
      isDeleted: Value(isDeleted),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
      nutritionCarbsG: nutritionCarbsG == null && nullToAbsent
          ? const Value.absent()
          : Value(nutritionCarbsG),
      nutritionKcal: nutritionKcal == null && nullToAbsent
          ? const Value.absent()
          : Value(nutritionKcal),
      nutritionProteinG: nutritionProteinG == null && nullToAbsent
          ? const Value.absent()
          : Value(nutritionProteinG),
      nutritionFatG: nutritionFatG == null && nullToAbsent
          ? const Value.absent()
          : Value(nutritionFatG),
      nutritionFiberG: nutritionFiberG == null && nullToAbsent
          ? const Value.absent()
          : Value(nutritionFiberG),
    );
  }

  factory MealEventRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return MealEventRow(
      localId: serializer.fromJson<int>(json['localId']),
      localUuid: serializer.fromJson<String>(json['localUuid']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      mealId: serializer.fromJson<int>(json['mealId']),
      mealNameSnapshot: serializer.fromJson<String>(json['mealNameSnapshot']),
      categorySnapshot: serializer.fromJson<String?>(json['categorySnapshot']),
      portionValue: serializer.fromJson<double>(json['portionValue']),
      portionUnit: serializer.fromJson<String>(json['portionUnit']),
      eventTime: serializer.fromJson<DateTime>(json['eventTime']),
      note: serializer.fromJson<String?>(json['note']),
      isDeleted: serializer.fromJson<bool>(json['isDeleted']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
      nutritionCarbsG: serializer.fromJson<double?>(json['nutritionCarbsG']),
      nutritionKcal: serializer.fromJson<double?>(json['nutritionKcal']),
      nutritionProteinG: serializer.fromJson<double?>(json['nutritionProteinG']),
      nutritionFatG: serializer.fromJson<double?>(json['nutritionFatG']),
      nutritionFiberG: serializer.fromJson<double?>(json['nutritionFiberG']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'localUuid': serializer.toJson<String>(localUuid),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'mealId': serializer.toJson<int>(mealId),
      'mealNameSnapshot': serializer.toJson<String>(mealNameSnapshot),
      'categorySnapshot': serializer.toJson<String?>(categorySnapshot),
      'portionValue': serializer.toJson<double>(portionValue),
      'portionUnit': serializer.toJson<String>(portionUnit),
      'eventTime': serializer.toJson<DateTime>(eventTime),
      'note': serializer.toJson<String?>(note),
      'isDeleted': serializer.toJson<bool>(isDeleted),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
      'nutritionCarbsG': serializer.toJson<double?>(nutritionCarbsG),
      'nutritionKcal': serializer.toJson<double?>(nutritionKcal),
      'nutritionProteinG': serializer.toJson<double?>(nutritionProteinG),
      'nutritionFatG': serializer.toJson<double?>(nutritionFatG),
      'nutritionFiberG': serializer.toJson<double?>(nutritionFiberG),
    };
  }

  MealEventRow copyWith(
          {int? localId,
          String? localUuid,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          int? mealId,
          String? mealNameSnapshot,
          Value<String?> categorySnapshot = const Value.absent(),
          double? portionValue,
          String? portionUnit,
          DateTime? eventTime,
          Value<String?> note = const Value.absent(),
          bool? isDeleted,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal,
          Value<double?> nutritionCarbsG = const Value.absent(),
          Value<double?> nutritionKcal = const Value.absent(),
          Value<double?> nutritionProteinG = const Value.absent(),
          Value<double?> nutritionFatG = const Value.absent(),
          Value<double?> nutritionFiberG = const Value.absent()}) =>
      MealEventRow(
        localId: localId ?? this.localId,
        localUuid: localUuid ?? this.localUuid,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        mealId: mealId ?? this.mealId,
        mealNameSnapshot: mealNameSnapshot ?? this.mealNameSnapshot,
        categorySnapshot: categorySnapshot.present
            ? categorySnapshot.value
            : this.categorySnapshot,
        portionValue: portionValue ?? this.portionValue,
        portionUnit: portionUnit ?? this.portionUnit,
        eventTime: eventTime ?? this.eventTime,
        note: note.present ? note.value : this.note,
        isDeleted: isDeleted ?? this.isDeleted,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
        nutritionCarbsG: nutritionCarbsG.present ? nutritionCarbsG.value : this.nutritionCarbsG,
        nutritionKcal: nutritionKcal.present ? nutritionKcal.value : this.nutritionKcal,
        nutritionProteinG: nutritionProteinG.present ? nutritionProteinG.value : this.nutritionProteinG,
        nutritionFatG: nutritionFatG.present ? nutritionFatG.value : this.nutritionFatG,
        nutritionFiberG: nutritionFiberG.present ? nutritionFiberG.value : this.nutritionFiberG,
      );
  MealEventRow copyWithCompanion(MealEventsTableCompanion data) {
    return MealEventRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      localUuid: data.localUuid.present ? data.localUuid.value : this.localUuid,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      mealId: data.mealId.present ? data.mealId.value : this.mealId,
      mealNameSnapshot: data.mealNameSnapshot.present
          ? data.mealNameSnapshot.value
          : this.mealNameSnapshot,
      categorySnapshot: data.categorySnapshot.present
          ? data.categorySnapshot.value
          : this.categorySnapshot,
      portionValue: data.portionValue.present
          ? data.portionValue.value
          : this.portionValue,
      portionUnit:
          data.portionUnit.present ? data.portionUnit.value : this.portionUnit,
      eventTime: data.eventTime.present ? data.eventTime.value : this.eventTime,
      note: data.note.present ? data.note.value : this.note,
      isDeleted: data.isDeleted.present ? data.isDeleted.value : this.isDeleted,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
      nutritionCarbsG: data.nutritionCarbsG.present ? data.nutritionCarbsG.value : this.nutritionCarbsG,
      nutritionKcal: data.nutritionKcal.present ? data.nutritionKcal.value : this.nutritionKcal,
      nutritionProteinG: data.nutritionProteinG.present ? data.nutritionProteinG.value : this.nutritionProteinG,
      nutritionFatG: data.nutritionFatG.present ? data.nutritionFatG.value : this.nutritionFatG,
      nutritionFiberG: data.nutritionFiberG.present ? data.nutritionFiberG.value : this.nutritionFiberG,
    );
  }

  @override
  String toString() {
    return (StringBuffer('MealEventRow(')
          ..write('localId: $localId, ')
          ..write('localUuid: $localUuid, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('mealId: $mealId, ')
          ..write('mealNameSnapshot: $mealNameSnapshot, ')
          ..write('categorySnapshot: $categorySnapshot, ')
          ..write('portionValue: $portionValue, ')
          ..write('portionUnit: $portionUnit, ')
          ..write('eventTime: $eventTime, ')
          ..write('note: $note, ')
          ..write('isDeleted: $isDeleted, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal, ')
          ..write('nutritionCarbsG: $nutritionCarbsG, ')
          ..write('nutritionKcal: $nutritionKcal, ')
          ..write('nutritionProteinG: $nutritionProteinG, ')
          ..write('nutritionFatG: $nutritionFatG, ')
          ..write('nutritionFiberG: $nutritionFiberG')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      localId,
      localUuid,
      serverId,
      userId,
      mealId,
      mealNameSnapshot,
      categorySnapshot,
      portionValue,
      portionUnit,
      eventTime,
      note,
      isDeleted,
      syncStatus,
      createdAtLocal,
      updatedAtLocal,
      nutritionCarbsG,
      nutritionKcal,
      nutritionProteinG,
      nutritionFatG,
      nutritionFiberG);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is MealEventRow &&
          other.localId == this.localId &&
          other.localUuid == this.localUuid &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.mealId == this.mealId &&
          other.mealNameSnapshot == this.mealNameSnapshot &&
          other.categorySnapshot == this.categorySnapshot &&
          other.portionValue == this.portionValue &&
          other.portionUnit == this.portionUnit &&
          other.eventTime == this.eventTime &&
          other.note == this.note &&
          other.isDeleted == this.isDeleted &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal &&
          other.nutritionCarbsG == this.nutritionCarbsG &&
          other.nutritionKcal == this.nutritionKcal &&
          other.nutritionProteinG == this.nutritionProteinG &&
          other.nutritionFatG == this.nutritionFatG &&
          other.nutritionFiberG == this.nutritionFiberG);
}

class MealEventsTableCompanion extends UpdateCompanion<MealEventRow> {
  final Value<int> localId;
  final Value<String> localUuid;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<int> mealId;
  final Value<String> mealNameSnapshot;
  final Value<String?> categorySnapshot;
  final Value<double> portionValue;
  final Value<String> portionUnit;
  final Value<DateTime> eventTime;
  final Value<String?> note;
  final Value<bool> isDeleted;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  final Value<double?> nutritionCarbsG;
  final Value<double?> nutritionKcal;
  final Value<double?> nutritionProteinG;
  final Value<double?> nutritionFatG;
  final Value<double?> nutritionFiberG;
  const MealEventsTableCompanion({
    this.localId = const Value.absent(),
    this.localUuid = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.mealId = const Value.absent(),
    this.mealNameSnapshot = const Value.absent(),
    this.categorySnapshot = const Value.absent(),
    this.portionValue = const Value.absent(),
    this.portionUnit = const Value.absent(),
    this.eventTime = const Value.absent(),
    this.note = const Value.absent(),
    this.isDeleted = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
    this.nutritionCarbsG = const Value.absent(),
    this.nutritionKcal = const Value.absent(),
    this.nutritionProteinG = const Value.absent(),
    this.nutritionFatG = const Value.absent(),
    this.nutritionFiberG = const Value.absent(),
  });
  MealEventsTableCompanion.insert({
    this.localId = const Value.absent(),
    required String localUuid,
    this.serverId = const Value.absent(),
    required int userId,
    required int mealId,
    required String mealNameSnapshot,
    this.categorySnapshot = const Value.absent(),
    required double portionValue,
    required String portionUnit,
    required DateTime eventTime,
    this.note = const Value.absent(),
    this.isDeleted = const Value.absent(),
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
    this.nutritionCarbsG = const Value.absent(),
    this.nutritionKcal = const Value.absent(),
    this.nutritionProteinG = const Value.absent(),
    this.nutritionFatG = const Value.absent(),
    this.nutritionFiberG = const Value.absent(),
  })  : localUuid = Value(localUuid),
        userId = Value(userId),
        mealId = Value(mealId),
        mealNameSnapshot = Value(mealNameSnapshot),
        portionValue = Value(portionValue),
        portionUnit = Value(portionUnit),
        eventTime = Value(eventTime),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<MealEventRow> custom({
    Expression<int>? localId,
    Expression<String>? localUuid,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<int>? mealId,
    Expression<String>? mealNameSnapshot,
    Expression<String>? categorySnapshot,
    Expression<double>? portionValue,
    Expression<String>? portionUnit,
    Expression<DateTime>? eventTime,
    Expression<String>? note,
    Expression<bool>? isDeleted,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
    Expression<double>? nutritionCarbsG,
    Expression<double>? nutritionKcal,
    Expression<double>? nutritionProteinG,
    Expression<double>? nutritionFatG,
    Expression<double>? nutritionFiberG,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (localUuid != null) 'local_uuid': localUuid,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (mealId != null) 'meal_id': mealId,
      if (mealNameSnapshot != null) 'meal_name_snapshot': mealNameSnapshot,
      if (categorySnapshot != null) 'category_snapshot': categorySnapshot,
      if (portionValue != null) 'portion_value': portionValue,
      if (portionUnit != null) 'portion_unit': portionUnit,
      if (eventTime != null) 'event_time': eventTime,
      if (note != null) 'note': note,
      if (isDeleted != null) 'is_deleted': isDeleted,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
      if (nutritionCarbsG != null) 'nutrition_carbs_g': nutritionCarbsG,
      if (nutritionKcal != null) 'nutrition_kcal': nutritionKcal,
      if (nutritionProteinG != null) 'nutrition_protein_g': nutritionProteinG,
      if (nutritionFatG != null) 'nutrition_fat_g': nutritionFatG,
      if (nutritionFiberG != null) 'nutrition_fiber_g': nutritionFiberG,
    });
  }

  MealEventsTableCompanion copyWith(
      {Value<int>? localId,
      Value<String>? localUuid,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<int>? mealId,
      Value<String>? mealNameSnapshot,
      Value<String?>? categorySnapshot,
      Value<double>? portionValue,
      Value<String>? portionUnit,
      Value<DateTime>? eventTime,
      Value<String?>? note,
      Value<bool>? isDeleted,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal,
      Value<double?>? nutritionCarbsG,
      Value<double?>? nutritionKcal,
      Value<double?>? nutritionProteinG,
      Value<double?>? nutritionFatG,
      Value<double?>? nutritionFiberG}) {
    return MealEventsTableCompanion(
      localId: localId ?? this.localId,
      localUuid: localUuid ?? this.localUuid,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      mealId: mealId ?? this.mealId,
      mealNameSnapshot: mealNameSnapshot ?? this.mealNameSnapshot,
      categorySnapshot: categorySnapshot ?? this.categorySnapshot,
      portionValue: portionValue ?? this.portionValue,
      portionUnit: portionUnit ?? this.portionUnit,
      eventTime: eventTime ?? this.eventTime,
      note: note ?? this.note,
      isDeleted: isDeleted ?? this.isDeleted,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      nutritionCarbsG: nutritionCarbsG ?? this.nutritionCarbsG,
      nutritionKcal: nutritionKcal ?? this.nutritionKcal,
      nutritionProteinG: nutritionProteinG ?? this.nutritionProteinG,
      nutritionFatG: nutritionFatG ?? this.nutritionFatG,
      nutritionFiberG: nutritionFiberG ?? this.nutritionFiberG,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (localUuid.present) {
      map['local_uuid'] = Variable<String>(localUuid.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (mealId.present) {
      map['meal_id'] = Variable<int>(mealId.value);
    }
    if (mealNameSnapshot.present) {
      map['meal_name_snapshot'] = Variable<String>(mealNameSnapshot.value);
    }
    if (categorySnapshot.present) {
      map['category_snapshot'] = Variable<String>(categorySnapshot.value);
    }
    if (portionValue.present) {
      map['portion_value'] = Variable<double>(portionValue.value);
    }
    if (portionUnit.present) {
      map['portion_unit'] = Variable<String>(portionUnit.value);
    }
    if (eventTime.present) {
      map['event_time'] = Variable<DateTime>(eventTime.value);
    }
    if (note.present) {
      map['note'] = Variable<String>(note.value);
    }
    if (isDeleted.present) {
      map['is_deleted'] = Variable<bool>(isDeleted.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    if (nutritionCarbsG.present) {
      map['nutrition_carbs_g'] = Variable<double>(nutritionCarbsG.value);
    }
    if (nutritionKcal.present) {
      map['nutrition_kcal'] = Variable<double>(nutritionKcal.value);
    }
    if (nutritionProteinG.present) {
      map['nutrition_protein_g'] = Variable<double>(nutritionProteinG.value);
    }
    if (nutritionFatG.present) {
      map['nutrition_fat_g'] = Variable<double>(nutritionFatG.value);
    }
    if (nutritionFiberG.present) {
      map['nutrition_fiber_g'] = Variable<double>(nutritionFiberG.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('MealEventsTableCompanion(')
          ..write('localId: $localId, ')
          ..write('localUuid: $localUuid, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('mealId: $mealId, ')
          ..write('mealNameSnapshot: $mealNameSnapshot, ')
          ..write('categorySnapshot: $categorySnapshot, ')
          ..write('portionValue: $portionValue, ')
          ..write('portionUnit: $portionUnit, ')
          ..write('eventTime: $eventTime, ')
          ..write('note: $note, ')
          ..write('isDeleted: $isDeleted, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal, ')
          ..write('nutritionCarbsG: $nutritionCarbsG, ')
          ..write('nutritionKcal: $nutritionKcal, ')
          ..write('nutritionProteinG: $nutritionProteinG, ')
          ..write('nutritionFatG: $nutritionFatG, ')
          ..write('nutritionFiberG: $nutritionFiberG')
          ..write(')'))
        .toString();
  }
}

class $SyncQueueTableTable extends SyncQueueTable
    with TableInfo<$SyncQueueTableTable, SyncQueueRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $SyncQueueTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _idMeta = const VerificationMeta('id');
  @override
  late final GeneratedColumn<int> id = GeneratedColumn<int>(
      'id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _entityTypeMeta =
      const VerificationMeta('entityType');
  @override
  late final GeneratedColumn<String> entityType = GeneratedColumn<String>(
      'entity_type', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _entityLocalUuidMeta =
      const VerificationMeta('entityLocalUuid');
  @override
  late final GeneratedColumn<String> entityLocalUuid = GeneratedColumn<String>(
      'entity_local_uuid', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _operationMeta =
      const VerificationMeta('operation');
  @override
  late final GeneratedColumn<String> operation = GeneratedColumn<String>(
      'operation', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _createdAtMeta =
      const VerificationMeta('createdAt');
  @override
  late final GeneratedColumn<DateTime> createdAt = GeneratedColumn<DateTime>(
      'created_at', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _attemptsMeta =
      const VerificationMeta('attempts');
  @override
  late final GeneratedColumn<int> attempts = GeneratedColumn<int>(
      'attempts', aliasedName, false,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultValue: const Constant(0));
  static const VerificationMeta _lastAttemptMeta =
      const VerificationMeta('lastAttempt');
  @override
  late final GeneratedColumn<DateTime> lastAttempt = GeneratedColumn<DateTime>(
      'last_attempt', aliasedName, true,
      type: DriftSqlType.dateTime, requiredDuringInsert: false);
  static const VerificationMeta _lastErrorMeta =
      const VerificationMeta('lastError');
  @override
  late final GeneratedColumn<String> lastError = GeneratedColumn<String>(
      'last_error', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  @override
  List<GeneratedColumn> get $columns => [
        id,
        entityType,
        entityLocalUuid,
        operation,
        createdAt,
        attempts,
        lastAttempt,
        lastError
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'sync_queue';
  @override
  VerificationContext validateIntegrity(Insertable<SyncQueueRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('id')) {
      context.handle(_idMeta, id.isAcceptableOrUnknown(data['id']!, _idMeta));
    }
    if (data.containsKey('entity_type')) {
      context.handle(
          _entityTypeMeta,
          entityType.isAcceptableOrUnknown(
              data['entity_type']!, _entityTypeMeta));
    } else if (isInserting) {
      context.missing(_entityTypeMeta);
    }
    if (data.containsKey('entity_local_uuid')) {
      context.handle(
          _entityLocalUuidMeta,
          entityLocalUuid.isAcceptableOrUnknown(
              data['entity_local_uuid']!, _entityLocalUuidMeta));
    } else if (isInserting) {
      context.missing(_entityLocalUuidMeta);
    }
    if (data.containsKey('operation')) {
      context.handle(_operationMeta,
          operation.isAcceptableOrUnknown(data['operation']!, _operationMeta));
    } else if (isInserting) {
      context.missing(_operationMeta);
    }
    if (data.containsKey('created_at')) {
      context.handle(_createdAtMeta,
          createdAt.isAcceptableOrUnknown(data['created_at']!, _createdAtMeta));
    } else if (isInserting) {
      context.missing(_createdAtMeta);
    }
    if (data.containsKey('attempts')) {
      context.handle(_attemptsMeta,
          attempts.isAcceptableOrUnknown(data['attempts']!, _attemptsMeta));
    }
    if (data.containsKey('last_attempt')) {
      context.handle(
          _lastAttemptMeta,
          lastAttempt.isAcceptableOrUnknown(
              data['last_attempt']!, _lastAttemptMeta));
    }
    if (data.containsKey('last_error')) {
      context.handle(_lastErrorMeta,
          lastError.isAcceptableOrUnknown(data['last_error']!, _lastErrorMeta));
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {id};
  @override
  SyncQueueRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return SyncQueueRow(
      id: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}id'])!,
      entityType: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}entity_type'])!,
      entityLocalUuid: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}entity_local_uuid'])!,
      operation: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}operation'])!,
      createdAt: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}created_at'])!,
      attempts: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}attempts'])!,
      lastAttempt: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}last_attempt']),
      lastError: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}last_error']),
    );
  }

  @override
  $SyncQueueTableTable createAlias(String alias) {
    return $SyncQueueTableTable(attachedDatabase, alias);
  }
}

class SyncQueueRow extends DataClass implements Insertable<SyncQueueRow> {
  final int id;
  final String entityType;
  final String entityLocalUuid;
  final String operation;
  final DateTime createdAt;
  final int attempts;
  final DateTime? lastAttempt;
  final String? lastError;
  const SyncQueueRow(
      {required this.id,
      required this.entityType,
      required this.entityLocalUuid,
      required this.operation,
      required this.createdAt,
      required this.attempts,
      this.lastAttempt,
      this.lastError});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['id'] = Variable<int>(id);
    map['entity_type'] = Variable<String>(entityType);
    map['entity_local_uuid'] = Variable<String>(entityLocalUuid);
    map['operation'] = Variable<String>(operation);
    map['created_at'] = Variable<DateTime>(createdAt);
    map['attempts'] = Variable<int>(attempts);
    if (!nullToAbsent || lastAttempt != null) {
      map['last_attempt'] = Variable<DateTime>(lastAttempt);
    }
    if (!nullToAbsent || lastError != null) {
      map['last_error'] = Variable<String>(lastError);
    }
    return map;
  }

  SyncQueueTableCompanion toCompanion(bool nullToAbsent) {
    return SyncQueueTableCompanion(
      id: Value(id),
      entityType: Value(entityType),
      entityLocalUuid: Value(entityLocalUuid),
      operation: Value(operation),
      createdAt: Value(createdAt),
      attempts: Value(attempts),
      lastAttempt: lastAttempt == null && nullToAbsent
          ? const Value.absent()
          : Value(lastAttempt),
      lastError: lastError == null && nullToAbsent
          ? const Value.absent()
          : Value(lastError),
    );
  }

  factory SyncQueueRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return SyncQueueRow(
      id: serializer.fromJson<int>(json['id']),
      entityType: serializer.fromJson<String>(json['entityType']),
      entityLocalUuid: serializer.fromJson<String>(json['entityLocalUuid']),
      operation: serializer.fromJson<String>(json['operation']),
      createdAt: serializer.fromJson<DateTime>(json['createdAt']),
      attempts: serializer.fromJson<int>(json['attempts']),
      lastAttempt: serializer.fromJson<DateTime?>(json['lastAttempt']),
      lastError: serializer.fromJson<String?>(json['lastError']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'id': serializer.toJson<int>(id),
      'entityType': serializer.toJson<String>(entityType),
      'entityLocalUuid': serializer.toJson<String>(entityLocalUuid),
      'operation': serializer.toJson<String>(operation),
      'createdAt': serializer.toJson<DateTime>(createdAt),
      'attempts': serializer.toJson<int>(attempts),
      'lastAttempt': serializer.toJson<DateTime?>(lastAttempt),
      'lastError': serializer.toJson<String?>(lastError),
    };
  }

  SyncQueueRow copyWith(
          {int? id,
          String? entityType,
          String? entityLocalUuid,
          String? operation,
          DateTime? createdAt,
          int? attempts,
          Value<DateTime?> lastAttempt = const Value.absent(),
          Value<String?> lastError = const Value.absent()}) =>
      SyncQueueRow(
        id: id ?? this.id,
        entityType: entityType ?? this.entityType,
        entityLocalUuid: entityLocalUuid ?? this.entityLocalUuid,
        operation: operation ?? this.operation,
        createdAt: createdAt ?? this.createdAt,
        attempts: attempts ?? this.attempts,
        lastAttempt: lastAttempt.present ? lastAttempt.value : this.lastAttempt,
        lastError: lastError.present ? lastError.value : this.lastError,
      );
  SyncQueueRow copyWithCompanion(SyncQueueTableCompanion data) {
    return SyncQueueRow(
      id: data.id.present ? data.id.value : this.id,
      entityType:
          data.entityType.present ? data.entityType.value : this.entityType,
      entityLocalUuid: data.entityLocalUuid.present
          ? data.entityLocalUuid.value
          : this.entityLocalUuid,
      operation: data.operation.present ? data.operation.value : this.operation,
      createdAt: data.createdAt.present ? data.createdAt.value : this.createdAt,
      attempts: data.attempts.present ? data.attempts.value : this.attempts,
      lastAttempt:
          data.lastAttempt.present ? data.lastAttempt.value : this.lastAttempt,
      lastError: data.lastError.present ? data.lastError.value : this.lastError,
    );
  }

  @override
  String toString() {
    return (StringBuffer('SyncQueueRow(')
          ..write('id: $id, ')
          ..write('entityType: $entityType, ')
          ..write('entityLocalUuid: $entityLocalUuid, ')
          ..write('operation: $operation, ')
          ..write('createdAt: $createdAt, ')
          ..write('attempts: $attempts, ')
          ..write('lastAttempt: $lastAttempt, ')
          ..write('lastError: $lastError')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(id, entityType, entityLocalUuid, operation,
      createdAt, attempts, lastAttempt, lastError);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is SyncQueueRow &&
          other.id == this.id &&
          other.entityType == this.entityType &&
          other.entityLocalUuid == this.entityLocalUuid &&
          other.operation == this.operation &&
          other.createdAt == this.createdAt &&
          other.attempts == this.attempts &&
          other.lastAttempt == this.lastAttempt &&
          other.lastError == this.lastError);
}

class SyncQueueTableCompanion extends UpdateCompanion<SyncQueueRow> {
  final Value<int> id;
  final Value<String> entityType;
  final Value<String> entityLocalUuid;
  final Value<String> operation;
  final Value<DateTime> createdAt;
  final Value<int> attempts;
  final Value<DateTime?> lastAttempt;
  final Value<String?> lastError;
  const SyncQueueTableCompanion({
    this.id = const Value.absent(),
    this.entityType = const Value.absent(),
    this.entityLocalUuid = const Value.absent(),
    this.operation = const Value.absent(),
    this.createdAt = const Value.absent(),
    this.attempts = const Value.absent(),
    this.lastAttempt = const Value.absent(),
    this.lastError = const Value.absent(),
  });
  SyncQueueTableCompanion.insert({
    this.id = const Value.absent(),
    required String entityType,
    required String entityLocalUuid,
    required String operation,
    required DateTime createdAt,
    this.attempts = const Value.absent(),
    this.lastAttempt = const Value.absent(),
    this.lastError = const Value.absent(),
  })  : entityType = Value(entityType),
        entityLocalUuid = Value(entityLocalUuid),
        operation = Value(operation),
        createdAt = Value(createdAt);
  static Insertable<SyncQueueRow> custom({
    Expression<int>? id,
    Expression<String>? entityType,
    Expression<String>? entityLocalUuid,
    Expression<String>? operation,
    Expression<DateTime>? createdAt,
    Expression<int>? attempts,
    Expression<DateTime>? lastAttempt,
    Expression<String>? lastError,
  }) {
    return RawValuesInsertable({
      if (id != null) 'id': id,
      if (entityType != null) 'entity_type': entityType,
      if (entityLocalUuid != null) 'entity_local_uuid': entityLocalUuid,
      if (operation != null) 'operation': operation,
      if (createdAt != null) 'created_at': createdAt,
      if (attempts != null) 'attempts': attempts,
      if (lastAttempt != null) 'last_attempt': lastAttempt,
      if (lastError != null) 'last_error': lastError,
    });
  }

  SyncQueueTableCompanion copyWith(
      {Value<int>? id,
      Value<String>? entityType,
      Value<String>? entityLocalUuid,
      Value<String>? operation,
      Value<DateTime>? createdAt,
      Value<int>? attempts,
      Value<DateTime?>? lastAttempt,
      Value<String?>? lastError}) {
    return SyncQueueTableCompanion(
      id: id ?? this.id,
      entityType: entityType ?? this.entityType,
      entityLocalUuid: entityLocalUuid ?? this.entityLocalUuid,
      operation: operation ?? this.operation,
      createdAt: createdAt ?? this.createdAt,
      attempts: attempts ?? this.attempts,
      lastAttempt: lastAttempt ?? this.lastAttempt,
      lastError: lastError ?? this.lastError,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (id.present) {
      map['id'] = Variable<int>(id.value);
    }
    if (entityType.present) {
      map['entity_type'] = Variable<String>(entityType.value);
    }
    if (entityLocalUuid.present) {
      map['entity_local_uuid'] = Variable<String>(entityLocalUuid.value);
    }
    if (operation.present) {
      map['operation'] = Variable<String>(operation.value);
    }
    if (createdAt.present) {
      map['created_at'] = Variable<DateTime>(createdAt.value);
    }
    if (attempts.present) {
      map['attempts'] = Variable<int>(attempts.value);
    }
    if (lastAttempt.present) {
      map['last_attempt'] = Variable<DateTime>(lastAttempt.value);
    }
    if (lastError.present) {
      map['last_error'] = Variable<String>(lastError.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('SyncQueueTableCompanion(')
          ..write('id: $id, ')
          ..write('entityType: $entityType, ')
          ..write('entityLocalUuid: $entityLocalUuid, ')
          ..write('operation: $operation, ')
          ..write('createdAt: $createdAt, ')
          ..write('attempts: $attempts, ')
          ..write('lastAttempt: $lastAttempt, ')
          ..write('lastError: $lastError')
          ..write(')'))
        .toString();
  }
}

class $GlucoseReadingsTableTable extends GlucoseReadingsTable
    with TableInfo<$GlucoseReadingsTableTable, GlucoseReadingRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $GlucoseReadingsTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _localUuidMeta =
      const VerificationMeta('localUuid');
  @override
  late final GeneratedColumn<String> localUuid = GeneratedColumn<String>(
      'local_uuid', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: true,
      defaultConstraints: GeneratedColumn.constraintIsAlways('UNIQUE'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _valueMeta = const VerificationMeta('value');
  @override
  late final GeneratedColumn<double> value = GeneratedColumn<double>(
      'value', aliasedName, false,
      type: DriftSqlType.double, requiredDuringInsert: true);
  static const VerificationMeta _timestampMeta =
      const VerificationMeta('timestamp');
  @override
  late final GeneratedColumn<DateTime> timestamp = GeneratedColumn<DateTime>(
      'timestamp', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _sourceMeta = const VerificationMeta('source');
  @override
  late final GeneratedColumn<String> source = GeneratedColumn<String>(
      'source', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _sensorSerialMeta =
      const VerificationMeta('sensorSerial');
  @override
  late final GeneratedColumn<String> sensorSerial = GeneratedColumn<String>(
      'sensor_serial', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _rawValueMeta =
      const VerificationMeta('rawValue');
  @override
  late final GeneratedColumn<int> rawValue = GeneratedColumn<int>(
      'raw_value', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _isCalibrationMeta =
      const VerificationMeta('isCalibration');
  @override
  late final GeneratedColumn<bool> isCalibration = GeneratedColumn<bool>(
      'is_calibration', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints: GeneratedColumn.constraintIsAlways(
          'CHECK ("is_calibration" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _isDeletedMeta =
      const VerificationMeta('isDeleted');
  @override
  late final GeneratedColumn<bool> isDeleted = GeneratedColumn<bool>(
      'is_deleted', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("is_deleted" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        localUuid,
        serverId,
        userId,
        value,
        timestamp,
        source,
        sensorSerial,
        rawValue,
        isCalibration,
        isDeleted,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'glucose_readings';
  @override
  VerificationContext validateIntegrity(Insertable<GlucoseReadingRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('local_uuid')) {
      context.handle(_localUuidMeta,
          localUuid.isAcceptableOrUnknown(data['local_uuid']!, _localUuidMeta));
    } else if (isInserting) {
      context.missing(_localUuidMeta);
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('value')) {
      context.handle(
          _valueMeta, value.isAcceptableOrUnknown(data['value']!, _valueMeta));
    } else if (isInserting) {
      context.missing(_valueMeta);
    }
    if (data.containsKey('timestamp')) {
      context.handle(_timestampMeta,
          timestamp.isAcceptableOrUnknown(data['timestamp']!, _timestampMeta));
    } else if (isInserting) {
      context.missing(_timestampMeta);
    }
    if (data.containsKey('source')) {
      context.handle(_sourceMeta,
          source.isAcceptableOrUnknown(data['source']!, _sourceMeta));
    } else if (isInserting) {
      context.missing(_sourceMeta);
    }
    if (data.containsKey('sensor_serial')) {
      context.handle(
          _sensorSerialMeta,
          sensorSerial.isAcceptableOrUnknown(
              data['sensor_serial']!, _sensorSerialMeta));
    }
    if (data.containsKey('raw_value')) {
      context.handle(_rawValueMeta,
          rawValue.isAcceptableOrUnknown(data['raw_value']!, _rawValueMeta));
    }
    if (data.containsKey('is_calibration')) {
      context.handle(
          _isCalibrationMeta,
          isCalibration.isAcceptableOrUnknown(
              data['is_calibration']!, _isCalibrationMeta));
    }
    if (data.containsKey('is_deleted')) {
      context.handle(_isDeletedMeta,
          isDeleted.isAcceptableOrUnknown(data['is_deleted']!, _isDeletedMeta));
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  GlucoseReadingRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return GlucoseReadingRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      localUuid: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}local_uuid'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      value: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}value'])!,
      timestamp: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}timestamp'])!,
      source: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}source'])!,
      sensorSerial: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sensor_serial']),
      rawValue: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}raw_value']),
      isCalibration: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_calibration'])!,
      isDeleted: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_deleted'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $GlucoseReadingsTableTable createAlias(String alias) {
    return $GlucoseReadingsTableTable(attachedDatabase, alias);
  }
}

class GlucoseReadingRow extends DataClass
    implements Insertable<GlucoseReadingRow> {
  final int localId;
  final String localUuid;
  final int? serverId;
  final int userId;
  final double value;
  final DateTime timestamp;
  final String source;
  final String? sensorSerial;
  final int? rawValue;
  final bool isCalibration;
  final bool isDeleted;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const GlucoseReadingRow(
      {required this.localId,
      required this.localUuid,
      this.serverId,
      required this.userId,
      required this.value,
      required this.timestamp,
      required this.source,
      this.sensorSerial,
      this.rawValue,
      required this.isCalibration,
      required this.isDeleted,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    map['local_uuid'] = Variable<String>(localUuid);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['value'] = Variable<double>(value);
    map['timestamp'] = Variable<DateTime>(timestamp);
    map['source'] = Variable<String>(source);
    if (!nullToAbsent || sensorSerial != null) {
      map['sensor_serial'] = Variable<String>(sensorSerial);
    }
    if (!nullToAbsent || rawValue != null) {
      map['raw_value'] = Variable<int>(rawValue);
    }
    map['is_calibration'] = Variable<bool>(isCalibration);
    map['is_deleted'] = Variable<bool>(isDeleted);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  GlucoseReadingsTableCompanion toCompanion(bool nullToAbsent) {
    return GlucoseReadingsTableCompanion(
      localId: Value(localId),
      localUuid: Value(localUuid),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      value: Value(value),
      timestamp: Value(timestamp),
      source: Value(source),
      sensorSerial: sensorSerial == null && nullToAbsent
          ? const Value.absent()
          : Value(sensorSerial),
      rawValue: rawValue == null && nullToAbsent
          ? const Value.absent()
          : Value(rawValue),
      isCalibration: Value(isCalibration),
      isDeleted: Value(isDeleted),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory GlucoseReadingRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return GlucoseReadingRow(
      localId: serializer.fromJson<int>(json['localId']),
      localUuid: serializer.fromJson<String>(json['localUuid']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      value: serializer.fromJson<double>(json['value']),
      timestamp: serializer.fromJson<DateTime>(json['timestamp']),
      source: serializer.fromJson<String>(json['source']),
      sensorSerial: serializer.fromJson<String?>(json['sensorSerial']),
      rawValue: serializer.fromJson<int?>(json['rawValue']),
      isCalibration: serializer.fromJson<bool>(json['isCalibration']),
      isDeleted: serializer.fromJson<bool>(json['isDeleted']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'localUuid': serializer.toJson<String>(localUuid),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'value': serializer.toJson<double>(value),
      'timestamp': serializer.toJson<DateTime>(timestamp),
      'source': serializer.toJson<String>(source),
      'sensorSerial': serializer.toJson<String?>(sensorSerial),
      'rawValue': serializer.toJson<int?>(rawValue),
      'isCalibration': serializer.toJson<bool>(isCalibration),
      'isDeleted': serializer.toJson<bool>(isDeleted),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  GlucoseReadingRow copyWith(
          {int? localId,
          String? localUuid,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          double? value,
          DateTime? timestamp,
          String? source,
          Value<String?> sensorSerial = const Value.absent(),
          Value<int?> rawValue = const Value.absent(),
          bool? isCalibration,
          bool? isDeleted,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      GlucoseReadingRow(
        localId: localId ?? this.localId,
        localUuid: localUuid ?? this.localUuid,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        value: value ?? this.value,
        timestamp: timestamp ?? this.timestamp,
        source: source ?? this.source,
        sensorSerial:
            sensorSerial.present ? sensorSerial.value : this.sensorSerial,
        rawValue: rawValue.present ? rawValue.value : this.rawValue,
        isCalibration: isCalibration ?? this.isCalibration,
        isDeleted: isDeleted ?? this.isDeleted,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  GlucoseReadingRow copyWithCompanion(GlucoseReadingsTableCompanion data) {
    return GlucoseReadingRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      localUuid: data.localUuid.present ? data.localUuid.value : this.localUuid,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      value: data.value.present ? data.value.value : this.value,
      timestamp: data.timestamp.present ? data.timestamp.value : this.timestamp,
      source: data.source.present ? data.source.value : this.source,
      sensorSerial: data.sensorSerial.present
          ? data.sensorSerial.value
          : this.sensorSerial,
      rawValue: data.rawValue.present ? data.rawValue.value : this.rawValue,
      isCalibration: data.isCalibration.present
          ? data.isCalibration.value
          : this.isCalibration,
      isDeleted: data.isDeleted.present ? data.isDeleted.value : this.isDeleted,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('GlucoseReadingRow(')
          ..write('localId: $localId, ')
          ..write('localUuid: $localUuid, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('value: $value, ')
          ..write('timestamp: $timestamp, ')
          ..write('source: $source, ')
          ..write('sensorSerial: $sensorSerial, ')
          ..write('rawValue: $rawValue, ')
          ..write('isCalibration: $isCalibration, ')
          ..write('isDeleted: $isDeleted, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      localId,
      localUuid,
      serverId,
      userId,
      value,
      timestamp,
      source,
      sensorSerial,
      rawValue,
      isCalibration,
      isDeleted,
      syncStatus,
      createdAtLocal,
      updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is GlucoseReadingRow &&
          other.localId == this.localId &&
          other.localUuid == this.localUuid &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.value == this.value &&
          other.timestamp == this.timestamp &&
          other.source == this.source &&
          other.sensorSerial == this.sensorSerial &&
          other.rawValue == this.rawValue &&
          other.isCalibration == this.isCalibration &&
          other.isDeleted == this.isDeleted &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class GlucoseReadingsTableCompanion extends UpdateCompanion<GlucoseReadingRow> {
  final Value<int> localId;
  final Value<String> localUuid;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<double> value;
  final Value<DateTime> timestamp;
  final Value<String> source;
  final Value<String?> sensorSerial;
  final Value<int?> rawValue;
  final Value<bool> isCalibration;
  final Value<bool> isDeleted;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const GlucoseReadingsTableCompanion({
    this.localId = const Value.absent(),
    this.localUuid = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.value = const Value.absent(),
    this.timestamp = const Value.absent(),
    this.source = const Value.absent(),
    this.sensorSerial = const Value.absent(),
    this.rawValue = const Value.absent(),
    this.isCalibration = const Value.absent(),
    this.isDeleted = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  GlucoseReadingsTableCompanion.insert({
    this.localId = const Value.absent(),
    required String localUuid,
    this.serverId = const Value.absent(),
    required int userId,
    required double value,
    required DateTime timestamp,
    required String source,
    this.sensorSerial = const Value.absent(),
    this.rawValue = const Value.absent(),
    this.isCalibration = const Value.absent(),
    this.isDeleted = const Value.absent(),
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : localUuid = Value(localUuid),
        userId = Value(userId),
        value = Value(value),
        timestamp = Value(timestamp),
        source = Value(source),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<GlucoseReadingRow> custom({
    Expression<int>? localId,
    Expression<String>? localUuid,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<double>? value,
    Expression<DateTime>? timestamp,
    Expression<String>? source,
    Expression<String>? sensorSerial,
    Expression<int>? rawValue,
    Expression<bool>? isCalibration,
    Expression<bool>? isDeleted,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (localUuid != null) 'local_uuid': localUuid,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (value != null) 'value': value,
      if (timestamp != null) 'timestamp': timestamp,
      if (source != null) 'source': source,
      if (sensorSerial != null) 'sensor_serial': sensorSerial,
      if (rawValue != null) 'raw_value': rawValue,
      if (isCalibration != null) 'is_calibration': isCalibration,
      if (isDeleted != null) 'is_deleted': isDeleted,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  GlucoseReadingsTableCompanion copyWith(
      {Value<int>? localId,
      Value<String>? localUuid,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<double>? value,
      Value<DateTime>? timestamp,
      Value<String>? source,
      Value<String?>? sensorSerial,
      Value<int?>? rawValue,
      Value<bool>? isCalibration,
      Value<bool>? isDeleted,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return GlucoseReadingsTableCompanion(
      localId: localId ?? this.localId,
      localUuid: localUuid ?? this.localUuid,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      value: value ?? this.value,
      timestamp: timestamp ?? this.timestamp,
      source: source ?? this.source,
      sensorSerial: sensorSerial ?? this.sensorSerial,
      rawValue: rawValue ?? this.rawValue,
      isCalibration: isCalibration ?? this.isCalibration,
      isDeleted: isDeleted ?? this.isDeleted,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (localUuid.present) {
      map['local_uuid'] = Variable<String>(localUuid.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (value.present) {
      map['value'] = Variable<double>(value.value);
    }
    if (timestamp.present) {
      map['timestamp'] = Variable<DateTime>(timestamp.value);
    }
    if (source.present) {
      map['source'] = Variable<String>(source.value);
    }
    if (sensorSerial.present) {
      map['sensor_serial'] = Variable<String>(sensorSerial.value);
    }
    if (rawValue.present) {
      map['raw_value'] = Variable<int>(rawValue.value);
    }
    if (isCalibration.present) {
      map['is_calibration'] = Variable<bool>(isCalibration.value);
    }
    if (isDeleted.present) {
      map['is_deleted'] = Variable<bool>(isDeleted.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('GlucoseReadingsTableCompanion(')
          ..write('localId: $localId, ')
          ..write('localUuid: $localUuid, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('value: $value, ')
          ..write('timestamp: $timestamp, ')
          ..write('source: $source, ')
          ..write('sensorSerial: $sensorSerial, ')
          ..write('rawValue: $rawValue, ')
          ..write('isCalibration: $isCalibration, ')
          ..write('isDeleted: $isDeleted, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $InsulinDosesTableTable extends InsulinDosesTable
    with TableInfo<$InsulinDosesTableTable, InsulinDoseRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $InsulinDosesTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _localUuidMeta =
      const VerificationMeta('localUuid');
  @override
  late final GeneratedColumn<String> localUuid = GeneratedColumn<String>(
      'local_uuid', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: true,
      defaultConstraints: GeneratedColumn.constraintIsAlways('UNIQUE'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _amountMeta = const VerificationMeta('amount');
  @override
  late final GeneratedColumn<double> amount = GeneratedColumn<double>(
      'amount', aliasedName, false,
      type: DriftSqlType.double, requiredDuringInsert: true);
  static const VerificationMeta _insulinTypeMeta =
      const VerificationMeta('insulinType');
  @override
  late final GeneratedColumn<String> insulinType = GeneratedColumn<String>(
      'insulin_type', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _insulinNameMeta =
      const VerificationMeta('insulinName');
  @override
  late final GeneratedColumn<String> insulinName = GeneratedColumn<String>(
      'insulin_name', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _timestampMeta =
      const VerificationMeta('timestamp');
  @override
  late final GeneratedColumn<DateTime> timestamp = GeneratedColumn<DateTime>(
      'timestamp', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _sourceMeta = const VerificationMeta('source');
  @override
  late final GeneratedColumn<String> source = GeneratedColumn<String>(
      'source', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _penSerialMeta =
      const VerificationMeta('penSerial');
  @override
  late final GeneratedColumn<String> penSerial = GeneratedColumn<String>(
      'pen_serial', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _idempotencyKeyMeta =
      const VerificationMeta('idempotencyKey');
  @override
  late final GeneratedColumn<String> idempotencyKey = GeneratedColumn<String>(
      'idempotency_key', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: true,
      defaultConstraints: GeneratedColumn.constraintIsAlways('UNIQUE'));
  static const VerificationMeta _noteMeta = const VerificationMeta('note');
  @override
  late final GeneratedColumn<String> note = GeneratedColumn<String>(
      'note', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _insulinSubtypeMeta =
      const VerificationMeta('insulinSubtype');
  @override
  late final GeneratedColumn<String> insulinSubtype = GeneratedColumn<String>(
      'insulin_subtype', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _mealEventIdMeta =
      const VerificationMeta('mealEventId');
  @override
  late final GeneratedColumn<int> mealEventId = GeneratedColumn<int>(
      'meal_event_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _bolusSuggestionIdMeta =
      const VerificationMeta('bolusSuggestionId');
  @override
  late final GeneratedColumn<int> bolusSuggestionId = GeneratedColumn<int>(
      'bolus_suggestion_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _isPrimeMeta =
      const VerificationMeta('isPrime');
  @override
  late final GeneratedColumn<bool> isPrime = GeneratedColumn<bool>(
      'is_prime', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("is_prime" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _isDeletedMeta =
      const VerificationMeta('isDeleted');
  @override
  late final GeneratedColumn<bool> isDeleted = GeneratedColumn<bool>(
      'is_deleted', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("is_deleted" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        localUuid,
        serverId,
        userId,
        amount,
        insulinType,
        insulinName,
        timestamp,
        source,
        penSerial,
        idempotencyKey,
        note,
        insulinSubtype,
        mealEventId,
        bolusSuggestionId,
        isPrime,
        isDeleted,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'insulin_doses';
  @override
  VerificationContext validateIntegrity(Insertable<InsulinDoseRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('local_uuid')) {
      context.handle(_localUuidMeta,
          localUuid.isAcceptableOrUnknown(data['local_uuid']!, _localUuidMeta));
    } else if (isInserting) {
      context.missing(_localUuidMeta);
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('amount')) {
      context.handle(_amountMeta,
          amount.isAcceptableOrUnknown(data['amount']!, _amountMeta));
    } else if (isInserting) {
      context.missing(_amountMeta);
    }
    if (data.containsKey('insulin_type')) {
      context.handle(
          _insulinTypeMeta,
          insulinType.isAcceptableOrUnknown(
              data['insulin_type']!, _insulinTypeMeta));
    } else if (isInserting) {
      context.missing(_insulinTypeMeta);
    }
    if (data.containsKey('insulin_name')) {
      context.handle(
          _insulinNameMeta,
          insulinName.isAcceptableOrUnknown(
              data['insulin_name']!, _insulinNameMeta));
    } else if (isInserting) {
      context.missing(_insulinNameMeta);
    }
    if (data.containsKey('timestamp')) {
      context.handle(_timestampMeta,
          timestamp.isAcceptableOrUnknown(data['timestamp']!, _timestampMeta));
    } else if (isInserting) {
      context.missing(_timestampMeta);
    }
    if (data.containsKey('source')) {
      context.handle(_sourceMeta,
          source.isAcceptableOrUnknown(data['source']!, _sourceMeta));
    } else if (isInserting) {
      context.missing(_sourceMeta);
    }
    if (data.containsKey('pen_serial')) {
      context.handle(_penSerialMeta,
          penSerial.isAcceptableOrUnknown(data['pen_serial']!, _penSerialMeta));
    }
    if (data.containsKey('idempotency_key')) {
      context.handle(
          _idempotencyKeyMeta,
          idempotencyKey.isAcceptableOrUnknown(
              data['idempotency_key']!, _idempotencyKeyMeta));
    } else if (isInserting) {
      context.missing(_idempotencyKeyMeta);
    }
    if (data.containsKey('note')) {
      context.handle(
          _noteMeta, note.isAcceptableOrUnknown(data['note']!, _noteMeta));
    }
    if (data.containsKey('insulin_subtype')) {
      context.handle(
          _insulinSubtypeMeta,
          insulinSubtype.isAcceptableOrUnknown(
              data['insulin_subtype']!, _insulinSubtypeMeta));
    }
    if (data.containsKey('meal_event_id')) {
      context.handle(
          _mealEventIdMeta,
          mealEventId.isAcceptableOrUnknown(
              data['meal_event_id']!, _mealEventIdMeta));
    }
    if (data.containsKey('bolus_suggestion_id')) {
      context.handle(
          _bolusSuggestionIdMeta,
          bolusSuggestionId.isAcceptableOrUnknown(
              data['bolus_suggestion_id']!, _bolusSuggestionIdMeta));
    }
    if (data.containsKey('is_prime')) {
      context.handle(_isPrimeMeta,
          isPrime.isAcceptableOrUnknown(data['is_prime']!, _isPrimeMeta));
    }
    if (data.containsKey('is_deleted')) {
      context.handle(_isDeletedMeta,
          isDeleted.isAcceptableOrUnknown(data['is_deleted']!, _isDeletedMeta));
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  InsulinDoseRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return InsulinDoseRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      localUuid: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}local_uuid'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      amount: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}amount'])!,
      insulinType: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}insulin_type'])!,
      insulinName: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}insulin_name'])!,
      timestamp: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}timestamp'])!,
      source: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}source'])!,
      penSerial: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}pen_serial']),
      idempotencyKey: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}idempotency_key'])!,
      note: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}note']),
      insulinSubtype: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}insulin_subtype']),
      mealEventId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}meal_event_id']),
      bolusSuggestionId: attachedDatabase.typeMapping.read(
          DriftSqlType.int, data['${effectivePrefix}bolus_suggestion_id']),
      isPrime: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_prime'])!,
      isDeleted: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}is_deleted'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $InsulinDosesTableTable createAlias(String alias) {
    return $InsulinDosesTableTable(attachedDatabase, alias);
  }
}

class InsulinDoseRow extends DataClass implements Insertable<InsulinDoseRow> {
  final int localId;
  final String localUuid;
  final int? serverId;
  final int userId;
  final double amount;
  final String insulinType;
  final String insulinName;
  final DateTime timestamp;
  final String source;
  final String? penSerial;
  final String idempotencyKey;
  final String? note;
  final String? insulinSubtype;

  /// Sprint 10 D: server-side meal_event_id pairing (Alembic 0030).
  /// Stored locally so the history UI can render linked doses under
  /// their meal_event without a round-trip to the server. NULL = free
  /// / correction dose.
  final int? mealEventId;

  /// F1 (logging feature 2026-07): železný link na bolus_suggestions.id.
  /// Vyplní se při vytvoření dávky z pending_bolus_suggestion_id tokenu
  /// (30 min TTL). Posílá se při ingestu → server nastaví FK
  /// insulin_doses.bolus_suggestion_id (návrh ↔ reálná dávka).
  /// NULL = dávka nevznikla z doporučení kalkulačky.
  final int? bolusSuggestionId;

  /// M89: Priming / pen flush — excluded from statistics.
  final bool isPrime;
  final bool isDeleted;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const InsulinDoseRow(
      {required this.localId,
      required this.localUuid,
      this.serverId,
      required this.userId,
      required this.amount,
      required this.insulinType,
      required this.insulinName,
      required this.timestamp,
      required this.source,
      this.penSerial,
      required this.idempotencyKey,
      this.note,
      this.insulinSubtype,
      this.mealEventId,
      this.bolusSuggestionId,
      required this.isPrime,
      required this.isDeleted,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    map['local_uuid'] = Variable<String>(localUuid);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['amount'] = Variable<double>(amount);
    map['insulin_type'] = Variable<String>(insulinType);
    map['insulin_name'] = Variable<String>(insulinName);
    map['timestamp'] = Variable<DateTime>(timestamp);
    map['source'] = Variable<String>(source);
    if (!nullToAbsent || penSerial != null) {
      map['pen_serial'] = Variable<String>(penSerial);
    }
    map['idempotency_key'] = Variable<String>(idempotencyKey);
    if (!nullToAbsent || note != null) {
      map['note'] = Variable<String>(note);
    }
    if (!nullToAbsent || insulinSubtype != null) {
      map['insulin_subtype'] = Variable<String>(insulinSubtype);
    }
    if (!nullToAbsent || mealEventId != null) {
      map['meal_event_id'] = Variable<int>(mealEventId);
    }
    if (!nullToAbsent || bolusSuggestionId != null) {
      map['bolus_suggestion_id'] = Variable<int>(bolusSuggestionId);
    }
    map['is_prime'] = Variable<bool>(isPrime);
    map['is_deleted'] = Variable<bool>(isDeleted);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  InsulinDosesTableCompanion toCompanion(bool nullToAbsent) {
    return InsulinDosesTableCompanion(
      localId: Value(localId),
      localUuid: Value(localUuid),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      amount: Value(amount),
      insulinType: Value(insulinType),
      insulinName: Value(insulinName),
      timestamp: Value(timestamp),
      source: Value(source),
      penSerial: penSerial == null && nullToAbsent
          ? const Value.absent()
          : Value(penSerial),
      idempotencyKey: Value(idempotencyKey),
      note: note == null && nullToAbsent ? const Value.absent() : Value(note),
      insulinSubtype: insulinSubtype == null && nullToAbsent
          ? const Value.absent()
          : Value(insulinSubtype),
      mealEventId: mealEventId == null && nullToAbsent
          ? const Value.absent()
          : Value(mealEventId),
      bolusSuggestionId: bolusSuggestionId == null && nullToAbsent
          ? const Value.absent()
          : Value(bolusSuggestionId),
      isPrime: Value(isPrime),
      isDeleted: Value(isDeleted),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory InsulinDoseRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return InsulinDoseRow(
      localId: serializer.fromJson<int>(json['localId']),
      localUuid: serializer.fromJson<String>(json['localUuid']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      amount: serializer.fromJson<double>(json['amount']),
      insulinType: serializer.fromJson<String>(json['insulinType']),
      insulinName: serializer.fromJson<String>(json['insulinName']),
      timestamp: serializer.fromJson<DateTime>(json['timestamp']),
      source: serializer.fromJson<String>(json['source']),
      penSerial: serializer.fromJson<String?>(json['penSerial']),
      idempotencyKey: serializer.fromJson<String>(json['idempotencyKey']),
      note: serializer.fromJson<String?>(json['note']),
      insulinSubtype: serializer.fromJson<String?>(json['insulinSubtype']),
      mealEventId: serializer.fromJson<int?>(json['mealEventId']),
      bolusSuggestionId: serializer.fromJson<int?>(json['bolusSuggestionId']),
      isPrime: serializer.fromJson<bool>(json['isPrime']),
      isDeleted: serializer.fromJson<bool>(json['isDeleted']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'localUuid': serializer.toJson<String>(localUuid),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'amount': serializer.toJson<double>(amount),
      'insulinType': serializer.toJson<String>(insulinType),
      'insulinName': serializer.toJson<String>(insulinName),
      'timestamp': serializer.toJson<DateTime>(timestamp),
      'source': serializer.toJson<String>(source),
      'penSerial': serializer.toJson<String?>(penSerial),
      'idempotencyKey': serializer.toJson<String>(idempotencyKey),
      'note': serializer.toJson<String?>(note),
      'insulinSubtype': serializer.toJson<String?>(insulinSubtype),
      'mealEventId': serializer.toJson<int?>(mealEventId),
      'bolusSuggestionId': serializer.toJson<int?>(bolusSuggestionId),
      'isPrime': serializer.toJson<bool>(isPrime),
      'isDeleted': serializer.toJson<bool>(isDeleted),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  InsulinDoseRow copyWith(
          {int? localId,
          String? localUuid,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          double? amount,
          String? insulinType,
          String? insulinName,
          DateTime? timestamp,
          String? source,
          Value<String?> penSerial = const Value.absent(),
          String? idempotencyKey,
          Value<String?> note = const Value.absent(),
          Value<String?> insulinSubtype = const Value.absent(),
          Value<int?> mealEventId = const Value.absent(),
          Value<int?> bolusSuggestionId = const Value.absent(),
          bool? isPrime,
          bool? isDeleted,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      InsulinDoseRow(
        localId: localId ?? this.localId,
        localUuid: localUuid ?? this.localUuid,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        amount: amount ?? this.amount,
        insulinType: insulinType ?? this.insulinType,
        insulinName: insulinName ?? this.insulinName,
        timestamp: timestamp ?? this.timestamp,
        source: source ?? this.source,
        penSerial: penSerial.present ? penSerial.value : this.penSerial,
        idempotencyKey: idempotencyKey ?? this.idempotencyKey,
        note: note.present ? note.value : this.note,
        insulinSubtype:
            insulinSubtype.present ? insulinSubtype.value : this.insulinSubtype,
        mealEventId: mealEventId.present ? mealEventId.value : this.mealEventId,
        bolusSuggestionId: bolusSuggestionId.present
            ? bolusSuggestionId.value
            : this.bolusSuggestionId,
        isPrime: isPrime ?? this.isPrime,
        isDeleted: isDeleted ?? this.isDeleted,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  InsulinDoseRow copyWithCompanion(InsulinDosesTableCompanion data) {
    return InsulinDoseRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      localUuid: data.localUuid.present ? data.localUuid.value : this.localUuid,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      amount: data.amount.present ? data.amount.value : this.amount,
      insulinType:
          data.insulinType.present ? data.insulinType.value : this.insulinType,
      insulinName:
          data.insulinName.present ? data.insulinName.value : this.insulinName,
      timestamp: data.timestamp.present ? data.timestamp.value : this.timestamp,
      source: data.source.present ? data.source.value : this.source,
      penSerial: data.penSerial.present ? data.penSerial.value : this.penSerial,
      idempotencyKey: data.idempotencyKey.present
          ? data.idempotencyKey.value
          : this.idempotencyKey,
      note: data.note.present ? data.note.value : this.note,
      insulinSubtype: data.insulinSubtype.present
          ? data.insulinSubtype.value
          : this.insulinSubtype,
      mealEventId:
          data.mealEventId.present ? data.mealEventId.value : this.mealEventId,
      bolusSuggestionId: data.bolusSuggestionId.present
          ? data.bolusSuggestionId.value
          : this.bolusSuggestionId,
      isPrime: data.isPrime.present ? data.isPrime.value : this.isPrime,
      isDeleted: data.isDeleted.present ? data.isDeleted.value : this.isDeleted,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('InsulinDoseRow(')
          ..write('localId: $localId, ')
          ..write('localUuid: $localUuid, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('amount: $amount, ')
          ..write('insulinType: $insulinType, ')
          ..write('insulinName: $insulinName, ')
          ..write('timestamp: $timestamp, ')
          ..write('source: $source, ')
          ..write('penSerial: $penSerial, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('note: $note, ')
          ..write('insulinSubtype: $insulinSubtype, ')
          ..write('mealEventId: $mealEventId, ')
          ..write('bolusSuggestionId: $bolusSuggestionId, ')
          ..write('isPrime: $isPrime, ')
          ..write('isDeleted: $isDeleted, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      localId,
      localUuid,
      serverId,
      userId,
      amount,
      insulinType,
      insulinName,
      timestamp,
      source,
      penSerial,
      idempotencyKey,
      note,
      insulinSubtype,
      mealEventId,
      bolusSuggestionId,
      isPrime,
      isDeleted,
      syncStatus,
      createdAtLocal,
      updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is InsulinDoseRow &&
          other.localId == this.localId &&
          other.localUuid == this.localUuid &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.amount == this.amount &&
          other.insulinType == this.insulinType &&
          other.insulinName == this.insulinName &&
          other.timestamp == this.timestamp &&
          other.source == this.source &&
          other.penSerial == this.penSerial &&
          other.idempotencyKey == this.idempotencyKey &&
          other.note == this.note &&
          other.insulinSubtype == this.insulinSubtype &&
          other.mealEventId == this.mealEventId &&
          other.bolusSuggestionId == this.bolusSuggestionId &&
          other.isPrime == this.isPrime &&
          other.isDeleted == this.isDeleted &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class InsulinDosesTableCompanion extends UpdateCompanion<InsulinDoseRow> {
  final Value<int> localId;
  final Value<String> localUuid;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<double> amount;
  final Value<String> insulinType;
  final Value<String> insulinName;
  final Value<DateTime> timestamp;
  final Value<String> source;
  final Value<String?> penSerial;
  final Value<String> idempotencyKey;
  final Value<String?> note;
  final Value<String?> insulinSubtype;
  final Value<int?> mealEventId;
  final Value<int?> bolusSuggestionId;
  final Value<bool> isPrime;
  final Value<bool> isDeleted;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const InsulinDosesTableCompanion({
    this.localId = const Value.absent(),
    this.localUuid = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.amount = const Value.absent(),
    this.insulinType = const Value.absent(),
    this.insulinName = const Value.absent(),
    this.timestamp = const Value.absent(),
    this.source = const Value.absent(),
    this.penSerial = const Value.absent(),
    this.idempotencyKey = const Value.absent(),
    this.note = const Value.absent(),
    this.insulinSubtype = const Value.absent(),
    this.mealEventId = const Value.absent(),
    this.bolusSuggestionId = const Value.absent(),
    this.isPrime = const Value.absent(),
    this.isDeleted = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  InsulinDosesTableCompanion.insert({
    this.localId = const Value.absent(),
    required String localUuid,
    this.serverId = const Value.absent(),
    required int userId,
    required double amount,
    required String insulinType,
    required String insulinName,
    required DateTime timestamp,
    required String source,
    this.penSerial = const Value.absent(),
    required String idempotencyKey,
    this.note = const Value.absent(),
    this.insulinSubtype = const Value.absent(),
    this.mealEventId = const Value.absent(),
    this.bolusSuggestionId = const Value.absent(),
    this.isPrime = const Value.absent(),
    this.isDeleted = const Value.absent(),
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : localUuid = Value(localUuid),
        userId = Value(userId),
        amount = Value(amount),
        insulinType = Value(insulinType),
        insulinName = Value(insulinName),
        timestamp = Value(timestamp),
        source = Value(source),
        idempotencyKey = Value(idempotencyKey),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<InsulinDoseRow> custom({
    Expression<int>? localId,
    Expression<String>? localUuid,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<double>? amount,
    Expression<String>? insulinType,
    Expression<String>? insulinName,
    Expression<DateTime>? timestamp,
    Expression<String>? source,
    Expression<String>? penSerial,
    Expression<String>? idempotencyKey,
    Expression<String>? note,
    Expression<String>? insulinSubtype,
    Expression<int>? mealEventId,
    Expression<int>? bolusSuggestionId,
    Expression<bool>? isPrime,
    Expression<bool>? isDeleted,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (localUuid != null) 'local_uuid': localUuid,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (amount != null) 'amount': amount,
      if (insulinType != null) 'insulin_type': insulinType,
      if (insulinName != null) 'insulin_name': insulinName,
      if (timestamp != null) 'timestamp': timestamp,
      if (source != null) 'source': source,
      if (penSerial != null) 'pen_serial': penSerial,
      if (idempotencyKey != null) 'idempotency_key': idempotencyKey,
      if (note != null) 'note': note,
      if (insulinSubtype != null) 'insulin_subtype': insulinSubtype,
      if (mealEventId != null) 'meal_event_id': mealEventId,
      if (bolusSuggestionId != null) 'bolus_suggestion_id': bolusSuggestionId,
      if (isPrime != null) 'is_prime': isPrime,
      if (isDeleted != null) 'is_deleted': isDeleted,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  InsulinDosesTableCompanion copyWith(
      {Value<int>? localId,
      Value<String>? localUuid,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<double>? amount,
      Value<String>? insulinType,
      Value<String>? insulinName,
      Value<DateTime>? timestamp,
      Value<String>? source,
      Value<String?>? penSerial,
      Value<String>? idempotencyKey,
      Value<String?>? note,
      Value<String?>? insulinSubtype,
      Value<int?>? mealEventId,
      Value<int?>? bolusSuggestionId,
      Value<bool>? isPrime,
      Value<bool>? isDeleted,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return InsulinDosesTableCompanion(
      localId: localId ?? this.localId,
      localUuid: localUuid ?? this.localUuid,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      amount: amount ?? this.amount,
      insulinType: insulinType ?? this.insulinType,
      insulinName: insulinName ?? this.insulinName,
      timestamp: timestamp ?? this.timestamp,
      source: source ?? this.source,
      penSerial: penSerial ?? this.penSerial,
      idempotencyKey: idempotencyKey ?? this.idempotencyKey,
      note: note ?? this.note,
      insulinSubtype: insulinSubtype ?? this.insulinSubtype,
      mealEventId: mealEventId ?? this.mealEventId,
      bolusSuggestionId: bolusSuggestionId ?? this.bolusSuggestionId,
      isPrime: isPrime ?? this.isPrime,
      isDeleted: isDeleted ?? this.isDeleted,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (localUuid.present) {
      map['local_uuid'] = Variable<String>(localUuid.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (amount.present) {
      map['amount'] = Variable<double>(amount.value);
    }
    if (insulinType.present) {
      map['insulin_type'] = Variable<String>(insulinType.value);
    }
    if (insulinName.present) {
      map['insulin_name'] = Variable<String>(insulinName.value);
    }
    if (timestamp.present) {
      map['timestamp'] = Variable<DateTime>(timestamp.value);
    }
    if (source.present) {
      map['source'] = Variable<String>(source.value);
    }
    if (penSerial.present) {
      map['pen_serial'] = Variable<String>(penSerial.value);
    }
    if (idempotencyKey.present) {
      map['idempotency_key'] = Variable<String>(idempotencyKey.value);
    }
    if (note.present) {
      map['note'] = Variable<String>(note.value);
    }
    if (insulinSubtype.present) {
      map['insulin_subtype'] = Variable<String>(insulinSubtype.value);
    }
    if (mealEventId.present) {
      map['meal_event_id'] = Variable<int>(mealEventId.value);
    }
    if (bolusSuggestionId.present) {
      map['bolus_suggestion_id'] = Variable<int>(bolusSuggestionId.value);
    }
    if (isPrime.present) {
      map['is_prime'] = Variable<bool>(isPrime.value);
    }
    if (isDeleted.present) {
      map['is_deleted'] = Variable<bool>(isDeleted.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('InsulinDosesTableCompanion(')
          ..write('localId: $localId, ')
          ..write('localUuid: $localUuid, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('amount: $amount, ')
          ..write('insulinType: $insulinType, ')
          ..write('insulinName: $insulinName, ')
          ..write('timestamp: $timestamp, ')
          ..write('source: $source, ')
          ..write('penSerial: $penSerial, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('note: $note, ')
          ..write('insulinSubtype: $insulinSubtype, ')
          ..write('mealEventId: $mealEventId, ')
          ..write('bolusSuggestionId: $bolusSuggestionId, ')
          ..write('isPrime: $isPrime, ')
          ..write('isDeleted: $isDeleted, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $RescueEventsTableTable extends RescueEventsTable
    with TableInfo<$RescueEventsTableTable, RescueEventRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $RescueEventsTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _timestampMeta =
      const VerificationMeta('timestamp');
  @override
  late final GeneratedColumn<DateTime> timestamp = GeneratedColumn<DateTime>(
      'timestamp', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _unitTypeMeta =
      const VerificationMeta('unitType');
  @override
  late final GeneratedColumn<String> unitType = GeneratedColumn<String>(
      'unit_type', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _amountMeta = const VerificationMeta('amount');
  @override
  late final GeneratedColumn<double> amount = GeneratedColumn<double>(
      'amount', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _noteMeta = const VerificationMeta('note');
  @override
  late final GeneratedColumn<String> note = GeneratedColumn<String>(
      'note', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _carbsGramsMeta =
      const VerificationMeta('carbsGrams');
  @override
  late final GeneratedColumn<double> carbsGrams = GeneratedColumn<double>(
      'carbs_grams', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _carbsSourceMeta =
      const VerificationMeta('carbsSource');
  @override
  late final GeneratedColumn<String> carbsSource = GeneratedColumn<String>(
      'carbs_source', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _carbTypeMeta =
      const VerificationMeta('carbType');
  @override
  late final GeneratedColumn<String> carbType = GeneratedColumn<String>(
      'carb_type', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _rescueItemKeyMeta =
      const VerificationMeta('rescueItemKey');
  @override
  late final GeneratedColumn<String> rescueItemKey = GeneratedColumn<String>(
      'rescue_item_key', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _hypoEventIdMeta =
      const VerificationMeta('hypoEventId');
  @override
  late final GeneratedColumn<int> hypoEventId = GeneratedColumn<int>(
      'hypo_event_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _pairedMeta = const VerificationMeta('paired');
  @override
  late final GeneratedColumn<bool> paired = GeneratedColumn<bool>(
      'paired', aliasedName, false,
      type: DriftSqlType.bool,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('CHECK ("paired" IN (0, 1))'),
      defaultValue: const Constant(false));
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('synced'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        serverId,
        userId,
        timestamp,
        unitType,
        amount,
        note,
        carbsGrams,
        carbsSource,
        carbType,
        rescueItemKey,
        hypoEventId,
        paired,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'rescue_events';
  @override
  VerificationContext validateIntegrity(Insertable<RescueEventRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('timestamp')) {
      context.handle(_timestampMeta,
          timestamp.isAcceptableOrUnknown(data['timestamp']!, _timestampMeta));
    } else if (isInserting) {
      context.missing(_timestampMeta);
    }
    if (data.containsKey('unit_type')) {
      context.handle(_unitTypeMeta,
          unitType.isAcceptableOrUnknown(data['unit_type']!, _unitTypeMeta));
    }
    if (data.containsKey('amount')) {
      context.handle(_amountMeta,
          amount.isAcceptableOrUnknown(data['amount']!, _amountMeta));
    }
    if (data.containsKey('note')) {
      context.handle(
          _noteMeta, note.isAcceptableOrUnknown(data['note']!, _noteMeta));
    }
    if (data.containsKey('carbs_grams')) {
      context.handle(
          _carbsGramsMeta,
          carbsGrams.isAcceptableOrUnknown(
              data['carbs_grams']!, _carbsGramsMeta));
    }
    if (data.containsKey('carbs_source')) {
      context.handle(
          _carbsSourceMeta,
          carbsSource.isAcceptableOrUnknown(
              data['carbs_source']!, _carbsSourceMeta));
    }
    if (data.containsKey('carb_type')) {
      context.handle(_carbTypeMeta,
          carbType.isAcceptableOrUnknown(data['carb_type']!, _carbTypeMeta));
    }
    if (data.containsKey('rescue_item_key')) {
      context.handle(
          _rescueItemKeyMeta,
          rescueItemKey.isAcceptableOrUnknown(
              data['rescue_item_key']!, _rescueItemKeyMeta));
    }
    if (data.containsKey('hypo_event_id')) {
      context.handle(
          _hypoEventIdMeta,
          hypoEventId.isAcceptableOrUnknown(
              data['hypo_event_id']!, _hypoEventIdMeta));
    }
    if (data.containsKey('paired')) {
      context.handle(_pairedMeta,
          paired.isAcceptableOrUnknown(data['paired']!, _pairedMeta));
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  RescueEventRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return RescueEventRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      timestamp: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}timestamp'])!,
      unitType: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}unit_type']),
      amount: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}amount']),
      note: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}note']),
      carbsGrams: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}carbs_grams']),
      carbsSource: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}carbs_source']),
      carbType: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}carb_type']),
      rescueItemKey: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}rescue_item_key']),
      hypoEventId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}hypo_event_id']),
      paired: attachedDatabase.typeMapping
          .read(DriftSqlType.bool, data['${effectivePrefix}paired'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $RescueEventsTableTable createAlias(String alias) {
    return $RescueEventsTableTable(attachedDatabase, alias);
  }
}

class RescueEventRow extends DataClass implements Insertable<RescueEventRow> {
  final int localId;
  final int? serverId;
  final int userId;
  final DateTime timestamp;

  /// POPISEK jednotky. Historicky whitelist „kostky"/„lzicky"; od gramové
  /// domény (2026-08-05) nese `unit_label` katalogové položky („tableta",
  /// „bonbon", „100 ml"). Nikdy se z něj nic nepočítá — je to jen text.
  final String? unitType;

  /// POČET KUSŮ (u starých řádků pseudojednotky). Člověk v hypoglykémii
  /// počítá bonbony, ne gramy — převod na gramy dělá aplikace/server.
  final double? amount;
  final String? note;

  /// Gramy sacharidů. `null` = neznáme a NEDOMÝŠLÍME si je.
  final double? carbsGrams;

  /// Původ gramáže: 'declared' | 'catalog' | 'estimated' (null = neznámý).
  final String? carbsSource;

  /// Typ sacharidu = nositel rychlosti nástupu:
  /// 'glucose' | 'sucrose' | 'mixed' | 'other'.
  final String? carbType;

  /// Klíč katalogové položky — SNAPSHOT, ne FK. Oprava katalogu nesmí
  /// zpětně měnit historii léčby.
  final String? rescueItemKey;
  final int? hypoEventId;
  final bool paired;

  /// 'synced' | 'pending' | 'pending_update' | 'deleted'
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const RescueEventRow(
      {required this.localId,
      this.serverId,
      required this.userId,
      required this.timestamp,
      this.unitType,
      this.amount,
      this.note,
      this.carbsGrams,
      this.carbsSource,
      this.carbType,
      this.rescueItemKey,
      this.hypoEventId,
      required this.paired,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['timestamp'] = Variable<DateTime>(timestamp);
    if (!nullToAbsent || unitType != null) {
      map['unit_type'] = Variable<String>(unitType);
    }
    if (!nullToAbsent || amount != null) {
      map['amount'] = Variable<double>(amount);
    }
    if (!nullToAbsent || note != null) {
      map['note'] = Variable<String>(note);
    }
    if (!nullToAbsent || carbsGrams != null) {
      map['carbs_grams'] = Variable<double>(carbsGrams);
    }
    if (!nullToAbsent || carbsSource != null) {
      map['carbs_source'] = Variable<String>(carbsSource);
    }
    if (!nullToAbsent || carbType != null) {
      map['carb_type'] = Variable<String>(carbType);
    }
    if (!nullToAbsent || rescueItemKey != null) {
      map['rescue_item_key'] = Variable<String>(rescueItemKey);
    }
    if (!nullToAbsent || hypoEventId != null) {
      map['hypo_event_id'] = Variable<int>(hypoEventId);
    }
    map['paired'] = Variable<bool>(paired);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  RescueEventsTableCompanion toCompanion(bool nullToAbsent) {
    return RescueEventsTableCompanion(
      localId: Value(localId),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      timestamp: Value(timestamp),
      unitType: unitType == null && nullToAbsent
          ? const Value.absent()
          : Value(unitType),
      amount:
          amount == null && nullToAbsent ? const Value.absent() : Value(amount),
      note: note == null && nullToAbsent ? const Value.absent() : Value(note),
      carbsGrams: carbsGrams == null && nullToAbsent
          ? const Value.absent()
          : Value(carbsGrams),
      carbsSource: carbsSource == null && nullToAbsent
          ? const Value.absent()
          : Value(carbsSource),
      carbType: carbType == null && nullToAbsent
          ? const Value.absent()
          : Value(carbType),
      rescueItemKey: rescueItemKey == null && nullToAbsent
          ? const Value.absent()
          : Value(rescueItemKey),
      hypoEventId: hypoEventId == null && nullToAbsent
          ? const Value.absent()
          : Value(hypoEventId),
      paired: Value(paired),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory RescueEventRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return RescueEventRow(
      localId: serializer.fromJson<int>(json['localId']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      timestamp: serializer.fromJson<DateTime>(json['timestamp']),
      unitType: serializer.fromJson<String?>(json['unitType']),
      amount: serializer.fromJson<double?>(json['amount']),
      note: serializer.fromJson<String?>(json['note']),
      carbsGrams: serializer.fromJson<double?>(json['carbsGrams']),
      carbsSource: serializer.fromJson<String?>(json['carbsSource']),
      carbType: serializer.fromJson<String?>(json['carbType']),
      rescueItemKey: serializer.fromJson<String?>(json['rescueItemKey']),
      hypoEventId: serializer.fromJson<int?>(json['hypoEventId']),
      paired: serializer.fromJson<bool>(json['paired']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'timestamp': serializer.toJson<DateTime>(timestamp),
      'unitType': serializer.toJson<String?>(unitType),
      'amount': serializer.toJson<double?>(amount),
      'note': serializer.toJson<String?>(note),
      'carbsGrams': serializer.toJson<double?>(carbsGrams),
      'carbsSource': serializer.toJson<String?>(carbsSource),
      'carbType': serializer.toJson<String?>(carbType),
      'rescueItemKey': serializer.toJson<String?>(rescueItemKey),
      'hypoEventId': serializer.toJson<int?>(hypoEventId),
      'paired': serializer.toJson<bool>(paired),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  RescueEventRow copyWith(
          {int? localId,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          DateTime? timestamp,
          Value<String?> unitType = const Value.absent(),
          Value<double?> amount = const Value.absent(),
          Value<String?> note = const Value.absent(),
          Value<double?> carbsGrams = const Value.absent(),
          Value<String?> carbsSource = const Value.absent(),
          Value<String?> carbType = const Value.absent(),
          Value<String?> rescueItemKey = const Value.absent(),
          Value<int?> hypoEventId = const Value.absent(),
          bool? paired,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      RescueEventRow(
        localId: localId ?? this.localId,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        timestamp: timestamp ?? this.timestamp,
        unitType: unitType.present ? unitType.value : this.unitType,
        amount: amount.present ? amount.value : this.amount,
        note: note.present ? note.value : this.note,
        carbsGrams: carbsGrams.present ? carbsGrams.value : this.carbsGrams,
        carbsSource: carbsSource.present ? carbsSource.value : this.carbsSource,
        carbType: carbType.present ? carbType.value : this.carbType,
        rescueItemKey:
            rescueItemKey.present ? rescueItemKey.value : this.rescueItemKey,
        hypoEventId: hypoEventId.present ? hypoEventId.value : this.hypoEventId,
        paired: paired ?? this.paired,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  RescueEventRow copyWithCompanion(RescueEventsTableCompanion data) {
    return RescueEventRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      timestamp: data.timestamp.present ? data.timestamp.value : this.timestamp,
      unitType: data.unitType.present ? data.unitType.value : this.unitType,
      amount: data.amount.present ? data.amount.value : this.amount,
      note: data.note.present ? data.note.value : this.note,
      carbsGrams:
          data.carbsGrams.present ? data.carbsGrams.value : this.carbsGrams,
      carbsSource:
          data.carbsSource.present ? data.carbsSource.value : this.carbsSource,
      carbType: data.carbType.present ? data.carbType.value : this.carbType,
      rescueItemKey: data.rescueItemKey.present
          ? data.rescueItemKey.value
          : this.rescueItemKey,
      hypoEventId:
          data.hypoEventId.present ? data.hypoEventId.value : this.hypoEventId,
      paired: data.paired.present ? data.paired.value : this.paired,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('RescueEventRow(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('timestamp: $timestamp, ')
          ..write('unitType: $unitType, ')
          ..write('amount: $amount, ')
          ..write('note: $note, ')
          ..write('carbsGrams: $carbsGrams, ')
          ..write('carbsSource: $carbsSource, ')
          ..write('carbType: $carbType, ')
          ..write('rescueItemKey: $rescueItemKey, ')
          ..write('hypoEventId: $hypoEventId, ')
          ..write('paired: $paired, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      localId,
      serverId,
      userId,
      timestamp,
      unitType,
      amount,
      note,
      carbsGrams,
      carbsSource,
      carbType,
      rescueItemKey,
      hypoEventId,
      paired,
      syncStatus,
      createdAtLocal,
      updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is RescueEventRow &&
          other.localId == this.localId &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.timestamp == this.timestamp &&
          other.unitType == this.unitType &&
          other.amount == this.amount &&
          other.note == this.note &&
          other.carbsGrams == this.carbsGrams &&
          other.carbsSource == this.carbsSource &&
          other.carbType == this.carbType &&
          other.rescueItemKey == this.rescueItemKey &&
          other.hypoEventId == this.hypoEventId &&
          other.paired == this.paired &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class RescueEventsTableCompanion extends UpdateCompanion<RescueEventRow> {
  final Value<int> localId;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<DateTime> timestamp;
  final Value<String?> unitType;
  final Value<double?> amount;
  final Value<String?> note;
  final Value<double?> carbsGrams;
  final Value<String?> carbsSource;
  final Value<String?> carbType;
  final Value<String?> rescueItemKey;
  final Value<int?> hypoEventId;
  final Value<bool> paired;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const RescueEventsTableCompanion({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.timestamp = const Value.absent(),
    this.unitType = const Value.absent(),
    this.amount = const Value.absent(),
    this.note = const Value.absent(),
    this.carbsGrams = const Value.absent(),
    this.carbsSource = const Value.absent(),
    this.carbType = const Value.absent(),
    this.rescueItemKey = const Value.absent(),
    this.hypoEventId = const Value.absent(),
    this.paired = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  RescueEventsTableCompanion.insert({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    required int userId,
    required DateTime timestamp,
    this.unitType = const Value.absent(),
    this.amount = const Value.absent(),
    this.note = const Value.absent(),
    this.carbsGrams = const Value.absent(),
    this.carbsSource = const Value.absent(),
    this.carbType = const Value.absent(),
    this.rescueItemKey = const Value.absent(),
    this.hypoEventId = const Value.absent(),
    this.paired = const Value.absent(),
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : userId = Value(userId),
        timestamp = Value(timestamp),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<RescueEventRow> custom({
    Expression<int>? localId,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<DateTime>? timestamp,
    Expression<String>? unitType,
    Expression<double>? amount,
    Expression<String>? note,
    Expression<double>? carbsGrams,
    Expression<String>? carbsSource,
    Expression<String>? carbType,
    Expression<String>? rescueItemKey,
    Expression<int>? hypoEventId,
    Expression<bool>? paired,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (timestamp != null) 'timestamp': timestamp,
      if (unitType != null) 'unit_type': unitType,
      if (amount != null) 'amount': amount,
      if (note != null) 'note': note,
      if (carbsGrams != null) 'carbs_grams': carbsGrams,
      if (carbsSource != null) 'carbs_source': carbsSource,
      if (carbType != null) 'carb_type': carbType,
      if (rescueItemKey != null) 'rescue_item_key': rescueItemKey,
      if (hypoEventId != null) 'hypo_event_id': hypoEventId,
      if (paired != null) 'paired': paired,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  RescueEventsTableCompanion copyWith(
      {Value<int>? localId,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<DateTime>? timestamp,
      Value<String?>? unitType,
      Value<double?>? amount,
      Value<String?>? note,
      Value<double?>? carbsGrams,
      Value<String?>? carbsSource,
      Value<String?>? carbType,
      Value<String?>? rescueItemKey,
      Value<int?>? hypoEventId,
      Value<bool>? paired,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return RescueEventsTableCompanion(
      localId: localId ?? this.localId,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      timestamp: timestamp ?? this.timestamp,
      unitType: unitType ?? this.unitType,
      amount: amount ?? this.amount,
      note: note ?? this.note,
      carbsGrams: carbsGrams ?? this.carbsGrams,
      carbsSource: carbsSource ?? this.carbsSource,
      carbType: carbType ?? this.carbType,
      rescueItemKey: rescueItemKey ?? this.rescueItemKey,
      hypoEventId: hypoEventId ?? this.hypoEventId,
      paired: paired ?? this.paired,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (timestamp.present) {
      map['timestamp'] = Variable<DateTime>(timestamp.value);
    }
    if (unitType.present) {
      map['unit_type'] = Variable<String>(unitType.value);
    }
    if (amount.present) {
      map['amount'] = Variable<double>(amount.value);
    }
    if (note.present) {
      map['note'] = Variable<String>(note.value);
    }
    if (carbsGrams.present) {
      map['carbs_grams'] = Variable<double>(carbsGrams.value);
    }
    if (carbsSource.present) {
      map['carbs_source'] = Variable<String>(carbsSource.value);
    }
    if (carbType.present) {
      map['carb_type'] = Variable<String>(carbType.value);
    }
    if (rescueItemKey.present) {
      map['rescue_item_key'] = Variable<String>(rescueItemKey.value);
    }
    if (hypoEventId.present) {
      map['hypo_event_id'] = Variable<int>(hypoEventId.value);
    }
    if (paired.present) {
      map['paired'] = Variable<bool>(paired.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('RescueEventsTableCompanion(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('timestamp: $timestamp, ')
          ..write('unitType: $unitType, ')
          ..write('amount: $amount, ')
          ..write('note: $note, ')
          ..write('carbsGrams: $carbsGrams, ')
          ..write('carbsSource: $carbsSource, ')
          ..write('carbType: $carbType, ')
          ..write('rescueItemKey: $rescueItemKey, ')
          ..write('hypoEventId: $hypoEventId, ')
          ..write('paired: $paired, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $BloodPressureTableTable extends BloodPressureTable
    with TableInfo<$BloodPressureTableTable, BloodPressureRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $BloodPressureTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _timestampMeta =
      const VerificationMeta('timestamp');
  @override
  late final GeneratedColumn<DateTime> timestamp = GeneratedColumn<DateTime>(
      'timestamp', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _systolicMeta =
      const VerificationMeta('systolic');
  @override
  late final GeneratedColumn<int> systolic = GeneratedColumn<int>(
      'systolic', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _diastolicMeta =
      const VerificationMeta('diastolic');
  @override
  late final GeneratedColumn<int> diastolic = GeneratedColumn<int>(
      'diastolic', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _pulseMeta = const VerificationMeta('pulse');
  @override
  late final GeneratedColumn<int> pulse = GeneratedColumn<int>(
      'pulse', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _armMeta = const VerificationMeta('arm');
  @override
  late final GeneratedColumn<String> arm = GeneratedColumn<String>(
      'arm', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _positionMeta =
      const VerificationMeta('position');
  @override
  late final GeneratedColumn<String> position = GeneratedColumn<String>(
      'position', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _noteMeta = const VerificationMeta('note');
  @override
  late final GeneratedColumn<String> note = GeneratedColumn<String>(
      'note', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _idempotencyKeyMeta =
      const VerificationMeta('idempotencyKey');
  @override
  late final GeneratedColumn<String> idempotencyKey = GeneratedColumn<String>(
      'idempotency_key', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        serverId,
        userId,
        timestamp,
        systolic,
        diastolic,
        pulse,
        arm,
        position,
        note,
        idempotencyKey,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'blood_pressure_readings';
  @override
  VerificationContext validateIntegrity(Insertable<BloodPressureRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('timestamp')) {
      context.handle(_timestampMeta,
          timestamp.isAcceptableOrUnknown(data['timestamp']!, _timestampMeta));
    } else if (isInserting) {
      context.missing(_timestampMeta);
    }
    if (data.containsKey('systolic')) {
      context.handle(_systolicMeta,
          systolic.isAcceptableOrUnknown(data['systolic']!, _systolicMeta));
    } else if (isInserting) {
      context.missing(_systolicMeta);
    }
    if (data.containsKey('diastolic')) {
      context.handle(_diastolicMeta,
          diastolic.isAcceptableOrUnknown(data['diastolic']!, _diastolicMeta));
    } else if (isInserting) {
      context.missing(_diastolicMeta);
    }
    if (data.containsKey('pulse')) {
      context.handle(
          _pulseMeta, pulse.isAcceptableOrUnknown(data['pulse']!, _pulseMeta));
    }
    if (data.containsKey('arm')) {
      context.handle(
          _armMeta, arm.isAcceptableOrUnknown(data['arm']!, _armMeta));
    }
    if (data.containsKey('position')) {
      context.handle(_positionMeta,
          position.isAcceptableOrUnknown(data['position']!, _positionMeta));
    }
    if (data.containsKey('note')) {
      context.handle(
          _noteMeta, note.isAcceptableOrUnknown(data['note']!, _noteMeta));
    }
    if (data.containsKey('idempotency_key')) {
      context.handle(
          _idempotencyKeyMeta,
          idempotencyKey.isAcceptableOrUnknown(
              data['idempotency_key']!, _idempotencyKeyMeta));
    } else if (isInserting) {
      context.missing(_idempotencyKeyMeta);
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  BloodPressureRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return BloodPressureRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      timestamp: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}timestamp'])!,
      systolic: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}systolic'])!,
      diastolic: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}diastolic'])!,
      pulse: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}pulse']),
      arm: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}arm']),
      position: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}position']),
      note: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}note']),
      idempotencyKey: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}idempotency_key'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $BloodPressureTableTable createAlias(String alias) {
    return $BloodPressureTableTable(attachedDatabase, alias);
  }
}

class BloodPressureRow extends DataClass
    implements Insertable<BloodPressureRow> {
  final int localId;
  final int? serverId;
  final int userId;
  final DateTime timestamp;
  final int systolic;
  final int diastolic;
  final int? pulse;
  final String? arm;
  final String? position;
  final String? note;
  final String idempotencyKey;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const BloodPressureRow(
      {required this.localId,
      this.serverId,
      required this.userId,
      required this.timestamp,
      required this.systolic,
      required this.diastolic,
      this.pulse,
      this.arm,
      this.position,
      this.note,
      required this.idempotencyKey,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['timestamp'] = Variable<DateTime>(timestamp);
    map['systolic'] = Variable<int>(systolic);
    map['diastolic'] = Variable<int>(diastolic);
    if (!nullToAbsent || pulse != null) {
      map['pulse'] = Variable<int>(pulse);
    }
    if (!nullToAbsent || arm != null) {
      map['arm'] = Variable<String>(arm);
    }
    if (!nullToAbsent || position != null) {
      map['position'] = Variable<String>(position);
    }
    if (!nullToAbsent || note != null) {
      map['note'] = Variable<String>(note);
    }
    map['idempotency_key'] = Variable<String>(idempotencyKey);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  BloodPressureTableCompanion toCompanion(bool nullToAbsent) {
    return BloodPressureTableCompanion(
      localId: Value(localId),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      timestamp: Value(timestamp),
      systolic: Value(systolic),
      diastolic: Value(diastolic),
      pulse:
          pulse == null && nullToAbsent ? const Value.absent() : Value(pulse),
      arm: arm == null && nullToAbsent ? const Value.absent() : Value(arm),
      position: position == null && nullToAbsent
          ? const Value.absent()
          : Value(position),
      note: note == null && nullToAbsent ? const Value.absent() : Value(note),
      idempotencyKey: Value(idempotencyKey),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory BloodPressureRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return BloodPressureRow(
      localId: serializer.fromJson<int>(json['localId']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      timestamp: serializer.fromJson<DateTime>(json['timestamp']),
      systolic: serializer.fromJson<int>(json['systolic']),
      diastolic: serializer.fromJson<int>(json['diastolic']),
      pulse: serializer.fromJson<int?>(json['pulse']),
      arm: serializer.fromJson<String?>(json['arm']),
      position: serializer.fromJson<String?>(json['position']),
      note: serializer.fromJson<String?>(json['note']),
      idempotencyKey: serializer.fromJson<String>(json['idempotencyKey']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'timestamp': serializer.toJson<DateTime>(timestamp),
      'systolic': serializer.toJson<int>(systolic),
      'diastolic': serializer.toJson<int>(diastolic),
      'pulse': serializer.toJson<int?>(pulse),
      'arm': serializer.toJson<String?>(arm),
      'position': serializer.toJson<String?>(position),
      'note': serializer.toJson<String?>(note),
      'idempotencyKey': serializer.toJson<String>(idempotencyKey),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  BloodPressureRow copyWith(
          {int? localId,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          DateTime? timestamp,
          int? systolic,
          int? diastolic,
          Value<int?> pulse = const Value.absent(),
          Value<String?> arm = const Value.absent(),
          Value<String?> position = const Value.absent(),
          Value<String?> note = const Value.absent(),
          String? idempotencyKey,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      BloodPressureRow(
        localId: localId ?? this.localId,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        timestamp: timestamp ?? this.timestamp,
        systolic: systolic ?? this.systolic,
        diastolic: diastolic ?? this.diastolic,
        pulse: pulse.present ? pulse.value : this.pulse,
        arm: arm.present ? arm.value : this.arm,
        position: position.present ? position.value : this.position,
        note: note.present ? note.value : this.note,
        idempotencyKey: idempotencyKey ?? this.idempotencyKey,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  BloodPressureRow copyWithCompanion(BloodPressureTableCompanion data) {
    return BloodPressureRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      timestamp: data.timestamp.present ? data.timestamp.value : this.timestamp,
      systolic: data.systolic.present ? data.systolic.value : this.systolic,
      diastolic: data.diastolic.present ? data.diastolic.value : this.diastolic,
      pulse: data.pulse.present ? data.pulse.value : this.pulse,
      arm: data.arm.present ? data.arm.value : this.arm,
      position: data.position.present ? data.position.value : this.position,
      note: data.note.present ? data.note.value : this.note,
      idempotencyKey: data.idempotencyKey.present
          ? data.idempotencyKey.value
          : this.idempotencyKey,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('BloodPressureRow(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('timestamp: $timestamp, ')
          ..write('systolic: $systolic, ')
          ..write('diastolic: $diastolic, ')
          ..write('pulse: $pulse, ')
          ..write('arm: $arm, ')
          ..write('position: $position, ')
          ..write('note: $note, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      localId,
      serverId,
      userId,
      timestamp,
      systolic,
      diastolic,
      pulse,
      arm,
      position,
      note,
      idempotencyKey,
      syncStatus,
      createdAtLocal,
      updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is BloodPressureRow &&
          other.localId == this.localId &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.timestamp == this.timestamp &&
          other.systolic == this.systolic &&
          other.diastolic == this.diastolic &&
          other.pulse == this.pulse &&
          other.arm == this.arm &&
          other.position == this.position &&
          other.note == this.note &&
          other.idempotencyKey == this.idempotencyKey &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class BloodPressureTableCompanion extends UpdateCompanion<BloodPressureRow> {
  final Value<int> localId;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<DateTime> timestamp;
  final Value<int> systolic;
  final Value<int> diastolic;
  final Value<int?> pulse;
  final Value<String?> arm;
  final Value<String?> position;
  final Value<String?> note;
  final Value<String> idempotencyKey;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const BloodPressureTableCompanion({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.timestamp = const Value.absent(),
    this.systolic = const Value.absent(),
    this.diastolic = const Value.absent(),
    this.pulse = const Value.absent(),
    this.arm = const Value.absent(),
    this.position = const Value.absent(),
    this.note = const Value.absent(),
    this.idempotencyKey = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  BloodPressureTableCompanion.insert({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    required int userId,
    required DateTime timestamp,
    required int systolic,
    required int diastolic,
    this.pulse = const Value.absent(),
    this.arm = const Value.absent(),
    this.position = const Value.absent(),
    this.note = const Value.absent(),
    required String idempotencyKey,
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : userId = Value(userId),
        timestamp = Value(timestamp),
        systolic = Value(systolic),
        diastolic = Value(diastolic),
        idempotencyKey = Value(idempotencyKey),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<BloodPressureRow> custom({
    Expression<int>? localId,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<DateTime>? timestamp,
    Expression<int>? systolic,
    Expression<int>? diastolic,
    Expression<int>? pulse,
    Expression<String>? arm,
    Expression<String>? position,
    Expression<String>? note,
    Expression<String>? idempotencyKey,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (timestamp != null) 'timestamp': timestamp,
      if (systolic != null) 'systolic': systolic,
      if (diastolic != null) 'diastolic': diastolic,
      if (pulse != null) 'pulse': pulse,
      if (arm != null) 'arm': arm,
      if (position != null) 'position': position,
      if (note != null) 'note': note,
      if (idempotencyKey != null) 'idempotency_key': idempotencyKey,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  BloodPressureTableCompanion copyWith(
      {Value<int>? localId,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<DateTime>? timestamp,
      Value<int>? systolic,
      Value<int>? diastolic,
      Value<int?>? pulse,
      Value<String?>? arm,
      Value<String?>? position,
      Value<String?>? note,
      Value<String>? idempotencyKey,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return BloodPressureTableCompanion(
      localId: localId ?? this.localId,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      timestamp: timestamp ?? this.timestamp,
      systolic: systolic ?? this.systolic,
      diastolic: diastolic ?? this.diastolic,
      pulse: pulse ?? this.pulse,
      arm: arm ?? this.arm,
      position: position ?? this.position,
      note: note ?? this.note,
      idempotencyKey: idempotencyKey ?? this.idempotencyKey,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (timestamp.present) {
      map['timestamp'] = Variable<DateTime>(timestamp.value);
    }
    if (systolic.present) {
      map['systolic'] = Variable<int>(systolic.value);
    }
    if (diastolic.present) {
      map['diastolic'] = Variable<int>(diastolic.value);
    }
    if (pulse.present) {
      map['pulse'] = Variable<int>(pulse.value);
    }
    if (arm.present) {
      map['arm'] = Variable<String>(arm.value);
    }
    if (position.present) {
      map['position'] = Variable<String>(position.value);
    }
    if (note.present) {
      map['note'] = Variable<String>(note.value);
    }
    if (idempotencyKey.present) {
      map['idempotency_key'] = Variable<String>(idempotencyKey.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('BloodPressureTableCompanion(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('timestamp: $timestamp, ')
          ..write('systolic: $systolic, ')
          ..write('diastolic: $diastolic, ')
          ..write('pulse: $pulse, ')
          ..write('arm: $arm, ')
          ..write('position: $position, ')
          ..write('note: $note, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $Hba1cTableTable extends Hba1cTable
    with TableInfo<$Hba1cTableTable, Hba1cRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $Hba1cTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _measuredAtMeta =
      const VerificationMeta('measuredAt');
  @override
  late final GeneratedColumn<DateTime> measuredAt = GeneratedColumn<DateTime>(
      'measured_at', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _valueMeta = const VerificationMeta('value');
  @override
  late final GeneratedColumn<double> value = GeneratedColumn<double>(
      'value', aliasedName, false,
      type: DriftSqlType.double, requiredDuringInsert: true);
  static const VerificationMeta _noteMeta = const VerificationMeta('note');
  @override
  late final GeneratedColumn<String> note = GeneratedColumn<String>(
      'note', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _idempotencyKeyMeta =
      const VerificationMeta('idempotencyKey');
  @override
  late final GeneratedColumn<String> idempotencyKey = GeneratedColumn<String>(
      'idempotency_key', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        serverId,
        userId,
        measuredAt,
        value,
        note,
        idempotencyKey,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'hba1c_readings';
  @override
  VerificationContext validateIntegrity(Insertable<Hba1cRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('measured_at')) {
      context.handle(
          _measuredAtMeta,
          measuredAt.isAcceptableOrUnknown(
              data['measured_at']!, _measuredAtMeta));
    } else if (isInserting) {
      context.missing(_measuredAtMeta);
    }
    if (data.containsKey('value')) {
      context.handle(
          _valueMeta, value.isAcceptableOrUnknown(data['value']!, _valueMeta));
    } else if (isInserting) {
      context.missing(_valueMeta);
    }
    if (data.containsKey('note')) {
      context.handle(
          _noteMeta, note.isAcceptableOrUnknown(data['note']!, _noteMeta));
    }
    if (data.containsKey('idempotency_key')) {
      context.handle(
          _idempotencyKeyMeta,
          idempotencyKey.isAcceptableOrUnknown(
              data['idempotency_key']!, _idempotencyKeyMeta));
    } else if (isInserting) {
      context.missing(_idempotencyKeyMeta);
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  Hba1cRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return Hba1cRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      measuredAt: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}measured_at'])!,
      value: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}value'])!,
      note: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}note']),
      idempotencyKey: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}idempotency_key'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $Hba1cTableTable createAlias(String alias) {
    return $Hba1cTableTable(attachedDatabase, alias);
  }
}

class Hba1cRow extends DataClass implements Insertable<Hba1cRow> {
  final int localId;
  final int? serverId;
  final int userId;
  final DateTime measuredAt;
  final double value;
  final String? note;
  final String idempotencyKey;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const Hba1cRow(
      {required this.localId,
      this.serverId,
      required this.userId,
      required this.measuredAt,
      required this.value,
      this.note,
      required this.idempotencyKey,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['measured_at'] = Variable<DateTime>(measuredAt);
    map['value'] = Variable<double>(value);
    if (!nullToAbsent || note != null) {
      map['note'] = Variable<String>(note);
    }
    map['idempotency_key'] = Variable<String>(idempotencyKey);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  Hba1cTableCompanion toCompanion(bool nullToAbsent) {
    return Hba1cTableCompanion(
      localId: Value(localId),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      measuredAt: Value(measuredAt),
      value: Value(value),
      note: note == null && nullToAbsent ? const Value.absent() : Value(note),
      idempotencyKey: Value(idempotencyKey),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory Hba1cRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return Hba1cRow(
      localId: serializer.fromJson<int>(json['localId']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      measuredAt: serializer.fromJson<DateTime>(json['measuredAt']),
      value: serializer.fromJson<double>(json['value']),
      note: serializer.fromJson<String?>(json['note']),
      idempotencyKey: serializer.fromJson<String>(json['idempotencyKey']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'measuredAt': serializer.toJson<DateTime>(measuredAt),
      'value': serializer.toJson<double>(value),
      'note': serializer.toJson<String?>(note),
      'idempotencyKey': serializer.toJson<String>(idempotencyKey),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  Hba1cRow copyWith(
          {int? localId,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          DateTime? measuredAt,
          double? value,
          Value<String?> note = const Value.absent(),
          String? idempotencyKey,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      Hba1cRow(
        localId: localId ?? this.localId,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        measuredAt: measuredAt ?? this.measuredAt,
        value: value ?? this.value,
        note: note.present ? note.value : this.note,
        idempotencyKey: idempotencyKey ?? this.idempotencyKey,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  Hba1cRow copyWithCompanion(Hba1cTableCompanion data) {
    return Hba1cRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      measuredAt:
          data.measuredAt.present ? data.measuredAt.value : this.measuredAt,
      value: data.value.present ? data.value.value : this.value,
      note: data.note.present ? data.note.value : this.note,
      idempotencyKey: data.idempotencyKey.present
          ? data.idempotencyKey.value
          : this.idempotencyKey,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('Hba1cRow(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('measuredAt: $measuredAt, ')
          ..write('value: $value, ')
          ..write('note: $note, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(localId, serverId, userId, measuredAt, value,
      note, idempotencyKey, syncStatus, createdAtLocal, updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is Hba1cRow &&
          other.localId == this.localId &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.measuredAt == this.measuredAt &&
          other.value == this.value &&
          other.note == this.note &&
          other.idempotencyKey == this.idempotencyKey &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class Hba1cTableCompanion extends UpdateCompanion<Hba1cRow> {
  final Value<int> localId;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<DateTime> measuredAt;
  final Value<double> value;
  final Value<String?> note;
  final Value<String> idempotencyKey;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const Hba1cTableCompanion({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.measuredAt = const Value.absent(),
    this.value = const Value.absent(),
    this.note = const Value.absent(),
    this.idempotencyKey = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  Hba1cTableCompanion.insert({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    required int userId,
    required DateTime measuredAt,
    required double value,
    this.note = const Value.absent(),
    required String idempotencyKey,
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : userId = Value(userId),
        measuredAt = Value(measuredAt),
        value = Value(value),
        idempotencyKey = Value(idempotencyKey),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<Hba1cRow> custom({
    Expression<int>? localId,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<DateTime>? measuredAt,
    Expression<double>? value,
    Expression<String>? note,
    Expression<String>? idempotencyKey,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (measuredAt != null) 'measured_at': measuredAt,
      if (value != null) 'value': value,
      if (note != null) 'note': note,
      if (idempotencyKey != null) 'idempotency_key': idempotencyKey,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  Hba1cTableCompanion copyWith(
      {Value<int>? localId,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<DateTime>? measuredAt,
      Value<double>? value,
      Value<String?>? note,
      Value<String>? idempotencyKey,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return Hba1cTableCompanion(
      localId: localId ?? this.localId,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      measuredAt: measuredAt ?? this.measuredAt,
      value: value ?? this.value,
      note: note ?? this.note,
      idempotencyKey: idempotencyKey ?? this.idempotencyKey,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (measuredAt.present) {
      map['measured_at'] = Variable<DateTime>(measuredAt.value);
    }
    if (value.present) {
      map['value'] = Variable<double>(value.value);
    }
    if (note.present) {
      map['note'] = Variable<String>(note.value);
    }
    if (idempotencyKey.present) {
      map['idempotency_key'] = Variable<String>(idempotencyKey.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('Hba1cTableCompanion(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('measuredAt: $measuredAt, ')
          ..write('value: $value, ')
          ..write('note: $note, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $WeightTableTable extends WeightTable
    with TableInfo<$WeightTableTable, WeightRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $WeightTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _userIdMeta = const VerificationMeta('userId');
  @override
  late final GeneratedColumn<int> userId = GeneratedColumn<int>(
      'user_id', aliasedName, false,
      type: DriftSqlType.int, requiredDuringInsert: true);
  static const VerificationMeta _measuredAtMeta =
      const VerificationMeta('measuredAt');
  @override
  late final GeneratedColumn<DateTime> measuredAt = GeneratedColumn<DateTime>(
      'measured_at', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _valueMeta = const VerificationMeta('value');
  @override
  late final GeneratedColumn<double> value = GeneratedColumn<double>(
      'value', aliasedName, false,
      type: DriftSqlType.double, requiredDuringInsert: true);
  static const VerificationMeta _noteMeta = const VerificationMeta('note');
  @override
  late final GeneratedColumn<String> note = GeneratedColumn<String>(
      'note', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _idempotencyKeyMeta =
      const VerificationMeta('idempotencyKey');
  @override
  late final GeneratedColumn<String> idempotencyKey = GeneratedColumn<String>(
      'idempotency_key', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        serverId,
        userId,
        measuredAt,
        value,
        note,
        idempotencyKey,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'weight_readings';
  @override
  VerificationContext validateIntegrity(Insertable<WeightRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('user_id')) {
      context.handle(_userIdMeta,
          userId.isAcceptableOrUnknown(data['user_id']!, _userIdMeta));
    } else if (isInserting) {
      context.missing(_userIdMeta);
    }
    if (data.containsKey('measured_at')) {
      context.handle(
          _measuredAtMeta,
          measuredAt.isAcceptableOrUnknown(
              data['measured_at']!, _measuredAtMeta));
    } else if (isInserting) {
      context.missing(_measuredAtMeta);
    }
    if (data.containsKey('value')) {
      context.handle(
          _valueMeta, value.isAcceptableOrUnknown(data['value']!, _valueMeta));
    } else if (isInserting) {
      context.missing(_valueMeta);
    }
    if (data.containsKey('note')) {
      context.handle(
          _noteMeta, note.isAcceptableOrUnknown(data['note']!, _noteMeta));
    }
    if (data.containsKey('idempotency_key')) {
      context.handle(
          _idempotencyKeyMeta,
          idempotencyKey.isAcceptableOrUnknown(
              data['idempotency_key']!, _idempotencyKeyMeta));
    } else if (isInserting) {
      context.missing(_idempotencyKeyMeta);
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  WeightRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return WeightRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      userId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}user_id'])!,
      measuredAt: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}measured_at'])!,
      value: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}value'])!,
      note: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}note']),
      idempotencyKey: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}idempotency_key'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $WeightTableTable createAlias(String alias) {
    return $WeightTableTable(attachedDatabase, alias);
  }
}

class WeightRow extends DataClass implements Insertable<WeightRow> {
  final int localId;
  final int? serverId;
  final int userId;
  final DateTime measuredAt;
  final double value;
  final String? note;
  final String idempotencyKey;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const WeightRow(
      {required this.localId,
      this.serverId,
      required this.userId,
      required this.measuredAt,
      required this.value,
      this.note,
      required this.idempotencyKey,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['user_id'] = Variable<int>(userId);
    map['measured_at'] = Variable<DateTime>(measuredAt);
    map['value'] = Variable<double>(value);
    if (!nullToAbsent || note != null) {
      map['note'] = Variable<String>(note);
    }
    map['idempotency_key'] = Variable<String>(idempotencyKey);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  WeightTableCompanion toCompanion(bool nullToAbsent) {
    return WeightTableCompanion(
      localId: Value(localId),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      userId: Value(userId),
      measuredAt: Value(measuredAt),
      value: Value(value),
      note: note == null && nullToAbsent ? const Value.absent() : Value(note),
      idempotencyKey: Value(idempotencyKey),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory WeightRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return WeightRow(
      localId: serializer.fromJson<int>(json['localId']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      userId: serializer.fromJson<int>(json['userId']),
      measuredAt: serializer.fromJson<DateTime>(json['measuredAt']),
      value: serializer.fromJson<double>(json['value']),
      note: serializer.fromJson<String?>(json['note']),
      idempotencyKey: serializer.fromJson<String>(json['idempotencyKey']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'serverId': serializer.toJson<int?>(serverId),
      'userId': serializer.toJson<int>(userId),
      'measuredAt': serializer.toJson<DateTime>(measuredAt),
      'value': serializer.toJson<double>(value),
      'note': serializer.toJson<String?>(note),
      'idempotencyKey': serializer.toJson<String>(idempotencyKey),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  WeightRow copyWith(
          {int? localId,
          Value<int?> serverId = const Value.absent(),
          int? userId,
          DateTime? measuredAt,
          double? value,
          Value<String?> note = const Value.absent(),
          String? idempotencyKey,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      WeightRow(
        localId: localId ?? this.localId,
        serverId: serverId.present ? serverId.value : this.serverId,
        userId: userId ?? this.userId,
        measuredAt: measuredAt ?? this.measuredAt,
        value: value ?? this.value,
        note: note.present ? note.value : this.note,
        idempotencyKey: idempotencyKey ?? this.idempotencyKey,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  WeightRow copyWithCompanion(WeightTableCompanion data) {
    return WeightRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      userId: data.userId.present ? data.userId.value : this.userId,
      measuredAt:
          data.measuredAt.present ? data.measuredAt.value : this.measuredAt,
      value: data.value.present ? data.value.value : this.value,
      note: data.note.present ? data.note.value : this.note,
      idempotencyKey: data.idempotencyKey.present
          ? data.idempotencyKey.value
          : this.idempotencyKey,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('WeightRow(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('measuredAt: $measuredAt, ')
          ..write('value: $value, ')
          ..write('note: $note, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(localId, serverId, userId, measuredAt, value,
      note, idempotencyKey, syncStatus, createdAtLocal, updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is WeightRow &&
          other.localId == this.localId &&
          other.serverId == this.serverId &&
          other.userId == this.userId &&
          other.measuredAt == this.measuredAt &&
          other.value == this.value &&
          other.note == this.note &&
          other.idempotencyKey == this.idempotencyKey &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class WeightTableCompanion extends UpdateCompanion<WeightRow> {
  final Value<int> localId;
  final Value<int?> serverId;
  final Value<int> userId;
  final Value<DateTime> measuredAt;
  final Value<double> value;
  final Value<String?> note;
  final Value<String> idempotencyKey;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const WeightTableCompanion({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.userId = const Value.absent(),
    this.measuredAt = const Value.absent(),
    this.value = const Value.absent(),
    this.note = const Value.absent(),
    this.idempotencyKey = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  WeightTableCompanion.insert({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    required int userId,
    required DateTime measuredAt,
    required double value,
    this.note = const Value.absent(),
    required String idempotencyKey,
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : userId = Value(userId),
        measuredAt = Value(measuredAt),
        value = Value(value),
        idempotencyKey = Value(idempotencyKey),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<WeightRow> custom({
    Expression<int>? localId,
    Expression<int>? serverId,
    Expression<int>? userId,
    Expression<DateTime>? measuredAt,
    Expression<double>? value,
    Expression<String>? note,
    Expression<String>? idempotencyKey,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (serverId != null) 'server_id': serverId,
      if (userId != null) 'user_id': userId,
      if (measuredAt != null) 'measured_at': measuredAt,
      if (value != null) 'value': value,
      if (note != null) 'note': note,
      if (idempotencyKey != null) 'idempotency_key': idempotencyKey,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  WeightTableCompanion copyWith(
      {Value<int>? localId,
      Value<int?>? serverId,
      Value<int>? userId,
      Value<DateTime>? measuredAt,
      Value<double>? value,
      Value<String?>? note,
      Value<String>? idempotencyKey,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return WeightTableCompanion(
      localId: localId ?? this.localId,
      serverId: serverId ?? this.serverId,
      userId: userId ?? this.userId,
      measuredAt: measuredAt ?? this.measuredAt,
      value: value ?? this.value,
      note: note ?? this.note,
      idempotencyKey: idempotencyKey ?? this.idempotencyKey,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (userId.present) {
      map['user_id'] = Variable<int>(userId.value);
    }
    if (measuredAt.present) {
      map['measured_at'] = Variable<DateTime>(measuredAt.value);
    }
    if (value.present) {
      map['value'] = Variable<double>(value.value);
    }
    if (note.present) {
      map['note'] = Variable<String>(note.value);
    }
    if (idempotencyKey.present) {
      map['idempotency_key'] = Variable<String>(idempotencyKey.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('WeightTableCompanion(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('userId: $userId, ')
          ..write('measuredAt: $measuredAt, ')
          ..write('value: $value, ')
          ..write('note: $note, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

class $PublicFoodsCacheTableTable extends PublicFoodsCacheTable
    with TableInfo<$PublicFoodsCacheTableTable, PublicFoodCacheRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $PublicFoodsCacheTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _barcodeMeta =
      const VerificationMeta('barcode');
  @override
  late final GeneratedColumn<String> barcode = GeneratedColumn<String>(
      'barcode', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _nameMeta = const VerificationMeta('name');
  @override
  late final GeneratedColumn<String> name = GeneratedColumn<String>(
      'name', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _nameCzMeta = const VerificationMeta('nameCz');
  @override
  late final GeneratedColumn<String> nameCz = GeneratedColumn<String>(
      'name_cz', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _brandMeta = const VerificationMeta('brand');
  @override
  late final GeneratedColumn<String> brand = GeneratedColumn<String>(
      'brand', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _carbsPer100gMeta =
      const VerificationMeta('carbsPer100g');
  @override
  late final GeneratedColumn<double> carbsPer100g = GeneratedColumn<double>(
      'carbs_per100g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _fatPer100gMeta =
      const VerificationMeta('fatPer100g');
  @override
  late final GeneratedColumn<double> fatPer100g = GeneratedColumn<double>(
      'fat_per100g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _proteinPer100gMeta =
      const VerificationMeta('proteinPer100g');
  @override
  late final GeneratedColumn<double> proteinPer100g = GeneratedColumn<double>(
      'protein_per100g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _energyKcalPer100gMeta =
      const VerificationMeta('energyKcalPer100g');
  @override
  late final GeneratedColumn<double> energyKcalPer100g =
      GeneratedColumn<double>('energy_kcal_per100g', aliasedName, true,
          type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _servingSizeGMeta =
      const VerificationMeta('servingSizeG');
  @override
  late final GeneratedColumn<double> servingSizeG = GeneratedColumn<double>(
      'serving_size_g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  static const VerificationMeta _servingDescriptionMeta =
      const VerificationMeta('servingDescription');
  @override
  late final GeneratedColumn<String> servingDescription =
      GeneratedColumn<String>('serving_description', aliasedName, true,
          type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _sourceMeta = const VerificationMeta('source');
  @override
  late final GeneratedColumn<String> source = GeneratedColumn<String>(
      'source', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _confidenceMeta =
      const VerificationMeta('confidence');
  @override
  late final GeneratedColumn<String> confidence = GeneratedColumn<String>(
      'confidence', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('C'));
  static const VerificationMeta _categoryMeta =
      const VerificationMeta('category');
  @override
  late final GeneratedColumn<String> category = GeneratedColumn<String>(
      'category', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _cachedAtMeta =
      const VerificationMeta('cachedAt');
  @override
  late final GeneratedColumn<DateTime> cachedAt = GeneratedColumn<DateTime>(
      'cached_at', aliasedName, false,
      type: DriftSqlType.dateTime,
      requiredDuringInsert: false,
      defaultValue: currentDateAndTime);
  static const VerificationMeta _fiberPer100gMeta =
      const VerificationMeta('fiberPer100g');
  @override
  late final GeneratedColumn<double> fiberPer100g = GeneratedColumn<double>(
      'fiber_per100g', aliasedName, true,
      type: DriftSqlType.double, requiredDuringInsert: false);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        serverId,
        barcode,
        name,
        nameCz,
        brand,
        carbsPer100g,
        fatPer100g,
        proteinPer100g,
        energyKcalPer100g,
        servingSizeG,
        servingDescription,
        source,
        confidence,
        category,
        cachedAt,
        fiberPer100g
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'public_foods_cache';
  @override
  VerificationContext validateIntegrity(Insertable<PublicFoodCacheRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('barcode')) {
      context.handle(_barcodeMeta,
          barcode.isAcceptableOrUnknown(data['barcode']!, _barcodeMeta));
    }
    if (data.containsKey('name')) {
      context.handle(
          _nameMeta, name.isAcceptableOrUnknown(data['name']!, _nameMeta));
    } else if (isInserting) {
      context.missing(_nameMeta);
    }
    if (data.containsKey('name_cz')) {
      context.handle(_nameCzMeta,
          nameCz.isAcceptableOrUnknown(data['name_cz']!, _nameCzMeta));
    }
    if (data.containsKey('brand')) {
      context.handle(
          _brandMeta, brand.isAcceptableOrUnknown(data['brand']!, _brandMeta));
    }
    if (data.containsKey('carbs_per100g')) {
      context.handle(
          _carbsPer100gMeta,
          carbsPer100g.isAcceptableOrUnknown(
              data['carbs_per100g']!, _carbsPer100gMeta));
    }
    if (data.containsKey('fat_per100g')) {
      context.handle(
          _fatPer100gMeta,
          fatPer100g.isAcceptableOrUnknown(
              data['fat_per100g']!, _fatPer100gMeta));
    }
    if (data.containsKey('protein_per100g')) {
      context.handle(
          _proteinPer100gMeta,
          proteinPer100g.isAcceptableOrUnknown(
              data['protein_per100g']!, _proteinPer100gMeta));
    }
    if (data.containsKey('energy_kcal_per100g')) {
      context.handle(
          _energyKcalPer100gMeta,
          energyKcalPer100g.isAcceptableOrUnknown(
              data['energy_kcal_per100g']!, _energyKcalPer100gMeta));
    }
    if (data.containsKey('serving_size_g')) {
      context.handle(
          _servingSizeGMeta,
          servingSizeG.isAcceptableOrUnknown(
              data['serving_size_g']!, _servingSizeGMeta));
    }
    if (data.containsKey('serving_description')) {
      context.handle(
          _servingDescriptionMeta,
          servingDescription.isAcceptableOrUnknown(
              data['serving_description']!, _servingDescriptionMeta));
    }
    if (data.containsKey('source')) {
      context.handle(_sourceMeta,
          source.isAcceptableOrUnknown(data['source']!, _sourceMeta));
    } else if (isInserting) {
      context.missing(_sourceMeta);
    }
    if (data.containsKey('confidence')) {
      context.handle(
          _confidenceMeta,
          confidence.isAcceptableOrUnknown(
              data['confidence']!, _confidenceMeta));
    }
    if (data.containsKey('category')) {
      context.handle(_categoryMeta,
          category.isAcceptableOrUnknown(data['category']!, _categoryMeta));
    }
    if (data.containsKey('cached_at')) {
      context.handle(_cachedAtMeta,
          cachedAt.isAcceptableOrUnknown(data['cached_at']!, _cachedAtMeta));
    }
    if (data.containsKey('fiber_per100g')) {
      context.handle(
          _fiberPer100gMeta, fiberPer100g.isAcceptableOrUnknown(data['fiber_per100g']!, _fiberPer100gMeta));
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  PublicFoodCacheRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return PublicFoodCacheRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      barcode: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}barcode']),
      name: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}name'])!,
      nameCz: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}name_cz']),
      brand: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}brand']),
      carbsPer100g: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}carbs_per100g']),
      fatPer100g: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}fat_per100g']),
      proteinPer100g: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}protein_per100g']),
      energyKcalPer100g: attachedDatabase.typeMapping.read(
          DriftSqlType.double, data['${effectivePrefix}energy_kcal_per100g']),
      servingSizeG: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}serving_size_g']),
      servingDescription: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}serving_description']),
      source: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}source'])!,
      confidence: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}confidence'])!,
      category: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}category']),
      cachedAt: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}cached_at'])!,
      fiberPer100g: attachedDatabase.typeMapping
          .read(DriftSqlType.double, data['${effectivePrefix}fiber_per100g']),
    );
  }

  @override
  $PublicFoodsCacheTableTable createAlias(String alias) {
    return $PublicFoodsCacheTableTable(attachedDatabase, alias);
  }
}

class PublicFoodCacheRow extends DataClass
    implements Insertable<PublicFoodCacheRow> {
  final int localId;
  final int? serverId;
  final String? barcode;
  final String name;
  final String? nameCz;
  final String? brand;
  final double? carbsPer100g;
  final double? fatPer100g;
  final double? proteinPer100g;
  final double? energyKcalPer100g;
  final double? servingSizeG;
  final String? servingDescription;
  final String source;
  final String confidence;
  final String? category;
  final DateTime cachedAt;
  final double? fiberPer100g;
  const PublicFoodCacheRow(
      {required this.localId,
      this.serverId,
      this.barcode,
      required this.name,
      this.nameCz,
      this.brand,
      this.carbsPer100g,
      this.fatPer100g,
      this.proteinPer100g,
      this.energyKcalPer100g,
      this.servingSizeG,
      this.servingDescription,
      required this.source,
      required this.confidence,
      this.category,
      required this.cachedAt,
      this.fiberPer100g});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    if (!nullToAbsent || barcode != null) {
      map['barcode'] = Variable<String>(barcode);
    }
    map['name'] = Variable<String>(name);
    if (!nullToAbsent || nameCz != null) {
      map['name_cz'] = Variable<String>(nameCz);
    }
    if (!nullToAbsent || brand != null) {
      map['brand'] = Variable<String>(brand);
    }
    if (!nullToAbsent || carbsPer100g != null) {
      map['carbs_per100g'] = Variable<double>(carbsPer100g);
    }
    if (!nullToAbsent || fatPer100g != null) {
      map['fat_per100g'] = Variable<double>(fatPer100g);
    }
    if (!nullToAbsent || proteinPer100g != null) {
      map['protein_per100g'] = Variable<double>(proteinPer100g);
    }
    if (!nullToAbsent || energyKcalPer100g != null) {
      map['energy_kcal_per100g'] = Variable<double>(energyKcalPer100g);
    }
    if (!nullToAbsent || servingSizeG != null) {
      map['serving_size_g'] = Variable<double>(servingSizeG);
    }
    if (!nullToAbsent || servingDescription != null) {
      map['serving_description'] = Variable<String>(servingDescription);
    }
    map['source'] = Variable<String>(source);
    map['confidence'] = Variable<String>(confidence);
    if (!nullToAbsent || category != null) {
      map['category'] = Variable<String>(category);
    }
    map['cached_at'] = Variable<DateTime>(cachedAt);
    if (!nullToAbsent || fiberPer100g != null) {
      map['fiber_per100g'] = Variable<double>(fiberPer100g);
    }
    return map;
  }

  PublicFoodsCacheTableCompanion toCompanion(bool nullToAbsent) {
    return PublicFoodsCacheTableCompanion(
      localId: Value(localId),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      barcode: barcode == null && nullToAbsent
          ? const Value.absent()
          : Value(barcode),
      name: Value(name),
      nameCz:
          nameCz == null && nullToAbsent ? const Value.absent() : Value(nameCz),
      brand:
          brand == null && nullToAbsent ? const Value.absent() : Value(brand),
      carbsPer100g: carbsPer100g == null && nullToAbsent
          ? const Value.absent()
          : Value(carbsPer100g),
      fatPer100g: fatPer100g == null && nullToAbsent
          ? const Value.absent()
          : Value(fatPer100g),
      proteinPer100g: proteinPer100g == null && nullToAbsent
          ? const Value.absent()
          : Value(proteinPer100g),
      energyKcalPer100g: energyKcalPer100g == null && nullToAbsent
          ? const Value.absent()
          : Value(energyKcalPer100g),
      servingSizeG: servingSizeG == null && nullToAbsent
          ? const Value.absent()
          : Value(servingSizeG),
      servingDescription: servingDescription == null && nullToAbsent
          ? const Value.absent()
          : Value(servingDescription),
      source: Value(source),
      confidence: Value(confidence),
      category: category == null && nullToAbsent
          ? const Value.absent()
          : Value(category),
      cachedAt: Value(cachedAt),
      fiberPer100g: fiberPer100g == null && nullToAbsent
          ? const Value.absent()
          : Value(fiberPer100g),
    );
  }

  factory PublicFoodCacheRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return PublicFoodCacheRow(
      localId: serializer.fromJson<int>(json['localId']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      barcode: serializer.fromJson<String?>(json['barcode']),
      name: serializer.fromJson<String>(json['name']),
      nameCz: serializer.fromJson<String?>(json['nameCz']),
      brand: serializer.fromJson<String?>(json['brand']),
      carbsPer100g: serializer.fromJson<double?>(json['carbsPer100g']),
      fatPer100g: serializer.fromJson<double?>(json['fatPer100g']),
      proteinPer100g: serializer.fromJson<double?>(json['proteinPer100g']),
      energyKcalPer100g:
          serializer.fromJson<double?>(json['energyKcalPer100g']),
      servingSizeG: serializer.fromJson<double?>(json['servingSizeG']),
      servingDescription:
          serializer.fromJson<String?>(json['servingDescription']),
      source: serializer.fromJson<String>(json['source']),
      confidence: serializer.fromJson<String>(json['confidence']),
      category: serializer.fromJson<String?>(json['category']),
      cachedAt: serializer.fromJson<DateTime>(json['cachedAt']),
      fiberPer100g: serializer.fromJson<double?>(json['fiberPer100g']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'serverId': serializer.toJson<int?>(serverId),
      'barcode': serializer.toJson<String?>(barcode),
      'name': serializer.toJson<String>(name),
      'nameCz': serializer.toJson<String?>(nameCz),
      'brand': serializer.toJson<String?>(brand),
      'carbsPer100g': serializer.toJson<double?>(carbsPer100g),
      'fatPer100g': serializer.toJson<double?>(fatPer100g),
      'proteinPer100g': serializer.toJson<double?>(proteinPer100g),
      'energyKcalPer100g': serializer.toJson<double?>(energyKcalPer100g),
      'servingSizeG': serializer.toJson<double?>(servingSizeG),
      'servingDescription': serializer.toJson<String?>(servingDescription),
      'source': serializer.toJson<String>(source),
      'confidence': serializer.toJson<String>(confidence),
      'category': serializer.toJson<String?>(category),
      'cachedAt': serializer.toJson<DateTime>(cachedAt),
      'fiberPer100g': serializer.toJson<double?>(fiberPer100g),
    };
  }

  PublicFoodCacheRow copyWith(
          {int? localId,
          Value<int?> serverId = const Value.absent(),
          Value<String?> barcode = const Value.absent(),
          String? name,
          Value<String?> nameCz = const Value.absent(),
          Value<String?> brand = const Value.absent(),
          Value<double?> carbsPer100g = const Value.absent(),
          Value<double?> fatPer100g = const Value.absent(),
          Value<double?> proteinPer100g = const Value.absent(),
          Value<double?> energyKcalPer100g = const Value.absent(),
          Value<double?> servingSizeG = const Value.absent(),
          Value<String?> servingDescription = const Value.absent(),
          String? source,
          String? confidence,
          Value<String?> category = const Value.absent(),
          DateTime? cachedAt,
          Value<double?> fiberPer100g = const Value.absent()}) =>
      PublicFoodCacheRow(
        localId: localId ?? this.localId,
        serverId: serverId.present ? serverId.value : this.serverId,
        barcode: barcode.present ? barcode.value : this.barcode,
        name: name ?? this.name,
        nameCz: nameCz.present ? nameCz.value : this.nameCz,
        brand: brand.present ? brand.value : this.brand,
        carbsPer100g:
            carbsPer100g.present ? carbsPer100g.value : this.carbsPer100g,
        fatPer100g: fatPer100g.present ? fatPer100g.value : this.fatPer100g,
        proteinPer100g:
            proteinPer100g.present ? proteinPer100g.value : this.proteinPer100g,
        energyKcalPer100g: energyKcalPer100g.present
            ? energyKcalPer100g.value
            : this.energyKcalPer100g,
        servingSizeG:
            servingSizeG.present ? servingSizeG.value : this.servingSizeG,
        servingDescription: servingDescription.present
            ? servingDescription.value
            : this.servingDescription,
        source: source ?? this.source,
        confidence: confidence ?? this.confidence,
        category: category.present ? category.value : this.category,
        cachedAt: cachedAt ?? this.cachedAt,
        fiberPer100g: fiberPer100g.present ? fiberPer100g.value : this.fiberPer100g,
      );
  PublicFoodCacheRow copyWithCompanion(PublicFoodsCacheTableCompanion data) {
    return PublicFoodCacheRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      barcode: data.barcode.present ? data.barcode.value : this.barcode,
      name: data.name.present ? data.name.value : this.name,
      nameCz: data.nameCz.present ? data.nameCz.value : this.nameCz,
      brand: data.brand.present ? data.brand.value : this.brand,
      carbsPer100g: data.carbsPer100g.present
          ? data.carbsPer100g.value
          : this.carbsPer100g,
      fatPer100g:
          data.fatPer100g.present ? data.fatPer100g.value : this.fatPer100g,
      proteinPer100g: data.proteinPer100g.present
          ? data.proteinPer100g.value
          : this.proteinPer100g,
      energyKcalPer100g: data.energyKcalPer100g.present
          ? data.energyKcalPer100g.value
          : this.energyKcalPer100g,
      servingSizeG: data.servingSizeG.present
          ? data.servingSizeG.value
          : this.servingSizeG,
      servingDescription: data.servingDescription.present
          ? data.servingDescription.value
          : this.servingDescription,
      source: data.source.present ? data.source.value : this.source,
      confidence:
          data.confidence.present ? data.confidence.value : this.confidence,
      category: data.category.present ? data.category.value : this.category,
      cachedAt: data.cachedAt.present ? data.cachedAt.value : this.cachedAt,
      fiberPer100g: data.fiberPer100g.present ? data.fiberPer100g.value : this.fiberPer100g,
    );
  }

  @override
  String toString() {
    return (StringBuffer('PublicFoodCacheRow(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('barcode: $barcode, ')
          ..write('name: $name, ')
          ..write('nameCz: $nameCz, ')
          ..write('brand: $brand, ')
          ..write('carbsPer100g: $carbsPer100g, ')
          ..write('fatPer100g: $fatPer100g, ')
          ..write('proteinPer100g: $proteinPer100g, ')
          ..write('energyKcalPer100g: $energyKcalPer100g, ')
          ..write('servingSizeG: $servingSizeG, ')
          ..write('servingDescription: $servingDescription, ')
          ..write('source: $source, ')
          ..write('confidence: $confidence, ')
          ..write('category: $category, ')
          ..write('cachedAt: $cachedAt, ')
          ..write('fiberPer100g: $fiberPer100g')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
      localId,
      serverId,
      barcode,
      name,
      nameCz,
      brand,
      carbsPer100g,
      fatPer100g,
      proteinPer100g,
      energyKcalPer100g,
      servingSizeG,
      servingDescription,
      source,
      confidence,
      category,
      cachedAt,
      fiberPer100g);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is PublicFoodCacheRow &&
          other.localId == this.localId &&
          other.serverId == this.serverId &&
          other.barcode == this.barcode &&
          other.name == this.name &&
          other.nameCz == this.nameCz &&
          other.brand == this.brand &&
          other.carbsPer100g == this.carbsPer100g &&
          other.fatPer100g == this.fatPer100g &&
          other.proteinPer100g == this.proteinPer100g &&
          other.energyKcalPer100g == this.energyKcalPer100g &&
          other.servingSizeG == this.servingSizeG &&
          other.servingDescription == this.servingDescription &&
          other.source == this.source &&
          other.confidence == this.confidence &&
          other.category == this.category &&
          other.cachedAt == this.cachedAt &&
          other.fiberPer100g == this.fiberPer100g);
}

class PublicFoodsCacheTableCompanion
    extends UpdateCompanion<PublicFoodCacheRow> {
  final Value<int> localId;
  final Value<int?> serverId;
  final Value<String?> barcode;
  final Value<String> name;
  final Value<String?> nameCz;
  final Value<String?> brand;
  final Value<double?> carbsPer100g;
  final Value<double?> fatPer100g;
  final Value<double?> proteinPer100g;
  final Value<double?> energyKcalPer100g;
  final Value<double?> servingSizeG;
  final Value<String?> servingDescription;
  final Value<String> source;
  final Value<String> confidence;
  final Value<String?> category;
  final Value<DateTime> cachedAt;
  final Value<double?> fiberPer100g;
  const PublicFoodsCacheTableCompanion({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.barcode = const Value.absent(),
    this.name = const Value.absent(),
    this.nameCz = const Value.absent(),
    this.brand = const Value.absent(),
    this.carbsPer100g = const Value.absent(),
    this.fatPer100g = const Value.absent(),
    this.proteinPer100g = const Value.absent(),
    this.energyKcalPer100g = const Value.absent(),
    this.servingSizeG = const Value.absent(),
    this.servingDescription = const Value.absent(),
    this.source = const Value.absent(),
    this.confidence = const Value.absent(),
    this.category = const Value.absent(),
    this.cachedAt = const Value.absent(),
    this.fiberPer100g = const Value.absent(),
  });
  PublicFoodsCacheTableCompanion.insert({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.barcode = const Value.absent(),
    required String name,
    this.nameCz = const Value.absent(),
    this.brand = const Value.absent(),
    this.carbsPer100g = const Value.absent(),
    this.fatPer100g = const Value.absent(),
    this.proteinPer100g = const Value.absent(),
    this.energyKcalPer100g = const Value.absent(),
    this.servingSizeG = const Value.absent(),
    this.servingDescription = const Value.absent(),
    required String source,
    this.confidence = const Value.absent(),
    this.category = const Value.absent(),
    this.cachedAt = const Value.absent(),
    this.fiberPer100g = const Value.absent(),
  })  : name = Value(name),
        source = Value(source);
  static Insertable<PublicFoodCacheRow> custom({
    Expression<int>? localId,
    Expression<int>? serverId,
    Expression<String>? barcode,
    Expression<String>? name,
    Expression<String>? nameCz,
    Expression<String>? brand,
    Expression<double>? carbsPer100g,
    Expression<double>? fatPer100g,
    Expression<double>? proteinPer100g,
    Expression<double>? energyKcalPer100g,
    Expression<double>? servingSizeG,
    Expression<String>? servingDescription,
    Expression<String>? source,
    Expression<String>? confidence,
    Expression<String>? category,
    Expression<DateTime>? cachedAt,
    Expression<double>? fiberPer100g,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (serverId != null) 'server_id': serverId,
      if (barcode != null) 'barcode': barcode,
      if (name != null) 'name': name,
      if (nameCz != null) 'name_cz': nameCz,
      if (brand != null) 'brand': brand,
      if (carbsPer100g != null) 'carbs_per100g': carbsPer100g,
      if (fatPer100g != null) 'fat_per100g': fatPer100g,
      if (proteinPer100g != null) 'protein_per100g': proteinPer100g,
      if (energyKcalPer100g != null) 'energy_kcal_per100g': energyKcalPer100g,
      if (servingSizeG != null) 'serving_size_g': servingSizeG,
      if (servingDescription != null) 'serving_description': servingDescription,
      if (source != null) 'source': source,
      if (confidence != null) 'confidence': confidence,
      if (category != null) 'category': category,
      if (cachedAt != null) 'cached_at': cachedAt,
      if (fiberPer100g != null) 'fiber_per100g': fiberPer100g,
    });
  }

  PublicFoodsCacheTableCompanion copyWith(
      {Value<int>? localId,
      Value<int?>? serverId,
      Value<String?>? barcode,
      Value<String>? name,
      Value<String?>? nameCz,
      Value<String?>? brand,
      Value<double?>? carbsPer100g,
      Value<double?>? fatPer100g,
      Value<double?>? proteinPer100g,
      Value<double?>? energyKcalPer100g,
      Value<double?>? servingSizeG,
      Value<String?>? servingDescription,
      Value<String>? source,
      Value<String>? confidence,
      Value<String?>? category,
      Value<DateTime>? cachedAt,
      Value<double?>? fiberPer100g}) {
    return PublicFoodsCacheTableCompanion(
      localId: localId ?? this.localId,
      serverId: serverId ?? this.serverId,
      barcode: barcode ?? this.barcode,
      name: name ?? this.name,
      nameCz: nameCz ?? this.nameCz,
      brand: brand ?? this.brand,
      carbsPer100g: carbsPer100g ?? this.carbsPer100g,
      fatPer100g: fatPer100g ?? this.fatPer100g,
      proteinPer100g: proteinPer100g ?? this.proteinPer100g,
      energyKcalPer100g: energyKcalPer100g ?? this.energyKcalPer100g,
      servingSizeG: servingSizeG ?? this.servingSizeG,
      servingDescription: servingDescription ?? this.servingDescription,
      source: source ?? this.source,
      confidence: confidence ?? this.confidence,
      category: category ?? this.category,
      cachedAt: cachedAt ?? this.cachedAt,
      fiberPer100g: fiberPer100g ?? this.fiberPer100g,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (barcode.present) {
      map['barcode'] = Variable<String>(barcode.value);
    }
    if (name.present) {
      map['name'] = Variable<String>(name.value);
    }
    if (nameCz.present) {
      map['name_cz'] = Variable<String>(nameCz.value);
    }
    if (brand.present) {
      map['brand'] = Variable<String>(brand.value);
    }
    if (carbsPer100g.present) {
      map['carbs_per100g'] = Variable<double>(carbsPer100g.value);
    }
    if (fatPer100g.present) {
      map['fat_per100g'] = Variable<double>(fatPer100g.value);
    }
    if (proteinPer100g.present) {
      map['protein_per100g'] = Variable<double>(proteinPer100g.value);
    }
    if (energyKcalPer100g.present) {
      map['energy_kcal_per100g'] = Variable<double>(energyKcalPer100g.value);
    }
    if (servingSizeG.present) {
      map['serving_size_g'] = Variable<double>(servingSizeG.value);
    }
    if (servingDescription.present) {
      map['serving_description'] = Variable<String>(servingDescription.value);
    }
    if (source.present) {
      map['source'] = Variable<String>(source.value);
    }
    if (confidence.present) {
      map['confidence'] = Variable<String>(confidence.value);
    }
    if (category.present) {
      map['category'] = Variable<String>(category.value);
    }
    if (cachedAt.present) {
      map['cached_at'] = Variable<DateTime>(cachedAt.value);
    }
    if (fiberPer100g.present) {
      map['fiber_per100g'] = Variable<double>(fiberPer100g.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('PublicFoodsCacheTableCompanion(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('barcode: $barcode, ')
          ..write('name: $name, ')
          ..write('nameCz: $nameCz, ')
          ..write('brand: $brand, ')
          ..write('carbsPer100g: $carbsPer100g, ')
          ..write('fatPer100g: $fatPer100g, ')
          ..write('proteinPer100g: $proteinPer100g, ')
          ..write('energyKcalPer100g: $energyKcalPer100g, ')
          ..write('servingSizeG: $servingSizeG, ')
          ..write('servingDescription: $servingDescription, ')
          ..write('source: $source, ')
          ..write('confidence: $confidence, ')
          ..write('category: $category, ')
          ..write('cachedAt: $cachedAt, ')
          ..write('fiberPer100g: $fiberPer100g')
          ..write(')'))
        .toString();
  }
}

class $AppEventLogsTableTable extends AppEventLogsTable
    with TableInfo<$AppEventLogsTableTable, AppEventLogRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $AppEventLogsTableTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _localIdMeta =
      const VerificationMeta('localId');
  @override
  late final GeneratedColumn<int> localId = GeneratedColumn<int>(
      'local_id', aliasedName, false,
      hasAutoIncrement: true,
      type: DriftSqlType.int,
      requiredDuringInsert: false,
      defaultConstraints:
          GeneratedColumn.constraintIsAlways('PRIMARY KEY AUTOINCREMENT'));
  static const VerificationMeta _serverIdMeta =
      const VerificationMeta('serverId');
  @override
  late final GeneratedColumn<int> serverId = GeneratedColumn<int>(
      'server_id', aliasedName, true,
      type: DriftSqlType.int, requiredDuringInsert: false);
  static const VerificationMeta _eventTypeMeta =
      const VerificationMeta('eventType');
  @override
  late final GeneratedColumn<String> eventType = GeneratedColumn<String>(
      'event_type', aliasedName, false,
      additionalChecks:
          GeneratedColumn.checkTextLength(minTextLength: 1, maxTextLength: 60),
      type: DriftSqlType.string,
      requiredDuringInsert: true);
  static const VerificationMeta _eventTsMeta =
      const VerificationMeta('eventTs');
  @override
  late final GeneratedColumn<DateTime> eventTs = GeneratedColumn<DateTime>(
      'event_ts', aliasedName, false,
      type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _payloadMeta =
      const VerificationMeta('payload');
  @override
  late final GeneratedColumn<String> payload = GeneratedColumn<String>(
      'payload', aliasedName, true,
      type: DriftSqlType.string, requiredDuringInsert: false);
  static const VerificationMeta _idempotencyKeyMeta =
      const VerificationMeta('idempotencyKey');
  @override
  late final GeneratedColumn<String> idempotencyKey = GeneratedColumn<String>(
      'idempotency_key', aliasedName, false,
      type: DriftSqlType.string, requiredDuringInsert: true);
  static const VerificationMeta _syncStatusMeta =
      const VerificationMeta('syncStatus');
  @override
  late final GeneratedColumn<String> syncStatus = GeneratedColumn<String>(
      'sync_status', aliasedName, false,
      type: DriftSqlType.string,
      requiredDuringInsert: false,
      defaultValue: const Constant('pending'));
  static const VerificationMeta _createdAtLocalMeta =
      const VerificationMeta('createdAtLocal');
  @override
  late final GeneratedColumn<DateTime> createdAtLocal =
      GeneratedColumn<DateTime>('created_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  static const VerificationMeta _updatedAtLocalMeta =
      const VerificationMeta('updatedAtLocal');
  @override
  late final GeneratedColumn<DateTime> updatedAtLocal =
      GeneratedColumn<DateTime>('updated_at_local', aliasedName, false,
          type: DriftSqlType.dateTime, requiredDuringInsert: true);
  @override
  List<GeneratedColumn> get $columns => [
        localId,
        serverId,
        eventType,
        eventTs,
        payload,
        idempotencyKey,
        syncStatus,
        createdAtLocal,
        updatedAtLocal
      ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'app_event_logs';
  @override
  VerificationContext validateIntegrity(Insertable<AppEventLogRow> instance,
      {bool isInserting = false}) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('local_id')) {
      context.handle(_localIdMeta,
          localId.isAcceptableOrUnknown(data['local_id']!, _localIdMeta));
    }
    if (data.containsKey('server_id')) {
      context.handle(_serverIdMeta,
          serverId.isAcceptableOrUnknown(data['server_id']!, _serverIdMeta));
    }
    if (data.containsKey('event_type')) {
      context.handle(_eventTypeMeta,
          eventType.isAcceptableOrUnknown(data['event_type']!, _eventTypeMeta));
    } else if (isInserting) {
      context.missing(_eventTypeMeta);
    }
    if (data.containsKey('event_ts')) {
      context.handle(_eventTsMeta,
          eventTs.isAcceptableOrUnknown(data['event_ts']!, _eventTsMeta));
    } else if (isInserting) {
      context.missing(_eventTsMeta);
    }
    if (data.containsKey('payload')) {
      context.handle(_payloadMeta,
          payload.isAcceptableOrUnknown(data['payload']!, _payloadMeta));
    }
    if (data.containsKey('idempotency_key')) {
      context.handle(
          _idempotencyKeyMeta,
          idempotencyKey.isAcceptableOrUnknown(
              data['idempotency_key']!, _idempotencyKeyMeta));
    } else if (isInserting) {
      context.missing(_idempotencyKeyMeta);
    }
    if (data.containsKey('sync_status')) {
      context.handle(
          _syncStatusMeta,
          syncStatus.isAcceptableOrUnknown(
              data['sync_status']!, _syncStatusMeta));
    }
    if (data.containsKey('created_at_local')) {
      context.handle(
          _createdAtLocalMeta,
          createdAtLocal.isAcceptableOrUnknown(
              data['created_at_local']!, _createdAtLocalMeta));
    } else if (isInserting) {
      context.missing(_createdAtLocalMeta);
    }
    if (data.containsKey('updated_at_local')) {
      context.handle(
          _updatedAtLocalMeta,
          updatedAtLocal.isAcceptableOrUnknown(
              data['updated_at_local']!, _updatedAtLocalMeta));
    } else if (isInserting) {
      context.missing(_updatedAtLocalMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {localId};
  @override
  AppEventLogRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return AppEventLogRow(
      localId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}local_id'])!,
      serverId: attachedDatabase.typeMapping
          .read(DriftSqlType.int, data['${effectivePrefix}server_id']),
      eventType: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}event_type'])!,
      eventTs: attachedDatabase.typeMapping
          .read(DriftSqlType.dateTime, data['${effectivePrefix}event_ts'])!,
      payload: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}payload']),
      idempotencyKey: attachedDatabase.typeMapping.read(
          DriftSqlType.string, data['${effectivePrefix}idempotency_key'])!,
      syncStatus: attachedDatabase.typeMapping
          .read(DriftSqlType.string, data['${effectivePrefix}sync_status'])!,
      createdAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}created_at_local'])!,
      updatedAtLocal: attachedDatabase.typeMapping.read(
          DriftSqlType.dateTime, data['${effectivePrefix}updated_at_local'])!,
    );
  }

  @override
  $AppEventLogsTableTable createAlias(String alias) {
    return $AppEventLogsTableTable(attachedDatabase, alias);
  }
}

class AppEventLogRow extends DataClass implements Insertable<AppEventLogRow> {
  final int localId;
  final int? serverId;

  /// Typ události, např. 'bolus_suggestion_shown', 'meal_logged',
  /// 'settings_changed'. Max 60 znaků (shodně se serverovým sloupcem).
  final String eventType;

  /// Kdy událost nastala (UTC).
  final DateTime eventTs;

  /// Volitelný JSON payload (uložený jako string; na serveru JSONB).
  final String? payload;

  /// UUID pro server-side dedup (UNIQUE(user_id, idempotency_key)).
  final String idempotencyKey;

  /// 'pending' | 'synced'
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;
  const AppEventLogRow(
      {required this.localId,
      this.serverId,
      required this.eventType,
      required this.eventTs,
      this.payload,
      required this.idempotencyKey,
      required this.syncStatus,
      required this.createdAtLocal,
      required this.updatedAtLocal});
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['local_id'] = Variable<int>(localId);
    if (!nullToAbsent || serverId != null) {
      map['server_id'] = Variable<int>(serverId);
    }
    map['event_type'] = Variable<String>(eventType);
    map['event_ts'] = Variable<DateTime>(eventTs);
    if (!nullToAbsent || payload != null) {
      map['payload'] = Variable<String>(payload);
    }
    map['idempotency_key'] = Variable<String>(idempotencyKey);
    map['sync_status'] = Variable<String>(syncStatus);
    map['created_at_local'] = Variable<DateTime>(createdAtLocal);
    map['updated_at_local'] = Variable<DateTime>(updatedAtLocal);
    return map;
  }

  AppEventLogsTableCompanion toCompanion(bool nullToAbsent) {
    return AppEventLogsTableCompanion(
      localId: Value(localId),
      serverId: serverId == null && nullToAbsent
          ? const Value.absent()
          : Value(serverId),
      eventType: Value(eventType),
      eventTs: Value(eventTs),
      payload: payload == null && nullToAbsent
          ? const Value.absent()
          : Value(payload),
      idempotencyKey: Value(idempotencyKey),
      syncStatus: Value(syncStatus),
      createdAtLocal: Value(createdAtLocal),
      updatedAtLocal: Value(updatedAtLocal),
    );
  }

  factory AppEventLogRow.fromJson(Map<String, dynamic> json,
      {ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return AppEventLogRow(
      localId: serializer.fromJson<int>(json['localId']),
      serverId: serializer.fromJson<int?>(json['serverId']),
      eventType: serializer.fromJson<String>(json['eventType']),
      eventTs: serializer.fromJson<DateTime>(json['eventTs']),
      payload: serializer.fromJson<String?>(json['payload']),
      idempotencyKey: serializer.fromJson<String>(json['idempotencyKey']),
      syncStatus: serializer.fromJson<String>(json['syncStatus']),
      createdAtLocal: serializer.fromJson<DateTime>(json['createdAtLocal']),
      updatedAtLocal: serializer.fromJson<DateTime>(json['updatedAtLocal']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'localId': serializer.toJson<int>(localId),
      'serverId': serializer.toJson<int?>(serverId),
      'eventType': serializer.toJson<String>(eventType),
      'eventTs': serializer.toJson<DateTime>(eventTs),
      'payload': serializer.toJson<String?>(payload),
      'idempotencyKey': serializer.toJson<String>(idempotencyKey),
      'syncStatus': serializer.toJson<String>(syncStatus),
      'createdAtLocal': serializer.toJson<DateTime>(createdAtLocal),
      'updatedAtLocal': serializer.toJson<DateTime>(updatedAtLocal),
    };
  }

  AppEventLogRow copyWith(
          {int? localId,
          Value<int?> serverId = const Value.absent(),
          String? eventType,
          DateTime? eventTs,
          Value<String?> payload = const Value.absent(),
          String? idempotencyKey,
          String? syncStatus,
          DateTime? createdAtLocal,
          DateTime? updatedAtLocal}) =>
      AppEventLogRow(
        localId: localId ?? this.localId,
        serverId: serverId.present ? serverId.value : this.serverId,
        eventType: eventType ?? this.eventType,
        eventTs: eventTs ?? this.eventTs,
        payload: payload.present ? payload.value : this.payload,
        idempotencyKey: idempotencyKey ?? this.idempotencyKey,
        syncStatus: syncStatus ?? this.syncStatus,
        createdAtLocal: createdAtLocal ?? this.createdAtLocal,
        updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
      );
  AppEventLogRow copyWithCompanion(AppEventLogsTableCompanion data) {
    return AppEventLogRow(
      localId: data.localId.present ? data.localId.value : this.localId,
      serverId: data.serverId.present ? data.serverId.value : this.serverId,
      eventType: data.eventType.present ? data.eventType.value : this.eventType,
      eventTs: data.eventTs.present ? data.eventTs.value : this.eventTs,
      payload: data.payload.present ? data.payload.value : this.payload,
      idempotencyKey: data.idempotencyKey.present
          ? data.idempotencyKey.value
          : this.idempotencyKey,
      syncStatus:
          data.syncStatus.present ? data.syncStatus.value : this.syncStatus,
      createdAtLocal: data.createdAtLocal.present
          ? data.createdAtLocal.value
          : this.createdAtLocal,
      updatedAtLocal: data.updatedAtLocal.present
          ? data.updatedAtLocal.value
          : this.updatedAtLocal,
    );
  }

  @override
  String toString() {
    return (StringBuffer('AppEventLogRow(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('eventType: $eventType, ')
          ..write('eventTs: $eventTs, ')
          ..write('payload: $payload, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(localId, serverId, eventType, eventTs,
      payload, idempotencyKey, syncStatus, createdAtLocal, updatedAtLocal);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is AppEventLogRow &&
          other.localId == this.localId &&
          other.serverId == this.serverId &&
          other.eventType == this.eventType &&
          other.eventTs == this.eventTs &&
          other.payload == this.payload &&
          other.idempotencyKey == this.idempotencyKey &&
          other.syncStatus == this.syncStatus &&
          other.createdAtLocal == this.createdAtLocal &&
          other.updatedAtLocal == this.updatedAtLocal);
}

class AppEventLogsTableCompanion extends UpdateCompanion<AppEventLogRow> {
  final Value<int> localId;
  final Value<int?> serverId;
  final Value<String> eventType;
  final Value<DateTime> eventTs;
  final Value<String?> payload;
  final Value<String> idempotencyKey;
  final Value<String> syncStatus;
  final Value<DateTime> createdAtLocal;
  final Value<DateTime> updatedAtLocal;
  const AppEventLogsTableCompanion({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    this.eventType = const Value.absent(),
    this.eventTs = const Value.absent(),
    this.payload = const Value.absent(),
    this.idempotencyKey = const Value.absent(),
    this.syncStatus = const Value.absent(),
    this.createdAtLocal = const Value.absent(),
    this.updatedAtLocal = const Value.absent(),
  });
  AppEventLogsTableCompanion.insert({
    this.localId = const Value.absent(),
    this.serverId = const Value.absent(),
    required String eventType,
    required DateTime eventTs,
    this.payload = const Value.absent(),
    required String idempotencyKey,
    this.syncStatus = const Value.absent(),
    required DateTime createdAtLocal,
    required DateTime updatedAtLocal,
  })  : eventType = Value(eventType),
        eventTs = Value(eventTs),
        idempotencyKey = Value(idempotencyKey),
        createdAtLocal = Value(createdAtLocal),
        updatedAtLocal = Value(updatedAtLocal);
  static Insertable<AppEventLogRow> custom({
    Expression<int>? localId,
    Expression<int>? serverId,
    Expression<String>? eventType,
    Expression<DateTime>? eventTs,
    Expression<String>? payload,
    Expression<String>? idempotencyKey,
    Expression<String>? syncStatus,
    Expression<DateTime>? createdAtLocal,
    Expression<DateTime>? updatedAtLocal,
  }) {
    return RawValuesInsertable({
      if (localId != null) 'local_id': localId,
      if (serverId != null) 'server_id': serverId,
      if (eventType != null) 'event_type': eventType,
      if (eventTs != null) 'event_ts': eventTs,
      if (payload != null) 'payload': payload,
      if (idempotencyKey != null) 'idempotency_key': idempotencyKey,
      if (syncStatus != null) 'sync_status': syncStatus,
      if (createdAtLocal != null) 'created_at_local': createdAtLocal,
      if (updatedAtLocal != null) 'updated_at_local': updatedAtLocal,
    });
  }

  AppEventLogsTableCompanion copyWith(
      {Value<int>? localId,
      Value<int?>? serverId,
      Value<String>? eventType,
      Value<DateTime>? eventTs,
      Value<String?>? payload,
      Value<String>? idempotencyKey,
      Value<String>? syncStatus,
      Value<DateTime>? createdAtLocal,
      Value<DateTime>? updatedAtLocal}) {
    return AppEventLogsTableCompanion(
      localId: localId ?? this.localId,
      serverId: serverId ?? this.serverId,
      eventType: eventType ?? this.eventType,
      eventTs: eventTs ?? this.eventTs,
      payload: payload ?? this.payload,
      idempotencyKey: idempotencyKey ?? this.idempotencyKey,
      syncStatus: syncStatus ?? this.syncStatus,
      createdAtLocal: createdAtLocal ?? this.createdAtLocal,
      updatedAtLocal: updatedAtLocal ?? this.updatedAtLocal,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (localId.present) {
      map['local_id'] = Variable<int>(localId.value);
    }
    if (serverId.present) {
      map['server_id'] = Variable<int>(serverId.value);
    }
    if (eventType.present) {
      map['event_type'] = Variable<String>(eventType.value);
    }
    if (eventTs.present) {
      map['event_ts'] = Variable<DateTime>(eventTs.value);
    }
    if (payload.present) {
      map['payload'] = Variable<String>(payload.value);
    }
    if (idempotencyKey.present) {
      map['idempotency_key'] = Variable<String>(idempotencyKey.value);
    }
    if (syncStatus.present) {
      map['sync_status'] = Variable<String>(syncStatus.value);
    }
    if (createdAtLocal.present) {
      map['created_at_local'] = Variable<DateTime>(createdAtLocal.value);
    }
    if (updatedAtLocal.present) {
      map['updated_at_local'] = Variable<DateTime>(updatedAtLocal.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('AppEventLogsTableCompanion(')
          ..write('localId: $localId, ')
          ..write('serverId: $serverId, ')
          ..write('eventType: $eventType, ')
          ..write('eventTs: $eventTs, ')
          ..write('payload: $payload, ')
          ..write('idempotencyKey: $idempotencyKey, ')
          ..write('syncStatus: $syncStatus, ')
          ..write('createdAtLocal: $createdAtLocal, ')
          ..write('updatedAtLocal: $updatedAtLocal')
          ..write(')'))
        .toString();
  }
}

abstract class _$AppDatabase extends GeneratedDatabase {
  _$AppDatabase(QueryExecutor e) : super(e);
  $AppDatabaseManager get managers => $AppDatabaseManager(this);
  late final $MealCategoriesTableTable mealCategoriesTable =
      $MealCategoriesTableTable(this);
  late final $MealsTableTable mealsTable = $MealsTableTable(this);
  late final $MealEventsTableTable mealEventsTable =
      $MealEventsTableTable(this);
  late final $SyncQueueTableTable syncQueueTable = $SyncQueueTableTable(this);
  late final $GlucoseReadingsTableTable glucoseReadingsTable =
      $GlucoseReadingsTableTable(this);
  late final $InsulinDosesTableTable insulinDosesTable =
      $InsulinDosesTableTable(this);
  late final $RescueEventsTableTable rescueEventsTable =
      $RescueEventsTableTable(this);
  late final $BloodPressureTableTable bloodPressureTable =
      $BloodPressureTableTable(this);
  late final $Hba1cTableTable hba1cTable = $Hba1cTableTable(this);
  late final $WeightTableTable weightTable = $WeightTableTable(this);
  late final $PublicFoodsCacheTableTable publicFoodsCacheTable =
      $PublicFoodsCacheTableTable(this);
  late final $AppEventLogsTableTable appEventLogsTable =
      $AppEventLogsTableTable(this);
  late final MealCategoryDao mealCategoryDao =
      MealCategoryDao(this as AppDatabase);
  late final MealDao mealDao = MealDao(this as AppDatabase);
  late final MealEventDao mealEventDao = MealEventDao(this as AppDatabase);
  late final SyncQueueDao syncQueueDao = SyncQueueDao(this as AppDatabase);
  late final GlucoseReadingDao glucoseReadingDao =
      GlucoseReadingDao(this as AppDatabase);
  late final InsulinDoseDao insulinDoseDao =
      InsulinDoseDao(this as AppDatabase);
  late final RescueEventDao rescueEventDao =
      RescueEventDao(this as AppDatabase);
  late final BloodPressureDao bloodPressureDao =
      BloodPressureDao(this as AppDatabase);
  late final Hba1cDao hba1cDao = Hba1cDao(this as AppDatabase);
  late final WeightDao weightDao = WeightDao(this as AppDatabase);
  late final FoodCacheDao foodCacheDao = FoodCacheDao(this as AppDatabase);
  late final AppEventLogDao appEventLogDao =
      AppEventLogDao(this as AppDatabase);
  @override
  Iterable<TableInfo<Table, Object?>> get allTables =>
      allSchemaEntities.whereType<TableInfo<Table, Object?>>();
  @override
  List<DatabaseSchemaEntity> get allSchemaEntities => [
        mealCategoriesTable,
        mealsTable,
        mealEventsTable,
        syncQueueTable,
        glucoseReadingsTable,
        insulinDosesTable,
        rescueEventsTable,
        bloodPressureTable,
        hba1cTable,
        weightTable,
        publicFoodsCacheTable,
        appEventLogsTable
      ];
}

typedef $$MealCategoriesTableTableCreateCompanionBuilder
    = MealCategoriesTableCompanion Function({
  Value<int> id,
  Value<int?> serverId,
  required String name,
  required String nameNormalized,
  Value<String> color,
  Value<String> icon,
  Value<int> sortOrder,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$MealCategoriesTableTableUpdateCompanionBuilder
    = MealCategoriesTableCompanion Function({
  Value<int> id,
  Value<int?> serverId,
  Value<String> name,
  Value<String> nameNormalized,
  Value<String> color,
  Value<String> icon,
  Value<int> sortOrder,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$MealCategoriesTableTableFilterComposer
    extends Composer<_$AppDatabase, $MealCategoriesTableTable> {
  $$MealCategoriesTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get id => $composableBuilder(
      column: $table.id, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get name => $composableBuilder(
      column: $table.name, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get nameNormalized => $composableBuilder(
      column: $table.nameNormalized,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get color => $composableBuilder(
      column: $table.color, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get icon => $composableBuilder(
      column: $table.icon, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get sortOrder => $composableBuilder(
      column: $table.sortOrder, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$MealCategoriesTableTableOrderingComposer
    extends Composer<_$AppDatabase, $MealCategoriesTableTable> {
  $$MealCategoriesTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get id => $composableBuilder(
      column: $table.id, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get name => $composableBuilder(
      column: $table.name, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get nameNormalized => $composableBuilder(
      column: $table.nameNormalized,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get color => $composableBuilder(
      column: $table.color, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get icon => $composableBuilder(
      column: $table.icon, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get sortOrder => $composableBuilder(
      column: $table.sortOrder, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$MealCategoriesTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $MealCategoriesTableTable> {
  $$MealCategoriesTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get id =>
      $composableBuilder(column: $table.id, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<String> get name =>
      $composableBuilder(column: $table.name, builder: (column) => column);

  GeneratedColumn<String> get nameNormalized => $composableBuilder(
      column: $table.nameNormalized, builder: (column) => column);

  GeneratedColumn<String> get color =>
      $composableBuilder(column: $table.color, builder: (column) => column);

  GeneratedColumn<String> get icon =>
      $composableBuilder(column: $table.icon, builder: (column) => column);

  GeneratedColumn<int> get sortOrder =>
      $composableBuilder(column: $table.sortOrder, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$MealCategoriesTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $MealCategoriesTableTable,
    MealCategoriesTableData,
    $$MealCategoriesTableTableFilterComposer,
    $$MealCategoriesTableTableOrderingComposer,
    $$MealCategoriesTableTableAnnotationComposer,
    $$MealCategoriesTableTableCreateCompanionBuilder,
    $$MealCategoriesTableTableUpdateCompanionBuilder,
    (
      MealCategoriesTableData,
      BaseReferences<_$AppDatabase, $MealCategoriesTableTable,
          MealCategoriesTableData>
    ),
    MealCategoriesTableData,
    PrefetchHooks Function()> {
  $$MealCategoriesTableTableTableManager(
      _$AppDatabase db, $MealCategoriesTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$MealCategoriesTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$MealCategoriesTableTableOrderingComposer(
                  $db: db, $table: table),
          createComputedFieldComposer: () =>
              $$MealCategoriesTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> id = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<String> name = const Value.absent(),
            Value<String> nameNormalized = const Value.absent(),
            Value<String> color = const Value.absent(),
            Value<String> icon = const Value.absent(),
            Value<int> sortOrder = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              MealCategoriesTableCompanion(
            id: id,
            serverId: serverId,
            name: name,
            nameNormalized: nameNormalized,
            color: color,
            icon: icon,
            sortOrder: sortOrder,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> id = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required String name,
            required String nameNormalized,
            Value<String> color = const Value.absent(),
            Value<String> icon = const Value.absent(),
            Value<int> sortOrder = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              MealCategoriesTableCompanion.insert(
            id: id,
            serverId: serverId,
            name: name,
            nameNormalized: nameNormalized,
            color: color,
            icon: icon,
            sortOrder: sortOrder,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$MealCategoriesTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $MealCategoriesTableTable,
    MealCategoriesTableData,
    $$MealCategoriesTableTableFilterComposer,
    $$MealCategoriesTableTableOrderingComposer,
    $$MealCategoriesTableTableAnnotationComposer,
    $$MealCategoriesTableTableCreateCompanionBuilder,
    $$MealCategoriesTableTableUpdateCompanionBuilder,
    (
      MealCategoriesTableData,
      BaseReferences<_$AppDatabase, $MealCategoriesTableTable,
          MealCategoriesTableData>
    ),
    MealCategoriesTableData,
    PrefetchHooks Function()>;
typedef $$MealsTableTableCreateCompanionBuilder = MealsTableCompanion Function({
  Value<int> id,
  Value<int?> serverId,
  required String name,
  Value<int?> categoryId,
  Value<String> defaultPortionUnit,
  Value<double> defaultPortionValue,
  Value<double?> carbsGrams,
  Value<bool> isFavorite,
  Value<bool> isActive,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
  Value<double?> kcal,
  Value<double?> proteinG,
  Value<double?> fatG,
  Value<double?> fiberG,
  Value<double?> portionGrams,
  Value<String?> source,
});
typedef $$MealsTableTableUpdateCompanionBuilder = MealsTableCompanion Function({
  Value<int> id,
  Value<int?> serverId,
  Value<String> name,
  Value<int?> categoryId,
  Value<String> defaultPortionUnit,
  Value<double> defaultPortionValue,
  Value<double?> carbsGrams,
  Value<bool> isFavorite,
  Value<bool> isActive,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
  Value<double?> kcal,
  Value<double?> proteinG,
  Value<double?> fatG,
  Value<double?> fiberG,
  Value<double?> portionGrams,
  Value<String?> source,
});

class $$MealsTableTableFilterComposer
    extends Composer<_$AppDatabase, $MealsTableTable> {
  $$MealsTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get id => $composableBuilder(
      column: $table.id, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get name => $composableBuilder(
      column: $table.name, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get categoryId => $composableBuilder(
      column: $table.categoryId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get defaultPortionUnit => $composableBuilder(
      column: $table.defaultPortionUnit,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get defaultPortionValue => $composableBuilder(
      column: $table.defaultPortionValue,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get carbsGrams => $composableBuilder(
      column: $table.carbsGrams, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isFavorite => $composableBuilder(
      column: $table.isFavorite, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isActive => $composableBuilder(
      column: $table.isActive, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get kcal => $composableBuilder(
      column: $table.kcal, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get proteinG => $composableBuilder(
      column: $table.proteinG, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get fatG => $composableBuilder(
      column: $table.fatG, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get fiberG => $composableBuilder(
      column: $table.fiberG, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get portionGrams => $composableBuilder(
      column: $table.portionGrams, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnFilters(column));
}

class $$MealsTableTableOrderingComposer
    extends Composer<_$AppDatabase, $MealsTableTable> {
  $$MealsTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get id => $composableBuilder(
      column: $table.id, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get name => $composableBuilder(
      column: $table.name, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get categoryId => $composableBuilder(
      column: $table.categoryId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get defaultPortionUnit => $composableBuilder(
      column: $table.defaultPortionUnit,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get defaultPortionValue => $composableBuilder(
      column: $table.defaultPortionValue,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get carbsGrams => $composableBuilder(
      column: $table.carbsGrams, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isFavorite => $composableBuilder(
      column: $table.isFavorite, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isActive => $composableBuilder(
      column: $table.isActive, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get kcal => $composableBuilder(
      column: $table.kcal, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get proteinG => $composableBuilder(
      column: $table.proteinG, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get fatG => $composableBuilder(
      column: $table.fatG, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get fiberG => $composableBuilder(
      column: $table.fiberG, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get portionGrams => $composableBuilder(
      column: $table.portionGrams, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnOrderings(column));
}

class $$MealsTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $MealsTableTable> {
  $$MealsTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get id =>
      $composableBuilder(column: $table.id, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<String> get name =>
      $composableBuilder(column: $table.name, builder: (column) => column);

  GeneratedColumn<int> get categoryId => $composableBuilder(
      column: $table.categoryId, builder: (column) => column);

  GeneratedColumn<String> get defaultPortionUnit => $composableBuilder(
      column: $table.defaultPortionUnit, builder: (column) => column);

  GeneratedColumn<double> get defaultPortionValue => $composableBuilder(
      column: $table.defaultPortionValue, builder: (column) => column);

  GeneratedColumn<double> get carbsGrams => $composableBuilder(
      column: $table.carbsGrams, builder: (column) => column);

  GeneratedColumn<bool> get isFavorite => $composableBuilder(
      column: $table.isFavorite, builder: (column) => column);

  GeneratedColumn<bool> get isActive =>
      $composableBuilder(column: $table.isActive, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);

  GeneratedColumn<double> get kcal =>
      $composableBuilder(column: $table.kcal, builder: (column) => column);

  GeneratedColumn<double> get proteinG =>
      $composableBuilder(column: $table.proteinG, builder: (column) => column);

  GeneratedColumn<double> get fatG =>
      $composableBuilder(column: $table.fatG, builder: (column) => column);

  GeneratedColumn<double> get fiberG =>
      $composableBuilder(column: $table.fiberG, builder: (column) => column);

  GeneratedColumn<double> get portionGrams =>
      $composableBuilder(column: $table.portionGrams, builder: (column) => column);

  GeneratedColumn<String> get source =>
      $composableBuilder(column: $table.source, builder: (column) => column);
}

class $$MealsTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $MealsTableTable,
    MealsTableData,
    $$MealsTableTableFilterComposer,
    $$MealsTableTableOrderingComposer,
    $$MealsTableTableAnnotationComposer,
    $$MealsTableTableCreateCompanionBuilder,
    $$MealsTableTableUpdateCompanionBuilder,
    (
      MealsTableData,
      BaseReferences<_$AppDatabase, $MealsTableTable, MealsTableData>
    ),
    MealsTableData,
    PrefetchHooks Function()> {
  $$MealsTableTableTableManager(_$AppDatabase db, $MealsTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$MealsTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$MealsTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$MealsTableTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> id = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<String> name = const Value.absent(),
            Value<int?> categoryId = const Value.absent(),
            Value<String> defaultPortionUnit = const Value.absent(),
            Value<double> defaultPortionValue = const Value.absent(),
            Value<double?> carbsGrams = const Value.absent(),
            Value<bool> isFavorite = const Value.absent(),
            Value<bool> isActive = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
            Value<double?> kcal = const Value.absent(),
            Value<double?> proteinG = const Value.absent(),
            Value<double?> fatG = const Value.absent(),
            Value<double?> fiberG = const Value.absent(),
            Value<double?> portionGrams = const Value.absent(),
            Value<String?> source = const Value.absent(),
          }) =>
              MealsTableCompanion(
            id: id,
            serverId: serverId,
            name: name,
            categoryId: categoryId,
            defaultPortionUnit: defaultPortionUnit,
            defaultPortionValue: defaultPortionValue,
            carbsGrams: carbsGrams,
            isFavorite: isFavorite,
            isActive: isActive,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
            kcal: kcal,
            proteinG: proteinG,
            fatG: fatG,
            fiberG: fiberG,
            portionGrams: portionGrams,
            source: source,
          ),
          createCompanionCallback: ({
            Value<int> id = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required String name,
            Value<int?> categoryId = const Value.absent(),
            Value<String> defaultPortionUnit = const Value.absent(),
            Value<double> defaultPortionValue = const Value.absent(),
            Value<double?> carbsGrams = const Value.absent(),
            Value<bool> isFavorite = const Value.absent(),
            Value<bool> isActive = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
            Value<double?> kcal = const Value.absent(),
            Value<double?> proteinG = const Value.absent(),
            Value<double?> fatG = const Value.absent(),
            Value<double?> fiberG = const Value.absent(),
            Value<double?> portionGrams = const Value.absent(),
            Value<String?> source = const Value.absent(),
          }) =>
              MealsTableCompanion.insert(
            id: id,
            serverId: serverId,
            name: name,
            categoryId: categoryId,
            defaultPortionUnit: defaultPortionUnit,
            defaultPortionValue: defaultPortionValue,
            carbsGrams: carbsGrams,
            isFavorite: isFavorite,
            isActive: isActive,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
            kcal: kcal,
            proteinG: proteinG,
            fatG: fatG,
            fiberG: fiberG,
            portionGrams: portionGrams,
            source: source,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$MealsTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $MealsTableTable,
    MealsTableData,
    $$MealsTableTableFilterComposer,
    $$MealsTableTableOrderingComposer,
    $$MealsTableTableAnnotationComposer,
    $$MealsTableTableCreateCompanionBuilder,
    $$MealsTableTableUpdateCompanionBuilder,
    (
      MealsTableData,
      BaseReferences<_$AppDatabase, $MealsTableTable, MealsTableData>
    ),
    MealsTableData,
    PrefetchHooks Function()>;
typedef $$MealEventsTableTableCreateCompanionBuilder = MealEventsTableCompanion
    Function({
  Value<int> localId,
  required String localUuid,
  Value<int?> serverId,
  required int userId,
  required int mealId,
  required String mealNameSnapshot,
  Value<String?> categorySnapshot,
  required double portionValue,
  required String portionUnit,
  required DateTime eventTime,
  Value<String?> note,
  Value<bool> isDeleted,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
  Value<double?> nutritionCarbsG,
  Value<double?> nutritionKcal,
  Value<double?> nutritionProteinG,
  Value<double?> nutritionFatG,
  Value<double?> nutritionFiberG,
});
typedef $$MealEventsTableTableUpdateCompanionBuilder = MealEventsTableCompanion
    Function({
  Value<int> localId,
  Value<String> localUuid,
  Value<int?> serverId,
  Value<int> userId,
  Value<int> mealId,
  Value<String> mealNameSnapshot,
  Value<String?> categorySnapshot,
  Value<double> portionValue,
  Value<String> portionUnit,
  Value<DateTime> eventTime,
  Value<String?> note,
  Value<bool> isDeleted,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
  Value<double?> nutritionCarbsG,
  Value<double?> nutritionKcal,
  Value<double?> nutritionProteinG,
  Value<double?> nutritionFatG,
  Value<double?> nutritionFiberG,
});

class $$MealEventsTableTableFilterComposer
    extends Composer<_$AppDatabase, $MealEventsTableTable> {
  $$MealEventsTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get localUuid => $composableBuilder(
      column: $table.localUuid, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get mealId => $composableBuilder(
      column: $table.mealId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get mealNameSnapshot => $composableBuilder(
      column: $table.mealNameSnapshot,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get categorySnapshot => $composableBuilder(
      column: $table.categorySnapshot,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get portionValue => $composableBuilder(
      column: $table.portionValue, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get portionUnit => $composableBuilder(
      column: $table.portionUnit, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get eventTime => $composableBuilder(
      column: $table.eventTime, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isDeleted => $composableBuilder(
      column: $table.isDeleted, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get nutritionCarbsG => $composableBuilder(
      column: $table.nutritionCarbsG, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get nutritionKcal => $composableBuilder(
      column: $table.nutritionKcal, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get nutritionProteinG => $composableBuilder(
      column: $table.nutritionProteinG, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get nutritionFatG => $composableBuilder(
      column: $table.nutritionFatG, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get nutritionFiberG => $composableBuilder(
      column: $table.nutritionFiberG, builder: (column) => ColumnFilters(column));
}

class $$MealEventsTableTableOrderingComposer
    extends Composer<_$AppDatabase, $MealEventsTableTable> {
  $$MealEventsTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get localUuid => $composableBuilder(
      column: $table.localUuid, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get mealId => $composableBuilder(
      column: $table.mealId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get mealNameSnapshot => $composableBuilder(
      column: $table.mealNameSnapshot,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get categorySnapshot => $composableBuilder(
      column: $table.categorySnapshot,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get portionValue => $composableBuilder(
      column: $table.portionValue,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get portionUnit => $composableBuilder(
      column: $table.portionUnit, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get eventTime => $composableBuilder(
      column: $table.eventTime, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isDeleted => $composableBuilder(
      column: $table.isDeleted, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get nutritionCarbsG => $composableBuilder(
      column: $table.nutritionCarbsG, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get nutritionKcal => $composableBuilder(
      column: $table.nutritionKcal, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get nutritionProteinG => $composableBuilder(
      column: $table.nutritionProteinG, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get nutritionFatG => $composableBuilder(
      column: $table.nutritionFatG, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get nutritionFiberG => $composableBuilder(
      column: $table.nutritionFiberG, builder: (column) => ColumnOrderings(column));
}

class $$MealEventsTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $MealEventsTableTable> {
  $$MealEventsTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<String> get localUuid =>
      $composableBuilder(column: $table.localUuid, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<int> get mealId =>
      $composableBuilder(column: $table.mealId, builder: (column) => column);

  GeneratedColumn<String> get mealNameSnapshot => $composableBuilder(
      column: $table.mealNameSnapshot, builder: (column) => column);

  GeneratedColumn<String> get categorySnapshot => $composableBuilder(
      column: $table.categorySnapshot, builder: (column) => column);

  GeneratedColumn<double> get portionValue => $composableBuilder(
      column: $table.portionValue, builder: (column) => column);

  GeneratedColumn<String> get portionUnit => $composableBuilder(
      column: $table.portionUnit, builder: (column) => column);

  GeneratedColumn<DateTime> get eventTime =>
      $composableBuilder(column: $table.eventTime, builder: (column) => column);

  GeneratedColumn<String> get note =>
      $composableBuilder(column: $table.note, builder: (column) => column);

  GeneratedColumn<bool> get isDeleted =>
      $composableBuilder(column: $table.isDeleted, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);

  GeneratedColumn<double> get nutritionCarbsG =>
      $composableBuilder(column: $table.nutritionCarbsG, builder: (column) => column);

  GeneratedColumn<double> get nutritionKcal =>
      $composableBuilder(column: $table.nutritionKcal, builder: (column) => column);

  GeneratedColumn<double> get nutritionProteinG =>
      $composableBuilder(column: $table.nutritionProteinG, builder: (column) => column);

  GeneratedColumn<double> get nutritionFatG =>
      $composableBuilder(column: $table.nutritionFatG, builder: (column) => column);

  GeneratedColumn<double> get nutritionFiberG =>
      $composableBuilder(column: $table.nutritionFiberG, builder: (column) => column);
}

class $$MealEventsTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $MealEventsTableTable,
    MealEventRow,
    $$MealEventsTableTableFilterComposer,
    $$MealEventsTableTableOrderingComposer,
    $$MealEventsTableTableAnnotationComposer,
    $$MealEventsTableTableCreateCompanionBuilder,
    $$MealEventsTableTableUpdateCompanionBuilder,
    (
      MealEventRow,
      BaseReferences<_$AppDatabase, $MealEventsTableTable, MealEventRow>
    ),
    MealEventRow,
    PrefetchHooks Function()> {
  $$MealEventsTableTableTableManager(
      _$AppDatabase db, $MealEventsTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$MealEventsTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$MealEventsTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$MealEventsTableTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<String> localUuid = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<int> mealId = const Value.absent(),
            Value<String> mealNameSnapshot = const Value.absent(),
            Value<String?> categorySnapshot = const Value.absent(),
            Value<double> portionValue = const Value.absent(),
            Value<String> portionUnit = const Value.absent(),
            Value<DateTime> eventTime = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<bool> isDeleted = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
            Value<double?> nutritionCarbsG = const Value.absent(),
            Value<double?> nutritionKcal = const Value.absent(),
            Value<double?> nutritionProteinG = const Value.absent(),
            Value<double?> nutritionFatG = const Value.absent(),
            Value<double?> nutritionFiberG = const Value.absent(),
          }) =>
              MealEventsTableCompanion(
            localId: localId,
            localUuid: localUuid,
            serverId: serverId,
            userId: userId,
            mealId: mealId,
            mealNameSnapshot: mealNameSnapshot,
            categorySnapshot: categorySnapshot,
            portionValue: portionValue,
            portionUnit: portionUnit,
            eventTime: eventTime,
            note: note,
            isDeleted: isDeleted,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
            nutritionCarbsG: nutritionCarbsG,
            nutritionKcal: nutritionKcal,
            nutritionProteinG: nutritionProteinG,
            nutritionFatG: nutritionFatG,
            nutritionFiberG: nutritionFiberG,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            required String localUuid,
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required int mealId,
            required String mealNameSnapshot,
            Value<String?> categorySnapshot = const Value.absent(),
            required double portionValue,
            required String portionUnit,
            required DateTime eventTime,
            Value<String?> note = const Value.absent(),
            Value<bool> isDeleted = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
            Value<double?> nutritionCarbsG = const Value.absent(),
            Value<double?> nutritionKcal = const Value.absent(),
            Value<double?> nutritionProteinG = const Value.absent(),
            Value<double?> nutritionFatG = const Value.absent(),
            Value<double?> nutritionFiberG = const Value.absent(),
          }) =>
              MealEventsTableCompanion.insert(
            localId: localId,
            localUuid: localUuid,
            serverId: serverId,
            userId: userId,
            mealId: mealId,
            mealNameSnapshot: mealNameSnapshot,
            categorySnapshot: categorySnapshot,
            portionValue: portionValue,
            portionUnit: portionUnit,
            eventTime: eventTime,
            note: note,
            isDeleted: isDeleted,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
            nutritionCarbsG: nutritionCarbsG,
            nutritionKcal: nutritionKcal,
            nutritionProteinG: nutritionProteinG,
            nutritionFatG: nutritionFatG,
            nutritionFiberG: nutritionFiberG,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$MealEventsTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $MealEventsTableTable,
    MealEventRow,
    $$MealEventsTableTableFilterComposer,
    $$MealEventsTableTableOrderingComposer,
    $$MealEventsTableTableAnnotationComposer,
    $$MealEventsTableTableCreateCompanionBuilder,
    $$MealEventsTableTableUpdateCompanionBuilder,
    (
      MealEventRow,
      BaseReferences<_$AppDatabase, $MealEventsTableTable, MealEventRow>
    ),
    MealEventRow,
    PrefetchHooks Function()>;
typedef $$SyncQueueTableTableCreateCompanionBuilder = SyncQueueTableCompanion
    Function({
  Value<int> id,
  required String entityType,
  required String entityLocalUuid,
  required String operation,
  required DateTime createdAt,
  Value<int> attempts,
  Value<DateTime?> lastAttempt,
  Value<String?> lastError,
});
typedef $$SyncQueueTableTableUpdateCompanionBuilder = SyncQueueTableCompanion
    Function({
  Value<int> id,
  Value<String> entityType,
  Value<String> entityLocalUuid,
  Value<String> operation,
  Value<DateTime> createdAt,
  Value<int> attempts,
  Value<DateTime?> lastAttempt,
  Value<String?> lastError,
});

class $$SyncQueueTableTableFilterComposer
    extends Composer<_$AppDatabase, $SyncQueueTableTable> {
  $$SyncQueueTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get id => $composableBuilder(
      column: $table.id, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get entityType => $composableBuilder(
      column: $table.entityType, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get entityLocalUuid => $composableBuilder(
      column: $table.entityLocalUuid,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get operation => $composableBuilder(
      column: $table.operation, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAt => $composableBuilder(
      column: $table.createdAt, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get attempts => $composableBuilder(
      column: $table.attempts, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get lastAttempt => $composableBuilder(
      column: $table.lastAttempt, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get lastError => $composableBuilder(
      column: $table.lastError, builder: (column) => ColumnFilters(column));
}

class $$SyncQueueTableTableOrderingComposer
    extends Composer<_$AppDatabase, $SyncQueueTableTable> {
  $$SyncQueueTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get id => $composableBuilder(
      column: $table.id, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get entityType => $composableBuilder(
      column: $table.entityType, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get entityLocalUuid => $composableBuilder(
      column: $table.entityLocalUuid,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get operation => $composableBuilder(
      column: $table.operation, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAt => $composableBuilder(
      column: $table.createdAt, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get attempts => $composableBuilder(
      column: $table.attempts, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get lastAttempt => $composableBuilder(
      column: $table.lastAttempt, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get lastError => $composableBuilder(
      column: $table.lastError, builder: (column) => ColumnOrderings(column));
}

class $$SyncQueueTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $SyncQueueTableTable> {
  $$SyncQueueTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get id =>
      $composableBuilder(column: $table.id, builder: (column) => column);

  GeneratedColumn<String> get entityType => $composableBuilder(
      column: $table.entityType, builder: (column) => column);

  GeneratedColumn<String> get entityLocalUuid => $composableBuilder(
      column: $table.entityLocalUuid, builder: (column) => column);

  GeneratedColumn<String> get operation =>
      $composableBuilder(column: $table.operation, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAt =>
      $composableBuilder(column: $table.createdAt, builder: (column) => column);

  GeneratedColumn<int> get attempts =>
      $composableBuilder(column: $table.attempts, builder: (column) => column);

  GeneratedColumn<DateTime> get lastAttempt => $composableBuilder(
      column: $table.lastAttempt, builder: (column) => column);

  GeneratedColumn<String> get lastError =>
      $composableBuilder(column: $table.lastError, builder: (column) => column);
}

class $$SyncQueueTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $SyncQueueTableTable,
    SyncQueueRow,
    $$SyncQueueTableTableFilterComposer,
    $$SyncQueueTableTableOrderingComposer,
    $$SyncQueueTableTableAnnotationComposer,
    $$SyncQueueTableTableCreateCompanionBuilder,
    $$SyncQueueTableTableUpdateCompanionBuilder,
    (
      SyncQueueRow,
      BaseReferences<_$AppDatabase, $SyncQueueTableTable, SyncQueueRow>
    ),
    SyncQueueRow,
    PrefetchHooks Function()> {
  $$SyncQueueTableTableTableManager(
      _$AppDatabase db, $SyncQueueTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$SyncQueueTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$SyncQueueTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$SyncQueueTableTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> id = const Value.absent(),
            Value<String> entityType = const Value.absent(),
            Value<String> entityLocalUuid = const Value.absent(),
            Value<String> operation = const Value.absent(),
            Value<DateTime> createdAt = const Value.absent(),
            Value<int> attempts = const Value.absent(),
            Value<DateTime?> lastAttempt = const Value.absent(),
            Value<String?> lastError = const Value.absent(),
          }) =>
              SyncQueueTableCompanion(
            id: id,
            entityType: entityType,
            entityLocalUuid: entityLocalUuid,
            operation: operation,
            createdAt: createdAt,
            attempts: attempts,
            lastAttempt: lastAttempt,
            lastError: lastError,
          ),
          createCompanionCallback: ({
            Value<int> id = const Value.absent(),
            required String entityType,
            required String entityLocalUuid,
            required String operation,
            required DateTime createdAt,
            Value<int> attempts = const Value.absent(),
            Value<DateTime?> lastAttempt = const Value.absent(),
            Value<String?> lastError = const Value.absent(),
          }) =>
              SyncQueueTableCompanion.insert(
            id: id,
            entityType: entityType,
            entityLocalUuid: entityLocalUuid,
            operation: operation,
            createdAt: createdAt,
            attempts: attempts,
            lastAttempt: lastAttempt,
            lastError: lastError,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$SyncQueueTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $SyncQueueTableTable,
    SyncQueueRow,
    $$SyncQueueTableTableFilterComposer,
    $$SyncQueueTableTableOrderingComposer,
    $$SyncQueueTableTableAnnotationComposer,
    $$SyncQueueTableTableCreateCompanionBuilder,
    $$SyncQueueTableTableUpdateCompanionBuilder,
    (
      SyncQueueRow,
      BaseReferences<_$AppDatabase, $SyncQueueTableTable, SyncQueueRow>
    ),
    SyncQueueRow,
    PrefetchHooks Function()>;
typedef $$GlucoseReadingsTableTableCreateCompanionBuilder
    = GlucoseReadingsTableCompanion Function({
  Value<int> localId,
  required String localUuid,
  Value<int?> serverId,
  required int userId,
  required double value,
  required DateTime timestamp,
  required String source,
  Value<String?> sensorSerial,
  Value<int?> rawValue,
  Value<bool> isCalibration,
  Value<bool> isDeleted,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$GlucoseReadingsTableTableUpdateCompanionBuilder
    = GlucoseReadingsTableCompanion Function({
  Value<int> localId,
  Value<String> localUuid,
  Value<int?> serverId,
  Value<int> userId,
  Value<double> value,
  Value<DateTime> timestamp,
  Value<String> source,
  Value<String?> sensorSerial,
  Value<int?> rawValue,
  Value<bool> isCalibration,
  Value<bool> isDeleted,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$GlucoseReadingsTableTableFilterComposer
    extends Composer<_$AppDatabase, $GlucoseReadingsTableTable> {
  $$GlucoseReadingsTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get localUuid => $composableBuilder(
      column: $table.localUuid, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get value => $composableBuilder(
      column: $table.value, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get sensorSerial => $composableBuilder(
      column: $table.sensorSerial, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get rawValue => $composableBuilder(
      column: $table.rawValue, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isCalibration => $composableBuilder(
      column: $table.isCalibration, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isDeleted => $composableBuilder(
      column: $table.isDeleted, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$GlucoseReadingsTableTableOrderingComposer
    extends Composer<_$AppDatabase, $GlucoseReadingsTableTable> {
  $$GlucoseReadingsTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get localUuid => $composableBuilder(
      column: $table.localUuid, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get value => $composableBuilder(
      column: $table.value, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get sensorSerial => $composableBuilder(
      column: $table.sensorSerial,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get rawValue => $composableBuilder(
      column: $table.rawValue, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isCalibration => $composableBuilder(
      column: $table.isCalibration,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isDeleted => $composableBuilder(
      column: $table.isDeleted, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$GlucoseReadingsTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $GlucoseReadingsTableTable> {
  $$GlucoseReadingsTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<String> get localUuid =>
      $composableBuilder(column: $table.localUuid, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<double> get value =>
      $composableBuilder(column: $table.value, builder: (column) => column);

  GeneratedColumn<DateTime> get timestamp =>
      $composableBuilder(column: $table.timestamp, builder: (column) => column);

  GeneratedColumn<String> get source =>
      $composableBuilder(column: $table.source, builder: (column) => column);

  GeneratedColumn<String> get sensorSerial => $composableBuilder(
      column: $table.sensorSerial, builder: (column) => column);

  GeneratedColumn<int> get rawValue =>
      $composableBuilder(column: $table.rawValue, builder: (column) => column);

  GeneratedColumn<bool> get isCalibration => $composableBuilder(
      column: $table.isCalibration, builder: (column) => column);

  GeneratedColumn<bool> get isDeleted =>
      $composableBuilder(column: $table.isDeleted, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$GlucoseReadingsTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $GlucoseReadingsTableTable,
    GlucoseReadingRow,
    $$GlucoseReadingsTableTableFilterComposer,
    $$GlucoseReadingsTableTableOrderingComposer,
    $$GlucoseReadingsTableTableAnnotationComposer,
    $$GlucoseReadingsTableTableCreateCompanionBuilder,
    $$GlucoseReadingsTableTableUpdateCompanionBuilder,
    (
      GlucoseReadingRow,
      BaseReferences<_$AppDatabase, $GlucoseReadingsTableTable,
          GlucoseReadingRow>
    ),
    GlucoseReadingRow,
    PrefetchHooks Function()> {
  $$GlucoseReadingsTableTableTableManager(
      _$AppDatabase db, $GlucoseReadingsTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$GlucoseReadingsTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$GlucoseReadingsTableTableOrderingComposer(
                  $db: db, $table: table),
          createComputedFieldComposer: () =>
              $$GlucoseReadingsTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<String> localUuid = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<double> value = const Value.absent(),
            Value<DateTime> timestamp = const Value.absent(),
            Value<String> source = const Value.absent(),
            Value<String?> sensorSerial = const Value.absent(),
            Value<int?> rawValue = const Value.absent(),
            Value<bool> isCalibration = const Value.absent(),
            Value<bool> isDeleted = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              GlucoseReadingsTableCompanion(
            localId: localId,
            localUuid: localUuid,
            serverId: serverId,
            userId: userId,
            value: value,
            timestamp: timestamp,
            source: source,
            sensorSerial: sensorSerial,
            rawValue: rawValue,
            isCalibration: isCalibration,
            isDeleted: isDeleted,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            required String localUuid,
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required double value,
            required DateTime timestamp,
            required String source,
            Value<String?> sensorSerial = const Value.absent(),
            Value<int?> rawValue = const Value.absent(),
            Value<bool> isCalibration = const Value.absent(),
            Value<bool> isDeleted = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              GlucoseReadingsTableCompanion.insert(
            localId: localId,
            localUuid: localUuid,
            serverId: serverId,
            userId: userId,
            value: value,
            timestamp: timestamp,
            source: source,
            sensorSerial: sensorSerial,
            rawValue: rawValue,
            isCalibration: isCalibration,
            isDeleted: isDeleted,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$GlucoseReadingsTableTableProcessedTableManager
    = ProcessedTableManager<
        _$AppDatabase,
        $GlucoseReadingsTableTable,
        GlucoseReadingRow,
        $$GlucoseReadingsTableTableFilterComposer,
        $$GlucoseReadingsTableTableOrderingComposer,
        $$GlucoseReadingsTableTableAnnotationComposer,
        $$GlucoseReadingsTableTableCreateCompanionBuilder,
        $$GlucoseReadingsTableTableUpdateCompanionBuilder,
        (
          GlucoseReadingRow,
          BaseReferences<_$AppDatabase, $GlucoseReadingsTableTable,
              GlucoseReadingRow>
        ),
        GlucoseReadingRow,
        PrefetchHooks Function()>;
typedef $$InsulinDosesTableTableCreateCompanionBuilder
    = InsulinDosesTableCompanion Function({
  Value<int> localId,
  required String localUuid,
  Value<int?> serverId,
  required int userId,
  required double amount,
  required String insulinType,
  required String insulinName,
  required DateTime timestamp,
  required String source,
  Value<String?> penSerial,
  required String idempotencyKey,
  Value<String?> note,
  Value<String?> insulinSubtype,
  Value<int?> mealEventId,
  Value<int?> bolusSuggestionId,
  Value<bool> isPrime,
  Value<bool> isDeleted,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$InsulinDosesTableTableUpdateCompanionBuilder
    = InsulinDosesTableCompanion Function({
  Value<int> localId,
  Value<String> localUuid,
  Value<int?> serverId,
  Value<int> userId,
  Value<double> amount,
  Value<String> insulinType,
  Value<String> insulinName,
  Value<DateTime> timestamp,
  Value<String> source,
  Value<String?> penSerial,
  Value<String> idempotencyKey,
  Value<String?> note,
  Value<String?> insulinSubtype,
  Value<int?> mealEventId,
  Value<int?> bolusSuggestionId,
  Value<bool> isPrime,
  Value<bool> isDeleted,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$InsulinDosesTableTableFilterComposer
    extends Composer<_$AppDatabase, $InsulinDosesTableTable> {
  $$InsulinDosesTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get localUuid => $composableBuilder(
      column: $table.localUuid, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get amount => $composableBuilder(
      column: $table.amount, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get insulinType => $composableBuilder(
      column: $table.insulinType, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get insulinName => $composableBuilder(
      column: $table.insulinName, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get penSerial => $composableBuilder(
      column: $table.penSerial, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get insulinSubtype => $composableBuilder(
      column: $table.insulinSubtype,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get mealEventId => $composableBuilder(
      column: $table.mealEventId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get bolusSuggestionId => $composableBuilder(
      column: $table.bolusSuggestionId,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isPrime => $composableBuilder(
      column: $table.isPrime, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get isDeleted => $composableBuilder(
      column: $table.isDeleted, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$InsulinDosesTableTableOrderingComposer
    extends Composer<_$AppDatabase, $InsulinDosesTableTable> {
  $$InsulinDosesTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get localUuid => $composableBuilder(
      column: $table.localUuid, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get amount => $composableBuilder(
      column: $table.amount, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get insulinType => $composableBuilder(
      column: $table.insulinType, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get insulinName => $composableBuilder(
      column: $table.insulinName, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get penSerial => $composableBuilder(
      column: $table.penSerial, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get insulinSubtype => $composableBuilder(
      column: $table.insulinSubtype,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get mealEventId => $composableBuilder(
      column: $table.mealEventId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get bolusSuggestionId => $composableBuilder(
      column: $table.bolusSuggestionId,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isPrime => $composableBuilder(
      column: $table.isPrime, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get isDeleted => $composableBuilder(
      column: $table.isDeleted, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$InsulinDosesTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $InsulinDosesTableTable> {
  $$InsulinDosesTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<String> get localUuid =>
      $composableBuilder(column: $table.localUuid, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<double> get amount =>
      $composableBuilder(column: $table.amount, builder: (column) => column);

  GeneratedColumn<String> get insulinType => $composableBuilder(
      column: $table.insulinType, builder: (column) => column);

  GeneratedColumn<String> get insulinName => $composableBuilder(
      column: $table.insulinName, builder: (column) => column);

  GeneratedColumn<DateTime> get timestamp =>
      $composableBuilder(column: $table.timestamp, builder: (column) => column);

  GeneratedColumn<String> get source =>
      $composableBuilder(column: $table.source, builder: (column) => column);

  GeneratedColumn<String> get penSerial =>
      $composableBuilder(column: $table.penSerial, builder: (column) => column);

  GeneratedColumn<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey, builder: (column) => column);

  GeneratedColumn<String> get note =>
      $composableBuilder(column: $table.note, builder: (column) => column);

  GeneratedColumn<String> get insulinSubtype => $composableBuilder(
      column: $table.insulinSubtype, builder: (column) => column);

  GeneratedColumn<int> get mealEventId => $composableBuilder(
      column: $table.mealEventId, builder: (column) => column);

  GeneratedColumn<int> get bolusSuggestionId => $composableBuilder(
      column: $table.bolusSuggestionId, builder: (column) => column);

  GeneratedColumn<bool> get isPrime =>
      $composableBuilder(column: $table.isPrime, builder: (column) => column);

  GeneratedColumn<bool> get isDeleted =>
      $composableBuilder(column: $table.isDeleted, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$InsulinDosesTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $InsulinDosesTableTable,
    InsulinDoseRow,
    $$InsulinDosesTableTableFilterComposer,
    $$InsulinDosesTableTableOrderingComposer,
    $$InsulinDosesTableTableAnnotationComposer,
    $$InsulinDosesTableTableCreateCompanionBuilder,
    $$InsulinDosesTableTableUpdateCompanionBuilder,
    (
      InsulinDoseRow,
      BaseReferences<_$AppDatabase, $InsulinDosesTableTable, InsulinDoseRow>
    ),
    InsulinDoseRow,
    PrefetchHooks Function()> {
  $$InsulinDosesTableTableTableManager(
      _$AppDatabase db, $InsulinDosesTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$InsulinDosesTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$InsulinDosesTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$InsulinDosesTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<String> localUuid = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<double> amount = const Value.absent(),
            Value<String> insulinType = const Value.absent(),
            Value<String> insulinName = const Value.absent(),
            Value<DateTime> timestamp = const Value.absent(),
            Value<String> source = const Value.absent(),
            Value<String?> penSerial = const Value.absent(),
            Value<String> idempotencyKey = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<String?> insulinSubtype = const Value.absent(),
            Value<int?> mealEventId = const Value.absent(),
            Value<int?> bolusSuggestionId = const Value.absent(),
            Value<bool> isPrime = const Value.absent(),
            Value<bool> isDeleted = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              InsulinDosesTableCompanion(
            localId: localId,
            localUuid: localUuid,
            serverId: serverId,
            userId: userId,
            amount: amount,
            insulinType: insulinType,
            insulinName: insulinName,
            timestamp: timestamp,
            source: source,
            penSerial: penSerial,
            idempotencyKey: idempotencyKey,
            note: note,
            insulinSubtype: insulinSubtype,
            mealEventId: mealEventId,
            bolusSuggestionId: bolusSuggestionId,
            isPrime: isPrime,
            isDeleted: isDeleted,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            required String localUuid,
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required double amount,
            required String insulinType,
            required String insulinName,
            required DateTime timestamp,
            required String source,
            Value<String?> penSerial = const Value.absent(),
            required String idempotencyKey,
            Value<String?> note = const Value.absent(),
            Value<String?> insulinSubtype = const Value.absent(),
            Value<int?> mealEventId = const Value.absent(),
            Value<int?> bolusSuggestionId = const Value.absent(),
            Value<bool> isPrime = const Value.absent(),
            Value<bool> isDeleted = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              InsulinDosesTableCompanion.insert(
            localId: localId,
            localUuid: localUuid,
            serverId: serverId,
            userId: userId,
            amount: amount,
            insulinType: insulinType,
            insulinName: insulinName,
            timestamp: timestamp,
            source: source,
            penSerial: penSerial,
            idempotencyKey: idempotencyKey,
            note: note,
            insulinSubtype: insulinSubtype,
            mealEventId: mealEventId,
            bolusSuggestionId: bolusSuggestionId,
            isPrime: isPrime,
            isDeleted: isDeleted,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$InsulinDosesTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $InsulinDosesTableTable,
    InsulinDoseRow,
    $$InsulinDosesTableTableFilterComposer,
    $$InsulinDosesTableTableOrderingComposer,
    $$InsulinDosesTableTableAnnotationComposer,
    $$InsulinDosesTableTableCreateCompanionBuilder,
    $$InsulinDosesTableTableUpdateCompanionBuilder,
    (
      InsulinDoseRow,
      BaseReferences<_$AppDatabase, $InsulinDosesTableTable, InsulinDoseRow>
    ),
    InsulinDoseRow,
    PrefetchHooks Function()>;
typedef $$RescueEventsTableTableCreateCompanionBuilder
    = RescueEventsTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  required int userId,
  required DateTime timestamp,
  Value<String?> unitType,
  Value<double?> amount,
  Value<String?> note,
  Value<double?> carbsGrams,
  Value<String?> carbsSource,
  Value<String?> carbType,
  Value<String?> rescueItemKey,
  Value<int?> hypoEventId,
  Value<bool> paired,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$RescueEventsTableTableUpdateCompanionBuilder
    = RescueEventsTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<int> userId,
  Value<DateTime> timestamp,
  Value<String?> unitType,
  Value<double?> amount,
  Value<String?> note,
  Value<double?> carbsGrams,
  Value<String?> carbsSource,
  Value<String?> carbType,
  Value<String?> rescueItemKey,
  Value<int?> hypoEventId,
  Value<bool> paired,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$RescueEventsTableTableFilterComposer
    extends Composer<_$AppDatabase, $RescueEventsTableTable> {
  $$RescueEventsTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get unitType => $composableBuilder(
      column: $table.unitType, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get amount => $composableBuilder(
      column: $table.amount, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get carbsGrams => $composableBuilder(
      column: $table.carbsGrams, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get carbsSource => $composableBuilder(
      column: $table.carbsSource, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get carbType => $composableBuilder(
      column: $table.carbType, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get rescueItemKey => $composableBuilder(
      column: $table.rescueItemKey, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get hypoEventId => $composableBuilder(
      column: $table.hypoEventId, builder: (column) => ColumnFilters(column));

  ColumnFilters<bool> get paired => $composableBuilder(
      column: $table.paired, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$RescueEventsTableTableOrderingComposer
    extends Composer<_$AppDatabase, $RescueEventsTableTable> {
  $$RescueEventsTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get unitType => $composableBuilder(
      column: $table.unitType, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get amount => $composableBuilder(
      column: $table.amount, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get carbsGrams => $composableBuilder(
      column: $table.carbsGrams, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get carbsSource => $composableBuilder(
      column: $table.carbsSource, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get carbType => $composableBuilder(
      column: $table.carbType, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get rescueItemKey => $composableBuilder(
      column: $table.rescueItemKey,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get hypoEventId => $composableBuilder(
      column: $table.hypoEventId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<bool> get paired => $composableBuilder(
      column: $table.paired, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$RescueEventsTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $RescueEventsTableTable> {
  $$RescueEventsTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<DateTime> get timestamp =>
      $composableBuilder(column: $table.timestamp, builder: (column) => column);

  GeneratedColumn<String> get unitType =>
      $composableBuilder(column: $table.unitType, builder: (column) => column);

  GeneratedColumn<double> get amount =>
      $composableBuilder(column: $table.amount, builder: (column) => column);

  GeneratedColumn<String> get note =>
      $composableBuilder(column: $table.note, builder: (column) => column);

  GeneratedColumn<double> get carbsGrams => $composableBuilder(
      column: $table.carbsGrams, builder: (column) => column);

  GeneratedColumn<String> get carbsSource => $composableBuilder(
      column: $table.carbsSource, builder: (column) => column);

  GeneratedColumn<String> get carbType =>
      $composableBuilder(column: $table.carbType, builder: (column) => column);

  GeneratedColumn<String> get rescueItemKey => $composableBuilder(
      column: $table.rescueItemKey, builder: (column) => column);

  GeneratedColumn<int> get hypoEventId => $composableBuilder(
      column: $table.hypoEventId, builder: (column) => column);

  GeneratedColumn<bool> get paired =>
      $composableBuilder(column: $table.paired, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$RescueEventsTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $RescueEventsTableTable,
    RescueEventRow,
    $$RescueEventsTableTableFilterComposer,
    $$RescueEventsTableTableOrderingComposer,
    $$RescueEventsTableTableAnnotationComposer,
    $$RescueEventsTableTableCreateCompanionBuilder,
    $$RescueEventsTableTableUpdateCompanionBuilder,
    (
      RescueEventRow,
      BaseReferences<_$AppDatabase, $RescueEventsTableTable, RescueEventRow>
    ),
    RescueEventRow,
    PrefetchHooks Function()> {
  $$RescueEventsTableTableTableManager(
      _$AppDatabase db, $RescueEventsTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$RescueEventsTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$RescueEventsTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$RescueEventsTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<DateTime> timestamp = const Value.absent(),
            Value<String?> unitType = const Value.absent(),
            Value<double?> amount = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<double?> carbsGrams = const Value.absent(),
            Value<String?> carbsSource = const Value.absent(),
            Value<String?> carbType = const Value.absent(),
            Value<String?> rescueItemKey = const Value.absent(),
            Value<int?> hypoEventId = const Value.absent(),
            Value<bool> paired = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              RescueEventsTableCompanion(
            localId: localId,
            serverId: serverId,
            userId: userId,
            timestamp: timestamp,
            unitType: unitType,
            amount: amount,
            note: note,
            carbsGrams: carbsGrams,
            carbsSource: carbsSource,
            carbType: carbType,
            rescueItemKey: rescueItemKey,
            hypoEventId: hypoEventId,
            paired: paired,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required DateTime timestamp,
            Value<String?> unitType = const Value.absent(),
            Value<double?> amount = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<double?> carbsGrams = const Value.absent(),
            Value<String?> carbsSource = const Value.absent(),
            Value<String?> carbType = const Value.absent(),
            Value<String?> rescueItemKey = const Value.absent(),
            Value<int?> hypoEventId = const Value.absent(),
            Value<bool> paired = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              RescueEventsTableCompanion.insert(
            localId: localId,
            serverId: serverId,
            userId: userId,
            timestamp: timestamp,
            unitType: unitType,
            amount: amount,
            note: note,
            carbsGrams: carbsGrams,
            carbsSource: carbsSource,
            carbType: carbType,
            rescueItemKey: rescueItemKey,
            hypoEventId: hypoEventId,
            paired: paired,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$RescueEventsTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $RescueEventsTableTable,
    RescueEventRow,
    $$RescueEventsTableTableFilterComposer,
    $$RescueEventsTableTableOrderingComposer,
    $$RescueEventsTableTableAnnotationComposer,
    $$RescueEventsTableTableCreateCompanionBuilder,
    $$RescueEventsTableTableUpdateCompanionBuilder,
    (
      RescueEventRow,
      BaseReferences<_$AppDatabase, $RescueEventsTableTable, RescueEventRow>
    ),
    RescueEventRow,
    PrefetchHooks Function()>;
typedef $$BloodPressureTableTableCreateCompanionBuilder
    = BloodPressureTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  required int userId,
  required DateTime timestamp,
  required int systolic,
  required int diastolic,
  Value<int?> pulse,
  Value<String?> arm,
  Value<String?> position,
  Value<String?> note,
  required String idempotencyKey,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$BloodPressureTableTableUpdateCompanionBuilder
    = BloodPressureTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<int> userId,
  Value<DateTime> timestamp,
  Value<int> systolic,
  Value<int> diastolic,
  Value<int?> pulse,
  Value<String?> arm,
  Value<String?> position,
  Value<String?> note,
  Value<String> idempotencyKey,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$BloodPressureTableTableFilterComposer
    extends Composer<_$AppDatabase, $BloodPressureTableTable> {
  $$BloodPressureTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get systolic => $composableBuilder(
      column: $table.systolic, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get diastolic => $composableBuilder(
      column: $table.diastolic, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get pulse => $composableBuilder(
      column: $table.pulse, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get arm => $composableBuilder(
      column: $table.arm, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get position => $composableBuilder(
      column: $table.position, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$BloodPressureTableTableOrderingComposer
    extends Composer<_$AppDatabase, $BloodPressureTableTable> {
  $$BloodPressureTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get timestamp => $composableBuilder(
      column: $table.timestamp, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get systolic => $composableBuilder(
      column: $table.systolic, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get diastolic => $composableBuilder(
      column: $table.diastolic, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get pulse => $composableBuilder(
      column: $table.pulse, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get arm => $composableBuilder(
      column: $table.arm, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get position => $composableBuilder(
      column: $table.position, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$BloodPressureTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $BloodPressureTableTable> {
  $$BloodPressureTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<DateTime> get timestamp =>
      $composableBuilder(column: $table.timestamp, builder: (column) => column);

  GeneratedColumn<int> get systolic =>
      $composableBuilder(column: $table.systolic, builder: (column) => column);

  GeneratedColumn<int> get diastolic =>
      $composableBuilder(column: $table.diastolic, builder: (column) => column);

  GeneratedColumn<int> get pulse =>
      $composableBuilder(column: $table.pulse, builder: (column) => column);

  GeneratedColumn<String> get arm =>
      $composableBuilder(column: $table.arm, builder: (column) => column);

  GeneratedColumn<String> get position =>
      $composableBuilder(column: $table.position, builder: (column) => column);

  GeneratedColumn<String> get note =>
      $composableBuilder(column: $table.note, builder: (column) => column);

  GeneratedColumn<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$BloodPressureTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $BloodPressureTableTable,
    BloodPressureRow,
    $$BloodPressureTableTableFilterComposer,
    $$BloodPressureTableTableOrderingComposer,
    $$BloodPressureTableTableAnnotationComposer,
    $$BloodPressureTableTableCreateCompanionBuilder,
    $$BloodPressureTableTableUpdateCompanionBuilder,
    (
      BloodPressureRow,
      BaseReferences<_$AppDatabase, $BloodPressureTableTable, BloodPressureRow>
    ),
    BloodPressureRow,
    PrefetchHooks Function()> {
  $$BloodPressureTableTableTableManager(
      _$AppDatabase db, $BloodPressureTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$BloodPressureTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$BloodPressureTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$BloodPressureTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<DateTime> timestamp = const Value.absent(),
            Value<int> systolic = const Value.absent(),
            Value<int> diastolic = const Value.absent(),
            Value<int?> pulse = const Value.absent(),
            Value<String?> arm = const Value.absent(),
            Value<String?> position = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<String> idempotencyKey = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              BloodPressureTableCompanion(
            localId: localId,
            serverId: serverId,
            userId: userId,
            timestamp: timestamp,
            systolic: systolic,
            diastolic: diastolic,
            pulse: pulse,
            arm: arm,
            position: position,
            note: note,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required DateTime timestamp,
            required int systolic,
            required int diastolic,
            Value<int?> pulse = const Value.absent(),
            Value<String?> arm = const Value.absent(),
            Value<String?> position = const Value.absent(),
            Value<String?> note = const Value.absent(),
            required String idempotencyKey,
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              BloodPressureTableCompanion.insert(
            localId: localId,
            serverId: serverId,
            userId: userId,
            timestamp: timestamp,
            systolic: systolic,
            diastolic: diastolic,
            pulse: pulse,
            arm: arm,
            position: position,
            note: note,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$BloodPressureTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $BloodPressureTableTable,
    BloodPressureRow,
    $$BloodPressureTableTableFilterComposer,
    $$BloodPressureTableTableOrderingComposer,
    $$BloodPressureTableTableAnnotationComposer,
    $$BloodPressureTableTableCreateCompanionBuilder,
    $$BloodPressureTableTableUpdateCompanionBuilder,
    (
      BloodPressureRow,
      BaseReferences<_$AppDatabase, $BloodPressureTableTable, BloodPressureRow>
    ),
    BloodPressureRow,
    PrefetchHooks Function()>;
typedef $$Hba1cTableTableCreateCompanionBuilder = Hba1cTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  required int userId,
  required DateTime measuredAt,
  required double value,
  Value<String?> note,
  required String idempotencyKey,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$Hba1cTableTableUpdateCompanionBuilder = Hba1cTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<int> userId,
  Value<DateTime> measuredAt,
  Value<double> value,
  Value<String?> note,
  Value<String> idempotencyKey,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$Hba1cTableTableFilterComposer
    extends Composer<_$AppDatabase, $Hba1cTableTable> {
  $$Hba1cTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get measuredAt => $composableBuilder(
      column: $table.measuredAt, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get value => $composableBuilder(
      column: $table.value, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$Hba1cTableTableOrderingComposer
    extends Composer<_$AppDatabase, $Hba1cTableTable> {
  $$Hba1cTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get measuredAt => $composableBuilder(
      column: $table.measuredAt, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get value => $composableBuilder(
      column: $table.value, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$Hba1cTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $Hba1cTableTable> {
  $$Hba1cTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<DateTime> get measuredAt => $composableBuilder(
      column: $table.measuredAt, builder: (column) => column);

  GeneratedColumn<double> get value =>
      $composableBuilder(column: $table.value, builder: (column) => column);

  GeneratedColumn<String> get note =>
      $composableBuilder(column: $table.note, builder: (column) => column);

  GeneratedColumn<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$Hba1cTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $Hba1cTableTable,
    Hba1cRow,
    $$Hba1cTableTableFilterComposer,
    $$Hba1cTableTableOrderingComposer,
    $$Hba1cTableTableAnnotationComposer,
    $$Hba1cTableTableCreateCompanionBuilder,
    $$Hba1cTableTableUpdateCompanionBuilder,
    (Hba1cRow, BaseReferences<_$AppDatabase, $Hba1cTableTable, Hba1cRow>),
    Hba1cRow,
    PrefetchHooks Function()> {
  $$Hba1cTableTableTableManager(_$AppDatabase db, $Hba1cTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$Hba1cTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$Hba1cTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$Hba1cTableTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<DateTime> measuredAt = const Value.absent(),
            Value<double> value = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<String> idempotencyKey = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              Hba1cTableCompanion(
            localId: localId,
            serverId: serverId,
            userId: userId,
            measuredAt: measuredAt,
            value: value,
            note: note,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required DateTime measuredAt,
            required double value,
            Value<String?> note = const Value.absent(),
            required String idempotencyKey,
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              Hba1cTableCompanion.insert(
            localId: localId,
            serverId: serverId,
            userId: userId,
            measuredAt: measuredAt,
            value: value,
            note: note,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$Hba1cTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $Hba1cTableTable,
    Hba1cRow,
    $$Hba1cTableTableFilterComposer,
    $$Hba1cTableTableOrderingComposer,
    $$Hba1cTableTableAnnotationComposer,
    $$Hba1cTableTableCreateCompanionBuilder,
    $$Hba1cTableTableUpdateCompanionBuilder,
    (Hba1cRow, BaseReferences<_$AppDatabase, $Hba1cTableTable, Hba1cRow>),
    Hba1cRow,
    PrefetchHooks Function()>;
typedef $$WeightTableTableCreateCompanionBuilder = WeightTableCompanion
    Function({
  Value<int> localId,
  Value<int?> serverId,
  required int userId,
  required DateTime measuredAt,
  required double value,
  Value<String?> note,
  required String idempotencyKey,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$WeightTableTableUpdateCompanionBuilder = WeightTableCompanion
    Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<int> userId,
  Value<DateTime> measuredAt,
  Value<double> value,
  Value<String?> note,
  Value<String> idempotencyKey,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$WeightTableTableFilterComposer
    extends Composer<_$AppDatabase, $WeightTableTable> {
  $$WeightTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get measuredAt => $composableBuilder(
      column: $table.measuredAt, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get value => $composableBuilder(
      column: $table.value, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$WeightTableTableOrderingComposer
    extends Composer<_$AppDatabase, $WeightTableTable> {
  $$WeightTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get userId => $composableBuilder(
      column: $table.userId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get measuredAt => $composableBuilder(
      column: $table.measuredAt, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get value => $composableBuilder(
      column: $table.value, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get note => $composableBuilder(
      column: $table.note, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$WeightTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $WeightTableTable> {
  $$WeightTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<int> get userId =>
      $composableBuilder(column: $table.userId, builder: (column) => column);

  GeneratedColumn<DateTime> get measuredAt => $composableBuilder(
      column: $table.measuredAt, builder: (column) => column);

  GeneratedColumn<double> get value =>
      $composableBuilder(column: $table.value, builder: (column) => column);

  GeneratedColumn<String> get note =>
      $composableBuilder(column: $table.note, builder: (column) => column);

  GeneratedColumn<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$WeightTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $WeightTableTable,
    WeightRow,
    $$WeightTableTableFilterComposer,
    $$WeightTableTableOrderingComposer,
    $$WeightTableTableAnnotationComposer,
    $$WeightTableTableCreateCompanionBuilder,
    $$WeightTableTableUpdateCompanionBuilder,
    (WeightRow, BaseReferences<_$AppDatabase, $WeightTableTable, WeightRow>),
    WeightRow,
    PrefetchHooks Function()> {
  $$WeightTableTableTableManager(_$AppDatabase db, $WeightTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$WeightTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$WeightTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$WeightTableTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<int> userId = const Value.absent(),
            Value<DateTime> measuredAt = const Value.absent(),
            Value<double> value = const Value.absent(),
            Value<String?> note = const Value.absent(),
            Value<String> idempotencyKey = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              WeightTableCompanion(
            localId: localId,
            serverId: serverId,
            userId: userId,
            measuredAt: measuredAt,
            value: value,
            note: note,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required int userId,
            required DateTime measuredAt,
            required double value,
            Value<String?> note = const Value.absent(),
            required String idempotencyKey,
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              WeightTableCompanion.insert(
            localId: localId,
            serverId: serverId,
            userId: userId,
            measuredAt: measuredAt,
            value: value,
            note: note,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$WeightTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $WeightTableTable,
    WeightRow,
    $$WeightTableTableFilterComposer,
    $$WeightTableTableOrderingComposer,
    $$WeightTableTableAnnotationComposer,
    $$WeightTableTableCreateCompanionBuilder,
    $$WeightTableTableUpdateCompanionBuilder,
    (WeightRow, BaseReferences<_$AppDatabase, $WeightTableTable, WeightRow>),
    WeightRow,
    PrefetchHooks Function()>;
typedef $$PublicFoodsCacheTableTableCreateCompanionBuilder
    = PublicFoodsCacheTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<String?> barcode,
  required String name,
  Value<String?> nameCz,
  Value<String?> brand,
  Value<double?> carbsPer100g,
  Value<double?> fatPer100g,
  Value<double?> proteinPer100g,
  Value<double?> energyKcalPer100g,
  Value<double?> servingSizeG,
  Value<String?> servingDescription,
  required String source,
  Value<String> confidence,
  Value<String?> category,
  Value<DateTime> cachedAt,
  Value<double?> fiberPer100g,
});
typedef $$PublicFoodsCacheTableTableUpdateCompanionBuilder
    = PublicFoodsCacheTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<String?> barcode,
  Value<String> name,
  Value<String?> nameCz,
  Value<String?> brand,
  Value<double?> carbsPer100g,
  Value<double?> fatPer100g,
  Value<double?> proteinPer100g,
  Value<double?> energyKcalPer100g,
  Value<double?> servingSizeG,
  Value<String?> servingDescription,
  Value<String> source,
  Value<String> confidence,
  Value<String?> category,
  Value<DateTime> cachedAt,
  Value<double?> fiberPer100g,
});

class $$PublicFoodsCacheTableTableFilterComposer
    extends Composer<_$AppDatabase, $PublicFoodsCacheTableTable> {
  $$PublicFoodsCacheTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get barcode => $composableBuilder(
      column: $table.barcode, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get name => $composableBuilder(
      column: $table.name, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get nameCz => $composableBuilder(
      column: $table.nameCz, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get brand => $composableBuilder(
      column: $table.brand, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get carbsPer100g => $composableBuilder(
      column: $table.carbsPer100g, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get fatPer100g => $composableBuilder(
      column: $table.fatPer100g, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get proteinPer100g => $composableBuilder(
      column: $table.proteinPer100g,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get energyKcalPer100g => $composableBuilder(
      column: $table.energyKcalPer100g,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get servingSizeG => $composableBuilder(
      column: $table.servingSizeG, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get servingDescription => $composableBuilder(
      column: $table.servingDescription,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get confidence => $composableBuilder(
      column: $table.confidence, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get category => $composableBuilder(
      column: $table.category, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get cachedAt => $composableBuilder(
      column: $table.cachedAt, builder: (column) => ColumnFilters(column));

  ColumnFilters<double> get fiberPer100g => $composableBuilder(
      column: $table.fiberPer100g, builder: (column) => ColumnFilters(column));
}

class $$PublicFoodsCacheTableTableOrderingComposer
    extends Composer<_$AppDatabase, $PublicFoodsCacheTableTable> {
  $$PublicFoodsCacheTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get barcode => $composableBuilder(
      column: $table.barcode, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get name => $composableBuilder(
      column: $table.name, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get nameCz => $composableBuilder(
      column: $table.nameCz, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get brand => $composableBuilder(
      column: $table.brand, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get carbsPer100g => $composableBuilder(
      column: $table.carbsPer100g,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get fatPer100g => $composableBuilder(
      column: $table.fatPer100g, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get proteinPer100g => $composableBuilder(
      column: $table.proteinPer100g,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get energyKcalPer100g => $composableBuilder(
      column: $table.energyKcalPer100g,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get servingSizeG => $composableBuilder(
      column: $table.servingSizeG,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get servingDescription => $composableBuilder(
      column: $table.servingDescription,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get source => $composableBuilder(
      column: $table.source, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get confidence => $composableBuilder(
      column: $table.confidence, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get category => $composableBuilder(
      column: $table.category, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get cachedAt => $composableBuilder(
      column: $table.cachedAt, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<double> get fiberPer100g => $composableBuilder(
      column: $table.fiberPer100g, builder: (column) => ColumnOrderings(column));
}

class $$PublicFoodsCacheTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $PublicFoodsCacheTableTable> {
  $$PublicFoodsCacheTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<String> get barcode =>
      $composableBuilder(column: $table.barcode, builder: (column) => column);

  GeneratedColumn<String> get name =>
      $composableBuilder(column: $table.name, builder: (column) => column);

  GeneratedColumn<String> get nameCz =>
      $composableBuilder(column: $table.nameCz, builder: (column) => column);

  GeneratedColumn<String> get brand =>
      $composableBuilder(column: $table.brand, builder: (column) => column);

  GeneratedColumn<double> get carbsPer100g => $composableBuilder(
      column: $table.carbsPer100g, builder: (column) => column);

  GeneratedColumn<double> get fatPer100g => $composableBuilder(
      column: $table.fatPer100g, builder: (column) => column);

  GeneratedColumn<double> get proteinPer100g => $composableBuilder(
      column: $table.proteinPer100g, builder: (column) => column);

  GeneratedColumn<double> get energyKcalPer100g => $composableBuilder(
      column: $table.energyKcalPer100g, builder: (column) => column);

  GeneratedColumn<double> get servingSizeG => $composableBuilder(
      column: $table.servingSizeG, builder: (column) => column);

  GeneratedColumn<String> get servingDescription => $composableBuilder(
      column: $table.servingDescription, builder: (column) => column);

  GeneratedColumn<String> get source =>
      $composableBuilder(column: $table.source, builder: (column) => column);

  GeneratedColumn<String> get confidence => $composableBuilder(
      column: $table.confidence, builder: (column) => column);

  GeneratedColumn<String> get category =>
      $composableBuilder(column: $table.category, builder: (column) => column);

  GeneratedColumn<DateTime> get cachedAt =>
      $composableBuilder(column: $table.cachedAt, builder: (column) => column);

  GeneratedColumn<double> get fiberPer100g =>
      $composableBuilder(column: $table.fiberPer100g, builder: (column) => column);
}

class $$PublicFoodsCacheTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $PublicFoodsCacheTableTable,
    PublicFoodCacheRow,
    $$PublicFoodsCacheTableTableFilterComposer,
    $$PublicFoodsCacheTableTableOrderingComposer,
    $$PublicFoodsCacheTableTableAnnotationComposer,
    $$PublicFoodsCacheTableTableCreateCompanionBuilder,
    $$PublicFoodsCacheTableTableUpdateCompanionBuilder,
    (
      PublicFoodCacheRow,
      BaseReferences<_$AppDatabase, $PublicFoodsCacheTableTable,
          PublicFoodCacheRow>
    ),
    PublicFoodCacheRow,
    PrefetchHooks Function()> {
  $$PublicFoodsCacheTableTableTableManager(
      _$AppDatabase db, $PublicFoodsCacheTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$PublicFoodsCacheTableTableFilterComposer(
                  $db: db, $table: table),
          createOrderingComposer: () =>
              $$PublicFoodsCacheTableTableOrderingComposer(
                  $db: db, $table: table),
          createComputedFieldComposer: () =>
              $$PublicFoodsCacheTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<String?> barcode = const Value.absent(),
            Value<String> name = const Value.absent(),
            Value<String?> nameCz = const Value.absent(),
            Value<String?> brand = const Value.absent(),
            Value<double?> carbsPer100g = const Value.absent(),
            Value<double?> fatPer100g = const Value.absent(),
            Value<double?> proteinPer100g = const Value.absent(),
            Value<double?> energyKcalPer100g = const Value.absent(),
            Value<double?> servingSizeG = const Value.absent(),
            Value<String?> servingDescription = const Value.absent(),
            Value<String> source = const Value.absent(),
            Value<String> confidence = const Value.absent(),
            Value<String?> category = const Value.absent(),
            Value<DateTime> cachedAt = const Value.absent(),
            Value<double?> fiberPer100g = const Value.absent(),
          }) =>
              PublicFoodsCacheTableCompanion(
            localId: localId,
            serverId: serverId,
            barcode: barcode,
            name: name,
            nameCz: nameCz,
            brand: brand,
            carbsPer100g: carbsPer100g,
            fatPer100g: fatPer100g,
            proteinPer100g: proteinPer100g,
            energyKcalPer100g: energyKcalPer100g,
            servingSizeG: servingSizeG,
            servingDescription: servingDescription,
            source: source,
            confidence: confidence,
            category: category,
            cachedAt: cachedAt,
            fiberPer100g: fiberPer100g,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<String?> barcode = const Value.absent(),
            required String name,
            Value<String?> nameCz = const Value.absent(),
            Value<String?> brand = const Value.absent(),
            Value<double?> carbsPer100g = const Value.absent(),
            Value<double?> fatPer100g = const Value.absent(),
            Value<double?> proteinPer100g = const Value.absent(),
            Value<double?> energyKcalPer100g = const Value.absent(),
            Value<double?> servingSizeG = const Value.absent(),
            Value<String?> servingDescription = const Value.absent(),
            required String source,
            Value<String> confidence = const Value.absent(),
            Value<String?> category = const Value.absent(),
            Value<DateTime> cachedAt = const Value.absent(),
            Value<double?> fiberPer100g = const Value.absent(),
          }) =>
              PublicFoodsCacheTableCompanion.insert(
            localId: localId,
            serverId: serverId,
            barcode: barcode,
            name: name,
            nameCz: nameCz,
            brand: brand,
            carbsPer100g: carbsPer100g,
            fatPer100g: fatPer100g,
            proteinPer100g: proteinPer100g,
            energyKcalPer100g: energyKcalPer100g,
            servingSizeG: servingSizeG,
            servingDescription: servingDescription,
            source: source,
            confidence: confidence,
            category: category,
            cachedAt: cachedAt,
            fiberPer100g: fiberPer100g,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$PublicFoodsCacheTableTableProcessedTableManager
    = ProcessedTableManager<
        _$AppDatabase,
        $PublicFoodsCacheTableTable,
        PublicFoodCacheRow,
        $$PublicFoodsCacheTableTableFilterComposer,
        $$PublicFoodsCacheTableTableOrderingComposer,
        $$PublicFoodsCacheTableTableAnnotationComposer,
        $$PublicFoodsCacheTableTableCreateCompanionBuilder,
        $$PublicFoodsCacheTableTableUpdateCompanionBuilder,
        (
          PublicFoodCacheRow,
          BaseReferences<_$AppDatabase, $PublicFoodsCacheTableTable,
              PublicFoodCacheRow>
        ),
        PublicFoodCacheRow,
        PrefetchHooks Function()>;
typedef $$AppEventLogsTableTableCreateCompanionBuilder
    = AppEventLogsTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  required String eventType,
  required DateTime eventTs,
  Value<String?> payload,
  required String idempotencyKey,
  Value<String> syncStatus,
  required DateTime createdAtLocal,
  required DateTime updatedAtLocal,
});
typedef $$AppEventLogsTableTableUpdateCompanionBuilder
    = AppEventLogsTableCompanion Function({
  Value<int> localId,
  Value<int?> serverId,
  Value<String> eventType,
  Value<DateTime> eventTs,
  Value<String?> payload,
  Value<String> idempotencyKey,
  Value<String> syncStatus,
  Value<DateTime> createdAtLocal,
  Value<DateTime> updatedAtLocal,
});

class $$AppEventLogsTableTableFilterComposer
    extends Composer<_$AppDatabase, $AppEventLogsTableTable> {
  $$AppEventLogsTableTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnFilters(column));

  ColumnFilters<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get eventType => $composableBuilder(
      column: $table.eventType, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get eventTs => $composableBuilder(
      column: $table.eventTs, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get payload => $composableBuilder(
      column: $table.payload, builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnFilters(column));

  ColumnFilters<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnFilters(column));
}

class $$AppEventLogsTableTableOrderingComposer
    extends Composer<_$AppDatabase, $AppEventLogsTableTable> {
  $$AppEventLogsTableTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get localId => $composableBuilder(
      column: $table.localId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<int> get serverId => $composableBuilder(
      column: $table.serverId, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get eventType => $composableBuilder(
      column: $table.eventType, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get eventTs => $composableBuilder(
      column: $table.eventTs, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get payload => $composableBuilder(
      column: $table.payload, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal,
      builder: (column) => ColumnOrderings(column));

  ColumnOrderings<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal,
      builder: (column) => ColumnOrderings(column));
}

class $$AppEventLogsTableTableAnnotationComposer
    extends Composer<_$AppDatabase, $AppEventLogsTableTable> {
  $$AppEventLogsTableTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get localId =>
      $composableBuilder(column: $table.localId, builder: (column) => column);

  GeneratedColumn<int> get serverId =>
      $composableBuilder(column: $table.serverId, builder: (column) => column);

  GeneratedColumn<String> get eventType =>
      $composableBuilder(column: $table.eventType, builder: (column) => column);

  GeneratedColumn<DateTime> get eventTs =>
      $composableBuilder(column: $table.eventTs, builder: (column) => column);

  GeneratedColumn<String> get payload =>
      $composableBuilder(column: $table.payload, builder: (column) => column);

  GeneratedColumn<String> get idempotencyKey => $composableBuilder(
      column: $table.idempotencyKey, builder: (column) => column);

  GeneratedColumn<String> get syncStatus => $composableBuilder(
      column: $table.syncStatus, builder: (column) => column);

  GeneratedColumn<DateTime> get createdAtLocal => $composableBuilder(
      column: $table.createdAtLocal, builder: (column) => column);

  GeneratedColumn<DateTime> get updatedAtLocal => $composableBuilder(
      column: $table.updatedAtLocal, builder: (column) => column);
}

class $$AppEventLogsTableTableTableManager extends RootTableManager<
    _$AppDatabase,
    $AppEventLogsTableTable,
    AppEventLogRow,
    $$AppEventLogsTableTableFilterComposer,
    $$AppEventLogsTableTableOrderingComposer,
    $$AppEventLogsTableTableAnnotationComposer,
    $$AppEventLogsTableTableCreateCompanionBuilder,
    $$AppEventLogsTableTableUpdateCompanionBuilder,
    (
      AppEventLogRow,
      BaseReferences<_$AppDatabase, $AppEventLogsTableTable, AppEventLogRow>
    ),
    AppEventLogRow,
    PrefetchHooks Function()> {
  $$AppEventLogsTableTableTableManager(
      _$AppDatabase db, $AppEventLogsTableTable table)
      : super(TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$AppEventLogsTableTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$AppEventLogsTableTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$AppEventLogsTableTableAnnotationComposer(
                  $db: db, $table: table),
          updateCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            Value<String> eventType = const Value.absent(),
            Value<DateTime> eventTs = const Value.absent(),
            Value<String?> payload = const Value.absent(),
            Value<String> idempotencyKey = const Value.absent(),
            Value<String> syncStatus = const Value.absent(),
            Value<DateTime> createdAtLocal = const Value.absent(),
            Value<DateTime> updatedAtLocal = const Value.absent(),
          }) =>
              AppEventLogsTableCompanion(
            localId: localId,
            serverId: serverId,
            eventType: eventType,
            eventTs: eventTs,
            payload: payload,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          createCompanionCallback: ({
            Value<int> localId = const Value.absent(),
            Value<int?> serverId = const Value.absent(),
            required String eventType,
            required DateTime eventTs,
            Value<String?> payload = const Value.absent(),
            required String idempotencyKey,
            Value<String> syncStatus = const Value.absent(),
            required DateTime createdAtLocal,
            required DateTime updatedAtLocal,
          }) =>
              AppEventLogsTableCompanion.insert(
            localId: localId,
            serverId: serverId,
            eventType: eventType,
            eventTs: eventTs,
            payload: payload,
            idempotencyKey: idempotencyKey,
            syncStatus: syncStatus,
            createdAtLocal: createdAtLocal,
            updatedAtLocal: updatedAtLocal,
          ),
          withReferenceMapper: (p0) => p0
              .map((e) => (e.readTable(table), BaseReferences(db, table, e)))
              .toList(),
          prefetchHooksCallback: null,
        ));
}

typedef $$AppEventLogsTableTableProcessedTableManager = ProcessedTableManager<
    _$AppDatabase,
    $AppEventLogsTableTable,
    AppEventLogRow,
    $$AppEventLogsTableTableFilterComposer,
    $$AppEventLogsTableTableOrderingComposer,
    $$AppEventLogsTableTableAnnotationComposer,
    $$AppEventLogsTableTableCreateCompanionBuilder,
    $$AppEventLogsTableTableUpdateCompanionBuilder,
    (
      AppEventLogRow,
      BaseReferences<_$AppDatabase, $AppEventLogsTableTable, AppEventLogRow>
    ),
    AppEventLogRow,
    PrefetchHooks Function()>;

class $AppDatabaseManager {
  final _$AppDatabase _db;
  $AppDatabaseManager(this._db);
  $$MealCategoriesTableTableTableManager get mealCategoriesTable =>
      $$MealCategoriesTableTableTableManager(_db, _db.mealCategoriesTable);
  $$MealsTableTableTableManager get mealsTable =>
      $$MealsTableTableTableManager(_db, _db.mealsTable);
  $$MealEventsTableTableTableManager get mealEventsTable =>
      $$MealEventsTableTableTableManager(_db, _db.mealEventsTable);
  $$SyncQueueTableTableTableManager get syncQueueTable =>
      $$SyncQueueTableTableTableManager(_db, _db.syncQueueTable);
  $$GlucoseReadingsTableTableTableManager get glucoseReadingsTable =>
      $$GlucoseReadingsTableTableTableManager(_db, _db.glucoseReadingsTable);
  $$InsulinDosesTableTableTableManager get insulinDosesTable =>
      $$InsulinDosesTableTableTableManager(_db, _db.insulinDosesTable);
  $$RescueEventsTableTableTableManager get rescueEventsTable =>
      $$RescueEventsTableTableTableManager(_db, _db.rescueEventsTable);
  $$BloodPressureTableTableTableManager get bloodPressureTable =>
      $$BloodPressureTableTableTableManager(_db, _db.bloodPressureTable);
  $$Hba1cTableTableTableManager get hba1cTable =>
      $$Hba1cTableTableTableManager(_db, _db.hba1cTable);
  $$WeightTableTableTableManager get weightTable =>
      $$WeightTableTableTableManager(_db, _db.weightTable);
  $$PublicFoodsCacheTableTableTableManager get publicFoodsCacheTable =>
      $$PublicFoodsCacheTableTableTableManager(_db, _db.publicFoodsCacheTable);
  $$AppEventLogsTableTableTableManager get appEventLogsTable =>
      $$AppEventLogsTableTableTableManager(_db, _db.appEventLogsTable);
}
