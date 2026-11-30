#!/usr/bin/env python
"""Stash scraper that uses the official TMDB API (https://developer.themoviedb.org).

  Performer:  search TMDB people by name, pick one, and fill birthday, gender, country, bio, aliases, photo and links.
  Scene:      search TMDB shows and movies by the scene's name, pick one, and the scene gets that title as a GROUP
              (Stash offers to create the group when you have none) and the network or company as its studio.
  By address: a themoviedb.org /person, /tv or /movie address works for a performer, a scene or a group.

Standard library only. The key is read from TMDB-API.ini beside this file ([tmdb] api_key = ...) or from the
environment variable TMDB_API_KEY. A "read access token" (long, starts with eyJ) and a plain v3 key both work.
Stash runs this as `python TMDB-API.py <mode>` with a JSON object on stdin and reads JSON from stdout.
"""
from __future__ import annotations

import configparser
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "https://www.themoviedb.org"
IMAGE_BASE = "https://image.tmdb.org/t/p"
GENDERS = {1: "FEMALE", 2: "MALE", 3: "NON_BINARY"}


# ---- settings -------------------------------------------------------------------------------------------------

def settings() -> dict[str, str]:
    """key, language, api_base: the environment first, then TMDB-API.ini beside this file."""
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(HERE, "TMDB-API.ini"), encoding="utf-8")
    ini = cfg["tmdb"] if cfg.has_section("tmdb") else {}
    return {
        "key": (os.environ.get("TMDB_API_KEY") or ini.get("api_key", "")).strip(),
        "language": (os.environ.get("TMDB_LANGUAGE") or ini.get("language", "en-US")).strip() or "en-US",
        "api_base": (os.environ.get("TMDB_API_BASE") or ini.get("api_base", "https://api.themoviedb.org/3")).rstrip("/"),
    }


def auth_for(key: str) -> tuple[dict[str, str], dict[str, str]]:
    """(headers, query) for a key: a read access token is a long JWT and goes in a header, a v3 key in the query."""
    if key.startswith("eyJ") and len(key) > 100:
        return {"Authorization": f"Bearer {key}"}, {}
    return {}, {"api_key": key}


def safe_error(err: Exception, key: str) -> str:
    """An error text with the key (and any api_key=... in an address) taken out."""
    text = re.sub(r"api_key=[^&\s]+", "api_key=***", str(err))
    return text.replace(key, "***") if key else text


