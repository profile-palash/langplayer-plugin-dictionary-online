# Online dictionary add-on for LangPlayer

Look up a clicked word online: English words on
[dictionaryapi.dev](https://dictionaryapi.dev), every other language
(and English words the first service does not know) on
[Wiktionary](https://en.wiktionary.org). This is the lookup that used
to live in the LangPlayer core, now in its own add-on (plugin type
`dictionary`) so a service change needs only an add-on update, not a
LangPlayer release.

It is installed from inside LangPlayer under **Settings → Add-ons**;
there is nothing to install by hand. Offline dictionary packs still
answer first when one is installed, and **Use offline dictionary
only** still means no online service is asked at all.

## Privacy

Only the word you click and its language are sent, to the dictionary
service named above. Nothing about your video, saved words, or
computer is sent. This program runs only for one lookup, then exits;
it uses no memory while you watch.

## For developers

LangPlayer sends one JSON request on stdin and reads one JSON reply
on stdout (contract in the LangPlayer desktop repo, `docs/PLUGINS.md`):

```json
{"action": "setup"}
{"action": "lookup", "word": "serendipity", "lang": "en", "settings": {}}
```

A found word replies `{"ok": true, "phonetic", "source", "entries":
[{"pos", "definitions", "examples"}]}` — at most 3 entries with 2
definitions each, every text capped. Failures reply
`{"ok": false, "error": "<plain text>", "message": "<same>"}`.

Run the tests (they use a local fake dictionary server, no network):

```sh
python3 -m unittest test_plugin -v
```

Build the release zip and `latest.json`:

```sh
python3 make_release.py
```

## Licence

MIT — see `LICENSE`. Definitions come from dictionaryapi.dev and
Wiktionary (CC BY-SA); this add-on only asks and shows them.

## Add-on contract

`plugin.json` declares this add-on's category, capabilities,
languages/hosts, sign-in needs, setup and settings schema version 2
for LangPlayer's pluggable add-on core. The older fields stay, so
LangPlayer 0.1.16 keeps working with it.
