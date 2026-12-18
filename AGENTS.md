# AgentMesh

- Use Python 3.12 and uv. Run `uv sync --locked` and `uv run pytest -q` before requesting merge.
- Keep each agent independently runnable. Reuse the ACP runtime and keep request and response contracts JSON-serializable.
- Never commit credentials or identity seeds. Record verified public addresses and release blockers in the associated GitHub issue.
- Link changes to the corresponding issue and keep capability and smoke-test examples current in the README.
