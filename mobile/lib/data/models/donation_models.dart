/// F9 „Darování dat" — datové modely pro `/api/v1/donation/*`.
///
/// Kontrakt: `docs/open-source-master-public-2026-10-16/priprava/
/// F9-IMPLEMENTACNI-SPEC.md` §7 (server `backend/schemas/donation.py`).
///
/// ⭐ Ručně psané `fromJson`, ⭐ TOLERANTNÍ: chybějící / nečitelné pole
/// = `null` (⛔ nikdy vymyšlená nula ani „vypnuto" — DK11: chybějící ≠ 0).
/// Starší / novější server tak appku neshodí; obrazovka řekne, co neví.
///
/// ⛔ Nic tady nesahá na výpočet dávky, alarmy ani Drift — jen čte odpovědi.
library;

/// Kódy důvodů ze serveru (`services/donation/konfigurace.py`, spec §7).
/// ⭐ Jediný seznam v appce — texty k nim jsou v `darovani_duvody.dart`.
const List<String> kDonationReasonCodes = <String>[
  'ok',
  'server_disabled',
  'no_recipients',
  'recipients_invalid',
  'encryption_unavailable',
  'consent_missing',
  'user_disabled',
  'revoked',
  'identity_secret_unreadable',
  'disk_low',
  'outbox_unwritable',
  'building',
  'timeout',
  'too_large',
  'rotace',
  // F9-S schránka (25. 10. 2026, backend ≥ 1.47.0): `POST /packages/{id}/send`
  // a `POST /revocation/send`.
  'dropbox_not_configured',
  'donation_disabled',
  'package_not_ready',
  'package_too_large',
  'dropbox_unreachable',
  'dropbox_rejected',
  // F9-S druhá vlna (25. 10. 2026).
  'not_revoked',
  'no_identity',
  'documents_unavailable',
  'cycle_data_not_collected',
  'cycle_consent_missing',
  'nevime',
];

/// Samostatný souhlas pro kategorii `cycle` (backend 25. 10. 2026). Server
/// bez tohoto účelu ⇒ kategorie se v průvodci ⛔ ukáže.
const String kDonationCycleConsentPurpose = 'data_donation_cycle';

/// Kategorie, která potřebuje vlastní souhlas.
const String kDonationCycleCategory = 'cycle';

/// Interval, který posílá průvodce (server odesílá 1× denně — majitel
/// 25. 10. 2026). Stávající uložený interval se ⛔ nemění.
const int kDonationWizardInterval = 1;

/// Kód jen v appce: server na `/donation/*` odpověděl 404 ⇒ je starší
/// verze a darování nezná (⛔ není to chyba uživatele).
const String kDonationServerUnsupported = 'server_unsupported';

/// Kód jen v appce: server je nedostupný (žádná odpověď).
const String kDonationConnection = 'spojeni';

/// Účel souhlasu na serveru (`models/consent_purpose.py`).
const String kDonationConsentPurpose = 'data_donation';

/// Povolené intervaly (spec §3.2).
const List<int> kDonationIntervals = <int>[1, 7, 30];

/// Výchozí interval, když server žádný neuvedl (spec §3.2).
/// RUN8 B8-M (majitel 5. 11. 2026, 8a): 1 den — sjednoceno s kódem serveru
/// (migrace 0109, `server_default 1`). Dřív 7. Povolené volby beze změny.
const int kDonationDefaultInterval = 1;

/// 🔒 Jádro — povinná součást každého daru, ⛔ nejde vypnout (rozhodnutí
/// majitele 23. 10. 2026 „ano zamknout"; server vypnutí odmítne 422).
/// Kdo jádro darovat nechce, nedaruje vůbec.
const Set<String> kDonationCoreCategories = <String>{
  'glucose',
  'insulin',
  'carbs',
  'rescue',
  'profile',
  'sensors',
};

/// ⭐ Volitelné kategorie — ve výchozím stavu ⛔ VŽDY vypnuté (spec §5.3,
/// Q1), ať server v katalogu pošle cokoli. Zapnout je smí jen člověk.
const Set<String> kDonationOptionalCategories = <String>{
  'macros',
  'bolus_suggestions',
  'iob',
  'alerts',
  'garmin',
  'oura',
  'health_connect',
  'body',
  // F9-S druhá vlna: těhotenství (z profilu) a ❔ menstruační cyklus
  // (appka ho dnes z Health Connect nečte ⇒ `cycle_data_not_collected`).
  'cycle',
};

