import 'dart:async';

import 'package:drift/drift.dart' show BooleanExpressionOperators, Value;
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/core/services/pen_auto_prime_service.dart'; // PROSTŘIK-AUTO
import 'package:mobile/core/services/pen_auto_prime_settings.dart'; // PROSTŘIK-AUTO
import 'package:mobile/core/services/insulin_dose_reminder_service.dart'; // OPR-1
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/user_settings_service.dart'; // PROSTŘIK-AUTO
import 'package:mobile/core/services/dvoji_zapis_davky.dart'; // U14 / E4
import 'package:shared_preferences/shared_preferences.dart'; // U14 / E4
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/meal_occurrence_view.dart';
import 'package:mobile/presentation/widgets/prostriky_ve_vypisu.dart'; // B7
import 'package:mobile/presentation/widgets/pizza_davka_dotaz_karta.dart'; // B8.2
import 'package:mobile/presentation/widgets/tab_back_handler.dart'
    show TabNavigace; // B7: opuštění obrazovky
import 'package:mobile/presentation/pages/record_history/record_history_cubit.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart'
    show kPenScanMatchWindow; // O29 (c): stejné okno dvojice jako po skenu

// ─── V2a-M2 (M05/M19/M29/FOOD05/FOOD01): logika mimo widgety, ať jde testovat ──

/// Horní mez opravy množství dávky — TÁŽ, kterou server hlídá u opravy
/// (PATCH `le=100`, batch `edited_amount_exceeds_100_units`, V2a-A1). Bez ní
/// by oprava nad 100 U visela ve frontě navždy odmítaná. ⛔ Nejde o nový práh.
const double kMaxOpravaDavkyU = 100.0;

/// Text chyby u pole „Dávka (U)" v opravě, nebo `null` = v pořádku.
/// Čárka i tečka (Q2i); nesmysl ⇒ hláška a zablokované uložení.
String? chybaOpravyDavky(String text, AppLocalizations l10n) {
  final chyba = chybaLokalizovanehoCisla(text);
  if (chyba != null) return chyba;
  final hodnota = parseLocalizedPositive(text);
  if (hodnota == null) return neplatneCisloHlaska;
  if (hodnota > kMaxOpravaDavkyU) {
    return l10n.recordHistoryDoseEditMax;
  }
  return null;
}

/// 🔴 DK11 / N10 kolo 2 (31. 10. 2026): množství v úpravě léčby hypo.
/// Dřív `double.tryParse(text)` ⇒ „2,5" = `null` a uložilo se POTICHU bez
/// množství. Teď čárka i tečka (stejný parser jako jinde, Q2i); prázdné pole
/// = množství neuvedeno (jako dřív); `0` projde (jako dřív). Nesmysl ⇒ chyba
/// pole a zablokované „Uložit" — ⛔ nic se neztratí potichu.
String? chybaMnozstviLecbyHypo(String text) => chybaLokalizovanehoCisla(
      text,
      prazdnePovoleno: true,
      nulaPovolena: true,
    );

/// Hodnota k uložení: `null` jen u PRÁZDNÉHO pole (množství neuvedeno).
/// ⚠️ Volat až po [chybaMnozstviLecbyHypo] == `null`.
double? mnozstviLecbyHypoZTextu(String text) =>
    text.trim().isEmpty ? null : parseLocalizedNumber(text, nulaPovolena: true);

/// ⭐ M36 (V4-B): počáteční rozsah pro `showDateRangePicker` oříznutý do
/// [firstDate]..[lastDate] (po dnech). Rozsah úplně mimo ⇒ `null` (kalendář
/// se otevře bez předvýběru, ⛔ nespadne).
@visibleForTesting
DateTimeRange? pocatecniRozsahKalendare({
  required DateTime od,
  required DateTime doKdy,
  required DateTime firstDate,
  required DateTime lastDate,
}) {
  DateTime den(DateTime d) => DateTime(d.year, d.month, d.day);
  final prvni = den(firstDate);
  final posledni = den(lastDate);
  var start = den(od);
  var end = den(doKdy);
  if (start.isBefore(prvni)) start = prvni;
  if (end.isAfter(posledni)) end = posledni;
  if (end.isBefore(start)) return null;
  return DateTimeRange(start: start, end: end);
}

/// ⭐ V2b-5 / O62 (V4-B): čas záznamu jídla smí být nejvýš 5 min v budoucnu
/// — víc server odmítne (422) a úprava by zůstala viset ve frontě
/// (stejný vzor jako dávka, tam +2 min). Vrací text chyby, nebo `null`.
@visibleForTesting
String? chybaCasuJidla(
  DateTime cas,
  AppLocalizations l10n, {
  DateTime? now,
}) {
  final ted = now ?? DateTime.now();
  if (cas.isAfter(ted.add(const Duration(minutes: 5)))) {
    return l10n.recordHistoryMealTimeFuture;
  }
  return null;
}

/// Typy inzulinu, které server u dávky přijme (backend `InsulinTypeLiteral`).
const Set<String> kServeroveTypyInzulinu = <String>{
  'rapid',
  'long',
  'slow',
  'mixed',
};

/// 🔴 V2a-OPRAVY (revize V2a, nález 1): výchozí typ v opravě dávky = PŮVODNÍ
/// typ dávky. Dřív se `mixed`/`slow` „normalizoval" na `rapid` ⇒ jakákoli
/// oprava (i jen čas nebo prostřik) poslala `update_existing` s `rapid`,
/// server typ přepsal a bazál/mix se začal počítat do IOB jako bolus
/// (návrhy nižší). Na `rapid` se spadne jen u typu, který server nezná
/// (tak jako dřív — neznámý typ by server odmítl celým požadavkem).
@visibleForTesting
String vychoziTypOpravyDavky(String puvodniTyp) =>
    kServeroveTypyInzulinu.contains(puvodniTyp) ? puvodniTyp : 'rapid';

/// Položky výběru typu v opravě dávky: rychlý + pomalý a navíc PŮVODNÍ typ
/// dávky, když je jiný (`mixed`/`slow`) — ať ho výběr umí ukázat a oprava
/// ho nezmění, dokud ho uživatel sám nepřepne.
@visibleForTesting
List<String> typyOpravyDavky(String puvodniTyp) {
  final vychozi = vychoziTypOpravyDavky(puvodniTyp);
  return <String>[
    'rapid',
    'long',
    if (vychozi != 'rapid' && vychozi != 'long') vychozi,
  ];
}

String _popisTypuOpravy(String typ, AppLocalizations l10n) => switch (typ) {
      'rapid' => l10n.recordHistoryTypeRapid,
      'long' => l10n.recordHistoryTypeLong,
      'mixed' => l10n.recordHistoryTypeMixed,
      'slow' => l10n.recordHistoryTypeSlow,
      _ => typ,
    };

/// ⭐ M05 / Q2a: uloží opravu dávky do TRVALÉ fronty (`pending_update`).
/// ⛔ Žádný jednorázový PATCH — ten se offline ztratil a server zůstal na
/// starém množství (8 U místo 3 U ⇒ oběd 60 g ~0,4 U místo ~3,9 U). Odeslání
/// obstará sync podle kontraktu V2a-A1. Vrací text chyby, nebo `null`.
@visibleForTesting
Future<String?> ulozitOpravuDavky({
  required InsulinDoseDao dao,
  required InsulinDoseRow dose,
  required String amountText,
  required String insulinType,
  required DateTime timestamp,
  required bool isPrime,
  required AppLocalizations l10n,
}) async {
  final chyba = chybaOpravyDavky(amountText, l10n);
  if (chyba != null) return chyba;
  // Server odmítne čas víc než 2 min v budoucnu CELÝM požadavkem (422) —
  // taková oprava by ve frontě blokovala i ostatní dávky.
  if (timestamp.isAfter(DateTime.now().add(const Duration(minutes: 2)))) {
    return l10n.recordHistoryDoseTimeFuture;
  }
  final amount = parseLocalizedPositive(amountText)!;
  await dao.updateDoseFields(
    localId: dose.localId,
    amount: amount,
    insulinType: insulinType,
    timestamp: timestamp,
    isPrime: isPrime,
  );
  // ⭐ OPR-1 bod 2 (NOC-B11-01): oprava dávky, která zrušila dnešní
  // připomínku (čas mimo okno, jiný typ, prostřik…), zrušení vrátí.
  // ⛔ Nikdy nehází — opravu dávky neshodí.
  await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(dao, dose);
  return null;
}

/// ⭐ M29 / Q2f: smazání dávky z detailu = tombstone (`isDeleted`,
/// `syncStatus = 'deleted'`). Funguje i bez signálu — dávka hned zmizí
/// z historie i IOB a smazání odejde při dalším syncu. Dřív se lokálně
/// nesmazalo NIC a bez sítě se nesmazalo vůbec.
/// ⭐ U14 / E4: tutéž cestu používá dotaz „Je to tatáž dávka?" po skenu pera
/// (`pen_scan_helper.dart`) ⇒ už není jen pro testy.
/// ⭐ U14 / E4: EXISTUJÍCÍ potvrzení smazání dávky z historie („Smazat
/// inzulín?" · Zrušit / Smazat). `true` = uživatel potvrdil „Smazat";
/// Zrušit / zavření mimo dialog ⇒ `false` (nic se nestane).
Future<bool> potvrditSmazaniDavky(BuildContext context) async {
  final ano = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const Key('potvrzeni_smazani_davky'),
      title: const Text('Smazat inzulín?'),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx, false),
          child: const Text('Zrušit'),
        ),
        TextButton(
          key: const Key('potvrzeni_smazani_davky_smazat'),
          onPressed: () => Navigator.pop(ctx, true),
          child: Text('Smazat', style: TextStyle(color: context.gb.bad)),
        ),
      ],
    ),
  );
  return ano ?? false;
}

Future<void> smazatDavkuZHistorie({
  required InsulinDoseDao dao,
  required InsulinDoseRow dose,
}) async {
  await dao.markDeletedLocally(dose.localId);
  // ⭐ OPR-1 bod 2 (NOC-B11-01): smazaná dávka, která zrušila dnešní
  // připomínku ⇒ připomínka zase přijde. ⛔ Nikdy nehází.
  await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(dao, dose);
}

/// ⭐ FOOD05 / Q12 A: serverové id katalogového jídla pro dotaz na druhou
/// (pizza) dávku po změně porce, nebo `null` = nejasné ⇒ nenabízet.
/// Rozhodnutí dělá `PizzaEffectReminderService.serverMealIdProZaznam`.
@visibleForTesting
Future<int?> serverMealIdProUpravuJidla({
  required MealDao mealDao,
  required MealEventRow meal,
}) async {
  if (meal.mealId <= 0) {
    return PizzaEffectReminderService.serverMealIdProZaznam(
      eventMealId: meal.mealId,
      mealNameSnapshot: meal.mealNameSnapshot,
    );
  }
  final jakoLokalni = await mealDao.getById(meal.mealId);
  final jakoServerove = await mealDao.findByServerId(meal.mealId);
  return PizzaEffectReminderService.serverMealIdProZaznam(
    eventMealId: meal.mealId,
    mealNameSnapshot: meal.mealNameSnapshot,
    jakoLokalniId: jakoLokalni == null
        ? null
        : (
            localId: jakoLokalni.id,
            serverId: jakoLokalni.serverId,
            name: jakoLokalni.name,
          ),
    jakoServeroveId: jakoServerove == null
        ? null
        : (
            localId: jakoServerove.id,
            serverId: jakoServerove.serverId,
            name: jakoServerove.name,
          ),
  );
}

/// Best-effort sync hned po změně (online ⇒ oprava/smazání odejde hned;
/// offline ⇒ `sync()` skončí „offline" a fronta počká).
void _spustitSyncNaPozadi() {
  final getIt = GetIt.instance;
  if (!getIt.isRegistered<SyncService>()) return;
  unawaited(
    getIt<SyncService>().sync().then<void>(
          (_) {},
          onError: (Object e) => debugPrint('[History] sync: $e'),
        ),
  );
}

// ─── V2b-M1 (FOOD04, M30, V2a-1/O29): logika mimo widgety, ať jde testovat ──

