import { Card } from "@/components/ui";
import { WHY } from "@/lib/why";

const FLOW = [
  ["A person speaks or types", "In your app, in the AirHail panel. Your page streams the sound to AirHail, or sends the typed words."],
  ["AirHail understands it", "It turns speech into words, then matches them to the screens, questions and actions you described. Common commands are matched instantly; unusual ones go to a language model."],
  ["AirHail tells your page what to do", "“Open invoices for Birch.” AirHail sends the step; it never touches your servers or your data."],
  ["Your page does it", "The SDK runs your own code (opens the screen, fills the filter, calls your own API with the person's own sign-in) and reports back."],
];

const TERMS: [string, string][] = [
  ["App key", "The public name of your app (pk_…). It goes in your web page and isn't secret."],
  ["Signing secret", "Known only to your backend. It signs the token that tells AirHail who is signed in. Never put it in a page or in Git."],
  ["Sign-in token", "A short-lived (under 1 hour) signed note from your backend: “this is user 42 of this app”."],
  ["Allowed addresses", "The websites where your app runs. AirHail refuses connections from any other address."],
  ["Screen", "A place in your app people can ask to open, perhaps with filters (“invoices for Birch”)."],
  ["Question", "Something your app can answer (“what's outstanding?”)."],
  ["Action", "Something your app can do (“send a reminder”). Risky ones ask the person to confirm first."],
  ["Vocabulary", "The names people say (customers, products, cities). It helps AirHail hear them right."],
];

export default function Help() {
  return (
    <>
      <header>
        <h1>Help</h1>
        <p className="soft">How AirHail works, what the words mean, and what to do when something fails.</p>
      </header>

      <Card title="How a command works">
        <ol className="stack" style={{ paddingLeft: 20 }}>
          {FLOW.map(([t, d]) => <li key={t}><b>{t}.</b> <span className="soft">{d}</span></li>)}
        </ol>
      </Card>

      <Card title="Safety">
        <ul className="facts">
          <li><b>Payments, transfers and trades are never run by voice.</b> Even if you register one, AirHail refuses it and tells the person to do it themselves.</li>
          <li>Actions marked as risky ask the person to say or tap “yes” first.</li>
          <li>AirHail doesn't read your data. It sees the names of the screens and fields you describe, and the words of the command.</li>
          <li>Audio isn't saved. Numbers about commands (not their words, unless you are told otherwise) are kept for a limited time.</li>
          <li>If something goes wrong, <b>switch voice off in Settings</b>: it stops everywhere at once.</li>
        </ul>
      </Card>

      <Card title="Words used here">
        <dl className="stack">
          {TERMS.map(([t, d]) => <div key={t}><dt><b>{t}</b></dt><dd style={{ margin: 0 }} className="soft">{d}</dd></div>)}
        </dl>
      </Card>

      <Card title="Why commands fail, and what to do">
        <dl className="stack">
          {Object.entries(WHY).map(([k, [t, d]]) => <div key={k}><dt><b>{t}</b></dt><dd style={{ margin: 0 }} className="soft">{d}</dd></div>)}
        </dl>
      </Card>

      <Card title="Common problems">
        <dl className="stack">
          <div><dt><b>“Is it working?” says no page has connected</b></dt>
            <dd style={{ margin: 0 }} className="soft">Open your app in a browser with the SDK added. Check that the address in your browser's address bar is in your allowed addresses (Settings).</dd></div>
          <div><dt><b>A token was refused</b></dt>
            <dd style={{ margin: 0 }} className="soft">Check the secret in your backend matches the one you were given, that <code>aud</code> is your app key, and that the token expires within an hour. A server clock that is wrong by more than 30 seconds also fails.</dd></div>
          <div><dt><b>People say “it asked me if I said …”</b></dt>
            <dd style={{ margin: 0 }} className="soft">AirHail heard a name your app never mentioned and checks first. Add the names people use (customers, products, cities) as vocabulary.</dd></div>
          <div><dt><b>It's slow</b></dt>
            <dd style={{ margin: 0 }} className="soft">Commands matched from your descriptions are instant. Ones that need the language model take a few seconds. Describing more of your app moves more commands to the instant path (see Usage › Speed).</dd></div>
        </dl>
        <p className="small" style={{ marginTop: 14 }}>Still stuck? Contact your AirHail team and give them your app key.</p>
      </Card>
    </>
  );
}
