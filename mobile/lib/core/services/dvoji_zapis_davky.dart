// ⭐ U14 / E4 A (D3, rozhodnutí majitele 18. 10. 2026): sken pera NFC do
// 30 min od RUČNĚ zapsané podobné dávky ⇒ appka se ZEPTÁ „Je to tatáž
// dávka…?" ⛔ Nic se nesloučí ani nesmaže samo.
//
//  * „Ano, je to tatáž" ⇒ zůstane záznam z pera (přesný čas i množství),
//    ruční se smaže EXISTUJÍCÍ cestou smazání z historie (tombstone + sync).
//  * „Ne, jsou to dvě dávky" ⇒ zůstanou obě a dvojice se zapamatuje, ať se
//    appka neptá znovu a historie ji nezvýrazňuje.
//  * Dialog zavřený bez volby ⇒ zůstanou obě a historie dvojici zvýrazní
//    (DK11 — nic nezmizí potichu, nic se nerozhodne potichu).
//
// ⛔ Výpočet IOB ani dávky se tu nemění — mění se jen to, KTERÉ záznamy
// existují, a to jen výslovnou volbou uživatele.
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';

/// Okno mezi časem ruční dávky a časem dávky z pera (obousměrně).
const Duration kDvojiZapisOkno = Duration(minutes: 30);

/// Max. rozdíl množství (U), aby šlo o „podobnou" dávku.
const double kDvojiZapisTolerance = 0.5;

/// Ruční dávka (formulář), ⛔ ne dávka z pera.
bool jeRucniDavka(InsulinDoseRow r) =>
    r.source == 'manual' && (r.penSerial == null || r.penSerial!.isEmpty);

/// Dávka z pera (NFC).
bool jeDavkaZPera(InsulinDoseRow r) =>
    r.penSerial != null && r.penSerial!.isNotEmpty;

/// Čisté pravidlo „podobná dávka": |Δ| ≤ 0,5 U, |Δt| ≤ 30 min a stejný typ
/// inzulinu, je-li u obou známý.
bool moznaTatazDavka({
  required double rucniU,
  required String? rucniTyp,
  required DateTime rucniCas,
  required double peroU,
  required String? peroTyp,
  required DateTime peroCas,
}) {
  if ((rucniU - peroU).abs() > kDvojiZapisTolerance + 1e-9) return false;
  if (rucniCas.difference(peroCas).abs() > kDvojiZapisOkno) return false;
  final a = rucniTyp?.trim() ?? '';
  final b = peroTyp?.trim() ?? '';
  if (a.isNotEmpty && b.isNotEmpty && a != b) return false;
  return true;
}

/// Klíč dvojice: ruční `localUuid` + klíč (`idempotencyKey`) dávky z pera.
String klicDvojiceDavek({
  required String rucniLocalUuid,
  required String peroKlic,
}) =>
    '$rucniLocalUuid|$peroKlic';

/// Jedna dvojice k dotazu.
class DvojiZapisKandidat {
  const DvojiZapisKandidat({required this.rucni, required this.pero});

  final InsulinDoseRow rucni;
  final InsulinDose pero;

  String get klic => klicDvojiceDavek(
        rucniLocalUuid: rucni.localUuid,
        peroKlic: pero.idempotencyKey,
      );
}

/// Zapamatované odpovědi „Ne, jsou to dvě dávky" (osobní data účtu —
/// maže je úklid při přepnutí účtu).
class DvojiZapisVolby {
  DvojiZapisVolby._();

  static const String prefKlic = 'u14_dvoji_zapis_dve_davky_v1';

  /// Strop seznamu (nejstarší vypadnou) — jen ochrana před bobtnáním.
  static const int maxPolozek = 300;

  static Set<String> dveDavky(SharedPreferences prefs) {
    try {
      return (prefs.getStringList(prefKlic) ?? const <String>[]).toSet();
    } catch (_) {
      return <String>{};
    }
  }

