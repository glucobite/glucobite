/// ⚠️ „Aplikace neběží celá" — ⭐ oznámení o STAVU, ⛔ ne připomínka.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔴 PROČ TOHLE EXISTUJE VEDLE STROPU „3× A DOST" (19. 9. 2026)
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Majitel: *„je potřeba aby nějaký dialog vyskočil i po těch 10 dnech a
/// informoval ve smyslu → hele nemáte všechny souhlasy → mrkněte do
/// Nastavení → Souhlasy → a rovnou tam dát i proklik. Jde mi o to, aby se
/// člověk dozvěděl, že jeho appka není úplně funkční kompletně."*
///
/// ⭐⭐ **PŘIPOMÍNKA JE TLAK. OZNÁMENÍ O STAVU JE INFORMACE.**
///
/// `ReconsentService.maxPromptsPerVersion = 3` chrání před **nátlakem**
/// *před* lhůtou: donekonečna opakovaná výzva k souhlasu není „svobodně
/// udělený" souhlas (GDPR čl. 7) ⇒ takový souhlas může být **neplatný**,
/// tedy horší než žádný.
///
/// ⛔ Ale jakmile se něco **opravdu zastavilo**, už to ⛔ NENÍ výzva —
/// je to **fakt o tom, v jakém stavu appka je**. A zamlčet člověku, že mu
/// část appky nefunguje, je ⛔ horší než ho jednou vyrušit.
/// ⇒ Strop „3×" se na tohle ⛔ **nevztahuje**.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⭐ ROZDĚLENÍ PRÁCE: VYRUŠIT JEDNOU, INFORMOVAT POŘÁD
/// ═══════════════════════════════════════════════════════════════════════════
///
/// | | |
/// |---|---|
/// | **dialog** | ⭐ **jednou** po zastavení (per verze znění) — s proklikem |
/// | **pásek** | ⭐ **trvale**, dokud se souhlas nepotvrdí — ⛔ nevyrušuje |
///
/// 🪤 Dialog při každém spuštění by se člověk naučil **odklikávat naslepo**
/// — a tím by přestal informovat. Trvalý pásek na obrazovce ⛔ není nátlak,
/// ⭐ je to pravda, která tam prostě je.
library;

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// 🔑 Značka „dialog už jsme pro tuhle verzi ukázali".
///
/// ⚠️ Klíčuje se **verzí znění**, ⛔ ne datem: když vyjde nové znění a člověk
/// se zase nepotvrdí, ⭐ má se dozvědět znovu. ⛔ Ale u **téhož** znění
/// ⛔ jen jednou.
String kliceDialoguProVerzi(int verze) => 'appka_necela_dialog_v$verze';

