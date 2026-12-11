// ⭐ B7.4 (medicínský audit 2026-10, K6 + K14 kolo 8; 2. 10. 2026) —
// Nastavení → Inzulín a pera → „Aktivní inzulin (pokročilé)".
//
// Uživatel si nastaví parametry aktivního inzulinu (doba působení = DIA,
// vrchol účinku = peak) pro typ inzulinu v peru:
//   • „Výchozí (6 h)", „Kratší (5 h)" (od 1.48.2, FIND-3395; do 1.48.1 „jako Loop“ / „Jako OpenAPS“)
//     (předvolby — použijí se pro VŠECHNY subtypy rychlého inzulinu),
//   • „Vlastní" (dva posuvníky, jen pro vybraný subtyp),
//   • u migrovaných „Vlastní (převzato z dřívější verze)".
// Meze a A5 hlídá [validujIobParametr] (1:1 se serverem); server validuje
// znovu (422 ⇒ ukáže se jeho `zprava`). Živý příklad počítá STEJNÁ funkce
// jako výpočet dávky ([IobCalculator.prikladIob] → `calculateIobPresne`).
// Bez spojení se ⛔ nic neuloží potichu — appka řekne proč.
//
// ⛔ Matematika IOB se tu nemění; mění se jen parametry, se kterými počítá.
import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/constants/insulin_subtypes.dart';
import 'package:mobile/core/services/iob_parametry_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/iob_nabeh_api_client.dart';
import 'package:mobile/data/remote/iob_nastaveni_api_client.dart';
import 'package:mobile/data/remote/pen_subtype_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/iob_nabeh_karta.dart';
import 'package:mobile/utils/iob_calculator.dart';
import 'package:mobile/utils/iob_parametry.dart';

/// Dlaždice do Nastavení → Inzulín a pera.
class IobNastaveniTile extends StatelessWidget {
  const IobNastaveniTile({super.key});

  static const Key tileKey = Key('b7_iob_nastaveni_tile');

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ListTile(
      key: tileKey,
      leading: const Icon(Icons.timelapse_outlined),
      title: Text(l10n.iobNastaveniTitulek),
      subtitle: Text(l10n.iobNastaveniDlazdicePopis),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => unawaited(
        Navigator.of(context).push<void>(
          MaterialPageRoute<void>(builder: (_) => const IobNastaveniPage()),
        ),
      ),
    );
  }
}

/// Volba na obrazovce.
enum IobVolba { loop, aaps, vlastni }

/// Formát doby (min) pro uživatele: „6 h", „4 h 15 min".
String formatDobyIob(int minut) {
  final h = minut ~/ 60;
  final m = minut % 60;
  return m == 0 ? '$h h' : '$h h $m min';
}

/// Číslo s desetinnou čárkou (cs/sk) nebo tečkou (en), 2 desetinná místa.
String formatIobU(double u, String jazyk) {
  final s = u.toStringAsFixed(2);
  return jazyk == 'en' ? s : s.replaceAll('.', ',');
}

/// Lidský text ke kódu chyby validace (cs/en/sk z l10n).
String textChybyIob(
  AppLocalizations l10n,
  String kod, {
  required String subtyp,
  required int diaMin,
}) {
  switch (kod) {
    case 'neznamy_subtyp':
      return l10n.iobChybaNeznamySubtyp;
    case 'dia_mimo_meze':
      return l10n.iobChybaDiaMimoMeze;
    case 'dia_krok':
      return l10n.iobChybaDiaKrok;
    case 'peak_mimo_meze':
      final (lo, hi) = IobMeze.peak(subtyp);
      return l10n.iobChybaPeakMimoMeze('$lo', '$hi');
    case 'peak_krok':
      return l10n.iobChybaPeakKrok;
    case 'peak_nad_polovinou_dia':
      return l10n.iobChybaPeakNadPolovinou('${IobMeze.peakMaxProDia(diaMin)}');
    default:
      return kod;
  }
}

class IobNastaveniPage extends StatefulWidget {
  const IobNastaveniPage({
    super.key,
    this.sluzba,
    this.nactiSubtypPera,
    this.nactiNabeh,
  });