// ─────────────────────────────────────────────── pomocníci parsování

bool? _bool(dynamic v) => v is bool ? v : null;

int? _int(dynamic v) {
  if (v is bool) return null;
  if (v is int) return v;
  if (v is double) return v.round();
  if (v is String) return int.tryParse(v.trim());
  return null;
}

String? _str(dynamic v) {
  if (v is String) return v.isEmpty ? null : v;
  if (v is num) return v.toString();
  return null;
}

DateTime? _date(dynamic v) {
  if (v is! String || v.isEmpty) return null;
  return DateTime.tryParse(v);
}

Map<String, dynamic> _map(dynamic v) => v is Map
    ? <String, dynamic>{
        for (final e in v.entries) e.key.toString(): e.value,
      }
    : const <String, dynamic>{};

List<dynamic> _list(dynamic v) => v is List ? v : const <dynamic>[];

Map<String, int> _counts(dynamic v) {
  final out = <String, int>{};
  _map(v).forEach((k, dynamic x) {
    final n = _int(x);
    if (n != null) out[k] = n;
  });
  return out;
}

Map<String, bool> _bools(dynamic v) {
  final out = <String, bool>{};
  _map(v).forEach((k, dynamic x) {
    if (x is bool) out[k] = x;
  });
  return out;
}

// ─────────────────────────────────────────────── modely

/// Úroveň rizika kategorie (🟢🟡🔴). Server ji posílá jako řetězec —
/// tvar čteme tolerantně, neznámý ⇒ [DonationRisk.nezname] (⛔ ne „nízké").
enum DonationRisk { nizke, stredni, vysoke, nezname }

DonationRisk parseDonationRisk(dynamic v) {
  final s = (v is String ? v : '').trim().toLowerCase();
  switch (s) {
    case 'low':
    case 'green':
    case 'nizke':
    case '🟢':
      return DonationRisk.nizke;
    case 'medium':
    case 'yellow':
    case 'stredni':
    case '🟡':
      return DonationRisk.stredni;
    case 'high':
    case 'red':
    case 'vysoke':
    case '🔴':
      return DonationRisk.vysoke;
  }
  return DonationRisk.nezname;
}

/// Položka `categories_catalog`.
class DonationCategory {
  const DonationCategory({
    required this.key,
    required this.defaultOn,
    required this.risk,
    this.hasData,
  });

  factory DonationCategory.fromJson(Map<String, dynamic> j) => DonationCategory(
        key: _str(j['key']) ?? '',
        defaultOn: _bool(j['default']) ?? false,
        risk: parseDonationRisk(j['risk']),
        hasData: _bool(j['has_data']),
      );

  final String key;

  /// Výchozí stav podle serveru. ⚠️ U [kDonationOptionalCategories] ho
  /// appka ⛔ nepoužije — viz [vychoziVyber].
  final bool defaultOn;
  final DonationRisk risk;

  /// ❔ `null` = server neví / neposlal.
  final bool? hasData;

  bool get volitelna => kDonationOptionalCategories.contains(key);

  /// 🔒 Povinná (jádro) — přepínač je zamčený na „zapnuto".
  bool get povinna => kDonationCoreCategories.contains(key);
}

/// Otisk příjemce (veřejný klíč, ⛔ nic tajného).
class DonationRecipient {
  const DonationRecipient({required this.label, required this.fingerprint});

  factory DonationRecipient.fromJson(Map<String, dynamic> j) =>
      DonationRecipient(
        label: _str(j['label']) ?? '?',
        fingerprint: _str(j['fingerprint_short']) ?? '?',
      );

  final String label;
  final String fingerprint;
}

/// `DonationSettingsOut`.
class DonationSettings {
  const DonationSettings({
    this.enabled,
    this.categories = const {},
    this.intervalDays,
    this.nextDueAt,
    this.lastPackageAt,
    this.lastReasonCode,
    this.contactOptIn,
    this.contactEmail,
    this.shareHousehold,
  });

