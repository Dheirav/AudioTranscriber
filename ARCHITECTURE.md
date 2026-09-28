# Meeting memory: architecture

Written on 28 September 2026 from a five-member review council (retrieval, security, summaries,
infrastructure, and a skeptic), each working from `MEETING_ASSISTANT_SCOPE.md`, the decision
trace experiment in `experiments/decision_trace/RESULTS.md`, and the architecture as the founder
confirmed it. Where the council disagreed, both positions and a recommendation are given in
section 9. Figures marked [estimate] are arithmetic, not measurements.

## 1. The architecture in one paragraph

Meetings are captured on devices inside the company and sent to a server the company owns. The
server transcribes them, discards the audio, and stores the full transcript together with a
structured ledger of what the meeting contained and a summary suited to the type of meeting.
Nothing is traced at this stage. Later, anyone can ask a question such as "how did we decide on
the power source?", and a separate, larger query model searches every meeting that person is
allowed to see, reads the relevant passages in date order, and builds a trace in which every step
quotes the transcript line it rests on. Access control is applied to the search itself, so the
model never reads anything the person could not open.

## 2. What the council agreed on

These points had no dissent, and they shape everything below.

1. **Keep the full transcript, and treat the summary as a view of it.** The experiment showed a
   small model misses most decisions, so a summary cannot be the memory. The transcript is the
   evidence; summaries and ledgers are navigation and drafts.
2. **A 7B model is not enough to build traces.** Every reviewer put the floor for the query model
   at roughly the 30B class, and none of them treats that as proven. Measuring it is the first
   job (section 10).
3. **Postgres is the only store.** Transcripts, the ledger, keyword search, vector search and the
   job queue all live in one Postgres database with pgvector. The deciding argument is security:
   the access filter must run in the same query as the search, and a separate vector database
   would need permissions copied into it, where any lag becomes a leak.
4. **Access control filters the search, never the answer.** Filtering after the model has read
   something cannot undo the reading.
5. **Order and citations are checked by code, not by the model.** The trace is ordered by
   timestamp in code. Every citation must exist, must be in the user's access set, and must match
   the quoted words; anything that fails is dropped, not repaired.
6. **Nothing the model says is trusted without a quote next to it.** Traces show the verbatim
   line and time for every step so a person can judge it.

## 3. Record time

### Capture

For the first version, one capture source per meeting: the organiser's laptop agent (the repo
already captures on Linux and Windows), or an uploaded recording made in-house. Multi-device
fusion, room arrays and screen capture wait until the core is proven, because bleed handling and
clock drift are research problems (scope section 9).

Audio goes from the agent to the server over a mutually authenticated gRPC stream, and is held
only in memory until it is transcribed. It must never reach disk, which rules out durable message
brokers for audio and means swap and crash dumps have to be disabled or encrypted on the
transcription hosts. This needs an explicit test, because it fails silently.

### Transcription

faster-whisper, as measured in `benchmarks/RESULTS.md`, with speakers named by the organiser
after the meeting when there is one mixed channel. Parakeet or Nemotron are the scale-up options
[estimate: one server GPU handles tens of concurrent meetings with batching]. Speaker separation
on mixed audio, not transcription, is the real capacity limit.

### The evidence ledger

One cited extraction pass per meeting produces a ledger rather than a summary. Each item is
structured and cites the utterance ids it rests on: items reviewed (drawing numbers, revisions),
issues, candidate decisions, actions with owners and due dates, open questions and identifiers.

From that one ledger, three things are rendered:

| View | Purpose | Tuned for |
|---|---|---|
| Recall summary | Helping people remember, being present instead of taking notes | Precision: a wrong fact contaminates memory |
| Index keys | Helping the query model find the right passages | Recall: a wrong key only wastes a search slot |
| Draft minutes | The formal record, after a person approves it | Recall: an approver can delete a wrong item but cannot add a missing one |

