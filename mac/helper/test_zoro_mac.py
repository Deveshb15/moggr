import unittest

import zoro_mac as z


class Changed(unittest.TestCase):
    def test_drift_is_not_a_change_but_tracks_pauses_and_seeks_are(self):
        a = {"title": "Iraada", "artist": "Niyam", "app": "com.spotify.client", "playing": True, "elapsed": 10}
        self.assertTrue(z.changed(None, a, 2))
        self.assertFalse(z.changed(a, {**a, "elapsed": 12}, 2))
        self.assertTrue(z.changed(a, {**a, "title": "Alfaaz"}, 2))
        self.assertTrue(z.changed(a, {**a, "playing": False}, 2))
        self.assertTrue(z.changed(a, {**a, "elapsed": 60}, 2))
        self.assertFalse(z.changed({**a, "playing": False}, {**a, "playing": False}, 30))
        self.assertTrue(z.changed(a, {}, 2))  # stopped


class Commands(unittest.TestCase):
    def test_only_allow_listed_commands_run(self):
        self.assertEqual(z.command_argv({"op": "next"})[-1], "next")
        argv = z.command_argv({"op": "play_uri", "uri": "spotify:track:5B9qVIyjqeWkeOAp2tJgqL"})
        self.assertIn('tell application "Spotify" to play track "spotify:track:5B9qVIyjqeWkeOAp2tJgqL"', argv)
        ctx = z.command_argv({"op": "play_uri", "uri": "spotify:track:5B9qVIyjqeWkeOAp2tJgqL",
                              "context": "spotify:album:4Ui2Rz7qTo7Ug9l9GsIpdG"})
        self.assertTrue(any('in context "spotify:album:4Ui2Rz7qTo7Ug9l9GsIpdG"' in a for a in ctx))
        self.assertIn("set sound volume to 40", z.command_argv({"op": "volume", "value": 40})[-1])
        self.assertIn("set player position to 90", z.command_argv({"op": "seek", "value": 90})[-1])
        self.assertIn("set shuffling to true", z.command_argv({"op": "shuffle", "value": True})[-1])
        self.assertIn("set repeating to false", z.command_argv({"op": "repeat", "value": False})[-1])
        for bad in ({"op": "shell", "cmd": "rm -rf ~"}, {"op": "play_uri", "uri": 'spotify:track:x" & do shell script "id'},
                    {"op": "play_uri", "uri": "https://evil"}, {"op": "volume", "value": 101},
                    {"op": "volume", "value": "40"}, {"op": "volume", "value": True},
                    {"op": "seek", "value": -1}, {"op": "seek", "value": "9"}, {"op": "shuffle", "value": "yes"},
                    {"op": "play_uri", "uri": "spotify:track:5B9qVIyjqeWkeOAp2tJgqL", "context": "x\"; quit"}):
            self.assertIsNone(z.command_argv(bad), bad)


class Reporting(unittest.TestCase):
    def test_spotify_extras_are_fetched_only_when_the_track_changes_or_after_a_command(self):
        sent, fetched = [], []

        class FakeServer:
            def call(self, method, path, body=None, timeout=15):
                sent.append(body)

        def extras():
            fetched.append(1)
            return {"uri": None, "volume": 70}
        clock = [0.0]
        r = z.Reporter(FakeServer(), extras=extras, clock=lambda: clock[0], art=lambda: None)
        song = {"title": "Iraada", "artist": "Niyam", "app": "com.spotify.client", "playing": True, "elapsed": 1}
        r.report(song)
        clock[0] = 2
        r.report({**song, "elapsed": 3})                           # same track: no Spotify call, nothing to send
        r.report({**song, "title": "Alfaaz"})                       # new track: one Spotify call
        r.report({**song, "title": "Alfaaz"}, fresh_extras=True)    # after a command: refreshed
        self.assertEqual(len(fetched), 3)
        self.assertEqual([b["title"] for b in sent], ["Iraada", "Alfaaz"])
        self.assertEqual(sent[0]["volume"], 70)
        r.report({"title": "Netflix", "app": "com.brave.Browser", "playing": True})
        self.assertEqual(len(fetched), 3)                           # not Spotify: never asked
        self.assertNotIn("volume", sent[-1])

    def test_each_artwork_is_uploaded_once(self):
        uploads = []

        class FakeServer:
            def call(self, *a, **k):
                pass

            def upload(self, path, mime, data):
                uploads.append(path)
        r = z.Reporter(FakeServer(), extras=lambda: {}, art=lambda: ("abc123", "image/jpeg", b"jpg"))
        song = {"title": "Lofi", "app": "com.brave.Browser", "playing": True, "art_id": "abc123"}
        r.report(song)
        r.report({**song, "elapsed": 5})
        self.assertEqual(uploads, ["/mac/art?id=abc123"])
        r.report({**song, "title": "Next", "art_id": "zzz999"})  # the picture changed again meanwhile: skip, retry later
        self.assertEqual(len(uploads), 1)
        r.uploaded.clear()  # what a failed call does: the server restarted and lost its artwork
        r.report({**song, "elapsed": 9})
        self.assertEqual(uploads, ["/mac/art?id=abc123"] * 2)

    def test_artwork_the_server_dropped_is_sent_again(self):
        uploads = []

        class FakeServer:
            def call(self, method, path, body=None, timeout=15):
                return {"ok": True, "need_art": len(uploads) < 2}

            def upload(self, path, mime, data):
                uploads.append(path)
        r = z.Reporter(FakeServer(), extras=lambda: {}, art=lambda: ("abc123", "image/jpeg", b"jpg"))
        song = {"title": "Lofi", "app": "com.brave.Browser", "playing": True, "art_id": "abc123"}
        r.report(song)                       # uploaded, but the server says it's missing (it was evicted): again
        r.report(song, force=True)           # the server has it now: nothing more
        self.assertEqual(uploads, ["/mac/art?id=abc123"] * 2)

    def test_errors_from_the_library_count_as_nothing_playing(self):
        self.assertEqual(z.parse('{"error": "MediaRemote unavailable"}'), {})
        self.assertEqual(z.parse("garbage"), {})
        self.assertEqual(z.parse('{"title": "x"}'), {"title": "x"})


class Sites(unittest.TestCase):
    def test_the_page_title_is_passed_as_data_and_only_the_host_comes_back(self):
        seen = []
        real = z.run
        z.run = lambda argv, timeout=20: (seen.append(argv), "https://www.netflix.com/watch/8123?trackId=1")[1]
        try:
            evil = 'x" & (do shell script "id") & "'
            self.assertEqual(z.site_of("com.brave.Browser", evil), "netflix.com")
            script, arg = seen[0][2], seen[0][3]
            self.assertNotIn(evil, script)
            self.assertEqual(arg, evil)
            self.assertIn('tell application "Brave Browser"', script)
            self.assertIsNone(z.site_of("com.spotify.client", "Iraada"))  # not a browser: never asked
            self.assertEqual(len(seen), 1)
        finally:
            z.run = real


if __name__ == "__main__":
    unittest.main()
