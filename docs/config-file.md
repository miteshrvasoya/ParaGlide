# Describe your app in a file

With `airhail.json`, an app gets screens, search, questions and actions without any
JavaScript. One script tag loads it:

```html
<script src="https://your-voice-server/sdk/airhail.js"
        data-key="pk_your_app" data-config="/airhail.json"></script>
```

Requests go from the user's browser to your own API, with that user's login. The voice
server never calls your API, so people can only do what they could do already.

The sample app in `examples/config-app` works this way: run the voice server and open `/library/`.

## Start from your OpenAPI file

```powershell
.\.venv\Scripts\python.exe -m airhail_core import openapi.json --list
```

`--list` only shows what would be taken. Without it, `airhail.json` is written. JSON and
Swagger 2 work as they are; YAML needs `pip install pyyaml`.

* **GET requests** become questions, or searches when they take a search text and return a list.
* **Everything else is left out** until you name it, and then always asks the user first:

```powershell
.\.venv\Scripts\python.exe -m airhail_core import openapi.json --include "GET *" --include "POST /orders" --exclude "/admin*"
```

* Endpoints for signing in, passwords, file uploads and lists of objects are skipped, and the
  reason is printed.
* Run it again when your API changes: new endpoints are added, and your edits stay. An endpoint
  you deleted from the file comes back unless you `--exclude` it.

Then edit the file. OpenAPI knows nothing about your screens, and its names are for
programmers. Give things the names your users say (`title`, `keywords`), add `screens`, and
remove what nobody would ask for: a short list makes the language model faster and more exact.

## Check and try it

```powershell
.\.venv\Scripts\python.exe -m airhail_core check airhail.json
```

```powershell
.\.venv\Scripts\python.exe -m airhail_core try airhail.json "available science books"
```

`check` explains mistakes and exits with 1 if there are any, so it can run in CI. `try` shows
what a sentence does at once, or that the language model would decide. For help while typing,
add `"$schema": "https://your-voice-server/sdk/airhail.schema.json"` to the file.

## The file

```json
{
  "version": 1,
  "app": { "name": "Lakeside Library", "description": "books, members and loans" },
  "api": { "base": "/api", "headers": { "X-CSRF-Token": "{cookie:csrf}" } },
  "screens": {
    "books": {
      "title": "Books", "path": "/books",
      "params": {
        "author": "string",
        "shelf": { "type": "enum", "values": { "fiction": "FICTION", "science": "SCIENCE" } }
      }
    },
    "member": { "title": "Member", "path": "/members/{number}", "params": { "number": "id" } }
  },
  "search": {
    "member": { "request": { "path": "members" }, "param": "search",
                "title": "{name}", "screen": "member", "params": { "number": "{id}" } }
  },
  "queries": {
    "loanStats": { "title": "Loan numbers", "request": { "path": "loans/stats" },
                   "say": "{active} books are on loan, {overdue} overdue." }
  },
  "actions": {
    "returnBook": { "title": "Return a book", "params": { "loanId": "id" },
                    "request": { "method": "DELETE", "path": "loans/{loanId}" }, "say": "{book} is back." }
  }
}
```

| Setting | Meaning |
|---|---|
| `routing` | `page` (default) loads a screen's address. `history` changes it for a client-side router; if yours doesn't notice, pass `navigate` to `init` |
| `api.base` | requests can't leave this address |
| `api.headers` | values can come from the page: `{meta:name}`, `{cookie:name}`, `{localStorage:name}`, `{sessionStorage:name}` |
| `path` | `{name}` is filled from the params; a screen's or GET's other params go after the `?`, the rest into the JSON body |
| `params` | a type, or an object with `description`, `required`, `enum`, and the five settings below |
| `values` | what people say, and your app's code for it |
| `as` | your app's name for it; `"customer.id"` goes inside `customer` |
| `in` | `path`, `query` or `body`, if the usual place is wrong |
| `of` | what an id belongs to, such as `"member"`, so the question before a change can show its name; not needed for names like `memberId` |
| `send` | `"number"` for ids your API wants as numbers |
| `items`, `pick` | where the list or the answer is in the response, such as `data.items` |
| `say` | the answer, filled from the response. Without it, the language model reads the data and words it |
| `tasks` | like actions, for slow requests; `url` links to the result, such as `/reports/{id}.pdf` |
| `readOnly` | for a POST that changes nothing, such as a search. It skips the question to the user, so be sure |
| `filters` | the checked list from `pg.learned()` |

The script tag also takes `data-server`, `data-listen`, `data-lang`, `data-stt`, `data-user`, and
`data-token` (an address on your site that returns a sign-in token). The client is then
`AirHail.instance`. With `AirHail.init({ ..., config: "/airhail.json" })`, whatever you
register or pass in JavaScript wins over the file, and `headers: async () => ({ ... })` can
supply a login token that lives in memory.

## Good to know

* **Anyone can read this file.** Never put keys in it. `check` refuses the obvious ones.
* What a question returns goes to your language model, unless it is answered at once by `say`.
  Values named like secrets (passwords, PINs, tokens) are removed first. Remove other private
  fields with `pick`, or leave the question out.
* The file must come from your own site, and a request may take up to 20 seconds.
* If the file can't be used, the reason is in the browser's console and the rest of AirHail
  still works.
