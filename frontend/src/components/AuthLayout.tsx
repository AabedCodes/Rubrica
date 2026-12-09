import type { ReactNode } from "react";

export function AuthLayout({ title, intro = false, children }: { title: string; intro?: boolean; children: ReactNode }) {
  return (
    <div className={intro ? "auth-shell auth-intro" : "auth-shell"}>
      <div className="auth-brand-panel">
        <div className="brand auth-brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>Rubrica</span>
        </div>
        <div className="auth-chapter" aria-hidden="true">
          <div className="auth-paper auth-paper-back" />
          <div className="auth-paper auth-paper-front">
            <span className="auth-paper-heading" />
            <span className="auth-paper-row"><span className="auth-paper-check" /></span>
            <span className="auth-paper-row"><span className="auth-paper-check" /></span>
            <span className="auth-paper-row"><span className="auth-paper-check" /></span>
          </div>
        </div>
      </div>
      <main className="auth-main">
        <div className="auth-page">
          <header className="auth-heading">
            <h1>{title}</h1>
          </header>
          {children}
        </div>
      </main>
    </div>
  );
}
