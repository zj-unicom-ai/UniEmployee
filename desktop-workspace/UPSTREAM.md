# Desktop source origin

- Upstream: [different-ai/openwork](https://github.com/different-ai/openwork)
- Imported commit: `209186d8c6` (2026-11-20)
- Upstream license: MIT for repository content outside `ee/`; each bundled
  third-party component remains under its own license.
- License boundary: no content from OpenWork's `ee/` directory was imported.
  Its separate EE License is not used by this project.
- The upstream MIT `LICENSE` and package-level license/notice files remain in
  this workspace.

## UniEmployee adaptations

- This workspace replaces the previous hand-built desktop renderer as the
  product base. The previous simplified prototype has been removed; there is
  no parallel desktop renderer to maintain.
- Electron app metadata and installer identifiers are branded UniEmployee.
- The prior prototype's Yuanjing credential is migrated between Electron
  secure-storage files. The engine receives it through a process environment
  variable; the key is never written to source, logs, or OpenCode config.
- The engine's configured default model is adopted for a first new chat unless
  a user has already selected an app model.
- OpenWork-hosted task telemetry is disabled. Local conversation events remain
  on-device until a UniEmployee telemetry/audit contract is defined.
- The local OpenWork server and OpenCode engine remain the owner of desktop
  workspaces and tasks. UniEmployee's existing FastAPI digital-employee runtime
  stays separate until an explicit adapter maps identities, models, tools, and
  audit records between the two systems.

When updating upstream code, compare against the recorded commit and preserve
the MIT and third-party notices. Do not import `ee/` files or dependencies.
