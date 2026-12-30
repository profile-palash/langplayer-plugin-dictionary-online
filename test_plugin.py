"""Tests for the online dictionary add-on.

A local fake server stands in for dictionaryapi.dev and Wiktionary
(the add-on's hidden loopback base-url settings point at it), so the
tests need no network.
"""

import json
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent

DICT_BODY = [{
    "word": "brave",
    "phonetic": "",
    "phonetics": [{"text": "/breɪv/"}],
    "meanings": [
        {"partOfSpeech": "adjective", "definitions": [
            {"definition": "Ready to face danger.", "example": ""},
            {"definition": "Bold.", "example": ""},
            {"definition": "A third, capped away.",
             "example": "A brave knight."},
        ]},
        {"partOfSpeech": "noun", "definitions": [
            {"definition": "A brave person.", "example": "The brave stood."},
        ]},
        {"partOfSpeech": "verb", "definitions": [
            {"definition": "To face.", "example": "Brave the storm."},
        ]},
        {"partOfSpeech": "extra", "definitions": [
            {"definition": "Capped away entirely.", "example": ""},
        ]},
    ],
}]

WIKI_BODY = {
    "es": [{"partOfSpeech": "Adjective", "definitions": [
        {"definition": "Valiente <b>sin miedo</b>.",
         "parsedExamples": [{"example": "Un hombre <i>valiente</i>."}]},
        {"definition": "Segunda acepción.", "examples": ["Otro ejemplo."]},
    ]}],
    "en": [{"partOfSpeech": "Noun", "definitions": [
        {"definition": "English fallback entry.", "examples": []},
    ]}],
}


class FakeDictionary(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def _json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        FakeDictionary.seen.append(self.path)
        if self.path == "/dict/brave":
            self._json(200, DICT_BODY)
        elif self.path.startswith("/dict/"):
            self._json(404, {"title": "No Definitions Found"})
        elif self.path in ("/wiki/valiente", "/wiki/brave"):
            self._json(200, WIKI_BODY)
        elif self.path == "/wiki/empty":
            self._json(200, {})
        else:
            self._json(404, {})


class DictionaryPluginTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeDictionary)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def run_plugin(self, request, with_server=True):
        request = dict(request)
        settings = dict(request.get("settings") or {})
        if with_server:
            settings.setdefault("dictionaryBaseUrl", self.base + "/dict")
            settings.setdefault("wiktionaryBaseUrl", self.base + "/wiki")
        request["settings"] = settings
        done = subprocess.run(
            [sys.executable, str(ROOT / "main.py")],
            input=json.dumps(request), capture_output=True, text=True,
            timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_setup(self):
        self.assertEqual(self.run_plugin({"action": "setup"}), {"ok": True})

    def test_english_lookup_caps_and_phonetic(self):
        reply = self.run_plugin(
            {"action": "lookup", "word": " Brave ", "lang": "en-US"})
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["phonetic"], "/breɪv/")
        self.assertEqual(reply["source"], "Online dictionary")
        self.assertEqual(len(reply["entries"]), 3)  # capped
        first = reply["entries"][0]
        self.assertEqual(first["pos"], "adjective")
        self.assertEqual(len(first["definitions"]), 2)  # capped
        # Example from a later definition fills the empty examples.
        self.assertIn("A brave knight.", first["examples"])

    def test_english_falls_back_to_wiktionary(self):
        FakeDictionary.seen.clear()
        # "valiente" is not in the fake dictionaryapi, only Wiktionary.
        reply = self.run_plugin(
            {"action": "lookup", "word": "valiente", "lang": "en"})
        self.assertTrue(reply["ok"])
        self.assertEqual(FakeDictionary.seen,
                         ["/dict/valiente", "/wiki/valiente"])

    def test_other_language_uses_wiktionary_only(self):
        FakeDictionary.seen.clear()
        reply = self.run_plugin(
            {"action": "lookup", "word": "valiente", "lang": "es"})
        self.assertTrue(reply["ok"])
        self.assertEqual(FakeDictionary.seen, ["/wiki/valiente"])
        entry = reply["entries"][0]
        self.assertEqual(entry["pos"], "Adjective")  # study language first
        self.assertEqual(entry["definitions"][0], "Valiente sin miedo.")
        self.assertEqual(entry["examples"][0], "Un hombre valiente.")

    def test_not_found_is_plain(self):
        reply = self.run_plugin(
            {"action": "lookup", "word": "empty", "lang": "en"})
        self.assertFalse(reply["ok"])
        self.assertIn("No meaning found", reply["message"])
        self.assertEqual(reply["error"], reply["message"])

    def test_unreachable_is_plain(self):
        reply = self.run_plugin(
            {"action": "lookup", "word": "brave", "lang": "en",
             "settings": {"dictionaryBaseUrl": "http://127.0.0.1:1/dict",
                          "wiktionaryBaseUrl": "http://127.0.0.1:1/wiki"}},
            with_server=False)
        self.assertFalse(reply["ok"])
        self.assertIn("Check your internet", reply["message"])

    def test_bad_word_and_unknown_action(self):
        for request in ({"action": "lookup", "word": "  ", "lang": "en"},
                        {"action": "lookup", "word": "x" * 101, "lang": "en"},
                        {"action": "explode"}):
            self.assertFalse(self.run_plugin(request)["ok"])

    def test_manifest(self):
        manifest = json.loads((ROOT / "plugin.json").read_text())
        self.assertEqual(manifest["id"], "org.langplayer.dictionary.online")
        self.assertEqual(manifest["type"], "dictionary")
        self.assertEqual(manifest["hosts"], [])
        self.assertEqual(manifest["permissions"], ["network"])


if __name__ == "__main__":
    unittest.main()
