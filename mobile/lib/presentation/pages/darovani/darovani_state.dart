import 'package:mobile/data/models/donation_models.dart';

/// Fáze načítání stránky stavu darování.
enum DarovaniFaze { nacitani, nacteno, chyba }

/// Stav stránky „Darování dat".
///
/// ⭐ DK11: při chybě drží [kodChyby] (kód důvodu pro `darovani_duvody.dart`),
/// ⛔ nikdy prázdný stav bez vysvětlení.
class DarovaniState {
  const DarovaniState({
    this.faze = DarovaniFaze.nacitani,
    this.status,
    this.balicky = const [],
    this.kodChyby,
    this.pracuje = false,
    this.kodVTelefonu = false,
  });

  final DarovaniFaze faze;
  final DonationStatus? status;
  final List<DonationPackage> balicky;

  /// Kód důvodu, proč se stav nenačetl (`server_unsupported`, `spojeni`…).
  final String? kodChyby;

  /// Probíhá akce (pauza, stavba, odvolání…) ⇒ tlačítka zašedlá.
  final bool pracuje;

  /// Odvolací kód je uložený v zabezpečeném úložišti telefonu.
  final bool kodVTelefonu;

  bool get serverNezna => kodChyby == kDonationServerUnsupported;

  DarovaniState copyWith({
    DarovaniFaze? faze,
    DonationStatus? status,
    List<DonationPackage>? balicky,
    String? kodChyby,
    bool smazatChybu = false,
    bool? pracuje,
    bool? kodVTelefonu,
  }) =>
      DarovaniState(
        faze: faze ?? this.faze,
        status: status ?? this.status,
        balicky: balicky ?? this.balicky,
        kodChyby: smazatChybu ? null : (kodChyby ?? this.kodChyby),
        pracuje: pracuje ?? this.pracuje,
        kodVTelefonu: kodVTelefonu ?? this.kodVTelefonu,
      );
}

/// Výsledek akce na stránce: buď OK, nebo kód důvodu (DK11).
class DarovaniVysledek<T> {
  const DarovaniVysledek.ok(T this.hodnota) : kodChyby = null;
  const DarovaniVysledek.chyba(String this.kodChyby) : hodnota = null;

  final T? hodnota;
  final String? kodChyby;

  bool get jeOk => kodChyby == null;
}
