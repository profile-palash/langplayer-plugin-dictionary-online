# Changelog

## 1.0.1 - 2027-01-01

- Manifest-only update for LangPlayer's pluggable add-on core: this
  add-on now declares its category, capabilities, languages/hosts,
  sign-in needs, setup and settings schema version 2 in `plugin.json`.
  No behaviour change; it still works with LangPlayer 0.1.16.

## 1.0.0 - 2026-12-30

- First release: online dictionary add-on for LangPlayer (plugin
  type `dictionary`, id `org.langplayer.dictionary.online`).
- English words are looked up on dictionaryapi.dev with a Wiktionary
  fallback; other languages go straight to Wiktionary — the same
  logic that used to live in the LangPlayer core, moved out so a
  service change needs only an add-on update.
- Answers are capped (3 entries, 2 definitions each, plain text
  only) and failures are plain messages: no meaning found, or check
  your internet.
