import { Legal } from "@/components/Legal";

export default function Terms() {
  return (
    <Legal title="Terms of use">
      <p>&ldquo;We&rdquo; means the company or person who runs this AirHail server. By making an account you agree to these terms.</p>
      <h2>Using AirHail</h2>
      <ul>
        <li>Use it only on apps and websites you are allowed to use, and follow their rules.</li>
        <li>Keep your password and signing secret to yourself. You are responsible for what is done with them.</li>
        <li>If you add AirHail to your app, tell your people that speech is processed, and get their agreement where the law asks for it.</li>
        <li>Don&apos;t try to get at another customer&apos;s data, overload the service, or use it for anything unlawful.</li>
      </ul>
      <h2>What to expect</h2>
      <ul>
        <li>Speech can be misheard and a language model can misunderstand. Check what AirHail did, and read a confirmation before saying yes.</li>
        <li>Payments, transfers and trades are not run by voice. Do those yourself.</li>
        <li>The service is offered as it is, during a trial period, without a promise that it is always available.</li>
        <li>We may pause an account that breaks these terms or puts the service at risk.</li>
        <li>You can stop at any time by deleting your account in Settings.</li>
      </ul>
    </Legal>
  );
}
