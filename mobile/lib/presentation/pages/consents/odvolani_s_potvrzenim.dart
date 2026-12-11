/// Odvolání souhlasu, které umí PŘEDEM říct, co tím člověk vypne.
///
/// 🔴 PROČ TENHLE SOUBOR VZNIKL (15. 9. 2026)
/// ------------------------------------------
/// Dialog před odvoláním `third_party_integrations` byl napsaný **přímo
/// v `consents_page.dart`**. Jenže `revoke()` se v appce volá i odjinud —
/// z `reconsent_page.dart` (obrazovka s novým zněním souhlasů), která
/// prochází **všechny** účely včetně tohohle.
///
/// ⇒ Z obrazovky souhlasů se člověk dozvěděl, že si vypíná sběr;
/// z obrazovky nového znění ⛔ **ne**. Tatáž akce, dvě různá chování.
///
/// ⭐⭐ PRAVIDLO (ze `docs/CLAUDE-KNOWLEDGE-GOTCHAS.md`, které jsem sám
/// napsal a hned porušil): *Novou kontrolu dáváš tam, kde věc VZNIKÁ,
/// ⛔ ne tam, kde ses na ni zrovna díval.*
///
/// ⚠️ `wizard/v2/steps/summary_step.dart` sem ZÁMĚRNĚ nepatří — přepíná
/// jen `analytics_diagnostics`, u kterého server 409 nevrací. ⛔ Sahat tam
/// znamená riskovat průvodce kvůli stavu, který nenastane.
///
/// ⭐ Hlídá to `test/presentation/consents/odvolani_ma_jednu_cestu_test.dart`.
library;

import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/presentation/pages/consents/dopad_souhlasu.dart';

/// Kód, kterým server označí „tímhle odvoláním zastavíš sběr dat".
const String kKodZastaveniSberu = 'revoke_stops_data_collection';

/// Nouzová jména zdrojů pro případ, že server pošle jen klíče.
///
/// 🪤 Do 15. 9. tu stálo `klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'`
/// ⇒ **Garmin by se uživateli ukázal jako „FreeStyle Libre"**.
/// ⭐⭐ *Neznámý klíč se musí poznat jako neznámý, ⛔ ne spadnout do
/// posledního `else`.* Proto mapa + `null` pro neznámé.
const Map<String, String> kNazvyZdroju = <String, String>{
  'dexcom': 'Dexcom',
  'libre': 'FreeStyle Libre',
  'garmin': 'Garmin Connect',
  'oura': 'Oura Ring',
  // 🔌 Vlna Syai (S1, 27. 10. 2026): kdyby server poslal klíč `syai`.
  'syai': 'Syai',
};

/// 🔴🔴 Vytáhne užitečnou část těla chyby — AŤ JE ZABALENÁ JAKKOLI.
///
/// ## Tady byla ta chyba, která stála 15. 9. celý den
///
/// Router vyhazuje `HTTPException(detail={"code": …})`, takže jsem čekal
/// tělo `{"detail": {…}}`. Jenže backend má **globální obslužnou rutinu**
/// (`backend/main.py:638`), která KAŽDOU `HTTPException` přebalí:
///
/// ```python
/// content = {"error": detail, "status_code": exc.status_code}
/// ```
///
/// ⇒ Na telefon dorazí **`{"error": {…}, "status_code": 409}`** — a klíč
/// `detail` tam ⛔ **není vůbec**. Appka tedy 409 nepoznala a místo dialogu
/// ukázala „Změnu se nepodařilo uložit".
///
/// 🪤 A proč to testy nechytily: **napsal jsem je proti tvaru, který jsem si
/// vymyslel** (`{"detail": …}`), ⛔ ne proti tomu, co server posílá po drátě.
/// ⭐⭐ PRAVIDLO: *Test proti tvaru, který si vymyslím, neověřuje server —
/// ověřuje moji domněnku o něm.*
///
/// ⭐ Proto se zkouší **všechny tři** obaly. Fail-safe: rozhoduje
/// přítomnost `code`, ⛔ ne jméno obalu.
///
/// ⚖️ 22. 9. 2026: samotné rozbalení se přestěhovalo do
/// `core/utils/server_error_message.dart` (`konfliktniTelo`), protože ho
/// potřebuje i `describeApiError` — hláška k 409 `consent_text_missing`
/// (rozhodnutí majitele, bod 10). ⭐ Jméno i chování tady zůstávají beze
/// změny, ⛔ aby se nemusely přepisovat existující testy.
/// ⭐⭐ *Dvě různá čtení téhož těla se dřív nebo později rozejdou* — proto
/// ⛔ kopie, ⭐ ale delegace.
Map<dynamic, dynamic>? telo409(DioException e) => konfliktniTelo(e);

