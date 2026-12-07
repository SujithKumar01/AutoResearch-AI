import { Suspense, type ReactNode } from "react";

import { RequireAuth } from "@/lib/auth";

// Workspace pages read URL params on the client, which (with Cache Components) must sit inside Suspense.
export default function WorkspaceLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
      <RequireAuth>{children}</RequireAuth>
    </Suspense>
  );
}
