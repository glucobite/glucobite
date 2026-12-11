/// F9 — texty k důvodům (`reason_code`) a drobné formátování.
///
/// ⭐ DK11: nic nesmí zmizet potichu. Každý kód ze serveru má větu; neznámý
/// kód ⇒ „Nevíme proč" + kód (⛔ nikdy prázdno). Seznam kódů je jediný —
/// [kDonationReasonCodes] v `donation_models.dart`.
library;

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Lidská věta k [kod]. `null` / prázdné ⇒ „Nevíme proč".
String textDuvodu(AppLocalizations l10n, String? kod) {
  switch (kod) {
    case null:
    case '':
    case 'nevime':
      return l10n.f9DuvodNevime;
    case 'ok':
      return l10n.f9DuvodOk;
    case 'server_disabled':
      return l10n.f9DuvodServerDisabled;
    case 'no_recipients':
      return l10n.f9DuvodNoRecipients;
    case 'recipients_invalid':
      return l10n.f9DuvodRecipientsInvalid;
    case 'encryption_unavailable':
      return l10n.f9DuvodEncryptionUnavailable;
    case 'consent_missing':
      return l10n.f9DuvodConsentMissing;
    case 'user_disabled':
      return l10n.f9DuvodUserDisabled;
    case 'revoked':
      return l10n.f9DuvodRevoked;
    case 'identity_secret_unreadable':
      return l10n.f9DuvodIdentitySecretUnreadable;
    case 'disk_low':
      return l10n.f9DuvodDiskLow;
    case 'outbox_unwritable':
      return l10n.f9DuvodOutboxUnwritable;
    case 'building':
      return l10n.f9DuvodBuilding;
    case 'timeout':
      return l10n.f9DuvodTimeout;
    case 'too_large':
      return l10n.f9DuvodTooLarge;
    case 'rotace':
      return l10n.f9DuvodRotace;
    case 'dropbox_not_configured':
      return l10n.f9DuvodDropboxNotConfigured;
    case 'donation_disabled':
      return l10n.f9DuvodDonationDisabled;
    case 'package_not_ready':
      return l10n.f9DuvodPackageNotReady;
    case 'package_too_large':
      return l10n.f9DuvodPackageTooLarge;
    case 'dropbox_unreachable':
      return l10n.f9DuvodDropboxUnreachable;
    case 'dropbox_rejected':
      return l10n.f9DuvodDropboxRejected;
    case 'not_revoked':
      return l10n.f9DuvodNotRevoked;
    case 'no_identity':
      return l10n.f9DuvodNoIdentity;
    case 'documents_unavailable':
      return l10n.f9DuvodDocumentsUnavailable;
    case 'cycle_data_not_collected':
      return l10n.f9DuvodCycleDataNotCollected;
    case 'cycle_consent_missing':
      return l10n.f9DuvodCycleConsentMissing;
    case kDonationServerUnsupported:
      return l10n.f9ServerNezna;
    case kDonationConnection:
      return l10n.f9DuvodSpojeni;
  }
  return l10n.f9DuvodNeznamy(kod);
}

/// F9-S: věta k úspěšnému odeslání do schránky (`sent` / `already_sent`).
String textOdeslani(AppLocalizations l10n, DonationSendResult r) =>
    r.uzDrive ? l10n.f9SchrankaUzOdeslano : l10n.f9SchrankaOdeslano;

/// F9-S: věta k výsledku `POST /revocation/send` — odesláno / už dříve /
/// neodešlo (důvod) + počty smazaných balíčků ve schránce (DK11: chybějící
/// počet = „?", ⛔ 0).
String textOdeslaniOdvolani(
  AppLocalizations l10n,
  DonationRevocationSendResult r,
) {
  final rev = r.revocation;
  final hlavni = rev == null
      ? l10n.f9OdvolaniOdeslaniChyba(textDuvodu(l10n, r.reasonCodeIfNull))
      : (rev.uzDrive ? l10n.f9SchrankaUzOdeslano : l10n.f9OdvolaniOdeslano);
  if (!r.maPocty) return hlavni;
  String n(int? x) => x?.toString() ?? '?';
  return '$hlavni '
      '${l10n.f9OdvolaniDropy(n(r.dropsDeleted), n(r.dropsNotFound), n(r.dropsFailed))}';
}

