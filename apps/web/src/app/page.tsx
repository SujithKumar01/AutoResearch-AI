import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const pillars = [
  {
    title: "Autonomous, but approved",
    body: "An agent profiles the data, proposes an experiment plan with a cost estimate, and waits for your approval before anything expensive runs.",
  },
  {
    title: "Leak-safe by construction",
    body: "Preprocessing lives inside the pipeline, the test set is sealed, and tuning, thresholds and ensembles are chosen on training data only.",
  },
  {
    title: "Reproducible",
    body: "Immutable, hashed configurations, dataset fingerprints and environment capture. Every rerun is classified as exact, within tolerance, different or inconclusive.",
  },
];

export default function Home() {
  return (
    <div className="space-y-10">
      <section className="space-y-4">
        <Badge variant="secondary">Phase 2 · accounts and datasets</Badge>
        <h1 className="text-3xl font-semibold tracking-tight">
          Reliable machine-learning experiments for tabular data
        </h1>
        <p className="max-w-2xl text-muted-foreground">
          Create an account, organise work into projects, and upload CSV datasets. Each upload is stored unchanged,
          versioned, validated and profiled, with a transparent data-quality score. Experiments and the agent arrive
          in the next phases.
        </p>
        <div className="flex gap-3">
          <Button asChild>
            <Link href="/register">Get started</Link>
          </Button>
          <Button asChild variant="outline">
            <Link href="/status">System status</Link>
          </Button>
        </div>
      </section>
      <section className="grid gap-4 md:grid-cols-3">
        {pillars.map((p) => (
          <Card key={p.title}>
            <CardHeader>
              <CardTitle className="text-base">{p.title}</CardTitle>
              <CardDescription>{p.body}</CardDescription>
            </CardHeader>
          </Card>
        ))}
      </section>
    </div>
  );
}
