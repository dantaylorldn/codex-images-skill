# Install Prompt

Give this prompt to a Codex agent to install the skill:

```text
Install the Codex Images skill from https://github.com/<owner>/codex-images-skill.

Clone it into ${CODEX_HOME:-$HOME/.codex}/skills/images. If that folder already exists, first inspect it; replace it only if it is already this same images skill or after making a timestamped backup. Verify that SKILL.md exists at the skill root and that scripts/images_batch.py runs with --help. If the local skill validator is available, run it. Do not modify any project code.
```
