/// Katalog subtypů RYCHLÉHO inzulínu (Fiasp, NovoRapid, …).
///
/// PROČ SAMOSTATNÝ SOUBOR (2026-08-26): seznam žil jako privátní konstanta ve
/// `insulin_pens_page.dart`. Jakmile se na subtyp začal ptát i onboarding
/// wizard, hrozily dvě kopie téhož klinického katalogu, které se časem
/// rozejdou — a subtyp řídí parametry IOB modelu (DIA/peak), takže rozdíl mezi
/// obrazovkami by znamenal rozdíl v počítaném aktivním inzulínu.
///
/// ⚠️ Hodnoty (`value`) jsou WIRE hodnoty: ukládají se do `PenConfig
/// .insulinSubtype`, posílají se na server (`/pen-subtypes`) a čte je
/// `iob_calculator`. **Nepřejmenovávat** — jen přidávat.
library;

/// Jeden subtyp: strojová hodnota + popisek pro uživatele.
typedef InsulinSubtypeOption = ({String value, String label});

/// Nabídka do dropdownu (dlouhé popisky — pro Nastavení).
///
/// ⭐ B7 (2. 10. 2026): popisky už NEUVÁDĚJÍ DIA/peak — parametry aktivního
/// inzulinu jsou od B7 nastavitelné pro každého uživatele (Nastavení →
/// Inzulín a pera → „Aktivní inzulin (pokročilé)"); natvrdo napsaná čísla by
/// u nových uživatelů (Loop 6 h) lhala.
const List<InsulinSubtypeOption> kInsulinSubtypeOptions = [
  (value: 'fiasp', label: 'Fiasp / Faster Aspart'),
  (value: 'novorapid', label: 'NovoRapid / Aspart'),
  (value: 'humalog', label: 'Humalog / Lispro'),
  (value: 'apidra', label: 'Apidra / Glulisine'),
  (value: 'lyumjev', label: 'Lyumjev / Ultra-rapid Lispro'),
  (value: 'other', label: 'Jiný rychlý inzulín'),
];

/// Zkrácené popisky (badge v seznamu per, wizard).
const Map<String, String> kInsulinSubtypeShortLabel = {
  'fiasp': 'Fiasp',
  'novorapid': 'NovoRapid',
  'humalog': 'Humalog',
  'apidra': 'Apidra',
  'lyumjev': 'Lyumjev',
  'other': 'Jiný',
};
