# Design decisions

Date: 2026-11-27

## Project setup

- The project does not use git or GitHub. Style-file history uses plain files (`history/` and `changelog.md`).
- The project lives at `D:\skillmemrag`, outside OneDrive. OneDrive would upload the API key, transcripts and datasets to the cloud, and sync can corrupt the Chroma database and the file lock.
- The project uses Python 3.12, which every library here supports.

## Models and cost

- The Day-1 local answer model is `qwen2.5:3b` through Ollama (1.9 GB download). It has no thinking mode to switch off and follows output formats well.
- Ollama stays at version 0.32.5 for the study, because a newer version can change the local answers. The Ollama app's "Auto-download updates" setting is off.
- The memory steps (the instant style-request check and the session-end extractor) use Claude Haiku 5.5 (`claude-haiku-5-5`) after Presidio redaction. A config switch selects the local model instead.
- Phase 1 has a hard API budget of US$10. A monthly spend limit goes on the Anthropic account before the first paid call. Tokens and seconds are logged for every call, which also feeds the cost measure later.
- The larger models already on the laptop (`qwen2:7b`, `qwen3:8b`) are above the 3B limit and are not used.

## Data and retrieval

- The benchmark is WixQA (Hugging Face `Wix/WixQA`, MIT license). Day 1 uses 50 questions from `wixqa_expertwritten`, the knowledge-base articles that answer them (from `wix_kb_corpus`, linked through each question's `article_ids`), and random other articles up to about 400 in total. Because each question names its answer articles, retrieval accuracy can be measured.
- RAGBench was rejected for Day 1 because each of its questions carries its own 4 documents and there is no shared collection to search.
- The embedding model is `BAAI/bge-small-en-v1.5` instead of `all-MiniLM-L6-v2`. MiniLM reads only the first 256 word pieces of a chunk, so 500-token chunks would be half ignored. bge-small reads 512 tokens and runs on CPU. The app loads it from disk and uses the network only if it is not there yet.
- Chunks are about 400 tokens with overlap, counted with the embedding model's own tokenizer so each chunk fits its 512-token limit. Retrieval returns the top 4 chunks.

## Personal data

- Presidio uses the spaCy model `en_core_web_lg` (about 500 MB), Presidio's default.
- Every entity type that Presidio detects counts as personal data except NRP (nationality, religious or political group) and DATE_TIME. The same list applies when redacting transcripts and when checking new rule text. It includes names, emails, phone numbers (Indian formats too), card numbers, IBANs, IP addresses, URLs, locations, and the US, UK and Indian identifier types the installed version supports.
- NRP and DATE_TIME are left out because they match ordinary style words, such as "British English" (NRP) and "under 2 minutes" (DATE_TIME). This is a study setting, and the write-up reports it.
- The five India recognizers that ship with Presidio (Aadhaar, PAN, passport, voter ID, vehicle registration) are switched on. Presidio leaves them off by default.
- ORGANIZATION stays on the list. It also fires on product names such as Wix, so a style rule that names a product is rejected, but an employer or client name never reaches Claude or a rule.
- A small age detector covers what DATE_TIME would have caught. "I am 34 years old", "I'm 34 yrs old" and "aged 67" become `<AGE>`. Without "years", a number after "I'm" counts as an age only when nothing is counted after it, so "I'm 34." is redacted and "I'm 34 minutes away" is not. A comparison such as "explain like I'm 5" or "pretend I'm 5" stays as written.
- The app's own rule IDs (E2, L3, in either case) are never redacted. Presidio took "E2" for a driver license when "explicit" was nearby, and "forget the explicit rule E2" then lost its ID.
- During a session, turns are saved as typed. After the session-end run, the redacted copy replaces the raw file, so only redacted text stays on disk.
- Sessions left open end once, when the app starts, for all users. Ending them at every new session would also end a chat that is still open in a second browser tab.
- Every ended session records `learner_failed` as true or false, so the study can count sessions in which the learner gave no usable answer.
- When Claude is the answer model, the question and chat history go to the API as typed. Only the memory pipeline redacts. The README says so.

## Style file

- Every rule the user asks for gets an `E` ID, including "never..." rules. The Avoid section (`A` IDs) holds only learned rules. Protecting the `E` prefix then protects all of the user's own rules from the session-end learner.
- `version` and `updated` sit under `metadata:` in the frontmatter. The Agent Skills specification has no top-level fields for them, and extra data belongs under `metadata`.
- Each rule's evidence (the sessions that support it) lives in `users/<user_id>/rules_meta.json`, so it takes no prompt space.
- The extractor sees the pending rules in `pending.json` (P1, P2...) and can mark a proposal as confirming one of them. `apply_patch` then promotes it to a learned rule. A pending rule that no session confirms within 5 sessions expires.
- When the file is full (20 rules or about 1,500 characters of body text), a new explicit rule replaces the learned rule with the least evidence. If every rule is explicit, the app replies: "Your style file is full. Say 'forget ...' to remove one first."
- Rule IDs are never reused after a delete.
- "Forget" can delete any rule. The session-end learner can never edit or delete an `E` rule.
- If one message holds both a command and a question, the rule is saved first and the answer follows it.

Example:

```markdown
---
name: style-user-a
description: How to answer this user. Loaded for every answer.
metadata:
  version: "7"
  updated: "2026-11-27T18:20:00Z"
---

# Answer style for this user

## Explicit rules (the user asked)
- [E1] Use simple words and explain any technical term in one line.
- [E2] Never use emojis.

## Learned rules (inferred from sessions)
- [L1] Keep answers under about 150 words unless the user asks for detail.

## Avoid (learned)
- [A1] No code blocks unless the user asks for code.
```

## App

- Streamlit with a plain custom theme in the style of Apple's interface design: the system font, white and light grey surfaces, one blue accent, and light and dark modes.
- Test users are `user-a`, `user-b` and `user-c`.
- The prompt includes the last 6 chat turns. The Ollama context window is set to 8,192 tokens.
- English only.

## Notes for the write-up

- The style file stays last in the system prompt. The retrieved documents change with every question, so the only fixed prefix is the short block of grounding rules, which is probably below the minimum size the API caches. The write-up will not claim caching savings unless a measurement shows them.
- The poisoning check uses a separate test index with planted documents. The benchmark index stays clean.
