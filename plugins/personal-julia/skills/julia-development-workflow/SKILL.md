---
name: julia-development-workflow
description: Development workflow guidelines covering package management permissions, ShareAdd package imports, GitKraken MCP state inspection, Julia terminal and REPL execution rules, compilation verification, and Kaimon MCP usage, troubleshooting, and session recovery. Use when setting up development workflows, managing Julia environments, or diagnosing Kaimon MCP issues.
---

# Development Workflow Guidelines

## General Rules

- **Raw Shell Utilities Strongly Discouraged**: Do not spawn raw shell commands for file reading, searching, or Git (Unix: `grep`, `rg`, `find`, `cat`, `sed`, `awk`; Windows PowerShell/CMD: `Select-String`, `findstr`, `Get-ChildItem`, `Get-Content`; or `git`). Use Kaimon or GitKraken MCP tools, or the native `read_file` tool instead. Exceptions are allowed for some `git` operations, as specified below. Otherwise, when a raw shell utility is difficult to avoid, pause and discuss with the user.
- Always ask permission before adding new packages to any project.
- **Never guess entity names**: Never guess or assume function, struct, macro, or variable names. If an entity name is unknown, discover it semantically via Kaimon (`search_code`), module exports (`list_names`), or runtime reflection (see [Code Discovery and Introspection](references/code-discovery-and-introspection.md)) rather than writing speculative code.
- Before running any tests, read the `julia-testing-guidelines` skill **in full**.
- Before writing or editing more than 5 total lines of code, read the `julia-coding-conventions` skill **in full**.

## GitKraken MCP

Utilize GitKraken MCP tools for Git operations, e.g.:

- **`git_status` and `git_branch`**: Use for reliable inspection of working tree state.
- **`git_log_or_diff`**: Use for viewing diffs.
- **`git_blame`**: Use for precise file history.

Note: For operations unsupported by GitKraken MCP (e.g., `git reset`, `git restore`, `git stash`) or requiring specific flags (e.g., `git diff --name-only`, `git rev-parse`), fallback to `run_command` is expected.

## Julia-specific rules

### Import of Packages

Agents are generally **not allowed** to import packages for development or testing purposes through Julia's `using` or `import` statements. Instead, check if the package is available via ShareAdd by calling `ShareAdd.info("Foo"; boolean=true)` (this check can be skipped if there is positive knowledge the package IS available, e.g. is listed as such in the SKILLS). If available, import it with `@usingany Foo`, or, if you need just specific entities `@usingany Foo: Bar, baz`. If not, pause and ask the user. It is only allowed to use `using` for the package under development (`using MyPackage`), or for stdlib packages (`using Pkg`).

### Running Julia Code

**Never** attempt to start a `julia` process or run `Pkg.test()` via the IDE's native terminal (`run_command`). Use Kaimon instead.
- **Why?** Sandboxing and the necessary permissions chain limit this option to the point of unusability.
- **If unavoidable:** If you absolutely need to run `julia` from a native terminal, pause and explicitly ask the user to execute the command in their own external terminal.

**Verifying Compilation (Stale States)**
When making structural changes to code (e.g., redefining a `struct`), evaluating the package directly via Kaimon's `ex` (e.g. `using MyPkg`) runs in the user's active, persistent REPL. This can yield **false positives** because the old module layout is still cached in memory, masking `UndefVarError`s or method errors. To verify compilation robustly, spawn a background compilation check via Kaimon `ex` (e.g. `using Pkg; Pkg.precompile()`) and explicitly check the text output for success (see `julia-testing-guidelines` for fetching background task output).

### Kaimon MCP

Utilize Kaimon MCP in Julia packages whenever technically advantageous.

#### Verifying the Active Workspace Session First

Because Kaimon runs as a single global MCP server shared across all windows and workspaces, `ping` lists **all** connected Julia sessions on the machine and shows only the active environment's short name (e.g., `v1.13`), not its working directory or full project path.

Before running code, querying symbols, or reading project/dependency files via Kaimon:
1. Call `Kaimon/ping` to list connected session keys. If `0 connected`, pause and ask the user to start Julia in the target workspace and run `KaimonGate.serve()`.
2. For each connected session key, call `Kaimon/investigate_environment(session="<8-char-key>")` (read-only) and compare its returned `Path` (active Julia project directory) and `pwd` against the chat's **Active Workspace** (or target repository path).
3. **Require a workspace match**:
   - **Match found**: Pass that specific `session` / `ses` key explicitly on all subsequent Kaimon tool calls (required whenever ≥2 sessions are connected).
   - **`pwd` matches, but `Path` is a global environment (e.g., `<julia_depot>/environments/v1.13`)**: If developing a package, note or ask whether the workspace's `Project.toml` should be activated.
   - **No session matches `Path` or `pwd`** (or no active workspace is set and no session matches the target project): Treat Kaimon as **not running for this workspace**—**never** silently use a session belonging to another workspace. Pause and request the user to start Julia in the target workspace and run `KaimonGate.serve()`.

