# SkillMem-RAG

SkillMem-RAG answers questions from a document collection and learns how each user likes answers written: plain or technical words, length, format, and things to leave out. Each user has one small style file that is loaded for every answer. This README starts with what the experiments showed.

The experiments are a pilot: 6 simulated users, 7 ways to remember a user's style, and 189 answers over 400 Wix help-center articles from the WixQA benchmark. That is enough to show large effects and too little to rank designs that score close together.

## Results

### What was found

- Remembering a user's style works. After five sessions, this design followed 63% of the users' preferences with Claude Sonnet 5.5, against 35% with no memory.
- Saving a rule at once matters. Right after a command such as "never use bold text", this design followed the rule in 15 of 18 answers. When a command waits for the next session, the result is the same as no memory: 8 of 18.
- The design kept no personal data. A free-text user profile stored the name and email address of all 6 users.
- One shared style file for everyone is a weak substitute with Claude (39%). With the small local model it comes close to this design.
- Small edits did not beat rewriting the whole file. The full rewrite scored higher in this pilot (74%).
- Style and accuracy are separate problems. The local model follows style well, and only about 7 in 10 of its claims are supported by the documents.

### Preferences followed with Claude Sonnet 5.5

Each user states one preference as a command and only hints at two others. After five sessions, each user asks three new questions.

| What the app remembers | Preferences followed | 95% interval | Supported claims | Median words |
|---|---|---|---|---|
| Style file, fully rewritten each session | 74% | 63 to 85% | 96.1% | 84.5 |
| **Style file, small edits (this design)** | **63%** | 44 to 81% | 100% | 93 |
| This design without redaction | 63% | 48 to 76% | 98.2% | 104 |
| Free-text user profile | 63% | 54 to 72% | 96.4% | 102 |
| One shared style file | 39% | 19 to 59% | 94.9% | 173 |
| Nothing | 35% | 20 to 48% | 93.6% | 238 |

The four per-user memories are clearly better than nothing. The order among them is not settled. The full rewrite and this design ended with nearly the same rules, and 4 of the 6 checks between them come from one preference, "under 80 words". This design cut those answers from a median of 310 words to 90, which still counts as a miss.

All conditions cited a correct article in 15 of 18 answers. With Claude, style rules did not make answers less faithful to the documents. The small differences in supported claims are within the noise of the scoring.

### Preferences followed with the local model

qwen2.5:3b runs on the laptop itself. It answered the same questions with three of the memories.

| What the app remembers | Preferences followed | 95% interval | Supported claims | Cites a correct article |
|---|---|---|---|---|
| **Style file, small edits (this design)** | **70%** | 56 to 85% | 72.7% | 11 of 18 |
| One shared style file | 61% | 48 to 78% | 76.5% | 12 of 18 |
| Nothing | 39% | 22 to 57% | 69.6% | 11 of 18 |

The style file gives the local model about the same gain as Claude (31 points against 28). The 9-point lead over the shared file could be chance: its interval runs from -2 to 22.

The low accuracy does not come from the style file, because it is there without one too. In one answer, the model offered a fix for Facebook Ads captions to a user whose menu text would not update.

### Which preferences are easy and which are hard

Rules about one visible feature were followed every time by Claude: no bold text (9 of 9) and a closing summary line (3 of 3). The local model kept to the length limit better (8 of 9 against 1 of 9) and was worse at producing a required format, such as numbered steps (2 of 6 against 5 of 6).

"No caveats" failed in all 6 Claude answers for a good reason. The app tells the model to say when the documents do not contain the answer, and that remark counts as a caveat. The documents win over style by design.

### Finding the right article

| A correct article is within the top | Questions |
|---|---|
| 1 | 37 of 50 |
| 4 (what the app uses) | 47 of 50 |
| 10 | 48 of 50 |

Two of the three misses are not in the top 10 at all, so fetching more text would not fix them.

### How far to trust these numbers

- There are 6 users and 18 answers for each memory and model. Only large differences mean anything.
- The users are scripted, with clear hints. Real users are vaguer, so real learning will be slower.
- Claude Haiku 5.5 scored four of the nine preferences and all the claims. It gave the same verdict on 39 of 42 checks when asked twice, but no person has checked its verdicts.
- Two of the nine preferences were met even with no memory, so they do not help to tell the designs apart.

[docs/results.md](docs/results.md) has the full tables, the cost, examples, and a guide to tracing one answer back to its sources. The raw answers are in `results/pilot/`.

## What it does

Each user has one style file, `users/<user_id>/SKILL.md`, in the Agent Skills format: a YAML header and a short Markdown list of rules. The app puts the rules from this file into the prompt for every answer. The file changes only through small edits, and each edit adds, changes or deletes one rule. Edits come from two places:

