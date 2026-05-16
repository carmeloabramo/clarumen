import * as React from "react"

const MOBILE_BREAKPOINT = 768

// Initialise synchronously from window.innerWidth so first render is correct.
// Otherwise wrappers that branch between two Radix dialog primitives (Sheet
// vs Dialog) flash the desktop variant on mount before the effect resolves.
export function useIsMobile() {
  const [isMobile, setIsMobile] = React.useState<boolean>(() =>
    typeof window !== "undefined" ? window.innerWidth < MOBILE_BREAKPOINT : false,
  )

  React.useEffect(() => {
    const mql = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT - 1}px)`)
    const onChange = () => {
      setIsMobile(window.innerWidth < MOBILE_BREAKPOINT)
    }
    mql.addEventListener("change", onChange)
    return () => mql.removeEventListener("change", onChange)
  }, [])

  return isMobile
}
