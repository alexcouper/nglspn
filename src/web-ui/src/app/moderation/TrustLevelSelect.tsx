"use client";

import { useTranslations } from "next-intl";
import { TRUST_LEVELS, type TrustLevel } from "@/lib/api";

interface Props {
  value: TrustLevel;
  onChange: (level: TrustLevel) => void;
  disabled?: boolean;
  // Names the select for screen readers; the visible label is the caller's.
  label: string;
}

export function TrustLevelSelect({ value, onChange, disabled, label }: Props) {
  const t = useTranslations("moderation.trust");
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value as TrustLevel)}
      className="text-sm border border-border rounded-lg px-3 py-1.5 bg-white text-foreground focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent disabled:opacity-50"
    >
      {TRUST_LEVELS.map((level) => (
        <option key={level} value={level}>
          {t(`levels.${level}`)}
        </option>
      ))}
    </select>
  );
}

// The badge colour for a trust level, so a distrusted author stands out.
export function trustBadgeClass(level: TrustLevel): string {
  if (level === "distrusted") return "badge badge-error";
  if (level === "trusted") return "badge badge-success";
  return "badge badge-neutral";
}