#### Discovering Kaimon Tools and Usage
To learn about Kaimon's capabilities or understand how to use specific tools:
- **Usage Instructions:** Call `usage_instructions` via Kaimon MCP (`ServerName: "Kaimon"`, `ToolName: "usage_instructions"`) to retrieve comprehensive usage guidance.
- **Tool Help & Schemas:** Call `tool_help` or inspect the tool schema files under `<appDataDir>/mcp/Kaimon/<tool_name>.json` to check required parameters, flag types, and syntax rules before invoking unfamiliar tools.

#### Replacing Raw Shell Utilities & Semantic Search

As per the General Rules, strongly avoid spawning shell processes for file search or reading utilities. Instead, prefer Kaimon's semantic search and code navigation tools:
- **Use Kaimon's **`grep_code`** as a direct, safer alternative for raw regex text search.
- **Semantic Code Discovery (No Guessing)**: Never guess entity names (per General Rules). Use **`search_code`** for natural language/conceptual discovery of behaviors, functions, or types whose exact names are unknown.
- **Symbol Navigation & Verification**: Use **`search_methods`**, **`type_info`**, **`goto_definition`**, **`workspace_symbols`**, and **`document_symbols`** to inspect and verify known struct or method definitions directly via the Julia AST.
- **Replacing `cat` / `head` / `tail` / `sed` / `Get-Content`**: Never use shell utilities to read files or dump code context. Use **`goto_definition`** to pinpoint line numbers without scrolling, **`type_info`** / **`ex`** to inspect struct layouts and docstrings, or use the native **`read_file`** tool to safely paginate file contents.
- **Large Repositories (`qdrant_*`)**: Use `qdrant_index_project` / `qdrant_sync_index` for fast vector-backed semantic code searches.
- **Code Introspection, AST Analysis & Cross-Package Discovery**: Follow [Code Discovery and Introspection](references/code-discovery-and-introspection.md) for runtime introspection (resolving concrete dispatch via `@which`, extracting method source via `CodeTracking.@code_string`, or inspecting `@macroexpand` / `@code_lowered` / `@code_typed`), structural AST analysis via `JuliaSyntax.jl` (`@usingany JuliaSyntax` for multiline syntactic searches and convention checks where regex `grep_code` is brittle), and the 2-Tier workflow when exploring upstream packages: Tier 1 (in-memory reflection, AST analysis, `@code_string`, and direct `read_file` on paths resolved via `pathof` / `pkgdir` / `functionloc`) and Tier 2 (Qdrant semantic search when symbol names are unknown).

#### VS Code Editor Integration

Utilize Kaimon's Remote Control tools to guide the user's focus and manage IDE state:
- **`navigate_to_file`**: Use when pointing out code locations, search hits, or definitions to automatically jump the user's active editor to the precise file and line.
- **`execute_vscode_command`**: Use to trigger IDE actions (e.g., formatting, saving). Always call **`list_vscode_commands`** first to verify the command is allowlisted before execution.

#### Troubleshooting Kaimon Issues

If Kaimon appears unavailable or is not working properly, follow this diagnostic sequence:

1. Ping Kaimon via `call_mcp_tool` (ServerName: "Kaimon", ToolName: "ping", Arguments: {}). If no response or `0 connected`, follow the "pwi" protocol. Otherwise -
2. Verify which session belongs to the current workspace via `call_mcp_tool` (ServerName: "Kaimon", ToolName: "investigate_environment", Arguments: {"session": "<8-char-key>"}). If no session's `Path` or `pwd` matches the active workspace/project, do not touch other workspaces' REPLs—report that Kaimon is not running in this workspace and follow the "pwi" protocol. Otherwise -
3. Check two-way connection to the matched REPL via `call_mcp_tool` (ServerName: "Kaimon", ToolName: "ex", Arguments: {"e": "names(Main)", "q": false, "ses": "<8-char-key>"}). Setting `q: false` ensures the result is returned to the agent and echoes in the user's REPL, verifying two-way communication. If not working, follow the "pwi" protocol. Otherwise -
4. Re-check the Kaimon MCP documentation: Call `call_mcp_tool` (ServerName: "Kaimon", ToolName: "usage_instructions", Arguments: {}). Read the resulting document thoroughly and double-check the specific tool schema to identify any syntax errors in your previous calls.

If you discover Kaimon issues during the execution of a task, and you can resolve them via the protocol described above, please continue with the task execution. If you were specifically told to troubleshoot Kaimon (e.g., after a Kaimon restart), then follow the "pwi" protocol.

#### Session Restarts / Spawning

Never attempt to use the Kaimon `start_session` tool to revive or start a session for a project. Because `KaimonGate` is loaded dynamically via `ShareAdd` and is not in the project's `Project.toml`, the isolated background process spawned by `start_session` will always crash with missing dependency errors. 
If a Kaimon session dies (e.g., due to an IDE server restart) or needs to be created, **always pause and request the user to manually import `KaimonGate` and run `KaimonGate.serve()` in their active REPL.**

