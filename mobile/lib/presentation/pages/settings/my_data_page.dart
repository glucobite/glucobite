// D-04 (2026-08-31): MOJE DATA A ÚČET — export dat, deaktivace, smazání účtu.
//
// PROČ TAHLE OBRAZOVKA VZNIKLA
// ----------------------------
// Server tyhle tři operace uměl (`backend/routers/data_subject.py`) a text
// zásad ochrany dat je uživateli v aplikaci SLIBOVAL — jenže v mobilu na ně
// nevedlo vůbec nic („napište nám e-mail"). Před prvním cizím testerem je to
// mezera, kterou nelze nechat otevřenou.
//
// ZÁSADY, PODLE KTERÝCH JE OBRAZOVKA POSTAVENÁ
//   • EXPORT = bezpečná operace → žádné tření, jedno klepnutí, jasný průběh.
//     Server ho staví SYNCHRONNĚ (celý ZIP na disk, pak teprve odpověď), takže
//     u dlouhé historie to trvá desítky sekund → nesmí to vypadat jako zamrznutí.
//   • DEAKTIVACE = vratná, nabízí se jako mírnější varianta PŘED smazáním.
//   • SMAZÁNÍ = NEVRATNÉ a u diabetika to není „účet", ale ztráta alarmů,
//     historie glykémií, dávek i podkladů pro lékaře. Proto je za třemi
//     vědomými kroky: přečíst, co se ztratí → opsat slovo SMAZAT → zadat heslo
//     (step-up, který vyžaduje i server). Jedno „OK" nestačí a omylem to
//     spustit nejde.
//
// 23. 9. 2026 — L10N: všechny texty obrazovky jsou v `app_{cs,en,sk}.arb`
// pod prefixem `myData…`. ⛔ Jediná výjimka je [kDeleteConfirmWord] (viz tam).
import 'dart:async';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/syai/syai_nastaveni.dart'; // V-3
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/karantena_db.dart';
import 'package:mobile/data/remote/data_subject_api_client.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/odvolani_pred_vymazem.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Slovo, které musí uživatel OPSAT, aby šlo smazání odeslat.
/// Opisování je jediná lidsky spolehlivá pojistka proti „proklikl jsem to".
///
/// ⛔ ZÁMĚRNĚ **NENÍ** v `l10n` (23. 9. 2026, při převodu obrazovky na
/// `AppLocalizations`): je to KONTROLNÍ ŘETĚZEC, ne text. Porovnává se s ním
/// vstup uživatele (`_canSubmit`) a testy ho používají jako konstantu.
/// Přeložit ho by znamenalo, že se pojistka chová jinak podle jazyka
/// telefonu — ⛔ u nevratné operace nepřijatelné. Do textů se dosazuje jako
/// placeholder, takže je pořád vidět, co se má opsat.
const kDeleteConfirmWord = 'SMAZAT';

/// ⭐ R2-13 (29. 10. 2026): hláška po systémovém sdílení exportu podle
/// výsledku `Share.shareXFiles` (share_plus ^10 vrací [ShareResult]):
///  * `success` ⇒ „Export hotový",
///  * `dismissed` ⇒ „Export neuložen" (chyba — ⛔ nesmí vypadat jako hotový),
///  * `unavailable` ⇒ „nevíme, zda se uložil" (DK11, systém to neřekl).
@visibleForTesting
({String text, bool chyba}) hlaskaPoSdileniExportu(
  AppLocalizations l10n,
  ShareResultStatus status,
  String velikost,
) =>
    switch (status) {
      ShareResultStatus.success => (
          text: l10n.myDataExportDone(velikost),
          chyba: false,
        ),
      ShareResultStatus.dismissed => (
          text: l10n.myDataExportNotSaved,
          chyba: true,
        ),
      ShareResultStatus.unavailable => (
          text: l10n.myDataExportUnknown(velikost),
          chyba: false,
        ),
    };

class MyDataPage extends StatefulWidget {
  const MyDataPage({super.key});

  @override
  State<MyDataPage> createState() => _MyDataPageState();
}

class _MyDataPageState extends State<MyDataPage> {
  bool _exporting = false;

  DataSubjectApiClient get _api => getIt<DataSubjectApiClient>();