/// ⭐ FOOD04 / Q11: úprava porce a času záznamu jídla v historii.
/// Dřív se zapsala lokálně a zkusil se JEDEN PUT „fire-and-forget" —
/// bez signálu propadl a další pull vrátil starou porci (oběd 2 → 1 porce
/// ⇒ historie „na 1 porci 6 U", návrh 6 U místo 3 U). Teď:
///  * záznam, který server zná (`serverId`) ⇒ `pending_update` + položka
///    `update` ve frontě ⇒ odešle sync (i později) a pull ji nepřepíše,
///  * záznam, který ještě neodešel ⇒ zůstává `pending`; jeho založení
///    (fronta `create`) už nese nové hodnoty.
@visibleForTesting
Future<void> ulozitUpravuJidla({
  required AppDatabase db,
  required MealEventRow meal,
  required double porce,
  required DateTime cas,
}) {
  final znamyServeru = meal.serverId != null;
  return db.transaction(() async {
    await db.mealEventDao.updateFieldsByLocalId(
      meal.localId,
      MealEventsTableCompanion(
        portionValue: Value(porce),
        eventTime: Value(cas),
        updatedAtLocal: Value(DateTime.now()),
        syncStatus: Value(
          znamyServeru ? SyncService.stavCekaUpravaJidla : 'pending',
        ),
      ),
    );
    if (!znamyServeru) {
      // ⭐ U2-2 (7. 10. 2026): záznam, jehož ZALOŽENÍ server trvale odmítl
      // (dead-letter), dostane po opravě novou šanci — panel „Vyžaduje
      // pozornost" radí „otevři jídlo a ulož znovu" a dřív to nepomohlo
      // (položka zůstala vyřazená z fronty).
      await db.syncQueueDao.vratitPolozkuDoFronty(
        entityType: 'meal_event',
        entityLocalUuid: meal.localUuid,
      );
      return;
    }
    // Jedna čerstvá položka `update` na záznam (odešle aktuální hodnoty);
    // starší — i trvale odmítnutou — nahradí, jde o novou úpravu.
    await (db.delete(db.syncQueueTable)
          ..where(
            (t) =>
                t.entityType.equals('meal_event') &
                t.entityLocalUuid.equals(meal.localUuid) &
                t.operation.equals(SyncService.operaceUprava),
          ))
        .go();
    await db.syncQueueDao.enqueue(
      entityType: 'meal_event',
      entityLocalUuid: meal.localUuid,
      operation: SyncService.operaceUprava,
    );
  });
}

/// ⭐ M30 / Q4 A: ruční přiřazení dávky k jídlu ([jidlo] = `null` ⇒
/// odpárovat) jako ZÁMĚR ve frontě. Odešle ho sync, až mají dávka i jídlo
/// serverové id (i když je teď bez signálu, nebo jídlo ještě neodešlo).
/// Dřív se u jídla bez `serverId` lokálně zapsalo `null` (= odpárování)
/// a PATCH se bez `serverId` dávky vůbec nezkusil.
@visibleForTesting
Future<void> ulozitRucniVazbu({
  required InsulinDoseDao dao,
  required InsulinDoseRow dose,
  required MealEventRow? jidlo,
}) {
  return dao.ulozitZamerVazby(
    dose: dose,
    mealEventLocalUuid: jidlo?.localUuid,
    mealEventServerId: jidlo?.serverId,
  );
}

/// Hláška po ručním přiřazení. ⛔ Nesmí slibovat nic, co se nestane:
/// záměr je ve trvalé frontě ⇒ „odešle se při synchronizaci" je pravda
/// (i bez signálu; do té doby dávka v historii ukazuje „čeká na odeslání").
@visibleForTesting
String textPoRucniVazbe({
  required String? nazevJidla,
  required String? puvodniJidlo,
  required AppLocalizations l10n,
}) {
  if (nazevJidla != null) {
    return l10n.recordHistoryLinkedTo(nazevJidla);
  }
  return puvodniJidlo != null
      ? l10n.recordHistoryUnlinkedFrom(puvodniJidlo)
      : l10n.recordHistoryUnlinked;
}

/// U3-3 / PA-6 (2026-10-08): časování dávky pod jídlem v Deníku
/// ([offsetMin] = dávka − jídlo v minutách). Dřív natvrdo česky.
@visibleForTesting
String textCasovaniDavkyUJidla(int offsetMin, AppLocalizations l10n) {
  if (offsetMin < -5) return l10n.mealDetailPreBolus(offsetMin.abs());
  if (offsetMin <= 5) return l10n.mealDetailAtMeal;
  return '+$offsetMin min';
}

/// U3-3 / PA-6: typ dávky pod jídlem (rychlý / pomalý); neznámý typ se
/// ukáže tak, jak je (jako dřív — DK11, nic nezmizí).
@visibleForTesting
String textTypuDavkyUJidla(String insulinType, AppLocalizations l10n) =>
    switch (insulinType) {
      'rapid' => l10n.mealDetailRapid,
      'long' => l10n.mealDetailLong,
      _ => insulinType,
    };

/// Text u dávky, jejíž ruční přiřazení ještě neodešlo.
String? textZameruVazby(StavZameruVazby? stav, AppLocalizations l10n) =>
    switch (stav) {
      StavZameruVazby.cekaPrirazeni => l10n.recordHistoryLinkPending,
      StavZameruVazby.cekaOdparovani => l10n.recordHistoryUnlinkPending,
      StavZameruVazby.odmitnuto => l10n.recordHistoryLinkRejected,
      null => null,
    };

/// ⭐ O29 → a (+ c) / PŘEDAT V2a-1: dávky z pera, které tvoří NEOZNAČENOU
/// dvojici (stejné pero, typ i množství do [kPenScanMatchWindow] — stejné
/// okno jako hláška po skenu). Starý „spolknutý" prostřik se při novém
/// čtení paměti pera uloží jako dávka; hláška ve skenu je vidět jen chvíli
/// ⇒ historie dvojici zvýrazňuje TRVALE, dokud se jeden záznam neoznačí
/// jako prostřik. ⛔ Tahle dvojice se neoznačuje automaticky (O29 b
/// zamítnuto). 🔁 29. 9. 2026 majitel schválil JINÉ, volitelné pravidlo per
/// pero (PROSTŘIK-AUTO, `pen_auto_prime_service.dart`, výchozí vypnuto) —
/// zvýraznění dvojice tím nemizí.
/// Vrací `localId` dávky → počet stejných záznamů ve skupině (2 = dvojice).
@visibleForTesting
Map<int, int> neoznaceneDvojicePera(Iterable<InsulinDoseRow> davky) {
  final kandidati = davky
      .where(
        (d) =>
            !d.isDeleted &&
            !d.isPrime &&
            (d.penSerial?.isNotEmpty ?? false),
      )
      .toList();
  final vysledek = <int, int>{};
  for (final d in kandidati) {
    var pocet = 1;
    for (final o in kandidati) {
      if (o.localId == d.localId) continue;
      if (o.penSerial == d.penSerial &&
          o.insulinType == d.insulinType &&
          o.amount == d.amount &&
          o.timestamp.difference(d.timestamp).abs() <= kPenScanMatchWindow) {
        pocet++;
      }
    }
    if (pocet > 1) vysledek[d.localId] = pocet;
  }
  return vysledek;
}

/// ⭐ U14 / E4: text zvýraznění nevyřešené dvojice „ruční + pero“, nebo
/// `null`, když dávka v žádné není.
@visibleForTesting
String? textDvojihoZapisu({
  required int localId,
  required Map<int, int> dvojiZapis,
  required AppLocalizations l10n,
}) =>
    dvojiZapis.containsKey(localId) ? l10n.u14DvojiZapisHistorie : null;

/// Text zvýraznění dvojice: „2× 2 U do minuty — jeden je nejspíš prostřik,
/// označ ho".
@visibleForTesting
String textDvojicePera({
  required int pocet,
  required double jednotky,
  required AppLocalizations l10n,
}) {
  final u = jednotky == jednotky.roundToDouble()
      ? jednotky.toStringAsFixed(0)
      : jednotky.toString().replaceAll('.', ',');
  return l10n.recordHistoryPenPair(pocet, u);
}

/// 💉 PROSTŘIK-AUTO (29. 9. 2026): popisek prostřiku v dlaždici dávky —
/// „prostřik (automaticky)", když ho označilo pravidlo pera (značka
/// [PenAutoPrimeMark.auto]), jinak „prostřik". `null` = není prostřik.
@visibleForTesting
String? textProstrikuDavky({
  required InsulinDoseRow dose,
  required Map<String, String> znackyProstriku,
  required AppLocalizations l10n,
}) {
  if (!dose.isPrime) return null;
  return znackyProstriku[dose.localUuid] == PenAutoPrimeMark.auto
      ? l10n.recordHistoryPrimeAutoLabel
      : l10n.recordHistoryPrimeLabel;
}

/// M257/M257b: Combined record history page — insulin + meals + rescue (Drift-first).
class RecordHistoryPage extends StatelessWidget {
  const RecordHistoryPage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => RecordHistoryCubit(
        insulinDao: GetIt.instance<InsulinDoseDao>(),
        mealEventDao: GetIt.instance<MealEventDao>(),
        rescueDao: GetIt.instance<RescueEventDao>(),
        bpDao: GetIt.instance<BloodPressureDao>(),
        hba1cDao: GetIt.instance<Hba1cDao>(),
        weightDao: GetIt.instance<WeightDao>(),
        syncService: GetIt.instance<SyncService>(),
        apiClient: GetIt.instance<ApiClient>(),
        // NEW-MOB-05: převod serverového meal_id z hledání na lokální.
        mealDao: GetIt.instance.isRegistered<MealDao>()
            ? GetIt.instance<MealDao>()
            : null,
        // ⭐ U3-1: ruční glykémie (jen zobrazení). Aplikace DAO registruje
        // vždy (`injection.dart`); guard jen pro testy bez něj.
        glucoseDao: GetIt.instance.isRegistered<GlucoseReadingDao>()
            ? GetIt.instance<GlucoseReadingDao>()
            : null,
      ),
      child: const _RecordHistoryView(),
    );
  }
}

class _RecordHistoryView extends StatefulWidget {
  const _RecordHistoryView();
  @override
  State<_RecordHistoryView> createState() => _RecordHistoryViewState();
}

class _RecordHistoryViewState extends State<_RecordHistoryView> {
  final _searchCtrl = TextEditingController();
  String _searchQuery = '';

  /// ⭐ M30 (V2b-M1): nevyřízená ruční přiřazení dávek (lokální UUID dávky
  /// → stav) — dlaždice ukáže „čeká na odeslání".
  late final Stream<Map<String, StavZameruVazby>> _zameryVazby =
      GetIt.instance<InsulinDoseDao>().watchZameryVazby();

  /// 💉 PROSTŘIK-AUTO: značky prostřiků (UUID dávky → auto/reverted).
  Map<String, String> _znackyProstriku = const <String, String>{};

  /// ⭐ U14 / E4: dvojice „ruční + pero“ zodpovězené „Ne, jsou to dvě dávky“.
  Set<String> _dveDavky = const <String>{};

  /// 💉 B7 (M1): volba „Zobrazovat prostřik pera" z Nastavení (živě).
  late final ValueNotifier<bool> _zobrazitProstrik =
      zobrazitProstrikPeraListenable();

  /// 💉 B7 (M1): „zobrazit" v šedém řádku — prostřiky jsou v Deníku vidět
  /// DOČASNĚ, do opuštění obrazovky. ⛔ Volbu v Nastavení nemění.
  bool _prostrikyDocasne = false;

  @override
  void initState() {
    super.initState();
    unawaited(_nactiZnackyProstriku());
    unawaited(_nactiDveDavky()); // U14 / E4
    // 💉 B7 (M1): Deník je záložka v `IndexedStack` (stav přežívá i mimo
    // obrazovku) ⇒ „opuštění obrazovky" = přepnutí záložky.
    TabNavigace.zmenaZalozky.addListener(_poOdchodu);
  }

  void _poOdchodu() {
    // U14 / E4: odpověď „dvě dávky" mohla přibýt po skenu (jiná záložka).
    unawaited(_nactiDveDavky());
    if (_prostrikyDocasne && mounted) {
      setState(() => _prostrikyDocasne = false);
    }
  }

