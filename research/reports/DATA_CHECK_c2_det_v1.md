# Deterministic training lines `vyvy_c2_det_v1` – independent reading

Date: 04.12.2026. Generator: `tools/build_c2_deterministic.py` (version 1). File: `data/train/vyvy_c2_det_v1.jsonl`, sidecar `data/train/vyvy_c2_det_v1.json`.

## Label sources, kept apart

| Source | Meaning | In this file |
|---|---|---|
| gold | written by a person for a holdout or benchmark; never trained on | none |
| deterministic | composed from a frame and slot values; the label follows from the construction | every line |
| teacher | a model's label, kept where a second blind pass agrees (`training/synthesize.py`) | none (other files) |

A disagreement between a teacher and a deterministic or gold label is a disagreement, not proof that the teacher is wrong. The figure is read from T-302.

## What the file contains

15 intents that had 0 to 24 distinct lines (appointments_search, tasks_search, emails_search, email_thread_summary, reschedule_task, delete_task, complete_task,
write_email, draft_reply, start_timer, stop_timer, create_project, create_goal, complete_goal, help_lookup), 80 to 90 lines each, plus 160 lines `unknown` as
contrast built from the same words (sending, paying, deleting goals, prioritising, checking conflicts, other people's calendars, tasks and mail, general how-to
questions without a software context). Per intent 12 to 22 frames (unknown 16), filled from pools of invented persons, companies, task titles, topics, goals and projects; 12 per
cent of each intent's lines are corrections ("Löschen – nee, doch abhaken") or negations ("nicht löschen, sondern abhaken") whose label is what the speaker ends
up asking for; part of the frames are Bavarian/Austrian or Swiss wording. 10 per cent lower case, 10 per cent without final punctuation, 10 per cent with a typo
in a part of the sentence that carries no slot.

Limits that are real: 12 to 22 frames per intent are far fewer than the teacher synthesis writes, so the wording is narrower. The file closes the count and anchors
the labels; it does not replace the teacher's variety. No photo of a conversation, no long emails, no mixed requests.

## Second blind reading of the committed file (generator version 2)

Version 2 adds 20 situation lead-ins and 8 tails to the frames (no time words, no intent words) and a diversity table in the sidecar. A new reader (no other file, no labels)
read 200 sentences DRAWN FROM THE COMMITTED FILE:

| Measure | Result |
|---|---|
| intent agreement | 199 of 200 (99.5 %) |
| entity (63 lines with an entity) | 63 of 63 |
| content (117 lines with content, case-insensitive) | 106 of 117; the differences are the reader writing a longer or shorter span |
| timeframe | 193 of 200; all 7 differences are `unknown` lines about other people's calendars or payments that name a time word: the convention of the existing data is timeframe null for `unknown` |
| the one intent difference | "Wie starte ich meinen Drucker neu?" (label unknown: IT trouble, as in `data/train/unknown_negatives.txt`; the reader said web_search with low confidence) |

Honest correction to the first reading below: its sample was drawn with `--sample ... --seed 11`, which at that time ALSO rebuilt the file with seed 11. It therefore read lines of the
same generator and the same frames, not the committed lines. Since this version `--sample` draws from the committed file. The 97.5 % describes the generator's frames; the 99.5 % describes the committed file.

Diversity (sidecar `diversity`): 21 to 44 distinct skeletons per intent (the sentence with slots, lead-in and tail removed), the commonest skeleton at most 10 per cent of an intent's lines,
520 to 720 distinct word trigrams per 100 lines. That is the real variety: tens of structures per intent, not hundreds.

## Independent reading (blind), first reading (generator version 1)

A reader who got the intent definitions (`runner/bench.py` INTENT_HELP) and 160 randomly drawn sentences without labels, and no other file, labelled them.

| Measure | Result |
|---|---|
| intent agreement | 156 of 160 (97.5 %) |
| timeframe agreement | 156 of 160 |
| entity (case-insensitive, 50 lines with an entity) | all differences were encoding damage in the transfer of the reader's answer or the reader marking an entity where the label has none (unknown rows, company inside a task title) |
| flagged by the reader as ungrammatical | 6 (help_lookup frames with an infinitive after "wo man", "Möglichkeit, …", "wie geht …") |

The four intent disagreements:

| Sentence type | Label | Reader | Decision |
|---|---|---|---|
| "Lies mir die Mails von Frau X an die Geschäftsführung vor" (2 lines) | unknown | emails_search | ambiguous: frame removed |
| "Hak die Aufgabe von Frau X ab" | unknown | complete_task | ambiguous (a task about her or her task): frame removed |
| "Mach aus heute morgen: Aufgabe …" | reschedule_task | create_task | badly formed: frame removed |

Also changed after the reading: the six ungrammatical help frames were rewritten, "Ich ziele darauf: …" removed, subject persons put in the nominative where the
sentence needs it, a content value that was not a verbatim word of its sentence ("Rechnung" in "Rechnungsmail") corrected.

The regenerated file was not read a second time; the 97.5 % describes the file before these corrections, which only remove or rewrite frames.

## Filter

Every sentence passes the filter of `tools/build_unknown_hard.py` (similarity below 0.8 to every question of the contract 1 holdouts, the training data already there,
and the unknown boundary at 0.85) and, added here, the same comparison against the contract 2 development, reserve, decision and shadow sets (the lock of
`tools/check_holdout_leak.py` does not list them). The filter dropped 52 candidate sentences as within 0.8 of one of the 5298 questions compared; their sets were not read to write frames, the comparison runs inside the generator. No sentence of any of them was read to write a frame. The semantic check against the sealed sets runs in the Data
check and Sealed check workflows; a hit names the training line, which is then dropped.

## Not claimed

That a model trained on this file reaches any figure. That the frames cover how people really write. That the slot values (entity, content) follow the convention of
the teacher lines: the dev sets label the intent only, so slots are this file's own convention and are written in the sidecar.