  factory DonationSettings.fromJson(Map<String, dynamic> j) => DonationSettings(
        enabled: _bool(j['enabled']),
        categories: _bools(j['categories']),
        intervalDays: _int(j['interval_days']),
        nextDueAt: _date(j['next_due_at']),
        lastPackageAt: _date(j['last_package_at']),
        lastReasonCode: _str(j['last_reason_code']),
        contactOptIn: _bool(j['contact_opt_in']),
        contactEmail: _str(j['contact_email']),
        shareHousehold: _bool(j['share_household']),
      );

  final bool? enabled;
  final Map<String, bool> categories;
  final int? intervalDays;
  final DateTime? nextDueAt;
  final DateTime? lastPackageAt;
  final String? lastReasonCode;

  /// F9-S doplněk (majitel 25. 10. 2026) — VOLITELNÉ „neanonymní" darování.
  /// `null` = starší server pole nezná ⇒ volba se ⛔ neukáže.
  final bool? contactOptIn;
  final String? contactEmail;

  /// Společné náhodné číslo domácnosti (bez jmen). `null` = server neumí.
  final bool? shareHousehold;

  DonationSettings sVolbami({
    bool? contactOptIn,
    String? contactEmail,
    bool? shareHousehold,
  }) =>
      DonationSettings(
        enabled: enabled,
        categories: categories,
        intervalDays: intervalDays,
        nextDueAt: nextDueAt,
        lastPackageAt: lastPackageAt,
        lastReasonCode: lastReasonCode,
        contactOptIn: contactOptIn ?? this.contactOptIn,
        contactEmail: contactEmail ?? this.contactEmail,
        shareHousehold: shareHousehold ?? this.shareHousehold,
      );
}

/// Jednoduchá kontrola tvaru e-mailu (⛔ nic víc — server kontroluje znovu).
bool jePlatnyEmail(String s) =>
    RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]{2,}$').hasMatch(s.trim());

/// `PackageOut`.
class DonationPackage {
  const DonationPackage({
    required this.id,
    this.donationId,
    this.kind,
    this.status,
    this.reasonCode,
    this.createdAt,
    this.readyAt,
    this.periodFrom,
    this.periodTo,
    this.counts = const {},
    this.sizeBytes,
    this.sha256Short,
    this.downloadedAt,
    this.sentAt,
    this.sendError,
  });

  factory DonationPackage.fromJson(Map<String, dynamic> j) {
    final period = _map(j['period_shifted']);
    return DonationPackage(
      id: _int(j['id']),
      donationId: _str(j['donation_id']),
      kind: _str(j['kind']),
      status: _str(j['status']),
      reasonCode: _str(j['reason_code']),
      createdAt: _date(j['created_at']),
      readyAt: _date(j['ready_at']),
      periodFrom: _str(period['from']),
      periodTo: _str(period['to']),
      counts: _counts(j['counts']),
      sizeBytes: _int(j['size_bytes']),
      sha256Short: _str(j['sha256_short']),
      downloadedAt: _date(j['downloaded_at']),
      sentAt: _date(j['sent_at']),
      sendError: _str(j['send_error']),
    );
  }

  /// ❔ `null` = server id neposlal ⇒ s balíčkem nejde nic dělat.
  final int? id;
  final String? donationId;

  /// `data` | `revocation`.
  final String? kind;

  /// `building` | `ready` | `failed` | `deleted` | `deleted_revoked`.
  final String? status;
  final String? reasonCode;
  final DateTime? createdAt;
  final DateTime? readyAt;

  /// Období je POSUNUTÉ (pseudonymizace) — ukazuje se jako text ze serveru.
  final String? periodFrom;
  final String? periodTo;
  final Map<String, int> counts;
  final int? sizeBytes;
  final String? sha256Short;
  final DateTime? downloadedAt;

  /// F9-S: kdy člověk balíček odeslal do přijímací schránky. `null` = ještě
  /// ne, nebo starší server pole nezná (⛔ neznamená „odesláno").
  final DateTime? sentAt;

  /// F9-S: kód důvodu posledního nepovedeného odeslání (DK11).
  final String? sendError;

