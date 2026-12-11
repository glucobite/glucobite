import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/garmin_token_service.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// M144: Garmin Connect IQ Settings — 365-day device token management.
class GarminCIQSettingsPage extends StatefulWidget {
  const GarminCIQSettingsPage({super.key});

  @override
  State<GarminCIQSettingsPage> createState() => _GarminCIQSettingsPageState();
}

class _GarminCIQSettingsPageState extends State<GarminCIQSettingsPage> {
  final _tokenService = GetIt.instance<GarminTokenService>();
  bool _isGenerating = false;
  String? _token;
  DateTime? _expiry;
  int? _daysLeft;

  @override
  void initState() {
    super.initState();
    _loadState();
  }

  Future<void> _loadState() async {
    final token = await _tokenService.getToken();
    final expiry = await _tokenService.getExpiry();
    final days = await _tokenService.getDaysUntilExpiry();
    if (mounted) {
      setState(() {
        _token = token;
        _expiry = expiry;
        _daysLeft = days;
      });
    }
  }

  Future<void> _generate() async {
    setState(() => _isGenerating = true);
    try {
      final token = await _tokenService.generateNewToken();
      if (token != null && mounted) {
        await _loadState();
        _showSuccessDialog(token);
      } else if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Chyba generovani tokenu')),
        );
      }
    } finally {
      if (mounted) setState(() => _isGenerating = false);
    }
  }

  void _showSuccessDialog(String token) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Token vygenerovan'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Zkopiruj token a vloz do GlucoBiteWidgetApp.mc.\n'
              'Platnost: 365 dni.',
              style: TextStyle(fontSize: 13),
            ),
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                color: Theme.of(ctx).colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(children: [
                Expanded(
                  child: SelectableText(
                    token,
                    style: const TextStyle(fontFamily: 'monospace', fontSize: 9),
                    maxLines: 4,
                  ),
                ),
                IconButton(
                  icon: const Icon(Icons.copy, size: 18),
                  onPressed: () {
                    Clipboard.setData(ClipboardData(text: token));
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('Token zkopirovan!')),
                    );
                  },
                ),
              ],),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Zavrit'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    // Status color + text
    final Color statusColor;
    final IconData statusIcon;
    final String statusText;

    if (_token == null) {
      statusColor = context.gb.text3;
      statusIcon = Icons.watch_off;
      statusText = 'Zadny token — vygeneruj novy';
    } else if (_daysLeft != null && _daysLeft! <= 0) {
      statusColor = context.gb.bad;
      statusIcon = Icons.error;
      statusText = 'Token EXPIROVAL!';
    } else if (_daysLeft != null && _daysLeft! <= 30) {
      statusColor = context.gb.warn;
      statusIcon = Icons.warning;
      statusText = 'Expiruje za $_daysLeft dni';
    } else {
      statusColor = context.gb.good;
      statusIcon = Icons.check_circle;
      statusText = 'Platny jeste $_daysLeft dni';
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Garmin Connect IQ')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Status card
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(children: [
                      Icon(statusIcon, color: statusColor, size: 24),
                      const SizedBox(width: 8),
                      Text('Stav tokenu',
                          style: theme.textTheme.titleSmall,),
                    ],),
                    const SizedBox(height: 8),
                    Text(statusText,
                        style: TextStyle(color: statusColor, fontSize: 13),),
                    if (_expiry != null) ...[
                      const SizedBox(height: 4),
                      Text(
                        'Expiruje: ${_expiry.toString().substring(0, 10)}',
                        style: theme.textTheme.bodySmall,
                      ),
                    ],
                    if (_token != null) ...[
                      const SizedBox(height: 8),
                      Row(children: [
                        Expanded(
                          child: Text(
                            '${_token!.substring(0, _token!.length.clamp(0, 20))}...',
                            style: const TextStyle(
                                fontFamily: 'monospace', fontSize: 10,),
                          ),
                        ),
                        TextButton.icon(
                          onPressed: () {
                            Clipboard.setData(ClipboardData(text: _token!));
                            ScaffoldMessenger.of(context).showSnackBar(
                              const SnackBar(
                                  content: Text('Token zkopirovan!'),),
                            );
                          },
                          icon: const Icon(Icons.copy, size: 14),
                          label: const Text('Kopirovat', style: TextStyle(fontSize: 11)),
                        ),
                      ],),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),

            // Generate button
            FilledButton.icon(
              onPressed: _isGenerating ? null : _generate,
              icon: _isGenerating
                  ? SizedBox(
                      width: 16, height: 16,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: context.gb.text2,),)
                  : const Icon(Icons.vpn_key),
              label: Text(_isGenerating
                  ? 'Generuji...'
                  : _token == null
                      ? 'Vygenerovat token'
                      : 'Vygenerovat novy token',),
            ),
            const SizedBox(height: 8),

            // Auto-renewal info
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Row(children: [
                  Icon(Icons.autorenew, color: context.gb.good, size: 18),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Token se automaticky obnovi 30 dni pred expiraci. '
                      'Dostanes notifikaci s novym tokenem.',
                      style: theme.textTheme.bodySmall,
                    ),
                  ),
                ],),
              ),
            ),
            const SizedBox(height: 16),

            // Instructions
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Jak nastavit widget:', style: theme.textTheme.titleSmall),
                    const SizedBox(height: 8),
                    _step('1', 'Klikněte na "Vygenerovat token"'),
                    _step('2', 'Zkopirujte token (tlacitko Kopirovat)'),
                    _step('3', 'Na PC otevrete GlucoBiteWidgetApp.mc'),
                    _step('4', 'Vloz token: Application.Storage.setValue("jwt_token", "TOKEN")'),
                    _step('5', 'Zkompilujte widget a nahrajte na hodinky'),
                    const SizedBox(height: 8),
                    Text(
                      'Token plati 365 dni. Auto-obnova 30 dni predem.',
                      style: theme.textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _step(String num, String text) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            CircleAvatar(
              radius: 10,
              backgroundColor: Theme.of(context).colorScheme.primary,
              child: Text(num,
                  style: TextStyle(
                      fontSize: 10,
                      color: Theme.of(context).colorScheme.onPrimary,
                      fontWeight: FontWeight.bold,),),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(text, style: const TextStyle(fontSize: 12, height: 1.4)),
            ),
          ],
        ),
      );
}
