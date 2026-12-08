# In-game menu translations

Written by `python -I scripts/menu_i18n.py --report docs/menu-translations.md`. 900 texts a language.

| Language | Code | Translated | Same as English on purpose | Missing | Native-speaker review |
|---|---|---|---|---|---|
| Português (Brasil) | pt-BR | 864 | 36 | 0 | needed |
| Español (Latinoamérica) | es-419 | 873 | 27 | 0 | needed |
| Español (España) | es | 875 | 25 | 0 | needed |
| Français | fr | 869 | 31 | 0 | needed |
| Deutsch | de | 863 | 37 | 0 | needed |
| Italiano | it | 867 | 33 | 0 | needed |
| Nederlands | nl | 844 | 56 | 0 | needed |
| Polski | pl | 873 | 27 | 0 | needed |
| Русский | ru | 893 | 7 | 0 | needed |
| 日本語 | ja | 888 | 12 | 0 | needed |
| 한국어 | ko | 892 | 8 | 0 | needed |
| 简体中文 | zh-Hans | 888 | 12 | 0 | needed |
| 繁體中文 | zh-Hant | 888 | 12 | 0 | needed |

Coverage says a text exists, not that it reads well. Every table is machine-made and none has been checked by a native speaker: corrections are one line each in `gpu/vk/menu_i18n.h`.

Intentionally the same in every language (product names, button and key labels, units): see `[term]` in `scripts/menu_i18n_allow.txt`.
