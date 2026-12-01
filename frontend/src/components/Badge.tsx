import type { ReactNode } from "react";
import type { StatusTone } from "../format";

interface BadgeProps {
  tone: StatusTone;
  pulse?: boolean;
  children: ReactNode;
}

export function Badge({ tone, pulse = false, children }: BadgeProps) {
  return (
    <span className={`badge badge--${tone}${pulse ? " badge--pulse" : ""}`}>
      <span className="badge__dot" aria-hidden="true" />
      {children}
    </span>
  );
}