  @override
  void initState() {
    super.initState();
    // V-3: složka Syai předem (synchronní čtení odložené fronty při smazání
    // účtu nesmí čekat na platformu). Bez platformy (testy) ⇒ nic.
    unawaited(_predpripravSlozkuSyai());
  }

  static Future<void> _predpripravSlozkuSyai() async {
    try {
      await SyaiNastaveni.slozka();
    } catch (_) {}
  }

  // ─────────────────────────────────────────────────────────── EXPORT

  Future<void> _export(String format) async {
    if (_exporting) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() => _exporting = true);
    // Průběh drží ValueNotifier, aby přebíhající bajty nepřekreslovaly celou
    // obrazovku — jen text v dialogu.
    final progress = ValueNotifier<String>(l10n.myDataExportProgressBuilding);
    unawaited(showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (_) => _ExportProgressDialog(progress: progress),
    ),);
    try {
      final file = await _api.exportAll(
        format: format,
        onProgress: (received, total) {
          // 🔢 N10 dotažení: desetinná čárka podle jazyka (jen zobrazení).
          final jazyk = l10n.localeName.split('_').first;
          final mb = mmolText(received / (1024 * 1024), jazyk);
          progress.value = total > 0
              ? l10n.myDataExportProgressDownloadingOf(
                  mb,
                  mmolText(total / (1024 * 1024), jazyk),
                )
              : l10n.myDataExportProgressDownloading(mb);
        },
      );
      // ⭐ M59 (V5-E): export VŠECH dat nepatří volně do mezipaměti — jde do
      // vlastního `<temp>/exports/`, který uklízí přepnutí účtu, smazání
      // účtu i průběžný úklid (starší než hodina). Starý export (třeba
      // z minula) se při novém exportu uklidí rovnou.
      await AccountSwitchCleanup.smazExporty(
        starsiNez: AccountSwitchCleanup.exportyLhuta,
      );
      final dir = await AccountSwitchCleanup.adresarExportu();
      await dir.create(recursive: true);
      final path = '${dir.path}/${_bezpecneJmeno(file.fileName)}';
      await File(path).writeAsBytes(file.bytes, flush: true);
      if (!mounted) return;
      Navigator.of(context, rootNavigator: true).pop(); // zavři progress
      final sdileni = await Share.shareXFiles(
        [XFile(path)],
        subject: l10n.myDataExportShareSubject,
      );
      if (!mounted) return;
      // ⭐ R2-13 (29. 10. 2026): výsledek sdílení se kontroluje — zavřené
      // sdílení ⛔ není „Export hotový" (před smazáním účtu by to vypadalo,
      // že export je uložený); neznámý výsledek ⇒ „nevíme" (DK11).
      final hlaska = hlaskaPoSdileniExportu(
        l10n,
        sdileni.status,
        desetinnaCarkaVTextuUi(context, _humanSize(file.sizeBytes)), // 🔢 N10
      );
      _snack(hlaska.text, error: hlaska.chyba);
    } catch (e) {
      if (!mounted) return;
      Navigator.of(context, rootNavigator: true).pop();
      _snack(
        l10n.myDataExportFailed(_friendlyError(l10n, e)),
        error: true,
      );
    } finally {
      // `progress` se ZÁMĚRNĚ nedisposuje: dialog, který na něj poslouchá, se
      // odstraňuje až v následujícím snímku a dispose by mu podtrhl notifier.
      if (mounted) setState(() => _exporting = false);
    }
  }

  // ─────────────────────────────────────────────── DEAKTIVACE (vratná)

  Future<void> _deactivate() async {
    final l10n = AppLocalizations.of(context)!;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.myDataDeactivateDialogTitle),
        content: Text(l10n.myDataDeactivateDialogBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            style: TextButton.styleFrom(
              foregroundColor: Theme.of(ctx).colorScheme.error,
            ),
            child: Text(l10n.myDataDeactivateDialogConfirm),
          ),
          FilledButton(
            autofocus: true,
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.cancel),
          ),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await _api.deactivateAccount();
      if (!mounted) return;
      // 1.49.1 (Zkušebna 26. 11.): deaktivace je VOLBA uživatele ⇒ běžné
      // odhlášení. `forceLogout()` (selhaná obnova přihlášení) nastavil příznak
      // a přihlašovací obrazovka pak ukazovala „Byli jste odhlášeni — Aplikace
      // ztratila přihlášení…“, což po vlastní deaktivaci nesedí. Server tokeny
      // už zrušil ⇒ odhlašovací volání selže a `logout()` uklidí jen místně.
      await getIt<AuthRepository>().logout();
      if (!mounted) return;
      context.go('/login');
    } catch (e) {
      if (!mounted) return;
      _snack(
        l10n.myDataDeactivateFailed(_friendlyError(l10n, e)),
        error: true,
      );
    }
  }

  // ───────────────────────────────────────── SMAZÁNÍ (NEVRATNÉ, 3 kroky)

  Future<void> _deleteAccount() async {
    final l10n = AppLocalizations.of(context)!;
    // KROK 0 — F9-S / K-F9-1 (25. 10. 2026): kdo daroval data pro výzkum,
    // dostane nabídku nejdřív odeslat odvolání (po výmazu by server
    // zapomněl kód). ⛔ Výmaz to nikdy nezablokuje: jakákoli chyba / starší
    // server ⇒ pokračuje se jako dřív; zpět vrací jen vědomé „Zpět".
    if (getIt.isRegistered<DonationApiClient>()) {
      bool pokracovat;
      try {
        pokracovat = await nabidnoutOdvolaniPredVymazem(
          context,
          api: getIt<DonationApiClient>(),
        );
      } catch (_) {
        pokracovat = true;
      }
      if (!pokracovat || !mounted) return;
    }
    // KROK 0b — ⭐ vlna „Tvůj server" (O-3 d, 27. 10. 2026): v karanténě
    // čekají neodeslané záznamy z jiného serveru (nejsou na žádném
    // serveru) ⇒ nabídnout jejich uložení do souboru. „Zpět" smazání
    // zastaví; chyba ⇒ pokračuje se jako dřív.
    // ⭐ V-3 (27. 10. 2026): totéž pro odloženou frontu Syai (`zachrana_*`).
    // ⭐ RUN8 B2 (majitel 5. 11. 2026 „B2 a“): fronta Syai ani karanténa se
    // po smazání účtu už ⛔ nemažou samy — rozhodne člověk v nabídce PO
    // smazání účtu (`nabidnoutUklidPoSmazaniUctu`, KROK 4).
    bool pokracovatKarantena;
    try {
      pokracovatKarantena = await nabidnoutExportKarantenyPredSmazanim(context);
    } catch (_) {
      pokracovatKarantena = true;
    }
    if (!pokracovatKarantena || !mounted) return;
    // KROK 1 — co přesně se ztratí. Bez odsouhlasení se dál nejde.
    // ⭐ Majitel 28. 10. 2026 (smazání bez exportu OK, ale s upozorněním
    // a možností exportu): dialog VŽDY vyjmenuje i to, co je jen v telefonu
    // (neodeslané, karanténa, fronta Syai — počet, nebo „nevíme") a nabídne
    // export (ZIP ze serveru + M5 neodeslaných). Po exportu se vrátí sem.
    SouhrnPredSmazanimUctu souhrn;
    try {
      souhrn = await nactiSouhrnPredSmazanimUctu();
    } catch (_) {
      souhrn = const SouhrnPredSmazanimUctu(); // vše „nevíme"
    }
    if (!mounted) return;
    while (true) {
      final volba = await showDialog<_VolbaVarovani>(
        context: context,
        builder: (_) => _DeleteWarningDialog(souhrn: souhrn),
      );
      if (!mounted) return;
      if (volba == _VolbaVarovani.exportZip) {
        await _export('zip');
        if (!mounted) return;
        continue;
      }
      if (volba == _VolbaVarovani.exportNeodeslane) {
        await ulozitNeodeslanePredSmazanimUctu(context);
        if (!mounted) return;
        continue;
      }
      if (volba != _VolbaVarovani.pokracovat) return;
      break;
    }

    // KROK 2 — opsat slovo + zadat heslo (step-up vyžaduje i server).
    final password = await showDialog<String>(
      context: context,
      barrierDismissible: false,
      builder: (_) => const _DeleteConfirmDialog(),
    );
    if (password == null || password.isEmpty || !mounted) return;

    // KROK 3 — provedení + úklid.
    unawaited(showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (_) => _ExportProgressDialog.plain(
        text: l10n.myDataDeleteProgress,
      ),
    ),);
    try {
      final result = await _api.deleteAccount(password: password);
      // Účet už na serveru NENÍ → smaž i všechny lokální stopy a odhlas se.
      //
      // Vlastní `try`: od téhle chvíle je smazání FAKT a nesmí se stát, že
      // selhání úklidu skončí hláškou „účet nebyl smazán". Úklid je uvnitř
      // best-effort, ale radši dvakrát.
      try {
        await getIt<AuthRepository>().purgeLocalAccountData();
      } catch (_) {}
      // ⭐ M59 (V5-E): „smazáno vše" platí i pro export dat, který si člověk
      // předtím stáhl — ležel by v mezipaměti appky dál. Nikdy nevyhazuje.
      // ⚠️ `unawaited`: jde o práci se soubory (vteřiny nanejvýš) a návrat
      // na přihlášení na ni nemá čekat.
      unawaited(AccountSwitchCleanup.smazExporty());
      if (!mounted) return;
      Navigator.of(context, rootNavigator: true).pop();
      // KROK 4 — ⭐ RUN8 B2 (majitel 5. 11. 2026 „B2 a“; RUN2B-1, K-RUN3-4,
      // K-RUN-3): v telefonu může zůstat karanténa (záznamy z jiného
      // serveru) a odložená fronta Syai (i nečitelná). Nabídnout „Uložit
      // kopii“, smazat JEN po potvrzení, jinak nechat. ⛔ Nikdy bez ptaní.
      // Vlastní `try`: účet je už smazaný — chyba tady ⛔ nesmí skončit
      // hláškou „účet nebyl smazán“.
      try {
        await nabidnoutUklidPoSmazaniUctu(context);
      } catch (e) {
        debugPrint('[MyData] uklid po smazani uctu: $e');
      }
      if (!mounted) return;
      final messenger = ScaffoldMessenger.of(context);
      context.go('/login');
      messenger.showSnackBar(
        SnackBar(
          content: Text(
            l10n.myDataDeleteDone(result.totalRows, result.filesDeleted),
          ),
          duration: const Duration(seconds: 8),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      Navigator.of(context, rootNavigator: true).pop();
      _snack(_deleteError(l10n, e), error: true);
    }
  }


  /// Chyby výmazu mají vlastní překlad — uživatel musí poznat „špatné heslo"
  /// od „server nedostupný", jinak neví, jestli se něco smazalo.
  static String _deleteError(AppLocalizations l10n, Object e) {
    if (e is DioException) {
      final code = e.response?.statusCode;
      if (code == 401) return l10n.myDataDeleteErrorWrongPassword;
      if (code == 429) return l10n.myDataDeleteErrorTooManyAttempts;
      if (code == 400) return l10n.myDataDeleteErrorMissingConfirmation;
    }
    return l10n.myDataDeleteErrorGeneric(_friendlyError(l10n, e));
  }

  static String _friendlyError(AppLocalizations l10n, Object e) {
    if (e is DioException) {
      final data = e.response?.data;
      if (data is Map && data['detail'] != null) return data['detail'].toString();
      return e.message ?? l10n.myDataErrorConnection;
    }
    return e.toString();
  }

  /// Jméno souboru z hlavičky serveru bez cesty (⛔ `../` ani lomítka —
  /// export se nesmí zapsat mimo `<temp>/exports/`).
  static String _bezpecneJmeno(String jmeno) {
    final posledni = jmeno.split(RegExp(r'[/\\]')).last.trim();
    if (posledni.isEmpty || posledni == '.' || posledni == '..') {
      return 'glucobite-export';
    }
    return posledni;
  }

  static String _humanSize(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(0)} kB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  }

  void _snack(String text, {bool error = false}) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(text),
        duration: Duration(seconds: error ? 6 : 5),
        backgroundColor: error ? SemanticColors.snackChybaTmava : null,
      ),
    );
  }

  // ─────────────────────────────────────────────────────────────── UI

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.myDataTitle)),
      body: ListView(
        padding: const EdgeInsets.symmetric(vertical: 8),
        children: [
          _SectionHeader(l10n.myDataSectionExport),
          ListTile(
            key: const Key('my_data_export_zip'),
            leading: const Icon(Icons.download_outlined),
            title: Text(l10n.myDataExportZipTitle),
            subtitle: Text(l10n.myDataExportZipSubtitle),
            enabled: !_exporting,
            onTap: _exporting ? null : () => _export('zip'),
          ),
          ListTile(
            key: const Key('my_data_export_json'),
            leading: const Icon(Icons.data_object),
            title: Text(l10n.myDataExportJsonTitle),
            subtitle: Text(l10n.myDataExportJsonSubtitle),
            enabled: !_exporting,
            onTap: _exporting ? null : () => _export('json'),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
            child: Text(
              l10n.myDataExportNote,
              style: theme.textTheme.bodySmall,
            ),
          ),
          const _KarantenaRadek(),

          const Divider(height: 32),
          _SectionHeader(l10n.myDataSectionAccount),
          ListTile(
            key: const Key('my_data_deactivate'),
            leading: const Icon(Icons.pause_circle_outline),
            title: Text(l10n.myDataDeactivateTileTitle),
            subtitle: Text(l10n.myDataDeactivateTileSubtitle),
            onTap: _deactivate,
          ),
          ListTile(
            key: const Key('my_data_delete_account'),
            leading: Icon(Icons.delete_forever_outlined,
                color: theme.colorScheme.error,),
            title: Text(
              l10n.myDataDeleteTileTitle,
              style: TextStyle(color: theme.colorScheme.error),
            ),
            subtitle: Text(l10n.myDataDeleteTileSubtitle),
            onTap: _deleteAccount,
          ),
          const SizedBox(height: 32),
        ],
      ),
    );
  }
}

