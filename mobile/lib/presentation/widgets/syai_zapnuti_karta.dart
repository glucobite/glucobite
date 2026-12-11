// 🔌 SYAI (vlna Syai, S1, 27. 10. 2026): karta zapnutí / stavu Syai.
//
// JEDNA implementace pro Nastavení → Senzory → Syai i pro průvodce prvního
// spuštění (vzor `DexcomConnectionTile`: dvě kopie by se rozešly).
//
// Q5 (majitel 25. 10. 2026): Syai = plnohodnotná volba senzoru (⛔ „beta"),
// výchozí NEZAPNUTÁ. Zapnutí = potvrzení „Používám senzory Syai, mám
// nainstalovanou oficiální aplikaci Syai a funguje mi spojení senzoru s ní
// (Bluetooth)" + krátký návod, jak v appce Syai zapnout sdílení. Potom karta
// ukáže „Čekám na první hodnotu…" a po ní „Syai připojeno ✅"; nepřijde-li do
// ~15 min, řekne proč a co zkontrolovat (DK11).
//
// ⛔ Nesahá na alarmy, prahy ani výpočet dávky — jen přepíná PŘÍJEM Syai.
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_health_connect.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/syai/syai_varovani.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

/// Karta Syai: potvrzení, návod, zapnout / vypnout, stav.
class SyaiZapnutiKarta extends StatefulWidget {
  const SyaiZapnutiKarta({
    super.key,
    this.onZmena,
    this.nactiSlozku,
    this.hodiny,
    this.jeAndroid,
    this.healthConnect,
  });

  /// SYAI-HC (11. 11. 2026): most ke čtenáři Health Connect — v testech
  /// falešný kanál.
  final SyaiHealthConnect? healthConnect;

  /// Zavolá se po zapnutí / vypnutí (rodič si obnoví stav).
  final VoidCallback? onZmena;

  /// `filesDir/syai` — v testech dočasná složka.
  final Future<Directory> Function()? nactiSlozku;

  /// Hodiny — v testech pevný čas.
  final DateTime Function()? hodiny;

  /// Platforma — v testech přepis.
  final bool? jeAndroid;

  @override
  State<SyaiZapnutiKarta> createState() => _SyaiZapnutiKartaState();
}

class _SyaiZapnutiKartaState extends State<SyaiZapnutiKarta> {
  SharedPreferences? _prefs;
  SyaiStavPripojeni _stav = SyaiStavPripojeni.vypnuto;
  bool _varovani = false;
  bool _potvrzeno = false;
  bool _pracuji = false;
  String? _chyba;
  Timer? _obnova;
  SyaiHcStav? _hc;
  bool _hcNacteno = false;

  DateTime _ted() => (widget.hodiny ?? DateTime.now)();

  bool get _android => widget.jeAndroid ?? Platform.isAndroid;

  late final SyaiHealthConnect _hcMost =
      widget.healthConnect ?? SyaiHealthConnect();

  Future<void> _nactiHc() async {
    if (!_android) return;
    final s = await _hcMost.stav();
    if (!mounted) return;
    setState(() {
      _hc = s;
      _hcNacteno = true;
    });
  }

  Future<void> _povolHc() async {
    setState(() => _pracuji = true);
    try {
      await _hcMost.pozadat();
    } finally {
      if (mounted) setState(() => _pracuji = false);
    }
    await _nactiHc();
  }

