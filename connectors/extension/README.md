# AirHail browser extension

Use AirHail on websites whose code you can't change, in Edge or Chrome 116 and later. It is
off everywhere until you switch it on for a site.

## Install

1. Build it, once and after each update (the SDK's packages must be installed first, with
   `npm install` in `sdk/web`):

   ```powershell
   node connectors/extension/build.mjs
   ```
2. Open `edge://extensions` (or `chrome://extensions`) and turn on **Developer mode**.
3. Choose **Load unpacked** and pick the folder `connectors/extension/dist`.
4. Start the voice server on this computer:

   ```powershell
   .\.venv\Scripts\python.exe -m airhail_server
   ```

## Use

Open a site, click the AirHail button in the toolbar (it may be behind the puzzle piece) and
choose **Switch on for this site**. The browser asks you to confirm.

* **Alt+K** to type, **Alt+L** to talk, **Esc** to stop.
* The first time you talk, a AirHail tab opens to allow the microphone.
* Typing, saving, adding and updating happen straight away. Deleting, sending, posting, submitting,
  connecting and account security ask first. Passwords are never filled.
* **How to talk** (panel or options): push to talk, hands-free, keep listening (say "stop listening"
  to end) or a wake word. The choice holds on every site that is on.
* The layout of a public website is kept once for everyone: what two or more accounts have both seen
  is shared, unless sharing is switched off under **My sites** in the portal.

For a site to practise on, without any AirHail code, run
`.\.venv\Scripts\python.exe examples\classic-app\app.py` and open http://127.0.0.1:8790/.

## What it can see, and where that goes

* On sites that are off: nothing. The browser itself enforces this.
* On sites that are on, your voice server gets the site's menus when a page opens, and what is
  on the page when you give a command. The server passes commands it can't match itself, with
  the page's text, to its language model (Gemini, for example). **Don't switch it on for
  sites whose content may not go there.** Password and card fields are never read, and
  `data-pg-private` works as in the SDK.
* The browser remembers the filters found on a site, including up to 30 choices per dropdown,
  until you switch the site off.

A site can't reach the connection, the microphone, what is remembered or the buttons in the
panel. It can notice that AirHail is there, and that you are typing in the panel.

## Learning your apps

Off until you switch it on. The first time, the toolbar button says what AirHail sends and asks you to agree. AirHail can learn how the sites you switched on are laid out, so voice
commands work on them without anything added to the site.

1. In the portal, sign in **as a customer** (or create a customer account), choose **My sites** and press
   **Get a code**.
2. In the extension's settings, under **Learning your apps**, paste the code and press **Sign this
   browser in**, then tick **Learn the sites that are on** and save. The extension never sees your
   password; the code works once, for 5 minutes.
3. Use the site. Within a minute its screens appear under **My sites**, where you can delete
   them or sign the browser out.

Once signed in, the browser connects as your account: your commands are counted in your own dashboard,
and the portal shows which sites you switched on (only their addresses).

### Guided learning

With learning on, press the toolbar button and choose **Learn this app**. A small box lists the
menu screens you haven't opened yet. Open them yourself; nothing is pressed for you. Press Done
when you have had enough.

If something learned can't be found later, **My sites** in the portal says so (and emails you, if
the server sends email). There you can also go back to an earlier version of what was learned.

### My commands

In the portal, **My commands** gives one phrase to a list of commands, such as "chase up {customer}".
Each line runs as if you had said it, so risky ones still ask first. A business account's **Team
commands** work the same for everyone using its app.

### Commands from what was learned

On a site you have taught it, a signed-in browser can also go to a screen that no menu on the page
leads to, set filters it hasn't seen in this browser, and press a button on another screen. It acts
only when exactly one element fits, a button must still have the same name, a button that may change
that can't be taken back asks first, and payments and trades are never pressed. Screens whose address needs an id
(`/orders/123`) or looks like it acts (`/logout`) are not opened directly.

What is sent: the menu path, the names and kinds of fields and buttons, how to find each again, the
column names of tables, and a field's choices only when they are the app's own short list. Never
sent: what is typed or selected, table rows, passwords, card or one-time-code fields, query values,
or anything that looks like an email, number, date or id. The server checks all of it again. While
learning, nothing is clicked.

## Wake word

In the settings, tick **Always listen, and act only after a wake word** and type your wake words,
such as `Hey RX, Hey Maya`. AirHail then waits on the sites that are on, and does nothing until
a sentence starts with one of them: "Hey RX, open sales bills". Or say just "Hey RX", wait for
"Listening...", and say the command within 8 seconds.

* Everything said goes to your voice server, which writes it down only to look for the wake word.
  With `AIRHAIL_STT=gemini`, only sentences that start with it go on to Google.
* One tab listens at a time: the one you looked at last, also while you are elsewhere. Without
  this setting, a tab you leave stops listening.
* Anybody who says the wake word is obeyed. AirHail doesn't recognise whose voice it is.

## Another voice server

Set its address and key in the extension's settings. The address must be `https://`. The key
must allow the extension's origin:

```
AIRHAIL_SERVER_KEYS=pk_team=chrome-extension://djfamfkmolpepfcjnmjbeangdmjhldgn
```

The extension can't sign users in yet, so such a key has no secret and the server needs
`AIRHAIL_ALLOW_UNSIGNED=1`. Only do that on a network you trust: programs other than
browsers can pretend to be the extension.

## Limits

* It can't see frames from other sites, the browser's own pages, or the extension stores.
* On sites that already contain AirHail, it steps aside.

## Parts

| File | Runs in | Does |
|---|---|---|
| `src/background.ts` | the service worker | which sites are on, connections, memory |
| `src/content.ts` | pages of sites that are on, apart from the page's scripts | the SDK: reads and operates the page |
| `src/mic.ts` | a hidden page | records, for one tab at a time |
| `src/popup.ts`, `src/options.ts` | the extension's own pages | the switch, the settings |

The tests (`tests/browser/test_extension.py`) need Edge.

## Scrolling and pop-ups

These work on any page, at once and without a language model: "scroll down" (or up, left, right,
"a little"), "go to the bottom", "scroll down in the table", "scroll to payment details", and
"close the popup". The voice panel stays usable while a pop-up is open. Closing never agrees to
anything: it presses the pop-up's × or "No thanks", or presses Escape. A browser's own
`alert()` or `confirm()` box freezes the page, so it has to be answered by hand.
