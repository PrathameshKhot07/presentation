"""
================================================================
  CLAUDE CODE: 6 Core Components — Developer Reference
  Companion code to the slide deck "Claude Code Core Components"
  Author: SherpaVector / Fidelitus Corp AI Engineering Team
  
  SLIDE REFERENCE MAP
  -------------------
  Slide 01  →  MEMORY LAYER   : CLAUDE.md  (Lines ~30–100)
  Slide 02  →  LIFECYCLE CTRL : Hooks       (Lines ~103–200)
  Slide 03  →  INTEGRATION    : MCP Servers (Lines ~203–320)
  Slide 04  →  ORCHESTRATION  : Subagents   (Lines ~323–430)
  Slide 05  →  REUSABLE TMPL  : Skills      (Lines ~433–530)
  Slide 06  →  VISUAL CTRL    : Computer Use(Lines ~533–620)
  Slide 07  →  SAMPLE PROJECT : Full-Stack Login App (Lines ~623+)
================================================================
"""

# ──────────────────────────────────────────────────────────────
# PREREQUISITES
# pip install anthropic mcp httpx asyncio
# ──────────────────────────────────────────────────────────────

import os, json, asyncio, textwrap
from pathlib import Path

# ══════════════════════════════════════════════════════════════
#  SLIDE 01 — MEMORY LAYER: CLAUDE.md
#  The persistent context file Claude reads at every session
# ══════════════════════════════════════════════════════════════

CLAUDE_MD_TEMPLATE = """
# PROJECT: LoginApp
# Slide 01 — CLAUDE.md is the single source of truth for project memory

## Stack
- Backend  : FastAPI + SQLite (users table)
- Frontend : React + Tailwind
- Auth     : JWT (HS256, 24h expiry)
- Ports    : API=8000, Frontend=3000

## Coding Conventions
- All endpoints prefixed /api/v1/
- Passwords hashed with bcrypt (cost 12)
- Every commit must pass: pytest tests/ -x
- No secrets in code — load from .env

## Session Rules
- Always read this file first
- Confirm active sprint before writing code
- Do NOT alter the DB schema without a migration file

## Current Sprint
Sprint-03 — Implement JWT refresh token endpoint
"""

def write_claude_md(project_root: str = ".") -> None:
    """
    Write CLAUDE.md to the project root.
    Claude Code reads this automatically on every session start.
    Run once; edit as the project evolves.
    """
    path = Path(project_root) / "CLAUDE.md"
    path.write_text(textwrap.dedent(CLAUDE_MD_TEMPLATE))
    print(f"[SLIDE 01] CLAUDE.md written → {path}")

# Demo
write_claude_md()


# ══════════════════════════════════════════════════════════════
#  SLIDE 02 — LIFECYCLE CONTROL: Hooks
#  Hooks fire at PreToolUse, PostToolUse, and Stop lifecycle points.
#  Defined in .claude/hooks/ as executable scripts or JSON config.
# ══════════════════════════════════════════════════════════════

# ── Hook config schema (saved to .claude/settings.json) ──────
HOOK_CONFIG = {
    "hooks": {
        "PreToolUse": [
            {
                # Guard: block bash commands that touch production DB
                "matcher": "Bash",
                "hooks": [{
                    "type": "command",
                    "command": "python .claude/hooks/pre_bash_guard.py"
                }]
            }
        ],
        "PostToolUse": [
            {
                # Auto-run tests after every file edit
                "matcher": "Edit|Write",
                "hooks": [{
                    "type": "command",
                    "command": "python .claude/hooks/post_edit_test.py"
                }]
            }
        ],
        "Stop": [
            {
                # Summarise session into a checkpoint file
                "hooks": [{
                    "type": "command",
                    "command": "python .claude/hooks/session_checkpoint.py"
                }]
            }
        ]
    }
}

# ── Hook Implementation: PreToolUse — Bash Guard ──────────────
PRE_BASH_GUARD = '''#!/usr/bin/env python3
"""
.claude/hooks/pre_bash_guard.py
Slide 02 — PreToolUse hook: block dangerous prod-DB commands.

Claude Code pipes JSON to stdin:
  { "tool_name": "Bash", "tool_input": { "command": "..." } }
Exit 0  → allow
Exit 2  → block (stderr shown to Claude as guidance)
"""
import sys, json

payload = json.loads(sys.stdin.read())
cmd = payload.get("tool_input", {}).get("command", "")

BLOCKED = ["DROP TABLE", "DELETE FROM users", "--production"]

for danger in BLOCKED:
    if danger.lower() in cmd.lower():
        print(f"[HOOK BLOCKED] Command contains '{danger}'. "
              "Use a migration script for schema changes.", file=sys.stderr)
        sys.exit(2)

sys.exit(0)   # allow
'''

