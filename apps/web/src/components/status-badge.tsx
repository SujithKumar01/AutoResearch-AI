import { Badge } from "@/components/ui/badge";

const STYLES: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  ready: "default",
  validating: "secondary",
  uploaded: "secondary",
  rejected: "destructive",
};

export function StatusBadge({ status }: { status: string }) {
  return <Badge variant={STYLES[status] ?? "outline"}>{status}</Badge>;
}