One summary cannot serve all three, because recall and precision pull in opposite directions,
while one ledger can, with different acceptance thresholds per view.

### Adapting to the meeting type

The type comes from, in order of trust: the organiser's choice, the recurring series it belongs
to, the participants (an external domain suggests a supplier call), and only then a classifier
over the first minutes. The classifier proposes and never silently decides. Each type is a
template: a design review has items reviewed, issues with disposition, decisions and actions; a
change board has the change id, disposition and conditions; a supplier call has commitments by
each side and flags when technical data was discussed. Every field accepts "none found", because
forcing a field invites invention, and fields the model cannot tell apart (the experiment's
"agreed / tentative / proposed", 90 percent "agreed") are dropped in favour of showing the quote.

### Checks before anything is stored

Citations must exist. Every identifier, number and date in a summary sentence must appear inside
its cited span, which is cheap and matters most for part numbers. A short-context check then
looks only at the cited lines and asks whether the group actually settled this, aimed at the 14
in 20 non-decisions the experiment found.

### Lifecycle

Ledgers and summaries are derived and versioned by transcript version, template, model and
prompt. A rerun with a better model creates new drafts beside the old ones and shows a diff; it
never silently replaces something people have already read. Approved minutes are signed and
frozen. Human edits are stored as diffs, which is also the best evaluation data available.

## 4. Storage and indexing

