import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_cubit.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/chatgpt_logo.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

// ════════════════════════════════════════════════════════════════════════
// 🤖 U5-7 (12. 10. 2026): Nastavení → „ChatGPT" (Sign in with ChatGPT).
//
// Rozhodnutí majitele 11. 10. 2026: asistent ve výchozím stavu ZAPNUTÝ
// (žádný přepínač), přihlášení / odhlášení jen tady, tlačítko podle pravidel
// OpenAI („Continue with ChatGPT" anglicky + oficiální logo), vysvětlení
// česky pod ním.
// ⛔ Žádný stav tu nenese token. ⛔ Alarmů ani výpočtu dávky se netýká.
// ════════════════════════════════════════════════════════════════════════

/// Otevře odkaz mimo appku (testy podvrhnou).
typedef OtevritOdkaz = Future<bool> Function(Uri url);

Future<bool> _otevritVychozi(Uri url) =>
    launchUrl(url, mode: LaunchMode.externalApplication);

/// „Spravovat využití" — ChatGPT → Nastavení → Využití.
Future<void> otevritSpravovatVyuziti([OtevritOdkaz? otevrit]) async {
  try {
    await (otevrit ?? _otevritVychozi)(
      Uri.parse(AsistentKonstanty.spravovatVyuzitiUrl),
    );
  } catch (_) {
    // Bez prohlížeče nic dalšího neumíme; odkaz je i v textu uvítání.
  }
}

/// DK11: věta „proč" pro každý [SiwcDuvod] (switch je úplný ⇒ nová hodnota
/// výčtu bez textu se nezkompiluje).
String textSiwcDuvodu(AppLocalizations l10n, SiwcDuvod d) => switch (d) {
      SiwcDuvod.zrusenoVChatGpt => l10n.u5SiwcZrusenoVChatGpt,
      SiwcDuvod.zrusenoVAplikaci => l10n.u5SiwcZrusenoVAplikaci,
      SiwcDuvod.casovyLimit => l10n.u5SiwcCasovyLimit,
      SiwcDuvod.prohlizecNejde => l10n.u5SiwcProhlizecNejde,
      SiwcDuvod.posluchacNejde => l10n.u5SiwcPosluchacNejde,
      SiwcDuvod.chybiKod => l10n.u5SiwcChybiKod,
      SiwcDuvod.chybiClientId => l10n.u5SiwcChybiClientId,
      SiwcDuvod.jinyClientId => l10n.u5SiwcJinyClientId,
      SiwcDuvod.chybaOpenAi => l10n.u5SiwcChybaOpenAi,
      SiwcDuvod.vymenaKoduOdmitnuta => l10n.u5SiwcVymenaKoduOdmitnuta,
      SiwcDuvod.sit => l10n.u5SiwcSit,
      SiwcDuvod.serverOpenAi => l10n.u5SiwcServerOpenAi,
      SiwcDuvod.neplatnyIdToken => l10n.u5SiwcNeplatnyIdToken,
      SiwcDuvod.jinyUcet => l10n.u5SiwcJinyUcet,
      SiwcDuvod.relaceVyprsela => l10n.u5SiwcRelaceVyprsela,
      SiwcDuvod.chybaKonfigurace => l10n.u5SiwcChybaKonfigurace,
      SiwcDuvod.ulozisteNecitelne => l10n.u5SiwcUlozisteNecitelne,
      SiwcDuvod.neprihlaseno => l10n.u5SiwcNeprihlaseno,
      SiwcDuvod.chybiOpravneni => l10n.u5SiwcChybiOpravneni,
      SiwcDuvod.neocekavanaOdpoved => l10n.u5SiwcNeocekavanaOdpoved,
    };

bool _uvitaniBezi = false;

/// Uvítací okno (✅ pravidla SIWC): jen JEDNOU — po prvním přihlášení
/// s čerpáním plánu. Stav `uvitaniZobrazeno` je v profilu účtu (U5-6).
/// Vrací `true`, když se okno ukázalo.
Future<bool> ukazatUvitaniJednou(
  BuildContext context,
  SiwcSluzba sluzba, {
  OtevritOdkaz? otevrit,
}) async {
  if (_uvitaniBezi) return false;
  _uvitaniBezi = true;
  try {
    final SiwcNastaveniAsistenta? n;
    try {
      n = await sluzba.nastaveniAsistenta();
    } catch (_) {
      return false;
    }
    if (n == null || n.uvitaniZobrazeno || !context.mounted) return false;
    final l10n = AppLocalizations.of(context)!;
    await showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => AlertDialog(
        key: const Key('u5_uvitani'),
        icon: ChatGptLogo(
          color: Theme.of(ctx).colorScheme.onSurface,
          size: 32,
        ),
        title: Text(l10n.u5WelcomeTitle),
        content: Text(l10n.u5WelcomeBody),
        actions: [
          TextButton(
            key: const Key('u5_uvitani_vyuziti'),
            onPressed: () => unawaited(otevritSpravovatVyuziti(otevrit)),
            child: Text(l10n.u5ManageUsage),
          ),
          FilledButton(
            key: const Key('u5_uvitani_ok'),
            onPressed: () => Navigator.pop(ctx),
            child: Text(l10n.u5WelcomeOk),
          ),
        ],
      ),
    );
    try {
      await sluzba.ulozitNastaveniAsistenta(uvitaniZobrazeno: true);
    } catch (_) {
      // Neuloženo ⇒ okno se ukáže příště znovu (lepší než nikdy).
    }
    return true;
  } finally {
    _uvitaniBezi = false;
  }
}