/// 📊 Karanténa nečitelné databáze — **jen číslo**, ⛔ nic k rozhodování.
///
/// 🗣️ Rozhodnutí majitele 16. 9. 2026: *„do nastavení bych to nedával,
/// nutíme člověka rozhodnout nějaké technické věci."* ⇒ ⛔ žádná obrazovka,
/// ⛔ žádné tlačítko „smazat", ⛔ žádné klepnutí. Soubor se smaže sám po
/// 30 dnech (`KarantenaDb.uklidPoLhute`) — tohle je jen přiznání, že ty
/// megabajty v telefonu někde jsou, ⭐ aby nebyly záhadné.
///
/// ⚠️ Když karanténa není (běžný stav), ⛔ NIC se nevykreslí. Prázdná
/// položka „0 B" by z výjimky udělala trvalou součást obrazovky.
class _KarantenaRadek extends StatelessWidget {
  const _KarantenaRadek();

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<int>(
      // ⛔ Bez `initialData` by první snímek blikl prázdnem — a chyba uvnitř
      // se stejně nevyhazuje ven (služba vrací 0).
      initialData: 0,
      future: KarantenaDb.velikostBajtu(),
      builder: (context, snapshot) {
        final bajty = snapshot.data ?? 0;
        if (bajty <= 0) return const SizedBox.shrink();
        return Padding(
          key: const Key('my_data_karantena'),
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: Text(
            AppLocalizations.of(context)!
                .myDataQuarantineNote(
                  desetinnaCarkaVTextuUi(context, _MyDataPageState._humanSize(bajty)),
                ),
            style: Theme.of(context).textTheme.bodySmall,
          ),
        );
      },
    );
  }
}