  Future<void> _nactiDveDavky() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final dve = DvojiZapisVolby.dveDavky(prefs);
      if (mounted) setState(() => _dveDavky = dve);
    } catch (e) {
      // Bez odpovědí se dvojice jen zvýrazní navíc — ⛔ nic se nesmaže.
      debugPrint('[History] dvojí zápis: $e');
    }
  }

  Future<void> _nactiZnackyProstriku() async {
    try {
      final znacky =
          await GetIt.instance<UserSettingsService>().getPenAutoPrimeMarks();
      if (mounted) setState(() => _znackyProstriku = znacky);
    } catch (e) {
      // Jen popisek „(automaticky)" — bez značek se ukáže „prostřik".
      debugPrint('[History] značky prostřiku: $e');
    }
  }

  @override
  void dispose() {
    TabNavigace.zmenaZalozky.removeListener(_poOdchodu);
    _searchCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: const Text('Historie z\u00E1znam\u016F'),
      ),
      body: BlocBuilder<RecordHistoryCubit, RecordHistoryState>(
        builder: (context, state) {
          final cubit = context.read<RecordHistoryCubit>();
          // M290c: Filter items by search query
          final filtered = _searchQuery.isEmpty
              ? state.items
              : state.items.where((item) {
                  final q = _searchQuery.toLowerCase();
                  if (item.type == RecordType.meal && item.mealEvent != null) {
                    return item.mealEvent!.mealNameSnapshot.toLowerCase().contains(q);
                  }
                  if (item.type == RecordType.insulin && item.insulinDose != null) {
                    final d = item.insulinDose!;
                    return (d.insulinSubtype ?? '').toLowerCase().contains(q) ||
                        d.insulinType.toLowerCase().contains(q);
                  }
                  if (item.type == RecordType.rescue) {
                    return 'rescue'.contains(q) || 'lecba'.contains(q);
                  }
                  return false;
                }).toList();
          return Column(
            children: [
              // M290c: Search bar
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                child: TextField(
                  controller: _searchCtrl,
                  decoration: InputDecoration(
                    hintText: 'Hledat...',
                    prefixIcon: const Icon(Icons.search, size: 20),
                    isDense: true,
                    contentPadding: const EdgeInsets.symmetric(vertical: 8),
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(20),
                    ),
                    suffixIcon: _searchQuery.isNotEmpty
                        ? IconButton(
                            icon: const Icon(Icons.clear, size: 18),
                            onPressed: () {
                              _searchCtrl.clear();
                              setState(() => _searchQuery = '');
                              // H2: vypnout režim hledání → obnovit preset.
                              context.read<RecordHistoryCubit>()
                                  .setSearching(false);
                            },
                          )
                        : null,
                  ),
                  onChanged: (v) {
                    setState(() => _searchQuery = v);
                    final cubit = context.read<RecordHistoryCubit>();
                    // H2: při přechodu prázdné↔neprázdné pole přepni rozsah
                    // (celá historie ↔ preset). setSearching je no-op, pokud
                    // se stav nemění, takže ladění při psaní je levné.
                    cubit.setSearching(v.trim().isNotEmpty);
                    // H2: lokální hledání je primární/okamžité (filtr níže);
                    // server doplní i nestažené starší záznamy (debounced).
                    cubit.searchServerDebounced(v);
                  },
                ),
              ),
              _FiltersBar(state: state, cubit: cubit),
              _DatePresets(state: state, cubit: cubit),
              if (_searchQuery.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 12),
                  child: Text(
                    'Nalezeno: ${filtered.length} z\u00E1znam\u016F',
                    style: TextStyle(fontSize: 11, color: context.gb.text3),
                  ),
                ),
              const Divider(height: 1),
              Expanded(
                child: state.isLoading
                    ? const Center(child: CircularProgressIndicator())
                    : filtered.isEmpty
                        // "Den 1": cela zalozka Denik byla jen sedy napis
                        // "Zadne zaznamy" - bez vysvetleni a bez cesty ven.
                        ? Day1EmptyState(
                            key: const Key('history_empty'),
                            icon: _searchQuery.isNotEmpty
                                ? Icons.search_off
                                : Icons.event_note_outlined,
                            title: _searchQuery.isNotEmpty
                                ? '\u017D\u00E1dn\u00E9 z\u00E1znamy'
                                : l10n.day1EmptyHistoryTitle,
                            body: _searchQuery.isNotEmpty
                                ? null
                                : l10n.day1EmptyHistoryBody,
                          )
                        : ValueListenableBuilder<bool>(
                            valueListenable: _zobrazitProstrik,
                            builder: (vCtx, zobrazitProstrik, _) {
                              // 💉 B7 (M1 + M2): prostřiky podle volby
                              // (jinak šedý řádek), dávky přiřazené k jídlu
                              // VIDITELNÉMU v tomto seznamu jen pod jídlem.
                              // ⛔ Jen zobrazení (nic se nemaže, IOB beze
                              // změny); ⭐ „prázdný den" kvůli skrytému
                              // prostřiku nevznikne — ukáže se šedý řádek.
                              final vyrez = vyrezDeniku(
                                filtered,
                                zobrazitProstriky:
                                    zobrazitProstrik || _prostrikyDocasne,
                              );
                              return _seznam(
                                state: state,
                                cubit: cubit,
                                radky: vyrez.radky,
                                skrytychProstriku: vyrez.skrytychProstriku,
                              );
                            },
                          ),
              ),
            ],
          );
        },
      ),
    );
  }

  /// Seznam řádků Deníku (+ 💉 B7 šedý řádek skrytých prostřiků nahoře).
  Widget _seznam({
    required RecordHistoryState state,
    required RecordHistoryCubit cubit,
    required List<RecordItem> radky,
    required int skrytychProstriku,
  }) {
    final sRadkemProstriku = skrytychProstriku > 0;
    return StreamBuilder<Map<String, StavZameruVazby>>(
      stream: _zameryVazby,
      builder: (zCtx, zamerySnap) {
        final zamery =
            zamerySnap.data ?? const <String, StavZameruVazby>{};
        // ⭐ O29 (c): dvojice z pera se počítají
        // ze VŠECH dávek v rozsahu (ne z hledání).
        final dvojice = neoznaceneDvojicePera(
          state.items
              .where(
                (it) => it.type == RecordType.insulin && it.insulinDose != null,
              )
              .map((it) => it.insulinDose!),
        );
        // ⭐ U14 / E4: ruční + pero do 30 min, na které nikdo neodpověděl.
        final dvojiZapis = nevyreseneDvojiZapisy(
          state.items
              .where(
                (it) => it.type == RecordType.insulin && it.insulinDose != null,
              )
              .map((it) => it.insulinDose!),
          dveDavky: _dveDavky,
        );
        return RefreshIndicator(
          onRefresh: cubit.loadData,
          child: ListView.separated(
            padding: const EdgeInsets.symmetric(vertical: 8),
            itemCount: radky.length + (sRadkemProstriku ? 1 : 0),
            separatorBuilder: (_, __) => const Divider(height: 1, indent: 56),
            itemBuilder: (ctx, i) {
              if (sRadkemProstriku && i == 0) {
                return SkryteProstrikyRadek(
                  pocet: skrytychProstriku,
                  onZobrazit: () => setState(() => _prostrikyDocasne = true),
                );
              }
              final index = sRadkemProstriku ? i - 1 : i;
              return _RecordTile(
                item: radky[index],
                zameryVazby: zamery,
                dvojicePera: dvojice,
                znackyProstriku: _znackyProstriku,
                onZmenaProstriku: _nactiZnackyProstriku,
                dvojiZapis: dvojiZapis,
              );
            },
          ),
        );
      },
    );
  }
}

/// 💉 B7 (M1 + M2): řádky Deníku z [polozky] (už vyfiltrované typy /
/// hledáním, od nejnovější).
///
///  * prostřik (`isPrime`) se při [zobrazitProstriky] == `false` nevykreslí
///    a započte do šedého řádku „N prostřiků skryto";
///  * dávka přiřazená k jídlu (`mealEventId` == `serverId` jídla), které je
///    v [polozky], se ukáže JEN pod jídlem (`_buildMealTile` tam vykresluje
///    všechny přiřazené dávky, i prostřik) — samostatný řádek by byl dvakrát;
///  * ⭐ DK11: dávka, jejíž jídlo v seznamu NENÍ (filtr „Jídla" vypnutý,
///    hledání, jídlo bez `serverId` = zařazené lokálně), zůstává samostatně.
@visibleForTesting
VyrezVypisu<RecordItem> vyrezDeniku(
  List<RecordItem> polozky, {
  required bool zobrazitProstriky,
}) =>
    vyrezVypisu<RecordItem>(
      polozky: polozky,
      davka: (it) => it.type == RecordType.insulin ? it.insulinDose : null,
      serverIdJidla: (it) =>
          it.type == RecordType.meal ? it.mealEvent?.serverId : null,
      zobrazitProstriky: zobrazitProstriky,
    );

// --- Filters ---

class _FiltersBar extends StatelessWidget {
  final RecordHistoryState state;
  final RecordHistoryCubit cubit;
  const _FiltersBar({required this.state, required this.cubit});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          children: [
            AppChip(
              label: l10n.recordHistoryFilterInsulin,
              active: state.showInsulin,
              onTap: () => cubit.toggleFilter(RecordType.insulin),
            ),
            const SizedBox(width: 8),
            AppChip(
              label: l10n.recordHistoryFilterMeals,
              active: state.showMeals,
              onTap: () => cubit.toggleFilter(RecordType.meal),
            ),
            const SizedBox(width: 8),
            AppChip(
              label: l10n.recordHistoryFilterRescue,
              active: state.showRescue,
              onTap: () => cubit.toggleFilter(RecordType.rescue),
            ),
            const SizedBox(width: 8),
            AppChip(
              label: l10n.recordHistoryFilterBloodPressure,
              active: state.showBloodPressure,
              onTap: () => cubit.toggleFilter(RecordType.bloodPressure),
            ),
            const SizedBox(width: 8),
            AppChip(
              label: '\uD83E\uDE78 HbA1c',
              active: state.showHba1c,
              onTap: () => cubit.toggleFilter(RecordType.hba1c),
            ),
            const SizedBox(width: 8),
            AppChip(
              label: l10n.recordHistoryFilterWeight,
              active: state.showWeight,
              onTap: () => cubit.toggleFilter(RecordType.weight),
            ),
            const SizedBox(width: 8),
            // ⭐ U3-1: ruční glykémie (glukometr).
            AppChip(
              label: l10n.recordHistoryFilterManualGlucose,
              active: state.showManualGlucose,
              onTap: () => cubit.toggleFilter(RecordType.manualGlucose),
            ),
            const SizedBox(width: 8),
            // 5.3: atributov\u00FD chip \u2014 jen z\u00E1znamy s pozn\u00E1mkou (nap\u0159\u00ED\u010D typy).
            AppChip(
              label: l10n.recordHistoryFilterNote,
              active: state.noteOnly,
              onTap: cubit.toggleNoteOnly,
            ),
          ],
        ),
      ),
    );
  }
}

class _DatePresets extends StatelessWidget {
  final RecordHistoryState state;
  final RecordHistoryCubit cubit;
  const _DatePresets({required this.state, required this.cubit});

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      child: Row(
        children: [
          _presetChip(context, 'Dnes', 1),
          _presetChip(context, '3 dny', 3),
          _presetChip(context, '7 dn\u00ED', 7),
          _presetChip(context, '14 dn\u00ED', 14),
          _presetChip(context, '30 dn\u00ED', 30),
          const SizedBox(width: 4),
          ActionChip(
            avatar: const Icon(Icons.date_range, size: 16),
            label: Text(
              state.presetDays == 0
                  ? '${_fmtDate(state.dateFrom)}\u2013${_fmtDate(state.dateTo)}'
                  : 'Vlastn\u00ED',
            ),
            onPressed: () => _pickRange(context),
          ),
        ],
      ),
    );
  }

  Widget _presetChip(BuildContext context, String label, int days) {
    final selected = state.presetDays == days;
    return Padding(
      padding: const EdgeInsets.only(right: 6),
      child: AppChip(
        label: label,
        active: selected,
        onTap: () => cubit.setPreset(days),
      ),
    );
  }

  Future<void> _pickRange(BuildContext context) async {
    final now = DateTime.now();
    final firstDate = now.subtract(const Duration(days: 365));
    final range = await showDateRangePicker(
      context: context,
      firstDate: firstDate,
      lastDate: now,
      // ⭐ M36 (V4-B): počáteční rozsah vždy UVNITŘ mezí kalendáře. Po
      // hledání (od r. 2000) nebo s koncem dne v budoucnu by jinak kalendář
      // spadl na assert `initialDateRange` mimo `firstDate`/`lastDate`.
      initialDateRange: pocatecniRozsahKalendare(
        od: state.dateFrom,
        doKdy: state.dateTo,
        firstDate: firstDate,
        lastDate: now,
      ),
    );
    if (range != null) {
      cubit.setCustomRange(range.start, range.end);
    }
  }

  static String _fmtDate(DateTime d) => '${d.day}.${d.month}.';
}

// --- Record tile ---

class _RecordTile extends StatelessWidget {
  final RecordItem item;

  /// ⭐ M30 (V2b-M1): nevyřízená ruční přiřazení (UUID dávky → stav).
  final Map<String, StavZameruVazby> zameryVazby;

  /// ⭐ O29 (c): `localId` dávky → počet stejných záznamů z pera do minuty.
  final Map<int, int> dvojicePera;

  /// 💉 PROSTŘIK-AUTO: UUID dávky → [PenAutoPrimeMark.auto] / `reverted`.
  final Map<String, String> znackyProstriku;

  /// 💉 PROSTŘIK-AUTO: po ruční změně prostřiku znovu načíst značky.
  final Future<void> Function() onZmenaProstriku;

  /// ⭐ U14 / E4: `localId` → `localId` nevyřešené dvojice „ruční + pero“.
  final Map<int, int> dvojiZapis;

