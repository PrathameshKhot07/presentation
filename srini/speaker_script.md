# Claude Code: Internals & Architecture
## Speaker Script — Senior Engineering Audience

**Duration:** ~45–60 minutes with Q&A  
**Audience:** Senior engineers, architects, tech leads  
**Tone:** Peer-to-peer. No hand-holding. Assume they read documentation.

---

## SLIDE 01 — Title: Internals & Architecture

**[Open with this — no preamble]**

What I want to do today is go one level below the marketing.
You've all seen the demos. Claude writes code, runs tests, iterates.
That's the surface.

What I want to talk about is the architecture underneath —
the six components that make Claude Code actually controllable,
auditable, and production-safe. And a seventh, which is the
primitive layer that all of them sit on top of: the built-in tools.

This is not a tutorial. We're going to cover protocol-level detail —
stdio contracts, JSON-RPC handshakes, token budget math,
exit code semantics. If you're a senior engineer or architect
evaluating Claude Code for real workloads, this is the briefing
you need.

Let's go.

---

## SLIDE 02 — CLAUDE.md: Memory Architecture

**[Point to the pipeline diagram on the left]**

The first thing to understand about Claude Code is that the LLM
itself is completely stateless. Every session starts from scratch.

CLAUDE.md is how you solve that.

When Claude Code starts, it walks the directory tree — starting from
your current working directory, up through parent directories, all
the way to `~/.claude/CLAUDE.md` at the global level. The resolution
is highest-priority-wins: the project-level file overrides the global,
a subdirectory file overrides the project root.

**[Point to Stage 3 — System Prompt Injection]**

Here's the critical architectural point: the content isn't added to
the user turn. It's injected as a system-level block. That means it
sits above the conversation, it's present on every single turn,
and it's invisible to the user's messages.

**[Point to Stage 4 — Token Accounting]**

Now, the cost model. A 5KB CLAUDE.md is roughly 1,200 tokens.
That's 1,200 tokens consumed on EVERY turn, not just the first.
If you're running long sessions with 50 turns, that's 60,000 tokens
of fixed overhead just from your CLAUDE.md. Keep it ruthlessly minimal.

**[Point to Anti-patterns on the right]**

The failure mode I see most often is stale sprint state.
Someone writes "Sprint-03: implement refresh token" in January,
forgets to update it in February, and Claude is now confidently
implementing a feature that's already done — because the instructions
say it's the current goal. Treat CLAUDE.md like you treat your
sprint board. Update it at every sprint boundary.

The second failure mode is contradictory rules. "Use SQLAlchemy"
in one section, "use raw sqlite3" in another. The LLM resolves
contradictions probabilistically — you get non-deterministic behavior.
That's not a Claude problem. That's a you-wrote-contradictory-docs problem.

---

## SLIDE 03 — Hooks: Lifecycle Control Architecture

**[Point to the event model top row]**

Claude Code exposes four lifecycle events. These are the interception
points where you plug in your own logic.

PreToolUse fires before every single tool call. That's your guard.
PostToolUse fires after every tool returns. That's your validator.
Stop fires when the session ends — for any reason. That's your audit log.
Notification is async, no blocking capability — it's informational.

**[Point to the exit code table on the left]**

The protocol is dead simple but the semantics are precise.
Exit 0: allow. Claude continues as if nothing happened.
Exit 1: soft failure. Your stdout gets shown to the user as a warning.
Exit 2: hard block. Your stderr gets injected into Claude's context.
Claude sees that message and has to replan. This is how you gate
behavior — you don't tell the user, you tell Claude.

And the timeout: if your hook takes more than 30 seconds,
the process gets killed and Claude treats it as exit 0.
That means a network timeout in your PreToolUse hook silently allows
the operation through. Always set your own timeout inside the hook.

**[Point to the JSON payload schema on the right]**

The wire format is straightforward. Claude Code serializes the tool
call to JSON and pipes it to your hook's stdin. You parse it, check it,
and exit with the appropriate code. The payload includes session_id,
tool_name, and the full tool_input — so for Bash, you get the command.

**[Point to the security pattern code block]**

Here's a real pattern we use in production — a secret scanner.
We grep the command string for AWS key patterns, Anthropic API key
patterns. If anything matches, exit 2 with a message that Claude
sees as guidance. Claude then replans — typically it will strip the
credential and retry with an environment variable reference instead.

**[Point to the chaining section]**

One important detail on hook chaining: if you have multiple hooks
on the same event and the first one exits 2, the remaining hooks
are skipped. Short-circuit behavior. Design your hooks so the most
critical guard runs first.

---

## SLIDE 04 — MCP Servers: Protocol Architecture

**[Point to the protocol stack on the left]**