/// Ukáže dialog — ⭐ **jen jednou pro danou verzi znění**.
///
/// Vrací `true`, když se dialog opravdu ukázal.
///
/// ⛔ Fail-open: když prefs nejdou přečíst, dialog se ⭐ **ukáže**.
/// 🪤 Pozor, tohle je obráceně než jinde v appce — a schválně: horší než
/// vyrušit dvakrát je ⛔ **neříct to vůbec**.
Future<bool> ukazJednouDialogONecelosti({
  required BuildContext context,
  required List<ConsentStoppedPurpose> zastavene,
  required int verze,
  SharedPreferences? prefs,
}) async {
  if (zastavene.isEmpty) return false;

  var ukazat = true;
  SharedPreferences? p;
  try {
    p = prefs ?? await SharedPreferences.getInstance();
    await p.reload();
    ukazat = !(p.getBool(kliceDialoguProVerzi(verze)) ?? false);
  } catch (_) {
    // ⭐ Fail-open — viz docstring. ⛔ Nemlčet kvůli rozbitému úložišti.
    ukazat = true;
  }
  if (!ukazat) return false;
  if (!context.mounted) return false;

  // ⭐ Značku zapiš PŘED zobrazením. 🪤 Kdyby se zapsala až po zavření,
  // pád v mezičase by znamenal, že dialog vyskočí znovu — a z „vyrušíme
  // jednou" by bylo „vyrušujeme pořád".
  try {
    await p?.setBool(kliceDialoguProVerzi(verze), true);
  } catch (_) {
    // ⛔ Nekritické. Ukážeme dialog i tak.
  }
  if (!context.mounted) return false;

  await showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const Key('appka_necela_dialog'),
      icon: const Icon(Icons.pause_circle_filled, color: SemanticColors.pozastaveno),
      title: const Text('Aplikace teď neběží celá'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Uplynula lhůta na potvrzení nového znění souhlasu, '
              'takže jsme pozastavili:',
            ),
            const SizedBox(height: 10),
            for (final z in zastavene)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text('• ${kNazvyUcelu[z.purpose] ?? z.purpose}'),
              ),
            const SizedBox(height: 12),
            // 🔴 NEJDŮLEŽITĚJŠÍ VĚTA. ⛔ Bez ní si člověk myslí, že přišel
            // i o alarmy — a začne appce nedůvěřovat v tom jediném, na čem
            // doopravdy záleží.
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: SemanticColors.alarmyBezi.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(8),
              ),
              child: const Row(children: [
                Icon(Icons.notifications_active,
                    size: 18, color: SemanticColors.alarmyBezi,),
                SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Upozornění na nízkou glykémii a měření ze senzoru '
                    'běží DÁL. Ty se nikdy nezastavují.',
                    style: TextStyle(fontSize: 12),
                  ),
                ),
              ],),
            ),
            const SizedBox(height: 12),
            const Text(
              'Nic není ztraceno — jakmile souhlas potvrdíte, zpracování '
              'se obnoví.',
              style: TextStyle(fontSize: 12),
            ),
            const SizedBox(height: 8),
            // ⭐ Čestné přiznání: víc už otravovat nebudeme. Je to slib,
            // který kód ⭐ opravdu drží (značka výš + strop 3×).
            Text(
              'Tenhle dialog vám už znovu neukážeme. Stav uvidíte na '
              'úvodní obrazovce a kdykoli v Nastavení.',
              style: TextStyle(fontSize: 11, color: context.gb.text3),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: const Text('Teď ne'),
        ),
        FilledButton.icon(
          key: const Key('appka_necela_prejit'),
          onPressed: () {
            Navigator.pop(ctx);
            Navigator.of(context).push<void>(
              MaterialPageRoute(builder: (_) => const ConsentsPage()),
            );
          },
          icon: const Icon(Icons.arrow_forward, size: 18),
          label: const Text('Zobrazit souhlasy'),
        ),
      ],
    ),
  );
  return true;
}

/// 🟠 Trvalý pásek na dashboardu — ⭐ dokud se souhlas nepotvrdí.
///
/// ⛔ **Nevyskakuje, nebliká, nevyžaduje reakci.** Je to jen pravda, která
/// je na obrazovce vidět. ⭐⭐ *Trvalý stav na obrazovce ⛔ není nátlak.*
///
/// ⛔ Prázdný seznam ⇒ vrací [SizedBox.shrink] — ⭐ koho se to netýká,
/// ⛔ nesmí poznat, že tahle funkce existuje.
class PasekAppkaNebeziCela extends StatelessWidget {
  const PasekAppkaNebeziCela({super.key, required this.zastavene});

  final List<ConsentStoppedPurpose> zastavene;

  @override
  Widget build(BuildContext context) {
    if (zastavene.isEmpty) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final kolik = zastavene.length;

    return Card(
      key: const Key('pasek_appka_necela'),
      color: SemanticColors.pozastaveno.withValues(alpha: 0.12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => Navigator.of(context).push<void>(
          MaterialPageRoute(builder: (_) => const ConsentsPage()),
        ),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(children: [
            const Icon(Icons.pause_circle_outlined, color: SemanticColors.pozastavenoTmava),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Aplikace neběží celá',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                      color: SemanticColors.pozastavenoText,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    // ⭐ Konkrétní počet, ⛔ ne „některé funkce".
                    kolik == 1
                        ? 'Pozastavili jsme 1 věc, protože čeká nové znění '
                            'souhlasu. Alarmy běží dál.'
                        : 'Pozastavili jsme $kolik věci, protože čeká nové '
                            'znění souhlasu. Alarmy běží dál.',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: SemanticColors.pozastavenoText),
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right, color: SemanticColors.pozastavenoTmava),
          ],),
        ),
      ),
    );
  }
}
