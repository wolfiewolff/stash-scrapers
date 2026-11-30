# stash-scrapers

My [Stash](https://github.com/stashapp/stash) scrapers, published as a scraper source index. Made from the official
[scrapers-repo-template](https://github.com/stashapp/scrapers-repo-template).

## Install

In Stash: **Settings → Metadata Providers → Available Scrapers → Add Source**, then use this URL (give it any name and
local path):

```
https://wolfiewolff.github.io/stash-scrapers/main/index.yml
```

## Scrapers

| Scraper | What it does |
|---|---|
| [TMDB API](scrapers/TMDB-API) | Searches the official TMDB API with your own key: performers, and scenes as a group plus studio |

**TMDB API needs your key.** After installing, copy `TMDB-API.ini.example` to `TMDB-API.ini` in the same folder and put
your key after `api_key =`. That file is never part of this repo (`*.ini` is in `.gitignore`) and never leaves your machine.

## Adding or changing a scraper

Each scraper lives in `scrapers/<id>/` with its yml named `<id>.yml`. The index and the zips are built on every push to
`main` by [build_site.sh](build_site.sh). A `# ignore: pattern pattern` line in the yml leaves files out of the zip, and
`# requires: Id` lists a dependency.

Changes from the stock template: the `*.yml` loop skips its own pattern when no yml sits directly in `scrapers/`
(otherwise it adds a bogus `id: *` entry to the index), `set -f` around `zip` so `# ignore:` patterns reach `zip`
unexpanded, and the scraper's name is written to the index as a quoted string (the stock template stripped the quotes,
which breaks the index as YAML when a name contains `: `).

## License

[AGPL-3.0](LICENCE), the template's default. Change it before publishing if you want a different one.