/// Oficiální tlačítko „Continue with ChatGPT" (pravidla OpenAI: text se
/// nepřekládá, logo beze změny, jen schválené barvy — černé tlačítko s bílým
/// logem nebo bílé s černým).
/// ⭐ Barvy jsou dané pravidly OpenAI (ne téma appky): na tmavém tématu bílé
/// tlačítko, na světlém černé — vždy s kontrastem k pozadí.
class ContinueWithChatGptButton extends StatelessWidget {
  const ContinueWithChatGptButton({super.key, required this.onPressed});

  final VoidCallback? onPressed;

  static const Color _cerna = SemanticColors.chatGptCerna;
  static const Color _bila = SemanticColors.chatGptBila;

  @override
  Widget build(BuildContext context) {
    final tmave = Theme.of(context).brightness == Brightness.dark;
    final pozadi = tmave ? _bila : _cerna;
    final popredi = tmave ? _cerna : _bila;
    return SizedBox(
      height: 48,
      width: double.infinity,
      child: FilledButton(
        key: const Key('u5_continue_with_chatgpt'),
        onPressed: onPressed,
        style: FilledButton.styleFrom(
          backgroundColor: pozadi,
          foregroundColor: popredi,
          shape: const StadiumBorder(),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            ChatGptLogo(key: const Key('u5_chatgpt_logo'), color: popredi),
            const SizedBox(width: 10),
            Text(
              AppLocalizations.of(context)!.u5ContinueWithChatgpt,
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
            ),
          ],
        ),
      ),
    );
  }
}

/// Sekce „🤖 ChatGPT" v Nastavení.
class ChatGptSekce extends StatefulWidget {
  const ChatGptSekce({super.key, this.sluzba, this.otevritOdkaz});

  /// Testy: náhrada služby (výchozí GetIt).
  final SiwcSluzba? sluzba;
  final OtevritOdkaz? otevritOdkaz;

  @override
  State<ChatGptSekce> createState() => _ChatGptSekceState();
}

class _ChatGptSekceState extends State<ChatGptSekce> {
  late final SiwcSluzba _sluzba = widget.sluzba ?? getIt<SiwcSluzba>();
  late final SiwcCubit _cubit = SiwcCubit(_sluzba);

  @override
  void initState() {
    super.initState();
    unawaited(_cubit.nacist());
  }

  @override
  void dispose() {
    unawaited(_cubit.close());
    super.dispose();
  }

