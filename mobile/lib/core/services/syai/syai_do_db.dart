/// 🔌 SYAI (vlna Syai, fáze 2, 27. 10. 2026): přenos měření Syai z fronty do
/// lokální DB (Drift) — v POPŘEDÍ.
///
/// ## Proč
/// Izolát na pozadí Drift nemá (jen alarmy + push na server). Bez tohohle by
/// se Syai do grafu / Přehledu / stránky Syai dostalo jen oklikou přes server
/// — a při výpadku serveru vůbec. Volá se z `DashboardBloc._maybeServerSync`
/// (otevření appky, návrat z pozadí, à 5 min v popředí).
///
/// ## Pravidla
///   * vlastní kurzor [SyaiKlice.prefKurzorDb] (⛔ sdílet s kurzorem pushe
///     na pozadí — ten se posouvá jen po potvrzení serverem),
///   * idempotence `syai_{epoch_s}` = `localUuid` (= `idempotency_key` při
///     pushi z popředí; server dedupuje s kopií z pozadí) + kontrola
///     `existsByTimestampAndSource` jako u Dexcomu,
///   * ochrana účtu jako u Dexcomu (AUD7-001 / M12): generace účtu na začátku
///     + aktivní relace; změna během zápisu ⇒ zbytek ⛔ zapsat, kurzor ⛔ posunout,
///   * rozsah / čas = táž pravidla jako Dexcom (už ve [SyaiFronta.vyber]),
///   * ⛔ výpočet dávky, IOB, alarmy — jen zápis změřených hodnot.
library;

import 'dart:async';
import 'dart:io';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart' show MissingPluginException;
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_session.dart';
import 'package:mobile/core/services/libre_link_up_service.dart'
    show activeCgmUserId;
import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';

/// Výsledek jednoho přenosu (diagnostika / testy).
class SyaiDoDbVysledek {
  const SyaiDoDbVysledek({
    this.zapsano = 0,
    this.preskoceno = 0,
    this.prerusenoUctem = false,
    this.chyba,
  });

  final int zapsano;

  /// Už v DB (stejný čas + zdroj) nebo kolize klíče.
  final int preskoceno;

  /// Účet se během zápisu změnil ⇒ zbytek zahozen, kurzor nepohnut.
  final bool prerusenoUctem;

  final String? chyba;
}

/// V-4: je výjimka zápisu kolize unikátního klíče (SQLite
/// `SQLITE_CONSTRAINT_UNIQUE` 2067 / `UNIQUE constraint failed`)? Taková
/// kolize = řádek s týmž klíčem v DB UŽ JE ⇒ bezpečné přeskočit.
@visibleForTesting
bool jeKolizeUnikatnihoKlice(Object e) {
  final t = e.toString();
  return t.contains('UNIQUE constraint failed') ||
      t.contains('SqliteException(2067)');
}

/// Přenos fronta Syai → Drift.
class SyaiDoDb {
  SyaiDoDb._();

  /// ⭐ V-4 diagnostika (29. 10. 2026, DK11): zápis do DB selhal ⇒ uložit
  /// PRVNÍ čas selhání ([SyaiKlice.prefDbZapisChybaOd]) a kolik hodnot čeká
  /// ([SyaiKlice.prefDbZapisChybaPocet]); přenos bez chyby ⇒ smazat.
  /// ⛔ Kurzor, fronta ani alarmy se tím nemění. Nehází.
  @visibleForTesting
  static Future<void> zapisDiagnostikuZapisu(
    SharedPreferences p, {
    required bool chyba,
    required int nezapsano,
    required DateTime ted,
  }) async {
    try {
      if (!chyba) {
        if (p.containsKey(SyaiKlice.prefDbZapisChybaOd) ||
            p.containsKey(SyaiKlice.prefDbZapisChybaPocet)) {
          await p.remove(SyaiKlice.prefDbZapisChybaOd);
          await p.remove(SyaiKlice.prefDbZapisChybaPocet);
          debugPrint('[Syai] DB: zapis zase funguje');
        }
        return;
      }
      if (p.getInt(SyaiKlice.prefDbZapisChybaOd) == null) {
        await p.setInt(SyaiKlice.prefDbZapisChybaOd, ted.millisecondsSinceEpoch);
      }
      await p.setInt(SyaiKlice.prefDbZapisChybaPocet, nezapsano);
      debugPrint(
        '[Syai] DB: syai_db_zapis od '
        '${p.getInt(SyaiKlice.prefDbZapisChybaOd)}, ceka $nezapsano',
      );
    } catch (e) {
      debugPrint('[Syai] DB: diagnostika zapisu: $e');
    }
  }