  bool get jeOdvolani => kind == 'revocation';
  bool get jePripraven => status == 'ready';
  bool get jeOdeslan => sentAt != null || status == 'sent';

  /// Soubor jde stáhnout a sdílet — ⛔ jen připravený. Majitel 13. 11. 2026
  /// (telefon: Náhled / Stáhnout u odeslaného ⇒ „Nevíme proč"): server po
  /// odeslání do schránky soubor i náhled SMAŽE (`donation_schranka.py`,
  /// DPIA „po odeslání smazáno") ⇒ u `sent` už nic stáhnout nejde.
  bool get jeKeStazeni => status == 'ready';
}

/// `GET /donation/status`.
class DonationStatus {
  const DonationStatus({
    required this.available,
    this.reasonCode,
    this.enabled = false,
    this.consentGranted,
    this.consentVersion,
    this.identityExists,
    this.donorIdShort,
    this.revocationCodeShown,
    this.settings = const DonationSettings(),
    this.lastPackage,
    this.nextDueAt,
    this.recipients = const [],
    this.recipientsOverriddenByEnv = false,
    this.formatVersion,
    this.catalog = const [],
    this.dropboxConfigured,
    this.lastSentAt,
  });

  factory DonationStatus.fromJson(dynamic raw) {
    final j = _map(raw);
    final consent = _map(j['consent']);
    final identity = _map(j['identity']);
    final last = j['last_package'];
    // Volby kontaktu / domácnosti: v `settings`, nebo (❔ podle backendu)
    // v kořeni statusu — přednost má `settings`.
    final s = DonationSettings.fromJson(_map(j['settings']));
    final settings = s.sVolbami(
      contactOptIn: s.contactOptIn ?? _bool(j['contact_opt_in']),
      contactEmail: s.contactEmail ?? _str(j['contact_email']),
      shareHousehold: s.shareHousehold ?? _bool(j['share_household']),
    );
    return DonationStatus(
      // ⭐ Chybí `available` ⇒ ⛔ NEDOSTUPNÉ (fail-closed), ⛔ ne „zapnuto".
      available: _bool(j['available']) ?? false,
      reasonCode: _str(j['reason_code']),
      enabled: _bool(j['enabled']) ?? false,
      consentGranted: _bool(consent['granted']),
      consentVersion: _str(consent['version']),
      identityExists: _bool(identity['exists']),
      donorIdShort: _str(identity['donor_id_short']),
      revocationCodeShown: _bool(identity['revocation_code_shown']),
      settings: settings,
      lastPackage: last is Map ? DonationPackage.fromJson(_map(last)) : null,
      nextDueAt: _date(j['next_due_at']),
      recipients: [
        for (final r in _list(j['recipients']))
          if (r is Map) DonationRecipient.fromJson(_map(r)),
      ],
      recipientsOverriddenByEnv:
          _bool(j['recipients_overridden_by_env']) ?? false,
      formatVersion: _str(j['format_version']),
      catalog: [
        for (final c in _list(j['categories_catalog']))
          if (c is Map && _str(c['key']) != null)
            DonationCategory.fromJson(_map(c)),
      ],
      dropboxConfigured: _bool(j['dropbox_configured']),
      lastSentAt: _date(j['last_sent_at']),
    );
  }

  final bool available;

  /// ❔ `null` = server důvod neuvedl ⇒ UI řekne „Nevíme proč" (DK11).
  final String? reasonCode;
  final bool enabled;
  final bool? consentGranted;
  final String? consentVersion;
  final bool? identityExists;
  final String? donorIdShort;
  final bool? revocationCodeShown;
  final DonationSettings settings;
  final DonationPackage? lastPackage;
  final DateTime? nextDueAt;
  final List<DonationRecipient> recipients;
  final bool recipientsOverriddenByEnv;
  final String? formatVersion;
  final List<DonationCategory> catalog;

  /// F9-S: je na serveru nastavená přijímací schránka?
  /// `null` = starší server (< 1.47.0) pole nezná ⇒ odesílat do schránky
  /// ⛔ neumí, tlačítka se neukážou (DK11: appka řekne proč).
  final bool? dropboxConfigured;