/// Je tohle odmítnutí „odvoláním se zastaví sběr"? (server 409)
///
/// ⭐ Rozhoduje **kód v těle**, ⛔ ne samotná 409 — ta se v appce používá
/// i jinde (`text_hash_mismatch` u souhlasů, duplicitní zápisy).
/// ⚠️ *Dvě různé příčiny za stejným stavovým kódem nejsou totéž.*
bool jeZastaveniSberu(DioException e) {
  if (e.response?.statusCode != 409) return false;
  return telo409(e)?['code'] == kKodZastaveniSberu;
}

/// Co se zastaví a co nevíme — rozebráno z odpovědi serveru.
@immutable
class DopadOdvolani {
  const DopadOdvolani({required this.zastaviSe, required this.nejiste});

  /// ✅ Víme, že tyhle zdroje se vypnou.
  final List<String> zastaviSe;

  /// ❔ NEVÍME, jestli jsou připojené. ⛔ Netvrdíme ani „vypne", ani „nevypne".
  final List<String> nejiste;

  /// Věta pro člověka. ⭐ Konkrétní, ⛔ ne „opravdu chcete?".
  String get popis {
    final casti = <String>[];
    if (zastaviSe.isNotEmpty) {
      casti.add('Zastaví se sběr dat z: ${zastaviSe.join(", ")}.');
    }
    if (nejiste.isNotEmpty) {
      casti.add(
        'U těchto zdrojů se nepodařilo zjistit, jestli jsou připojené: '
        '${nejiste.join(", ")} — sběr z nich se může zastavit také.',
      );
    }
    if (casti.isEmpty) {
      // ⛔ Server nic konkrétního neposlal. ⭐ Řekneme to obecně, ⛔ ale
      // nikdy netvrdíme, že se nic nestane.
      casti.add('Zastaví se sběr dat z připojených zdrojů.');
    }
    // 🔴 DOPLNĚNO 17. 9. 2026 — druhá polovina pravdy.
    //
    // 🪤 Dialog dosud říkal jen to, co se ZASTAVÍ. ⛔ Neřekl, co zůstane —
    // a uživatel tak mohl odejít s dojmem, že odvoláním souhlasu se jeho
    // data smažou. **Nesmažou.**
    //
    // ⭐⭐ ROZHODNUTÍ MAJITELE 16. 9. 2026: *„nechat data, ale říct to
    // nahlas."* Důvod: u `model_training` a `analytics_diagnostics` jsou
    // data **materiál** (odvoláním ztrácejí důvod existence), kdežto tady
    // jsou to **zdravotní záznamy pacienta** — a z nich se dělá report pro
    // lékařku. Smazat je při odvolání sběru by šlo ⛔ nevratně.
    //
    // ⭐⭐ PRAVIDLO: *Odvolání souhlasu se SBĚREM ⛔ není žádost o SMAZÁNÍ
    // záznamu. Jsou to dvě různá přání a mají mít dvě různá tlačítka.*
    //
    // ⚠️ ⛔ Tuhle větu neodstraňovat: bez ní je rozhodnutí naplněné jen
    // z poloviny — data zůstanou a nikdo to neřekne, což je ta horší půlka.
    casti.add(
      'Vaše dosud nasbíraná data (glykémie, dávky, jídla) '
      'v aplikaci ZŮSTANOU — potřebuje je přehled i report pro lékaře. '
      'Smazat je můžete zvlášť v Nastavení → Moje data.',
    );
    return casti.join('\n\n');
  }
}