  /// ZK-6 (27. 10. 2026): přenosy jdou PO SOBĚ (dřív „už běží ⇒ nic").
  /// Kdo zavolá [preved] během běžícího přenosu, počká na něj a pak přenese
  /// sám — kalkulačka tak dostane i měření, které přišlo mezitím.
  static Future<void> _zamek = Future<void>.value();

  /// Přenese nová měření (za [SyaiKlice.prefKurzorDb]). Nehází.
  ///
  /// [porad] / [maRelaci] / [userId] / [dir] jen pro testy (výchozí = jako
  /// Dexcom: generace účtu + `AccountSession.hasActiveSession`).
  static Future<SyaiDoDbVysledek> preved({
    required GlucoseReadingDao dao,
    SharedPreferences? prefs,
    Directory? dir,
    DateTime? ted,
    int? userId,
    bool Function()? porad,
    Future<bool> Function()? maRelaci,
    bool vcetneVypnuteho = false,
  }) async {
    final predchozi = _zamek;
    final hotovo = Completer<void>();
    _zamek = hotovo.future;
    try {
      await predchozi;
      return await _preved(
        dao: dao,
        prefs: prefs,
        dir: dir,
        ted: ted,
        userId: userId,
        porad: porad,
        maRelaci: maRelaci,
        vcetneVypnuteho: vcetneVypnuteho,
      );
    } finally {
      hotovo.complete();
    }
  }

