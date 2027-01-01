#!/usr/bin/env python3
"""Online dictionary add-on for LangPlayer (plugin type "dictionary").

LangPlayer sends one JSON request on stdin and reads one JSON reply on
stdout, then this program exits -- nothing stays running and no memory
is used while you watch:

    {"action": "setup"}
    {"action": "lookup", "word": "serendipity", "lang": "en",
     "settings": {}}

English words are looked up on dictionaryapi.dev first; when it has no
answer (and for every other language) Wiktionary is asked instead.
This is the lookup that used to live in the LangPlayer core, moved
into its own add-on so a service change needs only an add-on update,
not a LangPlayer release. Only the clicked word is sent online.

A found word replies:

    {"ok": true, "phonetic": "/.../", "source": "Online dictionary",
     "entries": [{"pos": "noun", "definitions": ["..."],
                  "examples": ["..."]}]}

Failures reply {"ok": false, "error": "<plain text>",
"message": "<same>"}; the "message" copy is what LangPlayer's plugin
runner shows the user. Everything returned is capped (at most 3
entries, 2 definitions each) so a huge or broken answer can never
flood the word window.
"""

import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

DICTIONARY_BASE = "https://api.dictionaryapi.dev/api/v2/entries/en"
WIKTIONARY_BASE = "https://en.wiktionary.org/api/rest_v1/page/definition"
USER_AGENT = "LangPlayer online dictionary add-on v1.0.1"
TIMEOUT_SECONDS = 10
MAX_WORD_CHARS = 100
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_ENTRIES = 3
MAX_DEFINITIONS = 2
MAX_PHONETIC_CHARS = 200
MAX_POS_CHARS = 60
MAX_TEXT_CHARS = 1000
SOURCE = "Online dictionary"
_TAGS = re.compile(r"<[^>]+>")
_LANG = re.compile(r"^[a-z]{2,3}$")


class DictionaryError(Exception):
    """A failure whose text is plain language and safe to show the user."""


def _settings(request):
    settings = request.get("settings")
    return settings if isinstance(settings, dict) else {}


def _base_url(settings, key, default):
    # Test hook only: LangPlayer passes just the declared settings
    # fields (this add-on declares none), so a real install always
    # uses the official addresses. Only a loopback override is
    # accepted, so a stray setting can never redirect lookups.
    base = settings.get(key)
    base = base.strip().rstrip("/") if isinstance(base, str) else ""
    if base.startswith(("http://127.0.0.1", "http://localhost")):
        return base
    return default


def _clean(value, limit=MAX_TEXT_CHARS):
    if not isinstance(value, str):
        return ""
    text = html.unescape(_TAGS.sub("", value)).strip()
    return text[:limit]


def _entry(pos, pairs, later_examples):
    """One capped entry from (definition, example) pairs.

    Shown definitions are capped at 2; examples from later
    definitions are kept so they can be shown when the shown ones
    have none (the behaviour the core lookup had).
    """
    definitions = [definition for definition, _ in pairs[:MAX_DEFINITIONS]]
    examples = [example for _, example in pairs[:MAX_DEFINITIONS]]
    if not any(examples):
        added = 0
        for example in later_examples:
            if added >= MAX_DEFINITIONS:
                break
            if example and example not in examples:
                examples.append(example)
                added += 1
    return {
        "pos": _clean(pos, MAX_POS_CHARS),
        "definitions": definitions,
        "examples": examples,
    }


def _fetch_json(url):
    """GET JSON, returning (data, reachable).

    ``data`` is None when the service answered without a usable
    result (not found, empty, unreadable); ``reachable`` is False
    only when the service could not be reached at all, so the caller
    can tell "no such word" apart from "no connection".
    """
    request = urllib.request.Request(url)
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", USER_AGENT)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as reply:
            body = reply.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError:
        return None, True
    except (urllib.error.URLError, TimeoutError, OSError):
        return None, False
    if len(body) > MAX_RESPONSE_BYTES:
        return None, True
    try:
        return json.loads(body.decode("utf-8", "replace")), True
    except ValueError:
        return None, True