/// Rozebere tělo 409. Zvládne i **starší server**, který posílá jen počty.
DopadOdvolani rozeberDopad(DioException e) {
  // ⭐ Tentýž rozbalovač jako [jeZastaveniSberu] — ⛔ dvě různá čtení téhož
  // těla by se dřív nebo později rozešla.
  final detail = telo409(e);
  if (detail == null) {
    return const DopadOdvolani(zastaviSe: [], nejiste: []);
  }

  // ⭐ Nová cesta (backend ≥ 1.14.0): jména staví SERVER, který jako jediný
  // ví, co se opravdu vypne. Appka je jen vypíše.
  final zastavi = _seznamTextu(detail['zastavi_se']);
  final nejiste = _seznamTextu(detail['nejiste']);
  if (zastavi.isNotEmpty || nejiste.isNotEmpty) {
    return DopadOdvolani(zastaviSe: zastavi, nejiste: nejiste);
  }

  // ⚠️ Nouzová cesta pro starší backend: jen `{klic: pocet}`.
  // ⛔ Nesmí zmizet — po nasazení appky dřív než serveru by jinak dialog
  // zůstal prázdný.
  final aktivni = detail['aktivni_integrace'];
  if (aktivni is! Map) {
    return const DopadOdvolani(zastaviSe: [], nejiste: []);
  }
  final zastavi2 = <String>[];
  final nejiste2 = <String>[];
  aktivni.forEach((klic, hodnota) {
    // ⭐ Neznámý klíč ukážeme tak, jak přišel. ⛔ Radši divné jméno než
    // jméno CIZÍHO zdroje.
    final jmeno = kNazvyZdroju[klic] ?? '$klic';
    if (hodnota is int && hodnota > 0) {
      zastavi2.add(jmeno);
    } else if (hodnota is int && hodnota < 0) {
      nejiste2.add(jmeno);
    }
    // ⛔ Nula do varování NEPATŘÍ — varovat před stavem, který nenastane,
    // je výcvik varování přehlížet.
  });
  return DopadOdvolani(zastaviSe: zastavi2, nejiste: nejiste2);
}

List<String> _seznamTextu(dynamic raw) {
  if (raw is! List) return const <String>[];
  return raw
      .map((e) => e?.toString().trim() ?? '')
      .where((s) => s.isNotEmpty)
      .toList(growable: false);
}

/// ⭐ Účel, u kterého dialog staví **server** (zná živý seznam zdrojů).
/// ⛔ Nepsat ten řetězec jinde v tomhle souboru podruhé.
const String _ucelSenzory = 'third_party_integrations';

