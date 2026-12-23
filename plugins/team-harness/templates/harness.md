# Project profile

Copy this file to `.claude/harness.md` in the project and fill it in. The shared skills read it for everything that differs between projects. Keep it short: facts and commands, no procedures.

## Owner

`<Who decides what waits for the owner: a name or a role. A request to merge from anyone else is not the owner's approval.>`

## Commands

- **Check:** `<the command that must pass before a pull request, e.g. python scripts/check.py --base origin/main>`
- **Tests:** `<test command, or "none">`
- **Change note:** `<command that creates the change note, or "none">`
- **Regenerate generated files:** `<command, or "none">`

## Git

- **Lane:** `<optional lane id for multi-org workstations, e.g. org-a; omit on single-org setups>`
- **Default branch:** `main`
- **Branch prefix:** `<e.g. feat/ or kb/>`
- **Account check before pushing:** `<a command and the output it must print, or "none">`
- **Merge method:** `<squash | merge>`
- **Direct pushes to the default branch:** `<how they are prevented: branch protection, a hook, or "by rule only">`
- **Worktrees live in:** `<folder>`
- **Shared checkout:** `<write "Shared checkout: never switch branch" only if multiple chats share the primary clone; omit or write "no" on per-person clones>`

## Merge policy

- **Mode:** `<validated-auto | owner-only>`
- **Owner-gated paths:** `.github/workflows/`, `.claude/harness.md`, `<add repo-specific guard/hook prefixes or globs>`
- **Max auto-merge diff:** `<optional byte/KB limit, default 120KB, max 500KB>`
- **May merge without the owner once the check and a fresh-eyes review pass:** `<list the kinds of change, e.g. data, docs, draft content>`
- **Always waits for the owner:** `<list, e.g. owner-gated paths, anything that publishes, sends or deploys to production>`
- **Closing pull requests, deleting branches or worktrees:** `<owner only | allowed when ...>`

## Review

- **Blockers specific to this project:** `<e.g. personal data of customers, secrets, rewritten history in data files>`
- **Files that are generated and never edited by hand:** `<list>`

## Reporting

- **Status board:** `<where work in flight is tracked, or "none">`
- **Lead chat:** `<name of the pinned lead chat for this project>`
- **Claiming work:** `<how a chat marks a task as taken before starting, e.g. a "running" entry on the board>`
- **Most workers at once:** `<a number per lead, e.g. 4; lower it if they share one machine>`
- **Delegated assistants:** `<optional: which secondary CLIs or lanes are permitted here, e.g. read-only reviews only; adopters bring their own accounts>`

## Ownership

`<One sentence. For a code project Claude maintains: "This codebase is yours: what it's for and how it's built are your call, and you'll keep building on it." For a project where changes should stay minimal, say that instead.>`