  const _RecordTile({
    required this.item,
    required this.zameryVazby,
    required this.dvojicePera,
    required this.znackyProstriku,
    required this.onZmenaProstriku,
    this.dvojiZapis = const <int, int>{},
  });

  @override
  Widget build(BuildContext context) {
    final tile = switch (item.type) {
      RecordType.insulin => _buildInsulinTile(context, item.insulinDose!),
      RecordType.meal => _buildMealTile(context, item.mealEvent!),
      RecordType.rescue => _buildRescueTile(context, item.rescueEvent!),
      RecordType.bloodPressure => _buildBPTile(context, item.bloodPressure!),
      RecordType.hba1c => _buildHba1cTile(context, item.hba1c!),
      RecordType.weight => _buildWeightTile(context, item.weight!),
      RecordType.manualGlucose => RucniGlykemieDlazdice(
          reading: item.manualGlucose!,
          // ⭐ RUN8 B11: po úpravě / smazání přenačíst Deník a odeslat.
          onZmeneno: () {
            context.read<RecordHistoryCubit>().loadData();
            _spustitSyncNaPozadi();
          },
        ),
    };
    // ⭐ M29 / Q2f (V2a-M2): gesto odsunutí ZRUŠENO. Dřív každá dlaždice
    // byla v `Dismissible`, dialog řekl „Smazat", dlaždice zmizela — ale
    // callback po odsunutí byl PRÁZDNÝ, takže se nesmazalo nic (dávka dál v IOB)
    // a po obnovení se záznam vrátil. Maže se jen přes detail (dlouhý stisk
    // → „Smazat"), kde smazání opravdu proběhne.
    return tile;
  }

  // M295: Blood pressure tile
  Widget _buildBPTile(BuildContext context, BloodPressureRow bp) {
    // R8-C3 (KONTROLA-RUN8, 6. 11. 2026): barvy z tématu (amber na bílé byl 1,63 : 1);
    // prahy a pořadí (vysoký / zvýšený / hraniční / v normě) beze změny.
    final gb = context.gb;
    final classColor = bp.systolic >= 140 || bp.diastolic >= 90
        ? gb.bad
        : bp.systolic >= 130 || bp.diastolic >= 80
            ? gb.warn
            : bp.systolic >= 120
                ? gb.gluHigh
                : gb.good;
    return ListTile(
      leading: Icon(Icons.monitor_heart, color: classColor),
      title: Text(
        '${bp.systolic}/${bp.diastolic} mmHg',
        style: TextStyle(fontWeight: FontWeight.w600, color: classColor),
      ),
      // 5.3: poznamka v podtitulku (spolu s pulsem).
      subtitle: (bp.pulse != null || (bp.note?.trim().isNotEmpty ?? false))
          ? Text(
              [
                if (bp.pulse != null) 'P: ${bp.pulse} bpm',
                if (bp.note?.trim().isNotEmpty ?? false) bp.note!.trim(),
              ].join(' · '),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            )
          : null,
      trailing: _TimeChip(ts: bp.timestamp),
      onLongPress: () => _showBPEditSheet(context, bp),
    );
  }