  /// Pro testy; null = [IobParametryService.instance].
  final IobParametryService? sluzba;

  /// Pro testy; null = první subtyp z `GET /pens/subtypes` (best-effort).
  final Future<String?> Function()? nactiSubtypPera;

  /// Pro testy; null = `GET /iob/nabeh-nanecisto` (⭐ B30.2 f1, best-effort).
  final Future<IobNabehOdpoved> Function()? nactiNabeh;

  @override
  State<IobNastaveniPage> createState() => _IobNastaveniPageState();
}

class _IobNastaveniPageState extends State<IobNastaveniPage> {
  IobParametryService get _sluzba =>
      widget.sluzba ?? IobParametryService.instance;

  bool _nacitam = true;
  bool _chybaNacteni = false;
  bool _ukladam = false;
  IobNastaveni? _nastaveni;

  // ⭐ B30.2 f1: 🔬 odhad náběhu (jen zobrazení; chyba ⇒ „nevím").
  IobNabehOdpoved? _nabeh;
  bool _nabehChyba = false;

  String _subtyp = 'novorapid';
  IobVolba _volba = IobVolba.loop;
  int _dia = 360;
  int _peak = 75;

  @override
  void initState() {
    super.initState();
    unawaited(_nacti(prvni: true));
    unawaited(_nactiNabeh());
  }

  /// ⭐ B30.2 f1: odhad náběhu z vlastních dat — nezávisle na nastavení B7
  /// (chyba tady nic neblokuje, karta jen řekne „nevím").
  Future<void> _nactiNabeh() async {
    IobNabehOdpoved? odpoved;
    var chyba = false;
    try {
      final f = widget.nactiNabeh;
      odpoved = f != null
          ? await f()
          : await IobNabehApiClient(dio: GetIt.instance<ApiClient>().dio)
              .nacti(timeout: const Duration(seconds: 10))
              .timeout(const Duration(seconds: 12));
      chyba = !odpoved.dostupne;
    } catch (_) {
      chyba = true;
    }
    if (!mounted) return;
    setState(() {
      _nabeh = odpoved;
      _nabehChyba = chyba;
    });
  }

  Future<String?> _subtypPera() async {
    final f = widget.nactiSubtypPera;
    if (f != null) return f();
    try {
      final m = await PenSubtypeApiClient(
        dio: GetIt.instance<ApiClient>().dio,
      ).getSubtypes().timeout(const Duration(seconds: 10));
      for (final x in m) {
        if (kIobSubtypy.contains(x.insulinSubtype)) return x.insulinSubtype;
      }
    } catch (_) {
      // best-effort — bez mapování pera se vybere NovoRapid (výchozí subtyp
      // výpočtu, jako server) a uživatel si typ přepne sám.
    }
    return null;
  }

  Future<void> _nacti({bool prvni = false}) async {
    if (!prvni) {
      // (Při prvním volání z initState je stav „načítám" už nastavený.)
      setState(() {
        _nacitam = true;
        _chybaNacteni = false;
      });
    }
    final vysledky = await Future.wait<Object?>(<Future<Object?>>[
      _sluzba.obnovZeServeru(),
      if (prvni) _subtypPera() else Future<Object?>.value(),
    ]);
    if (!mounted) return;
    final n = vysledky[0] as IobNastaveni?;
    final pero = vysledky[1] as String?;
    setState(() {
      _nacitam = false;
      if (n == null) {
        // ⛔ Bez čerstvých hodnot ze serveru se nedá nic měnit (neuložilo by
        // se) — obrazovka to řekne a nabídne „Zkusit znovu".
        _chybaNacteni = true;
        return;
      }
      _nastaveni = n;
      if (pero != null) _subtyp = pero;
      _prevezmiZeServeru();
    });
  }

  /// Nastaví volbu a posuvníky podle uložené hodnoty vybraného subtypu.
  void _prevezmiZeServeru() {
    final n = _nastaveni;
    if (n == null) return;
    final p = n.parametry[_subtyp]!;
    _dia = p['dia']!;
    _peak = p['peak']!;
    switch (n.polozka(_subtyp)?.predvolba) {
      case 'loop':
        _volba = IobVolba.loop;
      case 'aaps':
        _volba = IobVolba.aaps;
      case null:
        // Bez položky: shoda s předvolbou, jinak vlastní.
        _volba = _shodaSPredvolbou(n.parametry) ?? IobVolba.vlastni;
      default:
        _volba = IobVolba.vlastni;
    }
  }

