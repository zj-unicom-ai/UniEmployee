/**
 * UniEmployee does not send local task telemetry to OpenWork's hosted service.
 * Keep this hook at the event boundary so a UniEmployee analytics/audit adapter
 * can be added without changing the session stream implementation.
 */
export function observeModelsTaskEvent(
  _workspaceId: string,
  _event: { type: string; properties?: unknown },
): void {
  // Local conversation events stay on this device until UniEmployee defines an
  // explicit, consented telemetry contract.
}
