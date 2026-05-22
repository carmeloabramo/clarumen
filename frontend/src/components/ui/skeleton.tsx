import { cn } from "@/lib/utils"

function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      style={{ animation: "calm-pulse 2.2s cubic-bezier(.32,.72,.36,1) infinite" }}
      className={cn("rounded-md bg-muted/60", className)}
      {...props}
    />
  )
}

export { Skeleton }
