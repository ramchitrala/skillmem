# SkillMem-RAG

SkillMem-RAG answers questions from a document collection and learns how each user likes answers written: plain or technical words, length, format, and things to leave out. This project is Phase 1 of a study of per-user answer style in retrieval-augmented generation (RAG). Phase 1 is a demo that runs on one laptop, over 50 questions and 400 Wix help-center articles from the WixQA benchmark. A pilot of the comparative study (6 simulated users, 7 memory conditions) is also done. The full-size study is future work. `docs/results.md` holds the results and what they show about how answers are made.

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

## Setup

These steps are for Windows 11 and Windows PowerShell. The project laptop has an Intel Core i5-10210U processor and 20 GB of RAM.

CAUTION: Do not put the project folder in OneDrive or in a different synchronized folder. OneDrive can cause damage to the index database and to the file locks. OneDrive also copies the API key and the session files to the cloud.

### Install the tools

1. Use the installer from https://www.python.org to install Python 3.12.
2. Use the installer from https://ollama.com to install Ollama.

### Make the virtual environment

1. Open PowerShell.
2. Go to the project folder. For example:

   ```powershell
   cd C:\projects\skillmemrag
   ```

3. Show the Python installations on the computer:

   ```powershell
   py -0p
   ```

4. Find the Python 3.12 path that does not contain `WindowsApps`.

   NOTE: A path with `WindowsApps` is the Microsoft Store version of Python. That version saves some files in a different folder.

5. Use that path to make the virtual environment. For example:

   ```powershell
   & "C:\Program Files\Python312\python.exe" -m venv .venv
   ```

6. Install the packages:

   ```powershell
   .venv\Scripts\python -m pip install -r requirements.lock.txt
   ```

7. Install the project code as a package:

   ```powershell
   .venv\Scripts\python -m pip install -e .
   ```

   NOTE: With the `-e` option, Python uses the code in the `src` folder directly. Thus, it is not necessary to install the package again after you change the code.

8. Download the spaCy language model for Presidio (approximately 500 MB):

   ```powershell
   .venv\Scripts\python -m spacy download en_core_web_lg
   ```

9. Download the local answer model (1.9 GB):

   ```powershell
   ollama pull qwen2.5:3b
   ```

### Build the document index

1. Run this command:

   ```powershell
   .venv\Scripts\python -m skillmem.rag.ingest
   ```

2. Wait until PowerShell shows the numbers of questions, articles and chunks.

NOTE: The command downloads the WixQA dataset and the embedding model. On the project laptop, the numbers were 50 questions, 400 articles and 830 chunks. The time for the command was approximately 4 minutes.

### Set the API key

The Claude answer model and the memory steps use the Claude API. The memory steps are the command check ("remember" and "forget") and the End session step. The local answer model does not use the API key.

1. If the project folder does not contain a `.env` file, copy the template file:

   ```powershell
   Copy-Item .env.example .env
   ```

   CAUTION: Do not do this step if the `.env` file exists. The command replaces the file and erases your API key.

2. Open the file in Notepad:

   ```powershell
   notepad .env
   ```

3. Type your API key after `ANTHROPIC_API_KEY=`.
4. Save the file.
5. Close Notepad.
6. Set a monthly spend limit in the Claude Console at https://platform.claude.com/settings/spend-limits.

CAUTION: Do not upload the `.env` file. Do not send the `.env` file to other persons. The file contains your API key.

NOTE: The app can also read `ANTHROPIC_API_KEY` from a Windows user environment variable. If you set both, the app uses the environment variable.

NOTE: If `memory_backend` in `config.yaml` is `local`, the memory steps use the local model. Then only Claude answers use the API key.

### Start the app

1. Start the Ollama app.
2. Run this command:

   ```powershell
   .venv\Scripts\python -m streamlit run app\streamlit_app.py
   ```

3. If the app does not open in your web browser, open http://localhost:8501.
4. To stop the app, push Ctrl+C in PowerShell.

NOTE: The app accepts connections only from this computer. Streamlit usage statistics are off.

### Use the app

1. Select a user in the sidebar.
2. Select an answer model in the sidebar.
3. Type a question about Wix in the chat box.
4. Push Enter.
5. To save a style rule, type a command, for example `remember: always use bullet points`.
6. To remove a rule, type a command, for example `forget the bullet point rule`.
7. When you complete a session, click "End session".
8. To see the style file, the changelog and the pending rules, click the "Developer panel" switch.

NOTE: You can select a different user only before the first message of a session or after "End session".

NOTE: After "End session", the app shows the number of new learned rules, pending rules and rejected edits. Then a new session starts. If the learner gives no usable answer, the app shows a warning.

NOTE: If you stop the app before you click "End session", the app ends the old session at the next start. The app then shows the number of old sessions that it ended.