  static Future<void> ulozDveDavky(
    SharedPreferences prefs,
    String klic,
  ) async {
    final seznam = <String>[
      ...(prefs.getStringList(prefKlic) ?? const <String>[])
          .where((k) => k != klic),
      klic,
    ];
    final orez = seznam.length > maxPolozek
        ? seznam.sublist(seznam.length - maxPolozek)
        : seznam;
    await prefs.setStringList(prefKlic, orez);
  }
}

/// Najde ke každé NOVĚ uložené dávce z pera nejbližší ruční podobnou dávku.
/// Každá ruční dávka se nabídne nejvýš jednou; [vyloucitKlice] (např.
/// prostřiky označené automaticky) a už zodpovězené „dvě dávky" se přeskočí.
Future<List<DvojiZapisKandidat>> najdiDvojiZapisy({
  required InsulinDoseDao dao,
  required List<InsulinDose> noveZPera,
  Set<String> vyloucitKlice = const <String>{},
  Set<String> dveDavky = const <String>{},
}) async {
  final vysledek = <DvojiZapisKandidat>[];
  final pouziteRucni = <int>{};
  for (final p in noveZPera) {
    if (vyloucitKlice.contains(p.idempotencyKey)) continue;
    final okoli = await dao.getByTimeRange(
      from: p.timestamp.subtract(kDvojiZapisOkno),
      to: p.timestamp.add(kDvojiZapisOkno),
    );
    final kandidati = okoli
        .where(
          (r) =>
              !r.isDeleted &&
              !r.isPrime &&
              jeRucniDavka(r) &&
              !pouziteRucni.contains(r.localId) &&
              !dveDavky.contains(
                klicDvojiceDavek(
                  rucniLocalUuid: r.localUuid,
                  peroKlic: p.idempotencyKey,
                ),
              ) &&
              moznaTatazDavka(
                rucniU: r.amount,
                rucniTyp: r.insulinType,
                rucniCas: r.timestamp,
                peroU: p.amount,
                peroTyp: p.insulinType,
                peroCas: p.timestamp,
              ),
        )
        .toList()
      ..sort(
        (a, b) => a.timestamp
            .difference(p.timestamp)
            .abs()
            .compareTo(b.timestamp.difference(p.timestamp).abs()),
      );
    if (kandidati.isEmpty) continue;
    pouziteRucni.add(kandidati.first.localId);
    vysledek.add(DvojiZapisKandidat(rucni: kandidati.first, pero: p));
  }
  return vysledek;
}

/// Historie: `localId` → `localId` druhého záznamu nevyřešené dvojice
/// „ruční + pero" (podobná dávka do 30 min). Dvojice zodpovězené „Ne, jsou
/// to dvě dávky" se nezvýrazňují. ⛔ Nic se tu nemaže — jen zvýraznění.
Map<int, int> nevyreseneDvojiZapisy(
  Iterable<InsulinDoseRow> davky, {
  Set<String> dveDavky = const <String>{},
}) {
  final platne =
      davky.where((d) => !d.isDeleted && !d.isPrime).toList(growable: false);
  final rucni = platne.where(jeRucniDavka).toList();
  final zPera = platne.where(jeDavkaZPera).toList();
  final vysledek = <int, int>{};
  for (final p in zPera) {
    InsulinDoseRow? nejblizsi;
    for (final r in rucni) {
      if (vysledek.containsKey(r.localId)) continue;
      if (dveDavky.contains(
        klicDvojiceDavek(rucniLocalUuid: r.localUuid, peroKlic: p.idempotencyKey),
      )) {
        continue;
      }
      if (!moznaTatazDavka(
        rucniU: r.amount,
        rucniTyp: r.insulinType,
        rucniCas: r.timestamp,
        peroU: p.amount,
        peroTyp: p.insulinType,
        peroCas: p.timestamp,
      )) {
        continue;
      }
      if (nejblizsi == null ||
          r.timestamp.difference(p.timestamp).abs() <
              nejblizsi.timestamp.difference(p.timestamp).abs()) {
        nejblizsi = r;
      }
    }
    if (nejblizsi != null) {
      vysledek[p.localId] = nejblizsi.localId;
      vysledek[nejblizsi.localId] = p.localId;
    }
  }
  return vysledek;
}