/// Dialog s průběhem — buď sleduje [progress], nebo jen ukáže pevný text.
class _ExportProgressDialog extends StatelessWidget {
  const _ExportProgressDialog({required this.progress}) : text = null;
  const _ExportProgressDialog.plain({required this.text}) : progress = null;

  final ValueNotifier<String>? progress;
  final String? text;

  @override
  Widget build(BuildContext context) {
    return PopScope(
      // Během běhu se nesmí dialog zavřít Zpět — jinak by uživatel nevěděl,
      // jestli operace doběhla.
      canPop: false,
      child: AlertDialog(
        content: Row(
          children: [
            const SizedBox(
              width: 22,
              height: 22,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: progress != null
                  ? ValueListenableBuilder<String>(
                      valueListenable: progress!,
                      builder: (_, value, __) => Text(value),
                    )
                  : Text(text ?? '…'),
            ),
          ],
        ),
      ),
    );
  }
}

/// Volba ve varování (KROK 1). `null` (Zrušit / mimo dialog) = zpět.
enum _VolbaVarovani { pokracovat, exportZip, exportNeodeslane }

/// KROK 1 smazání — CO SE ZTRATÍ. Napsané konkrétně, ne „účet a data".
///
/// ⭐ 28. 10. 2026: i co je JEN v telefonu ([souhrn]; `null` = „nevíme"),
/// věta „nejde vrátit" a tlačítka exportu PŘED potvrzením.
class _DeleteWarningDialog extends StatelessWidget {
  const _DeleteWarningDialog({required this.souhrn});

