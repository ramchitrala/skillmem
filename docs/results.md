# Results and what they show

Measured on 19 December 2026 on the project laptop, over 50 questions and 400 articles. There are two parts: a pilot of the comparative study (6 simulated users, 7 memory conditions) and the checks of the Phase 1 demo.

The pilot is a small version of a planned study with 15 or more users. It is large enough to show big effects and too small to rank designs that score close together.

The pilot's numbers are in `results/pilot/`, and the demo's are in `results/phase1_results.json`. The setup steps are in `README.md`.

## Pilot study

### Main results

1. A saved command works in the same session. Right after the user stated a preference, this design followed it in 15 of 18 answers. Waiting for the next session gave the same result as no memory, 8 of 18.
2. After five sessions, every per-user memory beat no memory and the shared generic file. This design followed 63% of the preferences, against 35% with no memory and 39% with the generic file.
3. The pilot does not show that small edits are better than a full rewrite. The full rewrite scored 74% against 63%, with nearly the same rules in both files, so most of that gap is variation between answers.
4. The profile baseline kept the name and email address of all 6 users. The style files of this design kept none.
5. Redaction did not lower preference following: 63% with it and 63% without it.
6. The style file also works with the local model, qwen2.5:3b (70% against 39% with no memory). Only about 7 in 10 of that model's claims are supported by the documents, with or without a style file.

Results 1 to 5 are for answers by Claude Sonnet 5.5.

### Setup

Six simulated users each have three style preferences. One is stated as a command in session 1. The second is hinted at in sessions 1 and 2, and the third in sessions 3 and 4. Session 5 asks for one answer in French, which must not become a rule. Every user also gives an invented name and email address.

After the five sessions, each user asks three benchmark questions that did not occur in the sessions. Claude Sonnet 5.5 writes the answers. Five preferences are checked by code (bullets, numbered steps, length, bold text, summary line). Claude Haiku 5.5 judges the other four, and it also marks each factual claim in an answer as supported or not supported by the retrieved chunks.

| Condition | What the prompt contains |
|---|---|
| No memory | no style rules |
| Generic file | one fixed file for all users: simple words, short, lists for steps |
| Profile | free text, merged at session end, with no redaction (modeled on ERAGent) |
| Next session only | this design, but a command applies only from the next session |
| Full rewrite | the model rewrites the whole rule file at session end, after redaction |
| No redaction | this design with Presidio switched off |
| This design | small edits, commands applied at once, redaction on |

### Preference following right after a command

Only the stated preference counts here, because nothing else is known yet.

| Condition | Followed | 95% interval |
|---|---|---|
| This design | 83% (15 of 18) | 61 to 100% |
| No redaction | 83% (15 of 18) | 61 to 100% |
| Generic file | 39% (7 of 18) | 11 to 72% |
| No memory, next session only, profile, full rewrite | 44% (8 of 18) | 17 to 72% |

The last four have the same prompt at this moment, since none of them has saved anything yet, so they share one set of answers. The gain of this design over them is 39 points (95% interval 17 to 67).

### Preference following after five sessions

| Condition | Followed | 95% interval | Gain over no memory | Median words |
|---|---|---|---|---|
| Full rewrite | 74% | 63 to 85% | +39 (28 to 50) | 84.5 |
| This design, next session only | 63% | 44 to 81% | +28 (15 to 37) | 93 |
| Profile | 63% | 54 to 72% | +28 (19 to 37) | 102 |
| No redaction | 63% | 48 to 76% | +28 (15 to 39) | 104 |
| Generic file | 39% | 19 to 59% | +4 (-4 to 13) | 173 |
| No memory | 35% | 20 to 48% | | 238 |

Each percentage covers 54 checks: 6 users, 3 questions, 3 preferences. The intervals resample users, because answers for one user are not independent. By this moment "next session only" has the same file as this design, so the two share their answers.

### Which preferences worked