  void _showBPEditSheet(BuildContext context, BloodPressureRow bp) {
    final cubit = context.read<RecordHistoryCubit>();
    final sysC = TextEditingController(text: bp.systolic.toString());
    final diaC = TextEditingController(text: bp.diastolic.toString());
    final pulseC = TextEditingController(text: bp.pulse?.toString() ?? '');
    var ts = bp.timestamp;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.of(ctx).viewInsets.bottom,
            left: 16, right: 16, top: 16,
          ),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Upravit krevn\u00ED tlak',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),),
            const SizedBox(height: 12),
            // BUG3 fix: DateTimePicker
            ListTile(
              leading: const Icon(Icons.calendar_today),
              title: Text(
                  '${ts.day}.${ts.month}.${ts.year}  '
                  '${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}'),
              trailing: const Icon(Icons.edit, size: 18),
              onTap: () async {
                final d = await showDatePicker(
                  context: ctx, initialDate: ts,
                  firstDate: DateTime.now().subtract(const Duration(days: 30)),
                  lastDate: DateTime.now(),
                );
                if (d == null || !ctx.mounted) return;
                final t = await showTimePicker(
                  context: ctx,
                  initialTime: TimeOfDay.fromDateTime(ts),
                );
                if (t == null) return;
                setSheet(() =>
                    ts = DateTime(d.year, d.month, d.day, t.hour, t.minute),);
              },
            ),
            const SizedBox(height: 8),
            Row(children: [
              Expanded(child: TextField(
                controller: sysC, keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Systolick\u00FD'),
              ),),
              const SizedBox(width: 12),
              Expanded(child: TextField(
                controller: diaC, keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Diastolick\u00FD'),
              ),),
              const SizedBox(width: 12),
              Expanded(child: TextField(
                controller: pulseC, keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Puls'),
              ),),
            ],),
            const SizedBox(height: 16),
            Row(children: [
              TextButton.icon(
                onPressed: () {
                  Navigator.pop(ctx);
                  _confirmDeleteBP(context, cubit, bp);
                },
                icon: Icon(Icons.delete_outline, color: context.gb.bad),
                label:
                    Text('Smazat', style: TextStyle(color: context.gb.bad)),
              ),
              const Spacer(),
              FilledButton(
                onPressed: () async {
                  final sys = int.tryParse(sysC.text);
                  final dia = int.tryParse(diaC.text);
                  if (sys == null || dia == null) return;
                  final pulse = int.tryParse(pulseC.text);
                  await GetIt.instance<BloodPressureDao>().updateByLocalId(
                    bp.localId,
                    BloodPressureTableCompanion(
                      systolic: Value(sys),
                      diastolic: Value(dia),
                      pulse: Value(pulse),
                      timestamp: Value(ts),
                      syncStatus: Value(
                          bp.serverId != null ? 'pending_update' : 'pending',),
                      updatedAtLocal: Value(DateTime.now()),
                    ),
                  );
                  cubit.loadData();
                  if (ctx.mounted) Navigator.pop(ctx);
                },
                child: const Text('Ulo\u017Eit'),
              ),
            ],),
            const SizedBox(height: 16),
          ],),
        ),
      ),
    );
  }

  void _confirmDeleteBP(
      BuildContext context, RecordHistoryCubit cubit, BloodPressureRow bp,) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Smazat z\u00E1znam TK?'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Zru\u0161it'),),
          TextButton(
            onPressed: () async {
              await GetIt.instance<BloodPressureDao>().markDeleted(bp.localId);
              cubit.loadData();
              if (ctx.mounted) Navigator.pop(ctx);
            },
            child: Text('Smazat', style: TextStyle(color: context.gb.bad)),
          ),
        ],
      ),
    );
  }

  // ── PHASE 2: HbA1c tile ─────────────────────────────────────────
  Widget _buildHba1cTile(BuildContext context, Hba1cRow r) {
    // ADA target for DM1 <7.0 %.
    final color = r.value < 7.0
        ? SemanticColors.hba1cVCili
        : r.value < 8.0
            ? SemanticColors.hba1cZvysene
            : SemanticColors.hba1cVysoke;
    return ListTile(
      leading: Icon(Icons.bloodtype, color: color),
      title: Text(
        'HbA1c ${mmolUi(context, r.value)} %',
        style: TextStyle(fontWeight: FontWeight.w600, color: color),
      ),
      subtitle: (r.note?.trim().isNotEmpty ?? false)
          ? Text(r.note!.trim(),
              maxLines: 1, overflow: TextOverflow.ellipsis,)
          : null,
      trailing: _TimeChip(ts: r.measuredAt),
      onLongPress: () => _showHba1cEditSheet(context, r),
    );
  }

  void _showHba1cEditSheet(BuildContext context, Hba1cRow r) {
    final cubit = context.read<RecordHistoryCubit>();
    // 🔢 N10 kolo 2: předvyplnění s čárkou (ukládání: replaceAll(',', '.')).
    final valC = TextEditingController(
      text: desetinnaCarkaVTextuUi(context, r.value.toStringAsFixed(1)),
    );
    final noteC = TextEditingController(text: r.note ?? '');
    var ts = r.measuredAt;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.of(ctx).viewInsets.bottom,
            left: 16, right: 16, top: 16,
          ),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Upravit HbA1c',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),),
            const SizedBox(height: 12),
            ListTile(
              leading: const Icon(Icons.calendar_today),
              title: Text('${ts.day}.${ts.month}.${ts.year}  '
                  '${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}'),
              trailing: const Icon(Icons.edit, size: 18),
              onTap: () async {
                final d = await showDatePicker(
                  context: ctx, initialDate: ts,
                  firstDate: DateTime(2000),
                  lastDate: DateTime.now(),
                );
                if (d == null || !ctx.mounted) return;
                final t = await showTimePicker(
                  context: ctx, initialTime: TimeOfDay.fromDateTime(ts),
                );
                if (t == null) return;
                setSheet(() =>
                    ts = DateTime(d.year, d.month, d.day, t.hour, t.minute),);
              },
            ),
            const SizedBox(height: 8),
            TextField(
              controller: valC,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(labelText: 'HbA1c (%)'),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: noteC,
              decoration: const InputDecoration(labelText: 'Poznámka'),
            ),
            const SizedBox(height: 16),
            Row(children: [
              TextButton.icon(
                onPressed: () {
                  Navigator.pop(ctx);
                  _confirmDeleteHba1c(context, cubit, r);
                },
                icon: Icon(Icons.delete_outline, color: context.gb.bad),
                label:
                    Text('Smazat', style: TextStyle(color: context.gb.bad)),
              ),
              const Spacer(),
              FilledButton(
                onPressed: () async {
                  final v = double.tryParse(valC.text.replaceAll(',', '.'));
                  if (v == null || v < 3.0 || v > 20.0) return;
                  await GetIt.instance<Hba1cDao>().updateByLocalId(
                    r.localId,
                    Hba1cTableCompanion(
                      value: Value(v),
                      note: Value(noteC.text.isEmpty ? null : noteC.text),
                      measuredAt: Value(ts),
                      syncStatus: Value(
                          r.serverId != null ? 'pending_update' : 'pending',),
                      updatedAtLocal: Value(DateTime.now()),
                    ),
                  );
                  cubit.loadData();
                  if (ctx.mounted) Navigator.pop(ctx);
                },
                child: const Text('Uložit'),
              ),
            ],),
            const SizedBox(height: 16),
          ],),
        ),
      ),
    );
  }

  void _confirmDeleteHba1c(
      BuildContext context, RecordHistoryCubit cubit, Hba1cRow r,) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Smazat záznam HbA1c?'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Zrušit'),),
          TextButton(
            onPressed: () async {
              await GetIt.instance<Hba1cDao>().markDeleted(r.localId);
              cubit.loadData();
              if (ctx.mounted) Navigator.pop(ctx);
            },
            child: Text('Smazat', style: TextStyle(color: context.gb.bad)),
          ),
        ],
      ),
    );
  }

  // ── PHASE 2: Weight tile ────────────────────────────────────────
  Widget _buildWeightTile(BuildContext context, WeightRow r) {
    return ListTile(
      leading: Icon(Icons.monitor_weight, color: context.gb.text2),
      title: Text(
        'Váha ${mmolUi(context, r.value)} kg',
        style: const TextStyle(fontWeight: FontWeight.w600),
      ),
      subtitle: (r.note?.trim().isNotEmpty ?? false)
          ? Text(r.note!.trim(),
              maxLines: 1, overflow: TextOverflow.ellipsis,)
          : null,
      trailing: _TimeChip(ts: r.measuredAt),
      onLongPress: () => _showWeightEditSheet(context, r),
    );
  }

  void _showWeightEditSheet(BuildContext context, WeightRow r) {
    final cubit = context.read<RecordHistoryCubit>();
    // 🔢 N10 kolo 2: předvyplnění s čárkou (ukládání: replaceAll(',', '.')).
    final valC = TextEditingController(
      text: desetinnaCarkaVTextuUi(context, r.value.toStringAsFixed(1)),
    );
    final noteC = TextEditingController(text: r.note ?? '');
    var ts = r.measuredAt;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.of(ctx).viewInsets.bottom,
            left: 16, right: 16, top: 16,
          ),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Upravit váhu',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),),
            const SizedBox(height: 12),
            ListTile(
              leading: const Icon(Icons.calendar_today),
              title: Text('${ts.day}.${ts.month}.${ts.year}  '
                  '${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}'),
              trailing: const Icon(Icons.edit, size: 18),
              onTap: () async {
                final d = await showDatePicker(
                  context: ctx, initialDate: ts,
                  firstDate: DateTime(2000),
                  lastDate: DateTime.now(),
                );
                if (d == null || !ctx.mounted) return;
                final t = await showTimePicker(
                  context: ctx, initialTime: TimeOfDay.fromDateTime(ts),
                );
                if (t == null) return;
                setSheet(() =>
                    ts = DateTime(d.year, d.month, d.day, t.hour, t.minute),);
              },
            ),
            const SizedBox(height: 8),
            TextField(
              controller: valC,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(labelText: 'Váha (kg)'),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: noteC,
              decoration: const InputDecoration(labelText: 'Poznámka'),
            ),
            const SizedBox(height: 16),
            Row(children: [
              TextButton.icon(
                onPressed: () {
                  Navigator.pop(ctx);
                  _confirmDeleteWeight(context, cubit, r);
                },
                icon: Icon(Icons.delete_outline, color: context.gb.bad),
                label:
                    Text('Smazat', style: TextStyle(color: context.gb.bad)),
              ),
              const Spacer(),
              FilledButton(
                onPressed: () async {
                  final v = double.tryParse(valC.text.replaceAll(',', '.'));
                  if (v == null || v < 20 || v > 300) return;
                  await GetIt.instance<WeightDao>().updateByLocalId(
                    r.localId,
                    WeightTableCompanion(
                      value: Value(v),
                      note: Value(noteC.text.isEmpty ? null : noteC.text),
                      measuredAt: Value(ts),
                      syncStatus: Value(
                          r.serverId != null ? 'pending_update' : 'pending',),
                      updatedAtLocal: Value(DateTime.now()),
                    ),
                  );
                  cubit.loadData();
                  if (ctx.mounted) Navigator.pop(ctx);
                },
                child: const Text('Uložit'),
              ),
            ],),
            const SizedBox(height: 16),
          ],),
        ),
      ),
    );
  }

  void _confirmDeleteWeight(
      BuildContext context, RecordHistoryCubit cubit, WeightRow r,) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Smazat záznam váhy?'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Zrušit'),),
          TextButton(
            onPressed: () async {
              await GetIt.instance<WeightDao>().markDeleted(r.localId);
              cubit.loadData();
              if (ctx.mounted) Navigator.pop(ctx);
            },
            child: Text('Smazat', style: TextStyle(color: context.gb.bad)),
          ),
        ],
      ),
    );
  }

  Widget _buildInsulinTile(BuildContext context, InsulinDoseRow dose) {
    final l10n = AppLocalizations.of(context)!;
    final String typeLabel;
    if (dose.insulinType == 'rapid' &&
        dose.insulinSubtype != null &&
        dose.insulinSubtype!.isNotEmpty) {
      final sub = dose.insulinSubtype!;
      typeLabel = sub == 'novorapid'
          ? 'NovoRapid'
          : sub == 'other'
              ? l10n.mealDetailRapid
              : '${sub[0].toUpperCase()}${sub.substring(1)}';
    } else {
      typeLabel = dose.insulinType == 'rapid'
          ? l10n.mealDetailRapid
          : l10n.mealDetailLong;
    }
    // Sprint 13: distinguish unpaired rapid doses ("free" corrections)
    // from the linked variant rendered under a meal tile. Only rapid
    // doses participate in the auto-link; long/mixed stay as before.
    final bool isUnpaired =
        dose.insulinType == 'rapid' && dose.mealEventId == null;
    final String? penLabel = dose.penSerial != null
        ? 'NovoPen \u00B7 ${dose.penSerial}'
        : null;
    // 5.3: poznamka v podtitulku (spolu s perem / volnou davkou).
    final String? doseNote =
        (dose.note?.trim().isNotEmpty ?? false) ? dose.note!.trim() : null;
    // ⭐ M30 (V2b-M1): ruční přiřazení, které ještě neodešlo.
    final String? zamerText =
        textZameruVazby(zameryVazby[dose.localUuid], l10n);
    // ⭐ O29 (c) / PŘEDAT V2a-1: neoznačená dvojice z pera — TRVALE, dokud
    // se jeden záznam neoznačí jako prostřik (dlouhý stisk → Prostřik).
    final int? dvojice = dvojicePera[dose.localId];
    // ⭐ U14 / E4: nevyřešená dvojice „ruční + pero“ (dialog po skenu zavřen
    // bez volby) se zvýrazní STEJNĚ jako dvojice z pera.
    final String? dvojiceText = dvojice == null
        ? textDvojihoZapisu(
            localId: dose.localId,
            dvojiZapis: dvojiZapis,
            l10n: l10n,
          )
        : textDvojicePera(
            pocet: dvojice,
            jednotky: dose.amount,
            l10n: l10n,
          );
    // 💉 PROSTŘIK-AUTO: prostřik je v historii vidět (i „automaticky").
    final String? prostrikText = textProstrikuDavky(
      dose: dose,
      znackyProstriku: znackyProstriku,
      l10n: l10n,
    );
    final subtitleParts = <String>[
      // 🟠 V2a-OPRAVY (DK11): trvale odmítnutá oprava nezmizí potichu.
      if (dose.syncStatus == InsulinDoseDao.stavOdmitnuto)
        l10n.recordHistoryEditRejected,
      if (prostrikText != null) prostrikText,
      if (penLabel != null) penLabel,
      if (zamerText != null)
        zamerText
      else if (isUnpaired)
        l10n.recordHistoryUnpairedDose,
      if (doseNote != null) doseNote,
    ];
    final String? subtitleText =
        subtitleParts.isEmpty ? null : subtitleParts.join(' · ');
    final subtitleStyle = TextStyle(
      fontSize: 12,
      color: isUnpaired
          ? context.gb.text3
          : Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.75),
      fontStyle: isUnpaired ? FontStyle.italic : FontStyle.normal,
    );
    return ListTile(
      leading: Icon(
        dvojiceText != null ? Icons.warning_amber_rounded : Icons.medication,
        color: dvojiceText != null
            ? SemanticColors.upozorneniDavky
            : isUnpaired
                ? context.gb.text3
                : (dose.insulinType == 'rapid'
                    ? SemanticColors.denikDavkaRapid
                    : SemanticColors.denikDavkaDlouhy),
      ),
      title: Text('${mmolUi(context, dose.amount)} U $typeLabel'),
      subtitle: (subtitleText != null || dvojiceText != null)
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (dvojiceText != null)
                  Text(
                    dvojiceText,
                    key: const Key('dvojice_pera_neoznacena'),
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: SemanticColors.upozorneniDavky,
                    ),
                  ),
                if (subtitleText != null)
                  Text(
                    subtitleText,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: subtitleStyle,
                  ),
              ],
            )
          : null,
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _TimeChip(ts: dose.timestamp),
          if (isUnpaired) ...[
            const SizedBox(width: 4),
            IconButton(
              tooltip: l10n.recordHistoryAssignToMeal,
              visualDensity: VisualDensity.compact,
              padding: EdgeInsets.zero,
              constraints:
                  const BoxConstraints(minWidth: 32, minHeight: 32),
              icon: Icon(Icons.add_link,
                  size: 20, color: context.gb.info,),
              onPressed: () => _showMealPicker(context, dose),
            ),
          ],
        ],
      ),
      onLongPress: () => _showInsulinEditSheet(context, dose),
    );
  }

  Widget _buildMealTile(BuildContext context, MealEventRow meal) {
    // Sprint 10 D: stack the meal tile with any rapid doses paired to it
    // on the server (insulin_doses.meal_event_id == meal.serverId). Doses
    // queued locally without a serverId yet fall through to no sub-tiles
    // — once the next sync pull arrives, the column gets populated.
    // Sprint 13: also render a decent "Žádná přiřazená dávka" hint when
    // the meal has no paired bolus so users can tell the difference
    // between "meal we haven't covered yet" vs. "meal without insulin".
    final insulinDao = GetIt.instance<InsulinDoseDao>();
    final serverMealEventId = meal.serverId;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ListTile(
          leading: Icon(Icons.restaurant, color: context.gb.good),
          title: Text(meal.mealNameSnapshot, overflow: TextOverflow.ellipsis),
          // 5.3: poznamka v podtitulku, at ma filtr "Poznamka" co ukazat.
          subtitle: Text(
            (meal.note?.trim().isNotEmpty ?? false)
                // 🔢 N10: desetinná čárka podle jazyka (jen zobrazení).
                ? '${desetinnaCarkaVTextuUi(context, '${meal.portionValue}')} '
                    '${meal.portionUnit} · ${meal.note!.trim()}'
                : '${desetinnaCarkaVTextuUi(context, '${meal.portionValue}')} '
                    '${meal.portionUnit}',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
          trailing: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              _TimeChip(ts: meal.eventTime),
              const SizedBox(width: 4),
              Icon(Icons.chevron_right, size: 18, color: context.gb.text3),
            ],
          ),
          // H5 (2026-06) → BUG3 (2026-07): proklik na BOHATÝ detail výskytu
          // jídla — sdílený MealOccurrenceView (CGM + IOB + VŠECHNY události
          // v okně: jiná jídla, všechny dávky i léčba hypo). Stejná komponenta
          // jako u zadávání/preview jídla (food_detail „Historie" + bolus
          // carousel) → reuse, ne duplikace. Dřív mířil na chudší MealDetailPage
          // (jen jídlo + dávky). Navigace přes Navigator.push (ne go_router),
          // protože app_router se needituje — vzor viz food_detail_page.dart.
          onTap: () => Navigator.push(
            context,
            MaterialPageRoute<void>(
              builder: (_) => MealOccurrencePage(occurrence: meal),
            ),
          ),
          onLongPress: () => _showMealEditSheet(context, meal),
        ),
        if (serverMealEventId != null)
          StreamBuilder<List<InsulinDoseRow>>(
            stream: insulinDao.watchByMealEventId(serverMealEventId),
            builder: (ctx, snap) {
              final doses = snap.data ?? const <InsulinDoseRow>[];
              if (doses.isEmpty) {
                return Padding(
                  padding: const EdgeInsets.only(left: 56, bottom: 6),
                  child: Text(
                    '\u017D\u00E1dn\u00E1 p\u0159i\u0159azen\u00E1 d\u00E1vka',
                    style: TextStyle(
                      fontSize: 11,
                      color: context.gb.text3,
                      fontStyle: FontStyle.italic,
                    ),
                  ),
                );
              }
              return Padding(
                padding: const EdgeInsets.only(left: 40, bottom: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children:
                      doses.map((d) => _linkedDoseTile(context, d, meal)).toList(),
                ),
              );
            },
          ),
      ],
    );
  }

  /// Sprint 10 D / Sprint 13: compact sub-tile for a rapid bolus linked
  /// to a meal event + link icon that opens the re-pairing bottom sheet.
  Widget _linkedDoseTile(
      BuildContext context, InsulinDoseRow dose, MealEventRow meal,) {
    final offsetMin = dose.timestamp.difference(meal.eventTime).inMinutes;
    final l10n = AppLocalizations.of(context)!;
    // U3-3 / PA-6: texty z ARB (dřív natvrdo česky i v EN / SK).
    final String timing = textCasovaniDavkyUJidla(offsetMin, l10n);
    final typeLabel = textTypuDavkyUJidla(dose.insulinType, l10n);
    final color =
        dose.insulinType == 'rapid'
            ? SemanticColors.vazbaDavkaRapid
            : SemanticColors.vazbaDavkaDlouhy;
    final String? zamerText = textZameruVazby(
      zameryVazby[dose.localUuid],
      l10n,
    );
    // 💉 B7 (M2): samostatný řádek téže dávky ve výpisu už není ⇒ prostřik
    // přiřazený k jídlu musí být poznat i tady.
    final String? prostrikText = textProstrikuDavky(
      dose: dose,
      znackyProstriku: znackyProstriku,
      l10n: l10n,
    );
    // 🔎 REVIZE B7 (M2, DK11): „oprava odmítnuta" (V2a-OPRAVY) a neoznačená
    // dvojice z pera (O29 c) byly vidět JEN na samostatném řádku dávky, který
    // M2 u dávky k jídlu schoval ⇒ musí být vidět i tady (jinak by zmizely
    // potichu — u dvojice, kde jsou obě dávky u jídla, úplně).
    final int? dvojice = dvojicePera[dose.localId];
    // ⭐ U14 / E4: nevyřešená dvojice „ruční + pero“ (dialog po skenu zavřen
    // bez volby) se zvýrazní STEJNĚ jako dvojice z pera.
    final String? dvojiceText = dvojice == null
        ? textDvojihoZapisu(
            localId: dose.localId,
            dvojiZapis: dvojiZapis,
            l10n: l10n,
          )
        : textDvojicePera(
            pocet: dvojice,
            jednotky: dose.amount,
            l10n: l10n,
          );
    final String popis = [
      if (dose.syncStatus == InsulinDoseDao.stavOdmitnuto)
        l10n.recordHistoryEditRejected,
      timing,
      if (prostrikText != null) prostrikText,
      if (zamerText != null) zamerText,
    ].join(' \u00B7 ');
    final popisStyl = TextStyle(fontSize: 11, color: context.gb.text3);
    return ListTile(
      // 💉 B7 (M2): samostatný řádek dávky ve výpisu zmizel (je pod jídlem)
      // ⇒ úprava / smazání / označení prostřiku musí jít i odsud — stejný
      // detail jako u samostatné dávky (dlouhý stisk). Párování dál ikonou 🔗.
      onLongPress: () => _showInsulinEditSheet(context, dose),
      dense: true,
      visualDensity: VisualDensity.compact,
      leading: Icon(Icons.vaccines, size: 18, color: color),
      title: Text(
        '${mmolUi(context, dose.amount)} U $typeLabel',
        style: const TextStyle(fontSize: 13),
      ),
      // ⭐ M30 (V2b-M1): přiřazení, které ještě neodešlo, se tu ukáže.
      subtitle: dvojiceText == null
          ? Text(popis, style: popisStyl)
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  dvojiceText,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    color: SemanticColors.upozorneniDavky,
                  ),
                ),
                Text(popis, style: popisStyl),
              ],
            ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _TimeChip(ts: dose.timestamp),
          const SizedBox(width: 2),
          // Sprint 13: 2-tap pairing edit (icon → bottom sheet).
          IconButton(
            tooltip: 'Upravit p\u00E1rov\u00E1n\u00ED',
            visualDensity: VisualDensity.compact,
            padding: EdgeInsets.zero,
            constraints:
                const BoxConstraints(minWidth: 32, minHeight: 32),
            icon: Icon(Icons.link, size: 18, color: context.gb.text3),
            onPressed: () => _showDosePairingActions(context, dose, meal),
          ),
        ],
      ),
    );
  }

  // ── Sprint 13: manual dose ↔ meal_event relink helpers ─────────────

  /// Bottom sheet shown when the user taps the 🔗 icon on a linked dose.
  /// Offers "Unpair" or "Link to another meal" (2 taps max).
  void _showDosePairingActions(
    BuildContext context,
    InsulinDoseRow dose,
    MealEventRow currentMeal,
  ) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: EdgeInsets.only(
            left: 16,
            right: 16,
            top: 16,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 16,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'P\u00E1rov\u00E1n\u00ED d\u00E1vky',
                style: TextStyle(
                    fontSize: 16, fontWeight: FontWeight.bold,),
              ),
              const SizedBox(height: 6),
              Text(
                '${mmolUi(context, dose.amount)} U \u00B7 '
                '${_formatTime(dose.timestamp)}  \u2192  '
                '${currentMeal.mealNameSnapshot}',
                style: TextStyle(fontSize: 13, color: context.gb.text3),
              ),
              const Divider(height: 20),
              ListTile(
                leading: Icon(Icons.link_off, color: context.gb.bad),
                title: const Text('Odp\u00E1rovat od j\u00EDdla'),
                subtitle: const Text(
                  'D\u00E1vka se stane volnou (korek\u010Dn\u00ED) '
                  'a bude se ode\u010D\u00EDtat z IOB u dal\u0161\u00EDch j\u00EDdel.',
                  style: TextStyle(fontSize: 12),
                ),
                onTap: () async {
                  Navigator.pop(ctx);
                  await _applyLinkChange(
                      context, dose, null, currentMeal.mealNameSnapshot,);
                },
              ),
              ListTile(
                leading:
                    Icon(Icons.swap_horiz, color: context.gb.warn),
                title: const Text('P\u0159i\u0159adit k jin\u00E9mu j\u00EDdlu'),
                subtitle: const Text(
                  'Vyberte j\u00EDdlo ze seznamu v okol\u00ED \u00B14 h od d\u00E1vky.',
                  style: TextStyle(fontSize: 12),
                ),
                onTap: () async {
                  Navigator.pop(ctx);
                  await _showMealPicker(context, dose);
                },
              ),
              ListTile(
                leading: const Icon(Icons.close),
                title: const Text('Zru\u0161it'),
                onTap: () => Navigator.pop(ctx),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Meal picker — used for both add-link (unpaired dose) and re-link
  /// (paired dose). Window ±4h around the dose timestamp.
  Future<void> _showMealPicker(
      BuildContext context, InsulinDoseRow dose,) async {
    final mealEventDao = GetIt.instance<MealEventDao>();
    final from = dose.timestamp.subtract(const Duration(hours: 4));
    final to = dose.timestamp.add(const Duration(hours: 4));
    final meals = await mealEventDao.getByDateRange(from: from, to: to);
    if (!context.mounted) return;
    if (meals.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
              '\u017D\u00E1dn\u00E1 j\u00EDdla v okol\u00ED \u00B14 h od d\u00E1vky.',),
        ),
      );
      return;
    }
    final selected = await showModalBottomSheet<MealEventRow>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.of(ctx).size.height * 0.7,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  'P\u0159i\u0159adit ${mmolUi(context, dose.amount)} U '
                  'k j\u00EDdlu:',
                  style: const TextStyle(
                      fontSize: 16, fontWeight: FontWeight.bold,),
                ),
              ),
              Flexible(
                child: ListView.builder(
                  shrinkWrap: true,
                  itemCount: meals.length,
                  itemBuilder: (ctx2, i) {
                    final meal = meals[i];
                    final diff =
                        dose.timestamp.difference(meal.eventTime).inMinutes;
                    final diffText =
                        diff >= 0 ? '+${diff}min' : '${diff}min';
                    return ListTile(
                      leading: Icon(
                          Icons.restaurant, color: context.gb.good,),
                      title: Text(meal.mealNameSnapshot),
                      subtitle: Text(
                        '${_formatTime(meal.eventTime)} ($diffText od d\u00E1vky)',
                      ),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => Navigator.pop(ctx, meal),
                    );
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    );
    if (selected == null || !context.mounted) return;
    await _applyLinkChange(context, dose, selected, null);
  }

  /// ⭐ M30 / Q4 A (V2b-M1): uloží ruční přiřazení (nebo odpárování) jako
  /// záměr do trvalé fronty, hned ho promítne lokálně a spustí sync.
  /// Dřív: jeden PATCH „best-effort", bez `serverId` dávky žádný, u jídla
  /// bez `serverId` lokálně `null` (= odpárování) a hláška „server bude
  /// aktualizován" — nepravda, nic to neopakovalo. [newMeal] = null
  /// odpáruje; [oldMealName] je jen pro text hlášky.
  Future<void> _applyLinkChange(
    BuildContext context,
    InsulinDoseRow dose,
    MealEventRow? newMeal,
    String? oldMealName,
  ) async {
    final l10n = AppLocalizations.of(context)!;
    final insulinDao = GetIt.instance<InsulinDoseDao>();
    final messenger = ScaffoldMessenger.of(context);
    final cubit = context.read<RecordHistoryCubit>();

    await ulozitRucniVazbu(dao: insulinDao, dose: dose, jidlo: newMeal);
    // Online ⇒ odejde hned; offline ⇒ počká ve frontě (sync skončí „offline").
    _spustitSyncNaPozadi();
    cubit.loadData();

    if (!context.mounted) return;
    messenger.showSnackBar(
      SnackBar(
        content: Text(
          textPoRucniVazbe(
            nazevJidla: newMeal?.mealNameSnapshot,
            puvodniJidlo: oldMealName,
            l10n: l10n,
          ),
        ),
      ),
    );
  }

  String _formatTime(DateTime ts) {
    final h = ts.hour.toString().padLeft(2, '0');
    final m = ts.minute.toString().padLeft(2, '0');
    return '$h:$m';
  }

  // M290a: Meal edit bottom sheet
  void _showMealEditSheet(BuildContext context, MealEventRow meal) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<RecordHistoryCubit>();
    final portionCtrl = TextEditingController(
      text: meal.portionValue.toString(),
    );
    var ts = meal.eventTime;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.only(
            left: 20, right: 20, top: 20,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 20,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                l10n.recordHistoryEditMeal,
                style: Theme.of(ctx).textTheme.titleMedium,
              ),
              Text(meal.mealNameSnapshot, style: TextStyle(color: context.gb.text3)),
              const SizedBox(height: 12),
              ListTile(
                leading: const Icon(Icons.calendar_today),
                title: Text('${ts.day}.${ts.month}.${ts.year}  '
                    '${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}'),
                onTap: () async {
                  final d = await showDatePicker(context: ctx, initialDate: ts,
                    firstDate: DateTime.now().subtract(const Duration(days: 7)), lastDate: DateTime.now(),);
                  if (d == null || !ctx.mounted) return;
                  final t = await showTimePicker(context: ctx, initialTime: TimeOfDay.fromDateTime(ts));
                  if (t == null) return;
                  setSheet(() => ts = DateTime(d.year, d.month, d.day, t.hour, t.minute));
                },
              ),
              // FOOD01 / Q2i (V2a-M2): čárka i tečka, nesmysl ⇒ hláška
              // a zablokované „Uložit" (dřív se potichu nechala stará porce).
              TextFormField(controller: portionCtrl,
                decoration: InputDecoration(
                  labelText: l10n.portion,
                  border: const OutlineInputBorder(),
                  errorText: chybaLokalizovanehoCisla(portionCtrl.text),
                ),
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                onChanged: (_) => setSheet(() {}),),
              const SizedBox(height: 16),
              Row(
                children: [
                  TextButton.icon(
                    onPressed: () { Navigator.pop(ctx); _confirmDeleteMeal(context, cubit, meal); },
                    icon: Icon(Icons.delete_outline, color: context.gb.bad),
                    label: Text(
                      l10n.recordHistoryDelete,
                      style: TextStyle(color: context.gb.bad),
                    ),
                  ),
                  const Spacer(),
                  FilledButton(
                    onPressed: parseLocalizedPositive(portionCtrl.text) == null
                        ? null
                        : () async {
                      final newPortion = parseLocalizedPositive(portionCtrl.text);
                      if (newPortion == null) return;
                      // ⭐ V2b-5 / O62: čas v budoucnu ⇒ hláška, nic se
                      // neuloží (server by úpravu odmítl a visela by).
                      final chybaCasu = chybaCasuJidla(ts, l10n);
                      if (chybaCasu != null) {
                        if (ctx.mounted) {
                          ScaffoldMessenger.of(ctx).showSnackBar(
                            SnackBar(content: Text(chybaCasu)),
                          );
                        }
                        return;
                      }
                      // 1. ⭐ FOOD04 / Q11 (V2b-M1): lokálně + TRVALÁ fronta
                      // (odešle se i později; pull úpravu nepřepíše).
                      await ulozitUpravuJidla(
                        db: GetIt.instance<AppDatabase>(),
                        meal: meal,
                        porce: newPortion,
                        cas: ts,
                      );
                      // 2026-09-02: pizza připomínka navázaná na TENTO záznam
                      // → přeplánovat od nového času / zahodit číslo při
                      // změně porce. Best-effort — úprava jídla nesmí
                      // spadnout kvůli připomínce.
                      // 2026-09-22: `mealId` = katalogové jídlo, aby se appka
                      // mohla po změně porce serveru ZNOVU ZEPTAT na druhou
                      // dávku. Připomínka se plánuje ještě PŘED tím dotazem,
                      // takže offline ani timeout tuhle cestu nezdrží.
                      // ⭐ FOOD05 / Q12 A (V2a-M2): SERVEROVÉ id jídla, ne
                      // lokální `meal.mealId` (to na serveru může být jiné
                      // jídlo ⇒ druhá dávka z pizzy u rýže). Nejasné ⇒ null
                      // ⇒ druhá dávka se nenabídne.
                      try {
                        final serverMealId = await serverMealIdProUpravuJidla(
                          mealDao: GetIt.instance<MealDao>(),
                          meal: meal,
                        );
                        await PizzaEffectReminderService.onMealEventEdited(
                          localUuid: meal.localUuid,
                          newEventTime: ts,
                          newPortion: newPortion,
                          mealId: serverMealId,
                        );
                      } catch (e) {
                        debugPrint('[History] Pizza reschedule: $e');
                      }
                      // 2. Refresh UI + close sheet
                      cubit.loadData();
                      if (ctx.mounted) Navigator.pop(ctx);
                      // 3. Odeslání obstará sync z fronty (offline počká).
                      _spustitSyncNaPozadi();
                    },
                    child: Text(l10n.save),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _confirmDeleteMeal(BuildContext context, RecordHistoryCubit cubit, MealEventRow meal) {
    showDialog(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Smazat j\u00EDdlo?'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Zru\u0161it')),
        TextButton(onPressed: () async {
          // BUG-002+003 fix: Mark deleted locally FIRST (Drift-first pattern)
          // ⭐ M29 / Q2f (V2a-M2): tombstone `syncStatus = 'deleted'` ⇒
          // smazání odešle sync (i když je teď bez signálu) a pull ho
          // nevzkřísí. Dřív jen jednorázový DELETE, který offline propadl.
          final mealEventDao = GetIt.instance<MealEventDao>();
          await mealEventDao.updateFieldsByLocalId(
            meal.localId,
            MealEventsTableCompanion(
              isDeleted: const Value(true),
              syncStatus: const Value('deleted'),
              updatedAtLocal: Value(DateTime.now()),
            ),
          );
          // 2026-09-02: smazané jídlo → pizza připomínka na něj navázaná
          // nemá důvod → zrušit (best-effort).
          try {
            await PizzaEffectReminderService.onMealEventDeleted(meal.localUuid);
          } catch (e) {
            debugPrint('[History] Pizza cancel: $e');
          }
          // Smazání na serveru odešle sync (trvalá fronta, i offline).
          cubit.loadData();
          if (ctx.mounted) Navigator.pop(ctx);
          _spustitSyncNaPozadi();
        }, child: Text('Smazat', style: TextStyle(color: context.gb.bad)),),
      ],
    ),);
  }

  // M290b: Insulin edit bottom sheet
  // H3 (2026-06): rozšířeno o výběr typu inzulínu (rychlý/pomalý) a přepínač
  // „průtok pera" (isPrime — vyloučí dávku z IOB i statistik).
  // ⭐ V2a-M2 (M05/M19): množství, čas, typ I prostřik jdou na server přes
  // trvalou frontu (`update_existing`, kontrakt V2a-A1).
  void _showInsulinEditSheet(BuildContext context, InsulinDoseRow dose) {
    final l10n = AppLocalizations.of(context)!;
    final cubit = context.read<RecordHistoryCubit>();
    // 🔢 N10 kolo 2: předvyplnění s čárkou (ukládání: parseLocalizedPositive).
    final amountCtrl = TextEditingController(
      text: desetinnaCarkaVTextuUi(context, dose.amount.toStringAsFixed(1)),
    );
    var ts = dose.timestamp;
    // 🔴 V2a-OPRAVY: PŮVODNÍ typ zůstává (mixed/slow se už nemění na rapid).
    var insulinType = vychoziTypOpravyDavky(dose.insulinType);
    final typy = typyOpravyDavky(dose.insulinType);
    var isPrime = dose.isPrime;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.only(
            left: 20, right: 20, top: 20,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 20,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                l10n.recordHistoryEditInsulin,
                style: Theme.of(ctx).textTheme.titleMedium,
              ),
              const SizedBox(height: 12),
              ListTile(
                leading: const Icon(Icons.calendar_today),
                title: Text('${ts.day}.${ts.month}.${ts.year}  '
                    '${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}'),
                onTap: () async {
                  final d = await showDatePicker(context: ctx, initialDate: ts,
                    firstDate: DateTime.now().subtract(const Duration(days: 7)), lastDate: DateTime.now(),);
                  if (d == null || !ctx.mounted) return;
                  final t = await showTimePicker(context: ctx, initialTime: TimeOfDay.fromDateTime(ts));
                  if (t == null) return;
                  setSheet(() => ts = DateTime(d.year, d.month, d.day, t.hour, t.minute));
                },
              ),
              // FOOD01 / Q2i + M05 (V2a-M2): čárka i tečka; nesmysl nebo
              // > 100 U ⇒ hláška a zablokované „Uložit".
              TextFormField(controller: amountCtrl,
                decoration: InputDecoration(
                  labelText: l10n.recordHistoryDoseLabel,
                  border: const OutlineInputBorder(),
                  errorText: chybaOpravyDavky(amountCtrl.text, l10n),
                ),
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                onChanged: (_) => setSheet(() {}),),
              const SizedBox(height: 12),
              // H3: výběr typu inzulínu
              DropdownButtonFormField<String>(
                initialValue: insulinType,
                decoration: InputDecoration(
                  labelText: l10n.insulinTypeLabel,
                  border: const OutlineInputBorder(),
                ),
                items: [
                  for (final t in typy)
                    DropdownMenuItem(
                      value: t,
                      child: Text(_popisTypuOpravy(t, l10n)),
                    ),
                ],
                onChanged: (v) => setSheet(() => insulinType = v ?? insulinType),
              ),
              const SizedBox(height: 4),
              // H3: „průtok pera" přepínač
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(l10n.recordHistoryPrimeToggle),
                subtitle: Text(
                  l10n.recordHistoryPrimeToggleHint,
                  style: const TextStyle(fontSize: 12),
                ),
                value: isPrime,
                onChanged: (v) => setSheet(() => isPrime = v),
              ),
              // ⭐ B8.2 (M-041): odpověď „Byla to pizza dávka?" jde změnit
              // tady (ukládá se hned na server, nezávisle na „Uložit").
              // ⛔ Výpočet dávky, IOB ani alarmy nemění.
              if (dose.insulinType == 'rapid' && !dose.isPrime)
                PizzaLabelVolba(serverDoseId: dose.serverId),
              const SizedBox(height: 8),
              Row(
                children: [
                  TextButton.icon(
                    onPressed: () { Navigator.pop(ctx); unawaited(_confirmDeleteInsulin(context, cubit, dose)); },
                    icon: Icon(Icons.delete_outline, color: context.gb.bad),
                    label: Text(
                      l10n.recordHistoryDelete,
                      style: TextStyle(color: context.gb.bad),
                    ),
                  ),
                  const Spacer(),
                  FilledButton(
                    onPressed: chybaOpravyDavky(amountCtrl.text, l10n) != null
                        ? null
                        : () async {
                      // ⭐ M05 / Q2a (V2a-M2): oprava jde do TRVALÉ fronty
                      // (`pending_update`) a odešle ji sync — i když je teď
                      // telefon bez signálu. Jednorázový PATCH je pryč.
                      final chyba = await ulozitOpravuDavky(
                        dao: GetIt.instance<InsulinDoseDao>(),
                        dose: dose,
                        amountText: amountCtrl.text,
                        insulinType: insulinType,
                        timestamp: ts,
                        isPrime: isPrime,
                        l10n: l10n,
                      );
                      if (chyba != null) {
                        if (ctx.mounted) {
                          ScaffoldMessenger.of(ctx).showSnackBar(
                            SnackBar(content: Text(chyba)),
                          );
                        }
                        return;
                      }
                      // 💉 PROSTŘIK-AUTO: ruční odznačení ⇒ pravidlo pera
                      // tuhle dávku už nikdy znovu neoznačí.
                      if (isPrime != dose.isPrime) {
                        unawaited(
                          recordManualPrimeChange(
                            settings: GetIt.instance<UserSettingsService>(),
                            localUuid: dose.localUuid,
                            wasPrime: dose.isPrime,
                            isPrime: isPrime,
                          ).then((_) => onZmenaProstriku()),
                        );
                      }
                      cubit.loadData();
                      if (ctx.mounted) Navigator.pop(ctx);
                      _spustitSyncNaPozadi();
                    },
                    child: Text(l10n.save),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _confirmDeleteInsulin(
    BuildContext context,
    RecordHistoryCubit cubit,
    InsulinDoseRow dose,
  ) async {
    // ⭐ U14 / E4: potvrzení vytažené do [potvrditSmazaniDavky] (tentýž
    // dialog otevírá „Ano, je to tatáž" po skenu pera). Chování beze změny.
    if (!await potvrditSmazaniDavky(context)) return;
    // ⭐ M29 / Q2f (V2a-M2): tombstone lokálně HNED (zmizí z historie
    // i IOB), smazání na serveru odešle sync — i bez signálu. Dřív se
    // lokálně nesmazalo nic a offline DELETE tiše propadl.
    await smazatDavkuZHistorie(
      dao: GetIt.instance<InsulinDoseDao>(),
      dose: dose,
    );
    cubit.loadData();
    _spustitSyncNaPozadi();
  }

  // M257b: Rescue tile with tap-to-edit
  Widget _buildRescueTile(BuildContext context, RescueEventRow rescue) {
    final unitLabel = rescue.unitType == 'kostky'
        ? 'kostky cukru'
        : rescue.unitType == 'lzicky'
            ? 'l\u017Ei\u010Dky medu'
            : '';
    // Popisek jednotky u NOV\u00DDCH z\u00E1znam\u016F nese n\u00E1zev kusu z katalogu
    // (\u201Etableta", \u201Ebonbon", \u201E100 ml"); legacy pseudojednotky v\u00FD\u0161e.
    final label = unitLabel.isNotEmpty ? unitLabel : (rescue.unitType ?? '');
    final amountStr = rescue.amount != null
        ? '${mmolUi(context, rescue.amount!)} $label'.trim()
        : 'L\u00E9\u010Dba hypo';
    // Gramy (migrace 0071). `~` = ODHAD (`carbs_source` != 'declared') \u2014
    // u\u017Eivatel mus\u00ED poznat, kter\u00E9 \u010D\u00EDslo je opsan\u00E9 z obalu a kter\u00E9 dopo\u010Dten\u00E9.
    final grams = rescue.carbsGrams;
    final gramsStr = grams == null
        ? null
        : '${rescue.carbsSource == 'declared' ? '' : '~'}'
            '${mmolUi(context, grams, mista: grams == grams.roundToDouble() ? 0 : 1)} g '
            'sacharid\u016F';
    final note = rescue.note;
    final subtitleText = [
      if (gramsStr != null) gramsStr,
      if (note != null && note.isNotEmpty) note,
    ].join(' \u00B7 ');
    return ListTile(
      leading: const Icon(Icons.healing, color: SemanticColors.lecbaHypa),
      title: Text(amountStr),
      subtitle: subtitleText.isNotEmpty
          ? Text(subtitleText, overflow: TextOverflow.ellipsis)
          : null,
      trailing: _TimeChip(ts: rescue.timestamp),
      onTap: () => _showRescueEditDialog(context, rescue),
      onLongPress: () => _showRescueActions(context, rescue),
    );
  }

  // M257b: Edit dialog for rescue event
  void _showRescueEditDialog(BuildContext context, RescueEventRow rescue) {
    final cubit = context.read<RecordHistoryCubit>();
    var timestamp = rescue.timestamp;
    var unitType = rescue.unitType;
    var amount = rescue.amount;
    final noteCtrl = TextEditingController(text: rescue.note ?? '');
    // 🔢 N10 kolo 2: předvyplnění s čárkou podle jazyka (jen zobrazení;
    // ukládání čte čárku i tečku — [mnozstviLecbyHypoZTextu]).
    final amountCtrl = TextEditingController(
      text: amount != null
          ? desetinnaCarkaVTextuUi(context, amount.toStringAsFixed(1))
          : '',
    );

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => Padding(
          padding: EdgeInsets.only(
            left: 20,
            right: 20,
            top: 20,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 20,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'Upravit l\u00E9\u010Dbu hypo',
                style: Theme.of(ctx).textTheme.titleMedium,
              ),
              const SizedBox(height: 16),
              // Date + time
              ListTile(
                leading: const Icon(Icons.calendar_today),
                title: Text(
                  '${timestamp.day}.${timestamp.month}.${timestamp.year}  '
                  '${timestamp.hour.toString().padLeft(2, '0')}:'
                  '${timestamp.minute.toString().padLeft(2, '0')}',
                ),
                onTap: () async {
                  final d = await showDatePicker(
                    context: ctx,
                    initialDate: timestamp,
                    firstDate: DateTime.now().subtract(const Duration(days: 30)),
                    lastDate: DateTime.now(),
                  );
                  if (d == null || !ctx.mounted) return;
                  final t = await showTimePicker(
                    context: ctx,
                    initialTime: TimeOfDay.fromDateTime(timestamp),
                  );
                  if (t == null) return;
                  setSheetState(() {
                    timestamp = DateTime(d.year, d.month, d.day, t.hour, t.minute);
                  });
                },
              ),
              // Unit type dropdown
              DropdownButtonFormField<String?>(
                initialValue: unitType,
                decoration: const InputDecoration(
                  labelText: 'Jednotka',
                  border: OutlineInputBorder(),
                ),
                items: const [
                  DropdownMenuItem(value: null, child: Text('\u2014 nic')),
                  DropdownMenuItem(value: 'kostky', child: Text('Kostky cukru')),
                  DropdownMenuItem(value: 'lzicky', child: Text('L\u017Ei\u010Dky medu/d\u017Eemu')),
                ],
                onChanged: (v) => setSheetState(() => unitType = v),
              ),
              const SizedBox(height: 12),
              // Amount
              TextFormField(
                key: const Key('lecba_hypo_uprava_mnozstvi'),
                controller: amountCtrl,
                decoration: InputDecoration(
                  // 🔴 DK11: nečitelné číslo ⇒ chyba u pole, ne tiché null.
                  errorText: chybaMnozstviLecbyHypo(amountCtrl.text),
                  labelText: 'Mno\u017Estv\u00ED',
                  border: const OutlineInputBorder(),
                ),
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                onChanged: (_) => setSheetState(() {}),
              ),
              const SizedBox(height: 12),
              // Note
              TextFormField(
                controller: noteCtrl,
                decoration: const InputDecoration(
                  labelText: 'Pozn\u00E1mka',
                  border: OutlineInputBorder(),
                ),
                maxLength: 200,
              ),
              const SizedBox(height: 16),
              Row(
                children: [
                  // Delete button
                  TextButton.icon(
                    onPressed: () {
                      Navigator.pop(ctx);
                      _confirmDelete(context, cubit, rescue.localId);
                    },
                    icon: Icon(Icons.delete_outline, color: context.gb.bad),
                    label: Text('Smazat', style: TextStyle(color: context.gb.bad)),
                  ),
                  const Spacer(),
                  // Save button
                  FilledButton.icon(
                    key: const Key('lecba_hypo_uprava_ulozit'),
                    onPressed: chybaMnozstviLecbyHypo(amountCtrl.text) != null
                        ? null
                        : () {
                      final parsedAmount =
                          mnozstviLecbyHypoZTextu(amountCtrl.text);
                      cubit.updateRescue(
                        localId: rescue.localId,
                        timestamp: timestamp,
                        unitType: unitType,
                        amount: parsedAmount,
                        note: noteCtrl.text.isEmpty ? null : noteCtrl.text,
                      );
                      Navigator.pop(ctx);
                    },
                    icon: const Icon(Icons.check),
                    label: const Text('Ulo\u017Eit'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _showRescueActions(BuildContext context, RescueEventRow rescue) {
    final cubit = context.read<RecordHistoryCubit>();
    showModalBottomSheet(
      context: context,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.edit),
              title: const Text('Upravit'),
              onTap: () {
                Navigator.pop(ctx);
                _showRescueEditDialog(context, rescue);
              },
            ),
            ListTile(
              leading: Icon(Icons.delete, color: context.gb.bad),
              title: Text('Smazat', style: TextStyle(color: context.gb.bad)),
              onTap: () {
                Navigator.pop(ctx);
                _confirmDelete(context, cubit, rescue.localId);
              },
            ),
          ],
        ),
      ),
    );
  }

  void _confirmDelete(
    BuildContext context,
    RecordHistoryCubit cubit,
    int localId,
  ) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Smazat z\u00E1znam?'),
        content: const Text('Opravdu chcete smazat tento z\u00E1znam l\u00E9\u010Dby hypo?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Zru\u0161it'),
          ),
          TextButton(
            onPressed: () {
              cubit.deleteRescue(localId);
              Navigator.pop(ctx);
            },
            child: Text('Smazat', style: TextStyle(color: context.gb.bad)),
          ),
        ],
      ),
    );
  }
}

