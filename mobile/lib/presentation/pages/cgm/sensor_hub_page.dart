// Senzor (CGM) hub — rozcestník pro oba CGM zdroje (Libre + Dexcom).
//
// Analogický k health_hub_page.dart (SectionLabel + dlaždice). Nahrazuje
// původní přímou navigaci Menu→SensorPage (Libre-only) a smazanou mrtvou
// stránku „CGM podrobnosti". Každá dlaždice ukazuje stav připojení a vede na
// podstránku s detailem + přihlášením daného senzoru.
// POZOR: pouze reorganizace navigace — NEZASAHUJE do CGM pipeline, alarmů ani
// IOB. Přihlašovací logika (LibreLinkUp / Dexcom Share) zůstává beze změny.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/cgm_source_priority_section.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

/// Centrální hub pro CGM senzory: FreeStyle Libre + Dexcom. Každá dlaždice
/// vede na podstránku s detailem senzoru a jeho připojením.
class SensorHubPage extends StatefulWidget {
  const SensorHubPage({super.key});

  @override
  State<SensorHubPage> createState() => _SensorHubPageState();
}

class _SensorHubPageState extends State<SensorHubPage> {
  bool _loading = true;
  bool _libreConnected = false;
  bool _librePolling = false;
  bool _dexcomConnected = false;
  // 🔌 Vlna Syai (S1, 27. 10. 2026): třetí plnohodnotná volba senzoru.
  SyaiStavPripojeni _syai = SyaiStavPripojeni.vypnuto;

  @override
  void initState() {
    super.initState();
    _loadStatus();
  }

  Future<void> _loadStatus() async {
    // Libre stav je synchronní (in-memory service), Dexcom příznak je
    // perzistentní (secure storage) → čteme asynchronně.
    final llu = getIt<LibreLinkUpService>();
    final dexcomConnected =
        await getIt<UserSettingsService>().isDexcomConnected();
    var syai = SyaiStavPripojeni.vypnuto;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload(); // hodnoty Syai zapisuje tik na pozadí
      syai = SyaiNastaveni.stav(prefs, DateTime.now());
    } catch (e) {
      debugPrint('[SensorHub] stav Syai nejde načíst: $e');
    }
    if (mounted) {
      setState(() {
        _libreConnected = llu.isLoggedIn;
        _librePolling = llu.isPolling;
        _dexcomConnected = dexcomConnected;
        _syai = syai;
        _loading = false;
      });
    }
  }

  /// Podtitulek dlaždice Libre dle stavu připojení / pollingu.
  String _libreSubtitle(AppLocalizations l10n) {
    if (!_libreConnected) return l10n.settingsLluDisconnected;
    return _librePolling
        ? l10n.sensorHubConnectedPolling
        : l10n.settingsLluConnected;
  }

  /// Podtitulek dlaždice Syai (DK11: mlčí ⇒ řekne to i tady).
  String _syaiSubtitle(AppLocalizations l10n) {
    switch (_syai) {
      case SyaiStavPripojeni.vypnuto:
        return l10n.settingsLluDisconnected;
      case SyaiStavPripojeni.cekamNaPrvniHodnotu:
        return l10n.sensorSyaiStavCekam;
      case SyaiStavPripojeni.pripojeno:
        return l10n.sensorSyaiStavPripojeno;
      case SyaiStavPripojeni.nicNeprislo:
        return l10n.sensorSyaiStavNicNeprislo;
      case SyaiStavPripojeni.mlci:
        return l10n.sensorSyaiStavMlci;
    }
  }

  Color _syaiColor() {
    switch (_syai) {
      case SyaiStavPripojeni.vypnuto:
        return context.gb.text3;
      case SyaiStavPripojeni.cekamNaPrvniHodnotu:
        return context.gb.info;
      case SyaiStavPripojeni.pripojeno:
        return context.gb.good;
      case SyaiStavPripojeni.nicNeprislo:
      case SyaiStavPripojeni.mlci:
        return context.gb.bad;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).padding.bottom;

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.sensorHubTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: ListView(
        padding: EdgeInsets.fromLTRB(18, 4, 18, 24 + bottomInset),
        children: [
          // ---- CGM senzory ----
          SectionLabel(l10n.sensorHubCgmSection),
          _menuCard(context, [
            MenuRow(
              icon: Icons.sensors,
              title: 'FreeStyle Libre',
              sub: _loading ? '…' : _libreSubtitle(l10n),
              iconColor: _libreConnected ? context.gb.good : context.gb.text3,
              onTap: () async {
                await context.push('/sensor-libre');
                if (mounted) _loadStatus(); // obnov stav po návratu
              },
            ),
            MenuRow(
              icon: Icons.bloodtype_outlined,
              title: 'Dexcom',
              sub: _loading
                  ? '…'
                  : (_dexcomConnected
                      ? l10n.settingsLluConnected
                      : l10n.settingsLluDisconnected),
              iconColor: _dexcomConnected ? context.gb.good : context.gb.text3,
              onTap: () async {
                await context.push('/sensor-dexcom');
                if (mounted) _loadStatus(); // obnov stav po návratu
              },
            ),
            MenuRow(
              icon: Icons.sensors,
              title: 'Syai',
              sub: _loading ? '…' : _syaiSubtitle(l10n),
              iconColor: _syaiColor(),
              onTap: () async {
                await context.push('/sensor-syai');
                if (mounted) _loadStatus(); // obnov stav po návratu
              },
            ),
          ]),
          // ---- Priorita zdroje (2026-08-25) ----
          // Když měří dva senzory naráz, „nejnovější vyhrává" znamená, že
          // zobrazená glykémie poskakuje mezi nimi. Tady si uživatel zvolí,
          // čemu má appka věřit. ⛔ Alarmy to NEOVLIVŇUJE (viz sekce).
          const SizedBox(height: DT.s3),
          SectionLabel(l10n.sensorHubPrioritySection),
          const CgmSourcePrioritySection(),
          // ---- Životnost senzoru („kolik dní zbývá") ----
          // 2026-08: tohle JE ten dlouho chybějící „čistý hák výměny", o kterém
          // mluvil komentář níže. Uživatel tu zaznamená výměnu (s editovatelným
          // časem i délkou) a teprve odtud se — VŽDY s dotazem — nabídne odečet
          // 1 senzoru ze zásob. Automaticky se neodečítá nikdy (dvojitý odečet
          // je horší než žádný).
          const SizedBox(height: DT.s3),
          SectionLabel(l10n.sensorLifetime),
          const SensorSessionHubCard(),
          // ZÁSOBY: hlídání zásob zůstává v Menu → Zásoby (rework 2026-07);
          // hub jen nabízí odečet při výměně (viz výše).
        ],
      ),
    );
  }

  /// Karta s menu řádky oddělenými 1px linkou (stejný vzor jako MenuPage).
  static Widget _menuCard(BuildContext context, List<Widget> rows) {
    final children = <Widget>[];
    for (var i = 0; i < rows.length; i++) {
      if (i > 0) {
        children.add(Divider(height: 1, color: context.gb.border));
      }
      children.add(rows[i]);
    }
    return AppCard(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
      child: Column(children: children),
    );
  }
}
