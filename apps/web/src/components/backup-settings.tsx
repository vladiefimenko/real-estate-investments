"use client";

import { DatabaseBackup, Download } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Callout } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/primitives";
import { download } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function BackupTab() {
  const { hasRole } = useAuth();
  const [busy, setBusy] = useState(false);
  const isOwner = hasRole("owner");

  const run = async () => {
    setBusy(true);
    try {
      await download("/api/org/backup", "axiom-backup.zip");
      toast.success("Backup downloaded. Keep it somewhere safe: it contains your confidential deal data.");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Backup failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <DatabaseBackup className="size-4" /> Backup
        </CardTitle>
        <CardDescription>Keep your own copy of this workspace, outside the hosting provider.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-3 rounded-md border bg-muted/30 p-4">
          <div className="mr-auto max-w-xl">
            <div className="text-sm font-medium">Download a full backup</div>
            <p className="text-xs text-muted-foreground">
              One ZIP file with every deal, scenario, underwriting result, financing structure, verified value, IC vote and
              activity record, plus the original documents you uploaded. Passwords and keys are never included.
            </p>
          </div>
          <Button onClick={run} loading={busy} disabled={!isOwner}>
            <Download /> Download backup
          </Button>
        </div>
        {!isOwner && <p className="text-xs text-muted-foreground">Only the workspace owner can download a backup.</p>}
        <Callout title="Automatic nightly backups">
          The whole database is also copied every night, locked with a password and kept for 90 days on GitHub (Actions →
          Nightly database backup). Each download here is recorded in the audit log.
        </Callout>
      </CardContent>
    </Card>
  );
}
