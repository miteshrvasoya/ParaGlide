"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Card, Confirmed } from "@/components/ui";
import { API, api } from "@/lib/api";

/** Take a copy of everything, or delete the account. */
export function YourData({ locked }: { locked?: boolean }) {
  const router = useRouter();
  const [sure, setSure] = useState(false);
  return (
    <Card title="Your data">
      <div className="stack">
        <p>See the <Link href="/privacy">privacy notice</Link> for what is kept and for how long.</p>
        {locked ? <p className="small">This app is set in the server&apos;s .env file. Ask whoever runs the server about its data.</p> : <>
          <div><a className="button" href={`${API}/my-data`} download>Download my data</a></div>
          <label className="check"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />
            I want to delete my account. Voice stops at once for everyone using it, and this can&apos;t be undone.</label>
          {sure && (
            <Confirmed label="Delete my account" danger onSubmit={async (password) => {
              await api("POST", "/delete-account", { password });
              router.replace("/login/");
            }} />
          )}
        </>}
      </div>
    </Card>
  );
}
