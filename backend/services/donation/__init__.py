"""F9 Darování dat — exportér pseudonymizovaných balíčků (spec §5).

⭐ Server balíčky jen CHYSTÁ do odchozí složky — ⛔ žádný HTTP klient, SMTP,
upload (hlídá test H-4 přes AST). ⭐ Výchozí VYPNUTO.
⛔ Výpočet dávky / IOB / alarmy beze změny — balík data jen ČTE.

⚠️ Tenhle ``__init__`` je schválně lehký (jen konstanty): importuje ho router
i plánovač a ⛔ nesmí táhnout ``pyrage`` (ten se importuje líně v ``balicek``).
"""
#: 1.1.0 (F9-M, 25. 10. 2026): nové soubory subject.json / body.json a nepovinná
#: pole (meta.contact, manifest.household_id) — minor, importér major 1 přijme.
#: 1.2.0 (B-7, 3. 11. 2026): meta.conversion_factor const 18.0182 -> 18.0 (10c4a4e3, 27. 10.) — minor.
#: ⛔ Žádný skutečný balíček 1.1.0 neodešel (darování vypnuté) ⇒ importér nic starého nedostane.
FORMAT_VERSION = "1.2.0"
EXPORTER_VERSION = "1.0.0"
