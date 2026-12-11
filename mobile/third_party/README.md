# `mobile/third_party/` — vendorované (forkované) balíčky

> ⛔ Nic tady **není** nepořádek k úklidu. Každá složka je **vědomá kopie**
> cizího balíčku s naší opravou, nasazená přes `dependency_overrides`
> v `mobile/pubspec.yaml`. ⛔ Nemazat, nepřepisovat „čerstvým upstreamem".

| Složka | Upstream | Proč fork | Jak zopakovat po upgradu |
|---|---|---|---|
| `glucobite_alarm/` | ⭐ **vlastní** plugin (ne fork), 1.50.0 | přehrávač alarmu „hraje dokola“ (zvuk budíku + vibrace), který nepřeruší cizí upozornění; musí být plugin, aby se zaregistroval i v isolátu služby na pozadí | nic — je náš (`pubspec.yaml` → `glucobite_alarm: path:`) |
| `health/` | `health` **13.3.1** (pub.dev) | nativní `scope.launch` bez `try/catch` + scope bez `CoroutineExceptionHandler` ⇒ pád **celého procesu i s hypo alarmy** (upstream PR #508 otevřený) | `health/README-GLUCOBITE-FORK.md`, kapitola 4 |

⭐ Jak poznat, že fork platí: `health/README-GLUCOBITE-FORK.md`, kapitola 3 (po `flutter pub get`
má `pubspec.lock` u `health` `source: path`). Sestavení APK: [`docs/navody/apk-sestaveni/NAVOD.md`](../../docs/navody/apk-sestaveni/NAVOD.md).