  static Future<SyaiDoDbVysledek> _preved({
    required GlucoseReadingDao dao,
    SharedPreferences? prefs,
    Directory? dir,
    DateTime? ted,
    int? userId,
    bool Function()? porad,
    Future<bool> Function()? maRelaci,
    bool vcetneVypnuteho = false,
  }) async {
    try {
      final generace = AccountScope.currentGeneration;
      final poradOk = porad ?? () => AccountScope.isCurrent(generace);
      final p = prefs ?? await SharedPreferences.getInstance();
      await p.reload();
      // [vcetneVypnuteho]: před přepnutím účtu se převádí i fronta
      // vypnutého Syai (při vypnutí zůstává — jsou to změřené hodnoty).
      if (!vcetneVypnuteho && !SyaiNastaveni.jeZapnuto(p)) {
        return const SyaiDoDbVysledek();
      }
      if (!poradOk() ||
          !await (maRelaci ?? AccountSession.hasActiveSession)()) {
        return const SyaiDoDbVysledek(prerusenoUctem: true);
      }

      final slozka = dir ?? await SyaiNastaveni.slozka();
      final kurzor = p.getInt(SyaiKlice.prefKurzorDb);
      final davka = await SyaiFronta.vyber(
        dir: slozka,
        ted: ted ?? DateTime.now(),
        kurzor: kurzor,
        hranice: SyaiFronta.hranice(p), // V-2: předchozí účet ⛔ do DB
      ).timeout(const Duration(seconds: 10));
      final uid = userId ?? activeCgmUserId(null);

      var zapsano = 0;
      var preskoceno = 0;
      // V-4: první měření, které se NEPODAŘILO zapsat (a není v DB) ⇒ přenos
      // stojí a kurzor jde jen PŘED něj (příště se zkusí znovu).
      int? zastavenoNaPrijato;
      String? chybaZapisu;
      var nezapsano = 0; // V-4 diagnostika: kolik hodnot čeká
      for (final m in davka.polozky) {
        if (!poradOk()) {
          return SyaiDoDbVysledek(
            zapsano: zapsano,
            preskoceno: preskoceno,
            prerusenoUctem: true,
          );
        }
        final bool uzVDb;
        try {
          uzVDb = await dao.existsByTimestampAndSource(
            m.cas,
            SyaiKlice.zdrojGlykemie,
          );
        } catch (e) {
          // ⭐ R2-15 (29. 10. 2026, DK11): chyba / timeout DOTAZU do DB
          // dřív skončila bez V-4 diagnostiky (jen `syai_exception` /
          // `syai_timeout`). Teď ji stránka Syai uvidí jako selhání zápisu
          // (od kdy, kolik hodnot čeká). ⛔ Jen diagnostika — tok (vnější
          // `catch`, kurzor beze změny) zůstává jako dřív.
          debugPrint('[Syai] DB: dotaz ${m.idempotencyKey} selhal: $e');
          if (poradOk()) {
            await zapisDiagnostikuZapisu(
              p,
              chyba: true,
              nezapsano: davka.polozky.length - zapsano - preskoceno,
              ted: DateTime.now(),
            );
          }
          rethrow;
        }
        if (uzVDb) {
          preskoceno++;
          continue;
        }
        if (!poradOk()) {
          return SyaiDoDbVysledek(
            zapsano: zapsano,
            preskoceno: preskoceno,
            prerusenoUctem: true,
          );
        }
        final now = DateTime.now();
        try {
          await dao.insertReading(
            GlucoseReadingsTableCompanion(
              // DETERMINISTICKÝ localUuid = idempotency_key (jako Dexcom).
              localUuid: Value(m.idempotencyKey),
              userId: Value(uid),
              value: Value(m.hodnotaMmol),
              timestamp: Value(m.cas),
              source: const Value(SyaiKlice.zdrojGlykemie),
              syncStatus: const Value('pending'),
              createdAtLocal: Value(now),
              updatedAtLocal: Value(now),
            ),
          );
          zapsano++;
        } catch (e) {
          // ⭐ V-4 (27. 10. 2026): kolize je bezpečná JEN když měření v DB
          // opravdu JE (localUuid unique ⇒ souběh / kopie ze serveru). Jiná
          // chyba (zamčená DB, plný disk, SQLCipher) ⇒ STOP: dřív se počítala
          // jako „kolize" a kurzor ji přeskočil ⇒ hodnota v DB chyběla navždy.
          var vDb = false;
          try {
            vDb = await dao.existsByTimestampAndSource(
              m.cas,
              SyaiKlice.zdrojGlykemie,
            );
          } catch (_) {
            vDb = false;
          }
          if (vDb || jeKolizeUnikatnihoKlice(e)) {
            preskoceno++;
            debugPrint('[Syai] DB: ${m.idempotencyKey} uz v DB');
            continue;
          }
          debugPrint('[Syai] DB: zapis ${m.idempotencyKey} selhal: $e');
          chybaZapisu = 'syai_db_zapis';
          zastavenoNaPrijato = m.prijatoMs;
          break;
        }
      }

      // Kurzor: celý přečtený rozsah, nebo (V-4) jen PŘED nejmenší `prijato`
      // nezapsaných měření (řadí se podle času MĚŘENÍ, kurzor jde podle času
      // PŘIJETÍ ⇒ minimum přes selhané a všechna za ním).
      var novy = davka.novyKurzor;
      if (zastavenoNaPrijato != null) {
        var min = zastavenoNaPrijato;
        var zaChybou = false;
        for (final m in davka.polozky) {
          if (m.prijatoMs == zastavenoNaPrijato) zaChybou = true;
          if (zaChybou && m.prijatoMs < min) min = m.prijatoMs;
        }
        novy = min - 1;
        for (final m in davka.polozky) {
          if (m.prijatoMs >= min) nezapsano++;
        }
      }
      // ⭐ V-4 diagnostika (29. 10. 2026, DK11): trvalé selhání zápisu
      // ⛔ potichu — stránka Syai řekne, od kdy a kolik hodnot čeká.
      if (poradOk()) {
        await zapisDiagnostikuZapisu(
          p,
          chyba: chybaZapisu != null,
          nezapsano: nezapsano,
          ted: DateTime.now(),
        );
      }
      if (novy != null && poradOk()) {
        if (novy > (p.getInt(SyaiKlice.prefKurzorDb) ?? 0)) {
          await p.setInt(SyaiKlice.prefKurzorDb, novy);
          // V-1 (b): staré díly potvrzené OBĚMA kurzory smí pryč.
          await SyaiFronta.uklidDiluZPrefs(prefs: p, dir: slozka);
        }
      }
      return SyaiDoDbVysledek(
        zapsano: zapsano,
        preskoceno: preskoceno,
        chyba: chybaZapisu,
      );
    } on TimeoutException {
      return const SyaiDoDbVysledek(chyba: 'syai_timeout');
    } catch (e) {
      debugPrint('[Syai] prenos do DB selhal: $e');
      return const SyaiDoDbVysledek(chyba: 'syai_exception');
    }
  }