# ── Hook Implementation: PostToolUse — Auto-Test Runner ───────
POST_EDIT_TEST = '''#!/usr/bin/env python3
"""
.claude/hooks/post_edit_test.py
Slide 02 — PostToolUse hook: run pytest after every file write.

Exit codes:
  0  → success  (Claude continues)
  1  → failure  (Claude sees stdout/stderr, decides next action)
"""
import sys, subprocess, json

payload = json.loads(sys.stdin.read())
file_path = payload.get("tool_input", {}).get("path", "")

if file_path.endswith(".py"):
    result = subprocess.run(
        ["pytest", "tests/", "-x", "--tb=short", "-q"],
        capture_output=True, text=True
    )
    print(result.stdout)
    if result.returncode != 0:
        print("[HOOK] Tests failed — review errors above.", file=sys.stderr)
        sys.exit(1)

sys.exit(0)
'''

# ── Hook Implementation: Stop — Session Checkpoint ───────────
SESSION_CHECKPOINT = '''#!/usr/bin/env python3
"""
.claude/hooks/session_checkpoint.py
Slide 02 — Stop hook: persist session summary for next resume.
"""
import sys, json, datetime
from pathlib import Path

payload = json.loads(sys.stdin.read())
ckpt_dir = Path(".checkpoints")
ckpt_dir.mkdir(exist_ok=True)

ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
ckpt = ckpt_dir / f"ck_{ts}.md"

summary = payload.get("stop_reason", "unknown")
ckpt.write_text(f"# Checkpoint {ts}\\nStop reason: {summary}\\n")
print(f"[HOOK] Checkpoint saved → {ckpt}")
sys.exit(0)
'''

def scaffold_hooks(project_root: str = ".") -> None:
    """
    Write all hook scripts and the settings.json to the project.
    """
    hooks_dir = Path(project_root) / ".claude" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)

    (hooks_dir / "pre_bash_guard.py").write_text(textwrap.dedent(PRE_BASH_GUARD))
    (hooks_dir / "post_edit_test.py").write_text(textwrap.dedent(POST_EDIT_TEST))
    (hooks_dir / "session_checkpoint.py").write_text(textwrap.dedent(SESSION_CHECKPOINT))

    settings_path = Path(project_root) / ".claude" / "settings.json"
    settings_path.write_text(json.dumps(HOOK_CONFIG, indent=2))

    print("[SLIDE 02] Hooks scaffolded → .claude/hooks/ + settings.json")

scaffold_hooks()


# ══════════════════════════════════════════════════════════════
#  SLIDE 03 — INTEGRATION LAYER: MCP Servers
#  MCP (Model Context Protocol) gives Claude tools that talk to
#  real external systems — GitHub, DBs, APIs — in a standard way.
# ══════════════════════════════════════════════════════════════

