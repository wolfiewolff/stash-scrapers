# Stash TMDB API scraper

A Stash scraper that uses the official TMDB API with your own key.

- **Performer:** on a performer's page choose *Scrape with… > TMDB API*, check or edit the name, pick the right person
  from the list and Stash fills the fields it offers (birthday, gender, country, bio, aliases, photo, TMDB / Instagram / X
  links). Tick only what you want; nothing is applied until you save.
- **Scene:** on a scene's edit page (or in the Tagger) choose *Scrape with… > TMDB API*. The search box starts from the
  scene's name; episode markers such as `S01 E02` and `Part 2`, a year in brackets and resolution tags are dropped
  from the search. Pick the show or movie and the scene gets it as a **group** (Stash offers to create the group when you
  have none, with the name, date, synopsis, poster and TMDB address) and the network or production company as **studio**.
  The scene's own title, date and cover are not touched.
- **By address:** a `themoviedb.org/person`, `/tv` or `/movie` address works for a performer, a scene or a group.
- Episodes are not mapped: the scene goes to the show. (Use the Stash-FCKTMDB userscript for episode groups.)

## Install

1. Copy `TMDB-API.yml` and `TMDB-API.py` into your Stash `scrapers` folder (a sub-folder such as `scrapers\TMDB-API\` is fine).
2. Copy `TMDB-API.ini.example` to `TMDB-API.ini` in the same folder and put your key after `api_key =`.
   The short *API Key* and the long *API Read Access Token* both work. Keep the file private; it is not part of Stash.
3. In Stash: Settings > Metadata Providers > Scrapers > *Reload scrapers*. Python must be available as `python`
   (or set its path in Stash's Settings > System > Python path).

## Notes

- Standard library only; no packages to install.
- TMDB has no performer "custom field" in a scraper result, so the TMDB address is stored in the performer's URLs. The
  Stash-FCKTMDB userscript recognises that address.
- A TMDB error is shown with TMDB's own message; the key is never printed.
- Tests: `python -m unittest -v` in this folder (a local fake of TMDB; no key needed).
- Checked on a throwaway Stash 0.32 against a fake TMDB. **Not run against the real TMDB or your real Stash yet.**
