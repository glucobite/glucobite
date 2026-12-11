// 🔌 SYAI (vlna Syai, S1, 27. 10. 2026): detail / připojení Syai — podstránka
// Senzor hubu (trasa `/sensor-syai`, registruje koordinátor v app_router.dart).
//
// Syai nemá přihlášení: hodnoty posílá oficiální aplikace Syai v témže
// telefonu (Android Intent broadcast) a GlucoBite je převezme. Stránka ukáže
// kartu zapnutí / stavu ([SyaiZapnutiKarta] — táž jako v průvodci), poslední
// hodnotu z lokální DB (`source = syai_app`) a otisk podpisu aplikace Syai.
//
// ⛔ Nesahá na alarmy, IOB ani výpočet dávky.
//
// 🔌 ZK-3 (Zkušebna Z, 27. 10. 2026): stránka ukazovala zároveň „Syai
// připojeno ✅" (karta — z času poslední hodnoty v prefs) a „Ze Syai zatím
// v telefonu není žádná hodnota" (z lokální DB, kam se hodnota z fronty
// přenáší až při otevření Přehledu). Teď se obojí řídí TÝMŽ stavem
// (`vyhodnotStavSyai`): hodnota přišla, ale v DB ještě není ⇒ řekne to
// (⛔ „žádná hodnota"); otisk podpisu neznámý PO hodnotě ⇒ proč (⛔ „uloží se
// s první hodnotou", když už hodnota přišla).
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // U15
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/syai_zapnuti_karta.dart';

/// ZK-3: co ukázat v řádku „poslední hodnota" (čistá funkce, testy).
enum SyaiDetailHodnota {
  /// Ještě se načítá.
  nacitam,

  /// Hodnota z lokální DB (nejnovější, kterou známe).
  zDb,

  /// Hodnota přišla (čas v prefs), do DB se ještě nepřenesla.
  jenVeFronte,

  /// Ze Syai zatím nepřišlo nic.
  zadna,
}

/// ZK-3: řádek otisku podpisu.
enum SyaiDetailOtisk {
  /// Otisk známe ⇒ ukázat.
  znamy,

  /// Zatím nepřišla hodnota ⇒ „uloží se s první přijatou hodnotou".
  poPrvniHodnote,

  /// Hodnota přišla, otisk ale neznáme (aplikace Syai v telefonu není vidět).
  neznamyPoHodnote,
}

/// ZK-3: výběr řádku hodnoty — stejný zdroj pravdy jako stav karty
/// ([SyaiKlice.prefPosledniHodnotaTs] ⇒ `vyhodnotStavSyai`).
SyaiDetailHodnota vyberHodnotuDetailuSyai({
  required bool nacteno,
  required DateTime? casVDb,
  required int? posledniHodnotaMs,
}) {
  if (!nacteno) return SyaiDetailHodnota.nacitam;
  final veFronte = posledniHodnotaMs != null && posledniHodnotaMs > 0;
  if (casVDb != null &&
      (!veFronte || casVDb.millisecondsSinceEpoch >= posledniHodnotaMs)) {
    return SyaiDetailHodnota.zDb;
  }
  if (veFronte) return SyaiDetailHodnota.jenVeFronte;
  return SyaiDetailHodnota.zadna;
}

/// ZK-3: výběr řádku otisku.
SyaiDetailOtisk vyberOtiskDetailuSyai({
  required String? otisk,
  required bool hodnotaPrisla,
}) {
  if (otisk != null && otisk.isNotEmpty) return SyaiDetailOtisk.znamy;
  return hodnotaPrisla
      ? SyaiDetailOtisk.neznamyPoHodnote
      : SyaiDetailOtisk.poPrvniHodnote;
}

/// ⭐ DK11 (KONTROLA vlny Syai V-1 b, V-3, B-2, 27. 10. 2026): řádky
/// diagnostiky na stránce Syai — nic nesmí zmizet / stát potichu.
enum SyaiDiagnostikaRadek {
  /// Starých dílů fronty víc než [SyaiKlice.maxDiluFronty] (⛔ maže se).
  frontaNadLimit,

  /// Stav fronty nejde zjistit.
  frontaNevime,

  /// Odložená fronta `zachrana_*` z dřívějšího účtu.
  zachrana,

  /// Server Syai nepodporuje ⇒ push stojí.
  pushServerBezSyai,

  /// Server Syai odmítl (`unknown_source`) ⇒ push stojí.
  pushServerOdmitl,

  /// Podporu serveru nejde ověřit ⇒ push stojí.
  pushNevime,

  /// ⭐ V-4 (29. 10. 2026): zápis hodnot Syai do lokální DB selhává.
  dbZapisSelhava,
}