# ── Minimal MCP Server (stdio transport) ─────────────────────
MCP_SERVER_CODE = '''#!/usr/bin/env python3
"""
mcp_server_userdb.py
Slide 03 — MCP Server: exposes two tools Claude can call:
  • get_user(user_id)       → fetch user record
  • create_user(name,email) → insert new user

Run:  python mcp_server_userdb.py
Register in .claude/mcp.json (see below).
"""
import sys, json, sqlite3, asyncio
from pathlib import Path

DB_PATH = "loginapp.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ── Tool handlers ──────────────────────────────────────────────
def tool_get_user(user_id: int) -> dict:
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, name, email FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if row:
            return dict(row)
        return {"error": f"User {user_id} not found"}

def tool_create_user(name: str, email: str) -> dict:
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO users(name,email) VALUES(?,?)", (name, email)
        )
        conn.commit()
        return {"id": cur.lastrowid, "name": name, "email": email}

# ── MCP stdio message loop ─────────────────────────────────────
TOOLS = {
    "get_user": {
        "description": "Fetch a user by ID from the LoginApp database",
        "inputSchema": {
            "type": "object",
            "properties": {"user_id": {"type": "integer"}},
            "required": ["user_id"]
        }
    },
    "create_user": {
        "description": "Create a new user in the LoginApp database",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name":  {"type": "string"},
                "email": {"type": "string"}
            },
            "required": ["name", "email"]
        }
    }
}

def handle_message(msg: dict) -> dict:
    method = msg.get("method", "")
    mid    = msg.get("id")

    if method == "tools/list":
        return {"jsonrpc":"2.0","id":mid,
                "result":{"tools":[{"name":k,**v} for k,v in TOOLS.items()]}}

    if method == "tools/call":
        name   = msg["params"]["name"]
        args   = msg["params"].get("arguments", {})
        if name == "get_user":
            result = tool_get_user(**args)
        elif name == "create_user":
            result = tool_create_user(**args)
        else:
            result = {"error": "Unknown tool"}
        return {"jsonrpc":"2.0","id":mid,
                "result":{"content":[{"type":"text","text":json.dumps(result)}]}}

    return {"jsonrpc":"2.0","id":mid,"error":{"code":-32601,"message":"Not found"}}

if __name__ == "__main__":
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            resp = handle_message(msg)
        except Exception as e:
            resp = {"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":str(e)}}
        print(json.dumps(resp), flush=True)
'''

# ── MCP Registration file ─────────────────────────────────────
MCP_REGISTRATION = {
    "mcpServers": {
        "userdb": {
            "command": "python",
            "args": ["mcp_server_userdb.py"],
            "description": "LoginApp user database MCP server"
        }
    }
}

def scaffold_mcp(project_root: str = ".") -> None:
    Path(project_root, "mcp_server_userdb.py").write_text(
        textwrap.dedent(MCP_SERVER_CODE)
    )
    Path(project_root, ".claude", "mcp.json").write_text(
        json.dumps(MCP_REGISTRATION, indent=2)
    )
    print("[SLIDE 03] MCP server scaffolded → mcp_server_userdb.py + .claude/mcp.json")

scaffold_mcp()


# ══════════════════════════════════════════════════════════════
#  SLIDE 04 — ORCHESTRATION: Subagents
#  Subagents let Claude spawn focused child agents with their own
#  context, tools, and isolated reasoning — enabling parallelism.
# ══════════════════════════════════════════════════════════════

import anthropic

async def run_subagent(client: anthropic.Anthropic,
                       task: str,
                       system: str = "") -> str:
    """
    Slide 04 — Launch a single subagent for an isolated task.
    Each call is a fresh context — no state bleeds between agents.
    """
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        system=system or "You are a specialist agent. Complete ONLY the task given.",
        messages=[{"role": "user", "content": task}]
    )
    return response.content[0].text


async def build_loginapp_parallel(api_key: str) -> dict:
    """
    Slide 04 — Orchestrator that fans out to 3 subagents in parallel:
      • Agent A: Generate FastAPI auth endpoints (backend)
      • Agent B: Generate React login form   (frontend)
      • Agent C: Generate pytest test suite  (QA)

    All three run concurrently; results are merged by the orchestrator.
    """
    client = anthropic.Anthropic(api_key=api_key)

    BACKEND_TASK = """
    Write a FastAPI module `auth.py` with:
    - POST /api/v1/register  (name, email, password → JWT)
    - POST /api/v1/login     (email, password → JWT)
    - GET  /api/v1/me        (requires Bearer token)
    Use bcrypt for hashing, python-jose for JWT. Return only code.
    """

    FRONTEND_TASK = """
    Write a React component LoginForm.jsx that:
    - Has email + password fields
    - Calls POST /api/v1/login on submit
    - Stores JWT in localStorage
    - Shows error on 401 response
    Return only the component code.
    """

    QA_TASK = """
    Write pytest tests for these endpoints:
    - POST /api/v1/register — happy path + duplicate email
    - POST /api/v1/login    — correct creds + wrong password
    - GET  /api/v1/me       — valid token + missing token
    Use TestClient from fastapi.testclient. Return only code.
    """

    backend, frontend, qa = await asyncio.gather(
        run_subagent(client, BACKEND_TASK, "You are a senior FastAPI engineer."),
        run_subagent(client, FRONTEND_TASK, "You are a senior React engineer."),
        run_subagent(client, QA_TASK, "You are a QA engineer specialising in FastAPI.")
    )

    return {
        "backend/auth.py": backend,
        "frontend/LoginForm.jsx": frontend,
        "tests/test_auth.py": qa
    }

