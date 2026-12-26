// The page frame inside the shell (the shell itself is Layout/AppShell.jsx): title, subtitle, actions, content.
export default function DashboardLayout({ title, subtitle, actions, children }) {

  return (

    <div className="page-in">

      {title && (
        <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">

          <div>
            <h1 className="font-display text-3xl text-emerald-50 md:text-[2.5rem] md:leading-tight">{title}</h1>
            {subtitle && <p className="mt-1.5 text-sm text-emerald-100/60 md:text-base">{subtitle}</p>}
          </div>

          {actions}

        </div>
      )}

      {children}

    </div>

  )

}
