"""Tests for the TMDB API scraper. Run: python -m unittest -v   (from this folder)

The scraper talks to TMDB through one function, `fetch`, which the tests replace; the protocol test runs the
script as Stash does (JSON on stdin, JSON on stdout) against a small local fake of api.themoviedb.org."""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("tmdb_api", os.path.join(HERE, "TMDB-API.py"))
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)

TV = {"id": 216691, "name": "Sultan", "original_name": "सुल्तान", "first_air_date": "2022-10-20", "overview": "A buffalo.",
      "poster_path": "/p.jpg", "networks": [{"name": "ULLU"}], "production_companies": [{"name": "Some Co"}]}
MOVIE = {"id": 55, "title": "Some Film", "original_title": "Some Film", "release_date": "2017-12-19", "overview": "x",
         "poster_path": "/m.jpg", "production_companies": [{"name": "Royal Co"}], "networks": None}
PERSON = {"id": 77, "name": "Shiny Dixit", "gender": 1, "birthday": "1992-10-27", "deathday": None,
          "place_of_birth": "Mumbai, Maharashtra, India", "biography": "An actress.", "profile_path": "/s.jpg",
          "also_known_as": ["Shiny D", "शाइनी"], "known_for_department": "Acting", "homepage": "https://example.com/shiny",
          "external_ids": {"instagram_id": "shiny_dixit", "twitter_id": "shiny_tw", "facebook_id": None}}