# Usage (requires ANTHROPIC_API_KEY):
# results = asyncio.run(build_loginapp_parallel(os.environ["ANTHROPIC_API_KEY"]))
# for path, code in results.items():
#     Path(path).parent.mkdir(parents=True, exist_ok=True)
#     Path(path).write_text(code)
print("[SLIDE 04] Subagent orchestrator defined — call build_loginapp_parallel(api_key)")


# ══════════════════════════════════════════════════════════════
#  SLIDE 05 — REUSABLE TEMPLATES: Skills
#  Skills = SKILL.md files in /mnt/skills/ that Claude reads
#  before taking any action in that domain. They encode best
#  practices, constraints, and patterns for consistent execution.
# ══════════════════════════════════════════════════════════════

SKILL_MD_FASTAPI = """
---
name: fastapi-loginapp
description: >
  Use this skill whenever creating or editing FastAPI routes,
  models, or middleware in the LoginApp project.
---

# FastAPI LoginApp Skill

## Required Imports
```python
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr
```

## Conventions
- All routes live in `backend/routers/`
- Use `Depends(get_current_user)` for protected endpoints
- Raise `HTTPException(status_code=401)` for auth failures
- NEVER log raw passwords
- JWT secret loaded from `settings.SECRET_KEY` (env var)
- Token expiry: 24 h access, 7 d refresh

## Standard Response Schema
```python
class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 86400
```

## Checklist Before Writing Code
- [ ] Route has a docstring
- [ ] Input validated with Pydantic
- [ ] bcrypt cost factor = 12
- [ ] Corresponding test exists in tests/
- [ ] OpenAPI tag assigned for grouping
"""

SKILL_MD_REACT = """
---
name: react-loginapp
description: >
  Use this skill whenever writing React components for LoginApp.
---

# React LoginApp Skill

## Stack
- React 18, React Router v6, Tailwind CSS, Axios

## Conventions
- Components in `frontend/src/components/`
- API base URL from `import.meta.env.VITE_API_URL`
- JWT stored in memory (NOT localStorage) for XSS safety
  - Exception: refresh token in HttpOnly cookie
- Loading states must show a spinner
- All forms must display field-level validation errors

## Auth Flow Pattern
```
LoginForm.jsx
  → POST /api/v1/login
  → on 200: store access_token in memory, navigate("/dashboard")
  → on 401: setError("Invalid credentials")
  → on 5xx: setError("Server error, try again")
```

## Component Template
```jsx
import { useState } from "react"
import axios from "axios"

export default function LoginForm() {
  const [email, setEmail]   = useState("")
  const [pass,  setPass]    = useState("")
  const [error, setError]   = useState(null)
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e) {
    e.preventDefault()
    setLoading(true); setError(null)
    try {
      const { data } = await axios.post(
        `${import.meta.env.VITE_API_URL}/api/v1/login`,
        { email, password: pass }
      )
      // store token in memory / context
    } catch (err) {
      setError(err.response?.data?.detail ?? "Login failed")
    } finally { setLoading(false) }
  }

  return ( /* JSX here */ )
}
```
"""

def scaffold_skills(project_root: str = ".") -> None:
    skills_dir = Path(project_root) / ".claude" / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)
    (skills_dir / "fastapi-loginapp.md").write_text(textwrap.dedent(SKILL_MD_FASTAPI))
    (skills_dir / "react-loginapp.md").write_text(textwrap.dedent(SKILL_MD_REACT))
    print("[SLIDE 05] Skills written → .claude/skills/")

scaffold_skills()


# ══════════════════════════════════════════════════════════════
#  SLIDE 06 — VISUAL CONTROL: Computer Use
#  Claude can drive a real browser/desktop UI via tool calls:
#  screenshot → analyse → click/type → repeat.
# ══════════════════════════════════════════════════════════════

COMPUTER_USE_DEMO = '''
Slide 06 — Computer Use: end-to-end login flow automation
Using claude-sonnet-4-20250514 with computer-use-2025-01-24 beta.

The pattern:
  1. Claude receives a task in natural language
  2. Claude calls `screenshot` to see current state
  3. Claude decides: click / type / scroll
  4. Loop until task complete or max steps reached
'''