  IobVolba? _shodaSPredvolbou(IobTabulka t) {
    if (iobTabulkySeShoduji(t, IobPredvolby.loop)) return IobVolba.loop;
    if (iobTabulkySeShoduji(t, IobPredvolby.aaps)) return IobVolba.aaps;
    return null;
  }

  bool get _prevzato => _nastaveni?.polozka(_subtyp)?.predvolba == 'prevzato';

  /// Kandidátní tabulka podle volby (to, co by se uložilo).
  IobTabulka get _kandidat {
    final n = _nastaveni!;
    switch (_volba) {
      case IobVolba.loop:
        return IobPredvolby.loop;
      case IobVolba.aaps:
        return IobPredvolby.aaps;
      case IobVolba.vlastni:
        return <String, Map<String, int>>{
          for (final e in n.parametry.entries)
            e.key: e.key == _subtyp
                ? <String, int>{'dia': _dia, 'peak': _peak}
                : e.value,
        };
    }
  }

  IobValidace get _validace {
    final k = _kandidat[_subtyp]!;
    return validujIobParametr(
      subtyp: _subtyp,
      diaMin: k['dia']!,
      peakMin: k['peak']!,
    );
  }

  bool get _jeZmena {
    final n = _nastaveni;
    if (n == null) return false;
    if (!iobTabulkySeShoduji(n.parametry, _kandidat)) return true;
    // Stejné hodnoty, jiná předvolba (např. „vlastní" = hodnoty Loopu) ⇒
    // uložit má smysl jen u předvoleb (zapíše se zdroj).
    final ulozena = n.polozka(_subtyp)?.predvolba;
    return switch (_volba) {
      IobVolba.loop => ulozena != 'loop',
      IobVolba.aaps => ulozena != 'aaps',
      IobVolba.vlastni => false,
    };
  }

  int get _peakMaxPosuvniku => _peakMaxPro(_dia);

  /// Nejvyšší vrchol pro posuvník: rozsah subtypu ∩ A5 (peak ≤ DIA/2 − 5).
  int _peakMaxPro(int dia) {
    final (_, hi) = IobMeze.peak(_subtyp);
    final a5 = IobMeze.peakMaxProDia(dia);
    final m = a5 < hi ? a5 : hi;
    return m - m % IobMeze.peakKrok;
  }

  void _zmenSubtyp(String s) {
    setState(() {
      _subtyp = s;
      _prevezmiZeServeru();
    });
  }

  void _zmenVolbu(IobVolba v) {
    setState(() {
      _volba = v;
      if (v == IobVolba.vlastni) {
        // Posuvníky začínají na tom, co je teď uložené.
        final p = _nastaveni!.parametry[_subtyp]!;
        _dia = p['dia']!;
        _peak = p['peak']!;
      }
    });
  }

  void _zmenDia(double v) {
    setState(() {
      _dia = (v / IobMeze.diaKrok).round() * IobMeze.diaKrok;
      final max = _peakMaxPosuvniku;
      if (_peak > max) _peak = max; // A5: vrchol se posune s dobou působení
    });
  }

  void _zmenPeak(double v) {
    setState(() {
      _peak = (v / IobMeze.peakKrok).round() * IobMeze.peakKrok;
    });
  }

  String get _jazyk => Localizations.localeOf(context).languageCode;

  String _priklad(IobTabulka t, int minut) => formatIobU(
        IobCalculator.prikladIob(
          subtyp: _subtyp,
          davkaU: 4,
          minutPo: minut,
          parametry: t,
        ),
        _jazyk,
      );

  String _popisHodnot(IobTabulka t) {
    final p = t[_subtyp]!;
    return '${formatDobyIob(p['dia']!)} / ${p['peak']} min';
  }

