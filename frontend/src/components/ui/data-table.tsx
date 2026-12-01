import React from 'react'

export function ResponsiveTable({
  children,
  minWidthClass = 'min-w-[760px]',
}: {
  children: React.ReactNode
  minWidthClass?: string
}) {
  return (
    <div className="w-full overflow-x-auto rounded-lg border bg-card">
      <div className={minWidthClass}>{children}</div>
    </div>
  )
}
