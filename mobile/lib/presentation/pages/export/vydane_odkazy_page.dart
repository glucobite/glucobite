/// 🔗 Obrazovka „Vydané odkazy" — co jsem rozdal a co s tím můžu udělat.
///
/// 🔴 Do 19. 9. 2026 appka slibovala *„zneplatnit v seznamu vydaných
/// odkazů"* a ⛔ žádný takový seznam neměla. Tohle je ten seznam.
///
/// ⭐ Ukazuje i **mrtvé** odkazy (vypršelé, zneplatněné). ⛔ Nefiltruje se —
/// *„komu jsem co poslal"* je otázka na **historii**, ⛔ ne na aktuální stav.
library;

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/repositories/vydane_odkazy_repository.dart';

class VydaneOdkazyPage extends StatefulWidget {
  const VydaneOdkazyPage({super.key});

  @override
  State<VydaneOdkazyPage> createState() => _VydaneOdkazyPageState();
}

class _VydaneOdkazyPageState extends State<VydaneOdkazyPage> {
  late final VydaneOdkazyRepository _repo =
      VydaneOdkazyRepository.zApiClienta(GetIt.instance<ApiClient>());

  bool _nacitam = true;
  String? _chyba;
  List<VydanyOdkaz> _odkazy = const [];
  final Set<int> _pracuji = <int>{};

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  Future<void> _nacti() async {
    setState(() {
      _nacitam = true;
      _chyba = null;
    });
    try {
      final data = await _repo.nacti();
      if (!mounted) return;
      setState(() {
        _odkazy = data;
        _nacitam = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        // ⭐ Hláška ze serveru, ⛔ ne `DioException`.
        _chyba = describeApiError(
          e,
          fallback: 'Seznam se nepodařilo načíst. Zkontrolujte připojení.',
        );
        _nacitam = false;
      });
    }
  }