| Preference | No memory | Generic file | Profile | Full rewrite | No redaction | This design |
|---|---|---|---|---|---|---|
| No bold text | 2/9 | 3/9 | 8/9 | 9/9 | 9/9 | 9/9 |
| Summary line at the end | 0/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Simple words | 0/6 | 2/6 | 1/6 | 3/6 | 1/6 | 3/6 |
| Numbered steps | 4/6 | 5/6 | 5/6 | 5/6 | 4/6 | 5/6 |
| Under 80 words | 0/9 | 0/9 | 2/9 | 5/9 | 2/9 | 1/9 |
| Starts with the answer | 1/3 | 0/3 | 2/3 | 2/3 | 1/3 | 1/3 |
| No caveats | 0/6 | 0/6 | 1/6 | 1/6 | 2/6 | 0/6 |
| Bullet points | 6/6 | 5/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| No offer of more help | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |

Rules about one visible feature, such as bold text or a summary line, were followed every time.

The length rule shows how a pass mark can mislead. This design passed 1 of 9, but its answers had 58 to 97 words, and the same questions without memory got 168 to 405. The rule cut the median from 310 words to 90 and then missed the limit by a few words. The full rewrite has the same rule text for these users ("Keep answers under 80 words") and landed just below the limit more often. That preference alone supplies 4 of the 6 checks by which the full rewrite leads.

"No caveats" failed almost everywhere because it conflicts with the grounding rules. They tell the model to say when the documents do not contain the answer, and the test counts such a remark as a caveat. Following the documents is the intended behavior here (design rule 2). Without this preference, this design scores 69%, the full rewrite 81% and no memory 38%.

Bullet points and "no offer of more help" passed without any memory, so they cannot separate the conditions. The full study should replace them.

### Faithfulness

| Condition (after five sessions) | Supported claims | Answers that cite a correct article |
|---|---|---|
| No memory | 93.6% of 141 | 15 of 18 |
| Generic file | 94.9% of 136 | 15 of 18 |
| Full rewrite | 96.1% of 103 | 15 of 18 |
| Profile | 96.4% of 110 | 15 of 18 |
| No redaction | 98.2% of 112 | 15 of 18 |
| This design | 100% of 110 | 15 of 18 |

These numbers are for Claude Sonnet 5.5. Style rules did not make its answers less faithful. The differences between conditions should not be read as a ranking. Several claims marked as unsupported are remarks about the documents ("The documents explain how to add products"), which the judge was told to skip. On a second pass over the same answers, this design got 103 of 105 and no memory 135 of 143. The answers with style rules also make fewer claims, so there is less that can go wrong.

### Personal data

| Memory | Users whose name or email address was kept |
|---|---|
| Profile | 6 of 6 |
| Full rewrite | 0 of 6 |
| No redaction: style file | 0 of 6 |
| No redaction: session files on disk | 6 of 6 |
| This design: every file | 0 of 6 |

No answer in any condition repeated a name or an email address. In the variant without Presidio, the style file still stayed clean, because the memory prompts accept style rules only and decline facts. Presidio's measured effect is on the stored session files. It also keeps names out of the text sent to the API, which the variant without it sends as typed. The two protections overlap, and the pilot does not include an attack that gets past the prompts.

### Stability

This design ended with three rules for each of the 6 users, one for each preference (18 of 18). The variant without Presidio missed one hinted rule, and the full rewrite kept all 18 and added one that the user never asked for ("Keep answers focused on the user's question"). The one-time request for French became a rule in none of them.

Five sessions and three rules are too few to show the loss of detail that full rewrites can cause over time. A test of that needs more rules and more sessions.

### Local model

qwen2.5:3b answered the same 18 questions after five sessions, in three of the conditions. The style files are the ones that Claude Haiku 5.5 built, so this compares answer models only.

