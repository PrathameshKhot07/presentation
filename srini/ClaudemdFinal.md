No, it will not do either of those things automatically. Here is the architectural reality of how Claude Code handles uninstalled dependencies listed in `CLAUDE.md`.

### 1. It is a Memory File, Not a Package Manager
`CLAUDE.md` is strictly a context injection pipeline[cite: 1]. It is not an executable manifest like `package.json`, `requirements.txt`, or a Dockerfile. When the CLI loads, it simply reads the string "Stack: React, Postgres" and shoves it into the `system` array of the API payload[cite: 1]. There is no parser looking for dependencies to proactively install[cite: 1]. 

### 2. No Every-Turn Polling
The orchestration engine does not ping your filesystem or check process trees at every turn to verify if Postgres is running or React is in `node_modules`. It treats the text in `CLAUDE.md` as the absolute ground truth for the session[cite: 1]. If you say the stack is React, it assumes React is available.

### What Actually Happens: The Reactive Loop
Because the LLM assumes the stack is installed based on your `CLAUDE.md`, it won't install anything until it *hits a wall**. 

1. The Assumption:** You prompt: *"Create a new login UI."* Claude reads the system block, sees "React", and writes a `.jsx` file.
2. The Execution:** Claude uses the `Bash` tool to compile, test, or lint the code[cite: 1]. 
3. **The Failure:** Your OS throws an error to `stderr` (e.g., `command not found: react-scripts` or `Error: Cannot find module 'react'`). 
4. **The Correction:** The CLI captures that `stderr` via the `tool_result` block and automatically re-prompts the LLM[cite: 1]. 
5. **The Install:** The LLM reads the error, realizes the dependencies are missing, and emits a new `Bash` tool command (like `npm install react`) to fix the environment before trying to build the code again.

**TL;DR:** It does not proactively install or continuously check your stack. It only installs things **reactively** when a missing dependency physically blocks a command it is trying to run.