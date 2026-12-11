import 'package:mobile/data/local/app_database.dart';

/// ⭐ U2-3 (7. 10. 2026): JEDNO pravidlo „je tenhle záznam jídla výskytem
/// tohohle jídla z katalogu?" — pro historii v kartě návrhu dávky
/// (`_InlineMealHistory`, carousel) i pro detail jídla z katalogu.
///
/// Proč: `meal_events.meal_id` je po FOOD05 LOKÁLNÍ PK katalogu, ale
///  * karta návrhu dostávala SERVEROVÉ id (`/suggest` ho potřebuje) a
///    porovnávala ho s lokálním PK ⇒ rýže (server 7) ukázala pizzu
///    (lokálně 7); id 0 (jídlo bez serverového id) ukázalo všechna jídla
///    mimo katalog,
///  * staré řádky z doby před FOOD05 mají v `meal_id` SERVEROVÉ id,
///  * shoda jen podle názvu brala i jiné jídlo se stejným jménem
///    (dva „Guláše").
///
/// Pravidla (⛔ nic se nehádá):
///  * jídlo bez lokálního PK ([localMealId] `null` / `≤ 0`) ⇒ nic (volající
///    sekci skryje a řekne proč — DK11),
///  * `meal_id == 0` ⇒ ⛔ nikdy (jídlo mimo katalog, nejde přiřadit),
///  * `meal_id < 0` ⇒ značka ze syncu = serverové id `-meal_id`; výskyt,
///    když se rovná [serverMealId],
///  * `meal_id > 0` a rovná se [localMealId] (nový řádek) NEBO
///    [serverMealId] (starý řádek se serverovým id) ⇒ výskyt jen tehdy,
///    když SEDÍ i název (`meal_name_snapshot`, bez ohledu na velikost
///    písmen a okrajové mezery). Číslo samo nestačí, protože u starých
///    řádků může být serverovým id JINÉHO jídla,
///  * cokoli jiného (jen stejný název, jiné id) ⇒ ⛔ ne. (⭐ F1-3: takové
///    záznamy ukáže [vyskytyJidlaVcetneNazvu] ZVLÁŠŤ se štítkem
///    „podle názvu" — tady se nepočítají jako výskyt podle id.)
bool jeVyskytemJidla({
  required int zaznamMealId,
  required String zaznamNazev,
  required int? localMealId,
  required int? serverMealId,
  required String nazevJidla,
}) {
  if (localMealId == null || localMealId <= 0) return false;
  if (zaznamMealId == 0) return false;
  final server =
      (serverMealId != null && serverMealId > 0) ? serverMealId : null;
  if (zaznamMealId < 0) {
    return server != null && -zaznamMealId == server;
  }
  final cisloSedi = zaznamMealId == localMealId || zaznamMealId == server;
  if (!cisloSedi) return false;
  return _norm(zaznamNazev) == _norm(nazevJidla);
}

String _norm(String s) => s.trim().toLowerCase();

/// Výskyty jídla z [zaznamy] podle [jeVyskytemJidla], od nejnovějšího.
List<MealEventRow> vyskytyJidla(
  Iterable<MealEventRow> zaznamy, {
  required int? localMealId,
  required int? serverMealId,
  required String nazevJidla,
}) {
  return zaznamy
      .where(
        (e) => jeVyskytemJidla(
          zaznamMealId: e.mealId,
          zaznamNazev: e.mealNameSnapshot,
          localMealId: localMealId,
          serverMealId: serverMealId,
          nazevJidla: nazevJidla,
        ),
      )
      .toList()
    ..sort((a, b) => b.eventTime.compareTo(a.eventTime));
}

/// ⭐ F1-3 (rozhodnutí majitele 7. 10. 2026 „b"): jeden řádek historie
/// a jestli se k jídlu přiřadil JEN podle názvu (UI ho tak označí).
class VyskytJidla {
  const VyskytJidla(this.zaznam, {required this.jenPodleNazvu});

  final MealEventRow zaznam;

  /// `true` = shoda jen podle názvu (ne podle id) ⇒ štítek „podle názvu".
  final bool jenPodleNazvu;
}

/// ⭐ F1-3: shoda JEN podle názvu (velikost písmen a okrajové mezery se
/// nepočítají, jako v [jeVyskytemJidla]). ⛔ `meal_id == 0` nikdy (jídlo
/// mimo katalog), ⛔ prázdný název nikdy. Jiný název (rýže × pizza) ⇒ ne.
bool jeShodaJenPodleNazvu({
  required int zaznamMealId,
  required String zaznamNazev,
  required String nazevJidla,
}) {
  if (zaznamMealId == 0) return false;
  final nazev = _norm(nazevJidla);
  if (nazev.isEmpty) return false;
  return _norm(zaznamNazev) == nazev;
}

/// ⭐ F1-3: historie jídla pro VŠECHNA místa, kde se ukazuje (karta návrhu
/// dávky inline + carousel, detail jídla z katalogu).
///
/// Majitel chce historii i u potravin ze skeneru / databáze — každý sken
/// zakládá v katalogu NOVOU položku, takže podle id se dřívější skeny
/// nenajdou. Proto:
///  1. nejdřív výskyty podle id ([jeVyskytemJidla], pravidlo U2-3) — mají
///     přednost a ⛔ neoznačují se,
///  2. pak ostatní záznamy se STEJNÝM názvem ([jeShodaJenPodleNazvu]) —
///     označené [VyskytJidla.jenPodleNazvu] (může jít o jinou potravinu
///     stejného jména; UI to řekne),
///  každá skupina od nejnovějšího.
/// [vynechatLocalUuid] = právě zapsané jídlo (karta po záznamu z karty
/// potraviny) — není to „dřívější výskyt".
/// ⛔ Jen zobrazení — `mealId` pro `/suggest`, výpočet dávky ani sync se
/// tím nemění.
List<VyskytJidla> vyskytyJidlaVcetneNazvu(
  Iterable<MealEventRow> zaznamy, {
  required int? localMealId,
  required int? serverMealId,
  required String nazevJidla,
  String? vynechatLocalUuid,
}) {
  final podleId = <MealEventRow>[];
  final podleNazvu = <MealEventRow>[];
  for (final e in zaznamy) {
    if (vynechatLocalUuid != null && e.localUuid == vynechatLocalUuid) {
      continue;
    }
    if (jeVyskytemJidla(
      zaznamMealId: e.mealId,
      zaznamNazev: e.mealNameSnapshot,
      localMealId: localMealId,
      serverMealId: serverMealId,
      nazevJidla: nazevJidla,
    )) {
      podleId.add(e);
    } else if (jeShodaJenPodleNazvu(
      zaznamMealId: e.mealId,
      zaznamNazev: e.mealNameSnapshot,
      nazevJidla: nazevJidla,
    )) {
      podleNazvu.add(e);
    }
  }
  int odNejnovejsiho(MealEventRow a, MealEventRow b) =>
      b.eventTime.compareTo(a.eventTime);
  podleId.sort(odNejnovejsiho);
  podleNazvu.sort(odNejnovejsiho);
  return [
    for (final e in podleId) VyskytJidla(e, jenPodleNazvu: false),
    for (final e in podleNazvu) VyskytJidla(e, jenPodleNazvu: true),
  ];
}

// ⭐ F1-5 (K-U2-3, 7. 10. 2026): text „historie se tady neukazuje" je v ARB
// (`historieJidlaNedostupna`, cs / en / sk) — dřív tu byla konstanta
// natvrdo česky. U3-5 (8. 10. 2026): CZ i SK vyká (rozhodnutí majitele).
