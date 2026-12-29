# Catalog categories

`SkinDatabase.category_of` and `_categorize_items` resolve item ownership, prefab, slot, type and asset information. Ordered rules live in [database.py](../chameleon/database.py). [catalog.py](../chameleon/catalog.py) filters display entries. Raw definitions remain available to the builder. [Selection migration](../chameleon/selection.py) uses the current category and slot rules when loading saved picks.

| Group | Visible categories | Details |
|---|---|---|
| Heroes | Wearables, persona parts, ability effects, supported gems and kinetics | A localized slot label never replaces its internal ID. Hidden helper components can still contribute assets. |
| Map | Weather, terrain, shaders, towers, creeps, ancients, Roshan, tormentors | Checks include prefab suffixes, effects and type tokens. Some are keyword matches. |
| Items | Wards, couriers, courier effects, pets, emblems | A courier model and its effect are separate choices. One courier effect can be active. A pet effigy belongs with pets. |
| Effects | Head, teleport, blink, death, streak, multikill banners | Team teleports require a start and end particle pair. They share the regular teleport slot. Duplicate pairs collapse to one choice. |
| Interface | HUD, cursors, loading screens, versus | Cursor packs also use loose files. Unavailable images do not remove an otherwise valid pick. |
| Sound | Music, mega-kills, announcers | Mega-kills are classified before announcers. Both use the same prefab, so each speaker goes on its own default slot (`mega_kills` or `announcer`) and retains its own response rules. Multikill banners are visual effects. |

Some categories need a base item when the game supplies no suitable default. The builder combines the base-item policy (`auto`, `create`, `replace`) with the effect target (`slot`, `hero`, `both`). Inspect **Settings → Last result** for the actual targets. A catalog match alone cannot establish in-game rendering.

See [inspection commands](DEVELOPERS.md). Add a real example and a regression test when changing a rule.