  /// ⭐ ZK-6 (schváleno majitelem 27. 10. 2026 „ZK6 jednoznacne opravit"):
  /// PŘED načtením vstupů kalkulačky (jídlo i Korekce) převede frontu Syai
  /// do DB, ať existující „nejnovější z DB" v kalkulačce vezme NEJNOVĚJŠÍ
  /// hodnotu, kterou telefon má (dřív až o ~4,5 min starší — kurzor DB
  /// stál, dokud Přehled nespustil 5min sync). ⛔ Výpočet dávky se nemění —
  /// jen se dřív zapíše změřená hodnota. Nejdéle [limit], pak se pokračuje
  /// s tím, co v DB je (kalkulačka nikdy nečeká déle). Nehází.
  static Future<void> predVstupemDavky({
    required GlucoseReadingDao dao,
    Duration limit = const Duration(seconds: 3),
    SharedPreferences? prefs,
    Directory? dir,
    DateTime? ted,
    int? userId,
    bool Function()? porad,
    Future<bool> Function()? maRelaci,
  }) async {
    try {
      await preved(
        dao: dao,
        prefs: prefs,
        dir: dir,
        ted: ted,
        userId: userId,
        porad: porad,
        maRelaci: maRelaci,
      ).timeout(limit);
    } catch (_) {
      // fail-open: kalkulačka vezme to, co v DB je (a ukáže stáří)
    }
  }

  static String? _videnoPopredi;

  @visibleForTesting
  static void resetPodnetuProTest() => _videnoPopredi = null;

  /// ZK-6: podnět Syai v POPŘEDÍ (minutový tik Přehledu): změnila-li se
  /// fronta (velikost | čas změny), převede ji do DB ⇒ Přehled i otevřená
  /// kalkulačka mají čerstvou hodnotu do ~1 min (dřív až za 5 min). Levné:
  /// jen `stat` souboru, když se nic nezměnilo. Vrací, zda se převádělo.
  /// Nehází.
  static Future<bool> podnetPopredi({
    required GlucoseReadingDao dao,
    SharedPreferences? prefs,
    Directory? dir,
  }) async {
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      await p.reload();
      if (!SyaiNastaveni.jeZapnuto(p)) return false;
      final slozka = dir ?? await SyaiNastaveni.slozka();
      final f = File(
        '${slozka.path}${Platform.pathSeparator}${SyaiKlice.souborFronta}',
      );
      if (!await f.exists()) return false;
      final st = await f.stat();
      final podpis = '${st.size}|${st.modified.millisecondsSinceEpoch}';
      if (podpis == _videnoPopredi) return false;
      final r = await preved(dao: dao, prefs: p, dir: slozka);
      // Potvrdit jen úspěšný přenos (chyba ⇒ zkusí se příští minutu).
      if (r.chyba == null && !r.prerusenoUctem) _videnoPopredi = podpis;
      return true;
    } catch (_) {
      return false;
    }
  }
}

