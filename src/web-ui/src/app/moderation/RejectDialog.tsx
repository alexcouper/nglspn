"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Dialog } from "@/components/Dialog";
import type { RejectInput } from "@/lib/api";

interface Props {
  isOpen: boolean;
  subjectTitle: string;
  // An author-less subject has nobody to distrust.
  canDistrust: boolean;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (input: RejectInput) => void;
}

export function RejectDialog({
  isOpen,
  subjectTitle,
  canDistrust,
  busy,
  onCancel,
  onConfirm,
}: Props) {
  const t = useTranslations("moderation.reject");
  const tActions = useTranslations("common.actions");
  const [note, setNote] = useState("");
  const [distrust, setDistrust] = useState(false);

  const close = () => {
    setNote("");
    setDistrust(false);
    onCancel();
  };

  return (
    <Dialog isOpen={isOpen} onClose={close} labelledBy="reject-dialog-title">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onConfirm({ note: note.trim(), distrust_author: distrust });
        }}
        className="space-y-4"
      >
        <h2
          id="reject-dialog-title"
          className="text-lg font-semibold text-foreground break-words"
        >
          {t("title", { title: subjectTitle })}
        </h2>
        <div>
          <label htmlFor="reject-note" className="label">
            {t("noteLabel")}
          </label>
          <textarea
            id="reject-note"
            className="input"
            value={note}
            maxLength={2000}
            placeholder={t("notePlaceholder")}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
        {canDistrust && (
          <label className="flex items-start gap-2 text-sm text-foreground">
            <input
              type="checkbox"
              checked={distrust}
              onChange={(e) => setDistrust(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
            />
            <span>
              {t("distrust")}
              <span className="block text-xs text-muted-foreground mt-0.5">
                {t("distrustHint")}
              </span>
            </span>
          </label>
        )}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="btn-secondary"
            onClick={close}
            disabled={busy}
          >
            {tActions("cancel")}
          </button>
          <button type="submit" className="btn-primary" disabled={busy}>
            {t("confirm")}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
