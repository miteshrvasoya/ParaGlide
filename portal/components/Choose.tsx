"use client";
import Link from "next/link";
import { AuthLayout } from "@/components/AuthLayout";

/** Asked first: which of the two kinds of account. */
export function Choose({ to }: { to: "login" | "signup" }) {
  const signing = to === "login" ? "sign in" : "sign up";
  return (
    <AuthLayout>
      <div className="auth-card">
        <h1>How do you want to {signing}?</h1>
        <p className="soft">AirHail has a separate account and dashboard for each.</p>
        <Link className="choice" href={`/${to}/business`}>
          <b>As a business</b>
          <span>You built AirHail into your ERP or app. See your integration, usage and users.</span>
        </Link>
        <Link className="choice" href={`/${to}/personal`}>
          <b>As a customer</b>
          <span>You use AirHail with the browser extension, on the sites you choose. See your own sites and commands.</span>
        </Link>
        <p className="auth-switch">{to === "login"
          ? <>New to AirHail? <Link href="/signup">Create an account</Link></>
          : <>Already have an account? <Link href="/login">Sign in</Link></>}</p>
      </div>
    </AuthLayout>
  );
}
