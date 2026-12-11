/// 🩺 RUN9b N (10. 11. 2026): dostane se lékař k odkazu na report?
///
/// Odkaz na zprávu (`/report/<token>`) staví server z `PUBLIC_BASE_URL`, a
/// když není nastavená, z adresy, přes kterou se telefon připojil
/// (`backend/routers/export_report.py` `_verejna_adresa_reportu`). Lékař ho
/// otevře jen tehdy, když je ta adresa dosažitelná z internetu.
///
/// ⭐ Čistá funkce bez sítě: rozhoduje jen podle tvaru adresy v odkazu.
/// ⛔ Nic neověřuje proti internetu (žádné nové spojení) — proto texty v appce
/// říkají „nejspíš“. Výsledek slouží jen k upozornění, ⛔ nic neblokuje.
library;

/// Odhad, odkud je odkaz na report dosažitelný.
enum DosahOdkazuReportu {
  /// Veřejná adresa (VPS, doma s veřejnou IP, Cloudflare Tunnel…).
  verejny,

  /// Adresa Tailscale `100.64.0.0/10` nebo `fd7a:115c:a1e0::/48` —
  /// jen zařízení v síti Tailscale.
  tailnetIp,

  /// Jméno `*.ts.net` — v síti Tailscale; veřejně jen se zapnutým Funnel.
  tsNet,

  /// Domácí / místní síť (192.168.x.x, 10.x, 172.16–31.x, `.local`,
  /// `localhost`, jméno bez tečky…).
  domaciSit,

  /// Odkaz nemá adresu serveru (relativní `/report/…`, prázdný, nečitelný).
  bezAdresy,
}

const _mistniKonce = <String>[
  '.local',
  '.localhost',
  '.lan',
  '.home',
  '.home.arpa',
  '.internal',
  '.localdomain',
];

/// Odhadne dosah odkazu [reportUrl] (tak, jak ho vrátil server).
DosahOdkazuReportu odhadDosahuOdkazuReportu(String? reportUrl) {
  final text = (reportUrl ?? '').trim();
  if (text.isEmpty) return DosahOdkazuReportu.bezAdresy;
  final uri = Uri.tryParse(text);
  if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
    return DosahOdkazuReportu.bezAdresy;
  }
  var host = uri.host.toLowerCase();
  if (host.endsWith('.')) host = host.substring(0, host.length - 1);
  if (host.startsWith('[') && host.endsWith(']')) {
    host = host.substring(1, host.length - 1);
  }

  // IPv6 (Uri.host vrací adresu bez hranatých závorek).
  if (host.contains(':')) return _dosahIpv6(host);

  final ipv4 = _ipv4(host);
  if (ipv4 != null) return _dosahIpv4(ipv4);

  if (host == 'localhost') return DosahOdkazuReportu.domaciSit;
  if (host.endsWith('.ts.net')) return DosahOdkazuReportu.tsNet;
  for (final konec in _mistniKonce) {
    if (host.endsWith(konec)) return DosahOdkazuReportu.domaciSit;
  }
  // Jméno bez tečky (např. `nas`, `glucobite`) zná jen domácí síť.
  if (!host.contains('.')) return DosahOdkazuReportu.domaciSit;
  return DosahOdkazuReportu.verejny;
}

List<int>? _ipv4(String host) {
  final casti = host.split('.');
  if (casti.length != 4) return null;
  final cisla = <int>[];
  for (final c in casti) {
    final n = int.tryParse(c);
    if (n == null || n < 0 || n > 255 || c.isEmpty) return null;
    cisla.add(n);
  }
  return cisla;
}

DosahOdkazuReportu _dosahIpv4(List<int> ip) {
  final a = ip[0];
  final b = ip[1];
  if (a == 100 && b >= 64 && b <= 127) return DosahOdkazuReportu.tailnetIp;
  if (a == 10 || a == 127 || a == 0) return DosahOdkazuReportu.domaciSit;
  if (a == 172 && b >= 16 && b <= 31) return DosahOdkazuReportu.domaciSit;
  if (a == 192 && b == 168) return DosahOdkazuReportu.domaciSit;
  if (a == 169 && b == 254) return DosahOdkazuReportu.domaciSit;
  return DosahOdkazuReportu.verejny;
}

DosahOdkazuReportu _dosahIpv6(String host) {
  final h = host.split('%').first; // zóna `fe80::1%wlan0`
  if (h == '::1' || h == '::') return DosahOdkazuReportu.domaciSit;
  if (h.startsWith('fd7a:115c:a1e0:')) return DosahOdkazuReportu.tailnetIp;
  final prvni = h.split(':').first;
  final n = int.tryParse(prvni.isEmpty ? '0' : prvni, radix: 16);
  if (n == null) return DosahOdkazuReportu.bezAdresy;
  if ((n & 0xfe00) == 0xfc00) return DosahOdkazuReportu.domaciSit; // fc00::/7
  if ((n & 0xffc0) == 0xfe80) return DosahOdkazuReportu.domaciSit; // fe80::/10
  return DosahOdkazuReportu.verejny;
}
