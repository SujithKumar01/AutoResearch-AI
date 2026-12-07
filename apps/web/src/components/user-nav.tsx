"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { useMe, useSignOut } from "@/lib/auth";

export function UserNav() {
  const { data: me } = useMe();
  const signOut = useSignOut();
  const router = useRouter();
  const params = useParams<{ ws?: string }>();
  if (!me) {
    return (
      <div className="ml-auto flex gap-2">
        <Button asChild variant="ghost" size="sm"><Link href="/login">Sign in</Link></Button>
        <Button asChild size="sm"><Link href="/register">Create account</Link></Button>
      </div>
    );
  }
  const current = params.ws ?? me.workspaces[0]?.id;
  return (
    <div className="ml-auto flex items-center gap-3 text-sm">
      <label className="sr-only" htmlFor="workspace">Workspace</label>
      <select id="workspace" className="h-8 rounded-md border bg-background px-2" value={current}
              onChange={(e) => router.push(`/w/${e.target.value}`)}>
        {me.workspaces.map((w) => (
          <option key={w.id} value={w.id}>{w.name} ({w.role})</option>
        ))}
      </select>
      <span className="hidden text-muted-foreground sm:inline">{me.user.display_name}</span>
      <Button variant="outline" size="sm" onClick={signOut}>Sign out</Button>
    </div>
  );
}