/// Výběr řádků diagnostiky (čistá funkce, testy).
List<SyaiDiagnostikaRadek> vyberDiagnostikuSyai({
  required SyaiDiagnostikaFronty? fronta,
  required String? stavPushe,
  int? dbZapisChybaOdMs,
}) {
  final out = <SyaiDiagnostikaRadek>[];
  if (dbZapisChybaOdMs != null) out.add(SyaiDiagnostikaRadek.dbZapisSelhava);
  if (fronta != null) {
    if (fronta.starychDilu < 0) {
      out.add(SyaiDiagnostikaRadek.frontaNevime);
    } else if (fronta.nadLimit) {
      out.add(SyaiDiagnostikaRadek.frontaNadLimit);
    }
    if (fronta.zachranaSouboru > 0) out.add(SyaiDiagnostikaRadek.zachrana);
  }
  switch (stavPushe) {
    case SyaiKlice.stavPusheServerBezSyai:
      out.add(SyaiDiagnostikaRadek.pushServerBezSyai);
    case SyaiKlice.stavPusheServerOdmitl:
      out.add(SyaiDiagnostikaRadek.pushServerOdmitl);
    case SyaiKlice.stavPusheNevime:
      out.add(SyaiDiagnostikaRadek.pushNevime);
  }
  return out;
}

/// Detail Syai: stav + zapnutí + poslední hodnota + otisk podpisu.
class SensorSyaiPage extends StatefulWidget {
  const SensorSyaiPage({super.key});

  @override
  State<SensorSyaiPage> createState() => _SensorSyaiPageState();
}

