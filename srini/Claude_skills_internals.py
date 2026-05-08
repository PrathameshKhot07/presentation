# Jai Jagannath 🙏
#
# ==============================================================================
# CLAUDE CODE INTERNALS: SKILLS ARCHITECTURE & TRIGGER ENGINE
# ==============================================================================
# Save this file as `claude_skills_internals.py` and run/view it in your IDE.
# This file dives into the gory architectural details of "Skills" — what they 
# are, how the Trigger Engine dynamically loads them, and how they mutate the 
# LLM's context window.
#
# ------------------------------------------------------------------------------
# ARCHITECTURAL DIAGRAM: THE SKILL LIFECYCLE
# ------------------------------------------------------------------------------
#
# +--------------------------------------------------------------------------+
# | 1. FILE DISCOVERY (At Tool Invocation Time, not session start)[cite: 2]  |
# |    Scans: /mnt/skills/user/ -> /mnt/skills/public/ -> .claude/skills/    |
# +--------------------------------------------------------------------------+
#                                     |
#                                     v
# +--------------------------------------------------------------------------+
# | 2. FRONTMATTER PARSING                                                   |
# |    Extracts YAML: `name`, `description`, `version`, `priority`[cite: 2]  |
# +--------------------------------------------------------------------------+
#                                     |
#                                     v
# +--------------------------------------------------------------------------+
# | 3. THE TRIGGER ENGINE (Embedding Similarity)                             |
# |    Compares task: "write a new route" <--> Skill `description`[cite: 2]  |
# |    * NOT rule-based. NOT keyword matched. AI decides relevance[cite: 2]. |
# +--------------------------------------------------------------------------+
#                                     | (Matches found)
#                                     v
# +--------------------------------------------------------------------------+
# | 4. CONTEXT INJECTION                                                     |
# |    Reads markdown body of matched skills.                                |
# |    Injects into System Context BEFORE Claude writes any code[cite: 2].   |
# +--------------------------------------------------------------------------+

import json
from typing import List, Dict, Any

# ==========================================
# PHASE 1: DEFINING A SKILL
# ==========================================
# A Skill is a reusable template that embeds conventions to avoid bloated prompts[cite: 2].
# They are written as markdown files with a YAML frontmatter block[cite: 2].

MOCK_FILESYSTEM = {
    ".claude/skills/fastapi-loginapp.md": """---
name: fastapi-loginapp
description: >
  Use this skill when creating or editing FastAPI routes,
  Pydantic models, SQLAlchemy models, or pytest fixtures
  in the LoginApp backend. Triggers on backend/ edits.
version: "1.2"
priority: 10
---
# Imports
Always use `from typing import Annotated`.
# Patterns
Use JWT HS256 for auth. All routes must have `/api/v1/` prefix.
"""
}

# ==========================================
# PHASE 2: THE SKILL ENGINE
# ==========================================