class _TimeChip extends StatelessWidget {
  final DateTime ts;
  const _TimeChip({required this.ts});

  @override
  Widget build(BuildContext context) {
    final local = ts.isUtc ? ts.toLocal() : ts;
    final time =
        '${local.hour.toString().padLeft(2, '0')}:${local.minute.toString().padLeft(2, '0')}';
    final date = '${local.day}.${local.month}.';
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        // R8-C3: šedá natvrdo měla na bílé 2,68 : 1 ⇒ text3 z tématu.
        Text(time, style: TextStyle(fontSize: 12, color: context.gb.text3)),
        Text(date, style: TextStyle(fontSize: 10, color: context.gb.text3)),
      ],
    );
  }
}

// --- U3-1 + RUN8 B11: ruční glykémie (zobrazení, úprava, smazání) ---

/// ⭐ U3-1 (8. 10. 2026): stav odeslání ruční glykémie podle `syncStatus`.
/// ⛔ Nic se netvrdí naslepo: neznámý stav ⇒ „nevíme".
/// ⭐ RUN8 B11: čekající úprava / smazání ⇒ „změna čeká na odeslání“.
@visibleForTesting
String textRucniGlykemieInfo(GlucoseReadingRow r, AppLocalizations l10n) {
  return switch (r.syncStatus) {
    'synced' => l10n.recordHistoryManualGlucoseSynced,
    'pending' => l10n.recordHistoryManualGlucosePending,
    GlucoseReadingDao.stavCekaOprava ||
    GlucoseReadingDao.stavCekaSmazani =>
      l10n.recordHistoryManualGlucoseChangePending,
    GlucoseReadingDao.stavOdmitnuto => l10n.recordHistoryManualGlucoseRejected,
    _ => l10n.recordHistoryManualGlucoseSyncUnknown,
  };
}

