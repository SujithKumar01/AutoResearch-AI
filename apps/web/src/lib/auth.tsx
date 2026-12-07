"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { ApiError, api, type Me } from "@/lib/api/client";

export const ME_KEY = ["me"] as const;

/** The signed-in user and their workspaces; `null` when signed out. */
export function useMe() {
  return useQuery<Me | null>({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        const { data } = await api.GET("/api/v1/auth/me");
        return data ?? null;
      } catch (err) {
        if (err instanceof ApiError && err.problem.status === 401) return null;
        throw err;
      }
    },
    staleTime: 60_000,
  });
}

export function useSignOut() {
  const qc = useQueryClient();
  const router = useRouter();
  return async () => {
    await api.POST("/api/v1/auth/logout").catch(() => undefined);
    qc.clear();
    router.replace("/login");
  };
}

/** Client-side guard for app pages. The API enforces access on every request regardless. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { data, isPending } = useMe();
  const router = useRouter();
  useEffect(() => {
    if (!isPending && data === null) router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
  }, [data, isPending, router]);
  if (isPending || !data) {
    return <p className="text-sm text-muted-foreground">Loading…</p>;
  }
  return <>{children}</>;
}
