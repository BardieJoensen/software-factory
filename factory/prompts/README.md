# Prompts and the specification template

| File | What it is |
|---|---|
| `spec-template.md` | The fixed template every specification follows. n8n fills it in. |
| `refine-v1.system.md` | The system prompt of the AI step in the `refine` workflow. |
| `refine-v1.user.md` | The user message: the rough task, the previous version and the developer's comments. |
| `agent-task-v2.md` | The coding agent's prompt, in use: v1 plus the verdict's JSON fields, the specification and comments between markers, and that the branch may hold earlier work and the comments may answer the agent's question (D048). |
| `agent-task-v1.md` | The first version of the coding agent's prompt: the approved specification, the owner's comments, and the rules of the factory (task, context, constraints, done, how to end). The runner fills it in. |
| `embed.py` | Writes the three files into `factory/n8n/refine.json` and renders them in Python for the tests and the evaluation. |
| `eval/rough-tasks.json` | The rough tasks the prompt is measured on. |
| `eval/results/` | The answers of each model, written by `scripts/eval-prompt.sh`. |

## How the AI step uses them

The model does not write the comment. It answers with one JSON object (title, what, why, constraints, acceptance criteria, out of scope, assumptions, questions), and n8n renders that into `spec-template.md`. The reasons:

- **The coding agent always gets the same sections in the same order**, whatever the model felt like writing.
- **Rules that must hold are kept by n8n, not asked of the model.** At most three questions reach the developer because n8n shows the first three, and the comment's first line is always the factory's marker.
- **An answer that cannot be used is noticed.** No JSON, no acceptance criteria or no description means a failure comment instead of a half specification.

## Why the template has these sections

- **What to build** and **Why**: the agent needs the purpose to make the small choices the specification does not cover.
- **Constraints**: where the code goes and what must not change. This is where "stay inside `lab/`" lives.
- **Acceptance criteria**: statements that are true or false after a command or a test. The runner's own checks and the developer's QA both lean on them, and so does the AI review.
- **Out of scope**: coding agents add things. Naming what not to add is cheaper than removing it in review.
- **Assumptions**: every guess the model made, in one place, so the developer can catch a wrong one before approving.
- **Questions for you**: at most three, only where a wrong guess costs real work.

## Changing a prompt

Add a new version (`refine-v2.system.md`), point `REFINE_PROMPT` in `embed.py` at it, run `uv run python -m factory.prompts.embed`, and run `scripts/eval-prompt.sh` to compare with the results of the old version. The old files stay, so a specification can be traced to the prompt that wrote it: each comment names its prompt version.