/// ⚖️ Dialog PŘED odvoláním — ⭐ pro účely, kde appce stačí vlastní znalost.
///
/// ⭐ Mluví o **změně** (*„co se stane, když to teď vypnu"*), ⛔ ne o stavu.
/// Stav popisuje panel pod vypnutým přepínačem v `consents_page.dart`.
/// ⭐⭐ *„Nedat souhlas" a „odvolat souhlas" jsou dva různé úkony.*
///
/// ⛔ Tlačítko ⛔ NENÍ „OK" — pojmenovává, co udělá. Hlídá to test.
Future<bool> zeptejSeNaOdvolani(BuildContext context, String purpose) async {
  final dopad = dopadPro(purpose);
  final odpoved = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      key: const Key('odvolani_obecny_dialog'),
      title: Text(dopad?.nadpisOdvolani ?? 'Opravdu odvolat souhlas?'),
      content: SingleChildScrollView(
        child: Text(
          // ❔ Neznámý účel ⇒ ⛔ netvrdíme, že se nic nestane. ⭐ Přiznáme,
          // že nevíme, co přesně — a necháme rozhodnout člověka.
          dopad?.priOdvolani ??
              'Tenhle souhlas odvoláte. Aplikace zatím neumí popsat, co '
                  'přesně to vypne.\n\nSouhlas můžete kdykoli udělit znovu.',
        ),
      ),
      actions: [
        TextButton(
          key: const Key('odvolani_obecny_zrusit'),
          onPressed: () => Navigator.pop(dialogContext, false),
          child: const Text('Nechat zapnuté'),
        ),
        TextButton(
          key: const Key('odvolani_obecny_potvrdit'),
          onPressed: () => Navigator.pop(dialogContext, true),
          child: const Text('Přesto odvolat'),
        ),
      ],
    ),
  );
  return odpoved ?? false;
}

/// Dialog PŘED odvoláním. Vrací `true` = člověk to vědomě potvrdil.
///
/// 🔴 Bez tohohle by odvolání tiše zastavilo sběr — a u člověka jen
/// s Dexcomem tím i **noční hypo alarmy**.
Future<bool> zeptejSeNaZastaveniSberu(
  BuildContext context,
  DioException e,
) async {
  final dopad = rozeberDopad(e);
  final odpoved = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: const Text('Odvoláním se zastaví sběr dat'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(dopad.popis),
            const SizedBox(height: 12),
            // ⚠️ Tahle věta je ta nejdůležitější v celém dialogu.
            Text(
              'Pokud je to váš jediný zdroj glykémie, přestanou se '
              'vyhodnocovat i noční alarmy.',
              style: Theme.of(dialogContext).textTheme.bodyMedium?.copyWith(
                    fontWeight: FontWeight.bold,
                  ),
            ),
            const SizedBox(height: 12),
            const Text(
              'Souhlas můžete kdykoli udělit znovu a zdroje připojit zpět.',
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialogContext, false),
          child: const Text('Zrušit'),
        ),
        TextButton(
          onPressed: () => Navigator.pop(dialogContext, true),
          child: const Text('Odvolat a zastavit sběr'),
        ),
      ],
    ),
  );
  return odpoved ?? false;
}

