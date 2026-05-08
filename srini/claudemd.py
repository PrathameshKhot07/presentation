# %% [markdown]
# # CLAUDE.md Internals: Memory Layer & Context Injection[cite: 1]
#
# `CLAUDE.md` acts as the foundational memory architecture for Claude Code. It operates strictly as a context injection pipeline,
#  not as an executable script
#
# ## 1. Architectural Flow
#
# ```text
# +-------------------+       +--------------------+       +-----------------------+
# | 1. File Discovery | ----> | 2. Parse & Trunc   | ----> | 3. Context Builder    |
# | (Walk filesystem) |       | (Raw MD, max 100K) |       | (System block inject) |
# +-------------------+       +--------------------+       +-----------------------+
#           |                           |                              |
#           v                           v                              v
#     cwd -> ~/...             No variable substitution       Prepended to EVERY
#     First match wins         No templating allowed          LLM turn.
# ```

# %%
import os
from pathlib import Path
from typing import List

# GORY DETAIL 1: File Resolution Logic[cite: 1]
# Claude Code discovers context files by walking the directory tree upwards.
# Precedence: <subdir>/CLAUDE.md (highest priority) -> <project-root>/CLAUDE.md -> ~/.claude/CLAUDE.md (lowest priority)[cite: 1].
# The --system-prompt flag acts as a runtime override and is not persisted.

def resolve_claude_md(cwd: str) -> List[str]:
    """
    Simulates the resolution precedence. 
    Multiple discovered files are concatenated in the order they are found.
    """
    resolved_files = []
    current_dir = Path(cwd)
    
    # 1. Walk up the tree from CWD to root
    while current_dir != current_dir.parent:
        target = current_dir / "CLAUDE.md"
        if target.exists():
            resolved_files.append(str(target))
        current_dir = current_dir.parent
        
    # 2. Append global defaults as the final, lowest priority fallback
    global_md = Path.home() / ".claude" / "CLAUDE.md"
    if global_md.exists():
        resolved_files.append(str(global_md))
        
    return resolved_files

# %% [markdown]
# ## 2. Parse, Sanitise, and Truncate
# The file is ingested as raw markdown. **There is no templating or variable substitution
# To protect the context window budget, the engine imposes a hard truncation at approximately 100KB.

# %%
def parse_and_sanitize(file_paths: List[str], max_bytes: int = 100_000) -> str:
    """
    Simulates the internal parsing engine[cite: 1].
    """
    concatenated_content = ""
    current_size = 0
    
    for path in file_paths:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            content_bytes = len(content.encode('utf-8'))
            
            # Truncate raw bytes to protect context budget[cite: 1]
            if current_size + content_bytes > max_bytes:
                allowed_bytes = max_bytes - current_size
                concatenated_content += content.encode('utf-8')[:allowed_bytes].decode('utf-8', 'ignore')
                break
            else:
                concatenated_content += content + "\n\n"
                current_size += content_bytes
                
        except FileNotFoundError:
            continue
            
    return concatenated_content

# %% [markdown]
# ## 3. System Prompt Injection
# When is it called? The resulting payload is injected at every single turn.
# It is not appended to the user's input; it is injected securely as a distinct `system` message block.
# This guarantees the context survives all multi-turn conversations without being pushed out by recency bias.

# %%
def construct_llm_payload(user_prompt: str, resolved_md_content: str) -> dict:
    """
    Constructs the JSON payload sent to the API.
    Notice how CLAUDE.md maps strictly to the system array.
    """
    return {
        "model": "claude-3-7-sonnet",
        "max_tokens": 8192,
        # CLAUDE.md content is prepended to EVERY turn as a system-level block.
        "system": [
            {
                "type": "text",
                "text": resolved_md_content
            }
        ],
        "messages": [
            # The user's actual prompt is evaluated separately.
            {
                "role": "user",
                "content": user_prompt
            }
        ]
    }

# %% [markdown]
# ## 4. Token Economics & Anti-Patterns
# The `CLAUDE.md` tokens consume the standard 200K context budget.
# Cost Matrix: An 8KB file consumes ≈ 2,000 tokens. Because it is injected into the system block, this is a fixed cost per turn.
# You pay it forever.
# Resolution Engine:If you write contradictory rules, the LLM resolves conflicts probabilistically, not deterministically.
# 
# ### Critical Anti-Patterns to Avoid
# 1.  Stale sprint state: Do not leave expired goals. Claude will act on them if they remain in the file.
# 2.  Bloated conventions: Keeping the file >5KB introduces a measurable latency penalty.
# 3.  Secrets: The file is read-mode, but logs may capture it. Use `.env` + tool calls instead[.