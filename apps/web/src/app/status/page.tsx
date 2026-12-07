import type { Metadata } from "next";
import { Suspense } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { DependencyStatus } from "./dependency-status";
import { LiveMeta } from "./live-meta";

export const metadata: Metadata = { title: "System status" };

export default function StatusPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">System status</h1>
        <p className="text-sm text-muted-foreground">
          Live readiness of every service the platform depends on, checked by the API on each request.
        </p>
      </div>
      <Suspense fallback={<StatusSkeleton />}>
        <DependencyStatus />
      </Suspense>
      <LiveMeta />
    </div>
  );
}

function StatusSkeleton() {
  return (
    <Card aria-busy="true">
      <CardHeader>
        <CardTitle className="text-base">Checking dependencies…</CardTitle>
      </CardHeader>
      <CardContent className="h-24 animate-pulse rounded-md bg-muted" />
    </Card>
  );
}
