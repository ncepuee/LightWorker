# LightWorker v0.10.0

LightWorker brings native client setup and run-based worker coordination into the local Web Console. The release supports Python 3.11 and later and has no third-party Python runtime dependencies.

## Native integrations

- Use the Agents page to find Antigravity, Codex, DeepSeek Harness, Grok Build, OpenCode and WorkBuddy. Each card shows the client’s available login and MCP controls.
- Register the light or full Codex toolset from the UI or with `lightworker mcp-install --target codex`. Existing `lightworker-lite` registrations are recognized.
- Register WorkBuddy and OpenCode in their user configuration. DeepSeek Harness uses a generated plugin bundle that you add from its Plugins page. Grok Build uses its own configuration.
- Native cards share a responsive layout and load their brand icons locally. The model catalog can also include models discovered from configured local gateways.

[Preview of the Agents page with demo data](https://github.com/ncepuee/LightWorker/blob/v0.10.0/docs/images/native-integrations-v0.10.0.png)

## Coordination

- Lite MCP exposes seven tools for opening a run, dispatching and waiting for workers, reading results, and handling approval gates. Runs keep their inbox and worker status in SQLite. Full MCP also exposes the planner, task graph and native subagent bridge.
- The PaperOrchestra template organizes a research-writing task into outlining, parallel literature and figure work, drafting and refinement.

## Runtime and compatibility

- MCP stdio reads and writes UTF-8 on Windows, including systems using legacy console encodings.
- Local UI and CLI approval remain available. Coordinator approval through MCP requires a boolean opt-in.
- Gateway credentials stay on their configured origin when a model endpoint redirects.

## Upgrade and verification

Install the wheel in the environment that hosts LightWorker, then restart the console and any MCP hosts using the previous version. Client registration is available on demand. Existing tasks and configuration remain in the configured LightWorker home.

```bash
python -m pip install --upgrade https://github.com/ncepuee/LightWorker/releases/download/v0.10.0/lightworker-0.10.0-py3-none-any.whl
lightworker web
```

The release assets include the universal wheel, source distribution and a SHA-256 manifest. [Checksums](https://github.com/ncepuee/LightWorker/releases/download/v0.10.0/SHA256SUMS-v0.10.0.txt) · [Changelog](https://github.com/ncepuee/LightWorker/blob/v0.10.0/CHANGELOG.md)