/// ⭐ JEDINÁ cesta, kterou se v UI odvolává souhlas.
///
/// Vrací `true` = odvoláno, `false` = člověk couvl (⛔ **není to chyba**,
/// volající ⛔ nesmí ukázat chybovou hlášku).
/// Skutečné chyby (síť, server) propouští dál — ať si je volající ošetří
/// jako dosud.
Future<bool> odvolejSPotvrzenim({
  required BuildContext context,
  required ConsentsRepository repo,
  required String purpose,
}) async {
  // ⚖️ 19. 9. 2026 — DIALOG PŘED ODVOLÁNÍM U **KAŽDÉHO** ÚČELU.
  //
  // 🔴 NÁLEZ: do dneška se dialog ukázal ⛔ JEN u `third_party_integrations`,
  // protože ho vyvolávalo až **409 ze serveru**. Zbylých PĚT přepínačů se
  // vypínalo **úplně tiše** — člověk ztratil přehledy nebo možnost nahrát
  // laborky a ⛔ nedozvěděl se o tom ani slovo.
  //
  // ⭐⭐ *Souhlas jde odvolat jedním klepnutím. ⇒ Aspoň jednou větou musí
  // být vidět, co to klepnutí udělá.*
  //
  // ⚠️ SENZORY JDOU JINOU CESTOU ZÁMĚRNĚ: u nich server v 409 pošle
  // **jmenovitý seznam skutečně připojených zdrojů** — to appka sama neví.
  // ⇒ Náš obecný dialog by byl horší než ten serverový a dva dialogy za
  // sebou jsou horší než jeden. Proto se tu přeskakuje.
  if (purpose != _ucelSenzory) {
    if (!context.mounted) return false;
    final potvrzenoPredem = await zeptejSeNaOdvolani(context, purpose);
    if (!potvrzenoPredem) return false;
  }

  try {
    await repo.revoke(purpose);
    return true;
  } on DioException catch (e) {
    if (!jeZastaveniSberu(e)) {
      _cernaSkrinka(e, purpose, duvod: 'nerozpoznano');
      rethrow;
    }
    if (!context.mounted) {
      _cernaSkrinka(e, purpose, duvod: 'obrazovka_zmizela');
      return false;
    }
    final bool potvrzeno;
    try {
      potvrzeno = await zeptejSeNaZastaveniSberu(context, e);
    } catch (chyba) {
      // 🔴 Dialog sám spadl. ⛔ Tohle se ⛔ NESMÍ ztratit v obecné hlášce.
      _cernaSkrinka(e, purpose,
          duvod: 'dialog_spadl:${chyba.runtimeType}',);
      rethrow;
    }
    if (!potvrzeno) return false;
    // ⭐ Příznak se posílá AŽ TEĎ. ⛔ Nikdy automaticky — celý smysl je,
    // aby to člověk viděl a rozhodl.
    await repo.revoke(purpose, potvrzujiVypnutiSberu: true);
    return true;
  }
}

/// 🔴🔴 ČERNÁ SKŘÍŇKA — proč se dialog NEUKÁZAL.
///
/// 15. 9. 2026 stál celý den na otázce *„proč appka 409 nepoznala?"*.
/// Odpověď se nedala zjistit, protože chyba skončila v obecné hlášce
/// „Změnu se nepodařilo uložit" a do telemetrie šel jen stavový kód.
/// Reprodukce v testu (3 testy přes skutečnou obrazovku) přitom prochází.
///
/// ⭐⭐ PRAVIDLO: *Když se příčina nedá vyčíst, další výskyt ⛔ nesmí být
/// stejně němý jako ten předchozí.*
///
/// ⛔ ŽÁDNÁ zdravotní data: zapisují se jen **tvary** (`runtimeType`),
/// hodnota `code` (což je náš vlastní konstantní řetězec ze serveru)
/// a jména účelu. ⛔ Nikdy `zprava`, ⛔ nikdy tělo.
/// ⚠️ Fail-safe: ⛔ nikdy nevyhodí výjimku — diagnostika se ⛔ nesmí stát
/// důvodem, proč odvolání souhlasu selže ještě hůř.
void _cernaSkrinka(DioException e, String purpose, {required String duvod}) {
  try {
    final data = e.response?.data;
    final detail = data is Map ? data['detail'] : null;
    final kod = detail is Map ? detail['code'] : null;
    final popis = <String>[
      'duvod=$duvod',
      'ucel=$purpose',
      'stav=${e.response?.statusCode}',
      'typ=${e.type.name}',
      'data=${data.runtimeType}',
      'detail=${detail.runtimeType}',
      // ⭐ Hodnota jen tehdy, když je to řetězec — jinak jen typ.
      'code=${kod is String ? kod : kod.runtimeType}',
    ].join(' ');
    debugPrint('[odvolani] ⛔ dialog neproběhl: $popis');
    unawaited(ErrorTelemetry.instance.recordHttpError(
      errorKind: 'ConsentRevoke.dialogNeprobehl',
      method: e.requestOptions.method,
      endpoint: e.requestOptions.path,
      statusCode: e.response?.statusCode,
      message: popis,
      responseBody: null,
      stack: StackTrace.current.toString(),
    ),);
  } catch (_) {
    // ⛔ Ticho. Diagnostika nesmí nic shodit.
  }
}
