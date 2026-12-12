# Documentation Philosophy

I value readers' time, as well as my own future time. Therefore, all documentation should be **short, clear, and useful**.

## Documentation Levels

Documentation is organized into three levels, in increasing order of detail and decreasing order of generality:

1. **Project entry point:** `README.md`
2. **Technical documentation:** `docs/`
3. **Code documentation:** Docstrings and comments within the codebase.

## Core Principles

### 1. Clarity over sophistication

Use simple, precise English. Don't choose complicated words to sound professional. Technical terminology is perfectly fine when it's the most accurate way to express something.

### 2. Conciseness over verbosity

Every paragraph, sentence, and example should contribute something. If removing something doesn't reduce understanding, remove it.

However, don't confuse conciseness with incompleteness. A short explanation that leaves the reader guessing is not good documentation.

### 3. Explain the non-obvious

Don't explain what readers can already infer from names, types, or context. Focus on behavior and decisions that aren't immediately apparent.

### 4. Avoid duplication

Each document should have a clear responsibility. Give information one source of truth and link to it rather than repeating it elsewhere.

### 5. Fewer documents, better organization

Keep the number of Markdown files under `docs/` to a minimum. Combine related topics into fewer documents instead of creating a separate file for every subject.

The goal is to minimize navigation overhead.
