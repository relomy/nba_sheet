import { TriangleAlert } from "lucide-react";
import "./say.css";

/** What happened and what to do about it, standing where the lineup would. The buttons are not part of the message. */
export function Say({ title, body, role = "status", bare, children }: {
  title: string; body?: string; role?: "status" | "alert"; bare?: boolean; children?: React.ReactNode;
}) {
  return <div className={`say${bare ? " bare" : ""}`}>
    <div role={role}><h2>{title}</h2>{body && <p>{body}</p>}</div>
    {children && <div className="say-actions">{children}</div>}
  </div>;
}

/** One line above the page about the data on it; a tone adds the warning triangle. */
export function Notice({ tone, role = "status", onDismiss, children }: {
  tone?: "warn" | "bad"; role?: "status" | "alert"; onDismiss?: () => void; children: React.ReactNode;
}) {
  return <div className={`strip${tone ? ` ${tone}` : ""}`}>
    {tone && <TriangleAlert size={17} strokeWidth={2.3} aria-hidden="true" />}
    <span role={role}>{children}</span>
    {onDismiss && <button type="button" onClick={onDismiss}>Dismiss</button>}
  </div>;
}
