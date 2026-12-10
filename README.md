# Software factory

A small software factory for one developer. A rough idea written as a GitHub issue is rewritten into a specification by an AI step in n8n, approved by the developer, built by a coding agent that a runner starts, checked by the runner, and handed back as a pull request for review.

Final project in the course "AI-agenter og automatisering", autumn 2026.

Status: the `refine` workflow works with its AI step (basic A, first part). The rest of the loop is being built. This README is filled in as the parts land.

- `docs/BLUEPRINT.md`: what is being built and why
- `docs/QUEUE.md`: the build plan, slice by slice
- `docs/GATE.md`: how each part is checked
- `docs/DECISIONS.md`: the choices made along the way
- `factory/n8n/`: the n8n workflows as JSON, imported into n8n by hand after review
- `factory/prompts/`: the specification template and the prompt of the AI step, with their evaluation
- `factory/runner/`: the runner
- `lab/`: what the factory builds, a tool that generates deliberately broken backup scenarios