  /// F9-S (změna 25. 10. 2026 — po souhlasu odesílá server balíček sám
  /// 1× denně): kdy naposledy odešel balíček do schránky. `null` = zatím
  /// nic, nebo starší server pole nezná.
  final DateTime? lastSentAt;

  /// Server odesílá automaticky (darování zapnuté + schránka nastavená).
  bool get odesilaAutomaticky =>
      available && enabled && (dropboxConfigured ?? false);

  /// Člověk má (nebo měl) darování, které jde odvolat.
  bool get maDarovani =>
      enabled || (identityExists ?? false) || (consentGranted ?? false);

  /// Výběr kategorií pro průvodce.
  ///
  /// 🔒 Jádro ([kDonationCoreCategories]) je VŽDY zapnuté. Jinak má přednost
  /// uložený výběr uživatele (změna kategorií); bez něj výchozí stav
  /// z katalogu — ⛔ ale volitelné kategorie ([kDonationOptionalCategories])
  /// jsou VŽDY vypnuté, dokud je člověk sám nezapne (spec §5.3 Q1, H3).
  Map<String, bool> vychoziVyber() {
    final out = <String, bool>{};
    for (final c in catalog) {
      final ulozeno = settings.categories[c.key];
      if (c.povinna) {
        out[c.key] = true;
      } else if (ulozeno != null) {
        out[c.key] = ulozeno;
      } else {
        out[c.key] = c.volitelna ? false : c.defaultOn;
      }
    }
    return out;
  }

  int get vychoziInterval {
    final i = settings.intervalDays;
    return i != null && kDonationIntervals.contains(i)
        ? i
        : kDonationDefaultInterval;
  }
}

/// `POST /donation/preview`.
class DonationPreview {
  const DonationPreview({
    this.counts = const {},
    this.periodFrom,
    this.periodTo,
    this.removed = const [],
    this.previewText,
    this.sampleWindowDays,
  });

  factory DonationPreview.fromJson(dynamic raw) {
    final j = _map(raw);
    final period = _map(j['period']);
    return DonationPreview(
      counts: _counts(j['counts']),
      periodFrom: _str(period['from']),
      periodTo: _str(period['to']),
      removed: [
        for (final r in _list(j['removed']))
          if (_str(r) != null) _str(r)!,
      ],
      previewText:
          j['preview_text'] is String ? j['preview_text'] as String : null,
      sampleWindowDays: _int(j['sample_window_days']),
    );
  }

  final Map<String, int> counts;
  final String? periodFrom;
  final String? periodTo;
  final List<String> removed;
  final String? previewText;
  final int? sampleWindowDays;
}

/// `POST /donation/enable`.
class DonationEnableResult {
  const DonationEnableResult({
    this.enabled,
    this.donorId,
    this.revocationCode,
    this.revocationCodeAlreadyShown = false,
    this.nextDueAt,
  });

  factory DonationEnableResult.fromJson(dynamic raw) {
    final j = _map(raw);
    return DonationEnableResult(
      enabled: _bool(j['enabled']),
      donorId: _str(j['donor_id']),
      revocationCode: _str(j['revocation_code']),
      revocationCodeAlreadyShown:
          _bool(j['revocation_code_already_shown']) ?? false,
      nextDueAt: _date(j['next_due_at']),
    );
  }

  final bool? enabled;
  final String? donorId;

  /// ⭐ Server ho pošle jen 1× — appka ho ukáže a ⛔ nikam neloguje.
  final String? revocationCode;
  final bool revocationCodeAlreadyShown;
  final DateTime? nextDueAt;
}

/// `POST /donation/revoke`.
class DonationRevokeResult {
  const DonationRevokeResult({
    this.revoked,
    this.deletedPackages,
    this.revocationPackage,
    this.reasonCodeIfNull,
    this.donorId,
    this.revocationCode,
  });

  factory DonationRevokeResult.fromJson(dynamic raw) {
    final j = _map(raw);
    final p = j['revocation_package'];
    return DonationRevokeResult(
      revoked: _bool(j['revoked']),
      deletedPackages: _int(j['deleted_packages']),
      revocationPackage: p is Map ? DonationPackage.fromJson(_map(p)) : null,
      reasonCodeIfNull: _str(j['reason_code_if_null']),
      donorId: _str(j['donor_id']),
      revocationCode: _str(j['revocation_code']),
    );
  }