  static String _hhmm(DateTime t) =>
      '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  List<Widget> _sekceHc(AppLocalizations l10n) {
    final hc = _hc;
    final radky = <Widget>[
      const SizedBox(height: DT.s3),
      Text(l10n.sensorSyaiHcTitle, style: DT.label(color: context.gb.text)),
      const SizedBox(height: DT.s1),
      Text(l10n.sensorSyaiHcInfo, style: DT.body(color: context.gb.text2)),
      const SizedBox(height: DT.s2),
    ];
    if (!_hcNacteno) return radky;
    if (hc == null) {
      radky.add(Text(
        l10n.sensorSyaiHcNevime,
        key: const ValueKey('syai-hc-nevime'),
        style: DT.body(color: context.gb.warn),
      ),);
      return radky;
    }
    if (!hc.dostupne) {
      radky.add(Text(
        l10n.sensorSyaiHcNedostupne,
        key: const ValueKey('syai-hc-nedostupne'),
        style: DT.body(color: context.gb.bad),
      ),);
      return radky;
    }
    if (hc.vsePovoleno) {
      radky.add(Text(
        l10n.sensorSyaiHcOk,
        key: const ValueKey('syai-hc-ok'),
        style: DT.body(color: context.gb.good),
      ),);
    } else {
      if (hc.glukoza != true) {
        radky.add(Text(
          l10n.sensorSyaiHcChybiGlukoza,
          key: const ValueKey('syai-hc-chybi-glukoza'),
          style: DT.body(color: context.gb.bad),
        ),);
      } else if (hc.pozadiNeumi) {
        // ⭐ RUN10 / SYAI-HC-S4: Health Connect čtení na pozadí neumí ⇒
        // „Povolit“ by nic neudělalo; řekni proč a co dělat.
        radky.add(Text(
          l10n.sensorSyaiHcPozadiNeumi,
          key: const ValueKey('syai-hc-pozadi-neumi'),
          style: DT.body(color: context.gb.warn),
        ),);
      } else if (hc.pozadi != true) {
        radky.add(Text(
          l10n.sensorSyaiHcChybiPozadi,
          key: const ValueKey('syai-hc-chybi-pozadi'),
          style: DT.body(color: context.gb.warn),
        ),);
      }
      if (hc.nabidnoutPovoleni) {
        radky
          ..add(const SizedBox(height: DT.s2))
          ..add(FilledButton(
            key: const ValueKey('syai-hc-povolit'),
            onPressed: _pracuji ? null : _povolHc,
            child: Text(l10n.sensorSyaiHcPovolit),
          ),);
      }
    }
    final cteni = hc.posledniCteni;
    if (cteni != null) {
      radky
        ..add(const SizedBox(height: DT.s2))
        ..add(Text(
          l10n.sensorSyaiHcPosledniCteni(_hhmm(cteni)),
          key: const ValueKey('syai-hc-cteni'),
          style: DT.body(color: context.gb.text3, fontSize: 13),
        ),);
    }
    final chyba = hc.chyba;
    if (chyba != null && chyba != 'chybi_opravneni') {
      radky
        ..add(const SizedBox(height: DT.s1))
        ..add(Text(
          l10n.sensorSyaiHcChybaCteni(chyba),
          key: const ValueKey('syai-hc-chyba'),
          style: DT.body(color: context.gb.warn, fontSize: 13),
        ),);
    }
    return radky;
  }

  @override
  void initState() {
    super.initState();
    _nacti();
    // „Čekám na první hodnotu" → „připojeno" se má přepnout samo.
    _obnova = Timer.periodic(const Duration(seconds: 20), (_) => _nacti());
  }

  @override
  void dispose() {
    _obnova?.cancel();
    super.dispose();
  }

  Future<void> _nacti() async {
    try {
      final prefs = _prefs ?? await SharedPreferences.getInstance();
      // Hodnoty zapisuje tik na pozadí (jiný izolát) ⇒ vždy znovu načíst.
      await prefs.reload();
      if (!mounted) return;
      setState(() {
        _prefs = prefs;
        _stav = SyaiNastaveni.stav(prefs, _ted());
        _varovani = SyaiVarovaniStav.svitiVarovani(prefs);
      });
    } catch (e) {
      debugPrint('[Syai] stav nejde načíst: $e');
    }
    await _nactiHc();
  }

  Future<void> _zapni() async {
    final l10n = AppLocalizations.of(context)!;
    if (!_potvrzeno) {
      setState(() => _chyba = l10n.sensorSyaiPotvrzeniChybi);
      return;
    }
    setState(() {
      _pracuji = true;
      _chyba = null;
    });
    try {
      final prefs = _prefs ?? await SharedPreferences.getInstance();
      final dir = await (widget.nactiSlozku ?? SyaiNastaveni.slozka)();
      await SyaiNastaveni.zapni(prefs: prefs, dir: dir, ted: _ted());
    } catch (e) {
      // DK11: řekni proč (⛔ tiché selhání).
      if (mounted) {
        setState(() => _chyba = l10n.sensorSyaiChybaZapnuti('$e'));
      }
    } finally {
      if (mounted) setState(() => _pracuji = false);
    }
    await _nacti();
    widget.onZmena?.call();
  }

  Future<void> _vypni() async {
    setState(() {
      _pracuji = true;
      _chyba = null;
    });
    try {
      final prefs = _prefs ?? await SharedPreferences.getInstance();
      final dir = await (widget.nactiSlozku ?? SyaiNastaveni.slozka)();
      await SyaiNastaveni.vypni(prefs: prefs, dir: dir);
    } catch (e) {
      debugPrint('[Syai] vypnutí selhalo: $e');
    } finally {
      if (mounted) setState(() => _pracuji = false);
    }
    await _nacti();
    widget.onZmena?.call();
  }

  String _textStavu(AppLocalizations l10n) {
    switch (_stav) {
      case SyaiStavPripojeni.vypnuto:
        return l10n.sensorSyaiStavVypnuto;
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

  Color _barvaStavu() {
    switch (_stav) {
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
    final zapnuto = _stav != SyaiStavPripojeni.vypnuto;
    final problem = _stav == SyaiStavPripojeni.nicNeprislo ||
        _stav == SyaiStavPripojeni.mlci;

    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(Icons.sensors, color: _barvaStavu()),
              const SizedBox(width: DT.s2),
              Expanded(
                child: Text(
                  _textStavu(l10n),
                  key: const ValueKey('syai-stav'),
                  style: DT.title(fontSize: 16, color: _barvaStavu()),
                ),
              ),
            ],
          ),
          const SizedBox(height: DT.s2),
          Text(l10n.sensorSyaiIntro, style: DT.body(color: context.gb.text2)),
          if (!_android) ...[
            const SizedBox(height: DT.s3),
            Text(
              l10n.sensorSyaiJenAndroid,
              style: DT.body(color: context.gb.warn),
            ),
          ],
          if (problem) ...[
            const SizedBox(height: DT.s3),
            Text(
              l10n.sensorSyaiCoZkontrolovat,
              key: const ValueKey('syai-co-zkontrolovat'),
              style: DT.body(color: context.gb.bad),
            ),
          ],
          if (_varovani) ...[
            const SizedBox(height: DT.s3),
            Text(
              l10n.sensorSyaiVarovani,
              key: const ValueKey('syai-varovani'),
              style: DT.body(color: context.gb.warn),
            ),
          ],
          const SizedBox(height: DT.s3),
          Text(l10n.sensorSyaiNavodTitle, style: DT.label(color: context.gb.text)),
          const SizedBox(height: DT.s1),
          Text(l10n.sensorSyaiNavodKroky, style: DT.body(color: context.gb.text2)),
          if (_android) ..._sekceHc(l10n),
          const SizedBox(height: DT.s3),
          if (!zapnuto) ...[
            CheckboxListTile(
              key: const ValueKey('syai-potvrzeni'),
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: _potvrzeno,
              onChanged: _pracuji
                  ? null
                  : (v) => setState(() {
                        _potvrzeno = v ?? false;
                        _chyba = null;
                      }),
              title: Text(l10n.sensorSyaiPotvrzeni, style: DT.body(color: context.gb.text)),
            ),
            const SizedBox(height: DT.s2),
            FilledButton(
              key: const ValueKey('syai-zapnout'),
              onPressed: (_pracuji || !_android) ? null : _zapni,
              child: Text(l10n.sensorSyaiZapnout),
            ),
          ] else ...[
            Text(
              l10n.sensorSyaiVypnoutInfo,
              style: DT.body(color: context.gb.text3, fontSize: 13),
            ),
            const SizedBox(height: DT.s2),
            OutlinedButton(
              key: const ValueKey('syai-vypnout'),
              onPressed: _pracuji ? null : _vypni,
              child: Text(l10n.sensorSyaiVypnout),
            ),
          ],
          if (_chyba != null) ...[
            const SizedBox(height: DT.s2),
            Text(
              _chyba!,
              key: const ValueKey('syai-chyba'),
              style: DT.body(color: context.gb.bad),
            ),
          ],
        ],
      ),
    );
  }
}