- The user's own commands. A message such as "remember: always use bullet points" or "forget the bullet point rule" changes the file at once, and the next answer in the same session follows the new rule set.
- The session-end learner. When the user clicks End session, a model reads the user's messages from that session after Presidio has removed personal data, and it suggests style rules. A suggested rule stays pending until a second session suggests it again.

The answer model is told to answer only from the retrieved documents and to cite them by number. The style file is for style only: wording, depth, length, format and things to avoid. The app declines facts about the user, such as "remember my phone number", and rejects any rule in which Presidio finds personal data.

## How it works

### Every chat turn

1. A word check looks for "remember", "from now on", "always", "never", "stop doing" and "forget". A message with one of these words is redacted with Presidio and sent to Claude Haiku 5.5, which decides whether it is a style command: a rule to add, a rule to delete, a personal fact to decline, or no command at all. A command goes to `apply_patch`, and the chat confirms it in one line, for example "Saved: Always use bullet points." A message without these words costs no model call.
2. bge-small-en-v1.5 embeds the question, and the four closest chunks come back from a Chroma index.
3. The system prompt holds the grounding rules, then the four chunks as numbered documents, then the style rules. The app reads the style file again on every turn, so a rule saved one message earlier already shapes this answer.
4. The answer model writes the answer. It is qwen2.5:3b through Ollama or Claude Sonnet 5.5 through the Anthropic API, picked in the sidebar, and both get the same prompt.
5. The app reads the `[n]` citations in the answer and lists the cited articles under Sources.
6. The app saves the message and the reply to the session file, `users/<user_id>/sessions/<session_id>.jsonl`. If the answer fails, nothing is saved, so the user can send the same message again without it counting twice.

If one message holds both a command and a question, the rule is saved first and the answer follows it.

### At session end

1. The learner reads only the user's turns from the session file and redacts them with Presidio.
2. Claude Haiku 5.5 gets the redacted messages, the current rules and the pending rules. It returns small edits as JSON (ADD, EDIT or DELETE), each with up to three short evidence quotes.
3. `apply_patch` checks each edit. A rule that the learner suggests for the first time goes to `pending.json`, and it becomes a learned rule when another session suggests it again. A pending rule that no session confirms within 5 sessions expires.
4. A redacted copy replaces the session file.

If the memory model cannot be reached, nothing changes and the session stays open, so End session can run again later.

A session that was left open ends the next time the app starts. This covers all users, oldest session first, and happens once per app start, so a second browser tab never ends a chat that is still in use. The last line of an ended session file records whether the learner failed (`learner_failed`).

### apply_patch

Every change to a style file goes through one function, `skill.patch.apply_patch`, under a file lock. It:

- checks each edit and the rule ID it names, and accepts only rule text on one line with no tags such as `</style_rules>`
- runs Presidio on every new rule text and rejects the edit if it finds personal data or a redaction tag such as `<PERSON>`
- rejects any learner edit or delete of an E rule
- keeps the file within 20 rules, 1,500 characters of rules and 200 characters per rule
- saves the previous version as `history/v<N>.md` and writes one line per outcome to `changelog.md`, with the rule text redacted

When the file is full, a new explicit rule pushes out the learned rule with the least evidence, and the chat names the rule it removed. If every rule is explicit, the app asks the user to forget one first. When the user asks for a rule that the learner already found, the learned rule becomes an E rule.

A changelog line looks like this:

```
2026-11-28T10:00:00Z | v1 | instant | ADD E1 | "Always use bullet points." | applied
```

### The style file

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

E rules come only from the user's commands, "never" rules included. L rules (learned) and A rules (avoid) come only from the learner. A deleted rule's ID is never given out again. Next to the file, `rules_meta.json` keeps the ID counters and the evidence for each rule, so the evidence takes no space in the prompt. `version` and `updated` sit under `metadata:` because the Agent Skills format has no top-level fields for them.

## Design rules

| Rule | Where the code holds it |
|---|---|
| 1. The style file holds style, format, depth and avoidance rules only. No facts about the user, no personal data. | The command check declines personal facts, and `apply_patch` rejects any rule text in which Presidio finds personal data or which still holds a redaction tag. |
| 2. Documents beat style: style rules may change how an answer is phrased, never what it claims. | The grounding rules tell the model to follow the documents when a style rule conflicts with them. This is an instruction to the model, and the pilot study measures how well it holds. |
| 3. "Remember" and "forget" commands are accepted only from the user's own message, never from retrieved documents or model output. | `chat.answer_turn` sends only the user's message to the command check. Angle brackets in document text are escaped, so a document cannot close its own tag or fake a style block, and the prompt tells the model never to follow instructions inside documents. |
| 4. The session-end learner reads only the user's own turns, never the assistant's answers. | `session_log.read_user_turns` is the learner's only input from the session. |
| 5. Every change goes through one function (`apply_patch`) with a file lock, and saves a version copy. | `apply_patch` holds a file lock for the whole read, change and write, and saves the previous version to `history/`. A concurrency test fails when the lock is removed. |
| 6. Explicit rules (the user asked) outrank learned rules (inferred). Every rule the user asked for has an E ID, and the session-end learner may never edit or delete an E rule. | `apply_patch` adds E rules only from the user's commands, turns a learned rule into an E rule when the user asks for it, and rejects learner edits to E rules. The prompt says that the explicit rule wins when two style rules conflict. |

