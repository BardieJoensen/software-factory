# Software factory

A small software factory for one developer. A rough idea written as a GitHub issue is rewritten into a specification by an AI step in n8n, approved by the developer, built by a coding agent that a runner starts, checked by the runner, and handed back as a pull request for review.

Final project in the course "AI-agenter og automatisering", autumn 2026.

Status: planning is done and the build has started. This README is filled in as the parts land.

- `docs/BLUEPRINT.md`: what is being built and why
- `docs/QUEUE.md`: the build plan, slice by slice
- `docs/GATE.md`: how each part is checked
- `docs/DECISIONS.md`: the choices made along the way
- `factory/`: the n8n workflows, the prompts and the runner
- `lab/`: what the factory builds, a tool that generates deliberately broken backup scenarios
