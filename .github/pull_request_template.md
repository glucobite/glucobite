## Co a proč

<!-- Jedna věta: co se mění a proč. Odkaz na issue. -->

## Kontrola

- [ ] Každý commit má `Signed-off-by:` (`git commit -s`, DCO — viz CONTRIBUTING.md).
- [ ] Nový / upravený test: **bez opravy spadne, s opravou projde**.
- [ ] Žádné testy ani pravidla lintu jsem nevypnul(a) ani nepřeskočil(a).
- [ ] Žádná tajemství, zdravotní data, jména ani adresy serverů (ani v testech a snímcích).
- [ ] ⚠️ Mění se **výpočet dávky / IOB / sacharidů** nebo **alarmy**? → napište to sem výslovně, s modelovou situací
      „dřív / teď“. Takové změny projdou jen po kontrole správcem (CONTRIBUTING.md).
- [ ] Mění se text upozornění nebo návrhu dávky? → uveďte starý a nový význam.
- [ ] Dopad na starší aplikaci / server / hodinky (nekompatibilita varuje, neblokuje).
- [ ] Část změny vytvořila AI (autor PR je člověk a rozumí každému řádku — viz AGENTS.md).

## Jak jsem to ověřil(a)

<!-- příkazy (ruff, pytest, flutter analyze / test) a výsledek -->
