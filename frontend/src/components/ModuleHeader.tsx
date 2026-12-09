import type { ReactNode } from "react";

export function ModuleHeader({
  title,
  meta,
  action,
  tone = "course",
}: {
  title: ReactNode;
  meta?: ReactNode;
  action?: ReactNode;
  tone?: "course" | "conversation" | "review";
}) {
  return (
    <header className={`module-heading module-heading-${tone}`}>
      <div className="module-heading-copy">
        <h1>{title}</h1>
        {meta && <p className="module-heading-meta">{meta}</p>}
      </div>
      {action && <div className="module-heading-action">{action}</div>}
      <div className="module-heading-art" aria-hidden="true"><span /><span /><span /></div>
    </header>
  );
}

export function ModuleTable({ label, children }: { label: string; children: ReactNode }) {
  return <div className="table-scroll module-table" role="region" aria-label={label} tabIndex={0}>{children}</div>;
}
