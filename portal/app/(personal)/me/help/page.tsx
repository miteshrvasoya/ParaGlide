import Link from "next/link";
import { Card } from "@/components/ui";

const STEPS: [string, string][] = [
  ["Install the extension", "Install AirHail in Edge or Chrome, and set the voice server's address in its settings."],
  ["Sign it in", "On My sites press Get a code, and paste it into the extension's settings."],
  ["Switch a site on", "Open the site, click the AirHail button and choose Switch on for this site."],
  ["Talk or type", "Alt+L to talk, Alt+K to type, Esc to stop. Deleting, sending, submitting and security changes ask first."],
];

export default function MyHelp() {
  return (
    <>
      <header>
        <h1>Help</h1>
        <p className="soft">Getting started with AirHail on the sites you use.</p>
      </header>
      <Card title="Four steps">
        <ol className="facts">{STEPS.map(([t, d]) => <li key={t}><b>{t}.</b> {d}</li>)}</ol>
        <p className="small" style={{ marginTop: 10 }}><Link href="/me/sites">Go to My sites</Link></p>
      </Card>
      <Card title="Good to know">
        <ul className="facts">
          <li>Payments, transfers and trades are never run by voice.</li>
          <li>AirHail can&apos;t read password or card fields.</li>
          <li>Don&apos;t switch it on for sites whose content may not go to your voice server and its language model.</li>
        </ul>
      </Card>
    </>
  );
}