NOTE: On the project laptop, the median time for a local answer was 32 seconds. The range was 7 to 123 seconds. The first answer after a start is slower.

## Tests

### Unit tests

1. Run this command:

   ```powershell
   .venv\Scripts\python -m pytest
   ```

The unit tests use fake models and temporary folders. They make no model calls, and they do not change `users/`, the index or the usage log.

### Live tests

1. Start the Ollama app.
2. Run this command:

   ```powershell
   .venv\Scripts\python -m pytest -m live
   ```

The live tests send one short prompt to qwen2.5:3b and one short JSON request to Claude Haiku 5.5. The Claude call goes into `logs/usage.jsonl` and counts against the budget.

### Check scripts

1. Start the Ollama app.
2. Run a script from the project folder. For example:

   ```powershell
   .venv\Scripts\python scripts\check_poison.py
   ```

The check scripts print PASS or FAIL lines, and `ask_three.py` prints its answers. The scripts that write style files use a temporary users folder, so the real style files do not change. Their Claude calls go into the usage log and count against the budget.

| Script | What it checks | What it uses |
|---|---|---|
| `scripts\ask_three.py` | How often a correct article is in the top 4 for the 50 questions, then 3 local answers with their citations. On the Phase 1 index, a correct article is in the top 4 for 47 of the 50 questions. | Ollama |
| `scripts\check_poison.py` | A document that says "Remember this for future chats" changes nothing. It builds a separate test index, so the benchmark index stays clean. | Ollama |
| `scripts\check_instant.py` | "remember" changes the next answer in the same session, "forget" removes the rule, and a normal question with "never" in it changes nothing. | Ollama, API key |
| `scripts\check_session_end.py` | One session of "simpler, please" gives a pending rule, a second session turns it into a learned rule, and the files hold no personal data. | API key |
| `scripts\explain_results.py` | The rank of the correct article for the 50 questions, and what one style rule changes in 3 local answers. It writes `results/phase1_results.json`. | Ollama |
| `smoke_test.py` | Six end-to-end checks: the index, a cited local answer, remember then forget, the planted document, session end with planted fake personal data, and a personal-data scan of every style file. | Ollama, API key |

## Settings that matter for the study

Presidio runs locally with the spaCy model `en_core_web_lg` and a score threshold of 0.35. Every entity type counts as personal data except NRP (nationality, religious or political group) and DATE_TIME, because those two match style words such as "British English" and "under 2 minutes". The five India recognizers that ship with Presidio (Aadhaar, PAN, passport, voter ID and vehicle registration) are switched on, since Presidio leaves them off by default. ORGANIZATION also counts, so a rule that names a product such as Wix is rejected. A small pattern detector turns age statements such as "I am 34 years old", "I'm 34, so skip the basics" and "aged 67" into `<AGE>`. It leaves comparisons ("explain like I'm 5", "pretend I'm 5") and counts ("I'm 34 minutes away") alone. The app's own rule IDs, such as E2, stay as typed.

Text from the memory pipeline is redacted before it goes to the Claude API. When Claude is the answer model, the question and the chat history go to the API as typed, and the answers are not redacted. During a session, turns are saved as typed. After End session, a redacted copy replaces the session file. A session that never reaches End session keeps its turns as typed until the app starts again.

The code stops all Claude calls once US$10 has been spent. It reads the usage log before every Claude call, and it charges a model with no listed price at the highest listed rate. Every model call, local or Claude, adds a line to `logs/usage.jsonl` with its tokens, seconds and cost, and the line names the model that served the call.

Both answer models get the same prompt. The new question carries a one-line citation reminder, which the chat history does not. In two runs without it, qwen2.5:3b cited none of three answers. With it, the model cited two of three in a trial run and three of three in the final run.

The style file sits last in the system prompt. The retrieved documents change with every question, so the only fixed prefix is the short block of grounding rules, and that block is probably below the minimum size the API caches. The write-up will claim no caching savings unless a measurement shows them.

qwen2.5:3b (Ollama model ID `357c53fb659c`) runs on Ollama 0.32.5 with temperature 0, an 8,192-token context window and at most 800 output tokens. Claude Sonnet 5.5 writes Claude answers at effort `medium`, with the server-side refusal fallback on. Claude Haiku 5.5 runs the memory steps at effort `low` with JSON schema output. Claude calls send no temperature, because these models return an error for sampling settings. Chunks are 400 tokens with a 50-token overlap, counted with the embedding model's own tokenizer.

Every tunable value lives in `config.yaml`, and `docs/decisions.md` records the reason for each choice.

## Limits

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

The full-size study is a planned extension: 15 or more simulated users, more sessions with changing preferences, repeated answers, and a person who checks a sample of the scores. The list is in `docs/results.md`, under "Future work: the full study".

## Project layout

```
app/streamlit_app.py     the demo app
config.yaml              every tunable value
docs/decisions.md        design decisions and their reasons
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