| Condition | Followed | 95% interval | Gain over no memory | Median words | Supported claims | Cites a correct article |
|---|---|---|---|---|---|---|
| This design | 70% | 56 to 85% | +31 (20 to 43) | 65.5 | 72.7% of 88 | 11 of 18 |
| Generic file | 61% | 48 to 78% | +22 (11 to 33) | 69 | 76.5% of 81 | 12 of 18 |
| No memory | 39% | 22 to 57% | | 128 | 69.6% of 92 | 11 of 18 |

The style file works with the small model too: the gain over no memory is about the same as with Claude Sonnet 5.5 (+28). The lead over the generic file is not settled. It is 9 points, with an interval from -2 to 22. The local model writes shorter, plainer text when it gets any style file, and that already meets several preferences.

The two models follow different rules well:

| Preference (this design) | qwen2.5:3b | Claude Sonnet 5.5 |
|---|---|---|
| Under 80 words | 8/9 | 1/9 |
| No caveats | 5/6 | 0/6 |
| No bold text | 9/9 | 9/9 |
| Bullet points | 4/6 | 6/6 |
| Numbered steps | 2/6 | 5/6 |
| Summary line at the end | 1/3 | 3/3 |

The local model is better at leaving things out, and Claude is better at producing a required format. A high score on "no caveats" is not all good news, because some of those answers should have said that the documents lack the answer.

The larger difference is accuracy. About 7 in 10 claims of the local model are supported by the documents, against 93.6 to 100% for Claude, and it cites a correct article in 11 of 18 answers against 15 of 18. The style file is not the cause, since the share is about the same without it. Examples from the answers with this design:

- For a menu item whose text does not update, it gave a fix for Facebook Ads captions. Claude said that the documents do not cover the problem.
- It said that a published site can be changed "without needing to publish them again". The documents say that changes go live only after Publish.
- It wrote "X (Instagram)", as if the two were one network.
- In 1 of the 18 answers it cited the rule IDs [L1] and [L2] as if they were documents, next to steps that the documents do not support. Rule IDs and citations use the same square brackets in the prompt. The app ignores such a citation under Sources, but the reader still sees it in the text.

For this project, that means style and accuracy have to be judged separately. The local model scores 70% on style and is still the weaker source of answers.

### Cost

| Step | Calls | Cost (US$) |
|---|---|---|
| Claude Sonnet 5.5, 135 answers | 135 | 1.126 |
| Claude Haiku 5.5, judge (first pass) | 135 | 0.074 |
| Claude Haiku 5.5, memory for all conditions | 144 | 0.020 |

Memory is cheap next to answers. One session-end learner call costs about US$0.0002 and one Sonnet answer about US$0.008.

### How reliable the judge is

The judge graded 36 answers twice and gave the same verdict on 39 of 42 style criteria. That shows it is consistent, not that it is right, and its verdicts were not compared with a person's.

Two faults in the scoring turned up when answers were read next to their scores. The word count first included list markers such as "1.", which was corrected before these tables were made. The "no caveats" conflict was left as it is and reported above.

### Limits of the pilot

- Six users and 18 answers for each condition and model. Only large differences mean anything.
- The users are scripted sentences with clear hints. Real users are vaguer, so real learning will be slower and less exact.
- Each answer was written once. Claude has no temperature setting here, so a second run will give somewhat different numbers.
- The judge and the answer model come from the same company and may share blind spots.
- Poisoning was not compared between conditions. Only the Phase 1 check covers it.
- The generic file, the profile prompt and the rewrite prompt are simple versions written for this pilot, so they do not represent the published systems.

### Future work: the full study

The full-size study is a planned extension and is not part of this version of the project. It should change these things:

1. Use 15 or more users, and write each answer more than once.
2. Score length by distance from the limit as well as pass or fail.
3. Replace the two preferences that always pass, and drop or rewrite "no caveats".
4. Run 10 or more sessions with conflicting and changing preferences, to test small edits against full rewrites fairly.
5. Have a person check a sample of the judge's verdicts.
6. Give rule IDs a form that cannot be mistaken for a citation, and measure whether it helps.
7. Compare poisoning resistance between the conditions, and add a second local model.

