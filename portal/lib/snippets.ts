// Copy-ready code for a customer's developers, filled in with their key and server.

export interface Where { key: string; server: string; signed: boolean }

const token = (a: Where, indent: string) => a.signed
  ? `,\n${indent}getToken: () => fetch("/airhail/token", { credentials: "same-origin" }).then((r) => r.text())` : "";

export const FRAMEWORKS = ["Script tag", "React", "Next.js", "Angular", "Vue"] as const;
export type Framework = (typeof FRAMEWORKS)[number];

export const INSTALL: Record<Framework, string> = {
  "Script tag": "No install: one script tag.",
  React: "npm install @airhail/web @airhail/react",
  "Next.js": "npm install @airhail/web @airhail/react",
  Angular: "npm install @airhail/web @airhail/angular",
  Vue: "npm install @airhail/web @airhail/vue",
};

export function integration(f: Framework, a: Where): string {
  switch (f) {
    case "Script tag":
      return `<script src="${a.server}/sdk/airhail.js"
        data-key="${a.key}"${a.signed ? `
        data-token="/airhail/token"` : ""}
        data-config="/airhail.json"></script>
<!-- /airhail.json describes your screens, questions and actions without any JavaScript:
     see "Describe your app in a file" in the AirHail integration guide. -->`;
    case "React":
      return `import { AirHailProvider, useAirHailScreens } from "@airhail/react";

export function Root() {
  return (
    <AirHailProvider options={{ server: "${a.server}", key: "${a.key}", ui: true${token(a, "      ")} }}>
      <App />
    </AirHailProvider>
  );
}

// In a component that is always mounted, so "open invoices" works from any page:
function App() {
  const navigate = useNavigate();
  useAirHailScreens({
    invoices: { title: "Invoices", open: () => navigate("/invoices") },
  });
  return <Routes />;
}`;
    case "Next.js":
      return `// app/airhail.tsx  — client component, so the SDK only runs in the browser
"use client";
import { AirHailProvider, useAirHailScreens } from "@airhail/react";
import { useRouter } from "next/navigation";

function Screens() {
  const router = useRouter();
  useAirHailScreens({ invoices: { title: "Invoices", open: () => router.push("/invoices") } });
  return null;
}

export function AirHail({ children }: { children: React.ReactNode }) {
  return (
    <AirHailProvider options={{ server: "${a.server}", key: "${a.key}", ui: true${token(a, "      ")} }}>
      <Screens />
      {children}
    </AirHailProvider>
  );
}

// app/layout.tsx:  <body><AirHail>{children}</AirHail></body>`;
    case "Angular":
      return `// main.ts
import { provideAirHail } from "@airhail/angular";

bootstrapApplication(AppComponent, {
  providers: [
    provideAirHail({ server: "${a.server}", key: "${a.key}", ui: true${token(a, "      ")} }),
  ],
});

// In the root component (always there):
import { airhailScreen } from "@airhail/angular";
export class AppComponent {
  constructor(router: Router) {
    airhailScreen("invoices", { title: "Invoices", open: () => router.navigate(["/invoices"]) });
  }
}`;
    case "Vue":
      return `// main.ts
import { AirHailPlugin } from "@airhail/vue";

createApp(App)
  .use(AirHailPlugin, { server: "${a.server}", key: "${a.key}", ui: true${token(a, "    ")} })
  .mount("#app");

// In the root component's setup():
import { useAirHailScreens } from "@airhail/vue";
useAirHailScreens({ invoices: { title: "Invoices", open: () => router.push("/invoices") } });`;
  }
}

export const BACKENDS = ["Node.js", "Python", "Java", "C#"] as const;
export type Backend = (typeof BACKENDS)[number];

/** The backend's one job: sign a short-lived token for the person who is signed in. */
export function tokenCode(b: Backend, a: Where): string {
  switch (b) {
    case "Node.js":
      return `// npm install jose        GET /airhail/token  (only for signed-in users)
import { SignJWT } from "jose";

const SECRET = new TextEncoder().encode(process.env.AIRHAIL_SECRET); // the secret from Settings; never in a page

app.get("/airhail/token", requireLogin, async (req, res) => {
  const token = await new SignJWT({})
    .setProtectedHeader({ alg: "HS256", typ: "JWT" })
    .setAudience("${a.key}")
    .setSubject(String(req.user.id))      // who is signed in
    .setIssuedAt()
    .setExpirationTime("15m")             // at most 1 hour
    .sign(SECRET);
  res.type("text/plain").send(token);
});`;
    case "Python":
      return `# pip install pyjwt        GET /airhail/token  (only for signed-in users)
import os, time, jwt

SECRET = os.environ["AIRHAIL_SECRET"]    # the secret from Settings; never in a page

def airhail_token(user_id: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"aud": "${a.key}", "sub": str(user_id), "iat": now, "exp": now + 15 * 60},   # at most 1 hour
        SECRET, algorithm="HS256")`;
    case "Java":
      return `// io.jsonwebtoken:jjwt-api / -impl / -jackson 0.12+     GET /airhail/token  (only for signed-in users)
SecretKey key = Keys.hmacShaKeyFor(System.getenv("AIRHAIL_SECRET").getBytes(StandardCharsets.UTF_8));

String token = Jwts.builder()
    .audience().add("${a.key}").and()
    .subject(String.valueOf(user.getId()))              // who is signed in
    .issuedAt(new Date())
    .expiration(new Date(System.currentTimeMillis() + 15 * 60 * 1000))   // at most 1 hour
    .signWith(key, Jwts.SIG.HS256)
    .compact();`;
    case "C#":
      return `// dotnet add package System.IdentityModel.Tokens.Jwt      GET /airhail/token  (only for signed-in users)
var key = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(Environment.GetEnvironmentVariable("AIRHAIL_SECRET")!));
var jwt = new JwtSecurityToken(
    audience: "${a.key}",
    claims: new[] { new Claim("sub", user.Id.ToString()) },      // who is signed in
    notBefore: DateTime.UtcNow,
    expires: DateTime.UtcNow.AddMinutes(15),                     // at most 1 hour
    signingCredentials: new SigningCredentials(key, SecurityAlgorithms.HmacSha256));
var token = new JwtSecurityTokenHandler().WriteToken(jwt);`;
  }
}

export const registerExample = `// Tell AirHail what your app can do. The more you describe, the fewer steps and the fewer failures.
useAirHailScreens({
  invoices: { title: "Invoices", params: { customer: "string" }, open: (p) => navigate("/invoices", p) },
});
useAirHailQuery("outstanding", { title: "Outstanding amount", handler: () => api.outstanding() });
useAirHailAction("send_reminder", { title: "Send payment reminder", risk: "confirm", handler: (p) => api.remind(p) });
// Payments, transfers and trades are never run by voice, whatever you register.`;