/// ⭐ „Nikdy o žádná data nepřijít" (majitel; ZK-4 dotažení 27. 10. 2026):
/// před přepnutím na JINÝ účet / server převede frontu Syai do lokální DB
/// jako neodeslané glykémie DOSAVADNÍHO účtu (`active_account_user_id`).
/// Tím je zachytí pojistka Q3 (odmítnutí + export / karanténa / „Patří vám?")
/// a sběr pro export. ⛔ Běží bez kontroly relace (při přihlašování jiného
/// účtu žádná není) — volat JEN z pojistky přepnutí.
///
/// `true` = fronta je v DB (nebo nebylo co převádět / platforma bez složky).
/// `false` = převod selhal ⇒ volající přepnutí ODMÍTNE (⛔ frontu mazat).
/// Nehází.
Future<bool> prevedFrontuSyaiPredPrepnutim({
  required AppDatabase db,
  SharedPreferences? prefs,
  Directory? dir,
  DateTime? ted,
}) async {
  try {
    final p = prefs ?? await SharedPreferences.getInstance();
    Directory slozka;
    try {
      slozka = dir ?? await SyaiNastaveni.slozka();
    } on MissingPluginException {
      return true; // bez platformy (testy) fronta Syai neexistuje
    } on FlutterError {
      return true; // bez inicializované platformy (čisté unit testy)
    }
    final a = p.getInt(SyaiKlice.prefKurzor) ?? 0;
    final kurzorDbPred = p.getInt(SyaiKlice.prefKurzorDb);
    final b = kurzorDbPred ?? 0;
    final chybi = (await SyaiFronta.vyber(
      dir: slozka,
      ted: ted ?? DateTime.now(),
      kurzor: a > b ? a : b,
      hranice: SyaiFronta.hranice(p), // V-2: předchozí účet ⛔ převádět
    ))
        .polozky;
    if (chybi.isEmpty) return true;
    final r = await SyaiDoDb.preved(
      dao: db.glucoseReadingDao,
      prefs: p,
      dir: slozka,
      ted: ted,
      userId: p.getInt(AccountScope.prefKeyActiveAccountUserId),
      porad: () => true,
      maRelaci: () async => true,
      vcetneVypnuteho: true,
    );
    // ⭐ Ověření KAŽDÉHO měření v DB (pojistka i po V-4, kdy `preved` kurzor
    // u selhaného zápisu zastaví — ⛔ věřit jen kurzoru). Chybí-li byť jedno ⇒
    // kurzor zpět (měření se dál počítají jako neodeslaná) a `false`.
    var vse = r.chyba == null && !r.prerusenoUctem;
    if (vse) {
      try {
        for (final m in chybi) {
          if (!await db.glucoseReadingDao
              .existsByTimestampAndSource(m.cas, SyaiKlice.zdrojGlykemie)) {
            vse = false;
            break;
          }
        }
      } catch (_) {
        vse = false;
      }
    }
    if (!vse) {
      if (kurzorDbPred == null) {
        await p.remove(SyaiKlice.prefKurzorDb);
      } else {
        await p.setInt(SyaiKlice.prefKurzorDb, kurzorDbPred);
      }
    }
    return vse;
  } catch (e) {
    debugPrint('[Syai] prevod pred prepnutim selhal: $e');
    return false;
  }
}