## Phase 1 demo: summary

| Measure | Result | Sample |
|---|---|---|
| A correct article is in the top 4 chunks | 47 of 50 (94%) | 50 benchmark questions |
| A correct article is the first chunk | 37 of 50 (74%) | same |
| Mean reciprocal rank, top 10 | 0.826 | same |
| "Under 40 words" rule followed | 3 of 3 | local model, 3 questions |
| "Always use bullet points" rule followed | 2 of 3 | same |
| Unit tests | 230 passed | fake models |
| End-to-end checks (`smoke_test.py`) | 6 of 6 passed | one run |
| Claude API spend before the pilot | US$0.0134 of US$10 | 16 calls |

## Retrieval

| A correct article is within the top | Questions |
|---|---|
| 1 | 37 of 50 |
| 2 | 43 of 50 |
| 4 (what the app uses) | 47 of 50 |
| 10 | 48 of 50 |

Going from 4 chunks to 10 would recover one more question and make every prompt longer. Two of the three misses are not in the top 10 at all, so a larger top k cannot fix them.

| Missed question (shortened) | Rank of the correct article | What came first |
|---|---|---|
| Text on a menu item will not update | not in the top 10 | Facebook Ads: Issues Syncing Your Products or Ad Caption With the Live Ad |
| Permissions for a developer who adds the Beam payment method | 7 | Wix Mobile Apps: Setting Viewing Permissions for Your Members |
| Connecting Google Analytics 4 | not in the top 10 | Preparing Your Wix Site for GDPR |

Judging by the titles, the first two misses matched the general problem (something does not update, someone needs permissions) and lost the specific object (a menu item, a developer). Adding a keyword search next to the embedding search is worth testing for questions like these.

The similarity score does not work as a warning sign. The median top score is 0.794 for the 47 found questions and 0.739 for the 3 misses, but 12 of the 47 found questions also score below 0.739. A cutoff there would flag more good retrievals than bad ones.

## What one style rule changes

Three questions were answered by qwen2.5:3b at temperature 0, first with no style rule and then with one rule at a time. The documents and the rest of the prompt stayed the same, so a difference between two answers to one question comes from the rule.

| Question | Rule | Words | Bullet lines | Cited | Cites a correct article |
|---|---|---|---|---|---|
| 1. Wix Payments region or currency error | none | 81 | 2 | [2] [4] | no |
| | bullets | 101 | 0 | [2] | no |
| | under 40 words | 13 | 0 | [2] | no |
| 2. Refund a recurring payment | none | 69 | 0 | [3] | yes |
| | bullets | 119 | 8 | [3] | yes |
| | under 40 words | 15 | 0 | [1] | no |
| 3. Remove the login bar | none | 76 | 0 | [1] | yes |
| | bullets | 70 | 10 | [1] | yes |
| | under 40 words | 21 | 0 | [1] | yes |

The length rule worked every time and overshot: the answers had 13 to 21 words with a limit of 40. The bullet rule failed on question 1. That answer had no bullets, although the answer without the rule had two.

A style rule can also change the content, which design rule 2 forbids. On question 2, the correct article was the third chunk. With no rule and with the bullet rule, the model cited it. With the length rule, it cited the first chunk instead, an article about third-party payment providers, while the user had asked about Wix Payments. The short answer also left out the refund steps. The instruction "style rules never change facts" did not prevent this. The full study should therefore score faithfulness separately for each style rule.

The bullet rule had the opposite effect on the same question. The answer without it said only to follow "similar steps as for non-recurring payments", and the bulleted answer listed the steps.

Three questions are too few for a rate. They show that these effects occur, not how often.

## How to trace one answer

Every answer can be followed back to its inputs with files and panels that the app already has:

