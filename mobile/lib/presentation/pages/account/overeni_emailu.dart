/// ════════════════════════════════════════════════════════════════════════
/// ✉️ R3-9 (3. 11. 2026) — „Poslat ověřovací e-mail znovu".
///
/// Dřív: stránka ověření říkala „požádejte o nový odkaz", ale znovu poslat
/// nešlo ⇒ účet bez doručeného e-mailu zůstal neověřený navždy. Backend
/// teď má `POST /api/v1/auth/resend-verification` (jen přihlášený, limit
/// pokusů, 503 + `reason`, když server neumí poslat). Appka v Účtu ukáže,
/// že e-mail není ověřený, a nabídne tlačítko.
///
/// DK11: každý výsledek má vlastní větu (odesláno / už ověřený / limit /
/// server bez pošty / bez veřejné adresy / bez spojení / přihlášení vypršelo
/// / starší server / chyba s kódem / nevíme). ⛔ Nic tiše.
/// ⛔ Ověření nic neblokuje — data, dávka ani alarmy na něm nezávisí.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Co se stalo po stisku „Poslat ověřovací e-mail znovu".
enum StavOdeslaniOvereni {
  odeslano,
  uzOvereno,
  limit,
  bezPosty,
  bezAdresy,
  nelzePoslat,
  bezSpojeni,
  neprihlasen,
  serverNeumi,
  chybaKod,
  nevime,
}

/// Výsledek odeslání + kód HTTP (jen u [StavOdeslaniOvereni.chybaKod]).
@immutable
class VysledekOdeslaniOvereni {
  const VysledekOdeslaniOvereni(this.stav, {this.kod});

  final StavOdeslaniOvereni stav;
  final int? kod;

  /// Je to „dobrý" výsledek (zelená barva)?
  bool get uspech =>
      stav == StavOdeslaniOvereni.odeslano ||
      stav == StavOdeslaniOvereni.uzOvereno;
}

/// Čistá funkce: úspěšná odpověď 200 serveru (`status`).
VysledekOdeslaniOvereni vyhodnotOdpovedOvereni(Map<String, dynamic> data) {
  switch (data['status']) {
    case 'scheduled':
      return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.odeslano);
    case 'already_verified':
      return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.uzOvereno);
  }
  // DK11: neznámá odpověď ⇒ ⛔ netvrdit „odesláno".
  return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.nevime);
}

/// Čistá funkce: chyba volání (Dio / cokoli jiného).
VysledekOdeslaniOvereni vyhodnotChybuOvereni(Object chyba) {
  if (chyba is! DioException) {
    return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.nevime);
  }
  final status = chyba.response?.statusCode;
  if (status == null) {
    // Bez odpovědi = spojení / časový limit / síť.
    return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.bezSpojeni);
  }
  switch (status) {
    case 401:
      return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.neprihlasen);
    case 404:
    case 405:
      return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.serverNeumi);
    case 429:
      return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.limit);
    case 503:
      final data = chyba.response?.data;
      final reason = data is Map ? data['reason'] : null;
      if (reason == 'smtp_not_configured') {
        return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.bezPosty);
      }
      if (reason == 'public_base_url_not_configured') {
        return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.bezAdresy);
      }
      return const VysledekOdeslaniOvereni(StavOdeslaniOvereni.nelzePoslat);
  }
  return VysledekOdeslaniOvereni(StavOdeslaniOvereni.chybaKod, kod: status);
}

/// Věta pro uživatele (cs / en / sk).
String textOdeslaniOvereni(
  VysledekOdeslaniOvereni v,
  AppLocalizations l10n,
) {
  switch (v.stav) {
    case StavOdeslaniOvereni.odeslano:
      return l10n.r39Odeslano;
    case StavOdeslaniOvereni.uzOvereno:
      return l10n.r39UzOvereno;
    case StavOdeslaniOvereni.limit:
      return l10n.r39Limit;
    case StavOdeslaniOvereni.bezPosty:
      return l10n.r39BezPosty;
    case StavOdeslaniOvereni.bezAdresy:
      return l10n.r39BezAdresy;
    case StavOdeslaniOvereni.nelzePoslat:
      return l10n.r39NelzePoslat;
    case StavOdeslaniOvereni.bezSpojeni:
      return l10n.r39BezSpojeni;
    case StavOdeslaniOvereni.neprihlasen:
      return l10n.r39Neprihlasen;
    case StavOdeslaniOvereni.serverNeumi:
      return l10n.r39ServerNeumi;
    case StavOdeslaniOvereni.chybaKod:
      return l10n.r39ChybaKod(v.kod ?? 0);
    case StavOdeslaniOvereni.nevime:
      return l10n.r39Nevime;
  }
}

/// Položka v Účtu: „E-mail zatím není ověřený" + tlačítko + výsledek.
/// [odeslat] = `AccountApiClient.resendVerification` (v testech falešná).
/// [poOvereni] se zavolá, když server řekne „už ověřený".
class OvereniEmailuPolozka extends StatefulWidget {
  const OvereniEmailuPolozka({
    super.key,
    required this.odeslat,
    this.poOvereni,
  });

  final Future<Map<String, dynamic>> Function() odeslat;
  final VoidCallback? poOvereni;

  @override
  State<OvereniEmailuPolozka> createState() => _OvereniEmailuPolozkaState();
}

class _OvereniEmailuPolozkaState extends State<OvereniEmailuPolozka> {
  bool _posilam = false;
  VysledekOdeslaniOvereni? _vysledek;

  Future<void> _poslat() async {
    setState(() {
      _posilam = true;
      _vysledek = null;
    });
    VysledekOdeslaniOvereni v;
    try {
      v = vyhodnotOdpovedOvereni(await widget.odeslat());
    } catch (e) {
      v = vyhodnotChybuOvereni(e);
    }
    if (!mounted) return;
    setState(() {
      _posilam = false;
      _vysledek = v;
    });
    if (v.stav == StavOdeslaniOvereni.uzOvereno) widget.poOvereni?.call();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final v = _vysledek;
    return Padding(
      padding: const EdgeInsets.only(left: 40, bottom: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            l10n.r39EmailNeovereny,
            key: const ValueKey('r39-neovereny'),
            style: const TextStyle(fontSize: 13, color: SemanticColors.emailNeovereny),
          ),
          const SizedBox(height: 6),
          OutlinedButton.icon(
            key: const ValueKey('r39-poslat-znovu'),
            onPressed: _posilam ? null : _poslat,
            icon: _posilam
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.mark_email_read_outlined),
            label: Text(l10n.r39PoslatZnovu),
          ),
          if (v != null) ...[
            const SizedBox(height: 6),
            Text(
              textOdeslaniOvereni(v, l10n),
              key: const ValueKey('r39-vysledek'),
              style: TextStyle(
                fontSize: 13,
                color: v.uspech
                    ? SemanticColors.emailUspech
                    : SemanticColors.emailChyba,
              ),
            ),
          ],
        ],
      ),
    );
  }
}
