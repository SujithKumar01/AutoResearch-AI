"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { UploadBox } from "@/components/upload-box";
import { api, errorMessage, type Profile, type Version } from "@/lib/api/client";
import { useMe } from "@/lib/auth";

type Column = { column: string; kind: string; reason: string; missing_pct: number; n_unique: number; example: string };
type Rule = { rule: string; deduction: number; cap: number; explanation: string; evidence: Record<string, unknown> };

export default function DatasetPage() {
  const { ws, datasetId } = useParams<{ ws: string; datasetId: string }>();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const canWrite = (me?.workspaces.find((w) => w.id === ws)?.role ?? "viewer") !== "viewer";
  const [picked, setSelected] = useState<string | null>(null);

  const dataset = useQuery({
    queryKey: ["dataset", datasetId],
    queryFn: async () =>
      (await api.GET("/api/v1/datasets/{dataset_id}", { params: { path: { dataset_id: datasetId } } })).data,
  });
  const versions = useQuery({
    queryKey: ["versions", datasetId],
    queryFn: async () =>
      (await api.GET("/api/v1/datasets/{dataset_id}/versions", { params: { path: { dataset_id: datasetId } } })).data,
    refetchInterval: (q) => (q.state.data?.some((v) => v.status === "validating") ? 1500 : false),
  });
  const selected = picked ?? versions.data?.[0]?.id ?? null; // newest version unless one was picked
  const version = versions.data?.find((v) => v.id === selected);
  const ready = version?.status === "ready";

  const profile = useQuery({
    queryKey: ["profile", selected],
    enabled: ready,
    queryFn: async () =>
      (await api.GET("/api/v1/dataset-versions/{version_id}/profile", { params: { path: { version_id: selected! } } })).data,
  });
  const preview = useQuery({
    queryKey: ["preview", selected],
    enabled: ready,
    queryFn: async () =>
      (await api.GET("/api/v1/dataset-versions/{version_id}/preview", {
        params: { path: { version_id: selected! }, query: { limit: 20 } },
      })).data,
  });

  if (dataset.error) return <Alert variant="destructive"><AlertDescription>{errorMessage(dataset.error)}</AlertDescription></Alert>;

  return (
    <div className="space-y-8">
      <div>
        <Link href={`/w/${ws}/projects/${dataset.data?.project_id ?? ""}`} className="text-sm text-muted-foreground hover:underline">
          ← Project
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight">{dataset.data?.name ?? "…"}</h1>
      </div>

      <section className="grid gap-4 lg:grid-cols-[18rem_1fr]">
        <Card>
          <CardHeader><CardTitle className="text-base">Versions</CardTitle></CardHeader>
          <CardContent className="space-y-2">
            {versions.data?.map((v) => (
              <VersionRow key={v.id} v={v} active={v.id === selected} onClick={() => setSelected(v.id)} />
            ))}
          </CardContent>
        </Card>
        <div className="space-y-4">
          {version ? <VersionSummary v={version} canDownload={canWrite} /> : null}
          {version?.status === "validating" ? (
            <Alert><AlertTitle>Validating and profiling…</AlertTitle>
              <AlertDescription>This page updates by itself when the background job finishes.</AlertDescription></Alert>
          ) : null}
          {version?.status === "rejected" ? (
            <Alert variant="destructive">
              <AlertTitle>This file was rejected ({String(version.rejection?.code ?? "")})</AlertTitle>
              <AlertDescription>{String(version.rejection?.detail ?? "")}</AlertDescription>
            </Alert>
          ) : null}
          {profile.data ? <QualityCard p={profile.data} /> : null}
        </div>
      </section>

      {profile.data ? <ColumnsCard p={profile.data} /> : null}

      {preview.data ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Preview</CardTitle>
            <CardDescription>First {preview.data.rows.length} of {preview.data.total_rows.toLocaleString()} rows, as uploaded.</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader><TableRow>{preview.data.columns.map((c) => <TableHead key={c}>{c}</TableHead>)}</TableRow></TableHeader>
              <TableBody>
                {preview.data.rows.map((row, i) => (
                  <TableRow key={i}>
                    {row.map((cell, j) => (
                      <TableCell key={j} className="max-w-48 truncate font-mono text-xs">
                        {cell === null ? <span className="text-muted-foreground">∅</span> : String(cell)}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      ) : null}

      {canWrite ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Upload a new version</CardTitle>
            <CardDescription>Earlier versions stay unchanged, so past experiments remain reproducible.</CardDescription>
          </CardHeader>
          <CardContent>
            <UploadBox url={`/api/v1/datasets/${datasetId}/versions`} needsName={false} onUploaded={(r) => {
              setSelected(r.version.id);
              void qc.invalidateQueries({ queryKey: ["versions", datasetId] });
              void qc.invalidateQueries({ queryKey: ["dataset", datasetId] });
            }} />
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

function VersionRow({ v, active, onClick }: { v: Version; active: boolean; onClick: () => void }) {
  return (
    <button onClick={onClick} aria-pressed={active}
            className={`flex w-full items-center justify-between rounded-md border px-3 py-2 text-left text-sm ${active ? "border-primary bg-muted" : "hover:bg-muted/50"}`}>
      <span>v{v.version} · {new Date(v.created_at).toLocaleString()}</span>
      <StatusBadge status={v.status} />
    </button>
  );
}

function VersionSummary({ v, canDownload }: { v: Version; canDownload: boolean }) {
  return (
    <Card>
      <CardContent className="grid gap-x-6 gap-y-1 pt-6 text-sm sm:grid-cols-2">
        <Field label="File" value={v.original_filename} />
        <Field label="Size" value={`${(v.size_bytes / 1024).toFixed(1)} KB`} />
        <Field label="Rows × columns" value={v.n_rows != null ? `${v.n_rows.toLocaleString()} × ${v.n_columns}` : "–"} />
        <Field label="Encoding / delimiter" value={v.encoding ? `${v.encoding} / ${JSON.stringify(v.delimiter)}` : "–"} />
        <Field label="SHA-256" value={<span className="break-all font-mono text-xs">{v.sha256}</span>} />
        {canDownload ? (
          <div className="pt-1"><a className="text-sm underline" href={`/api/v1/dataset-versions/${v.id}/download`}>Download original</a></div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return <div><span className="text-muted-foreground">{label}: </span>{value}</div>;
}

function QualityCard({ p }: { p: Profile }) {
  const rules = (p.quality_breakdown as Rule[]).filter((r) => r.deduction > 0);
  const warnings = (p.profile.warnings as string[] | undefined) ?? [];
  const candidates = (p.profile.target_candidates as { column: string; task: string; reason: string }[] | undefined) ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-3 text-base">
          Data quality <span className="text-2xl font-semibold">{p.quality_score.toFixed(0)}</span>
          <Badge variant={p.quality_score >= 85 ? "default" : p.quality_score >= 70 ? "secondary" : "destructive"}>{p.quality_band}</Badge>
        </CardTitle>
        <CardDescription>100 minus capped deductions, each with its evidence. The score describes the data, not a model.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {rules.length ? (
          <ul className="space-y-1">
            {rules.map((r) => (
              <li key={r.rule} className="flex justify-between gap-4">
                <span>{r.explanation}</span><span className="shrink-0 font-mono">−{r.deduction}</span>
              </li>
            ))}
          </ul>
        ) : <p>No deductions.</p>}
        {warnings.length ? (
          <div><p className="font-medium">Warnings</p>
            <ul className="list-disc pl-5 text-muted-foreground">{warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>
        ) : null}
        {candidates.length ? (
          <div><p className="font-medium">Likely target</p>
            <ul className="text-muted-foreground">{candidates.map((c) => <li key={c.column}><code>{c.column}</code>: {c.task} ({c.reason})</li>)}</ul></div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function ColumnsCard({ p }: { p: Profile }) {
  const cols = p.profile.columns as Column[];
  const repairs = (p.profile.conversions as { column: string; change: string }[] | undefined) ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Columns ({cols.length})</CardTitle>
        <CardDescription>How each column will be used, and why. Repairs happen in a working copy, never in the original.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {repairs.length ? (
          <Alert><AlertTitle>Type repairs</AlertTitle>
            <AlertDescription><ul className="list-disc pl-5">{repairs.map((r) => <li key={r.column}><code>{r.column}</code>: {r.change}</li>)}</ul></AlertDescription></Alert>
        ) : null}
        <div className="overflow-x-auto">
          <Table>
            <TableHeader><TableRow>
              <TableHead>Column</TableHead><TableHead>Used as</TableHead><TableHead>Why</TableHead>
              <TableHead className="text-right">Missing</TableHead><TableHead className="text-right">Distinct</TableHead><TableHead>Example</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {cols.map((c) => (
                <TableRow key={c.column}>
                  <TableCell className="font-medium">{c.column}</TableCell>
                  <TableCell><Badge variant="outline">{c.kind}</Badge></TableCell>
                  <TableCell className="max-w-md whitespace-normal text-xs text-muted-foreground">{c.reason}</TableCell>
                  <TableCell className="text-right font-mono text-xs">{c.missing_pct}%</TableCell>
                  <TableCell className="text-right font-mono text-xs">{c.n_unique.toLocaleString()}</TableCell>
                  <TableCell className="max-w-40 truncate font-mono text-xs">{c.example}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
