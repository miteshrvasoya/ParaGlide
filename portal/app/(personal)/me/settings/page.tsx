"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { usePortal } from "@/components/data";
import { Badge, Card, Confirmed } from "@/components/ui";
import { YourData } from "@/components/YourData";
import { api } from "@/lib/api";
import { number, planName, times } from "@/lib/format";

export default function MySettings() {
  const { app } = usePortal();
  const router = useRouter();
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  return (
    <>
      <header>
        <h1>Settings</h1>
        <p className="soft">Your account, your plan and your password.</p>
      </header>
      <Card title="Account">
        <ul className="facts">
          <li>Name: <b>{app.owner || "–"}</b></li>
          <li>Email: <b>{app.email || "–"}</b></li>
        </ul>
      </Card>
      <Card title="Your plan" aside={<Badge>{planName(app)}</Badge>}>
        <p>Monthly commands: <b>{app.monthly_limit ? number(app.monthly_limit) : "no limit"}</b>{app.used_this_month !== null && ` (${number(app.used_this_month)} used this month)`}</p>
      </Card>
      <Card title="Portal password">
        <Confirmed label="Change password" success="Changed. Sign in again with the new password." onSubmit={async (password) => {
          if (next !== again) throw new Error("The two new passwords are different.");
          await api("POST", "/password", { password, new_password: next });
          setTimeout(() => router.replace("/login/personal/"), 800);
        }}>
          <div className="field">
            <label htmlFor="new">New password (at least 10 characters)</label>
            <input id="new" type="password" autoComplete="new-password" minLength={10} required value={next} onChange={(e) => setNext(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="again">New password again</label>
            <input id="again" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} />
          </div>
        </Confirmed>
      </Card>
      <YourData />
      <Card title="What AirHail keeps">
        <ul className="facts">
          <li>{app.keeps.on
            ? <>Numbers about each command (when, worked or failed, how fast, which screen or action) are kept for <b>{times(app.keeps.days, "day")}</b>.</>
            : "This server isn't keeping command numbers."}</li>
          <li>{app.keeps.text ? `The words of failed commands are kept for ${app.keeps.text_days} days.` : "What you say isn't kept."}</li>
          <li>Audio isn't saved. The addresses of the sites you switched on, and how they are laid out, are kept until you delete them.</li>
        </ul>
      </Card>
    </>
  );
}
