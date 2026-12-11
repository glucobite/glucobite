import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/services/device_context.dart';
import 'package:mobile/core/services/user_settings_service.dart'; // U12 / B10
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/data/remote/data_sources_api_client.dart'; // U12 / B10
import 'package:shared_preferences/shared_preferences.dart'; // U12 / B10
import 'package:mobile/data/models/report_data.dart';
import 'package:dio/dio.dart' show Dio, Options;
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/repositories/vydane_odkazy_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/export/upozorneni_dosahu_reportu.dart';
import 'package:mobile/presentation/pages/export/vydane_odkazy_page.dart';
import 'package:mobile/presentation/widgets/export_unused_sources_dialog.dart';

/// B31.4 (2. 10. 2026): období reportu ze serveru (`GET /export/period`).
/// 🔴 FAIL-OPEN: ⛔ nikdy nevyhazuje — offline, starší backend (404),
/// timeout (4 s) nebo nečekaný tvar ⇒ `null` a dialog použije datum
/// z telefonu s poznámkou (viz [reportPeriodText]).
Future<Map<String, dynamic>?> fetchReportPeriodFailOpen(Dio dio,
    {required int days,}) async {
  try {
    final resp = await dio
        .get<Map<String, dynamic>>('/api/v1/export/period',
            queryParameters: {'days': days},)
        .timeout(const Duration(seconds: 4));
    return resp.data;
  } catch (_) {
    return null;
  }
}

/// B31.4 (2. 10. 2026, M-155): text „Report pokryje období" pro dialog.
///
/// [server] = odpověď `GET /export/period` (`date_from`, `date_to` jako
/// `YYYY-MM-DD` v zóně profilu — stejné okno jako report). Když chybí nebo je
/// nečitelná, spočítá se období z data telefonu ([now]) a text to ⛔ nezamlčí
/// (DK11: nic potichu).
String reportPeriodText({
  required Map<String, dynamic>? server,
  required DateTime now,
  required int days,
}) {
  String fmt(DateTime d) =>
      '${d.day.toString().padLeft(2, '0')}.${d.month.toString().padLeft(2, '0')}.${d.year}';
  final from = DateTime.tryParse(server?['date_from']?.toString() ?? '');
  final to = DateTime.tryParse(server?['date_to']?.toString() ?? '');
  if (from != null && to != null) {
    return '${fmt(from)} – ${fmt(to)}';
  }
  // Kalendářní aritmetika (ne −24 h) ⇒ správně i přes změnu času.
  final yesterday = DateTime(now.year, now.month, now.day - 1);
  final periodFrom = DateTime(now.year, now.month, now.day - days);
  return '${fmt(periodFrom)} – ${fmt(yesterday)}\n'
      '(orientačně podle data v telefonu — období ze serveru se nepodařilo načíst)';
}

/// ⭐ U12 / B10 (zkušebna U11): které rady ukázat v dialogu před reportem.
///
/// Dřív VŽDY „Naskenujte pero (NovoPen 6)" a „Synchronizujte hodinky
/// (Garmin)", i když uživatel v průvodci zvolil „ruční zadávání" a žádné
/// hodinky. ⛔ Nic se tím neblokuje — jde jen o rady v dialogu.
///   * pero: zvolený typ pera ≠ `none`, NEBO je v telefonu aspoň jedno pero;
///   * hodinky: záměr u Garminu je výslovně `use` (cache „Moje zdroje dat").
/// [penType] `null` = nečitelné ⇒ rada se ukáže (jako dřív).
({bool pero, bool garmin}) radyPredReportem({
  required String? penType,
  required int pocetPer,
  required Map<String, String> zamery,
}) =>
    (
      pero: penType == null || penType != 'none' || pocetPer > 0,
      garmin: zamery['garmin'] == 'use',
    );

/// ⭐ U12 / B7 (zkušebna U11): „N den / dny / dní" podle češtiny
/// (1 den · 2–4 dny · 0, 5+ dní). Obrazovka exportu je zatím jen česky.
String pocetDniCesky(int n) {
  final abs = n.abs();
  if (abs == 1) return '$n den';
  if (abs >= 2 && abs <= 4) return '$n dny';
  return '$n dní';
}

