import type { ReactNode } from "react";

export function Widget({
  title,
  subtitle,
  icon,
  actions,
  children,
  className = "",
  bare = false,
  bodyClassName = "",
}: {
  title?: string;
  subtitle?: string;
  icon?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bare?: boolean;
  bodyClassName?: string;
}) {
  return (
    <section className={`widget ${className}`.trim()}>
      {bare ? null : (
        <header className="widget-head">
          <div className="widget-title">
            {icon}
            <div>
              {title ? <h2>{title}</h2> : null}
              {subtitle ? <p>{subtitle}</p> : null}
            </div>
          </div>
          {actions ? <div className="widget-actions">{actions}</div> : null}
        </header>
      )}
      <div className={`widget-body ${bodyClassName}`.trim()}>{children}</div>
    </section>
  );
}
