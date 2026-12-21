"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { OctagonX } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import type { SystemStatus } from "@/lib/types";

/** Always-visible kill switch. Halting is deliberately low-friction (trader role, no step-up);
 * resuming requires an administrator with MFA step-up. */
export function EmergencyStop({ halted, canHalt }: { halted: boolean; canHalt: boolean }) {
  const [open, setOpen] = React.useState(false);
  const [reason, setReason] = React.useState("Manual emergency stop");
  const qc = useQueryClient();
  const halt = useMutation({
    mutationFn: () => api<SystemStatus>("/system/halt", { body: { reason } }),
    onSuccess: (status) => {
      qc.setQueryData(["system-status"], status);
      setOpen(false);
    },
  });

  if (halted) {
    return (
      <span className="inline-flex h-7 items-center gap-1.5 rounded-sm border border-down/70 bg-down-dim px-2.5 text-[11px] font-semibold tracking-wider text-down uppercase">
        <OctagonX className="size-3.5" /> Trading halted
      </span>
    );
  }
  return (
    <>
      <Button variant="danger" onClick={() => setOpen(true)} disabled={!canHalt} title={canHalt ? undefined : "Requires trader role"}>
        <OctagonX /> Emergency stop
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent
          title="Halt all trading"
          description="Blocks every new order across all modes until an administrator resumes with MFA. Existing broker positions are not closed automatically in Phase 1."
        >
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              halt.mutate();
            }}
          >
            <Field label="Reason (recorded in the audit log)">
              <Input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} required autoFocus />
            </Field>
            {halt.error ? <p className="text-[12px] text-down">{errorMessage(halt.error)}</p> : null}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="danger" disabled={halt.isPending}>
                <OctagonX /> Halt trading
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