/// M150g: Export page — generates server-side HTML/PDF report.
class ExportPage extends StatefulWidget {
  const ExportPage({super.key});

  @override
  State<ExportPage> createState() => _ExportPageState();
}

class _ExportPageState extends State<ExportPage> {
  int _days = 14;
  bool _loading = false;
  bool _generating = false;
  // Běží přípravný dotaz na nepoužívané zdroje s daty (max 6 s). Zvlášť od
  // `_generating`, aby se během něj NEukazoval pseudoprogress reportu
  // (ten by lhal — report ještě nezačal) a jen se zablokovalo tlačítko
  // proti dvojkliku.
  bool _preparingExport = false;
  ReportData? _preview;
  String? _error;
  // M320: náhled/report se NEspouští automaticky. Uživatel nejdřív vybere
  // rozsah dní a teprve klepnutím na „Načíst náhled" se spustí _loadPreview().
  bool _previewRequested = false;
  final _progressKey = GlobalKey<_ReportProgressWidgetState>(); // M303

  @override
  void initState() {
    super.initState();
    // M320: záměrně NIC — žádný auto-run. Report je drahý (až 300 s),
    // takže se generuje jen na explicitní akci uživatele.
  }

  Future<void> _loadPreview() async {
    setState(() { _loading = true; _error = null; _previewRequested = true; });
    try {
      final resp = await GetIt.instance<ApiClient>().dio
          .get<Map<String, dynamic>>('/api/v1/export/report-data',
              queryParameters: {'days': _days},
              options: Options(receiveTimeout: const Duration(seconds: 300)),);
      if (mounted) setState(() => _preview = ReportData.fromJson(resp.data!));
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  // M215: Pre-export disclaimer dialog — always shown before generating
  Future<void> _showPreExportDialog() async {
    // ⭐ B31.4 (2. 10. 2026, M-155): období v dialogu ze SERVERU (zóna
    // profilu, stejné okno jako report). Dřív z data telefonu ⇒ v jiné zóně
    // (cesta) se data v dialogu a v reportu lišila. Fail-open: server
    // neodpoví ⇒ datum z telefonu + věta, že je orientační (⛔ ne potichu).
    setState(() => _preparingExport = true);
    Map<String, dynamic>? serverPeriod;
    try {
      serverPeriod = await fetchReportPeriodFailOpen(
          GetIt.instance<ApiClient>().dio, days: _days,);
    } finally {
      if (mounted) setState(() => _preparingExport = false);
    }
    if (!mounted) return;
    final periodText = reportPeriodText(
        server: serverPeriod, now: DateTime.now(), days: _days,);
    // ⭐ U12 / B10: rady jen k tomu, co uživatel opravdu používá.
    // Fail-open: nejde-li to zjistit, ukážou se jako dřív.
    var rady = (pero: true, garmin: true);
    try {
      final nastaveni = GetIt.instance<UserSettingsService>();
      final prefs = await SharedPreferences.getInstance();
      rady = radyPredReportem(
        penType: await nastaveni.getPenTypeRaw() ?? 'none',
        pocetPer: (await nastaveni.getPenConfigs()).length,
        zamery: DataSourcesApiClient.readCachedIntents(prefs),
      );
    } catch (e) {
      debugPrint('[Export] rady před reportem nejde zjistit: $e');
    }
    if (!mounted) return;

    final confirmed = await showDialog<bool>(
      context: context,
      barrierDismissible: true,
      builder: (ctx) => AlertDialog(
        title: const Text('Před generováním reportu'),
        content: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              if (rady.pero) ...[
                _dialogSection('💉 Naskenujte pero (NFC)',
                    'Ujistěte se, že máte naskenované všechny dnešní dávky z NovoPen 6.'
                    ' Report bude obsahovat data do včerejší půlnoci.'),
                const SizedBox(height: 12),
              ] else ...[
                // ⭐ U12 / B10: bez pera — dávky zadává ručně.
                _dialogSection('💉 Zkontrolujte zapsané dávky',
                    'Máte ručně zapsané všechny dnešní dávky inzulínu?'
                    ' Report bude obsahovat data do včerejší půlnoci.'),
                const SizedBox(height: 12),
              ],
              if (rady.garmin) ...[
                _dialogSection('⌚ Synchronizujte hodinky',
                    'Pro kompletní data spánku a aktivity za včerejší noc:\n'
                    '• Otevřete Garmin Connect na telefonu\n'
                    '• Počkejte na synchronizaci hodinek\n'
                    '• Vraťte se sem a generujte report'),
                const SizedBox(height: 12),
              ],
              _dialogSection('🍽️ Zkontrolujte záznamy jídel',
                  'Máte zaznamenána jídla za posledních $_days dní?'
                  ' Chybějící záznamy snižují přesnost analýzy.'),
              const SizedBox(height: 12),
              _dialogSection('📊 Report pokryje období:', periodText),
              const SizedBox(height: 12),
              // ⚖️ 18. 9. 2026 — POTVRZENÍ ÚKONU, ⛔ ne souhlas.
              //
              // Vydání odkazu na zprávu bylo do dneška za TRVALÝM souhlasem
              // (`report_sharing`). Majitel rozhodl, že se potvrzuje POKAŽDÉ
              // znovu ⇒ účel ze serveru zmizel a nahradila ho tahle věta
              // + pole `sharing_acknowledged` v požadavku.
              //
              // 🔴 Ty tři věci tu musí být NAPSANÉ, protože je potvrzujete:
              //   1. odkaz je VEŘEJNÝ (kdo ho dostane, data uvidí),
              //   2. platí 48 hodin,
              //   3. jde zneplatnit.
              // ⚠️ Kdyby některá zmizela, potvrzení přestane být informované
              // a stane se z něj klikátko. ⛔ Nezkracovat.
              //
              // ⭐ 19. 9. 2026: bod 3 je **zase pravda** — obrazovka
              // `VydaneOdkazyPage` existuje a volá `/export/tokens/{id}/revoke`.
              // 🪤 Test `⭐ slib o zneplatnění má KRYTÍ v kódu` hlídá, že ta
              // věta a ta obrazovka ⛔ nikdy nezmizí jedna bez druhé.
              _dialogSection('🔗 Vznikne veřejný odkaz',
                  'Report se zpřístupní na odkazu, který otevře kdokoli, kdo '
                  'ho dostane — i bez přihlášení. Odkaz po čase sám vyprší; '
                  'přesnou platnost uvidíte hned po vytvoření.\n'
                  'Zrušit ho můžete kdykoli dřív — dole v Exportu '
                  've „Vydané odkazy".'),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Zrušit'),
          ),
          FilledButton(
            key: const Key('export_pre_dialog_confirm'),
            onPressed: () => Navigator.pop(ctx, true),
            // ⭐ Text tlačítka je součást potvrzení — ⛔ ne jen „Generovat".
            child: const Text('Rozumím, vytvořit odkaz'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      // ⭐ `acknowledged: true` smí jít ven ⛔ JEN odsud — tedy z místa, kde
      // člověk prokazatelně viděl, co vznikne, a klepl na potvrzení.
      // 🔴 ⛔ Nikdy to nedosazovat „jen aby to prošlo" jinde.
      await _generateReport(acknowledged: true);
    }
  }

  Widget _dialogSection(String title, String body) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title,
              style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),),
          const SizedBox(height: 4),
          Text(body,
              style: TextStyle(
                fontSize: 12,
                // U3-4: barva z tématu (tmavý režim), ne natvrdo šedá.
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),),
        ],
      );

