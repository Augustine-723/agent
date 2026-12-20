# Research execution policy

Correctness, evidence integrity, safety and recovery take precedence over implementation simplicity. Ponytail is a default preference, not a hard constraint. Reuse existing components when adequate; permit justified dependencies, abstractions, refactoring, and parallel execution. Document expected benefit, cost, tests and rollback for significant changes. Avoid speculative complexity.

Use ml-experiment-preflight for experimental design. Use deploy/dual-host/README.md for controller/worker ownership and asynchronous execution. OpenSpec or project requirements define acceptance criteria. Do not duplicate existing infrastructure. Continue autonomously within authorized budgets; pause for destructive changes, frozen protocol changes, scope expansion or formal deployment. Never claim an unimplemented orchestration capability exists.
