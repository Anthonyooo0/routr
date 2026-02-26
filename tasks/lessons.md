# Lessons Learned — Router Generator

## Session 1 (2026-02-24)

### Lesson 1: Don't write code without explaining the plan first
- **What went wrong:** Jumped straight into writing code on every task without explaining approach or waiting for approval
- **Correct approach:** Explain what I'm going to do and why, format as "Here's my plan: [explanation]. Does this match what you're thinking?" — then wait
- **Rule:** Never write code on a non-trivial change without a plan + approval first

### Lesson 2: Don't claim something is fixed until it's verified
- **What went wrong:** After each Pydantic validation error fix, declared it resolved without verifying the backend actually reloaded and ran the new code. User hit the same error type multiple times
- **Correct approach:** After a fix, instruct user to verify (check the log line, confirm the error is gone) before moving on
- **Rule:** "Does this match what you're thinking?" before code; "Here's how to verify it worked:" after code

### Lesson 3: Gemini 3 returns structured objects for string fields — normalize at the data layer, not in Pydantic validators
- **What went wrong:** Tried to fix Pydantic validation errors by patching individual model validators (`_null_to_str`, `coerce_nulls`). This didn't work reliably because Pydantic v2 model_validator(mode="before") doesn't always fire for nested list items
- **Correct approach:** Normalize the raw JSON dict in `gemini_client.py` BEFORE passing to Pydantic. Use `_normalize_gemini_dict()` which handles all models in one place
- **Rule:** When Gemini returns unexpected types, fix it at the data layer (pre-Pydantic), not inside Pydantic validators

### Lesson 4: uvicorn --reload on Windows is unreliable
- **What went wrong:** Made code fixes and assumed uvicorn --reload picked them up. User kept seeing old errors because the server was running stale bytecode
- **Correct approach:** After backend changes, always tell user to fully restart the backend (Ctrl+C + re-run) rather than relying on --reload
- **Rule:** Never trust --reload to pick up changes reliably on Windows. Tell user to hard restart

### Lesson 5: Run backend from the correct directory
- **What went wrong:** User tried to start uvicorn from the root `Router Generator/` folder instead of `router-generator/backend/`
- **Correct approach:** Always remind user: `cd router-generator/backend && python -m uvicorn main:app --reload --port 8000`
- **Rule:** Always include the full cd + run command when telling user to start the backend
