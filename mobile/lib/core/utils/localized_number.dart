/// FOOD01 / Q2i (audit 2026-09-25): JEDEN parser čísel pro vstupy, které
/// vstupují do výpočtu dávky (porce, gramy, sacharidy).
///
/// Proč existuje: `double.tryParse('0,5')` vrátí `null` a formuláře si pak
/// potichu nechaly PŘEDCHOZÍ číslo. Rychlé přidání: porce „0,5“ pizzy
/// (80 g na porci), ICR 10 ⇒ appka počítala **8 U místo 4 U**.
///
/// Rozhodnutí majitele (Q2i ✅): *čárka i tečka; nesmyslný vstup zablokuje
/// tlačítko s hláškou; na všech 4 místech* (rychlé přidání, detail jídla,
/// karta potraviny z DB, úprava v historii).
///
/// ⛔ Nic se nedoplňuje ani „neopravuje“ — co není jednoznačné kladné číslo,
/// je `null` a volající MUSÍ zablokovat uložení.
library;

import 'package:mobile/core/utils/l10n_bez_kontextu.dart';

final RegExp _tvarCisla = RegExp(r'^(\d+([.,]\d+)?|[.,]\d+)$');

/// Kladné konečné číslo z textu, který psal člověk.
///
/// * `'12,5'` i `'12.5'` ⇒ `12.5`; `',5'` ⇒ `0.5`; okolní mezery nevadí.
/// * prázdné, `'0'`, záporné, `'1,2.3'`, `'12,'`, `'abc'` ⇒ `null`.
double? parseLocalizedPositive(String? input) =>
    parseLocalizedNumber(input);

/// Jako [parseLocalizedPositive]; s [nulaPovolena] projde i `0` (např.
/// sacharidy u jídla, které žádné nemá). Záporné číslo nikdy.
double? parseLocalizedNumber(String? input, {bool nulaPovolena = false}) {
  if (input == null) return null;
  final text = input.trim();
  if (text.isEmpty) return null;
  if (!_tvarCisla.hasMatch(text)) return null;
  final value = double.tryParse(text.replaceAll(',', '.'));
  if (value == null || !value.isFinite || value < 0) return null;
  if (value == 0 && !nulaPovolena) return null;
  return value;
}

/// Hláška u pole s neplatným číslem (jedna věta pro všechna místa).
/// Česká výchozí podoba (= ARB cs `invalidPositiveNumber`); obrazovky berou
/// [neplatneCisloHlaska] v jazyce aplikace.
const String kNeplatneCisloHlaska =
    'Zadejte kladné číslo, např. 0,5';

/// [kNeplatneCisloHlaska] v jazyce aplikace (ARB `invalidPositiveNumber`).
String get neplatneCisloHlaska => l10nBezKontextu().invalidPositiveNumber;

/// Text chyby pro `InputDecoration.errorText`, nebo `null`, když je vstup
/// v pořádku.
///
/// [prazdnePovoleno] = pole je nepovinné (např. sacharidy u jídla, které je
/// nezná) — prázdné pak NENÍ chyba, ale nesmysl ano.
String? chybaLokalizovanehoCisla(
  String? input, {
  bool prazdnePovoleno = false,
  bool nulaPovolena = false,
}) {
  final text = input?.trim() ?? '';
  if (text.isEmpty) return prazdnePovoleno ? null : neplatneCisloHlaska;
  return parseLocalizedNumber(text, nulaPovolena: nulaPovolena) == null
      ? neplatneCisloHlaska
      : null;
}

/// 🔴 DK11 / N10 kolo 3 (31. 10. 2026, majitel „oprav vsecko“): gramáž
/// sacharidů na kus léčby hypo (Nastavení i průvodce). Dřív `double.tryParse`
/// ⇒ „abc“ (i „0“) se POTICHU uložilo jako „gramáž neznámá“. Teď: prázdné =
/// neuvedeno (jako dřív — hodnota se nesmí uhodnout), jinak kladné číslo
/// s čárkou i tečkou; nesmysl ⇒ chyba u pole a zablokované uložení.
String? chybaGramuLecbyHypo(String? text) =>
    chybaLokalizovanehoCisla(text, prazdnePovoleno: true);

/// Gramáž k uložení: `null` jen u PRÁZDNÉHO pole (neuvedeno).
/// ⚠️ Volat až po [chybaGramuLecbyHypo] == `null`.
double? gramyLecbyHypoZTextu(String? text) =>
    (text ?? '').trim().isEmpty ? null : parseLocalizedPositive(text);
