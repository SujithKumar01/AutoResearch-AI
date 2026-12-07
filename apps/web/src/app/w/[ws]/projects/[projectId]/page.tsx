"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { UploadBox } from "@/components/upload-box";
import { api, errorMessage } from "@/lib/api/client";
import { useMe } from "@/lib/auth";

function formatBytes(n: number): string {
  return n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`;
}

export default function ProjectPage() {
  const { ws, projectId } = useParams<{ ws: string; projectId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const canWrite = (me?.workspaces.find((w) => w.id === ws)?.role ?? "viewer") !== "viewer";

  const project = useQuery({
    queryKey: ["project", projectId],
    queryFn: async () =>
      (await api.GET("/api/v1/projects/{project_id}", { params: { path: { project_id: projectId } } })).data,
  });
  const datasets = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: async () =>
      (await api.GET("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: projectId }, query: { limit: 100 } },
      })).data,
    // Keep polling while any dataset is still being validated.
    refetchInterval: (q) => (q.state.data?.items.some((d) => d.latest?.status === "validating") ? 2000 : false),
  });

  if (project.error) {
    return <Alert variant="destructive"><AlertDescription>{errorMessage(project.error)}</AlertDescription></Alert>;
  }

  return (
    <div className="space-y-8">
      <div>
        <Link href={`/w/${ws}`} className="text-sm text-muted-foreground hover:underline">← Projects</Link>
        <h1 className="text-2xl font-semibold tracking-tight">{project.data?.name ?? "…"}</h1>
        <p className="text-sm text-muted-foreground">{project.data?.description}</p>
      </div>

      {canWrite ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Add a dataset</CardTitle>
            <CardDescription>
              The original file is stored unchanged. It is then validated and profiled in the background.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <UploadBox url={`/api/v1/projects/${projectId}/datasets`} needsName onUploaded={(r) => {
              void qc.invalidateQueries({ queryKey: ["datasets", projectId] });
              router.push(`/w/${ws}/datasets/${r.dataset.id}`);
            }} />
          </CardContent>
        </Card>
      ) : null}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Datasets</h2>
        {datasets.error ? (
          <Alert variant="destructive"><AlertDescription>{errorMessage(datasets.error)}</AlertDescription></Alert>
        ) : datasets.data?.items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No datasets yet.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Version</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Rows × columns</TableHead>
                <TableHead className="text-right">Size</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {datasets.data?.items.map((d) => (
                <TableRow key={d.id} className="cursor-pointer" onClick={() => router.push(`/w/${ws}/datasets/${d.id}`)}>
                  <TableCell className="font-medium">
                    <Link href={`/w/${ws}/datasets/${d.id}`} className="hover:underline">{d.name}</Link>
                  </TableCell>
                  <TableCell>v{d.latest_version}</TableCell>
                  <TableCell>{d.latest ? <StatusBadge status={d.latest.status} /> : null}</TableCell>
                  <TableCell className="text-right font-mono text-xs">
                    {d.latest?.n_rows != null ? `${d.latest.n_rows.toLocaleString()} × ${d.latest.n_columns}` : "–"}
                  </TableCell>
                  <TableCell className="text-right">{d.latest ? formatBytes(d.latest.size_bytes) : "–"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </div>
  );
}
