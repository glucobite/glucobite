import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// ⭐ U2-2 (7. 10. 2026): podrobnosti panelu „Vyžaduje pozornost".
///
/// Dřív panel hlásil jen počty („Historie záznamů: 1 — server záznam
/// nepřijal") — majitel nevěděl, KTERÝ záznam, PROČ ani CO udělat; záměr
/// přiřazení dávky k jídlu, který čekal na jídlo odmítnuté serverem, se
/// neukázal vůbec. Teď ke každé položce: typ + čas + důvod lidsky + co
/// udělat (DK11 — nic nezmizí potichu, chybějící ≠ 0).

/// Typ položky fronty, jak ho vidí uživatel.
enum TypPolozkyPozornosti { jidlo, vazbaDavky, jine }

/// Jedna položka fronty v panelu (bez zdravotních hodnot — jen čas, název
/// jídla a důvod).
class PolozkaPozornosti {
  const PolozkaPozornosti({
    required this.typ,
    required this.duvod,
    this.cas,
    this.casJidla,
    this.nazev,
  });

  final TypPolozkyPozornosti typ;

  /// `sync_queue.last_error` (kód důvodu / text chyby serveru).
  final String? duvod;

  /// Čas záznamu (jídlo = čas jídla, vazba = čas dávky, jinak zařazení).
  final DateTime? cas;

  /// Vazba: čas jídla, ke kterému se má dávka přiřadit.
  final DateTime? casJidla;

  /// Jídlo: název (snapshot) — ať je jasné, o které jde.
  final String? nazev;
}

/// Kolik položek panel vypíše jednotlivě (zbytek „… a další: N").
const int kPolozkyPozornostiMax = 5;

/// Načte podrobnosti položek [radky] (z `watchVyzadujePozornost`). Rozdíly
/// a úpravy katalogu vynechá (mají vlastní odkaz do katalogu). ⛔ Nehází —
/// chybějící záznam ⇒ položka bez času (pořád se ukáže, DK11).
Future<List<PolozkaPozornosti>> nacistPolozkyPozornosti(
  AppDatabase db,
  Iterable<SyncQueueRow> radky,
) async {
  final vysledek = <PolozkaPozornosti>[];
  for (final r in radky) {
    if (r.entityType == SyncService.frontaJidloKatalogu ||
        r.entityType == SyncService.frontaRozdilKatalogu) {
      continue;
    }
    try {
      if (r.entityType == 'meal_event') {
        final e = await db.mealEventDao.getByLocalUuid(r.entityLocalUuid);
        vysledek.add(
          PolozkaPozornosti(
            typ: TypPolozkyPozornosti.jidlo,
            duvod: r.lastError,
            cas: e?.eventTime ?? r.createdAt,
            nazev: e?.mealNameSnapshot,
          ),
        );
      } else if (r.entityType == SyncQueueDao.typVazbyDavky) {
        final d = await db.insulinDoseDao.findByLocalUuid(r.entityLocalUuid);
        final jidloUuid = InsulinDoseDao.jidloZeZameru(r.operation);
        final jidlo = jidloUuid == null
            ? null
            : await db.mealEventDao.getByLocalUuid(jidloUuid);
        vysledek.add(
          PolozkaPozornosti(
            typ: TypPolozkyPozornosti.vazbaDavky,
            duvod: r.lastError,
            cas: d?.timestamp ?? r.createdAt,
            casJidla: jidlo?.eventTime,
          ),
        );
      } else {
        vysledek.add(
          PolozkaPozornosti(
            typ: TypPolozkyPozornosti.jine,
            duvod: r.lastError,
            cas: r.createdAt,
          ),
        );
      }
    } catch (_) {
      vysledek.add(
        PolozkaPozornosti(
          typ: TypPolozkyPozornosti.jine,
          duvod: r.lastError,
          cas: r.createdAt,
        ),
      );
    }
  }
  return vysledek;
}

/// Čas pro hlášku: „4. 10. 12:42" (cs / sk), „10/4 12:42" (en).
/// ⛔ Bez `intl` (v testech nejsou načtená data lokalit).
String casPozornosti(DateTime cas, String localeName) {
  final l = cas.toLocal();
  final hm = '${l.hour.toString().padLeft(2, '0')}:'
      '${l.minute.toString().padLeft(2, '0')}';
  if (localeName.startsWith('en')) return '${l.month}/${l.day} $hm';
  return '${l.day}. ${l.month}. $hm';
}

final RegExp _httpTrvale = RegExp(r'HTTP (\d{3}) \(permanent\)');
final RegExp _httpKod = RegExp(r'status code of (\d{3})');

