// ════════════════════════════════════════════════════════════════════════
// TŘETÍ STAV „AKTUÁLNÍ GLYKÉMIE": ⛔ ŽÁDNÉ ČÍSLO
//
// 🔴 Vznik: incident 10. 9. 2026 (viz `core/constants/glucose_display_freshness.dart`).
// Appka po výpadku Dexcom Share ukázala velké zelené `4.7 →` z Libre, který
// neměřil 14 dní. Stáří i zdroj byly napsané — ⛔ ale drobným písmem vedle
// velkého čísla se šipkou. Vizuální hierarchie tvrdila „mám 4,7".
//
// ⭐ Tenhle widget je ten CHYBĚJÍCÍ TŘETÍ STAV. Zabírá stejné místo jako
// velké číslo a říká FAKT: kdy byla poslední hodnota, proč tam číslo není
// a co s tím. ⛔ Žádná zelená/žlutá/červená „v pásmu" barva — ta by z něj
// zase udělala terapeutický údaj.
//
// ⛔⛔ JEN ZOBRAZENÍ. Alarmy (hypo/hyper/signal-loss/watchdog), IOB ani bolus
// se tudy neřídí — zobrazovací práh se v alarmové cestě ani neimportuje
// (hlídá `cgm_display_gate_does_not_touch_alarms_test.dart`).
//
// 🪤🪤 ALE POZOR NA ZÁVĚR, KTERÝ SE Z TOHO NABÍZÍ — A JE ŠPATNÝ.
// Původně tu stála uklidňující věta „Upozornění na nízkou a vysokou glykémii
// běží dál." Majitel ji 11. 9. 2026 zachytil:
//     „když nevím CGM, nemůžu alarmovat prahy … nedostanou trigger, takže
//      nemůžou vystřelit … je zavádějící to tam psát, aby si nikdo nemyslel,
//      že ho apka pořád hlídá, když nehlídá, protože ani nemůže."
// ⇒ Smyčka se opravdu točí, ⛔ ale NEMÁ CO VYHODNOCOVAT. Věta tedy slibovala
// ochranu, která v tu chvíli NEEXISTUJE.
//
// ⭐⭐ PRAVIDLO: u appky pro DM1 je **falešný pocit, že tě něco hlídá, horší
// než přiznané „nehlídám"**. Uklidňující text ⛔ nesmí být odvozený od toho,
// že se něco *spouští* — jen od toho, že to *může doopravdy zafungovat*.
// ⇒ Text teď přiznává, že upozornit NEUMÍME, a posílá člověka k nativní
// aplikaci senzoru (GlucoBite je DOPLNĚK — tam bezpečnost v tu chvíli je).
// ════════════════════════════════════════════════════════════════════════

import 'package:flutter/material.dart';

import 'package:mobile/core/constants/glucose_display_freshness.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Lidsky čitelné stáří hodnoty.
///
/// ⭐ FAIL-SAFE: `age == null` (razítko chybí nebo je nedůvěryhodné) ⇒ věta
/// „Nevíme, jak stará je poslední hodnota." ⛔ NIKDY „před 0 min" — chybějící
/// údaj nesmí vypadat jako čerstvý.
String formatCgmAge(AppLocalizations l10n, Duration? age) {
  if (age == null) return l10n.cgmTooOldUnknownAge;
  final minutes = age.inMinutes;
  if (minutes < 60) return l10n.cgmAgeMinutes(minutes);
  if (minutes < 1440) return l10n.cgmAgeHours(age.inHours);
  return l10n.cgmAgeDays(age.inDays);
}

/// Prázdný stav místo velkého čísla, když je hodnota starší než
/// [kGlucoseDisplayMaxAge] (nebo jí chybí razítko).
class CgmValueTooOldPanel extends StatelessWidget {
  const CgmValueTooOldPanel({
    super.key,
    required this.lastTimestamp,
    this.sourceLabel,
    this.showAlarmsNote = true,
    this.now,
  });

  /// Razítko poslední známé hodnoty. `null` = neznáme ⇒ mluvíme o tom nahlas.
  final DateTime? lastTimestamp;

  /// Popisek zdroje („Libre API", „Dexcom"). Prázdný/`null` = vynechá se.
  final String? sourceLabel;

  /// ⭐ Ukázat větu o tom, že bez hodnot upozornit NEUMÍME a že bezpečnost
  /// v tu chvíli nese aplikace senzoru.
  ///
  /// ⚠️ Na Přehledu ANO — prázdný displej **má** vypadat jako „teď nehlídám",
  /// protože to je pravda; ⭐ a člověk musí vědět, na co se místo toho
  /// spolehnout. Na detailu senzoru se vypíná (tam je řeč o jednom čidle,
  /// ⛔ ne o hlídání jako takovém).
  ///
  /// 🪤 Jméno pole zůstává `showAlarmsNote` kvůli volajícím — ⛔ ale ta věta
  /// už **neslibuje běžící ochranu**, viz hlavička souboru.
  final bool showAlarmsNote;

  /// Jen pro testy (deterministické stáří).
  final DateTime? now;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final age = GlucoseDisplayGate.age(lastTimestamp, now: now);
    final ageText = formatCgmAge(l10n, age);
    final src = sourceLabel?.trim() ?? '';

    // ⭐ Když stáří neznáme, `ageText` už JE celá věta („Nevíme, jak stará…") —
    // nelepíme ji do „Poslední hodnota: …", to by znělo jako hlášení chyby.
    final String lastLine = age == null
        ? ageText
        : (src.isEmpty
            ? l10n.cgmTooOldLastNoSource(ageText)
            : l10n.cgmTooOldLast(ageText, src));

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      decoration: BoxDecoration(
        color: context.gb.surface2,
        borderRadius: BorderRadius.circular(DT.rCard),
        border: Border.all(color: context.gb.border2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              // ⭐ Pomlčka na místě, kde jindy stojí velké číslo — díra je
              // vidět na první pohled, o to celé jde.
              Text(
                '—',
                style: DT.font(
                  fontSize: 40,
                  fontWeight: FontWeight.w800,
                  color: context.gb.text3,
                  height: 1.0,
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      l10n.cgmTooOldTitle,
                      style: DT.font(
                        fontSize: 15,
                        fontWeight: FontWeight.w700,
                        color: context.gb.text,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      lastLine,
                      style: DT.font(fontSize: 12.5, color: context.gb.text2),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            l10n.cgmTooOldWhy,
            style: DT.font(fontSize: 12, color: context.gb.text2),
          ),
          const SizedBox(height: 4),
          Text(
            l10n.cgmTooOldAction,
            style: DT.font(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: context.gb.copper.accent,
            ),
          ),
          if (showAlarmsNote) ...[
            const SizedBox(height: 6),
            Text(
              l10n.cgmTooOldAlarmsNote,
              style: DT.font(fontSize: 11.5, color: context.gb.text3),
            ),
          ],
        ],
      ),
    );
  }
}