  Future<bool> _potvrd(IobTabulka po) async {
    final l10n = AppLocalizations.of(context)!;
    final pred = _nastaveni!.parametry;
    final nazev = kInsulinSubtypeShortLabel[_subtyp] ?? _subtyp;
    final zmeny = <String>[
      for (final s in kIobSubtypy)
        if (pred[s]!['dia'] != po[s]!['dia'] ||
            pred[s]!['peak'] != po[s]!['peak'])
          l10n.iobNastaveniDialogZmena(
            kInsulinSubtypeShortLabel[s] ?? s,
            '${formatDobyIob(pred[s]!['dia']!)} / ${pred[s]!['peak']} min',
            '${formatDobyIob(po[s]!['dia']!)} / ${po[s]!['peak']} min',
          ),
    ];
    final priklad = l10n.iobNastaveniDialogPriklad(
      _priklad(pred, 120),
      _priklad(po, 120),
      _priklad(pred, 180),
      _priklad(po, 180),
    );
    if (zmeny.isEmpty) {
      zmeny.add(
        l10n.iobNastaveniDialogZmena(
          nazev,
          _popisHodnot(pred),
          _popisHodnot(po),
        ),
      );
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('b7_iob_potvrzeni'),
        title: Text(l10n.iobNastaveniDialogTitulek),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final z in zmeny)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(z),
                ),
              const SizedBox(height: 8),
              Text('$nazev — $priklad'),
              const SizedBox(height: 8),
              Text(
                l10n.iobNastaveniDialogPlatnost,
                style: DT.font(fontSize: 12.5, color: context.gb.text3),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.iobNastaveniZrusit),
          ),
          FilledButton(
            key: const Key('b7_iob_potvrdit'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.iobNastaveniDialogPotvrdit),
          ),
        ],
      ),
    );
    return ok ?? false;
  }

  Future<void> _uloz({bool vychozi = false}) async {
    final l10n = AppLocalizations.of(context)!;
    final IobTabulka po = vychozi ? IobPredvolby.loop : _kandidat;
    if (!vychozi && !_validace.platne) return;
    if (!await _potvrd(po)) return;
    if (!mounted) return;

    final List<IobPolozkaUlozit> polozky;
    final String predvolba;
    if (vychozi) {
      // Server dosadí šablonu (výchozí = jako Loop) — hodnoty smí chybět.
      polozky = <IobPolozkaUlozit>[
        for (final s in kIobSubtypy) IobPolozkaUlozit(subtyp: s),
      ];
      predvolba = 'vychozi';
    } else if (_volba == IobVolba.vlastni) {
      polozky = <IobPolozkaUlozit>[
        IobPolozkaUlozit(subtyp: _subtyp, diaMin: _dia, peakMin: _peak),
      ];
      predvolba = 'vlastni';
    } else {
      polozky = <IobPolozkaUlozit>[
        for (final s in kIobSubtypy)
          IobPolozkaUlozit(
            subtyp: s,
            diaMin: po[s]!['dia'],
            peakMin: po[s]!['peak'],
          ),
      ];
      predvolba = _volba == IobVolba.loop ? 'loop' : 'aaps';
    }

    setState(() => _ukladam = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final n = await _sluzba.uloz(polozky: polozky, predvolba: predvolba);
      if (!mounted) return;
      setState(() {
        _nastaveni = n;
        _prevezmiZeServeru();
      });
      final varovani = n.varovani.map((v) => v.zprava).join('\n');
      messenger.showSnackBar(
        SnackBar(
          content: Text(
            varovani.isEmpty
                ? l10n.iobNastaveniUlozeno
                : '${l10n.iobNastaveniUlozeno}\n$varovani',
          ),
        ),
      );
    } on IobNastaveniOdmitnuto catch (e) {
      if (!mounted) return;
      await _ukazChybu(l10n.iobNastaveniOdmitnuto(e.zprava));
    } on DioException catch (e) {
      if (!mounted) return;
      final odpoved = e.response;
      await _ukazChybu(
        odpoved == null
            ? l10n.iobNastaveniOffline
            : l10n.iobNastaveniOdmitnuto('HTTP ${odpoved.statusCode}'),
      );
    } catch (e) {
      if (!mounted) return;
      await _ukazChybu(l10n.iobNastaveniOdmitnuto('$e'));
    } finally {
      if (mounted) setState(() => _ukladam = false);
    }
  }

  Future<void> _ukazChybu(String text) async {
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('b7_iob_chyba_ulozeni'),
        content: Text(text),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('OK'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.iobNastaveniTitulek, style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: SafeArea(child: _telo(l10n)),
    );
  }

  Widget _telo(AppLocalizations l10n) {
    if (_nacitam) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_chybaNacteni || _nastaveni == null) {
      return ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(l10n.iobNastaveniBfu, style: DT.font(color: context.gb.text, fontSize: 14)),
          const SizedBox(height: 16),
          Text(
            l10n.iobNastaveniChybaNacteni,
            key: const Key('b7_iob_chyba_nacteni'),
            style: DT.font(fontSize: 14, color: context.gb.warn),
          ),
          if (!IobCalculator.parametryNactene) ...[
            const SizedBox(height: 8),
            Text(
              l10n.iobParametryNenactene,
              style: DT.font(fontSize: 12.5, color: context.gb.warn),
            ),
          ],
          const SizedBox(height: 12),
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton.icon(
              onPressed: () => unawaited(_nacti()),
              icon: const Icon(Icons.refresh),
              label: Text(l10n.iobNastaveniZkusitZnovu),
            ),
          ),
        ],
      );
    }

    final n = _nastaveni!;
    final kandidat = _kandidat;
    final k = kandidat[_subtyp]!;
    final validace = _validace;
    final ted = n.parametry[_subtyp]!;
    final (peakLo, _) = IobMeze.peak(_subtyp);
    final peakMax = _peakMaxPro(k['dia']!);
    final vlastni = _volba == IobVolba.vlastni;
    final vlastniPopis =
        _prevzato ? l10n.iobNastaveniVolbaPrevzato : l10n.iobNastaveniVolbaVlastni;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
      children: [
        Text(l10n.iobNastaveniBfu, style: DT.font(color: context.gb.text, fontSize: 14)),
        const SizedBox(height: 16),
        // --- typ inzulinu ---
        Text(
          l10n.iobNastaveniTypInzulinu,
          style: DT.font(fontSize: 13, color: context.gb.text3),
        ),
        DropdownButton<String>(
          key: const Key('b7_iob_subtyp'),
          isExpanded: true,
          value: _subtyp,
          items: [
            for (final s in kIobSubtypy)
              DropdownMenuItem<String>(
                value: s,
                child: Text(kInsulinSubtypeShortLabel[s] ?? s),
              ),
          ],
          onChanged: _ukladam
              ? null
              : (s) {
                  if (s != null) _zmenSubtyp(s);
                },
        ),
        const SizedBox(height: 4),
        Text(
          l10n.iobNastaveniTed(formatDobyIob(ted['dia']!), '${ted['peak']}'),
          key: const Key('b7_iob_ted'),
          style: DT.font(fontSize: 13, color: context.gb.text3),
        ),
        // --- ⭐ B30.2 f1: 🔬 náběh z vlastních dat (jen zobrazení) ---
        if (_nabeh != null || _nabehChyba)
          IobNabehKarta(
            odhad: _nabeh?.pro(_subtyp),
            chyba: _nabehChyba,
          ),
        const SizedBox(height: 12),
        // --- volba ---
        RadioGroupIob(
          volba: _volba,
          povoleno: !_ukladam,
          popisy: <IobVolba, String>{
            IobVolba.loop: l10n.iobNastaveniVolbaLoop,
            IobVolba.aaps: l10n.iobNastaveniVolbaAaps,
            IobVolba.vlastni: vlastniPopis,
          },
          onZmena: _zmenVolbu,
        ),
        Text(
          vlastni
              ? l10n.iobNastaveniVlastniJenTento
              : l10n.iobNastaveniPredvolbaProVsechny,
          style: DT.font(fontSize: 12.5, color: context.gb.text3),
        ),
        const SizedBox(height: 12),
        // --- posuvníky ---
        Text(
          l10n.iobNastaveniDoba(formatDobyIob(k['dia']!)),
          key: const Key('b7_iob_doba'),
          style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
        ),
        Slider(
          key: const Key('b7_iob_dia_slider'),
          min: IobMeze.diaMin.toDouble(),
          max: IobMeze.diaMax.toDouble(),
          divisions: (IobMeze.diaMax - IobMeze.diaMin) ~/ IobMeze.diaKrok,
          value: k['dia']!
              .clamp(IobMeze.diaMin, IobMeze.diaMax)
              .toDouble(),
          label: formatDobyIob(k['dia']!),
          onChanged: vlastni && !_ukladam ? _zmenDia : null,
        ),
        Text(
          l10n.iobNastaveniVrchol('${k['peak']}'),
          key: const Key('b7_iob_vrchol'),
          style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
        ),
        if (peakMax > peakLo)
          Slider(
            key: const Key('b7_iob_peak_slider'),
            min: peakLo.toDouble(),
            max: peakMax.toDouble(),
            divisions: (peakMax - peakLo) ~/ IobMeze.peakKrok,
            value: k['peak']!.clamp(peakLo, peakMax).toDouble(),
            label: '${k['peak']} min',
            onChanged: vlastni && !_ukladam ? _zmenPeak : null,
          ),
        // --- chyby validace (1:1 se serverem) ---
        for (final kod in validace.chyby)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              textChybyIob(l10n, kod, subtyp: _subtyp, diaMin: k['dia']!),
              style: DT.font(fontSize: 13, color: context.gb.bad),
            ),
          ),
        // --- žluté varování pod 5 h ---
        if (validace.varovani.contains('dia_pod_5h'))
          Container(
            key: const Key('b7_iob_varovani_pod_5h'),
            margin: const EdgeInsets.only(top: 8),
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: SemanticColors.iobVarovaniJantarPodklad,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: SemanticColors.iobVarovaniJantar),
            ),
            child: Text(
              l10n.iobNastaveniVarovaniPod5h,
              style: DT.font(color: context.gb.text, fontSize: 13),
            ),
          ),
        const SizedBox(height: 12),
        // --- živý příklad (stejná funkce jako výpočet dávky) ---
        if (validace.platne)
          Text(
            l10n.iobNastaveniPriklad(
              _priklad(kandidat, 120),
              _priklad(kandidat, 180),
            ),
            key: const Key('b7_iob_priklad'),
            style: DT.font(color: context.gb.text, fontSize: 14),
          ),
        const SizedBox(height: 20),
        FilledButton(
          key: const Key('b7_iob_ulozit'),
          onPressed: !_ukladam && _jeZmena && validace.platne
              ? () => unawaited(_uloz())
              : null,
          child: _ukladam
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : Text(l10n.iobNastaveniUlozit),
        ),
        if (!_jeZmena)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              l10n.iobNastaveniBezZmeny,
              textAlign: TextAlign.center,
              style: DT.font(fontSize: 12, color: context.gb.text3),
            ),
          ),
        const SizedBox(height: 8),
        OutlinedButton(
          key: const Key('b7_iob_vratit_vychozi'),
          onPressed: _ukladam ? null : () => unawaited(_uloz(vychozi: true)),
          child: Text(l10n.iobNastaveniVratitVychozi),
        ),
      ],
    );
  }
}

/// Tři volby (předvolby + vlastní). Záměrně `ListTile` + ikona místo
/// `RadioListTile` — stejný důvod jako `sensor_session_card.dart` (API
/// rádií se mezi verzemi Flutteru mění, ať build nestojí na deprecacích).
class RadioGroupIob extends StatelessWidget {
  const RadioGroupIob({
    super.key,
    required this.volba,
    required this.povoleno,
    required this.popisy,
    required this.onZmena,
  });

  final IobVolba volba;
  final bool povoleno;
  final Map<IobVolba, String> popisy;
  final ValueChanged<IobVolba> onZmena;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        for (final v in IobVolba.values)
          ListTile(
            key: Key('b7_iob_volba_${v.name}'),
            contentPadding: EdgeInsets.zero,
            dense: true,
            enabled: povoleno,
            leading: Icon(
              volba == v
                  ? Icons.radio_button_checked
                  : Icons.radio_button_unchecked,
              color: volba == v ? context.gb.copper.accent : null,
            ),
            title: Text(popisy[v]!),
            onTap: povoleno ? () => onZmena(v) : null,
          ),
      ],
    );
  }
}