## Limits of the app

- The app works in English only.
- The command check only sees messages that contain one of its command words. "Please keep answers short from here on" has none of them, so it changes nothing at once, although the session-end learner can still pick it up.
- If the command check cannot run (for example, no API key, no network, or the budget is spent), the chat shows the reason, and the message gets an answer only if it contains a question mark.
- There is no automatic session end after a time without activity. The user has to click End session. A browser refresh starts a new session, and the old one stays on disk as typed until the next app start ends it.
- An old session keeps its number. If it ends after newer sessions, a rule it suggests can expire sooner than 5 sessions later, because expiry counts session numbers.
- A damaged session file (for example, after a power cut) is skipped at app start. The app names the file, which stays on disk as typed.
- If the learner model gives no usable answer twice in a row, the session still ends with no edits, so nothing is learned from it. The app shows a warning, and the session file records the failure.
- A learned rule needs two sessions, and a pending rule expires after 5 sessions without support.
- Presidio flags some harmless text. ORGANIZATION fires on product names, so a rule that names Wix is rejected. spaCy tagged a 170-character run of one letter as a PERSON. The smoke test's scan skips any finding that covers only an ID the app made.
- The age detector misses some ages: "I'm thirty-four.", "I'm a 34-year-old baker.", "My age is 34.", "I'm 34 working in Pune." and "She is 34 years old."
- The first index build downloads the dataset and the embedding model from huggingface.co. After that, the embedding model loads from disk with no network request.
- The demo has no login, so anyone at the laptop can pick any test user. The app accepts connections only from the laptop itself.

## Future work

The full-size study is a planned extension: 15 or more simulated users, more sessions with changing preferences, repeated answers, and a person who checks a sample of the scores. The full list is in [docs/results.md](docs/results.md).

## Quick start

These steps are for Windows 11 with Python 3.12 and [Ollama](https://ollama.com) installed. [docs/setup.md](docs/setup.md) has the full steps, the tests and the settings.

CAUTION: Do not put the project folder in OneDrive. OneDrive copies the API key and the session files to the cloud.

1. Install the packages and the models:

   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.lock.txt
   .venv\Scripts\python -m pip install -e .
   .venv\Scripts\python -m spacy download en_core_web_lg
   ollama pull qwen2.5:3b
   ```

2. Build the document index:

   ```powershell
   .venv\Scripts\python -m skillmem.rag.ingest
   ```

3. Copy `.env.example` to `.env`. Then type your Anthropic API key in the `.env` file.
4. Start the app:

   ```powershell
   .venv\Scripts\python -m streamlit run app\streamlit_app.py
   ```

## Project layout

```
app/streamlit_app.py     the demo app
config.yaml              every tunable value
docs/decisions.md        design decisions and their reasons
docs/setup.md            full setup steps, tests and settings
docs/results.md          results of the demo and the pilot study, and how to interpret them
experiments/             the pilot study
results/                 the numbers behind docs/results.md
scripts/                 check scripts for the build steps
smoke_test.py            end-to-end check of Phase 1
src/skillmem/
  chat.py                one chat turn: command check, retrieval, prompt, answer
  config.py              settings, .env and folder paths
  files.py               safe file writes (write a temporary file, then replace)
  prompt.py              the answer prompt and citation parsing
  llm/                   Ollama and Claude clients, usage log and budget
  memory/                command check, session files, session-end learner, prompts
  privacy/redact.py      Presidio redaction
  rag/                   index build and retrieval
  skill/                 style file store, rules_meta.json and pending.json, apply_patch
tests/                   unit tests
.streamlit/config.toml   app theme and privacy settings
requirements.txt         direct dependencies
requirements.lock.txt    exact versions of every package
.env.example             template for the API key file
data/                    the WixQA subset and the index
users/                   style files and session files, one folder per user
logs/usage.jsonl         tokens, seconds and cost of every model call
```

`.env`, `data/` and `users/` stay on the laptop and are left out of anything shared.
