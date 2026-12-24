import { Activity, Moon, Sun } from "lucide-react";
import "./app-header.css";

/** A set of exclusive choices drawn as one track, the selected one raised. */
export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string; options: readonly { value: T; label: string }[]; value: T; onChange: (value: T) => void;
}) {
  return <div className="seg" role="group" aria-label={label}>{options.map((option) => (
    <button key={option.value} type="button" aria-pressed={value === option.value} onClick={() => onChange(option.value)}><span>{option.label}</span></button>
  ))}</div>;
}

/** The header every page shares; `children` sits between the wordmark and the theme button. */
export function AppHeader({ theme, onThemeChange, children }: { theme: "light" | "dark"; onThemeChange: () => void; children?: React.ReactNode }) {
  return <header className="app-header"><div className="app-header-inner">
    <a className="app-brand" href="#top" aria-label="Slate dashboard">
      <span className="app-mark"><Activity size={18} strokeWidth={2.4} /></span><span className="app-word">slate<i /></span>
    </a>
    {children}
    <button className="app-theme" type="button" onClick={onThemeChange} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
      {theme === "dark" ? <Sun size={20} /> : <Moon size={20} />}
    </button>
  </div></header>;
}
