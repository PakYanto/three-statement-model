import { LoginForm } from "@/components/login-form"
import { PageShell } from "@/components/product/workbench-primitives"

export default function Page() {
  return (
    <PageShell contentClassName="min-h-[calc(100svh-2rem)] items-center justify-center py-10 md:py-16">
      <div className="w-full max-w-[32rem]">
        <LoginForm />
      </div>
    </PageShell>
  )
}
