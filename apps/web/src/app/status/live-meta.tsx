"use client";

import { useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api/client";

/** Fetched from the browser through the same-origin /api/v1 proxy, using the generated typed client. */
export function LiveMeta() {
  const { data, error, isPending, dataUpdatedAt } = useQuery({
    queryKey: ["meta"],
    queryFn: async () => {
      const { data, response } = await api.GET("/api/v1/meta");
      const status = response.status; // read before narrowing: the spec declares no error body for this route
      if (!response.ok || !data) throw new Error(`HTTP ${status}`);
      return { meta: data, requestId: response.headers.get("x-request-id") };
    },
    refetchInterval: 15_000,
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          API version{" "}
          {isPending ? (
            <Badge variant="outline">loading</Badge>
          ) : error ? (
            <Badge variant="destructive">error</Badge>
          ) : (
            <Badge variant="secondary">{data.meta.api_version}</Badge>
          )}
        </CardTitle>
        <CardDescription>Browser → web proxy → API, refreshed every 15 seconds.</CardDescription>
      </CardHeader>
      <CardContent className="text-sm">
        {error ? (
          <p className="text-destructive">Could not reach the API through the proxy: {error.message}</p>
        ) : data ? (
          <dl className="grid grid-cols-[10rem_1fr] gap-y-1">
            <dt className="text-muted-foreground">Service</dt>
            <dd>{data.meta.service} {data.meta.version}</dd>
            <dt className="text-muted-foreground">Environment</dt>
            <dd>{data.meta.environment}</dd>
            <dt className="text-muted-foreground">Build</dt>
            <dd className="font-mono">{data.meta.git_sha}</dd>
            <dt className="text-muted-foreground">Last request ID</dt>
            <dd className="font-mono text-xs">{data.requestId}</dd>
            <dt className="text-muted-foreground">Checked</dt>
            <dd>{new Date(dataUpdatedAt).toLocaleTimeString()}</dd>
          </dl>
        ) : null}
      </CardContent>
    </Card>
  );
}
