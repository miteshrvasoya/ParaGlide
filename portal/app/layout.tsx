import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AirHail customer portal",
  description: "Set up AirHail voice control in your app, check that it works, and see how it is doing.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
