// ⭐ RUN5-NAL N16 (31. 10. 2026): Shrnutí průvodce ukazovalo jen CGM,
// oprávnění, ICR, cíl, prahy a pero. Kroky ISF (profil), Čím léčím hypo,
// Zásoby, Termín kontroly a Hodinky / prsten se v něm neobjevily, i když
// je člověk vyplnil ⇒ nevěděl, jestli se uložily.
//
// Tady se ty hodnoty jen PŘEČTOU (každá zvlášť, fail-safe): hodnota / „není
// vyplněno" / „nezjištěno" (DK11 — chybějící ≠ 0, nezjištěné ≠ nevyplněné).
// ⛔ Nic se nezapisuje, nic se nepočítá, výpočet dávky se nemění.
import 'package:flutter/foundation.dart';

import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

/// Jedna hodnota shrnutí: [znamo] `false` = nepodařilo se zjistit.
@immutable
class UdajShrnuti<T> {
  const UdajShrnuti.znamo(this.hodnota) : znamo = true;
  const UdajShrnuti.nezjisteno()
      : hodnota = null,
        znamo = false;

  /// `null` při [znamo] = vědomě nevyplněno.
  final T? hodnota;
  final bool znamo;
}

/// Hodnoty dalších kroků průvodce pro Shrnutí.
@immutable
class DalsiUdajeShrnuti {
  const DalsiUdajeShrnuti({
    required this.isfMmol,
    required this.polozkyHypo,
    required this.pocetZasob,
    required this.terminKontroly,
    required this.nositelne,
  });

  /// Ruční ISF z profilu (mmol/L na 1 U).
  final UdajShrnuti<double> isfMmol;

  /// Názvy položek „Čím léčím hypo" (prázdné ⇒ hodnota `null`).
  final UdajShrnuti<List<String>> polozkyHypo;

  /// Počet položek v Zásobách (0 ⇒ hodnota `null`).
  final UdajShrnuti<int> pocetZasob;

  /// Termín příští kontroly.
  final UdajShrnuti<DateTime> terminKontroly;

  /// Názvy hodinek / prstenu, které člověk používá (záměr „používám").
  final UdajShrnuti<List<String>> nositelne;
}

/// Zjišťování pro widget testy podstrčitelné.
typedef DalsiUdajeLoader = Future<DalsiUdajeShrnuti> Function();

Future<UdajShrnuti<T>> _zjisti<T>(Future<T?> Function() f) async {
  try {
    return UdajShrnuti<T>.znamo(await f());
  } catch (e) {
    debugPrint('[wizard] shrnutí: údaj se nepodařilo zjistit: $e');
    return UdajShrnuti<T>.nezjisteno();
  }
}

/// Produkční zjišťování — každý údaj zvlášť a fail-safe.
Future<DalsiUdajeShrnuti> nactiDalsiUdajeShrnuti() async {
  final isf = await _zjisti<double>(() async {
    if (!getIt.isRegistered<ProfileRepository>()) {
      throw StateError('ProfileRepository není registrován');
    }
    final p = await getIt<ProfileRepository>().getProfile();
    final v = p?['isf_manual'];
    return v is num && v > 0 ? v.toDouble() : null;
  });
  final hypo = await _zjisti<List<String>>(() async {
    if (!getIt.isRegistered<RescueCatalogService>()) {
      throw StateError('RescueCatalogService není registrován');
    }
    final items = await getIt<RescueCatalogService>().items();
    final jmena = [
      for (final i in items) i.name.isEmpty ? i.unitLabel : i.name,
    ];
    return jmena.isEmpty ? null : jmena;
  });
  final zasoby = await _zjisti<int>(() async {
    if (!getIt.isRegistered<SuppliesRepository>()) {
      throw StateError('SuppliesRepository není registrován');
    }
    final n = (await getIt<SuppliesRepository>().list()).length;
    return n == 0 ? null : n;
  });
  final termin = await _zjisti<DateTime>(() async {
    if (!getIt.isRegistered<UserSettingsService>()) {
      throw StateError('UserSettingsService není registrován');
    }
    return getIt<UserSettingsService>().getNextAppointmentAt();
  });
  final nositelne = await _zjisti<List<String>>(() async {
    final cache = WearableIntentCache.instance;
    await cache.reload(force: true);
    if (!cache.hasCache) throw StateError('záměry hodinek nejsou známé');
    final pouzivam = [
      for (final k in kWearableIntentKeys)
        if (cache.intentFor(k) == WearableIntent.use)
          WearableSourceIds.label(k),
    ];
    return pouzivam.isEmpty ? null : pouzivam;
  });
  return DalsiUdajeShrnuti(
    isfMmol: isf,
    polozkyHypo: hypo,
    pocetZasob: zasoby,
    terminKontroly: termin,
    nositelne: nositelne,
  );
}
