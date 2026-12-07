"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api/client";
import { useMe } from "@/lib/auth";

const schema = z.object({
  name: z.string().trim().min(1, "Give the project a name.").max(120),
  description: z.string().trim().max(2000).optional(),
});

export default function ProjectsPage() {
  const { ws } = useParams<{ ws: string }>();
  const { data: me } = useMe();
  const role = me?.workspaces.find((w) => w.id === ws)?.role;
  const canWrite = role !== undefined && role !== "viewer";
  const qc = useQueryClient();

  const stats = useQuery({
    queryKey: ["stats", ws],
    queryFn: async () =>
      (await api.GET("/api/v1/workspaces/{workspace_id}/stats", { params: { path: { workspace_id: ws } } })).data,
  });
  const projects = useQuery({
    queryKey: ["projects", ws],
    queryFn: async () =>
      (await api.GET("/api/v1/workspaces/{workspace_id}/projects", {
        params: { path: { workspace_id: ws }, query: { limit: 100 } },
      })).data,
  });

  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { name: "" } });
  const create = useMutation({
    mutationFn: async (body: z.infer<typeof schema>) =>
      (await api.POST("/api/v1/workspaces/{workspace_id}/projects", {
        params: { path: { workspace_id: ws } },
        body: { name: body.name, description: body.description || null },
      })).data,
    onSuccess: () => {
      form.reset({ name: "", description: "" });
      void qc.invalidateQueries({ queryKey: ["projects", ws] });
      void qc.invalidateQueries({ queryKey: ["stats", ws] });
    },
  });

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
          <p className="text-sm text-muted-foreground">
            {stats.data ? `${stats.data.projects} projects · ${stats.data.datasets} datasets · ${stats.data.members} members`
              : " "}
            {role ? ` · you are ${role}` : ""}
          </p>
        </div>
      </div>

      {canWrite ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">New project</CardTitle>
            <CardDescription>A project groups the datasets and experiments for one question.</CardDescription>
          </CardHeader>
          <CardContent>
            <form className="grid gap-3 sm:grid-cols-[1fr_2fr_auto] sm:items-end"
                  onSubmit={form.handleSubmit((v) => create.mutate(v))}>
              <div className="space-y-1.5">
                <Label htmlFor="name">Name</Label>
                <Input id="name" placeholder="e.g. Customer churn" {...form.register("name")} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="description">Description (optional)</Label>
                <Input id="description" {...form.register("description")} />
              </div>
              <Button type="submit" disabled={create.isPending}>{create.isPending ? "Creating…" : "Create"}</Button>
            </form>
            {form.formState.errors.name ? (
              <p className="mt-2 text-xs text-destructive">{form.formState.errors.name.message}</p>
            ) : null}
            {create.error ? (
              <Alert variant="destructive" className="mt-3"><AlertDescription>{errorMessage(create.error)}</AlertDescription></Alert>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {projects.error ? (
        <Alert variant="destructive"><AlertDescription>{errorMessage(projects.error)}</AlertDescription></Alert>
      ) : projects.isPending ? (
        <p className="text-sm text-muted-foreground">Loading projects…</p>
      ) : projects.data?.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No projects yet{canWrite ? ". Create the first one above." : "."}</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {projects.data?.items.map((p) => (
            <li key={p.id}>
              <Link href={`/w/${ws}/projects/${p.id}`} className="block rounded-lg border p-4 hover:bg-muted/50">
                <p className="font-medium">{p.name}</p>
                <p className="line-clamp-2 text-sm text-muted-foreground">{p.description || "No description"}</p>
                <p className="mt-2 text-xs text-muted-foreground">Created {new Date(p.created_at).toLocaleDateString()}</p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
