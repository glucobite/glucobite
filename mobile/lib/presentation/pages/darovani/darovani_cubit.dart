import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/presentation/pages/darovani/darovani_state.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

/// Sdílení souboru přes systémový dialog (v testech podvrh).
typedef SdileniSouboru = Future<void> Function(String cesta);

Future<void> _sdilejSystemove(String cesta) async {
  await Share.shareXFiles(
    [XFile(cesta, mimeType: 'application/octet-stream')],
  );
}

/// F9 — logika stránky „Darování dat".
///
/// ⛔ Žádná vazba na alarmy, notifikace ani výpočet dávky: jen volá
/// `/api/v1/donation/*` a sdílí soubor, který si člověk sám vybral.
class DarovaniCubit extends Cubit<DarovaniState> {
  DarovaniCubit({
    required DonationApiClient api,
    OdvolaciKodUloziste? uloziste,
    Future<Directory> Function()? adresar,
    SdileniSouboru? sdilej,
  })  : _api = api,
        _uloziste = uloziste ?? OdvolaciKodUloziste(),
        _adresar = adresar ?? AccountSwitchCleanup.adresarExportu,
        _sdilej = sdilej ?? _sdilejSystemove,
        super(const DarovaniState());

  final DonationApiClient _api;
  final OdvolaciKodUloziste _uloziste;
  final Future<Directory> Function() _adresar;
  final SdileniSouboru _sdilej;

  /// Klient pro podstránky (dokumenty) — stejný jako stránka.
  DonationApiClient get api => _api;

  /// `emit` jen dokud stránka žije (odpověď serveru může dorazit po zavření).
  void _e(DarovaniState s) {
    if (!isClosed) emit(s);
  }

  /// Načte stav a seznam balíčků.
  Future<void> nacti() async {
    _e(state.copyWith(faze: DarovaniFaze.nacitani, smazatChybu: true));
    final DonationStatus status;
    try {
      status = await _api.getStatus();
    } catch (e) {
      _e(state.copyWith(
        faze: DarovaniFaze.chyba,
        kodChyby: DonationApiChyba.z(e).kodDuvodu(proStav: true),
      ),);
      return;
    }
    // Seznam balíčků je doplněk — jeho chyba ⛔ neshodí stav.
    var balicky = const <DonationPackage>[];
    try {
      balicky = await _api.listPackages();
    } catch (e) {
      debugPrint('[Darovani] seznam balicku nejde nacist: ${e.runtimeType}');
    }
    final vTelefonu = await _uloziste.jeUlozen();
    _e(state.copyWith(
      faze: DarovaniFaze.nacteno,
      status: status,
      balicky: balicky,
      kodVTelefonu: vTelefonu,
    ),);
  }

  Future<DarovaniVysledek<T>> _akce<T>(
    Future<T> Function() f, {
    bool noveRozhrani = false,
  }) async {
    // Tlačítka jsou během akce zašedlá; tohle je jen pojistka proti dvojkliku.
    if (state.pracuje) return DarovaniVysledek<T>.chyba('nevime');
    _e(state.copyWith(pracuje: true));
    try {
      return DarovaniVysledek.ok(await f());
    } catch (e) {
      return DarovaniVysledek.chyba(
        DonationApiChyba.z(e).kodDuvodu(noveRozhrani: noveRozhrani),
      );
    } finally {
      _e(state.copyWith(pracuje: false));
    }
  }

  /// Pauza (jen `enabled=false`; souhlas i balíčky zůstávají).
  Future<DarovaniVysledek<DonationStatus>> pozastavit() async {
    final v = await _akce(_api.disable);
    if (v.jeOk) await nacti();
    return v;
  }

  /// Odvolací kód z zabezpečeného úložiště telefonu (jen k zobrazení).
  Future<String?> kodZTelefonu() => _uloziste.nacti();

  Future<DarovaniVysledek<DonationPackage>> vytvoritTed() async {
    final v = await _akce(_api.buildPackage);
    if (v.jeOk) await nacti();
    return v;
  }

  Future<DarovaniVysledek<bool>> smazatBalicek(DonationPackage p) async {
    final id = p.id;
    if (id == null) return const DarovaniVysledek.chyba('nevime');
    final v = await _akce(() async {
      await _api.deletePackage(id);
      return true;
    });
    if (v.jeOk) await nacti();
    return v;
  }

  Future<DarovaniVysledek<String>> nahledBalicku(DonationPackage p) async {
    final id = p.id;
    if (id == null) return const DarovaniVysledek.chyba('nevime');
    return _akce(() => _api.packagePreview(id));
  }

  /// Stáhne balíček do mezipaměti exportů (`<temp>/exports/`, uklízí ji
  /// přepnutí účtu i průběžný úklid) a otevře systémové sdílení.
  Future<DarovaniVysledek<bool>> stahnoutASdilet(DonationPackage p) async {
    if (p.id == null) return const DarovaniVysledek.chyba('nevime');
    final v = await _akce(() async {
      await AccountSwitchCleanup.smazExporty(
        starsiNez: AccountSwitchCleanup.exportyLhuta,
      );
      final soubor = await _api.downloadPackage(p);
      final dir = await _adresar();
      await dir.create(recursive: true);
      final cesta = '${dir.path}${Platform.pathSeparator}${soubor.fileName}';
      await File(cesta).writeAsBytes(soubor.bytes, flush: true);
      await _sdilej(cesta);
      return true;
    });
    if (v.jeOk) await nacti();
    return v;
  }

  /// F9-S: „Odeslat teď" — odešle JEDEN balíček do přijímací schránky hned
  /// (vedlejší cesta; hlavní je automatické denní odeslání serverem).
  /// ⭐ Jen po klepnutí a potvrzení dialogu (appka ⛔ nic na pozadí).
  Future<DarovaniVysledek<DonationSendResult>> odeslatBalicek(
    DonationPackage p,
  ) async {
    final id = p.id;
    if (id == null) return const DarovaniVysledek.chyba('nevime');
    final v = await _akce(() => _api.sendPackage(id), noveRozhrani: true);
    await nacti();
    return v;
  }

  /// F9-S: odešle odvolací zprávu do schránky (i při vypnutém darování).
  Future<DarovaniVysledek<DonationRevocationSendResult>>
      odeslatOdvolani() async {
    final v = await _akce(_api.sendRevocation, noveRozhrani: true);
    await nacti();
    return v;
  }

  Future<DarovaniVysledek<DonationSettings>> ulozitNastaveni({
    required Map<String, bool> kategorie,
    required int interval,
    bool? kontakt,
    String? email,
    bool? domacnost,
  }) async {
    final v = await _akce(
      () => _api.putSettings(
        categories: kategorie,
        intervalDays: interval,
        contactOptIn: kontakt,
        contactEmail: email,
        shareHousehold: domacnost,
      ),
    );
    if (v.jeOk) await nacti();
    return v;
  }

  /// Odvolání darování. ⭐ Funguje i když je darování na serveru vypnuté.
  Future<DarovaniVysledek<DonationRevokeResult>> odvolat() async {
    final v = await _akce(_api.revoke);
    if (v.jeOk) {
      // Identita je odvolaná ⇒ kód v telefonu už k ničemu (server ho
      // v odpovědi vrátil pro ruční odeslání).
      await _uloziste.smaz();
      await nacti();
    }
    return v;
  }
}