  final bool? revoked;

  /// ❔ `null` = server počet neuvedl (⛔ ne 0).
  final int? deletedPackages;
  final DonationPackage? revocationPackage;
  final String? reasonCodeIfNull;
  final String? donorId;
  final String? revocationCode;
}

/// F9-S: výsledek `POST /donation/packages/{id}/send` a
/// `POST /donation/revocation/send` (`{"status": "sent"|"already_sent",
/// "sent_at": ...}`).
class DonationSendResult {
  const DonationSendResult({this.status, this.sentAt});

  factory DonationSendResult.fromJson(dynamic raw) {
    final j = _map(raw);
    return DonationSendResult(
      status: _str(j['status']),
      sentAt: _date(j['sent_at']),
    );
  }

  /// `sent` | `already_sent` | ❔ cokoli jiného (novější server).
  final String? status;
  final DateTime? sentAt;

  bool get uzDrive => status == 'already_sent';
}

/// F9-S: `POST /donation/revocation/send` —
/// `{"revocation": {"status","sent_at"}|null, "reason_code_if_null",
/// "drops_deleted", "drops_not_found", "drops_failed"}`.
/// Čte tolerantně i plochý tvar `{"status","sent_at"}`. Chybějící počet
/// = `null` (⛔ ne 0, DK11).
class DonationRevocationSendResult {
  const DonationRevocationSendResult({
    this.revocation,
    this.reasonCodeIfNull,
    this.dropsDeleted,
    this.dropsNotFound,
    this.dropsFailed,
  });

  factory DonationRevocationSendResult.fromJson(dynamic raw) {
    final j = _map(raw);
    final DonationSendResult? rev;
    if (j['revocation'] is Map) {
      rev = DonationSendResult.fromJson(j['revocation']);
    } else if (j.containsKey('revocation')) {
      rev = null;
    } else if (_str(j['status']) != null) {
      rev = DonationSendResult.fromJson(j);
    } else {
      rev = null;
    }
    return DonationRevocationSendResult(
      revocation: rev,
      reasonCodeIfNull: _str(j['reason_code_if_null']),
      dropsDeleted: _int(j['drops_deleted']),
      dropsNotFound: _int(j['drops_not_found']),
      dropsFailed: _int(j['drops_failed']),
    );
  }

  /// `null` = odvolací zpráva neodešla ⇒ důvod v [reasonCodeIfNull].
  final DonationSendResult? revocation;
  final String? reasonCodeIfNull;
  final int? dropsDeleted;
  final int? dropsNotFound;
  final int? dropsFailed;

  bool get odeslano => revocation != null;
  bool get maPocty =>
      dropsDeleted != null || dropsNotFound != null || dropsFailed != null;
}

/// F9-S: jeden dokument z `GET /donation/documents`.
class DonationDocument {
  const DonationDocument({
    required this.id,
    required this.title,
    required this.bodyMarkdown,
  });

  factory DonationDocument.fromJson(Map<String, dynamic> j) => DonationDocument(
        id: _str(j['id']) ?? '?',
        title: _str(j['title']) ?? _str(j['id']) ?? '?',
        bodyMarkdown: j['body_markdown'] is String
            ? j['body_markdown'] as String
            : '',
      );

  final String id;
  final String title;
  final String bodyMarkdown;
}

/// F9-S: `GET /donation/documents?lang=` — návrhy právních textů.
class DonationDocuments {
  const DonationDocuments({
    this.status,
    this.version,
    this.documents = const [],
  });

  factory DonationDocuments.fromJson(dynamic raw) {
    final j = _map(raw);
    return DonationDocuments(
      status: _str(j['status']),
      version: _str(j['version']),
      documents: [
        for (final d in _list(j['documents']))
          if (d is Map) DonationDocument.fromJson(_map(d)),
      ],
    );
  }

  /// `draft` dnes. ⭐ Pruh „NÁVRH" zmizí jen, když server VÝSLOVNĚ řekne
  /// `approved` (chybějící / neznámý stav ⇒ pořád návrh, fail-safe).
  final String? status;
  final String? version;
  final List<DonationDocument> documents;

  bool get jeNavrh => status != 'approved';
}
