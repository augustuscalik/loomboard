# Contributing

Thanks for taking the time. Loomboard is a small project that I maintain mostly on my own, so here is what works best.

## Bugs and ideas

Open an issue. For a bug, tell me what you did, what you expected and what happened instead; a screenshot and the browser or phone you used help a lot. For an idea, describe the problem you are trying to solve before the solution.

Please do not report security problems in a public issue. See [SECURITY.md](SECURITY.md).

## Translations

This is the easiest way to help. The German, Spanish and French texts were not written by native speakers. The dictionaries are plain JSON:

- `web/locales/<code>.json` for the interface
- `server/app/locales/<code>.json` for notifications and server messages

Fix the values and send a pull request. For a new language, see "Adding a language" in the [README](README.md#adding-a-language).

## Code

For anything bigger than a small fix, open an issue first so we can agree on the direction before you spend time on it.

```sh
./test.sh
```

runs the unit tests and a two-user browser test in containers. It never touches live data and never calls the real Claude API. A pull request should pass it, and a change in behaviour should come with a test.

A few things the project holds on to:

- No build step and no framework in the frontend. Plain JavaScript modules.
- Text from users, files or Claude is never written to the page as HTML.
- Every string shown to a user goes through `t()` and gets at least an English and a Turkish entry (the tests run in Turkish).
- Claude is called only from the server, with the API key from `.env`.
- URL routes, element ids and stored codes that are still Turkish stay as they are; existing installations depend on them.

## License

By contributing you agree that your work is released under the project's license, [AGPL-3.0](LICENSE).
