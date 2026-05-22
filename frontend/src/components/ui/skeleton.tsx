import { cn } from "@/lib/utils"

function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("rounded-md bg-border animate-calm-pulse", className)}
      {...props}
    />
  )
}

export { Skeleton }
