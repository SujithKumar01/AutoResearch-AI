import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";

import { UserNav } from "@/components/user-nav";

import { Providers } from "./providers";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "AutoResearch AI", template: "%s · AutoResearch AI" },
  description: "Autonomous, reliability-checked machine-learning experimentation for tabular data.",
};

const nav = [
  { href: "/", label: "Overview" },
  { href: "/status", label: "System status" },
] as const;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col bg-background text-foreground">
        <Providers>
          <header className="border-b">
            <div className="mx-auto flex h-14 w-full max-w-5xl items-center gap-8 px-6">
              <Link href="/" className="font-semibold tracking-tight">
                AutoResearch<span className="text-muted-foreground"> AI</span>
              </Link>
              <nav aria-label="Main" className="flex gap-5 text-sm text-muted-foreground">
                {nav.map((item) => (
                  <Link key={item.href} href={item.href} className="hover:text-foreground">
                    {item.label}
                  </Link>
                ))}
              </nav>
              <Suspense fallback={<div className="ml-auto h-8" />}>
                <UserNav />
              </Suspense>
            </div>
          </header>
          <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-10">{children}</main>
          <footer className="border-t py-4 text-center text-xs text-muted-foreground">
            MSc capstone · Phase 2: accounts, workspaces and datasets
          </footer>
        </Providers>
      </body>
    </html>
  );
}