MCP is Model Context Protocol. It's the standardized way for Claude
to talk to external systems. And the stack is deliberately minimal.

At the application layer, you have six method types.
`tools/list` — Claude asks what tools you have.
`tools/call` — Claude invokes a tool.
`resources/read` — Claude reads a resource (think: a file, a DB query result).
`prompts/get` — pre-canned prompt templates.
`sampling/createMessage` — I'll come back to this one.

Below that, JSON-RPC 2.0. Below that, your transport choice.

**[Point to the transport table]**

Three transport options. stdio is the default and the right choice
for local tools — it's a subprocess, synchronous, sequential.
SSE is HTTP streaming — use it when multiple developers on a team
need to share a single MCP server. HTTP is for standard REST-style
integration with existing APIs.

**[Point to the Auth row in the stack]**

Critical: there is no ambient authentication in MCP. The server has
no inherent knowledge of who's calling it. Any credentials — DB
passwords, API keys — have to be passed explicitly, either via
environment variables when you spawn the process, or as parameters
inside the tool call itself. This is intentional. It forces you to
be explicit about credential scope.

**[Point to the connection lifecycle code on the right]**

The handshake sequence matters. Claude spawns your server as a
subprocess, sends an `initialize` message, and gets back a capability
declaration. That capability declaration is how Claude knows what
your server can do. If you declare `sampling: {}` in your capabilities,
you're telling Claude that your server can call back into the LLM.

**[Point to the sampling note at the bottom]**

That sampling capability is worth a specific callout.
It means your MCP server can invoke the language model mid-tool-call.
ReAct-style reasoning inside a tool. Extremely powerful.
Extremely dangerous if you connect an untrusted remote MCP server,
because you are giving that server LLM access on your behalf.
Always audit your mcp.json before connecting remote servers.

---

## SLIDE 05 — Subagents: Orchestration & Context Isolation

**[Point to the context isolation diagram]**

The most important thing to understand about subagents is context isolation.

The orchestrator — the main Claude Code session — has the full context.
CLAUDE.md, all the conversation history, all prior turns. That context
window is shared across the whole session.

When you spawn a subagent via the Task tool, it gets a fresh context.
System prompt, the task description, nothing else. It cannot see the
orchestrator's history. It cannot see what other subagents are doing.
They are genuinely isolated.

**[Point to the cost formula panel]**

Now the economics. Total token cost equals the orchestrator context
plus the sum of every subagent context. If you have three subagents
with 50K tokens each, that's 150K tokens on top of whatever your
orchestrator is consuming. The same work done sequentially by one agent
might only cost 50K total.

The ROI equation is: subagents win only when parallelism cuts
wall-clock time AND the specialization meaningfully improves output
quality. If neither is true, you're paying a 3x tax for nothing.

**[Point to the failure model panel]**

Failure modes. Partial failures are the hard one. If agent A and B
succeed but agent C fails, the orchestrator has to detect that.
There is no shared memory — agents cannot signal each other.
You have to build the failure detection and retry logic in the
orchestrator's instructions.

Circular dependencies in agent graphs will deadlock.
Always design your agent topology as a DAG — directed acyclic graph.
Never give two agents tasks that depend on each other's output.

**[Point to the topology patterns row]**

Four patterns to know. Fan-out/fan-in is O(1) latency — all agents
run in parallel, orchestrator merges. Pipeline is O(N) — sequential,
each agent's output feeds the next. Hierarchical is for genuinely
complex multi-domain work. Competitive — same task given to multiple
agents, best result wins — is expensive but appropriate for
high-stakes, high-quality paths.

---

## SLIDE 06 — Skills: Trigger Matching & Composition Architecture

**[Point to the code block on the left]**

Skills are SKILL.md files. But the discovery mechanism is important
to understand correctly.

Skills are NOT loaded at session start. They're loaded at tool-invocation
time. When Claude is about to write code or create a file, it scans
the skills directories, reads the frontmatter of each file, and decides
which skills are relevant to the current task.

**[Point to the trigger matching section]**

Here's what a lot of people get wrong: trigger matching is not keyword
matching. It's embedding similarity. Claude reads your `description`
field and computes a semantic similarity between that description and
the current task. If the similarity is high enough, the skill is loaded.

The implication is that your description field needs to be surgically
precise. "Use for Python code" will trigger on almost everything.
"Use when creating or editing FastAPI routes in the LoginApp backend"
will trigger on exactly the right tasks.

**[Point to the composition panels on the right]**

Multiple skills can be active simultaneously. If you have a FastAPI
skill and a testing skill, and you're writing a test for a FastAPI
route, both could be loaded. They need to be additive, not
contradictory. If they conflict, Claude resolves it probabilistically.
That's non-deterministic behavior you don't want in production.