  final SouhrnPredSmazanimUctu souhrn;

  List<Widget> _vTelefonu(AppLocalizations l10n, TextStyle? styl) {
    final n = souhrn.neodeslane;
    final k = souhrn.karantena;
    final z = souhrn.zachranaSyai;
    final radky = <(String, String)>[
      if (n == null)
        ('neodeslane', l10n.myDataDeleteWarningUnsentUnknown)
      else if (n.blokujici > 0)
        ('neodeslane', l10n.myDataDeleteWarningUnsent(n.popisCs()))
      else
        ('neodeslane', l10n.myDataDeleteWarningUnsentNone),
      if (k == null)
        ('karantena', l10n.myDataDeleteWarningQuarantineUnknown)
      else if (k > 0)
        ('karantena', l10n.myDataDeleteWarningQuarantine(k)),
      if (z == null)
        ('syai', l10n.myDataDeleteWarningSyaiUnknown)
      else if (z > 0)
        ('syai', l10n.myDataDeleteWarningSyai(z)),
    ];
    return [
      for (final (klic, text) in radky)
        Padding(
          padding: const EdgeInsets.only(left: 12, bottom: 4),
          child: Text(
            text,
            key: Key('delete_warning_local_$klic'),
            style: styl,
          ),
        ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      key: const Key('delete_warning_dialog'),
      title: Text(l10n.myDataDeleteWarningTitle),
      content: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              l10n.myDataDeleteWarningIntro,
              style: theme.textTheme.bodyMedium
                  ?.copyWith(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 10),
            _Bullet(
              l10n.myDataDeleteWarningAlarmsTitle,
              l10n.myDataDeleteWarningAlarmsBody,
            ),
            _Bullet(
              l10n.myDataDeleteWarningHistoryTitle,
              l10n.myDataDeleteWarningHistoryBody,
            ),
            _Bullet(
              l10n.myDataDeleteWarningDoctorTitle,
              l10n.myDataDeleteWarningDoctorBody,
            ),
            _Bullet(
              l10n.myDataDeleteWarningLearnedTitle,
              l10n.myDataDeleteWarningLearnedBody,
            ),
            _Bullet(
              l10n.myDataDeleteWarningPhoneTitle,
              l10n.myDataDeleteWarningPhoneBody,
            ),
            // ⭐ DK11: co je jen v telefonu — vždy počet, nebo „nevíme".
            Text(
              '• ${l10n.myDataDeleteWarningLocalTitle}',
              style: theme.textTheme.bodyMedium
                  ?.copyWith(fontWeight: FontWeight.w600),
            ),
            ..._vTelefonu(l10n, theme.textTheme.bodySmall),
            const SizedBox(height: 10),
            Text(
              l10n.myDataDeleteWarningIrreversible,
              key: const Key('delete_warning_irreversible'),
              style: theme.textTheme.bodyMedium?.copyWith(
                fontWeight: FontWeight.w700,
                color: theme.colorScheme.error,
              ),
            ),
            const SizedBox(height: 12),
            Text(
              l10n.myDataDeleteWarningExportHint,
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 6),
            SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                key: const Key('delete_warning_export_zip'),
                icon: const Icon(Icons.download_outlined),
                label: Text(l10n.myDataExportZipTitle),
                onPressed: () =>
                    Navigator.pop(context, _VolbaVarovani.exportZip),
              ),
            ),
            if (souhrn.maCoUlozit)
              SizedBox(
                width: double.infinity,
                child: OutlinedButton.icon(
                  key: const Key('delete_warning_export_unsent'),
                  icon: const Icon(Icons.save_alt),
                  label: Text(l10n.myDataDeleteWarningExportUnsent),
                  onPressed: () =>
                      Navigator.pop(context, _VolbaVarovani.exportNeodeslane),
                ),
              ),
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: theme.colorScheme.primary.withValues(alpha: 0.08),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                l10n.myDataDeleteWarningRecommendation,
                style: theme.textTheme.bodySmall,
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          key: const Key('delete_warning_continue'),
          onPressed: () => Navigator.pop(context, _VolbaVarovani.pokracovat),
          style: TextButton.styleFrom(foregroundColor: theme.colorScheme.error),
          child: Text(l10n.myDataDeleteWarningContinue),
        ),
        FilledButton(
          autofocus: true,
          onPressed: () => Navigator.pop(context),
          child: Text(l10n.cancel),
        ),
      ],
    );
  }
}

