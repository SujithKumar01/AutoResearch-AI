import { connection } from "next/server";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiInternalUrl, type Readiness } from "@/lib/api/client";

const LABELS: Record<string, string> = {
  database: "PostgreSQL",
  migrations: "Database migrations",
  redis: "Redis (job queue)",
  object_storage: "Object storage (S3)",
};

type Outcome = { kind: "ok"; body: Readiness; httpStatus: number } | { kind: "unreachable"; reason: string };

async function loadReadiness(): Promise<Outcome> {
  await connection(); // always evaluated per request, never prerendered
  try {
    // /readyz is outside /api/v1, so the server calls the API directly.
    const res = await fetch(`${apiInternalUrl()}/readyz`, { cache: "no-store", signal: AbortSignal.timeout(5000) });
    return { kind: "ok", body: (await res.json()) as Readiness, httpStatus: res.status };
  } catch (err) {
    return { kind: "unreachable", reason: err instanceof Error ? err.name : "Error" };
  }
}

export async function DependencyStatus() {
  const outcome = await loadReadiness();

  if (outcome.kind === "unreachable") {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            API <Badge variant="destructive">unreachable</Badge>
          </CardTitle>
          <CardDescription>
            The web server could not reach the API ({outcome.reason}). Start it with <code>make api</code>.
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const { body } = outcome;
  const ready = body.status === "ready";
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          Platform {ready ? <Badge>ready</Badge> : <Badge variant="destructive">not ready</Badge>}
        </CardTitle>
        <CardDescription>GET /readyz returned HTTP {outcome.httpStatus}.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y rounded-md border">
          {Object.entries(body.checks).map(([name, check]) => (
            <li key={name} className="flex items-center justify-between px-4 py-3 text-sm">
              <span>{LABELS[name] ?? name}</span>
              <span className="flex items-center gap-3">
                {check.detail ? <span className="text-xs text-muted-foreground">{check.detail}</span> : null}
                <span className="font-mono text-xs text-muted-foreground">{check.duration_ms} ms</span>
                <Badge variant={check.status === "ok" ? "secondary" : "destructive"}>{check.status}</Badge>
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