class Pure(unittest.TestCase):
    def test_clean_query_drops_episode_markers_years_and_junk(self):
        self.assertEqual(t.clean_query("Sultan S01 E02"), "Sultan")
        self.assertEqual(t.clean_query("Palang.Tod.S02E10.720p"), "Palang Tod")
        self.assertEqual(t.clean_query("Shiny Dixit in Sultan Part 2 (2022)"), "Shiny Dixit in Sultan")
        self.assertEqual(t.clean_query("  Charmsukh  "), "Charmsukh")
        self.assertEqual(t.clean_query("S01 E02"), "S01 E02")   # nothing left: keep what was typed

    def test_parse_url_reads_kind_and_id_and_ignores_slug_and_season(self):
        self.assertEqual(t.parse_url("https://www.themoviedb.org/tv/216691-sultan/season/1"), ("tv", "216691"))
        self.assertEqual(t.parse_url("https://www.themoviedb.org/movie/55"), ("movie", "55"))
        self.assertEqual(t.parse_url("https://www.themoviedb.org/person/77-shiny-dixit?language=en"), ("person", "77"))
        self.assertIsNone(t.parse_url("https://www.themoviedb.org/network/2902-ullu"))
        self.assertIsNone(t.parse_url("https://example.com/tv/1"))

    def test_the_scene_result_is_a_group_plus_the_studio_and_nothing_that_overwrites_the_scene(self):
        out = t.scene_from_details("tv", TV)
        self.assertEqual(set(out), {"groups", "studio"})
        self.assertEqual(out["studio"], {"name": "ULLU"})
        g = out["groups"][0]
        self.assertEqual(g["name"], "Sultan")
        self.assertEqual(g["aliases"], "सुल्तान")
        self.assertEqual(g["date"], "2022-10-20")
        self.assertEqual(g["synopsis"], "A buffalo.")
        self.assertEqual(g["urls"], ["https://www.themoviedb.org/tv/216691"])
        self.assertTrue(g["front_image"].endswith("/p.jpg") and g["front_image"].startswith("https://image.tmdb.org/"))

    def test_a_movie_uses_title_release_date_and_the_production_company(self):
        out = t.scene_from_details("movie", MOVIE)
        g = out["groups"][0]
        self.assertEqual((g["name"], g["date"], g["aliases"]), ("Some Film", "2017-12-19", ""))
        self.assertEqual(out["studio"], {"name": "Royal Co"})
        self.assertEqual(g["urls"], ["https://www.themoviedb.org/movie/55"])

    def test_a_title_with_no_network_and_no_company_has_no_studio(self):
        out = t.scene_from_details("tv", {**TV, "networks": [], "production_companies": []})
        self.assertNotIn("studio", out)

    def test_search_results_list_tv_then_movies_with_year_and_url(self):
        rows = t.scene_search_results(
            [{"id": 1, "name": "Alpha", "first_air_date": "2020-01-02", "poster_path": "/a.jpg", "overview": "o1"}],
            [{"id": 2, "title": "Beta", "release_date": "2019-05-06", "poster_path": None, "overview": ""}],
        )
        self.assertEqual([r["title"] for r in rows], ["Alpha (2020)", "Beta (2019)"])
        self.assertEqual(rows[0]["urls"], ["https://www.themoviedb.org/tv/1"])
        self.assertEqual(rows[1]["urls"], ["https://www.themoviedb.org/movie/2"])
        self.assertEqual(rows[0]["date"], "2020-01-02")
        self.assertTrue(rows[0]["image"].startswith("https://image.tmdb.org/") and "image" not in rows[1])

    def test_person_details_become_a_performer(self):
        p = t.performer_from_details(PERSON)
        self.assertEqual(p["name"], "Shiny Dixit")
        self.assertEqual(p["gender"], "FEMALE")
        self.assertEqual(p["birthdate"], "1992-10-27")
        self.assertEqual(p["country"], "India")
        self.assertEqual(p["details"], "An actress.")
        self.assertEqual(p["aliases"], "Shiny D, शाइनी")
        self.assertEqual(p["urls"][0], "https://www.themoviedb.org/person/77")
        self.assertIn("https://www.instagram.com/shiny_dixit", p["urls"])
        self.assertIn("https://x.com/shiny_tw", p["urls"])
        self.assertIn("https://example.com/shiny", p["urls"])
        self.assertTrue(p["images"][0].endswith("/s.jpg"))
        self.assertNotIn("death_date", p)

    def test_unknown_gender_and_missing_values_are_left_out(self):
        p = t.performer_from_details({"id": 5, "name": "X", "gender": 0, "birthday": "", "place_of_birth": None,
                                      "biography": "", "profile_path": None, "also_known_as": []})
        self.assertEqual(set(p), {"name", "urls"})

    def test_gender_codes(self):
        self.assertEqual([t.GENDERS.get(i) for i in (1, 2, 3, 0)], ["FEMALE", "MALE", "NON_BINARY", None])

    def test_person_search_results_carry_enough_to_choose_and_to_fetch(self):
        rows = t.person_search_results([{"id": 77, "name": "Shiny Dixit", "profile_path": "/s.jpg", "known_for_department": "Acting",
                                         "known_for": [{"name": "Sultan"}, {"title": "Some Film"}]}])
        self.assertEqual(rows[0]["name"], "Shiny Dixit")
        self.assertEqual(rows[0]["urls"], ["https://www.themoviedb.org/person/77"])
        self.assertIn("Sultan", rows[0]["disambiguation"])
        self.assertIn("Some Film", rows[0]["disambiguation"])

    def test_the_bearer_token_goes_in_a_header_and_a_plain_key_in_the_query(self):
        token = "eyJ" + "a" * 120
        self.assertEqual(t.auth_for(token), ({"Authorization": f"Bearer {token}"}, {}))
        self.assertEqual(t.auth_for("abc123"), ({}, {"api_key": "abc123"}))

    def test_errors_never_contain_the_key(self):
        msg = t.safe_error(RuntimeError("401 for https://api.themoviedb.org/3/x?api_key=SECRET123&q=a"), "SECRET123")
        self.assertNotIn("SECRET123", msg)


class FakeTMDB(http.server.BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        FakeTMDB.seen.append((self.path, self.headers.get("Authorization"), self.headers.get("User-Agent")))
        if "api_key=BAD" in self.path:
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"status_message":"Invalid API key"}')
            return
        body = None
        if self.path.startswith("/3/search/tv"):
            body = {"results": [{"id": 216691, "name": "Sultan", "first_air_date": "2022-10-20", "poster_path": "/p.jpg"}]}
        elif self.path.startswith("/3/search/movie"):
            body = {"results": [{"id": 55, "title": "Sultan", "release_date": "2016-07-06", "poster_path": None}]}
        elif self.path.startswith("/3/search/person"):
            body = {"results": [{"id": 77, "name": "Shiny Dixit", "known_for": []}]}
        elif self.path.startswith("/3/tv/216691"):
            body = TV
        elif self.path.startswith("/3/movie/55"):
            body = MOVIE
        elif self.path.startswith("/3/person/77"):
            body = PERSON
        self.send_response(200 if body else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body or {"status_message": "not found"}).encode())


