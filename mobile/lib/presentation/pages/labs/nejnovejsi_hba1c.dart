// ⭐ U14 / E5 A (B15, rozhodnutí majitele 18. 10. 2026): Karta pacienta
// ukáže NEJNOVĚJŠÍ HbA1c z OBOU úložišť:
//  * laboratorní hodnoty Karty pacienta (`/api/v1/labs/results`,
//    `test_code = 'hba1c'`),
//  * HbA1c z Pacientského profilu / „HbA1c & váha" (`hba1c_readings`,
//    synchronizované s `/api/v1/hba1c/`, v telefonu přes `Hba1cDao`).
// Novější datum vyhrává; při shodě dne má přednost Karta pacienta (stejné
// pořadí jako report pro lékaře, `export_report.py`). DK11: žádná hodnota ⇒
// „—" + důvod, ⛔ nikdy prázdno ani 0.
// ⛔ Jen čtení — nic se nezapisuje ani nepřepočítává (žádná konverze jednotek:
// ukazuje se hodnota a jednotka tak, jak byla zapsaná).
import 'package:flutter/material.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';

enum ZdrojHba1c { kartaPacienta, profil }

class NejnovejsiHba1c {
  const NejnovejsiHba1c({
    required this.hodnota,
    required this.jednotka,
    required this.datum,
    required this.zdroj,
  });

  final double hodnota;
  final String jednotka;
  final DateTime datum;
  final ZdrojHba1c zdroj;
}

DateTime _den(DateTime d) {
  final l = d.toLocal();
  return DateTime(l.year, l.month, l.day);
}

/// Čisté rozhodnutí — viz hlavička souboru. `null` = HbA1c není nikde.
NejnovejsiHba1c? nejnovejsiHba1c({
  required List<Map<String, dynamic>> labs,
  Hba1cRow? profil,
}) {
  NejnovejsiHba1c? zKarty;
  for (final r in labs) {
    final code = (r['test_code'] as String?)?.trim().toLowerCase();
    if (code != 'hba1c') continue;
    final v = (r['value'] as num?)?.toDouble();
    final d = DateTime.tryParse((r['taken_at'] as String?) ?? '');
    if (v == null || d == null) continue;
    if (zKarty == null || d.isAfter(zKarty.datum)) {
      zKarty = NejnovejsiHba1c(
        hodnota: v,
        jednotka: ((r['unit'] as String?) ?? '').trim(),
        datum: d,
        zdroj: ZdrojHba1c.kartaPacienta,
      );
    }
  }
  final zProfilu = profil == null
      ? null
      : NejnovejsiHba1c(
          hodnota: profil.value,
          jednotka: '%',
          datum: profil.measuredAt,
          zdroj: ZdrojHba1c.profil,
        );
  if (zKarty == null) return zProfilu;
  if (zProfilu == null) return zKarty;
  // Novější DEN vyhrává; shoda dne ⇒ Karta pacienta.
  return _den(zProfilu.datum).isAfter(_den(zKarty.datum)) ? zProfilu : zKarty;
}

String _cislo(double v) {
  if (v == v.roundToDouble()) return v.toStringAsFixed(0);
  return v.toStringAsFixed(1).replaceAll('.', ',');
}

/// Řádek karty: „6,8 % · 12. 9. 2026 · z Pacientského profilu", nebo
/// DK11 věta, když HbA1c není.
String textNejnovejsihoHba1c(NejnovejsiHba1c? h, AppLocalizations l10n) {
  if (h == null) return l10n.u14Hba1cZadna;
  final d = h.datum.toLocal();
  final zdroj = h.zdroj == ZdrojHba1c.kartaPacienta
      ? l10n.u14Hba1cZdrojKarta
      : l10n.u14Hba1cZdrojProfil;
  final jednotka = h.jednotka.isEmpty ? '' : ' ${h.jednotka}';
  return '${_cislo(h.hodnota)}$jednotka · ${d.day}. ${d.month}. ${d.year} · '
      '$zdroj';
}

/// Souhrnná karta nahoře v záložce Hodnoty.
class NejnovejsiHba1cKarta extends StatelessWidget {
  const NejnovejsiHba1cKarta({
    super.key,
    required this.hba1c,
    this.profilNedostupny = false,
  });

  final NejnovejsiHba1c? hba1c;

  /// HbA1c z profilu se nepodařilo přečíst ⇒ říct to (DK11).
  final bool profilNedostupny;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    return Card(
      key: const Key('u14_hba1c_nejnovejsi'),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.u14Hba1cNejnovejsi,
              style: theme.textTheme.titleMedium
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            Text(
              // ⚠️ Profil nešel přečíst ⇒ ⛔ netvrdit „ani v profilu".
              hba1c == null && profilNedostupny
                  ? '—'
                  : textNejnovejsihoHba1c(hba1c, l10n),
              key: const Key('u14_hba1c_nejnovejsi_text'),
              style: theme.textTheme.bodyMedium,
            ),
            if (profilNedostupny) ...[
              const SizedBox(height: 4),
              Text(
                l10n.u14Hba1cProfilNedostupny,
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: theme.hintColor),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