/// Důvod z `last_error` lidsky. Neznámý / chybějící důvod ⇒ výslovně
/// „nevíme proč" (⛔ ne prázdno — DK11).
String lidskyDuvodFronty(String? lastError, AppLocalizations l10n) {
  final e = lastError?.trim() ?? '';
  if (e.isEmpty) return l10n.syncDuvodNeznamy;
  switch (e) {
    case SyncService.duvodCekaJidloOdmitnuto:
      return l10n.syncDuvodJidloOdmitnuto;
    case SyncService.duvodCekaJidloNeodeslano:
      return l10n.syncDuvodJidloNeodeslano;
    case SyncService.duvodCekaDavkaNeodeslana:
      return l10n.syncDuvodDavkaNeodeslana;
    case SyncService.duvodCekaDavkaOdmitnuta:
      return l10n.syncDuvodDavkaOdmitnuta;
    case SyncService.duvodCekaDavkaBezId:
      return l10n.syncDuvodDavkaBezId;
    case SyncService.duvodCekaDavkaNaServeruNeni:
      return l10n.syncDuvodDavkaNaServeruNeni;
    case SyncService.duvodJidloSmazano:
      return l10n.syncDuvodJidloSmazano;
  }
  final trvale = _httpTrvale.firstMatch(e);
  if (trvale != null) return l10n.syncDuvodServerOdmitl(trvale.group(1)!);
  if (e.startsWith('DioExceptionType.')) {
    final kod = int.tryParse(_httpKod.firstMatch(e)?.group(1) ?? '');
    if (kod == null || kod >= 500 || kod == 401 || kod == 408 || kod == 429) {
      return l10n.syncDuvodVypadek;
    }
    return l10n.syncDuvodServerOdmitl('$kod');
  }
  final http = RegExp(r'^HTTP (\d{3})').firstMatch(e);
  if (http != null) {
    final kod = int.parse(http.group(1)!);
    if (kod >= 500) return l10n.syncDuvodVypadek;
    return l10n.syncDuvodServerOdmitl('$kod');
  }
  return l10n.syncDuvodNeznamy;
}

/// „Co udělat" k položce podle typu a důvodu.
String coUdelatPozornost(PolozkaPozornosti p, AppLocalizations l10n) {
  final loc = l10n.localeName;
  final e = p.duvod?.trim() ?? '';
  final cas = p.cas == null ? '' : casPozornosti(p.cas!, loc);
  switch (p.typ) {
    case TypPolozkyPozornosti.jidlo:
      if (_jePrechodny(e)) return l10n.syncCoUdelatPockat;
      return l10n.syncCoUdelatJidlo(cas);
    case TypPolozkyPozornosti.vazbaDavky:
      switch (e) {
        case SyncService.duvodCekaJidloOdmitnuto:
          final casJidla =
              p.casJidla == null ? cas : casPozornosti(p.casJidla!, loc);
          return l10n.syncCoUdelatJidlo(casJidla);
        case SyncService.duvodCekaJidloNeodeslano:
        case SyncService.duvodCekaDavkaNeodeslana:
        case SyncService.duvodCekaDavkaBezId:
          return l10n.syncCoUdelatPockat;
        case SyncService.duvodCekaDavkaOdmitnuta:
          return l10n.syncCoUdelatDavka(cas);
        case SyncService.duvodCekaDavkaNaServeruNeni:
          return l10n.syncCoUdelatNahlasit;
        case SyncService.duvodJidloSmazano:
          return l10n.syncCoUdelatPriradit(cas);
      }
      if (_jePrechodny(e)) return l10n.syncCoUdelatPockat;
      return l10n.syncCoUdelatZnovu;
    case TypPolozkyPozornosti.jine:
      if (_jePrechodny(e)) return l10n.syncCoUdelatPockat;
      return l10n.syncCoUdelatZnovu;
  }
}

bool _jePrechodny(String e) {
  if (!e.startsWith('DioExceptionType.')) {
    final http = RegExp(r'^HTTP (\d{3})').firstMatch(e);
    return http != null &&
        _httpTrvale.firstMatch(e) == null &&
        int.parse(http.group(1)!) >= 500;
  }
  final kod = int.tryParse(_httpKod.firstMatch(e)?.group(1) ?? '');
  return kod == null || kod >= 500 || kod == 401 || kod == 408 || kod == 429;
}

/// Celý řádek položky: „Typ (čas): důvod. Co udělat: …".
String textPolozkyPozornosti(PolozkaPozornosti p, AppLocalizations l10n) {
  final cas = p.cas == null ? '?' : casPozornosti(p.cas!, l10n.localeName);
  final duvod = lidskyDuvodFronty(p.duvod, l10n);
  final co = coUdelatPozornost(p, l10n);
  final String hlavni;
  switch (p.typ) {
    case TypPolozkyPozornosti.jidlo:
      final nazev = p.nazev?.trim() ?? '';
      hlavni = nazev.isEmpty
          ? l10n.syncPolozkaJidloBezNazvu(cas, duvod)
          : l10n.syncPolozkaJidlo(nazev, cas, duvod);
    case TypPolozkyPozornosti.vazbaDavky:
      hlavni = l10n.syncPolozkaVazba(cas, duvod);
    case TypPolozkyPozornosti.jine:
      hlavni = l10n.syncPolozkaJine(cas, duvod);
  }
  return '$hlavni $co';
}

/// Hláška po „Zkusit odeslat znovu" (⛔ nikdy nic — DK11).
String textVysledkuOdeslaniZnovu(
  VysledekOdeslaniZnovu v,
  AppLocalizations l10n,
) {
  switch (v.stav) {
    case StavOdeslaniZnovu.bezi:
      return l10n.syncZnovuBezi;
    case StavOdeslaniZnovu.offline:
      return l10n.syncZnovuOffline(v.vraceno);
    case StavOdeslaniZnovu.chyba:
      return l10n.syncZnovuChyba;
    case StavOdeslaniZnovu.hotovo:
      final casti = <String>[l10n.syncZnovuOdeslano(v.odeslano)];
      if (v.blokovano > 0) {
        casti.add(
          l10n.syncZnovuBlokovano(
            v.blokovano,
            lidskyDuvodFronty(v.duvodBlokace, l10n),
          ),
        );
      }
      if (v.ceka > 0) {
        casti.add(
          l10n.syncZnovuCeka(v.ceka, lidskyDuvodFronty(v.duvodCekani, l10n)),
        );
      }
      if (v.blokovano == 0 && v.ceka == 0) casti.add(l10n.syncZnovuNicNevisi);
      return casti.join(' ');
  }
}