**[Point to the context budget impact]**

Budget math again. Each active skill costs its token count every turn.
Five skills averaging 1KB each is roughly 5,000 tokens of permanent
overhead. On a 200K context window, that's 2.5% permanently consumed
by skill files. Not catastrophic, but it adds up. Keep skill bodies
tight — conventions, not tutorials.

---

## SLIDE 07 — Computer Use: VLM Loop & Action Architecture

**[Point to the four-step loop diagram]**

Computer Use is architecturally different from the other components.
It's not tool-assisted reasoning — it's a vision model directly
driving a display.

The loop: screenshot → VLM reasoning → emit action as tool_use block →
execution engine applies action → result fed back as tool_result →
repeat. Each iteration is one turn. One screenshot, one action, per turn.

**[Point to the action taxonomy in the code block]**

Seven action types. The coordinate space is pixel-absolute from
top-left. No CSS selectors. No DOM IDs. No semantic targeting.
Claude looks at pixels and decides where to click. The implication is
that dynamic UIs — anything that animates, anything with loading states —
are genuinely hard. You need explicit screenshot-verify cycles, not
just fire-and-forget action sequences.

**[Point to the security panel on the right]**

Security. This is where I want you to pay close attention.

Display isolation: Claude sees every pixel on the display. If you run
Computer Use on your host display, Claude can see your other
applications, your terminal windows, other browser tabs. Always use
Xvfb — a virtual framebuffer — isolated from your host display.

Clipboard: the `key` action supports Ctrl+C and Ctrl+V. If Claude
copies something to clipboard and your system clipboard is shared
with the host, anything you have in your clipboard is now potentially
visible to Claude. More importantly, if Claude types a password it
received via a tool, that password transits the clipboard.

Privilege escalation: Claude can click sudo prompts. It can install
software. It can modify system files. If you're running Computer Use
without containerization, you've given Claude root-level access to
your machine. Always run in a container with explicit capability limits.

---

## SLIDE 08 — LoginApp: Full System Architecture

**[Point to the request lifecycle row at the top]**

This slide shows how all six components touch a single request.

A developer sends a prompt. Before Claude writes a single character,
CLAUDE.md has already injected the project context — stack, conventions,
current sprint. When Claude decides to write a FastAPI route, the
skills system has already loaded the FastAPI skill with its
conventions checklist.

When Claude emits a Bash or Edit tool call, the PreToolUse hook fires
first. If the command looks dangerous, it's blocked. If it passes,
Claude proceeds.

**[Point to the parallel build section]**

For the LoginApp build specifically, we use subagents in fan-out.
Three agents in parallel: one builds the FastAPI auth module, one
builds the React login form, one builds the pytest suite. All three
run concurrently via asyncio.gather. The orchestrator merges the outputs.

Simultaneously, the MCP server is available throughout the session.
Claude can call get_user, create_user, list_users, delete_user on the
live SQLite database directly from within the session. No copy-pasting
of query results.

**[Point to the JWT architecture at the bottom]**

The JWT architecture is worth a specific callout because it shows
how Claude Code components enforce security decisions.

Access tokens are 24-hour HS256 JWTs. Stored in React memory state
only — never localStorage. The skill file explicitly states this
and calls out the XSS risk of localStorage.

Refresh tokens are 7-day JWTs set as HttpOnly cookies — JavaScript
cannot read them. But we never store the raw refresh token in the
database. We store the SHA-256 hash. So even a full database dump
cannot be used to forge a refresh token.

Every time /refresh is called, the old hash is invalidated and a new
token with a new hash is issued. That's rotation. If a refresh token
is stolen and used, the legitimate user's next /refresh call will
fail — because their token was invalidated. That's your detection signal.

---

## SLIDE 09 — Trade-offs & Production Failure Modes

**[Point to Hook Latency panel]**

Let's talk about the failure modes you'll hit in production.

Hooks are synchronous. They block every tool call. The 30-second
timeout sounds generous until you realize that a DNS lookup on a cold
network can take 15 seconds. A connection to a slow audit database
can easily exceed 30 seconds on a loaded system.

The pattern is: in PreToolUse, only do local operations. Local file
append, local cache read, local regex. Never network. If you need to
send audit events to a remote system, write to a local queue file in
the hook and have a separate process drain that queue asynchronously.

**[Point to MCP Crash Recovery]**

MCP servers are external processes. They crash. If your MCP server
dies mid-session, Claude loses all tools from that server with no
automatic recovery. Claude will surface an error and try to continue.

The production pattern is a supervisor — systemd, Docker with
restart:always, whatever your platform provides. And implement a
`tools/ping` tool that returns immediately. You can build a
health-check loop in your orchestrator that calls ping periodically
and warns if the server goes silent.

