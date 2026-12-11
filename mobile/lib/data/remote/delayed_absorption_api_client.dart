import 'package:dio/dio.dart';

import 'package:mobile/data/models/delayed_absorption.dart';

/// Pizza efekt u KONKRÉTNÍHO jídla — čtení + ruční zadání (2026-08-07).
///
/// Deklarace žije na SERVERU (`meals.second_rise_*`), ne v lokální Drift DB.
/// Důvod: je to malý, zřídka měněný údaj, který stejně musí vidět server
/// (počítá s ním připomínka i report) — a přidávat kvůli němu sloupce do
/// šifrované lokální databáze by znamenalo migraci Driftu bez užitku.
/// Stejným způsobem se už čtou statistiky katalogu (`/meals/stats`).
///
/// ⛔ Ruční zadání NIKDY nemění výši doporučené dávky. Jednotky druhé dávky
///    pocházejí jen z naměřených dat — viz `data/models/delayed_absorption.dart`.
class DelayedAbsorptionApiClient {
  DelayedAbsorptionApiClient({required this.dio});

  final Dio dio;

  static String _path(int mealId) => '/api/v1/meals/$mealId/delayed-absorption';

  /// Co appka naměřila + co řekl uživatel + proč případně mlčí.
  ///
  /// [portions] (2026-09-22) = KOLIK toho pacient snědl. Když se pošle, server
  /// vrátí `avgSecondDose` PŘEPOČTENÝ na tuhle porci
  /// (`secondDoseBasis == SecondDoseBasis.scaledToPortion`) — tímtéž výpočtem,
  /// jaký dělá `/bolus-calculator/suggest`. ⛔ Bez něj číslo přepočtené NENÍ
  /// (`unscaled_no_portion_context`) a ⛔ nesmí se vydávat za číslo pro porci.
  /// Volá to připomínka pizza efektu po změně porce.
  ///
  /// [timeout] přebije výchozí Dio timeouty — pro volající, kteří si nemůžou
  /// dovolit čekat (připomínka). ⛔ Není to jediná pojistka: tvrdou mez drží
  /// volající přes `Future.timeout`.
  Future<DelayedAbsorptionInfo> get(
    int mealId, {
    double? portions,
    Duration? timeout,
  }) async {
    final r = await dio.get<Map<String, dynamic>>(
      _path(mealId),
      queryParameters:
          portions != null ? <String, dynamic>{'portions': portions} : null,
      options: timeout == null
          ? null
          : Options(receiveTimeout: timeout, sendTimeout: timeout),
    );
    return DelayedAbsorptionInfo.fromJson(r.data ?? const {});
  }

  /// Uloží ruční zadání a vrátí nově sladěný pohled.
  ///
  /// [hasSecondRise] `null` = „beru zpět, ať rozhoduje měření";
  /// `false` = „tohle jídlo druhý vzestup NEMÁ" (vědomé popření).
  /// [acknowledgeMeasurement] `true` = „viděl(a) jsem, co appka naměřila,
  /// a zůstávám u svého" — umlčí opakované hlášení rozporu, dokud se MĚŘENÍ
  /// nezmění.
  Future<DelayedAbsorptionInfo> set(
    int mealId, {
    required bool? hasSecondRise,
    int? delayMin,
    bool acknowledgeMeasurement = false,
  }) async {
    final r = await dio.put<Map<String, dynamic>>(
      _path(mealId),
      data: <String, dynamic>{
        'has_second_rise': hasSecondRise,
        'delay_min': delayMin,
        'acknowledge_measurement': acknowledgeMeasurement,
      },
    );
    return DelayedAbsorptionInfo.fromJson(r.data ?? const {});
  }
}
