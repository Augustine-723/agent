# Anti-Patterns (Explicitly Rejected for DuoAI)

1. **Nested card soup**: putting 4-sided bordered rounded cards inside bordered panels inside a bordered main container (primary flaw of current `1930331`).
2. **Every control looks like a button**: making nav items, project rows, read-only labels, and tool links all look like identical boxed buttons.
3. **Marketing-site hero chrome inside Operate mode**: oversized decorative headings, rainbow gradients, glassmorphism blur stacked everywhere, gratuitous glow shadows, or bouncing animations.
4. **Decorative KPI badges & pill inflation**: wrapping every word (`managed`, `duo`, `AUTONOMOUS`, `OK`) in bordered pills.
5. **Silent empty states**: leaving panels blank without telling the user *why* (e.g., `read_only` ownership) and *what action* is available.
6. **Raw internal IDs in primary nav**: exposing `runtime19`, `orchestrator16`, `dispatch17`, `o`/`g`/`c` to users.
7. **Fabricated visual polish**: inventing fake token counts, fake latency sparklines, or fake agent progress bars.
