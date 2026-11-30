// The local viewer performs no analytics or external navigation. These helpers
// remain as no-ops so callers do not need to branch on whether telemetry is
// available.
export function track(_event: string, _props: Record<string, string | undefined> = {}): void {
  /* local-only build: no beacons */
}

export function trackCta(_cta: string, _surface?: string): void {
  /* local-only build: no beacons */
}