class _Bullet extends StatelessWidget {
  const _Bullet(this.title, this.body);
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('• $title',
              style: theme.textTheme.bodyMedium
                  ?.copyWith(fontWeight: FontWeight.w600),),
          Padding(
            padding: const EdgeInsets.only(left: 12),
            child: Text(body, style: theme.textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}

/// KROK 2 smazání — opsat slovo SMAZAT + zadat heslo (step-up).
///
/// Tlačítko je aktivní teprve, když sedí OBOJÍ. Server heslo stejně vyžaduje
/// (`AUD8-025`), takže tohle není kosmetika, ale zrcadlo serverového kontraktu.
class _DeleteConfirmDialog extends StatefulWidget {
  const _DeleteConfirmDialog();

  @override
  State<_DeleteConfirmDialog> createState() => _DeleteConfirmDialogState();
}

class _DeleteConfirmDialogState extends State<_DeleteConfirmDialog> {
  final _wordCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  bool _obscure = true;

  @override
  void initState() {
    super.initState();
    _wordCtrl.addListener(_refresh);
    _passwordCtrl.addListener(_refresh);
  }

  void _refresh() => setState(() {});

  @override
  void dispose() {
    _wordCtrl.dispose();
    _passwordCtrl.dispose();
    super.dispose();
  }

  bool get _canSubmit =>
      _wordCtrl.text.trim().toUpperCase() == kDeleteConfirmWord &&
      _passwordCtrl.text.isNotEmpty;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      key: const Key('delete_confirm_dialog'),
      title: Text(l10n.myDataDeleteConfirmTitle),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.myDataDeleteConfirmPrompt(kDeleteConfirmWord),
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 16),
            TextField(
              key: const Key('delete_confirm_word_field'),
              controller: _wordCtrl,
              autocorrect: false,
              enableSuggestions: false,
              textCapitalization: TextCapitalization.characters,
              inputFormatters: [LengthLimitingTextInputFormatter(20)],
              decoration: InputDecoration(
                labelText:
                    l10n.myDataDeleteConfirmWordLabel(kDeleteConfirmWord),
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('delete_confirm_password_field'),
              controller: _passwordCtrl,
              obscureText: _obscure,
              decoration: InputDecoration(
                labelText: l10n.myDataDeleteConfirmPasswordLabel,
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  icon: Icon(
                      _obscure ? Icons.visibility_off : Icons.visibility,),
                  onPressed: () => setState(() => _obscure = !_obscure),
                ),
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          key: const Key('delete_confirm_submit'),
          onPressed:
              _canSubmit ? () => Navigator.pop(context, _passwordCtrl.text) : null,
          style: TextButton.styleFrom(foregroundColor: theme.colorScheme.error),
          child: Text(l10n.myDataDeleteConfirmSubmit),
        ),
        FilledButton(
          autofocus: true,
          onPressed: () => Navigator.pop(context),
          child: Text(l10n.cancel),
        ),
      ],
    );
  }
}

class _SectionHeader extends StatelessWidget {
  const _SectionHeader(this.title);
  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
      child: Text(
        title.toUpperCase(),
        style: Theme.of(context).textTheme.labelMedium?.copyWith(
              fontWeight: FontWeight.w700,
              letterSpacing: 1.1,
              color: Theme.of(context).colorScheme.primary,
            ),
      ),
    );
  }
}
