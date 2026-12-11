import 'package:flutter/material.dart';

/// F9-S — jednoduché zobrazení markdownu BEZ nové závislosti.
///
/// Umí jen to, co mají návrhy dokumentů (`backend/contracts/donation/texts`):
/// nadpisy `#`…`####`, odrážky `-` / `*` / `1.`, citace `>`, tučné `**x**`,
/// oddělovač `---` a řádky tabulky `|…|` (jako prostý text). Vše ostatní
/// ⇒ prostý text (⛔ nic se nezahodí — DK11, raději ošklivě než potichu).
class ProstyMarkdown extends StatelessWidget {
  const ProstyMarkdown(this.text, {super.key});

  final String text;

  static final RegExp _nadpis = RegExp(r'^(#{1,6})\s+(.*)$');
  static final RegExp _odrazka = RegExp(r'^\s*[-*+]\s+(.*)$');
  static final RegExp _cislo = RegExp(r'^\s*(\d+)[.)]\s+(.*)$');
  static final RegExp _oddelovac = RegExp(r'^\s*(-{3,}|\*{3,}|_{3,})\s*$');
  static final RegExp _tabulkaOddelovac = RegExp(r'^\s*\|?[\s:|-]+\|?\s*$');

  /// `**tučně**` ⇒ tučné úseky; zpětné apostrofy se jen odstraní.
  static List<TextSpan> radekNaUseky(String radek, TextStyle? zaklad) {
    final cisty = radek.replaceAll('`', '');
    final useky = <TextSpan>[];
    final casti = cisty.split('**');
    for (var i = 0; i < casti.length; i++) {
      if (casti[i].isEmpty) continue;
      useky.add(
        TextSpan(
          text: casti[i],
          style: i.isOdd
              ? (zaklad ?? const TextStyle())
                  .copyWith(fontWeight: FontWeight.w700)
              : zaklad,
        ),
      );
    }
    return useky;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final body = theme.textTheme.bodyMedium;
    final widgets = <Widget>[];

    Widget radek(String t, {TextStyle? styl, double odsazeni = 0}) => Padding(
          padding: EdgeInsets.only(left: odsazeni, bottom: 4),
          child: Text.rich(TextSpan(children: radekNaUseky(t, styl ?? body))),
        );

    for (final surovy in text.split('\n')) {
      final r = surovy.trimRight();
      if (r.trim().isEmpty) {
        widgets.add(const SizedBox(height: 6));
        continue;
      }
      final n = _nadpis.firstMatch(r);
      if (n != null) {
        final uroven = n.group(1)!.length;
        final styl = uroven <= 1
            ? theme.textTheme.titleLarge
            : (uroven == 2
                ? theme.textTheme.titleMedium
                : theme.textTheme.titleSmall);
        widgets.add(const SizedBox(height: 6));
        widgets.add(radek(n.group(2)!, styl: styl));
        continue;
      }
      if (_oddelovac.hasMatch(r)) {
        widgets.add(const Divider());
        continue;
      }
      if (r.trimLeft().startsWith('|')) {
        if (_tabulkaOddelovac.hasMatch(r)) continue;
        final bunky = r
            .trim()
            .replaceAll(RegExp(r'^\||\|$'), '')
            .split('|')
            .map((b) => b.trim())
            .where((b) => b.isNotEmpty)
            .join(' · ');
        widgets.add(radek(bunky, styl: theme.textTheme.bodySmall));
        continue;
      }
      if (r.trimLeft().startsWith('>')) {
        widgets.add(
          radek(
            r.trimLeft().substring(1).trim(),
            styl: body?.copyWith(fontStyle: FontStyle.italic),
            odsazeni: 8,
          ),
        );
        continue;
      }
      final o = _odrazka.firstMatch(r);
      if (o != null) {
        widgets.add(radek('• ${o.group(1)!}', odsazeni: 8));
        continue;
      }
      final c = _cislo.firstMatch(r);
      if (c != null) {
        widgets.add(radek('${c.group(1)}. ${c.group(2)!}', odsazeni: 8));
        continue;
      }
      widgets.add(radek(r));
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: widgets,
    );
  }
}
