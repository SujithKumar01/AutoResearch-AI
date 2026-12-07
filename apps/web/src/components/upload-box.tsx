"use client";

import { useRef, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { errorMessage, uploadFile, type Schemas } from "@/lib/api/client";

const MAX_MB = 200;

/** Uploads a CSV either as a new dataset (needs a name) or as a new version of an existing one. */
export function UploadBox({ url, needsName, onUploaded }: {
  url: string;
  needsName: boolean;
  onUploaded: (result: Schemas["UploadOut"]) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pick = (f: File | null) => {
    setError(null);
    setFile(f);
    if (f && needsName && !name) setName(f.name.replace(/\.(csv|tsv|txt)$/i, ""));
  };

  const submit = async () => {
    if (!file) return setError("Choose a CSV file first.");
    if (file.size > MAX_MB * 1024 * 1024) return setError(`The file is larger than ${MAX_MB} MB.`);
    if (needsName && !name.trim()) return setError("Give the dataset a name.");
    setError(null);
    setProgress(0);
    try {
      const target = needsName ? `${url}?name=${encodeURIComponent(name.trim())}` : url;
      const result = await uploadFile(target, file, setProgress, crypto.randomUUID());
      setFile(null);
      setName("");
      if (fileRef.current) fileRef.current.value = "";
      onUploaded(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setProgress(null);
    }
  };

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-[2fr_1fr_auto] sm:items-end">
        <div className="space-y-1.5">
          <Label htmlFor="file">CSV file (max {MAX_MB} MB)</Label>
          <Input id="file" ref={fileRef} type="file" accept=".csv,.tsv,.txt,text/csv"
                 onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        </div>
        {needsName ? (
          <div className="space-y-1.5">
            <Label htmlFor="dataset-name">Dataset name</Label>
            <Input id="dataset-name" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
        ) : <div />}
        <Button onClick={submit} disabled={progress !== null}>
          {progress !== null ? "Uploading…" : needsName ? "Upload dataset" : "Upload new version"}
        </Button>
      </div>
      {progress !== null ? <Progress value={Math.round(progress * 100)} aria-label="Upload progress" /> : null}
      {error ? <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert> : null}
    </div>
  );
}
