# In-game menu translations

Written by `python -I scripts/menu_i18n.py --report docs/menu-translations.md`. 940 texts a language.

| Language | Code | Translated | Same as English on purpose | Missing | Native-speaker review |
|---|---|---|---|---|---|
| Português (Brasil) | pt-BR | 904 | 36 | 0 | needed |
| Español (Latinoamérica) | es-419 | 913 | 27 | 0 | needed |
| Español (España) | es | 915 | 25 | 0 | needed |
| Français | fr | 908 | 32 | 0 | needed |
| Deutsch | de | 901 | 39 | 0 | needed |
| Italiano | it | 907 | 33 | 0 | needed |
| Nederlands | nl | 883 | 57 | 0 | needed |
| Polski | pl | 913 | 27 | 0 | needed |
| Русский | ru | 933 | 7 | 0 | needed |
| 日本語 | ja | 928 | 12 | 0 | needed |
| 한국어 | ko | 932 | 8 | 0 | needed |
| 简体中文 | zh-Hans | 928 | 12 | 0 | needed |
| 繁體中文 | zh-Hant | 928 | 12 | 0 | needed |
| Português (Portugal) | pt-PT | 916 | 24 | 0 | needed |

Coverage says a text exists, not that it reads well. Every table is machine-made and none has been checked by a native speaker: corrections are one line each in `gpu/vk/menu_i18n.h`.

Intentionally the same in every language (product names, button and key labels, units): see `[term]` in `scripts/menu_i18n_allow.txt`.
