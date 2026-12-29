import { Legal } from "@/components/Legal";

export default function Privacy() {
  return (
    <Legal title="Privacy notice">
      <p>AirHail lets you run business software by voice. &ldquo;We&rdquo; here means the company or person who runs the AirHail
        server you use. If a company added AirHail to their own app, ask them too: they decide how their app uses it.</p>

      <h2>What happens when you give a command</h2>
      <ul>
        <li>Your recording is turned into text, on our server or by Google&apos;s speech service, depending on how the server is set up. AirHail doesn&apos;t save the recording.</li>
        <li>Simple commands are matched on our server. Others are sent to a language model provider (such as Google) with what you said,
          the app&apos;s menus and fields, and what is on the screen that is needed to carry out the command.</li>
        <li>The last few exchanges are held in memory for a few minutes, so that &ldquo;open it&rdquo; makes sense.</li>
      </ul>

      <h2>What we keep</h2>
      <ul>
        <li><b>Your account:</b> name, email address and a one-way fingerprint of your password.</li>
        <li><b>Numbers about each command:</b> when, whether it worked, how long it took, which screen or action, and a scrambled id in place of who you are. Kept for 90 days unless the server is set otherwise.</li>
        <li><b>Changes made by voice:</b> which action, when, and the scrambled id, but not what was filled in. Kept as long as the numbers.</li>
        <li><b>The words you said:</b> not kept, except in two cases. The people who run the server may keep the words of commands that failed for 14 days.
          A business may keep, for 14 days, the words of requests its app couldn&apos;t do. Those words can include names.</li>
        <li><b>Commands you make yourself:</b> the phrase and its steps, as you wrote them, until you delete them or your account.</li>
        <li><b>Phrases that worked:</b> a keyed fingerprint of the words, not the words, so the same phrase runs faster. Kept for 90 days after last use.</li>
        <li><b>Browser extension:</b> the sites you switched it on for and, if you switch learning on, how those sites are laid out (menus, fields, buttons and the choices in drop-down lists), not the rows, amounts or what you type. What the extension sends to be learned from is deleted after 30 days.</li>
        <li><b>Activity and connections:</b> changes to settings (kept a year) and the addresses that tried to connect.</li>
      </ul>

      <h2>Sharing</h2>
      <p>We don&apos;t sell your data. The speech and language model providers get what is described above, under their own terms.
        If you use the browser extension with learning on, how public websites are laid out is shared with other customers
        (<b>on unless you switch it off</b> under My sites), and only what at least two people have both seen. Sites on your own
        network are never shared.</p>

      <h2>Your choices</h2>
      <ul>
        <li>In the portal&apos;s Settings you can download your data and delete your account. Deleting removes it at once; layouts
          already shared with others stay, as they describe the website and not you.</li>
        <li>In the extension you can switch it off for any site, stop learning, or remove it.</li>
        <li>For anything else, including a complaint, contact whoever gave you access to this server.</li>
      </ul>
    </Legal>
  );
}