**[Point to Skill Conflict warning box]**

Skill conflicts produce non-deterministic behavior. The word
"non-deterministic" should be alarming in a production context.

The solution isn't to rely on the priority field — that helps but
doesn't guarantee behavior. The solution is to design skills to be
orthogonal. One skill owns the FastAPI routing layer. A different
skill owns the SQLite persistence layer. They never give instructions
about each other's domain. Additive, not competing.

---

## SLIDE 10 — Architectural Decisions: When, How & What to Watch For

**[Take this slide slowly — it's the decision framework]**

I want to close with the decision framework, because the most common
mistake I see is engineers reaching for the wrong component.

**CLAUDE.md**: Use it always. Even for a solo project. The session
memory problem is real — you will re-explain your stack to Claude
every session if you don't have it. The risk is stale state, which
is worse than no state. Calendar reminder to review it weekly.

**Hooks**: Use them any time you touch production data, secrets, or
shared infrastructure. The latency budget is your constraint — keep
every hook under 2 seconds or users feel it.

**MCP**: Use it any time Claude needs to query or mutate an external
system during a session. Start with stdio for local tools. Graduate
to SSE when the team needs to share a server. The risk is that MCP
servers have LLM-level access to your systems — audit every tool's
input handling. Claude can hallucinate arguments.

**Subagents**: Measure before you use them. If you can't demonstrate
that wall-clock time and output quality both improve, don't pay the
3x token cost. The failure mode is circular dependencies — always
design your topology as a DAG.

**Skills**: One skill per domain. Surgical description. Under 2KB.
Version them in a changelog section. The risk is orthogonality
failure — contradictory skills produce non-deterministic outputs.

**Computer Use**: Always containerize. Xvfb. Docker. Never on the
host display. Build retry and verification loops — the coordinate-based
action model is brittle against dynamic UIs. The security risks are
real and severe if you ignore isolation.

---

## SLIDE 11 — Built-in Tools: The Execution Primitives

**[Point to the 7-card grid]**

Before we close, let's ground all of this in the primitives.
Every component we've discussed — hooks, skills, subagents — ultimately
operates on top of these seven built-in tools. These are the actual
actions Claude can take.

Bash is the most powerful and the most dangerous. It's stateful
within a session — your current working directory persists between
Bash calls. PreToolUse fires here. Every dangerous operation a hook
can block is a Bash command.

Read and Glob work together. Glob for discovery — find me all Python
files matching this pattern. Read to consume them. Read respects
.gitignore, supports line ranges, handles binary files safely.

Write is atomic. It does not append. It does not patch. It replaces
the entire file. If you need surgical changes, use Edit.

**[Point to Edit and MultiEdit]**

Edit has a constraint that trips people up: old_str must appear
exactly once in the file. Zero matches is an error. Two matches is
an error. Claude has to use enough surrounding context to guarantee
uniqueness. In practice, include the full function signature, not
just the line you want to change.

MultiEdit batches multiple Edit operations atomically — in sequence.
But "atomically" doesn't mean "transactionally". If operation 1
succeeds and operation 2 fails, operation 1 is not rolled back.
Always follow a MultiEdit with a Read to verify the final state.

**[Point to the wire format code on the left]**

The wire format is what ties everything together. When Claude decides
to use a tool, it emits a tool_use block in its response content.
The execution engine picks that up, runs the tool, and sends back
a tool_result with the same ID. Claude's next turn sees that result
and decides what to do next.

stop_reason tells you where you are in the loop.
tool_use means Claude wants to do something.
end_turn means Claude is done.

That's the complete execution model.

**[Closing]**

To summarize the architecture: you have a stateless LLM grounded
by a stateful file, guarded by synchronous lifecycle hooks,
connected to external systems via a standardized protocol,
capable of parallel execution via isolated subagents,
guided by domain-specific skill files,
and able to see and interact with any visual interface.

The question isn't whether this architecture is powerful enough.
The question is whether your project's guardrails — your CLAUDE.md,
your hooks, your MCP server input validation — are tight enough to
make it safe to operate at that power level.

That's the work.

---

## Q&A PROMPTS

If questions don't come naturally, seed with these:

- *"What's the practical token budget you'd set for a CLAUDE.md in a 10-engineer team?"*
- *"When would you choose SSE over stdio for MCP transport in your environment?"*
- *"How would you implement multi-agent error recovery without shared state?"*
- *"What's your testing strategy for PreToolUse hooks before deploying to production?"*
- *"How do you handle skill versioning when you have 20 developers all using Claude Code?"*

---

*SherpaVector AI Engineering · Fidelitus Corp · Jai Jagannath 🙏*