/// ⭐ RUN8 B11: hodnota ruční glykémie z textu (čárka i tečka), zaokrouhlená
/// na 0,1 mmol/L, v rozsahu obrazovky zápisu (1,0–25,0). `null` = neplatné.
/// ⛔ Do výpočtu dávky nic nepočítá — jen opravuje zapsané měření.
double? hodnotaRucniGlykemieZTextu(String vstup) {
  final t = vstup.trim().replaceAll(',', '.');
  if (t.isEmpty) return null;
  final v = double.tryParse(t);
  if (v == null || !v.isFinite) return null;
  final z = (v * 10).round() / 10;
  if (z < 1.0 || z > 25.0) return null;
  return z;
}

/// ⭐ U3-1: dlaždice ruční glykémie v Deníku — čas, hodnota (mmol/L, jako
/// obrazovka zápisu) a zdroj „ruční měření". Barvy z tématu (tmavý režim).
///
/// ⭐ RUN8 B11 (5. 11. 2026, majitel „udělej rovnou v run8“): ťuknutí /
/// dlouhý stisk ⇒ nabídka „Upravit hodnotu“ / „Smazat“ + stav odeslání.
/// Smazání VŽDY až po potvrzení. Změna jde do trvalé fronty (odešle se,
/// až bude signál). ⛔ CGM ze senzoru tu není (Deník ukazuje jen ruční).
/// ⛔ Uložené návrhy dávek se zpětně nepřepočítávají (věta v dialozích).
class RucniGlykemieDlazdice extends StatelessWidget {
  final GlucoseReadingRow reading;

