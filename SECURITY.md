# Security

## Reporting a problem

Please report security problems privately, not in a public issue. Use the repository's
private vulnerability reporting ("Security" tab, "Report a vulnerability").

> Maintainers: turn that feature on, or add a contact address here, before publishing.

## What protects an app

| Risk | Protection |
|---|---|
| Someone copies the app key from the page | the key is public by design. With a secret set, each user also needs a token signed by the app's backend |
| Another website uses the key | browser origins are checked for each key |
| A stolen token | valid for at most 1 hour, for one user and one app |
| One user continues another's conversation | conversations are tied to the app, the user and the page's origin |
| Hostile text in a page or a record | treated as data; the model can only pick calls the app registered; changes need a yes |
| Flooding | limits on commands, messages, sound, message size and open connections |
| Recordings sent elsewhere | speech is transcribed on the server; only `AIRHAIL_STT=gemini` sends it to Google. Always-listening then still waits for the wake word on the server: only sentences that start with it are sent. The `/voice-check` page, only on the server's own computer, keeps its recordings in `data/voice-check` |
| Private speech in logs | left out unless `AIRHAIL_LOG_SPEECH=1` |
| Private data in the dashboard | numbers only; words of failed commands only with `AIRHAIL_STATS_TEXT=1`, for 14 days |
| Seeing another app's dashboard | one password per app key, kept as a slow hash; guesses are limited |

## What the operator must do

* Serve AirHail over HTTPS (browsers require it for the microphone). Put a reverse proxy
  in front; the server itself speaks plain HTTP.
* Keep `AIRHAIL_SERVER_SECRETS` and model keys out of pages and out of Git.
* Check permissions in the app's own API. AirHail runs calls as the signed-in user and
  can't know what that user is allowed to do.
* Know that commands the instant matcher can't handle are sent to the configured language
  model provider, with a text description of the current screen. Use `--no-llm` or a local
  model to avoid that.