async def computer_use_login_test(api_key: str,
                                   app_url: str = "http://localhost:3000") -> None:
    """
    Slide 06 — Use Claude's computer-use tools to:
    1. Open the LoginApp in a browser
    2. Fill in test credentials
    3. Assert the dashboard is visible
    4. Take a final screenshot as evidence

    Requires: Anthropic computer-use beta + a running browser environment.
    """
    client = anthropic.Anthropic(api_key=api_key)

    tools = [
        {"type": "computer_20250124", "name": "computer",
         "display_width_px": 1280, "display_height_px": 800},
    ]

    messages = [{
        "role": "user",
        "content": (
            f"Open {app_url} in the browser. "
            "Log in with email=test@example.com and password=Test1234!. "
            "Confirm the dashboard heading is visible. "
            "Take a final screenshot named login_success.png."
        )
    }]

    # Agentic loop — Claude drives the UI until it stops
    MAX_STEPS = 15
    for step in range(MAX_STEPS):
        response = client.beta.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            tools=tools,
            messages=messages,
            betas=["computer-use-2025-01-24"]
        )
        print(f"[SLIDE 06] Step {step+1}: stop_reason={response.stop_reason}")

        if response.stop_reason == "end_turn":
            print("[SLIDE 06] Computer Use task complete.")
            break

        # Append assistant turn + tool results back into the message history
        # (Real implementation: execute the tool_use blocks, capture screenshots)
        messages.append({"role": "assistant", "content": response.content})
        # ... tool execution happens here in a real setup ...

print(COMPUTER_USE_DEMO)
print("[SLIDE 06] computer_use_login_test() defined — needs running browser env.")


# ══════════════════════════════════════════════════════════════
#  SLIDE 07 — SAMPLE PROJECT: Full-Stack LoginApp
#  Brings ALL 6 components together into one cohesive project.
#
#  Project layout:
#  loginapp/
#  ├── CLAUDE.md                   ← Slide 01: Memory Layer
#  ├── .claude/
#  |   ├── settings.json           ← Slide 02: Hooks config
#  |   ├── hooks/
#  |   |   ├── pre_bash_guard.py
#  |   |   ├── post_edit_test.py
#  |   |   └── session_checkpoint.py
#  |   ├── mcp.json                ← Slide 03: MCP registration
|  |   └── skills/
|  |       ├── fastapi-loginapp.md ← Slide 05: Skills
|  |       └── react-loginapp.md
|  ├── mcp_server_userdb.py        ← Slide 03: MCP Server
|  ├── backend/
|  |   └── auth.py                 ← (Subagent output, Slide 04)
|  ├── frontend/
|  |   └── LoginForm.jsx           ← (Subagent output, Slide 04)
|  └── tests/
|      └── test_auth.py            ← (Subagent output, Slide 04)
#                                    Slide 06: Computer Use validates UI
# ══════════════════════════════════════════════════════════════

def scaffold_full_project(root: str = "loginapp") -> None:
    """
    Bootstrap the complete LoginApp project skeleton.
    Run this once; then open Claude Code in the directory.
    """
    base = Path(root)
    base.mkdir(exist_ok=True)

    # Slide 01 — Memory
    write_claude_md(str(base))

    # Slide 02 — Hooks
    scaffold_hooks(str(base))

    # Slide 03 — MCP
    scaffold_mcp(str(base))

    # Slide 05 — Skills
    scaffold_skills(str(base))

    # Stub dirs for subagent outputs (Slide 04)
    for d in ["backend", "frontend", "tests"]:
        (base / d).mkdir(exist_ok=True)

    print(f"""
╔══════════════════════════════════════════════════════╗
║  LoginApp skeleton ready at → ./{root}/             ║
║  Next step: cd {root} && claude                      ║
║  Claude Code will:                                   ║
║    • Read CLAUDE.md           (Slide 01)             ║
║    • Load Hooks from settings (Slide 02)             ║
║    • Connect to MCP Server    (Slide 03)             ║
║    • Spawn Subagents to build (Slide 04)             ║
║    • Apply Skills per domain  (Slide 05)             ║
║    • Computer Use for QA      (Slide 06)             ║
╚══════════════════════════════════════════════════════╝
""")

# Run the full scaffold
scaffold_full_project()