  /// Po úspěšné úpravě / smazání (Deník přenačte seznam a spustí sync).
  final VoidCallback? onZmeneno;

  const RucniGlykemieDlazdice({
    super.key,
    required this.reading,
    this.onZmeneno,
  });

  GlucoseReadingDao? get _dao => GetIt.instance.isRegistered<GlucoseReadingDao>()
      ? GetIt.instance<GlucoseReadingDao>()
      : null;

  void _snack(BuildContext context, String text) {
    ScaffoldMessenger.maybeOf(context)
      ?..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _nabidka(BuildContext context) async {
    final l10n = AppLocalizations.of(context)!;
    final volba = await showModalBottomSheet<String>(
      context: context,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              title: Text(
                '${mmolUi(ctx, reading.value)} mmol/L · '
                '${l10n.recordHistoryManualGlucoseLabel}',
              ),
              subtitle: Text(textRucniGlykemieInfo(reading, l10n)),
            ),
            ListTile(
              key: const ValueKey('rucni-glykemie-upravit'),
              leading: const Icon(Icons.edit_outlined),
              title: Text(l10n.recordHistoryManualGlucoseEdit),
              onTap: () => Navigator.pop(ctx, 'upravit'),
            ),
            ListTile(
              key: const ValueKey('rucni-glykemie-smazat'),
              leading: Icon(
                Icons.delete_outline,
                color: Theme.of(ctx).colorScheme.error,
              ),
              title: Text(
                l10n.recordHistoryManualGlucoseDelete,
                style: TextStyle(color: Theme.of(ctx).colorScheme.error),
              ),
              onTap: () => Navigator.pop(ctx, 'smazat'),
            ),
          ],
        ),
      ),
    );
    if (!context.mounted) return;
    if (volba == 'upravit') {
      await _upravit(context);
    } else if (volba == 'smazat') {
      await _smazat(context);
    }
  }

  Future<void> _upravit(BuildContext context) async {
    final l10n = AppLocalizations.of(context)!;
    final dao = _dao;
    if (dao == null) return;
    final hodnota = await showDialog<double>(
      context: context,
      builder: (_) => _UpravaRucniGlykemieDialog(
        puvodni: mmolUi(context, reading.value),
      ),
    );
    if (hodnota == null || !context.mounted) return;
    final ok = await dao.upravitRucni(
      localUuid: reading.localUuid,
      hodnota: hodnota,
    );
    if (!context.mounted) return;
    _snack(
      context,
      ok
          ? l10n.recordHistoryManualGlucoseUpdated
          : l10n.recordHistoryManualGlucoseNotEditable,
    );
    if (ok) onZmeneno?.call();
  }

  Future<void> _smazat(BuildContext context) async {
    final l10n = AppLocalizations.of(context)!;
    final dao = _dao;
    if (dao == null) return;
    final ml = MaterialLocalizations.of(context);
    final t = reading.timestamp.toLocal();
    final kdy = '${ml.formatShortDate(t)} '
        '${ml.formatTimeOfDay(TimeOfDay.fromDateTime(t), alwaysUse24HourFormat: true)}';
    final potvrzeno = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.recordHistoryManualGlucoseDeleteTitle),
        content: Text(
          '${l10n.recordHistoryManualGlucoseDeleteBody(mmolUi(ctx, reading.value), kdy)}'
          '\n\n${l10n.recordHistoryManualGlucoseNoRecalc}',
        ),
        actions: [
          TextButton(
            key: const ValueKey('rucni-glykemie-smazat-zpet'),
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.cancel),
          ),
          TextButton(
            key: const ValueKey('rucni-glykemie-smazat-potvrdit'),
            onPressed: () => Navigator.pop(ctx, true),
            style: TextButton.styleFrom(
              foregroundColor: Theme.of(ctx).colorScheme.error,
            ),
            child: Text(l10n.recordHistoryManualGlucoseDelete),
          ),
        ],
      ),
    );
    if (potvrzeno != true || !context.mounted) return;
    final ok = await dao.smazatRucni(reading.localUuid);
    if (!context.mounted) return;
    _snack(
      context,
      ok
          ? l10n.recordHistoryManualGlucoseDeletedDone
          : l10n.recordHistoryManualGlucoseNotEditable,
    );
    if (ok) onZmeneno?.call();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cs = Theme.of(context).colorScheme;
    return ListTile(
      leading: Icon(Icons.water_drop, color: cs.primary),
      title: Text(
        '${mmolUi(context, reading.value)} mmol/L',
        style: TextStyle(fontWeight: FontWeight.w600, color: cs.onSurface),
      ),
      subtitle: Text(
        l10n.recordHistoryManualGlucoseLabel,
        style: TextStyle(color: cs.onSurfaceVariant),
      ),
      trailing: _TimeChip(ts: reading.timestamp),
      onTap: () => _nabidka(context),
      onLongPress: () => _nabidka(context),
    );
  }
}

/// ⭐ RUN8 B11: dialog nové hodnoty ruční glykémie (mmol/L). Vrací hodnotu,
/// nebo `null` (zrušeno). Neplatné číslo ⇒ řekne proč a ⛔ nic neuloží.
class _UpravaRucniGlykemieDialog extends StatefulWidget {
  const _UpravaRucniGlykemieDialog({required this.puvodni});

  final String puvodni;

  @override
  State<_UpravaRucniGlykemieDialog> createState() =>
      _UpravaRucniGlykemieDialogState();
}

class _UpravaRucniGlykemieDialogState
    extends State<_UpravaRucniGlykemieDialog> {
  late final TextEditingController _ctrl =
      TextEditingController(text: widget.puvodni);
  bool _chyba = false;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  void _ulozit() {
    final v = hodnotaRucniGlykemieZTextu(_ctrl.text);
    if (v == null) {
      setState(() => _chyba = true);
      return;
    }
    Navigator.pop(context, v);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final cs = Theme.of(context).colorScheme;
    return AlertDialog(
      title: Text(l10n.recordHistoryManualGlucoseEditTitle),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          TextField(
            key: const ValueKey('rucni-glykemie-hodnota'),
            controller: _ctrl,
            autofocus: true,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(
              labelText: l10n.recordHistoryManualGlucoseEditHint,
              suffixText: 'mmol/L',
            ),
            onSubmitted: (_) => _ulozit(),
          ),
          if (_chyba) ...[
            const SizedBox(height: 8),
            Text(
              l10n.recordHistoryManualGlucoseEditInvalid,
              key: const ValueKey('rucni-glykemie-chyba'),
              style: TextStyle(color: cs.error),
            ),
          ],
          const SizedBox(height: 12),
          Text(
            l10n.recordHistoryManualGlucoseNoRecalc,
            style: TextStyle(color: cs.onSurfaceVariant),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          key: const ValueKey('rucni-glykemie-ulozit'),
          onPressed: _ulozit,
          child: Text(l10n.save),
        ),
      ],
    );
  }
}