  /// [acknowledged] = člověk potvrdil dialog, ve kterém stálo, **co vznikne**.
  /// 🔴 ⛔ Nikdy `true` bez toho dialogu — viz `_showPreExportDialog`.
  Future<void> _generateReport({required bool acknowledged}) async {
    final dio = GetIt.instance<ApiClient>().dio;

    // ── Krok 1: přípravný dotaz — jsou v období data ze zařízení, která
    //    uživatel označil jako nepoužívaná? (stejné `days` jako u generate)
    //
    // 🔴 FAIL-OPEN: `fetchUnusedSourcesWithDataFailOpen` NIKDY nevyhazuje.
    // Offline, starší backend (404/422), timeout (6 s), rozbité JSON ⇒ prázdný
    // seznam ⇒ ⛔ žádný dialog, ⛔ žádná chyba, export běží přesně jako dřív.
    // Report je to, kvůli čemu člověk jde k lékaři — ⛔ NESMÍ se nedat
    // vytvořit kvůli doplňkové otázce.
    setState(() => _preparingExport = true);
    List<UnusedSourceWithData> unused;
    try {
      unused = await fetchUnusedSourcesWithDataFailOpen(dio, days: _days);
    } finally {
      if (mounted) setState(() => _preparingExport = false);
    }
    if (!mounted) return;

    // ── Krok 2: prázdný seznam ⇒ ⛔ ŽÁDNÝ dialog (nejdůležitější větev —
    //    koho se to netýká, nesmí poznat, že tahle funkce existuje).
    var decision = ExportUnusedSourcesDecision.include;
    if (shouldAskAboutUnusedSources(unused)) {
      decision = await showExportUnusedSourcesDialog(context, unused);
      if (!mounted) return;
      // ⛔ Zavření bez volby (Zpět) ⇒ export se NESPUSTÍ. U zdravotní zprávy
      // nechceme „výchozí" volbu z nepozornosti; uživatel klepne znovu.
      if (decision == ExportUnusedSourcesDecision.cancelled) return;
    }

    // ── Krok 3: tělo požadavku.
    //
    // ⚖️ 18. 9. 2026: tělo se posílá **vždycky**, protože vždycky nese
    // `sharing_acknowledged` (potvrzení úkonu, backend 1.20.0). „Vynechat"
    // k němu přidá `exclude_sources`. ⚠️ Server volbu vynechání neukládá —
    // platí jen pro tenhle jeden export.
    // 🔎 23. 9. 2026: + `sharing_ack_client` = verze appky (KDO potvrzení
    // tvrdí ⇒ které znění věty člověk viděl). ⭐ Tentýž zdroj a tentýž
    // postup jako `app_version` v heartbeatu (`background_cgm_service.dart`):
    // `DeviceContext.instance.resolve()` nikdy nevyhazuje; `null` (verze
    // nezjištěna) ⇒ pole se vynechá, server zapíše ❔ NULL = nevíme.
    // ⛔ Export kvůli tomu nikdy nestojí.
    final device = await DeviceContext.instance.resolve();
    final clientVersion = device?['app_version'];
    if (!mounted) return;
    final body = buildGenerateBodyForDecision(
      decision,
      unused,
      acknowledged: acknowledged,
      clientVersion: clientVersion is String ? clientVersion : null,
    );

    setState(() => _generating = true);
    try {
      final resp = await dio
          .post<Map<String, dynamic>>('/api/v1/export/generate',
              queryParameters: {'days': _days},
              data: body,
              options: Options(receiveTimeout: const Duration(seconds: 300)),);
      final reportUrl = resp.data?['report_url'] as String? ?? '';
      final pdfUrl = resp.data?['pdf_url'] as String? ?? '';
      // ⏱️ Skutečná platnost ze serveru — ⛔ appka si ji nevymýšlí.
      final expiresAt = resp.data?['expires_at'] as String?;

      // 🔗 19. 9. 2026: ⭐ TOHLE je **jediný okamžik**, kdy appka plaintext
      // odkaz vidí. Server ho drží jen jako SHA-256 otisk ⇒ ⛔ znovu ho
      // ukázat NEUMÍ. Kdo si ho tady nezapíše, ⛔ už ho nikdy nedostane.
      // ⭐ Fail-open uvnitř `zapamatujUrl` — report kvůli poznámce ⛔ nespadne.
      final tokenId = resp.data?['id'];
      if (tokenId is int && reportUrl.isNotEmpty) {
        await VydaneOdkazyRepository.zApiClienta(GetIt.instance<ApiClient>())
            .zapamatujUrl(tokenId, reportUrl);
      }

      if (mounted && reportUrl.isNotEmpty) {
        _showReportOptions(reportUrl, pdfUrl, expiresAt);
      }
    } catch (e) {
      if (mounted) {
        // ⚖️ 18. 9. 2026 (rozhodnutí 10): ⭐ UKAŽ, CO ŘEKL SERVER.
        //
        // 🔴 Do dneška tu bylo `'Chyba: $e'` ⇒ uživatel viděl
        // „DioException [bad response]: This exception was thrown because
        // the response has a status code of 422…". ⛔ Z toho nepozná nic.
        // Server přitom posílá srozumitelnou českou větu — třeba u odmítnutí
        // potvrzení sdílení vysvětlení, co by vzniklo.
        // ⭐⭐ *Hláška, kterou uživatel nepřečte, ⛔ není hláška.*
        //
        // ⚠️ Fallback ⛔ NESMÍ tvrdit, že odkaz vznikl.
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              describeApiError(
                e,
                fallback: 'Odkaz na zprávu se nepodařilo vytvořit. '
                    'Zkuste to prosím znovu.',
              ),
            ),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _generating = false);
    }
  }

  Future<void> _downloadCsv(String path, String label) async {
    try {
      final resp = await GetIt.instance<ApiClient>().dio.get<String>(path);
      final dir = await getTemporaryDirectory();
      final file = File('${dir.path}/GlucoBite_${label}_$_days d.csv');
      await file.writeAsString(resp.data ?? '');
      await Share.shareXFiles([XFile(file.path)], subject: 'GlucoBite $label CSV');
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Chyba: $e')));
      }
    }
  }

  /// ⏱️ Platnost odkazu — ⭐ **ze serveru**, ⛔ nikdy natvrdo.
  ///
  /// 🔴 NÁLEZ 19. 9. 2026: tady stálo natvrdo **„Platnost 7 dni"**. Jenže
  /// server zkrátil TTL veřejného odkazu ze 168 h na **48 h** už při
  /// červencovém auditu (`config.report_token_ttl_hours`, AUD7-005).
  /// ⇒ Appka **měsíce tvrdila 7 dní** u odkazu, který umřel za dva.
  ///
  /// ⭐⭐ *Číslo, které někde žije podruhé, se dřív nebo později rozejde.*
  /// ⇒ Bere se `expires_at` z odpovědi serveru. Když nedorazí, řekne se
  /// ❔ *„platnost omezená"* — ⛔ nikdy vymyšlené číslo.
  static String _popisPlatnosti(String? expiresAtIso) {
    if (expiresAtIso == null || expiresAtIso.isEmpty) {
      return 'Platnost omezená (server ji neposlal)';
    }
    final kdy = DateTime.tryParse(expiresAtIso)?.toLocal();
    if (kdy == null) return 'Platnost omezená (nečitelné datum)';
    final zbyva = kdy.difference(DateTime.now());
    if (zbyva.isNegative) return 'Odkaz už vypršel';
    final dd = kdy.day.toString().padLeft(2, '0');
    final mm = kdy.month.toString().padLeft(2, '0');
    final hh = kdy.hour.toString().padLeft(2, '0');
    final mi = kdy.minute.toString().padLeft(2, '0');
    final hodin = zbyva.inHours;
    // ⭐ U12 / B7: český plurál („2 dny", ⛔ „2 dní").
    final kolik = hodin >= 48
        ? pocetDniCesky(zbyva.inDays)
        : (hodin >= 1 ? '$hodin h' : '${zbyva.inMinutes} min');
    return 'Platí ještě $kolik — do $dd.$mm. $hh:$mi';
  }

  void _showReportOptions(String reportUrl, String pdfUrl, String? expiresAt) {
    showModalBottomSheet(
      context: context,
      // 🔴 NÁLEZ 19. 9. 2026: bez tohohle se list ořízne na půlce obrazovky
      // a spodní volby (CSV exporty) **zmizí za systémovým menu**. Na
      // screenshotu z telefonu byla „Exportovat inzulin (CSV)" v půlce.
      // ⇒ `isScrollControlled` pustí sheet přes půlku a obsah se roluje.
      isScrollControlled: true,
      builder: (ctx) => SafeArea(
        // ⭐ `viewInsets` = klávesnice/systémové lišty; bez něj SafeArea
        // sama na gesture bar nestačí.
        child: Padding(
          padding: EdgeInsets.fromLTRB(
            24, 24, 24, 24 + MediaQuery.of(ctx).viewInsets.bottom,
          ),
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Report vygenerován',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),),
            const SizedBox(height: 4),
            Text(_popisPlatnosti(expiresAt),
                style: TextStyle(color: context.gb.text3, fontSize: 12),
                textAlign: TextAlign.center,),
            // 🩺 RUN9b N: soukromá adresa (Tailscale / domácí síť) ⇒ lékař
            // mimo síť odkaz neotevře ⇒ PDF přes tisk prohlížeče.
            const SizedBox(height: 12),
            UpozorneniDosahuReportu(reportUrl: reportUrl),
            const SizedBox(height: 8),
            _optionTile(Icons.open_in_browser, 'Otevřít v prohlížeči', 'HTML report s grafy', () async {
              Navigator.pop(ctx);
              await launchUrl(Uri.parse(reportUrl), mode: LaunchMode.externalApplication);
            }),
            // BUG-020: PDF option removed (user prefers HTML only)
            const SizedBox(height: 8),
            _optionTile(Icons.share, 'Sdílet odkaz', 'Zkopírovat URL', () async {
              Navigator.pop(ctx);
              await Share.share('GlucoBite Report:\n$reportUrl', subject: 'CGM Report');
            }),
            const SizedBox(height: 12),
            const Divider(),
            const SizedBox(height: 4),
            Text('Export surových dat', style: TextStyle(color: context.gb.text3, fontSize: 11), textAlign: TextAlign.center),
            const SizedBox(height: 8),
            _optionTile(Icons.table_chart, 'Exportovat CGM data (CSV)', 'Glykémie za $_days dní', () async {
              Navigator.pop(ctx);
              await _downloadCsv('/api/v1/export/csv/cgm?days=$_days', 'CGM');
            }),
            const SizedBox(height: 8),
            _optionTile(Icons.vaccines, 'Exportovat inzulín (CSV)', 'Dávky za $_days dní', () async {
              Navigator.pop(ctx);
              await _downloadCsv('/api/v1/export/csv/insulin?days=$_days', 'Insulin');
            }),
            ],),
          ),
        ),
      ),
    );
  }

  Widget _optionTile(IconData icon, String title, String sub, VoidCallback onTap) => ListTile(
        leading: Icon(icon),
        title: Text(title),
        subtitle: Text(sub, style: const TextStyle(fontSize: 11)),
        onTap: onTap,
        shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(color: context.gb.border),),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Export pro lékaře')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(children: [
          // M320: Nápověda — nejdřív vyber rozsah, pak načti náhled.
          Text(
            'Vyberte rozsah dní a klepněte na „Načíst náhled".',
            style: TextStyle(fontSize: 12, color: context.gb.text3),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 12),
          // Period selector — M320: pouze změní rozsah, NEspouští náhled.
          // Změna rozsahu po načtení náhledu náhled zahodí (musí se načíst
          // znovu pro nový rozsah), aby se negeneroval report ze starých dat.
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            for (final d in [14, 30, 90])
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: ChoiceChip(
                    label: Text('$d dní'), selected: _days == d,
                    onSelected: _loading || _generating || _preparingExport
                        ? null
                        : (_) => setState(() {
                              _days = d;
                              _preview = null;
                              _previewRequested = false;
                              _error = null;
                            }),),
              ),
          ],),
          const SizedBox(height: 16),

          // M320: dokud uživatel nepožádal o náhled, ukaž jen tlačítko.
          if (!_previewRequested && !_loading)
            FilledButton.icon(
              onPressed: _loadPreview,
              icon: const Icon(Icons.assessment_outlined),
              label: Text('Načíst náhled ($_days dní)'),
              style: FilledButton.styleFrom(
                  minimumSize: const Size(double.infinity, 52),),
            )
          else if (_loading)
            const _PreviewLoadingWidget()
          else if (_error != null) ...[
            Text('Chyba: $_error',
                style: TextStyle(color: Theme.of(context).colorScheme.error),),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _loadPreview,
              icon: const Icon(Icons.refresh),
              label: const Text('Zkusit znovu'),
            ),
          ]
          else if (_preview != null) ...[
            // „Den 1": bez tohohle bloku nabídla appka novému uživateli
            // „Vygenerovat report" nad 0 dny dat — TIR 0 %, GMI 0 %, průměr
            // 0,0 mmol/L. Report by vypadal jako katastrofální glykémie.
            if (_preview!.quality.validDays == 0)
              Card(
                key: const Key('export_no_data_warning'),
                color: SemanticColors.exportVarovani.withValues(alpha: 0.12),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Row(children: [
                    const Icon(Icons.info_outline, color: SemanticColors.exportVarovani),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        AppLocalizations.of(context)!.day1ExportNoDataWarning,
                        style: const TextStyle(fontSize: 12),
                      ),
                    ),
                  ],),
                ),
              ),
            if (_preview!.quality.validDays == 0) const SizedBox(height: 8),
            // Quality
            Card(
              child: ListTile(
                leading: Icon(Icons.check_circle_outline,
                    color: _preview!.quality.completenessPct >= 70 ? SemanticColors.exportKompletniOk : SemanticColors.exportKompletniMalo,),
                // 🟡 RUN5-NAL N18 (31. 10. 2026): „Kompletnost" = podíl
                // DRUHŮ dat v reportu (CGM, inzulin, jídla, IOB…), ⛔ ne dnů.
                // Vedle „13/14 dní" vypadalo „100 %" jako rozpor ⇒ popisky
                // rozdělené a vysvětlené. Čísla beze změny.
                title: Text(
                  AppLocalizations.of(context)!.run5ExportKompletnostDruhu(
                    _preview!.quality.completenessPct.toStringAsFixed(0),
                  ),
                  key: const Key('export_kompletnost_druhu'),
                ),
                subtitle: Text(
                  AppLocalizations.of(context)!.run5ExportDnySDaty(
                    _preview!.quality.validDays,
                    _preview!.quality.periodDays,
                  ),
                ),
              ),
            ),
            const SizedBox(height: 8),
            // CGM preview
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('CGM přehled', style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(height: 8),
                  Row(children: [
                    // 🔢 N10 dotažení: desetinná čárka podle jazyka (jen zobrazení).
                    _stat('TIR', '${mmolUi(context, _preview!.cgm.tirPercent)}%'),
                    _stat('GMI', '${desetinnaCarkaVTextuUi(context, '${_preview!.cgm.gmiPercent}')}%'),
                    _stat('CV', '${mmolUi(context, _preview!.cgm.cvPercent)}%'),
                    _stat('Průměr', mmolUi(context, _preview!.cgm.avgGlucose)),
                  ],),
                ],),
              ),
            ),
            const SizedBox(height: 8),
            // Warnings
            for (final w in _preview!.quality.warnings)
              Card(color: SemanticColors.exportVarovani.withValues(alpha: 0.1),
                  child: Padding(padding: const EdgeInsets.all(10),
                      child: Text(w, style: TextStyle(fontSize: 12, color: SemanticColors.exportVarovani.shade700)),),),
            const SizedBox(height: 16),

            // M303: Generate button with pseudoprogress
            if (_generating)
              _ReportProgressWidget(key: _progressKey)
            else
              FilledButton.icon(
                key: const Key('export_generate_button'),
                // Během přípravného dotazu (max 6 s) jen zablokovat proti
                // dvojkliku — bez pseudoprogressu, report ještě nezačal.
                onPressed: _preparingExport ? null : _showPreExportDialog,
                icon: const Icon(Icons.web),
                label: const Text('Vygenerovat report'),
                style: FilledButton.styleFrom(minimumSize: const Size(double.infinity, 52)),
              ),
            const SizedBox(height: 6),
            if (!_generating)
              Text('HTML report s grafy (Chart.js) — tisk přes Ctrl+P',
                  style: TextStyle(fontSize: 10, color: context.gb.text3), textAlign: TextAlign.center,),
          ],

          // ───────────────────────────────────────────────────────────────
          // 🔗 Seznam vydaných odkazů (19. 9. 2026)
          //
          // 🔴 Potvrzení před exportem slibovalo *„zneplatnit v seznamu
          // vydaných odkazů"* a ⛔ žádný takový seznam neexistoval.
          //
          // ⭐ Vstup je **mimo** větev `_preview != null`: ke svým vydaným
          // odkazům se člověk musí dostat i ve chvíli, kdy náhled ⛔ nejde
          // načíst (offline, chyba serveru). ⭐⭐ *Zrušit sdílení zdravotních
          // dat ⛔ nesmí záviset na tom, jestli se povedl náhled.*
          // ───────────────────────────────────────────────────────────────
          const SizedBox(height: 20),
          const Divider(),
          Card(
            child: ListTile(
              key: const Key('export_vydane_odkazy_tile'),
              leading: const Icon(Icons.link),
              title: const Text('Vydané odkazy'),
              subtitle: const Text(
                'Co jste už vygenerovali, kolik zbývá do vypršení '
                'a možnost odkaz zneplatnit',
              ),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push<void>(
                MaterialPageRoute(builder: (_) => const VydaneOdkazyPage()),
              ),
            ),
          ),
        ],),
      ),
    );
  }

  Widget _stat(String l, String v) => Expanded(child: Column(children: [
        Text(l, style: TextStyle(fontSize: 10, color: context.gb.text3)),
        Text(v, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.bold)),
      ],),);
}

