import { Suspense } from "react"

import { PageShell } from "@/components/product/workbench-primitives"
import { Skeleton } from "@/components/ui/skeleton"
import { WorkspaceClient } from "./workspace-client"

function WorkspaceFallback() {
  return (
    <PageShell>
      <div className="grid gap-6 xl:grid-cols-[19rem_minmax(0,1fr)]">
        <Skeleton className="h-80 rounded-xl" />
        <div className="flex flex-col gap-6">
          <Skeleton className="h-56 rounded-xl" />
          <Skeleton className="h-72 rounded-xl" />
        </div>
      </div>
    </PageShell>
  )
}

export default function WorkspacePage() {
  return (
    <Suspense fallback={<WorkspaceFallback />}>
      <WorkspaceClient />
    </Suspense>
  )
}
