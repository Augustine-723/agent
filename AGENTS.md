# DuoAI — Agent Development Rules

## Autonomous Git Workflow

For all authorized development tasks:

1. Inspect the repository, current branch, remote state, and target branch.
2. Develop in an isolated branch or worktree.
3. Run required tests and acceptance checks.
4. Review changes for regressions, security issues, and secrets.
5. Automatically merge validated changes into the authorized target branch.
6. Push the updated target branch to GitHub.
7. Verify remote commit consistency and report the result.

Do not require the user to manually open GitHub, click **Compare & pull request**, create a PR, or merge branches.

If branch protection requires a PR, use GitHub CLI (`gh`) to create and merge it after required checks and approvals pass.

### Constraints

- Never force push.
- Never bypass branch protection.
- Never overwrite unrelated changes.
- Never upload secrets, credentials, or production databases.
- Preserve rollback history.
- Stop only for unresolved conflicts, failed acceptance, missing permissions, or security risks.
- **Git merge authorization does not imply production deployment authorization.**

## Design System Rule (Direction D)

All future UI changes must follow the approved **Direction D (Hybrid Professional Workspace)** design system defined in `PRODUCT.md`, `DESIGN.md`, and `duo-design-engineering/tokens.json`:

- Use shared CSS custom properties (`--page`, `--subtle`, `--paper`, `--ink`, `--muted`, `--line`, `--accent`, `--tint`) in both Light and refined slate Dark (`html.night`) themes.
- Separate workspace regions with tonal surfaces and single-edge `1px` hairlines — avoid nested rounded card soup, excessive badges, gradients, and decorative animations.
- Apply serif typography selectively to research findings and project/view titles; use sans for UI chrome and `tabular-nums` monospace for IDs, models, quotas, and logs.
- Keep `conversation` reading measure capped at `720px` with a docked composer; do **not** cap Terminal, tables, or engineering/research tools.
- Preserve `:focus-visible`, keyboard navigation (`⌘K` command palette), mobile nav discoverability, and `prefers-reduced-motion: reduce`.
- Always verify UI changes visually in rendered Light & Dark browser screenshots before finalizing.