// ---------------------------------------------------------------------------
// M303: Report pseudo-progress widget
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Preview loading pseudoprogress (GET /report-data takes 5-15s)
// ---------------------------------------------------------------------------

class _PreviewLoadingWidget extends StatefulWidget {
  const _PreviewLoadingWidget();

  @override
  State<_PreviewLoadingWidget> createState() => _PreviewLoadingWidgetState();
}

class _PreviewLoadingWidgetState extends State<_PreviewLoadingWidget> {
  double _progress = 0;
  Timer? _timer;

  static const _phases = [
    'Na\u010D\u00EDt\u00E1n\u00ED CGM dat...',
    'V\u00FDpo\u010Det statistik...',
    'Anal\u00FDza inzul\u00EDnu...',
    'J\u00EDdeln\u00ED anal\u00FDza...',
    'Wearable data...',
    'P\u0159\u00EDprava n\u00E1hledu...',
  ];

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(milliseconds: 400), (_) {
      if (mounted) {
        setState(() {
          _progress = (_progress + 0.02).clamp(0.0, 0.95);
        });
      }
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  String get _currentPhase {
    final idx = (_progress * _phases.length).floor();
    return _phases[idx.clamp(0, _phases.length - 1)];
  }

  @override
  Widget build(BuildContext context) {
    final pct = (_progress * 100).toInt();
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            SizedBox(
              width: 72,
              height: 72,
              child: Stack(
                alignment: Alignment.center,
                children: [
                  CircularProgressIndicator(
                    value: _progress,
                    strokeWidth: 5,
                    backgroundColor: context.gb.surface3,
                  ),
                  Text(
                    '$pct%',
                    style: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),
            Text(
              _currentPhase,
              style: TextStyle(fontSize: 13, color: context.gb.text3),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// M303: Report generation pseudoprogress
// ---------------------------------------------------------------------------

class _ReportProgressWidget extends StatefulWidget {
  const _ReportProgressWidget({super.key});

  @override
  State<_ReportProgressWidget> createState() => _ReportProgressWidgetState();
}

class _ReportProgressWidgetState extends State<_ReportProgressWidget> {
  double _progress = 0;
  Timer? _timer;

  static const _phases = [
    'Na\u010D\u00EDt\u00E1n\u00ED dat...',
    'V\u00FDpo\u010Det CGM statistik...',
    'Anal\u00FDza inzul\u00EDnu + IOB...',
    'J\u00EDdeln\u00ED anal\u00FDza...',
    'Wearable data (Garmin + Oura)...',
    'Korelace a pokro\u010Dil\u00E9 metriky...',
    'Generov\u00E1n\u00ED HTML reportu...',
  ];

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(milliseconds: 500), (_) {
      if (mounted) {
        setState(() {
          _progress = (_progress + 0.015).clamp(0, 0.95);
        });
      }
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  String get _currentPhase {
    final idx = (_progress * _phases.length).floor();
    return _phases[idx.clamp(0, _phases.length - 1)];
  }

  @override
  Widget build(BuildContext context) {
    final pct = (_progress * 100).toInt();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          children: [
            SizedBox(
              width: 64,
              height: 64,
              child: Stack(
                alignment: Alignment.center,
                children: [
                  CircularProgressIndicator(
                    value: _progress,
                    strokeWidth: 5,
                    backgroundColor: context.gb.surface3,
                  ),
                  Text(
                    '$pct%',
                    style: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 12),
            Text(
              _currentPhase,
              style: TextStyle(fontSize: 12, color: context.gb.text3),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 4),
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: _progress,
                minHeight: 6,
                backgroundColor: context.gb.surface3,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