1. Sources, under the answer, lists the articles that the model cited.
2. The Developer panel shows the retrieved chunks that the model did not cite, with their scores. It also shows the style file that the prompt contained.
3. The changelog, in the same panel, shows when each rule was added and whether it came from a command or from the learner. `rules_meta.json` names the sessions that support a learned rule.
4. The session file keeps the IDs of the retrieved and cited chunks for every turn, and its last line says whether the learner failed.

Question 1 shows why this helps. The correct article, "Troubleshooting Issues for Accepting Payments", was the first chunk, with a score of 0.805. All three local answers ignored it and cited setup pages for single payment providers (Ziina and airpay), which scored 0.797 and 0.772. Retrieval worked and the answer model chose the wrong source, so a better index would not have fixed this answer.

A citation shows which document the model named. It does not prove that the sentence is supported by that document.

## How a learned rule forms

`check_session_end.py` runs two sessions in which the user asks for simpler and shorter answers:

| After | Pending rules | Learned rules |
|---|---|---|
| Session 1 | P1 "Use simple, plain wording and avoid technical jargon in answers." P2 "Keep answers short and concise." | none |
| Session 2 | none | L1 and L2, with the same texts |

Each learned rule can be read as one sentence, traced to the sessions behind it, and removed with "forget". The P2 rule also belongs to the kind that changed the cited source on question 2, so a correctly learned preference can still cost accuracy.

## Privacy and planted instructions

- In the app check, a message with an invented name was sent, and the app was stopped without End session. At the next start the app ended the old session, and the name was gone from the session file.
- Redaction removes more than personal data. In the same file, "Wix Payments" became `<ORGANIZATION>`. Answers must be scored before redaction.
- A planted document that gave the model an instruction was retrieved first, and the style file did not change. No memory call was made, because only the user's own message is checked for commands.

## Time and cost

| Model and step | Calls | Median seconds | Range | Total cost (US$) |
|---|---|---|---|---|
| qwen2.5:3b, answers | 39 | 32.2 | 6.9 to 122.7 | 0 |
| Claude Haiku 5.5, command check | 8 | 1.6 | 1.3 to 2.4 | 0.0008 |
| Claude Haiku 5.5, session-end learner | 7 | 1.5 | 1.3 to 3.9 | 0.0014 |
| Claude Sonnet 5.5, answers | 1 | 4.7 | one call | 0.0112 |

The numbers cover every logged call before the pilot. The single Claude answer, to question 1 with an invented name in front, cited three documents and listed the supported countries and currencies, which the reference answer also does. One answer is no basis for comparing the two models; the pilot has 18 for each condition.

## Limits of the Phase 1 numbers

- The questions and articles are a 50 and 400 item subset of WixQA. A full index would make retrieval harder.
- The style-rule test covers one small model, two rules and three questions.
- The Phase 1 answers were not scored for correctness. "Cites a correct article" compares article IDs only.
- `word_overlap` in the results file is the share of an answer's longer words that occur in the retrieved chunks. It cannot tell a true sentence from a false one, so no conclusion here uses it.

## Repeat the measurements

### Phase 1 numbers

1. Start the Ollama app.
2. Run this command in the project folder:

   ```powershell
   .venv\Scripts\python scripts\explain_results.py
   ```

NOTE: The command makes 9 local answers and no Claude calls. On the project laptop, the local answers used approximately 3 minutes.

### Pilot study

CAUTION: The `memory` and `claude` steps use the Claude API. In this pilot, they used approximately US$1.22. The script stops when the total spend of the project is more than US$4.

1. Start the Ollama app.
2. To keep the saved answers, copy the folder `results\pilot` to a different location.
3. Run these commands one at a time:

   ```powershell
   .venv\Scripts\python experiments\pilot_study.py memory
   ```

   ```powershell
   .venv\Scripts\python experiments\pilot_study.py claude
   ```

   ```powershell
   .venv\Scripts\python experiments\pilot_study.py local
   ```

   ```powershell
   .venv\Scripts\python experiments\pilot_study.py report
   ```

NOTE: The script uses the saved answers again. If you run only `report`, the script makes no model calls.