class _SensorSyaiPageState extends State<SensorSyaiPage>
    with WidgetsBindingObserver {
  double? _posledniHodnota;
  DateTime? _posledniCas;
  String? _otisk;
  int? _posledniHodnotaMs;
  bool _nacteno = false;
  SyaiDiagnostikaFronty? _diagnostika;
  String? _stavPushe;
  int? _dbZapisChybaOd; // V-4
  int? _dbZapisChybaPocet; // V-4
  Timer? _obnova; // Z7-5

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _nacti();
    // Z7-5: stejný rytmus jako karta zapnutí (`SyaiZapnutiKarta`, 20 s) —
    // karta a řádek „poslední hodnota" si pak neprotiřečí.
    _obnova = Timer.periodic(const Duration(seconds: 20), (_) {
      if (mounted) _nacti();
    });
  }

  @override
  void dispose() {
    _obnova?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  /// ⭐ Z7-5 (17. 11. 2026): po návratu z pozadí stránku načíst znovu —
  /// jinak mohla zároveň ukázat „Syai připojeno ✅" (karta) a „zatím žádná
  /// hodnota" (stav z doby otevření), i když hodnota už v prefs / DB byla.
  /// ⛔ Jen zobrazení — příjem hodnot ani alarmy se nemění.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && mounted) _nacti();
  }

  Future<void> _nacti() async {
    double? hodnota;
    DateTime? cas;
    String? otisk;
    int? posledniMs;
    SyaiDiagnostikaFronty? diagnostika;
    String? stavPushe;
    int? dbChybaOd;
    int? dbChybaPocet;
    try {
      if (getIt.isRegistered<GlucoseReadingDao>()) {
        final posledni = await getIt<GlucoseReadingDao>()
            .getRecentBySource(SyaiKlice.zdrojGlykemie, limit: 1);
        if (posledni.isNotEmpty) {
          hodnota = posledni.first.value;
          cas = posledni.first.timestamp;
        }
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      otisk = prefs.getString(SyaiKlice.prefOtiskPodpisu);
      // ZK-3: stejný údaj, ze kterého karta počítá „připojeno".
      posledniMs = SyaiNastaveni.jeZapnuto(prefs)
          ? prefs.getInt(SyaiKlice.prefPosledniHodnotaTs)
          : null;
      stavPushe = SyaiNastaveni.jeZapnuto(prefs)
          ? prefs.getString(SyaiKlice.prefStavPushe)
          : null;
      // ⭐ V-4: zápis do DB selhává (i při vypnutém Syai — fronta zůstává).
      dbChybaOd = prefs.getInt(SyaiKlice.prefDbZapisChybaOd);
      dbChybaPocet = prefs.getInt(SyaiKlice.prefDbZapisChybaPocet);
      // DK11: počty dílů a odložené fronty (⛔ hodnoty) — i při vypnutém
      // Syai (fronta při vypnutí zůstává).
      diagnostika = await SyaiFronta.diagnostika(await SyaiNastaveni.slozka());
    } catch (e) {
      debugPrint('[Syai] detail nejde načíst: $e');
    }
    if (!mounted) return;
    setState(() {
      _posledniHodnota = hodnota;
      _posledniCas = cas;
      _otisk = otisk;
      _posledniHodnotaMs = posledniMs;
      _diagnostika = diagnostika;
      _stavPushe = stavPushe;
      _dbZapisChybaOd = dbChybaOd;
      _dbZapisChybaPocet = dbChybaPocet;
      _nacteno = true;
    });
  }

  String _cas(DateTime t) {
    final h = t.hour.toString().padLeft(2, '0');
    final m = t.minute.toString().padLeft(2, '0');
    return '${t.day}. ${t.month}. $h:$m';
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).padding.bottom;
    final hodnota = _posledniHodnota;
    final cas = _posledniCas;
    final otisk = _otisk;
    final posledniMs = _posledniHodnotaMs;
    final radek = vyberHodnotuDetailuSyai(
      nacteno: _nacteno,
      casVDb: hodnota != null ? cas : null,
      posledniHodnotaMs: posledniMs,
    );
    final diagnostika = vyberDiagnostikuSyai(
      fronta: _diagnostika,
      stavPushe: _stavPushe,
      dbZapisChybaOdMs: _dbZapisChybaOd,
    );
    final radekOtisku = vyberOtiskDetailuSyai(
      otisk: otisk,
      hodnotaPrisla: radek == SyaiDetailHodnota.zDb ||
          radek == SyaiDetailHodnota.jenVeFronte,
    );

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.sensorSyaiTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: ListView(
        padding: EdgeInsets.fromLTRB(18, 4, 18, 24 + bottomInset),
        children: [
          SyaiZapnutiKarta(onZmena: _nacti),
          const SizedBox(height: DT.s3),
          // NEW05 (K2-1, K3-1, DK1): GlucoBite je doplněk — hlavní alarmy
          // musí zajistit aplikace senzoru (tady aplikace Syai).
          AppCard(
            child: Text(
              l10n.cgmSupplementNote,
              style: DT.body(color: context.gb.text2),
            ),
          ),
          const SizedBox(height: DT.s3),
          AppCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                switch (radek) {
                  SyaiDetailHodnota.nacitam => const LinearProgressIndicator(),
                  SyaiDetailHodnota.zDb => Text(
                      l10n.sensorSyaiPosledniHodnota(
                        // U15 (29. 10. 2026): jen zobrazení čárky.
                        '${mmolUi(context, hodnota!)} mmol/L',
                        _cas(cas!),
                      ),
                      key: const ValueKey('syai-detail-hodnota'),
                      style: DT.body(color: context.gb.text),
                    ),
                  SyaiDetailHodnota.jenVeFronte => Text(
                      l10n.vzkSyaiHodnotaJenVeFronte(
                        _cas(DateTime.fromMillisecondsSinceEpoch(posledniMs!)),
                      ),
                      key: const ValueKey('syai-detail-ve-fronte'),
                      style: DT.body(color: context.gb.text),
                    ),
                  SyaiDetailHodnota.zadna => Text(
                      l10n.sensorSyaiZadnaHodnota,
                      key: const ValueKey('syai-detail-zadna'),
                      style: DT.body(color: context.gb.text2),
                    ),
                },
                const SizedBox(height: DT.s2),
                Text(
                  switch (radekOtisku) {
                    SyaiDetailOtisk.znamy => l10n.sensorSyaiOtisk(otisk!),
                    SyaiDetailOtisk.poPrvniHodnote =>
                      l10n.sensorSyaiOtiskNeznamy,
                    SyaiDetailOtisk.neznamyPoHodnote =>
                      l10n.vzkSyaiOtiskNeznamyPoHodnote,
                  },
                  key: const ValueKey('syai-detail-otisk'),
                  style: DT.label(
                    color: radekOtisku == SyaiDetailOtisk.neznamyPoHodnote
                        ? context.gb.warn
                        : context.gb.text3,
                  ),
                ),
              ],
            ),
          ),
          if (diagnostika.isNotEmpty) ...[
            const SizedBox(height: DT.s3),
            AppCard(
              key: const ValueKey('syai-detail-diagnostika'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final r in diagnostika)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 2),
                      child: Text(
                        switch (r) {
                          SyaiDiagnostikaRadek.frontaNadLimit =>
                            l10n.vzkSyaiFrontaNadLimit(
                              _diagnostika?.starychDilu ?? 0,
                            ),
                          SyaiDiagnostikaRadek.frontaNevime =>
                            l10n.vzkSyaiFrontaNevime,
                          SyaiDiagnostikaRadek.zachrana =>
                            l10n.vzkSyaiZachrana(
                              _diagnostika?.zachranaMereni ?? 0,
                            ),
                          SyaiDiagnostikaRadek.pushServerBezSyai =>
                            l10n.vzkSyaiPushServerBezSyai,
                          SyaiDiagnostikaRadek.pushServerOdmitl =>
                            l10n.vzkSyaiPushServerOdmitl,
                          SyaiDiagnostikaRadek.pushNevime =>
                            l10n.vzkSyaiPushNevime,
                          SyaiDiagnostikaRadek.dbZapisSelhava =>
                            l10n.vzkSyaiDbZapisSelhava(
                              _cas(
                                DateTime.fromMillisecondsSinceEpoch(
                                  _dbZapisChybaOd!,
                                ),
                              ),
                              _dbZapisChybaPocet ?? 0,
                            ),
                        },
                        style: DT.label(color: context.gb.warn),
                      ),
                    ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