class ClaudeSkillEngine:
    def __init__(self):
        self.available_skills: List[Dict[str, Any]] = []
        self.active_skills: List[Dict[str, Any]] = []

    def discover_skills(self):
        """
        Claude Code scans directories in a specific order of precedence[cite: 2].
        Highest priority to lowest[cite: 2]:
        1. /mnt/skills/user/ (user-defined)
        2. /mnt/skills/public/ (platform skills)
        3. .claude/skills/ (project-local)
        """
        print("\n[ENGINE] Discovering Skills...")
        
        # Simulating the parse of the YAML frontmatter[cite: 2]
        for filepath, content in MOCK_FILESYSTEM.items():
            # In reality, a YAML parser extracts the frontmatter and a Markdown parser gets the body.
            parsed_skill = {
                "name": "fastapi-loginapp",          # machine-readable ID[cite: 2]
                "description": "Use this skill when creating or editing FastAPI...", # THE TRIGGER[cite: 2]
                "priority": 10,                      # higher = loaded first on conflict[cite: 2]
                "body": "# Imports\nAlways use `from typing import Annotated`...",
                "filepath": filepath
            }
            self.available_skills.append(parsed_skill)
            print(f" -> Found Skill: {parsed_skill['name']} at {filepath}")

    def trigger_matching(self, current_task: str):
        """
        GORY DETAIL: Skill discovery happens at tool-invocation time, not session start[cite: 2].
        Trigger matching relies on embedding similarity between the "description" field 
        and the current task description[cite: 2].
        It is NOT keyword matching. The LLM evaluates if the description is relevant[cite: 2].
        """
        print(f"\n[ENGINE] Evaluating Triggers for task: '{current_task}'")
        
        for skill in self.available_skills:
            # SIMULATING EMBEDDING SIMILARITY
            # e.g., cosine_similarity(embed(task), embed(skill.description)) > threshold
            similarity_score = 0.85 # Mocked high score because task involves FastAPI
            
            if similarity_score > 0.80:
                print(f" -> [HIT] Trigger activated for '{skill['name']}'. (Embedding matched description)")
                self.active_skills.append(skill)
            else:
                print(f" -> [MISS] '{skill['name']}' ignored. Not semantically relevant.")

    def inject_context_and_execute(self, base_system_prompt: str) -> dict:
        """
        What happens after invocation? 
        The active skills are dynamically injected into the system context BEFORE Claude writes code[cite: 2].
        """
        # Sort by priority in case of conflicts (higher priority = loaded first)[cite: 2]
        self.active_skills.sort(key=lambda x: x.get("priority", 0), reverse=True)
        
        injected_system_prompt = base_system_prompt + "\n\n# ACTIVE SKILLS\n"
        
        for skill in self.active_skills:
            injected_system_prompt += f"\n## Skill: {skill['name']}\n{skill['body']}"
            
        print("\n[ENGINE] Mutating API Payload...")
        
        # Multiple skills CAN be active simultaneously[cite: 2].
        # Token Economics: Each active skill costs its token count per turn (e.g., 2KB ≈ 500 tokens)[cite: 2].
        payload = {
            "model": "claude-3-7-sonnet",
            "system": [{"type": "text", "text": injected_system_prompt}],
            "messages": [{"role": "user", "content": "build the login route"}]
        }
        return payload

# ==========================================
# PHASE 3: EXECUTION TRACE
# ==========================================

engine = ClaudeSkillEngine()

# 1. Start session, engine finds files.
engine.discover_skills()

# 2. User asks a question. The task orchestrator parses the intent.
current_llm_task = "User wants to create a new login route for the backend using FastAPI."

# 3. The engine evaluates embedding similarities against skill descriptions.
engine.trigger_matching(current_llm_task)

# 4. Context Payload is built and sent to the LLM.
final_api_payload = engine.inject_context_and_execute(base_system_prompt="Project: LoginApp")

print("\n=== FINAL API PAYLOAD (SYSTEM BLOCK) ===")
print(final_api_payload["system"][0]["text"])

# ==========================================
# PHASE 4: FAILURE MODES & GORY CONFLICTS
# ==========================================
#
# Q: What happens if two active skills contradict each other?
# Scenario: 
#   Skill A (Priority 10) says: "Always use raw sqlite3 cursors."
#   Skill B (Priority 5) says: "Always use SQLAlchemy ORM."
#
# Architectural Reality:
#   There is NO automatic deterministic resolution[cite: 2]. 
#   Because both skill bodies are dumped into the system prompt, the LLM is forced 
#   to make a probabilistic choice[cite: 2]. 
#   While explicit `priority` fields order how the text is concatenated, it does 
#   not guarantee the LLM will obey the higher priority one[cite: 2].
#
# Prevention (The "Additive" Rule):
#   Never rely on skill ordering for correctness[cite: 2]. Make skills orthogonal. 
#   If they must conflict, you must add explicit overrides in the body, e.g., 
#   "This rule overrides the database connection conventions in Skill B."
#
# Anti-Patterns to avoid when writing a skill:
# 1. Over-specified skills: Listing every obvious import[cite: 2].
# 2. Vague descriptions: "Use for Python" will trigger on everything and waste context budget[cite: 2].
#    Descriptions must be surgically specific to act as a proper embedding trigger[cite: 2].