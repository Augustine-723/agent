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