class Protocol(unittest.TestCase):
    """The script as Stash runs it."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), FakeTMDB)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.dir = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def run_script(self, mode, payload, key="K123"):
        env = {**os.environ, "TMDB_API_KEY": key, "TMDB_API_BASE": f"http://127.0.0.1:{self.port}/3"}
        # as Stash does: raw UTF-8 in and out, whatever the console's code page is
        done = subprocess.run([sys.executable, os.path.join(HERE, "TMDB-API.py"), mode],
                              input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                              capture_output=True, env=env, cwd=self.dir, timeout=30)
        done.stdout, done.stderr = done.stdout.decode("utf-8"), done.stderr.decode("utf-8")
        return done

    def test_scene_by_name_searches_tv_and_movies_with_the_cleaned_name(self):
        FakeTMDB.seen.clear()
        done = self.run_script("scene-by-name", {"name": "Sultan S01 E02", "extra": []})
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = json.loads(done.stdout)
        self.assertEqual([r["title"] for r in rows], ["Sultan (2022)", "Sultan (2016)"])
        paths = [p for p, _, _ in FakeTMDB.seen]
        self.assertTrue(any(p.startswith("/3/search/tv") and "query=Sultan&" in p + "&" for p in paths), paths)
        self.assertTrue(all("api_key=K123" in p for p in paths))
        self.assertTrue(all(ua for _, _, ua in FakeTMDB.seen))

    def test_scene_by_query_fragment_returns_the_group_for_the_chosen_result(self):
        done = self.run_script("scene-by-query-fragment", {"title": "Sultan (2022)", "urls": ["https://www.themoviedb.org/tv/216691"]})
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual(out["groups"][0]["name"], "Sultan")
        self.assertEqual(out["studio"]["name"], "ULLU")

    def test_a_non_ascii_scene_name_goes_in_and_a_non_ascii_alias_comes_out(self):
        done = self.run_script("scene-by-name", {"name": "सुल्तान", "extra": []})
        self.assertEqual(done.returncode, 0, done.stderr)
        done = self.run_script("scene-by-query-fragment", {"urls": ["https://www.themoviedb.org/tv/216691"]})
        self.assertEqual(json.loads(done.stdout)["groups"][0]["aliases"], "सुल्तान")

    def test_scene_by_url_and_group_by_url(self):
        for mode in ("scene-by-url", "group-by-url"):
            done = self.run_script(mode, {"url": "https://www.themoviedb.org/movie/55-some-film"})
            self.assertEqual(done.returncode, 0, done.stderr)
            out = json.loads(done.stdout)
            name = out["name"] if mode == "group-by-url" else out["groups"][0]["name"]
            self.assertEqual(name, "Some Film")

    def test_performer_by_name_then_fragment(self):
        done = self.run_script("performer-by-name", {"name": "Shiny Dixit"})
        rows = json.loads(done.stdout)
        self.assertEqual(rows[0]["urls"], ["https://www.themoviedb.org/person/77"])
        done = self.run_script("performer-by-fragment", rows[0])
        p = json.loads(done.stdout)
        self.assertEqual((p["name"], p["gender"], p["birthdate"], p["country"]), ("Shiny Dixit", "FEMALE", "1992-10-27", "India"))

    def test_performer_by_url(self):
        done = self.run_script("performer-by-url", {"url": "https://www.themoviedb.org/person/77-shiny-dixit"})
        self.assertEqual(json.loads(done.stdout)["name"], "Shiny Dixit")

    def test_a_missing_key_says_how_to_set_it_and_a_bad_key_never_prints_it(self):
        done = self.run_script("scene-by-name", {"name": "x"}, key="")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("api_key", done.stderr)
        done = self.run_script("scene-by-name", {"name": "x"}, key="BAD")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("BAD", done.stderr.replace("Invalid API key", ""))

    def test_nothing_found_is_an_empty_list_not_an_error(self):
        # the fake answers 404 for a path it does not know; a search with no results is still a list
        done = self.run_script("performer-by-name", {"name": "Nobody"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsInstance(json.loads(done.stdout), list)


if __name__ == "__main__":
    unittest.main()
