# UniEmployee Desktop

The desktop workspace is based on the complete MIT-licensed OpenWork desktop
source: React app, Electron shell, local workspace server, shared packages, and
their existing chat features. It uses the OpenCode engine and V2 SDK. This keeps
the mature conversation flow in one upstream codebase instead of rebuilding
each chat detail in a separate renderer.

## Workspace layout

- `apps/app/` — React desktop UI, including the session timeline, composer,
  attachments, dictation, message actions, scroll behavior, and approvals.
- `apps/desktop/` — Electron main process, preload bridge, local runtime, and
  packaging.
- `apps/server/` — local workspace/session API and OpenCode engine integration.
- `packages/` — shared UI, runtime, storage, and feature packages.
- The earlier simplified prototype has been removed. This OpenWork workspace
  is the only desktop product implementation.

## Development

Use Node.js 24.22.1 and pnpm 11.4, as pinned by `.nvmrc` and `package.json`.
From this directory:

```bash
pnpm install
pnpm dev
```

The desktop product name and bundle identifier are UniEmployee. Local task
history and workspaces are stored in the app's own data directory. The engine
imports model providers and the default model from the standard OpenCode config
files without changing those files. A Yuanjing credential saved by the former
prototype is migrated from Electron secure storage into the new app's secure
storage; its API key is passed to the engine process and never written into the
repository. The computer's configured OpenCode model is used for a new chat
when the user has not chosen an app default yet.

The current Magpie/Codex model has been verified with a first reply, follow-up
and restart recovery. Legacy Yuanjing secure-storage migration remains
unverified when the development app cannot decrypt the original credential.

## Local feature profile

Cloud UI entry points are hidden by default while local task flows are being
validated. `VITE_ENABLE_CLOUD_FEATURES=true` opts back into upstream cloud
navigation at build or dev-server startup. Local model providers (including
remote inference APIs), skills, attachments, files and browser tools remain
available. Cloud-dependent artifacts, automations, organization activity,
account login, sharing and remote computer routing are outside this profile.

Validation uses Bun 1.3.13 for tests requiring fake timers; the older system
Bun 1.3.3 does not expose the necessary timer APIs. See the Chinese
[verification report](../../docs/guide/desktop-core-verification-2026-11-22.md).

## Source and licensing

The upstream commit, license boundary, and UniEmployee-specific adaptations are
recorded in [UPSTREAM.md](./UPSTREAM.md). OpenWork's MIT `LICENSE` and bundled
third-party notices are retained. The upstream `ee/` directory is not included.
