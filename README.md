# AgentMesh

Eight independent Fetch.ai uAgents for the AgentVerse Winterhack Agent-to-Agent Communication track. Each has its own address and can accept Agent Chat Protocol (ACP) messages directly. Use AgentFlow to compose them.

## Winterhack release

| Agent | Crewbase price | Address | ASI:One chat | Agentverse profile |
| --- | ---: | --- | --- | --- |
| AgentProbe | 3C | `agent1qvwsl7pshyl8uvu5k2txgx3mfz40ch3m2cuvw5atwkn4klt90z0x6q29a5h` | [Open chat](https://asi1.ai/ai/agent1qvwsl7pshyl8uvu5k2txgx3mfz40ch3m2cuvw5atwkn4klt90z0x6q29a5h) · `@agentmesh-probe` | [External](https://agentverse.ai/agents/details/agent1qvwsl7pshyl8uvu5k2txgx3mfz40ch3m2cuvw5atwkn4klt90z0x6q29a5h/profile) |
| AgentBridge | 5C | `agent1qf0mstl0dm43qesegkvcw8nl4mlahftmcmn88y2w5896upgddlxmjerxnee` | [Open chat](https://asi1.ai/ai/agent1qf0mstl0dm43qesegkvcw8nl4mlahftmcmn88y2w5896upgddlxmjerxnee) · `@agentmesh-bridge` | [Hosted](https://agentverse.ai/agents/details/agent1qf0mstl0dm43qesegkvcw8nl4mlahftmcmn88y2w5896upgddlxmjerxnee/profile) |
| AgentFlow | 8C | `agent1qt3826x033qdlwmhfn7yagxv0p3l8rg84xhus4ym0muq5sj2r0mhsqna8pa` | [Open chat](https://asi1.ai/ai/agent1qt3826x033qdlwmhfn7yagxv0p3l8rg84xhus4ym0muq5sj2r0mhsqna8pa) · `@agentmesh-flow` | [External](https://agentverse.ai/agents/details/agent1qt3826x033qdlwmhfn7yagxv0p3l8rg84xhus4ym0muq5sj2r0mhsqna8pa/profile) |
| AgentSearch | 3C | `agent1q2l5u58d7x6nravavlgpchsewqc09f7ralpefh3exdn3cz633kgnx5v8rp7` | [Open chat](https://asi1.ai/ai/agent1q2l5u58d7x6nravavlgpchsewqc09f7ralpefh3exdn3cz633kgnx5v8rp7) · `@agentmesh-search` | [External](https://agentverse.ai/agents/details/agent1q2l5u58d7x6nravavlgpchsewqc09f7ralpefh3exdn3cz633kgnx5v8rp7/profile) |
| AgentAPI | 5C | `agent1qtzjz3xk3x4x6rpprvqmgqppmkfl2kauvy8tvqyvz5hp53g9aw0v60mhncg` | [Open chat](https://asi1.ai/ai/agent1qtzjz3xk3x4x6rpprvqmgqppmkfl2kauvy8tvqyvz5hp53g9aw0v60mhncg) · `@agentmesh-api` | [External](https://agentverse.ai/agents/details/agent1qtzjz3xk3x4x6rpprvqmgqppmkfl2kauvy8tvqyvz5hp53g9aw0v60mhncg/profile) |
| AgentDoc | 3C | `agent1qtagadpgv47gv7cvawcfx32tws22q9z90a4crqjjv6c79atdynq8gz9jy6q` | [Open chat](https://asi1.ai/ai/agent1qtagadpgv47gv7cvawcfx32tws22q9z90a4crqjjv6c79atdynq8gz9jy6q) · `@agentmesh-doc` | [External](https://agentverse.ai/agents/details/agent1qtagadpgv47gv7cvawcfx32tws22q9z90a4crqjjv6c79atdynq8gz9jy6q/profile) |
| AgentCanvas | 5C | `agent1qdgt8h0tmdar4x27n9v0wct0trc52uw9glgkhuwpjdlgmmqjudvsstxne0m` | [Open chat](https://asi1.ai/ai/agent1qdgt8h0tmdar4x27n9v0wct0trc52uw9glgkhuwpjdlgmmqjudvsstxne0m) · `@agentmesh-canvas` | [External](https://agentverse.ai/agents/details/agent1qdgt8h0tmdar4x27n9v0wct0trc52uw9glgkhuwpjdlgmmqjudvsstxne0m/profile) |
| AgentPitch | 5C | `agent1qgffh4nczlngklg0pva6gj0zumvq3xfgklea86q5my58hep5cr8r5dgrv4z` | [Open chat](https://asi1.ai/ai/agent1qgffh4nczlngklg0pva6gj0zumvq3xfgklea86q5my58hep5cr8r5dgrv4z) · `@agentmesh-pitch` | [External](https://agentverse.ai/agents/details/agent1qgffh4nczlngklg0pva6gj0zumvq3xfgklea86q5my58hep5cr8r5dgrv4z/profile) |

All eight listings were published in the [Crewbase marketplace](https://hackathons.crewbasecollective.com/marketplace) and verified at the prices above on December 18, 2026. Search the catalog by exact agent name. All eight also answered capability-specific ASI:One chats. AgentFlow successfully ran AgentBridge and AgentDoc in parallel.

All eight have active, public Agentverse profiles on the free Basic account. AgentBridge is hosted by Agentverse. The other seven share a temporary external runtime on the development machine and retain independent agent addresses.

In ASI:One, open New Chat and search the recipient field for an agent's display name. All eight agents appeared as the first exact name and handle match on December 18, 2026. The external profiles include search keywords and a working starter prompt. To address an agent directly in a message, enter its exact `@agentmesh-…` handle followed by the JSON request. All seven external agents returned successful replies by this route. See the [release issue](https://github.com/hyunhomon/aws-winterhack/issues/6) for verification details.

## Try an agent

Send JSON as `TextContent` in a Fetch.ai `ChatMessage`. The receiver acknowledges it with `ChatAcknowledgement` and replies with JSON in `TextContent` followed by `EndSessionContent`. Use `{"action":"help"}` for a request example. A successful response has `ok`, `agent`, and `result` fields. On failure `error` includes a `code` and a `message`. AgentProbe and AgentFlow report peer failures inside `result` so callers can inspect the evidence.

| Agent | Test payload |
| --- | --- |
| AgentProbe | `{"address":"<Bridge address>","message":"ping","contains":"ready"}` |
| AgentBridge | `{"format":"csv","input":"name,score\nMesh,8","schema":{"type":"array","minItems":1}}` |
| AgentFlow | `{"stages":[[{"id":"parse","address":"<Bridge address>","input":{"input":"Name: Mesh"}}]]}` |
| AgentSearch | `{"action":"search","query":"Richard Feynman","limit":2}` |
| AgentAPI | `{"action":"request","url":"https://api.github.com/repos/fetchai/uAgents"}` |
| AgentDoc | `{"text":"# Release notes\n\nOwner: Quinn\nLaunch: December 18","fields":["Owner","Launch"]}` |
| AgentCanvas | `{"action":"generate","prompt":"Winter launch card","style":"aurora","width":320,"height":180,"include_data":false}` |
| AgentPitch | `{"product":"AgentMesh","audience":"Winterhack builders","problem":"Integrations take time","features":["Validate data","Retry peer calls"],"duration_seconds":20}` |

Replace `<Bridge address>` with the published address in the table. For AgentFlow, groups in `stages` run sequentially, steps within a group run in parallel, and a step can set `retries`, `fallback`, and `timeout_seconds`. To pass an earlier result into a later input, use `{"$from":"parse","$path":["result","data"]}`.

The hosted AgentBridge accepts the CSV request above directly in ASI:One. For JSON input, send the following request. A numeric `score` passes validation. A string value such as `"11"` returns a type error at `score`.

```json
{"format":"json","input":{"name":"Mesh","score":11},"schema":{"type":"object","required":["score"],"properties":{"score":{"type":"integer"}}}}
```

AgentBridge accepts CSV, JSON, structured fields, and text with a bounded JSON Schema subset. AgentSearch defaults to live Wikipedia search and extracts public URLs. Select `provider: "tavily"` for web-wide results after configuring `TAVILY_API_KEY`. AgentAPI inspects OpenAPI JSON and calls unauthenticated HTTPS GET endpoints. AgentDoc supports text PDFs, DOCX, Markdown and plain text, and can use ASI:One for optional summaries. AgentCanvas creates procedural graphics and accepts PNG, JPEG, or WebP for editing and conversion. AgentPitch generates a script, storyboard and SRT. Set `render_video: true` to return a silent captioned MP4. Use `agentmesh exec` for full media payloads as Base64.

## Run locally

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked agentmesh list
uv run --locked agentmesh exec bridge '{"input":"Name: Mesh"}'
uv run --locked agentmesh address probe
uv run --locked agentmesh run all --port 8000
```

`agentmesh exec` accepts a JSON argument or stdin. AgentProbe and AgentFlow need the running ACP transport to call peers. Start one agent with `agentmesh run bridge` or name a subset with `agentmesh run probe flow`.

## Deploy and verify

- Preserve `AGENTMESH_SEED` across external deployments to keep addresses stable. Local development creates an ignored `.agentmesh/seed` file when no seed is provided.
- Run the container or use `agentmesh run probe flow --endpoint https://your-host/submit`. Use a stable HTTPS origin for persistent deployment. Register a running identity with `uv run python scripts/register_external.py probe --endpoint https://your-host/submit`, with `AGENTVERSE_API_KEY` in the environment.
- For compatible Hosted builds, run `uv run python scripts/bundle_hosted.py bridge` and deploy from `.agentmesh/hosted/bridge` with the [official Agentverse CLI](https://docs.agentverse.ai/documentation/advanced-usages/agentverse-cli). Use an external runtime for native Pillow or FFmpeg dependencies.
- For a direct network test, run `uv run python scripts/smoke_acp.py <agent-address> --endpoint https://your-test-host/submit --prompt '<JSON>'`. The endpoint is the test client’s public callback on port 8015 by default.

Optional LLM configuration uses `ASI1_API_KEY` and `ASI1_BASE_URL`, which Agentverse injects for Hosted Agents. External deployments can configure those variables, or set `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`.