def _dictionary_api(settings, word):
    """English lookup on dictionaryapi.dev; (result, reachable)."""
    base = _base_url(settings, "dictionaryBaseUrl", DICTIONARY_BASE)
    url = base + "/" + urllib.parse.quote(word, safe="")
    data, reachable = _fetch_json(url)
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        return None, reachable
    first = data[0]
    phonetic = _clean(first.get("phonetic"), MAX_PHONETIC_CHARS)
    for item in first.get("phonetics") or []:
        if phonetic:
            break
        if isinstance(item, dict):
            phonetic = _clean(item.get("text"), MAX_PHONETIC_CHARS)
    entries = []
    for meaning in first.get("meanings") or []:
        if len(entries) >= MAX_ENTRIES:
            break
        if not isinstance(meaning, dict):
            continue
        pairs = []
        later = []
        for item in meaning.get("definitions") or []:
            if not isinstance(item, dict):
                continue
            definition = _clean(item.get("definition"))
            if not definition:
                continue
            example = _clean(item.get("example"))
            if len(pairs) < MAX_DEFINITIONS:
                pairs.append((definition, example))
            elif example:
                later.append(example)
        if pairs:
            entries.append(_entry(meaning.get("partOfSpeech"), pairs, later))
    if not entries:
        return None, reachable
    return {"ok": True, "phonetic": phonetic, "source": SOURCE,
            "entries": entries}, reachable


def _wiktionary(settings, word, lang):
    """Wiktionary lookup for any language; (result, reachable)."""
    base = _base_url(settings, "wiktionaryBaseUrl", WIKTIONARY_BASE)
    url = base + "/" + urllib.parse.quote(word, safe="")
    data, reachable = _fetch_json(url)
    if not isinstance(data, dict) or not data:
        return None, reachable
    # Entries are grouped by language code; prefer the study language.
    items = data.get(lang)
    if not isinstance(items, list) or not items:
        items = next((v for v in data.values() if isinstance(v, list)), [])
    entries = []
    for item in items:
        if len(entries) >= MAX_ENTRIES:
            break
        if not isinstance(item, dict):
            continue
        pairs = []
        later = []
        for defn in item.get("definitions") or []:
            if not isinstance(defn, dict):
                continue
            definition = _clean(defn.get("definition"))
            if not definition:
                continue
            examples = []
            for example in defn.get("parsedExamples") or []:
                if isinstance(example, dict):
                    examples.append(_clean(example.get("example")))
            for example in defn.get("examples") or []:
                examples.append(_clean(example))
            examples = [example for example in examples if example]
            if len(pairs) < MAX_DEFINITIONS:
                pairs.append((definition, examples[0] if examples else ""))
            else:
                later.extend(examples)
        if pairs:
            entries.append(_entry(item.get("partOfSpeech"), pairs, later))
    if not entries:
        return None, reachable
    return {"ok": True, "phonetic": "", "source": SOURCE,
            "entries": entries}, reachable


def lookup(request):
    settings = _settings(request)
    word = request.get("word")
    word = word.strip().lower() if isinstance(word, str) else ""
    if not word or len(word) > MAX_WORD_CHARS or not any(c.isalpha() for c in word):
        raise DictionaryError("That word could not be looked up.")
    if any(ord(c) < 32 for c in word):
        raise DictionaryError("That word could not be looked up.")
    lang = request.get("lang")
    lang = lang.strip().lower().replace("_", "-").split("-")[0] \
        if isinstance(lang, str) else ""
    if not _LANG.match(lang):
        lang = "en"
    reachable = True
    # dictionaryapi.dev is English-only; Wiktionary covers every
    # language and is the fallback when the first has no answer.
    if lang == "en":
        result, reachable = _dictionary_api(settings, word)
        if result is not None:
            return result
    result, wiki_reachable = _wiktionary(settings, word, lang)
    if result is not None:
        return result
    if not reachable and not wiki_reachable:
        raise DictionaryError(
            "Could not reach the online dictionary. "
            "Check your internet and try again."
        )
    raise DictionaryError("No meaning found for that word.")


def main():
    try:
        request = json.load(sys.stdin)
    except ValueError:
        request = {}
    action = request.get("action") if isinstance(request, dict) else None
    try:
        if action == "setup":
            reply = {"ok": True}
        elif action == "lookup":
            reply = lookup(request)
        else:
            raise DictionaryError("Unknown request.")
    except DictionaryError as error:
        reply = {"ok": False, "error": str(error), "message": str(error)}
    sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
