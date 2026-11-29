# What the literature says about our failures

Written on 28 September 2026 from four literature reviews run in parallel: unanswerable
questions and abstention, checking that a claim is supported by its citation, model size and
small-model reliability, and meeting and long-conversation question answering. The question behind
all four was the same: the query-time pipeline (`query.py`, results in `RESULTS.md` and the test
run of 28 September) finds 68 percent of decision steps, but when asked about topics that were never
discussed it invents an answer 6 times out of 8, attaching a real but unrelated quote. Is that a
small-model problem, and how do others handle it?

Items the reviews could not verify against the source are marked [unverified]. Several 2026 papers
are preprints from a single group, and vendor benchmark numbers (Mem0, Zep) are disputed between
vendors, so those are treated as indications rather than facts.

## 1. The short answer

Our failures are well known, and the literature is fairly consistent that **a bigger model alone
will not fix them.** Going from 7B to the 12 to 30B class improves correct abstention by roughly 10
points, and even GPT-4o and Claude 3.5 Sonnet only abstain correctly about 60 percent of the time
when the answer is not in the text ([FaithEval, ICLR 2025](https://arxiv.org/abs/2410.03727)).
A 2025 benchmark of 20 models concluded that abstention is "unsolved" and "scaling models is of
little use" ([AbstentionBench](https://arxiv.org/html/2506.09038v1)).

What does work is pipeline design: deciding whether the evidence exists before the model answers,
checking each claim with a small trained verifier, writing statements from quotes rather than
attaching quotes to statements, and keeping ordering and supersession in code. Most of this runs
on the 8 GB laptop, which changes the order of the next steps (section 5).

## 2. Why the model invents answers

**Retrieval sets it up to fail.** Our search always returns the best 15 windows from every
meeting, even when the topic was never mentioned, so the model is always handed passages that look
relevant. The literature says this is the worst case:

- With only irrelevant passages, semantically related distractors misled GPT-3.5 22.5 percent of
  the time against 5.5 percent for unrelated ones, and Llama-2-7B 83.5 percent of the time; more
  distractors made it worse, and telling the model to ignore irrelevant information barely helped
  ([Wu et al., 2024](https://arxiv.org/abs/2404.03302)).
- On RGB's negative-rejection test, where every retrieved document is noise, 7B-class models still
  answered 55 to 70 percent or more of the time, and the authors note that retrieval makes rejection
  harder than answering without context ([RGB, AAAI 2024](https://arxiv.org/abs/2309.01431)).
- Adding retrieved context reduces abstention even in large models; one tool extraction puts
  Gemini's abstention falling from 100 to 18.6 percent once context is added [unverified figure]
  ([Sufficient Context, ICLR 2025](https://arxiv.org/abs/2411.06037)).

**Small models make things up even with the right evidence.** RAGTruth found unsupported content
in about 30 percent of 7B answers against 9 percent for GPT-4, with the evidence in the context
([RAGTruth, ACL 2024](https://arxiv.org/abs/2401.00396)).

**Small models are poor judges, which matches what we saw.** On meeting and interview summaries,
7B and 13B models used as judges were close to chance, about 50 percent balanced accuracy
([TofuEval](https://arxiv.org/html/2402.13249v1)). That explains why both our 7B judge in part A
and our 7B relevance check threw away real results. By contrast, a small *fine-tuned* checker beats
a prompted large model: a 0.77B relevance evaluator scored 84.3 percent against ChatGPT's 58 to 65
percent ([Corrective RAG](https://arxiv.org/html/2401.15884v3)).

**Prompting alone is brittle.** Telling the model it may answer "nothing found" makes it either
refuse too much or answer too much depending on wording ([Trust-Align, ICLR 2025](https://arxiv.org/abs/2409.11242)).

## 3. What bigger models do and do not buy

- **Accuracy against given text plateaus early.** On Vectara's leaderboard (updated 22 September
  2026), Gemma 3 hallucinates 6.4 percent at 4B, 4.4 percent at 12B and 7.4 percent at 27B; Qwen3
  is flat between 5 and 6 percent from 4B to 32B; Llama 3.3 70B is 4.1 percent
  ([Vectara leaderboard](https://github.com/vectara/hallucination-leaderboard)). Google's FACTS
  Grounding shows the same shape: a big jump below 4B, little change after 12B.
- **Abstention improves with size within a family, but family matters as much as size.** On
  FaithEval's unanswerable task, Gemma 2 9B (50.7 percent) beats Llama 3.1 70B (49.1 percent).
- **Reasoning models are often worse at saying "not discussed".** Reasoning fine-tuning cut
  abstention by about 24 percent on average (AbstentionBench), and gpt-oss-120b hallucinates 14.2
  percent on Vectara's test.
- **Training beats size for abstention.** NVIDIA's ChatQA added about 1,500 unanswerable examples
  to training; the 8B model then beat its 70B predecessor on answerable plus unanswerable questions
  ([ChatQA](https://arxiv.org/html/2401.10225v4)). RAFT trains with distractor-only examples and a
  verbatim-quote step ([RAFT](https://arxiv.org/abs/2403.10131)).
- **4-bit compression can hurt long inputs.** One study found losses of up to 59 percent on
  long-context tasks at 4-bit against about 0.8 percent at 8-bit
  ([Mekala et al., EMNLP 2025](https://aclanthology.org/2025.emnlp-main.479/)), while short-context
  RAG with 7 to 8B models showed little loss. Our 7B runs at 4-bit and reads 3,000 to 4,000 tokens
  per meeting, so part of our baseline may be a compression effect.
- **Fewer, better passages beat more passages.** Output quality rises and then falls as more
  passages are added, and near-miss passages do the most damage
  ([ICLR 2025](https://arxiv.org/abs/2410.05983)). We raised passages per meeting from 3 to 15
  because search missed things; the better fix is a reranker that finds the right passages, then
  hands over fewer of them.

## 4. What meeting and memory research adds

- **Keep verbatim text; add extracted facts as extra search keys.** Verbatim chunks beat extracted
  facts by 16 to 22 points on long-conversation benchmarks
  ([An, 2026 preprint](https://arxiv.org/abs/2601.00821)), and adding extracted facts as extra
  keys pointing back to the text gave +9.4 percent retrieval recall and +5.4 percent accuracy
  ([LongMemEval, ICLR 2025](https://arxiv.org/abs/2410.10813)). This matches the architecture.
- **Models find the candidate statements but are bad at deciding which one is current.** On
  conflicting facts, even GPT-4o agents reach about 60 percent single-hop and at most 7 percent
  multi-hop ([MemoryAgentBench](https://arxiv.org/abs/2507.05257)). Letting the model extract
  candidates and code pick the newest raised this to 78 to 95 percent single-hop
  ([2026 preprint](https://arxiv.org/abs/2606.01435)). So "which decision is current" belongs in
  code, as our ordering already does.
- **Decisions have a known structure.** Fernández et al. annotated AMI decisions as Issue,
  Resolution-Proposal, Resolution-Restatement and Agreement, with agreement between annotators of
  0.63 to 0.73 ([SIGdial 2008](https://aclanthology.org/W08-0125/)). "Agreed" should require an
  agreement act from someone other than the proposer, which addresses our uninformative status
  labels. Speaker names should come from transcript metadata, never from the model; LoCoMo found
  models assigning events to the wrong speaker ([LoCoMo, ACL 2024](https://arxiv.org/abs/2402.17753)).
- **AMI's own decision gold is unreliable.** Two annotation schemes on the same AMI meetings
  overlapped so little that their agreement was negative. This supports treating AMI's decision
  summaries as a floor for recall rather than the truth, and building our own gold.
- **The closest published system to our task** tracks decisions through 500 consecutive meetings
  by carrying a version chain from meeting to meeting; its errors were 54 percent extraction
  failures and 46 percent reading failures, and it degraded only about 4 points as decisions
  flipped repeatedly ([CrossMeet/EvoWiki, 2026 preprint](https://arxiv.org/abs/2608.23265)). Its
  meetings and gold are synthetic, so it will overstate real performance.
- **ASR matters less than expected for finding decisions.** Detectors of decision dialogue acts
  held up on AMI transcripts at about 27 percent word error, although extracting the exact wording
  got worse ([Bui et al., 2009](https://aclanthology.org/W09-3934.pdf)).

## 5. Recommended changes, ranked

Ranked by expected benefit against cost. "Local" means it runs on the 8 GB laptop.

| # | Change | Targets | Evidence | Where |
|---|---|---|---|---|
| 1 | **Evidence gate before the model.** Score each question and window with a local cross-encoder reranker (for example bge-reranker-v2-m3); if the best scores in the project fall below a calibrated threshold, answer "not discussed"; skip meetings below it | Invented answers | Reciprocal rank fusion discards the absolute score that says "nothing is relevant"; a model over top-k reranker scores needs under 40 labelled queries to calibrate ([2402.12997](https://arxiv.org/abs/2402.12997)) | Local |
| 2 | **Rerank, then hand over fewer passages** instead of 15 raw windows per meeting | Invented answers, noise | Distractor studies above; more passages eventually hurt | Local |
| 3 | **Quote first, statement second.** The model picks line ids and a verbatim quote; a separate call writes the statement seeing only those lines | Real quote attached to a false statement | [Attribute-first, ACL 2024](https://arxiv.org/abs/2403.17104); CoVe found models that see their own draft repeat its errors ([2309.11495](https://arxiv.org/html/2309.11495)) | Local |
| 4 | **A trained claim checker** (MiniCheck-Flan-T5, 0.8B, fine on CPU) on each statement against its cited lines plus neighbouring turns, as a score with a calibrated threshold; the cross-encoder separately scores whether the event is about the question | Unsupported and off-topic events | MiniCheck scores about 77 percent balanced accuracy on meeting-transcript data, near GPT-4, at far lower cost ([LLM-AggreFact](https://llm-aggrefact.github.io/)) | Local |
| 5 | **Repair instead of drop.** When a check fails, move the citation to the best-supporting lines, or rewrite the statement from its quote | Recall lost to checks | [RARR](https://arxiv.org/abs/2210.08726); our own word-overlap check lost more correct events than wrong ones | Local |
| 6 | **Status and supersession in code.** The model outputs candidate events with a coarse type; code derives proposed, agreed and changed from order and from agreement by another speaker; speakers come from metadata | Uninformative status labels, false "reversed" claims | Fernández scheme; MemoryAgentBench; 2606.01435 | Local |
| 7 | **Test 8-bit against 4-bit** for the same model | Possible compression loss | Mekala et al. | Local for 7B |
| 8 | **Bigger models,** non-reasoning: Gemma 3 12B and 27B, Qwen3 14B and 32B with thinking off, Llama 3.3 70B, with the improved pipeline | Remaining misses and invented answers | Expect about 10 points on abstention, little on grounding past 12B | Rented GPU |
| 9 | **Fine-tune for abstention** (RAFT or ChatQA style, about 1,500 examples with only distractors and an empty target) | Invented answers | ChatQA 8B beat 70B after this | Last; needs more GPU than the laptop for 7B |

## 6. Evaluation changes

- **More negatives.** Eight never-discussed questions cannot show a difference between 6 of 8 and
  3 of 8. Negatives can be made for free by asking one AMI team's questions against a different
  team's meetings, since those topics are then truly absent, plus false-premise variants in the
  style of LongMemEval. Aim for at least 40 negatives and 40 positives on dev.
- **Choose thresholds on a stated trade-off.** Sweep each threshold and plot gold-step recall
  against the rate of invented answers, then pick the point by a rule stated in advance (for
  example, at most 1 invented answer in 8 at the highest recall). Tune with whole meetings or
  projects held out, never individual events, because events from one meeting are correlated.
- **Report the parts separately:** retrieval recall against gold lines, event precision and recall,
  trace completeness and order, and abstention on negatives. Use a model judge only for wording,
  and spot-check it by hand.
- **Build better gold** for 3 to 5 AMI series by hand, as event lists with line ids, treating AMI's
  decision summaries as a floor.

## 7. What this changes in the plan

The earlier plan was to rent a GPU next and test bigger models. The literature says most of the
gain should come from changes 1 to 7, which all run on the laptop, and that a bigger model tested
with the current pipeline would mostly measure the pipeline's weaknesses. So the better order is:
make changes 1 to 7 and the evaluation changes locally on dev, run test once, and then rent a GPU
to test model size with the improved pipeline, where the result will say something about the model
rather than the pipeline.

## 8. Second round, 29 September: exact lines and agreement

Two narrower reviews after the r6, r7 and r8 attempts (RESULTS.md) showed the remaining errors
come from citing the line next to the right one and from a loose agreement check. Numbers were
checked against the papers where marked; the rest is [unverified].

**Choosing the exact line.**

- Selecting numbered line ids beats generating a quote. LongCite's fine step numbers every sentence
  in the cited chunk and has the model output span ids; LongCite-8B reaches citation F1 72.0
  against 65.6 for GPT-4o, judged by GPT-4o ([LongCite](https://arxiv.org/abs/2409.02897)). A June
  2026 meeting paper turned timestamp generation into selection among candidates and raised
  Recall@5 from 31.9 to 50.0 percent with Mistral-7B ([2606.20890](https://arxiv.org/abs/2606.20890)).
- A small scorer can pick the line after the fact. MiniCheck-FT5 (770M) scores 74.7 balanced
  accuracy on LLM-AggreFact against 75.3 for GPT-4 ([MiniCheck](https://arxiv.org/abs/2404.10774)),
  but even strong checkers miss fine-grained differences ([AttributionBench](https://arxiv.org/abs/2402.15089)),
  so a checker should be combined with rules such as skipping backchannels.
- SelfCite and ContextCite score lines by deleting them and watching the model's own probability
  of the statement; the most faithful signal, but it needs log-probabilities that Ollama's chat API
  does not give, and 10 to 32 extra passes per event.
- Speaker errors are a known small-model weakness: Llama-3.1-8B matched utterances to speakers
  57.9 percent of the time on M3-SLU, which includes AMI ([2510.19358](https://arxiv.org/html/2510.19358v1)).
  Taking the speaker from the cited line in code is right; our remaining speaker errors are
  citation errors.
- ExplainMeetSum annotates which transcript sentences support QMSum summary sentences, including
  AMI product meetings ([ExplainMeetSum](https://github.com/hkim-etri/ExplainMeetSum)). It is the
  nearest ready-made gold for tuning a line selector.

**Detecting agreement.**

- AMI's manual annotations, which we already have, link each reply to the utterance it answers and
  type it positive, negative, partial or uncertain; backchannels are tagged as a dialogue act and
  deliberately not linked. 139 of 171 meetings have them, including all 32 of our dev and test
  meetings. This is ready-made gold for an agreement detector.
- Backchannels are the known trap. Galley et al. excluded them from agreement because listeners use
  them "to indicate they are following along, while not necessarily indicating agreement"; with
  backchannel as its own class they reach 84.1 percent on four classes against a 58.1 percent
  majority baseline, mostly from word features ([Galley 2004](https://aclanthology.org/P04-1085.pdf)).
  Picking the most recent other speaker's substantive turn as the thing being answered was right
  79.8 percent of the time.
- Rejections are hard and signalled by "yeah, but", a turn-initial "well" and longer replies.
  Classifying a reply against the proposal it answers on AMI reached rejection F1 59.8
  ([Schlöder and Fernández 2014](https://aclanthology.org/W14-4321.pdf)).
- Decision-detection work on AMI gets only 0.39 F1 on the Agreement class (Fernández 2008) and does
  not link agreement to a specific proposal. No LLM-era work evaluates agreement on AMI or ICSI.
- Small taggers: RoBERTa reaches about 91 percent on MRDA's five dialogue-act classes, which include
  backchannel ([2109.05056](https://arxiv.org/abs/2109.05056)); no public tagger trained on AMI
  was found.