  Future<void> _odhlasit() async {
    final l10n = AppLocalizations.of(context)!;
    final messenger = ScaffoldMessenger.maybeOf(context);
    await _cubit.odhlasit();
    final potvrzeno = _cubit.posledniOdhlaseni?.odvolaniPotvrzeno ?? false;
    messenger?.showSnackBar(
      SnackBar(
        content: Text(
          potvrzeno ? l10n.u5SignOutDone : l10n.u5RevokeNotConfirmed,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return BlocConsumer<SiwcCubit, SiwcStav>(
      bloc: _cubit,
      listenWhen: (p, c) => p is SiwcPrihlasuje && c is SiwcPrihlaseno,
      listener: (context, stav) {
        if (stav is SiwcPrihlaseno && stav.asistentPovolen) {
          unawaited(
            ukazatUvitaniJednou(context, _sluzba, otevrit: widget.otevritOdkaz),
          );
        }
      },
      builder: (context, stav) => Column(
        key: const Key('u5_nastaveni_sekce'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 24, 16, 8),
            child: Text(
              l10n.u5SettingsSectionTitle.toUpperCase(),
              style: DT.font(
                fontSize: 12,
                fontWeight: FontWeight.w700,
                color: AccentPalette.of(context).accent,
                letterSpacing: 1.2,
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: switch (stav) {
                SiwcPrihlasuje() => _prihlasuje(l10n),
                SiwcPrihlaseno() => _prihlaseno(l10n, stav),
                SiwcNeprihlaseno(:final duvod, :final kod) =>
                  _neprihlaseno(l10n, duvod, kod),
                SiwcChybaStav(:final duvod, :final kod) =>
                  _neprihlaseno(l10n, duvod, kod),
              },
            ),
          ),
        ],
      ),
    );
  }

  List<Widget> _prihlasuje(AppLocalizations l10n) => [
        Row(
          key: const Key('u5_prihlasuje'),
          children: [
            const SizedBox.square(
              dimension: 18,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 12),
            Expanded(child: Text(l10n.u5SignInWaiting)),
          ],
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          key: const Key('u5_prihlaseni_zrusit'),
          onPressed: () => unawaited(_cubit.zrusit()),
          child: Text(l10n.u5SignInCancelButton),
        ),
      ];

  List<Widget> _prihlaseno(AppLocalizations l10n, SiwcPrihlaseno s) {
    final email = s.email;
    final plan = s.plan;
    return [
      Row(
        children: [
          ChatGptLogo(color: Theme.of(context).colorScheme.onSurface),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  email == null || email.isEmpty
                      ? l10n.u5SignedInNoEmail
                      : l10n.u5SignedInAs(email),
                  key: const Key('u5_prihlasen_email'),
                  style: DT.font(color: context.gb.text, fontSize: 14.5, fontWeight: FontWeight.w600),
                ),
                if (plan != null && plan.isNotEmpty)
                  Text(
                    l10n.u5PlanLabel(plan),
                    key: const Key('u5_prihlasen_plan'),
                    style: DT.font(fontSize: 13, color: context.gb.text2),
                  ),
                Text(
                  l10n.u5UsingChatgptPlan,
                  style: DT.font(fontSize: 13, color: context.gb.text2),
                ),
              ],
            ),
          ),
        ],
      ),
      if (!s.asistentPovolen) ...[
        const SizedBox(height: 8),
        Text(
          textSiwcDuvodu(l10n, SiwcDuvod.chybiOpravneni),
          key: const Key('u5_chybi_opravneni'),
          style: DT.font(fontSize: 13, color: context.gb.warn),
        ),
        const SizedBox(height: 8),
        ContinueWithChatGptButton(
          onPressed: () => unawaited(_cubit.prihlasit()),
        ),
      ],
      const SizedBox(height: 8),
      Text(l10n.u5EstimateWarning, style: DT.font(color: context.gb.text, fontSize: 12.5)),
      const SizedBox(height: 4),
      Row(
        children: [
          TextButton(
            key: const Key('u5_spravovat_vyuziti'),
            onPressed: () =>
                unawaited(otevritSpravovatVyuziti(widget.otevritOdkaz)),
            child: Text(l10n.u5ManageUsage),
          ),
          const Spacer(),
          OutlinedButton(
            key: const Key('u5_odhlasit'),
            onPressed: () => unawaited(_odhlasit()),
            child: Text(l10n.u5SignOut),
          ),
        ],
      ),
    ];
  }

  List<Widget> _neprihlaseno(
    AppLocalizations l10n,
    SiwcDuvod? duvod,
    String? kod,
  ) =>
      [
        if (duvod != null) ...[
          Text(
            textSiwcDuvodu(l10n, duvod),
            key: const Key('u5_siwc_duvod'),
            style: DT.font(fontSize: 13, color: context.gb.warn),
          ),
          if (kod != null)
            Text(
              l10n.u5ErrorCode(kod),
              style: DT.font(fontSize: 11.5, color: context.gb.text3),
            ),
          if (duvod == SiwcDuvod.jinyUcet)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                key: const Key('u5_zapomenout_ucet'),
                onPressed: () => unawaited(_cubit.zapomenout()),
                child: Text(l10n.u5ForgetAccount),
              ),
            ),
          const SizedBox(height: 8),
        ],
        ContinueWithChatGptButton(
          onPressed: () => unawaited(_cubit.prihlasit()),
        ),
        const SizedBox(height: 10),
        Text(
          l10n.u5SettingsExplain,
          key: const Key('u5_vysvetleni'),
          style: DT.font(fontSize: 13, color: context.gb.text2),
        ),
        const SizedBox(height: 6),
        Text(l10n.u5EstimateWarning, style: DT.font(color: context.gb.text, fontSize: 12.5)),
      ];
}

/// Samostatná stránka jen se sekcí ChatGPT (odkaz „Přihlásit v Nastavení"
/// z Asistenta — stejná sekce jako v Nastavení, bez přechodu přes celé
/// Nastavení a bez míchání `Navigator.push` s go_routerem).
class ChatGptNastaveniPage extends StatelessWidget {
  const ChatGptNastaveniPage({super.key, this.sluzba, this.otevritOdkaz});

  final SiwcSluzba? sluzba;
  final OtevritOdkaz? otevritOdkaz;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.settingsTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.only(bottom: 24),
          children: [
            ChatGptSekce(sluzba: sluzba, otevritOdkaz: otevritOdkaz),
          ],
        ),
      ),
    );
  }
}
