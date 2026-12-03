# Assigned digital employees in desktop

Availability: sign in to UniEmployee in the desktop app.

## What changes

After signing in to a UniEmployee platform, people enter the normal desktop workbench. Their assigned digital employees appear in a separate sidebar section as optional task starters; having no employee assignments does not block ordinary chat. Selecting an employee starts a new local task and shows an employee tag in that task's composer. Sending a message in that task adds the employee's persona and assigned skill instructions to that conversation only.

The desktop app fetches employee context from the configured UniEmployee API with the signed-in user's token. The API checks the assignment before returning persona or skill content. Only skill content for the employee attached to the current conversation is included in that chat's system context. Ordinary tasks and other conversations do not inherit the employee. The employee tag can be removed from a conversation. OpenCode still runs locally with its existing workspace and tool permissions; this feature does not grant the platform employee's server-side tools to the local agent.

## Trying it

Sign in to the desktop app with a UniEmployee account that has at least two employee assignments. Confirm login opens the ordinary workbench without requiring an employee choice, and a regular new task has no employee tag. Start a task from an employee row and confirm its composer shows that employee and its persona and assigned skills guide the reply. Switch to a regular task and confirm it has no employee context. Verify an unassigned employee cannot be loaded by calling the same API with that user's token.

## Signing out

Signing out hides the employee roster and stops attaching employee context to new messages. Existing local sessions and their messages remain readable; employee-to-session selections are stored locally and cleared on sign-out. No new records are written to the UniEmployee platform.

## What to watch

Watch desktop send errors when the employee context endpoint is unavailable or an assignment has been revoked. The client stops before sending when it cannot verify the selected employee's current context.