- **Storage unit:** the speaker turn, with its timestamps. That is what a citation points at.
- **Retrieval unit:** overlapping windows of about 6 to 12 turns (roughly a minute), each with a
  short header of date, project, meeting type, participants and topic, so the search knows the
  context. Anthropic reported this kind of contextual header cut retrieval failures by about half
  on documents ([Anthropic, Sep 2024](https://www.anthropic.com/engineering/contextual-retrieval));
  it is untested on meeting transcripts.
- **Coarser layers:** topic segments with a title each, and one summary per meeting, used to pick
  meetings before searching inside them.
- **Search:** keyword (BM25) and meaning-based (embeddings) together, fused, then reranked. Keyword
  search matters more than usual here, because part numbers and drawing revisions are exactly what
  embeddings get wrong.
- **Embeddings are content.** Published work recovered 92 percent of short texts exactly from
  their embeddings ([Morris et al., 2023](https://arxiv.org/abs/2310.06816)), so an embedding is
  deleted when its text is, and carries the same classification.
- **Scale** [estimate]: a site of 2,000 people produces about 16 million searchable windows a
  year, within pgvector's range if partitioned by year or programme. Filtered search needs
  pgvector 0.8 or later, because earlier versions filtered after the index scan and returned far
  too few results.

## 5. Access control

**Two independent layers, where a "no" from either wins.**

- **A mandatory label layer:** every meeting and segment carries a classification, an export
  jurisdiction (ITAR, EAR, SCOMET or none) and a programme; every user carries nationality,
  clearance and authorisations. This is compiled into every search as a hard filter, so a mistake
  in sharing can never release export-controlled material.
- **A relationship layer:** programme, project, meeting, attendee, owner and group membership, in
  a Zanzibar-style engine such as SpiceDB or OpenFGA, both self-hostable. Per-person exclusions are
  explicit denials.

The meeting is the unit people administer, and the segment is the unit that is enforced. Anything
derived (a summary, an embedding, a cached trace) takes the most restrictive label of its sources.
Traces are bound to the person who asked, and if shared, every citation is re-checked for the
recipient. The most sensitive programmes get physically separate partitions, so the filter is
structure rather than a condition that could be mis-written.

**Two risks have no complete fix.** A trace can combine meetings that are each allowed into a
whole that should be classified higher; the practical answer is to flag and log traces that cross
programmes. And anything said in a meeting is untrusted input: someone can deliberately say
things to steer future traces, and published attacks succeed 90 to 99 percent of the time with
five planted passages ([PoisonedRAG, USENIX 2025](https://www.usenix.org/conference/usenixsecurity25/presentation/zou-poisonedrag)).
The defence is that the query model has no tools, no network and no links or images in its
output, and that every step shows its verbatim quote to a human reader.

## 6. Query time: building a trace

A bounded loop of three or four rounds, run as a background job with visible progress rather than
a chat reply [estimate: 30 to 90 seconds per trace with a 30B-class model on one GPU].

1. **Plan.** Work out the subject, the scope (project, dates) and the kind of question, and pick
   candidate meetings from summaries and metadata.
2. **Retrieve.** Search with the access filter, rerank, and take the best passages *per meeting*
   rather than overall, so the early meetings are not crowded out by the later, denser ones.
3. **Read one meeting at a time, in date order,** producing structured events (proposed, objected,
   agreed, changed, reversed, deferred), each with speaker, quote and utterance ids.
4. **Expand.** Take new terms from what was found (an early meeting may say "kinetic" where a late
   one says "power source") and search again for the gaps.
5. **Compose** in timestamp order, in code.
6. **Verify.** Every cited line must exist, be accessible, and match the quote; the speaker must
   match. Failures are dropped. A narrow check on each event can downgrade "agreed" to "proposed"
   but never upgrade it.
7. **Show contradictions as pairs.** "Reversed" is claimed only when a later line refers back to
   the earlier choice; otherwise the trace says a later meeting chose differently, without claiming
   a reversal. The experiment's reversal claims were wrong 4 times in 10.
8. **Say when nothing was found,** listing the meetings searched, without revealing that
   restricted meetings exist.

**Approved items first.** Traces draw on approved ledger items and minutes first, and show raw
transcript findings clearly labelled "unreviewed". This is the skeptic's main point, and it is
adopted: without it, people would read an unchecked trace as fact.

**No knowledge graph in the first version.** Research finds graph retrieval helps temporal
questions ([arXiv 2502.11371](https://arxiv.org/html/2502.11371v3)), but building the graph needs
the model to link decisions, and at 7B those links were wrong a third of the time. A graph built
from wrong links hardens the errors into structure. It is worth revisiting only if the evaluation
shows ordering errors that retrieval cannot fix.

**Long context is not a substitute.** Feeding a whole project into one long prompt made open
models much worse at finding answers ([LongMemEval, ICLR 2025](https://arxiv.org/abs/2410.10813)),
so retrieval followed by a focused read is the right shape.

### What the experiments have shown so far

Measured on 28 September 2026 on the AMI meeting corpus with a 7B reader on the development
laptop (details in `experiments/decision_trace/RESULTS.md` and `LITERATURE.md`). These change the
design above in four places.

1. **An evidence gate comes before the reader, and it must be a trained cross-encoder.** Without
   one, the reader invented an answer for 42 of 48 questions about topics never discussed, each
   with a real but unrelated quote attached. Embedding similarity could not separate real from
   never-discussed questions well enough, and the reader's own yes/no judgement discarded real
   events. A cross-encoder reranker (bge-reranker-v2-m3, about 1.1 GB of GPU memory) separated them
   almost perfectly, and with its threshold chosen on development data it cut invented answers to 2
   of 48 on held-out questions with no loss of recall: 70 percent of steps found, 10 of 21 traces
   complete. Step 8 above ("say when nothing was found") is therefore enforced by the gate, before
   the reader sees anything, not by asking the reader.
2. **Code locates quotes, it does not trust the model's line numbers.** The reader's quotes are
   usually verbatim while its line references are often off by a line or two; finding the quote in
   the transcript and citing where it actually is recovered most events a strict check had
   discarded.
3. **A third of reported events are not supported by their own evidence.** Hand-labelling 76
   events found 25 whose statement did not follow from the cited lines, mostly "the team agreed"
   where one person had only proposed it, plus wrong speakers and wrong details. This confirms the
   verify step is needed. A small trained claim checker (MiniCheck) is the next thing to measure;
   the smaller HHEM checker could not be loaded with the current software.
4. **The reader is not reproducible run to run,** even at temperature 0 with a fixed seed, and the
   same configuration scored 0.62 and 0.69 on the same questions. Evaluations must report the mean
   and spread of several runs, and an audit that replays a trace cannot expect identical wording,
   only the same cited evidence, which is one more reason citations are the unit of trust.

## 7. Retention

**Promote or expire.** The durable record is the approved decision or minutes plus the transcript
excerpts they cite; raw transcripts expire after a period the customer's lawyers set, unless
promoted or under legal hold. Other defaults proposed by the council:

- recording is opt-in per meeting series, not company-wide by default;
- HR, legal, board and export-controlled meetings are excluded by default, as are meetings with
  external participants until a consent flow exists;
- participants can redact their own lines for a short period after the meeting, and an "off the
  record" pause leaves nothing behind;
- deletion cascades through a ledger (transcript, windows, embeddings, keyword index, summaries,
  cached traces), with approved minutes anonymised rather than deleted, and backups handled by
  per-meeting encryption keys that are destroyed on deletion.

This was the one point of conflict with keeping every transcript indefinitely; section 9 records how it was settled.

## 8. Infrastructure

- **Services:** ingest gateway, transcription workers, ledger and summary workers, indexer, query
  service, policy service, admin interface, audit log. Work after transcription runs through a
  Postgres job queue, which is one fewer system to operate in an air gap.
- **GPU scheduling:** live transcription first, then interactive queries, then summaries after
  meetings, then reindexing at night. On a small GPU pool, fixed partitioning beats a clever
  scheduler.
- **Model serving:** vLLM for the summariser and query model (continuous batching, structured JSON
  output); Ollama stays a development tool.
- **Model origin:** a defence-adjacent security team may reject Chinese-origin weights such as
  Qwen, so alternatives (Gemma, Mistral, Nemotron, Indian models) should be qualified early.
- **Encryption:** per-meeting data keys wrapped by a key the customer holds in their own HSM, so
  the database administrator sees ciphertext and deletion can destroy keys.
- **Audit:** every query logged without content (user, time, policy version, what was retrieved and
  cited, hashes), kept at least 180 days for CERT-In, hash-chained and forwarded to the customer's
  security monitoring. The question text itself is sensitive, so only its hash goes in the
  general log.
- **Delivery:** one signed offline bundle containing containers, model weights, an SBOM and model
  hashes; updates imported from media; rollback rehearsed.

Rough hardware [estimate, India prices before GST, which are rising quickly]:

| | Setup | Cost |
|---|---|---|
| Pilot, about 20 people | one workstation with a 96 GB RTX PRO 6000, or a 32 GB RTX 5090 | Rs 8 to 25 lakh |
| Department, about 300 | one server with two data-centre GPUs, plus a small standby node | Rs 45 to 70 lakh |
| Site, about 2,000 | separate transcription and model nodes, database high availability | Rs 1.5 to 3 crore |

## 9. Where the council disagreed

| Question | One side | Other side | Recommendation |
|---|---|---|---|
| Nationality and classification access control in version 1 | Security: must-have, because a single sharing mistake can release ITAR data | Skeptic: too much for an 8-week pilot | Keep export-controlled programmes out of the pilot by policy, but build the label field and the mandatory filter hook from day one so nothing has to be redesigned. Full attribute rules come before any controlled programme is onboarded. |
| Deployment platform | Infrastructure: lightweight Kubernetes (k3s) from day one, delivered as one offline bundle, to avoid supporting two platforms | Skeptic: the support burden already exceeds a solo founder | **Decided (28 Sep 2026): Docker Compose for the pilot, k3s for department and site installs.** The containers are identical in both; only the orchestration differs, and the pilot runs on Compose alone, which limits the two-platform support cost the infrastructure review warned about. |
| Keeping full transcripts | Founder: store everything so any question can be traced | Skeptic and security: every transcript is discoverable and, in aerospace, controlled data | **Decided (28 Sep 2026): retention is configurable, defaulting to promote-or-expire.** Raw transcripts expire after a period the customer sets unless their decisions are approved or a legal hold applies, and the customer's lawyers can lengthen it. A long retention strengthens tracing and weakens the legal position at the same time, so the choice stays with the customer. |
| Traces without approval | Architecture: traces built on request | Skeptic: that removes the approval step the experiment depended on | Adopted: traces prefer approved items, label everything else "unreviewed", and show a quote for every step. |

## 10. What to do first

The skeptic's point that the larger query model is the load-bearing, untested assumption was not
disputed by anyone. So the order is:

1. **Measure a larger model on AMI before anything else.** Build about 40 gold traces from the
   AMI test series by grouping gold decisions by topic across meetings a to d, phrase the
   questions in late-meeting vocabulary so early recall is really tested, add "not found"
   questions, and score step recall, order, and citation validity mechanically by overlap with the
   gold lines, so no unreliable judge is needed. Run it at 7B (the baseline), about 30B and about
   70B. This needs more GPU memory than the 8 GB laptop has; since AMI is public, a rented GPU is
   acceptable for this step.
2. **Check demand cheaply, in parallel.** Ask the design partner to name five decisions from the
   last year they had to reconstruct and what that cost. If they cannot name any, that is the
   answer. Confirm in writing whether microphones are allowed in design-review rooms, and what
   replaces Teams; if it is Mattermost, check whether its AI search already covers call
   transcripts.
3. **Only then build the pilot:** one team of 8 to 15 engineers, one non-controlled programme, one
   meeting type, 20 to 40 meetings over 6 to 8 weeks. Organiser-laptop capture, transcription,
   ledger with approval, cited recall summaries, and trace queries over approved items first.

## 11. How to decide whether to continue

**Measure:** the share of eligible meetings actually recorded and how often people pause; recall
and precision against the team's own minutes; minutes spent approving compared with writing
minutes by hand; trace correctness on 20 real questions graded by someone who was in the room;
queries per person per week in the second half; a short before-and-after survey on whether people
speak as freely; and whether a budget holder commits money.

**Stop if:** microphones are refused and there is no other capture; fewer than half of eligible
meetings are recorded by week 4; traces are below about 70 percent correct even with the larger
model; approving drafts takes longer than writing minutes; usage is under one query per person per
week by week 6; the partner finds Mattermost or Copilot sufficient; or no money is committed.

**What would make this a strong go:** a larger on-prem model reaching recall of at least 0.7,
real precision of at least 0.8 and reversal claims at least 90 percent correct on AMI; written
security approval for microphones; costed examples of lost decision rationale; and a second and
third aerospace buyer who did not come through the same referral.

## 12. Risks the council ranked highest

1. **The larger model does not close the gap.** Everything depends on it and it is unmeasured.
2. **People speak differently when recorded,** and the real deciding moves to the corridor. A
   vendor survey claims 84 percent change what they say (method unpublished).
3. **Export-controlled release through an access-control mistake,** which is why the mandatory
   layer is separate from sharing.
4. **Silent omission.** A trace missing its first step looks complete and is wrong; coverage maps
   and "unreviewed" labels are the partial defence.
5. **Planted statements** steering future traces.
6. **Incomplete deletion** through leftover embeddings, stale summaries or backups.
7. **Support burden** of an air-gapped, security-heavy install for a very small team.
8. **Competition** from Mattermost's and Nextcloud's own AI features if the partner adopts either.

## 13. Not verified by the council

Mattermost Agents' coverage of call transcripts; microphone rules in India's 2025 defence
security manual; the 84 percent survey figure; the OmniCSEval and S3 results on model size;
latency and throughput figures marked as estimates; GPU prices beyond September 2026 quotes;
whether GeForce licensing forbids data-centre use; and every retention number, which is a proposal
for the customer's counsel, not a sourced figure.