def fetch(path: str, **params: str) -> dict:
    """GET <api_base><path>; a TMDB error becomes a RuntimeError with TMDB's own message and never the key."""
    cfg = settings()
    if not cfg["key"]:
        raise RuntimeError("No TMDB key. Put it in TMDB-API.ini next to this script:  [tmdb]  api_key = <your key>")
    headers, query = auth_for(cfg["key"])
    query = {**query, "language": cfg["language"], **{k: v for k, v in params.items() if v not in (None, "")}}
    req = urllib.request.Request(f"{cfg['api_base']}{path}?{urllib.parse.urlencode(query)}",
                                 headers={"User-Agent": "Stash-TMDB-API-Scraper", "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            said = json.load(e).get("status_message", "")
        except Exception:  # noqa: BLE001
            said = ""
        raise RuntimeError(f"TMDB answered {e.code}" + (f": {said}" if said else "")) from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Could not reach TMDB: {safe_error(e.reason, cfg['key'])}") from None


# ---- pure parts -----------------------------------------------------------------------------------------------

_JUNK = re.compile(
    r"(?:\bS\d{1,2}[\s._-]*E\d{1,3}\b|\bE\d{1,3}\b|\bPart[\s._-]*\d+\b|\(\s*(?:19|20)\d{2}\s*\)|\[[^\]]*\]|"
    r"\b(?:2160|1080|720|480)p\b|\b(?:WEB-?DL|WEBRip|HDRip|BluRay|x26[45]|HEVC|AAC)\b)", re.IGNORECASE)


def clean_query(text: str) -> str:
    """A scene name as a search text: episode and part markers, a year in brackets, resolution and the like are dropped.
    When nothing is left the text as typed is kept."""
    spaced = re.sub(r"[._]+", " ", str(text or ""))
    cleaned = re.sub(r"\s+", " ", _JUNK.sub(" ", spaced)).strip(" -–—:,")
    return cleaned or str(text or "").strip()


def parse_url(url: str) -> tuple[str, str] | None:
    """('tv' | 'movie' | 'person', id) from a themoviedb.org address; the slug and anything after the id are ignored."""
    m = re.match(r"^https?://(?:www\.)?themoviedb\.org/(tv|movie|person)/(\d+)", str(url or ""), re.IGNORECASE)
    return (m.group(1).lower(), m.group(2)) if m else None


def _image(path: str | None, size: str) -> str:
    return f"{IMAGE_BASE}/{size}{path}" if path else ""


def _year(date: str | None) -> str:
    return (date or "")[:4]


def scene_search_results(tv: list[dict], movies: list[dict]) -> list[dict]:
    """The choices Stash lists for a scene search: shows first, then movies, each with its address."""
    rows: list[dict] = []
    for kind, items in (("tv", tv), ("movie", movies)):
        for it in items:
            name = it.get("name") if kind == "tv" else it.get("title")
            date = it.get("first_air_date") if kind == "tv" else it.get("release_date")
            if not name:
                continue
            row = {"title": f"{name} ({_year(date)})" if _year(date) else name,
                   "urls": [f"{SITE}/{kind}/{it['id']}"]}
            if date:
                row["date"] = date
            if it.get("overview"):
                row["details"] = it["overview"]
            if it.get("poster_path"):
                row["image"] = _image(it["poster_path"], "w342")
            rows.append(row)
    return rows


def scene_from_details(kind: str, d: dict) -> dict:
    """What a scene gets from a chosen show or movie: the group, and the network or company as studio. Nothing else:
    the scene's own title, date and cover are not overwritten."""
    movie = kind == "movie"
    name = d.get("title") if movie else d.get("name")
    original = d.get("original_title") if movie else d.get("original_name")
    group = {
        "name": name or "",
        "aliases": original if original and original != name else "",
        "date": (d.get("release_date") if movie else d.get("first_air_date")) or "",
        "synopsis": d.get("overview") or "",
        "urls": [f"{SITE}/{kind}/{d['id']}"],
    }
    if d.get("poster_path"):
        group["front_image"] = _image(d["poster_path"], "w600_and_h900_bestv2")
    out: dict = {"groups": [group]}
    studios = (d.get("networks") or []) if not movie else []
    studios = studios or d.get("production_companies") or []
    if studios and studios[0].get("name"):
        out["studio"] = {"name": studios[0]["name"]}
    return out


def group_from_details(kind: str, d: dict) -> dict:
    """The same group as a ScrapedGroup (for the group page's own scrape by address)."""
    return scene_from_details(kind, d)["groups"][0]


def person_search_results(results: list[dict]) -> list[dict]:
    """The choices Stash lists for a performer search: name, photo, and what TMDB knows them for."""
    rows = []
    for p in results:
        known = [k.get("title") or k.get("name") for k in p.get("known_for") or []]
        said = ", ".join(x for x in known if x)
        extra = " - ".join(x for x in (p.get("known_for_department"), said) if x)
        row = {"name": p.get("name", ""), "urls": [f"{SITE}/person/{p['id']}"]}
        if extra:
            row["disambiguation"] = extra
        if p.get("profile_path"):
            row["images"] = [_image(p["profile_path"], "w185")]
        rows.append(row)
    return rows


def performer_from_details(d: dict) -> dict:
    """A performer from TMDB's person record. A value TMDB does not have is left out, so it never blanks one in Stash."""
    out: dict = {"name": d.get("name", ""), "urls": [f"{SITE}/person/{d['id']}"]}
    gender = GENDERS.get(d.get("gender"))
    if gender:
        out["gender"] = gender
    if d.get("birthday"):
        out["birthdate"] = d["birthday"]
    if d.get("deathday"):
        out["death_date"] = d["deathday"]
    place = (d.get("place_of_birth") or "").split(",")[-1].strip()
    if place:
        out["country"] = place
    if (d.get("biography") or "").strip():
        out["details"] = d["biography"].strip()
    aliases = [a for a in d.get("also_known_as") or [] if a]
    if aliases:
        out["aliases"] = ", ".join(aliases)
    if d.get("profile_path"):
        out["images"] = [_image(d["profile_path"], "h632")]
    ids = d.get("external_ids") or {}
    for field, pattern in (("instagram_id", "https://www.instagram.com/{}"), ("twitter_id", "https://x.com/{}"),
                           ("tiktok_id", "https://www.tiktok.com/@{}")):
        if ids.get(field):
            out["urls"].append(pattern.format(ids[field]))
    if d.get("homepage"):
        out["urls"].append(d["homepage"])
    return out


# ---- the modes Stash calls --------------------------------------------------------------------------------------

def _search(kind: str, text: str) -> list[dict]:
    return fetch(f"/search/{kind}", query=text, include_adult="true").get("results", [])[:10]


def scene_by_name(payload: dict) -> list[dict]:
    raw = str(payload.get("name") or "").strip()
    if not raw:
        return []
    for text in dict.fromkeys([clean_query(raw), raw]):
        rows = scene_search_results(_search("tv", text), _search("movie", text))
        if rows:
            return rows
    return []


def _chosen(payload: dict, wanted: tuple[str, ...]) -> tuple[str, str]:
    """The (kind, id) of a result Stash hands back (its urls) or of an address typed in."""
    urls = [payload.get("url"), *(payload.get("urls") or [])]
    for u in urls:
        found = parse_url(u or "")
        if found and found[0] in wanted:
            return found
    raise RuntimeError("That result has no themoviedb.org address to read; search again.")


def scene_by_fragment(payload: dict) -> dict:
    kind, ident = _chosen(payload, ("tv", "movie"))
    return scene_from_details(kind, fetch(f"/{kind}/{ident}"))


def group_by_url(payload: dict) -> dict:
    kind, ident = _chosen(payload, ("tv", "movie"))
    return group_from_details(kind, fetch(f"/{kind}/{ident}"))


def performer_by_name(payload: dict) -> list[dict]:
    name = str(payload.get("name") or "").strip()
    return person_search_results(fetch("/search/person", query=name, include_adult="true").get("results", [])[:10]) if name else []


def performer_by_fragment(payload: dict) -> dict:
    _, ident = _chosen(payload, ("person",))
    return performer_from_details(fetch(f"/person/{ident}", append_to_response="external_ids"))


MODES = {
    "scene-by-name": scene_by_name,
    "scene-by-query-fragment": scene_by_fragment,
    "scene-by-url": scene_by_fragment,
    "group-by-url": group_by_url,
    "performer-by-name": performer_by_name,
    "performer-by-fragment": performer_by_fragment,
    "performer-by-url": performer_by_fragment,
}


def main(argv: list[str], stdin) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in MODES:
        print(f"Unknown mode {mode!r}. Modes: {', '.join(MODES)}", file=sys.stderr)
        return 2
    try:
        payload = json.loads(stdin.read() or "{}")
        print(json.dumps(MODES[mode](payload), ensure_ascii=False))
        return 0
    except Exception as e:  # noqa: BLE001 - Stash shows stderr as the error
        print(safe_error(e, settings()["key"]), file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    sys.exit(main(sys.argv, sys.stdin))