/// Název kategorie. Neznámý klíč (novější server) ⇒ ukáže se klíč
/// (⭐ ošklivě, ⛔ ale pravdivě — nic nezmizí).
String nazevKategorie(AppLocalizations l10n, String klic) {
  switch (klic) {
    case 'glucose':
      return l10n.f9KatGlucose;
    case 'insulin':
      return l10n.f9KatInsulin;
    case 'carbs':
      return l10n.f9KatCarbs;
    case 'macros':
      return l10n.f9KatMacros;
    case 'rescue':
      return l10n.f9KatRescue;
    case 'profile':
      return l10n.f9KatProfile;
    case 'sensors':
      return l10n.f9KatSensors;
    case 'bolus_suggestions':
      return l10n.f9KatBolusSuggestions;
    case 'iob':
      return l10n.f9KatIob;
    case 'alerts':
      return l10n.f9KatAlerts;
    case 'garmin':
      return l10n.f9KatGarmin;
    case 'oura':
      return l10n.f9KatOura;
    case 'health_connect':
      return l10n.f9KatHealthConnect;
    case 'body':
      return l10n.f9KatBody;
    case 'cycle':
      return l10n.f9KatCycle;
  }
  return l10n.f9KatNeznama(klic);
}

String textRizika(AppLocalizations l10n, DonationRisk r) {
  switch (r) {
    case DonationRisk.nizke:
      return l10n.f9RizikoNizke;
    case DonationRisk.stredni:
      return l10n.f9RizikoStredni;
    case DonationRisk.vysoke:
      return l10n.f9RizikoVysoke;
    case DonationRisk.nezname:
      return l10n.f9RizikoNezname;
  }
}

String textStavuBalicku(AppLocalizations l10n, String? stav) {
  switch (stav) {
    case 'building':
      return l10n.f9BalicekStavBuilding;
    case 'ready':
      return l10n.f9BalicekStavReady;
    case 'sent':
      return l10n.f9BalicekStavSent;
    case 'failed':
      return l10n.f9BalicekStavFailed;
    case 'deleted':
      return l10n.f9BalicekStavDeleted;
    case 'deleted_revoked':
      return l10n.f9BalicekStavDeletedRevoked;
  }
  return l10n.f9BalicekStavNeznamy(stav ?? '?');
}

String textIntervalu(AppLocalizations l10n, int dni) {
  switch (dni) {
    case 1:
      return l10n.f9IntervalDenne;
    case 7:
      return l10n.f9IntervalTydne;
    case 30:
      return l10n.f9IntervalMesicne;
  }
  return l10n.f9IntervalDni(dni);
}

/// Datum v místním čase: cs / sk „23. 10. 2026", en „2026-10-23".
String formatDatum(DateTime d, String jazyk) {
  final l = d.toLocal();
  if (jazyk == 'en') {
    final m = l.month.toString().padLeft(2, '0');
    final den = l.day.toString().padLeft(2, '0');
    return '${l.year}-$m-$den';
  }
  return '${l.day}. ${l.month}. ${l.year}';
}

/// Velikost souboru — ⭐ desetinná čárka v cs / sk.
String formatVelikost(int bajty, String jazyk) {
  final String text;
  if (bajty < 1000) {
    text = '$bajty B';
  } else if (bajty < 1000000) {
    text = '${(bajty / 1000).toStringAsFixed(1)} kB';
  } else {
    text = '${(bajty / 1000000).toStringAsFixed(1)} MB';
  }
  return jazyk == 'en' ? text : text.replaceAll('.', ',');
}