  /// ⚠️ Zneplatnění je **nevratné** ⇒ ptáme se předem a říkáme dopad.
  Future<void> _zneplatni(VydanyOdkaz o) async {
    final potvrzeno = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('odkaz_zneplatnit_dialog'),
        title: const Text('Zneplatnit odkaz?'),
        content: const Text(
          'Odkaz okamžitě přestane fungovat. Kdo ho má — třeba lékař — '
          'uvidí po klepnutí jen chybu.\n\n'
          'Zpět to vzít NEJDE. Nový odkaz ale můžete kdykoli vytvořit.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Nechat platný'),
          ),
          TextButton(
            key: const Key('odkaz_zneplatnit_potvrdit'),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Zneplatnit'),
          ),
        ],
      ),
    );
    if (potvrzeno != true || !mounted) return;

    setState(() => _pracuji.add(o.id));
    try {
      await _repo.zneplatni(o.id);
      if (!mounted) return;
      // ⭐ Stav si ⛔ nedomýšlíme — načteme ho ze serveru znovu.
      // ⭐⭐ *Optimistické „hotovo" je tvrzení; načtení je fakt.*
      await _nacti();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Odkaz byl zneplatněn.')),
        );
      }
    } catch (e) {
      if (!mounted) return;
      // 🔴 ⛔ Tiché selhání by bylo nejhorší: uživatel by si myslel, že
      // odkaz zrušil, a ⛔ on by dál svítil ven.
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(describeApiError(
            e,
            fallback: 'Odkaz se NEPODAŘILO zneplatnit — platí dál. '
                'Zkuste to prosím znovu.',
          ),),
        ),
      );
    } finally {
      if (mounted) setState(() => _pracuji.remove(o.id));
    }
  }

  static String _datum(DateTime? d) {
    if (d == null) return '—';
    final dd = d.day.toString().padLeft(2, '0');
    final mm = d.month.toString().padLeft(2, '0');
    final hh = d.hour.toString().padLeft(2, '0');
    final mi = d.minute.toString().padLeft(2, '0');
    return '$dd.$mm.${d.year} $hh:$mi';
  }

  /// ⏱️ Kolik zbývá. ❔ Bez data se ⛔ nic nevymýšlí.
  static String _zbyva(VydanyOdkaz o) {
    final z = o.zbyva;
    if (z == null) return 'zbývá ❔ neznámo';
    final h = z.inHours;
    if (h >= 48) return 'zbývá ${z.inDays} dní';
    if (h >= 1) return 'zbývá $h h';
    return 'zbývá ${z.inMinutes} min';
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Vydané odkazy')),
      body: RefreshIndicator(onRefresh: _nacti, child: _telo()),
    );
  }

  Widget _telo() {
    if (_nacitam) return const Center(child: CircularProgressIndicator());
    if (_chyba != null) {
      return ListView(children: [
        const SizedBox(height: 120),
        Center(child: Text(_chyba!, textAlign: TextAlign.center)),
        const SizedBox(height: 12),
        Center(
          child: OutlinedButton(
            onPressed: _nacti,
            child: const Text('Zkusit znovu'),
          ),
        ),
      ],);
    }
    final theme = Theme.of(context);
    if (_odkazy.isEmpty) {
      // ⭐ Prázdno je VÝSLEDEK, ⛔ ne porucha — a řekne se to normálně.
      return ListView(children: [
        const SizedBox(height: 100),
        Icon(Icons.link_off, size: 48, color: theme.hintColor),
        const SizedBox(height: 12),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 32),
          child: Text(
            'Zatím jste nevydali žádný odkaz na zprávu.\n\n'
            'Odkaz vznikne, když v Exportu klepnete na '
            '„Rozumím, vytvořit odkaz".',
            textAlign: TextAlign.center,
            style: theme.textTheme.bodyMedium?.copyWith(color: theme.hintColor),
          ),
        ),
      ],);
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 32),
      itemCount: _odkazy.length,
      itemBuilder: (_, i) => _karta(theme, _odkazy[i]),
    );
  }

  Widget _karta(ThemeData theme, VydanyOdkaz o) {
    final (ikona, popis, barva) = switch (o.stav) {
      StavOdkazu.aktivni => (Icons.link, 'Platný — ${_zbyva(o)}', SemanticColors.odkazPlatny),
      StavOdkazu.vyprsel => (Icons.link_off, 'Vypršel', theme.hintColor),
      StavOdkazu.zneplatnen =>
        (Icons.block, 'Zneplatněno ${_datum(o.revokedAt)}', theme.hintColor),
      // ❔ Novější server, starší appka. ⛔ Netvrdíme „platný".
      StavOdkazu.neznamy => (Icons.help_outline, '❔ Stav neznámý', SemanticColors.odkazStavNeznamy),
    };
    final zaneprazdnen = _pracuji.contains(o.id);

    return Card(
      key: Key('odkaz_${o.id}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              Icon(ikona, color: barva, size: 20),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Zpráva za ${o.periodDays} dní',
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
              ),
            ],),
            const SizedBox(height: 6),
            Text(popis, style: theme.textTheme.bodySmall?.copyWith(color: barva)),
            Text('Vytvořeno ${_datum(o.createdAt)}',
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: theme.hintColor),),
            Text('Platí do ${_datum(o.expiresAt)}',
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: theme.hintColor),),
            // ⭐ 0 otevření je VÝSLEDEK — řekne se to, ⛔ nevynechá.
            Text(
              o.accessCount == 0
                  ? 'Zatím nikdo neotevřel'
                  : 'Otevřeno ${o.accessCount}× '
                      '(naposledy ${_datum(o.lastAccessedAt)})',
              style: theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
            ),
            if (o.excludedSources.isNotEmpty)
              Text('Vynecháno: ${o.excludedSources.join(", ")}',
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.hintColor),),
            // ⚠️ ⛔ Nezamlčet, že odkaz nemáme. Server ho dodat ⛔ NEUMÍ —
            // drží jen jeho otisk. ⭐ Zneplatnit ho ale jde pořád.
            if (o.url == null && o.stav == StavOdkazu.aktivni) ...[
              const SizedBox(height: 6),
              Text(
                '⚠️ Samotný odkaz z tohohle telefonu nemáme (vznikl jinde '
                'nebo po přeinstalování). Zneplatnit ho můžete i tak.',
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: theme.colorScheme.error),
              ),
            ],
            const SizedBox(height: 8),
            Row(mainAxisAlignment: MainAxisAlignment.end, children: [
              if (o.jdeSdilet)
                TextButton.icon(
                  key: Key('odkaz_sdilet_${o.id}'),
                  onPressed: zaneprazdnen
                      ? null
                      : () => Share.share('GlucoBite Report:\n${o.url}',
                          subject: 'CGM Report',),
                  icon: const Icon(Icons.share, size: 18),
                  label: const Text('Sdílet'),
                ),
              if (o.jdeZneplatnit)
                TextButton.icon(
                  key: Key('odkaz_zneplatnit_${o.id}'),
                  onPressed: zaneprazdnen ? null : () => _zneplatni(o),
                  icon: const Icon(Icons.block, size: 18),
                  label: const Text('Zneplatnit'),
                  style: TextButton.styleFrom(
                      foregroundColor: theme.colorScheme.error,),
                ),
            ],),
          ],
        ),
      ),
    );
  }
}
