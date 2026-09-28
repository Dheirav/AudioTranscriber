# Self-hosted meeting assistant: scope of the product

Researched on 27 September 2026, in two rounds: the first on the general idea, the second
(section 9) on the enterprise design that came out of later discussion. Every factual claim has a source linked next to it. Where
something rests on a single vendor or secondary source it is marked **[unverified]**, and where
two sources disagreed I checked it myself and say which one held up.

## 1. The short answer

The idea is sound, but the base version as described already exists, so the scope has to be
narrower and deeper than "a local meeting summariser".

A local recorder that transcribes and summarises with a local model is now a crowded, mostly
free category. Meetily (a Bengaluru team, MIT licence, about 31K GitHub stars) and Anarlog
(formerly Hyprnote, about 9K stars) both do it. What nobody credibly ships yet is the
combination of four things: self-hosted on a company's own servers, independent of the
meeting platform, with real speaker separation, and with a queryable record of how decisions
changed across meetings. The cloud tools have cross-meeting search but no on-prem option. The
open-source tools are single-user and their free editions have neither speaker separation nor
cross-meeting chat. The platform tools (Copilot, Zoom, Gemini) only work inside their own
platform.

So the product worth building is not the summariser. It is **the decision record, running on
infrastructure the customer controls, with the governance features (consent, retention,
legal hold, audit) that regulated buyers need**. The summariser is the input to that, not the
product.

Three things from the research change the design more than anything else:

1. **The meeting platforms are closing the door on bots.** Zoom, Google Meet and Microsoft
   Teams all tightened bot access during 2026. That pushes the product towards on-device
   capture as the default, with bots as an optional extra.
2. **Local capture is not automatically legally safe.** Granola, a bot-free local-capture
   notetaker, was sued in July 2026 on the same wiretap theory as Otter. Self-hosting removes
   the "vendor keeps and trains on your data" problem, but it does not remove the duty to tell
   everyone in the meeting that they are being recorded.
3. **Decision tracing is the hardest part technically.** The failure modes that published work
   finds in AI meeting assistants (overstating how final a decision was, attributing a remark
   to the wrong person, getting the order of events wrong) are exactly the things a decision
   trace has to get right.

Later discussion (section 8) changed the deployment picture. "Local" means local to the
enterprise: a server inside the company linked to thin agents on employees' devices and in
meeting rooms. When each participant's own device captures their microphone, the server gets one
channel per person, named by login, which largely removes the speaker-separation and voiceprint
problems for internal meetings. The first lead is an aeronautical engineering company that wants
to reduce its dependence on Teams and keep transcripts from being processed outside the
organisation, which this design supports.

A second round of research on that design (section 9) sharpened the position in three ways:

1. **The real competitors are the self-hosted suites, not the cloud tools.** Mattermost and
   Nextcloud already transcribe and summarise calls on-prem, one meeting at a time. So the
   product should not sell per-meeting summaries. It should sell what they lack: capture across
   platforms during and after the move off Teams, no audio at rest, consent controls, and the
   decision trace across meetings, ideally able to run alongside those suites too.
2. **For aerospace, the product should feed the formal record, not replace it.** A transcript
   only counts once an engineer approves it as minutes, and the natural home for decisions is
   the PLM system the company already runs. Drafting change requests and review actions into PLM,
   linked back to the discussion, fits how AS9100 auditors actually check records.
3. **Export control and defence security add hard requirements.** Access has to depend on each
   user's nationality and authorisation, all AI processing has to stay on-prem, retention needs
   separate clocks for content, records and logs, and vendor support must never become access to
   the data.

## 2. What the product actually is

It helps to split the idea into four layers, because each one has a different state of the
art and a different risk.

| Layer | What it does | State today |
|---|---|---|
| Capture | Get the audio, either by a bot joining the call or by recording on the device | Getting harder because of platform restrictions |
| Speech | Transcribe, and separate who said what | Transcription is solved for clean English; speaker separation on mixed audio is not |
| Understanding | Summaries, decisions, action items, owners | Works, but local models make grounding errors |
| Memory | A store that can answer "how did we get to decision X" across meetings | Mostly marketing so far; nobody publishes accuracy for it |

This repo already covers the first two layers at a basic level. It has local capture on Linux
(PulseAudio monitor) and Windows (Stereo Mix), a working transcription pipeline, and a measured
baseline: 3.1% WER for `small` and 2.4% for `large-v3` on LibriSpeech test-clean
(`benchmarks/RESULTS.md`). That baseline is clean read speech, though. Real meetings with
crosstalk, far microphones and accents will be considerably worse, so it is a floor and not an
expectation.

## 3. The market

### How big

The published market-size figures are not usable. Every "AI meeting assistant market" figure
comes from syndicated press-release research, and the 2035 forecasts range from about $6B to
over $72B, a tenfold spread, while all of them start from roughly the same $3.5B base
([Market.us](https://market.us/report/ai-meeting-assistant-market/),
[Market Research Future](https://www.marketresearchfuture.com/reports/ai-meeting-assistants-market-12218),
[Precedence Research](https://www.precedenceresearch.com/ai-in-meeting-assistants-market)).
None of it is from Gartner, IDC or Forrester.

What the vendors themselves disclose is a better guide. The market is real and in the low
billions today:

- Otter passed $100M ARR in 2025 ([Business Wire, Dec 2025](https://www.businesswire.com/news/home/20251222704206/en/Otter.ai-Caps-Transformational-2025-with-$100M-ARR-Milestone-Industry-first-AI-Meeting-Agents-and-Global-Enterprise-Expansion)).
- Fireflies reached a $1B valuation through a tender offer, claims 20M users, and gets 10 to
  15 percent of its revenue from India ([Inc42, Jul 2025](https://inc42.com/features/fireflies-ai-unicorn-india-strategy-acquisition-enterprises/)).
- Granola raised $125M at a $1.5B valuation in March 2026, explicitly to move from notetaker to
  "enterprise AI app" ([TechCrunch](https://techcrunch.com/2026/03/25/granola-raises-125m-hits-1-5b-valuation-as-it-expands-from-meeting-notetaker-to-enterprise-ai-app/)).
- Glean, which sells search across company knowledge, reached $300M ARR in May 2026
  ([TechCrunch](https://techcrunch.com/2026/05/28/gleans-top-line-crosses-300m-as-ai-budget-cutting-becomes-its-major-selling-point/)).

### Which way it is moving

Two trends stand out, and they pull in different directions for you.

The money is moving from "transcribe my meeting" towards "company memory". Otter now calls
itself a corporate knowledge base, Granola sells chat across shared folders, and Glean's growth
shows people pay for recall across a company. That supports the decision-trace idea.

At the same time the category is consolidating. Superhuman bought Fathom on 14 September 2026
([reworked.co](https://www.reworked.co/collaboration-productivity/superhuman-buys-ai-notetaker-fathom-to-bring-meeting-insights-into-work/)),
Meta bought Limitless in December 2025, and the platforms bundle notes for free. The prevailing
read is that a notetaker is becoming a feature of bigger assistants rather than a product on its
own. This means a standalone summariser has no defensible position, whereas a self-hosted
decision record for regulated buyers might.

### Demand for self-hosting

The evidence that buyers want on-prem is real but thinner than vendor blogs claim.

The strong evidence is legal and institutional. Otter is facing a consolidated class action in
which the judge let the wiretap and biometric claims proceed on 13 August 2026
([NatLawReview](https://natlawreview.com/article/invited-participant-or-third-party-eavesdropper-court-holds-otterai-third-party)).
Universities have banned Read.ai ([Chapman, Aug 2025](https://blogs.chapman.edu/information-systems/2025/08/13/security-notice-regarding-read-ai/);
[University of Washington, Jan 2026](https://it.uw.edu/guides/security-authentication/read-ai-deactivation/)).
In India, the Finance Ministry told staff not to use ChatGPT or DeepSeek on office devices
([Onmanorama, Feb 2025](https://www.onmanorama.com/news/india/2025/02/06/finance-ministry-chatgpt-deepseek-ai-ban-security-data-india.html)),
and the Kerala High Court barred cloud AI tools from judicial decision-making
([AIM, Jul 2025](https://analyticsindiamag.com/ai-news-updates/kerala-high-court-issues-indias-first-policy-regulating-use-of-ai-in-judiciary/)).

The weak evidence is willingness to pay. A BARC survey of 320 companies found 51 percent rate
data sovereignty as very important, but only 10 percent have a budget for it
([BARC, 2026](https://barc.com/news/data-sovereignty-2026-survey/)). I could not find a credible
survey of how many enterprises ban cloud notetakers; the often-quoted figures trace back to
vendor blogs. So the interest is broad but the funded demand is narrow, which suggests selling
to the segments where confidentiality is a duty rather than a preference.

## 4. Competitors

| Group | Examples | Self-hosted? | Cross-meeting query? | Weakness for your buyers |
|---|---|---|---|---|
| Cloud notetakers | Otter, Fireflies, Fathom, Granola, tl;dv, Read.ai, Avoma | No, SaaS only | Yes (Q&A over transcripts) | Data sits with the vendor; the lawsuits target exactly this |
| Platform-native | Teams Copilot, Zoom AI Companion/ZoomMate, Gemini in Meet, Webex AI | Stays in the platform's cloud | Partly, and only inside that platform | Locked to one platform; Microsoft is "on-prem enough" for M365 shops |
| Local desktop tools | Meetily, Anarlog, MacWhisper, Amical | Yes, single user | Not in the free editions | No multi-user server, no governance features |
| Bot infrastructure | Vexa (Apache-2.0), Attendee (Elastic 2.0), Recall.ai (cloud) | Vexa and Attendee yes | No | Capture only, no memory layer |
| Legal-specific | VXT Meet, Philips SpeechLive, Basil for Law | Cloud (Basil claims on-device **[unverified]**) | VXT files notes to matters | None combine on-prem, memory and matter filing |

A few details matter more than the table shows.

**Meetily is the closest competitor, but less complete than it looks.** Its repo tagline
mentions speaker diarization, but its own README lists speaker identification and "chat with
meetings" as coming soon, for the paid PRO tier. Diarization is described as "planned". I
checked this directly because one of the research passes had said Meetily already ships it,
which was wrong ([GitHub](https://github.com/Zackriya-Solutions/meetily), fetched 27 Sep 2026).
Meetily does sell a self-hosted enterprise tier, so it is heading where you would go, and
watching its roadmap matters.

**Microsoft is a major competitive risk for enterprise buyers,** alongside the self-hosted suites
covered in section 9. A law firm or bank that
already pays for Microsoft 365 gets Teams recap and Copilot inside its own tenant, with EU data
boundary support ([Microsoft Learn](https://learn.microsoft.com/en-us/microsoft-365/copilot/microsoft-365-copilot-privacy)).
For many of them that is good enough. The case against it is that it only covers Teams, it does
not handle in-person meetings well, and it is still Microsoft's cloud.

**Nobody publishes accuracy for cross-meeting reasoning.** Every "ask across meetings" feature
is retrieval-augmented Q&A over transcripts. None of the vendors shows a structured decision
record with provenance (who proposed it, when it changed, which exact words it rests on), and
none publishes how often its multi-meeting answers are right. That is both the gap and the
reason it is hard.

## 5. The law shapes the product

This section is research, not legal advice, and the jurisdictions matter.

### Consent

In the US most states need one party to consent, but about 11 or 12 (including California,
Florida, Illinois and Pennsylvania) need everyone's consent, and a call across states is held to
the strictest rule ([recordinglaw.com](https://www.recordinglaw.com/party-two-party-consent-states/)).
In the EU, recording needs a lawful basis and notice under GDPR, and Germany makes secret
recording a crime under §201 StGB. In India there is no specific statute, but courts have held
secret recording violates the privacy right under Article 21
([LiveLaw](https://www.livelaw.in/high-court/chattisgarh-high-court/chhattisgarh-high-court-ruling-recording-telephonic-conversations-without-consent-violates-privacy-right-article-21-240133)).
The DPDP Rules were notified in November 2025, and the main duties (notice, consent, security,
breach reporting within 72 hours, one-year log retention) apply from May 2027
([PIB](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf);
[Rule 6](https://www.dpdpa.com/dpdparules/rule6.html)).

### What the lawsuits say

All the current cases turn on the same three facts: people in the meeting were not told, the
vendor kept the recordings, and the vendor trained on them.

- **Otter:** the court treated Otter as a third-party eavesdropper *because* it keeps recordings
  and uses them to improve its models ([NatLawReview, Aug 2026](https://natlawreview.com/article/invited-participant-or-third-party-eavesdropper-court-holds-otterai-third-party)).
- **Fireflies:** sued under Illinois BIPA over its speaker-recognition voiceprints
  ([SGR Law, Mar 2026](https://www.sgrlaw.com/newsroom/publications/ai-note-takers-biometric-privacy-and-the-battle-over-bipa-damages-what-businesses-need-to-know-now)).
- **Granola:** sued in July 2026 over bot-free local capture, marketed with the line "Other
  people in the room won't know it's there" ([NatLawReview, Aug 2026](https://natlawreview.com/article/ai-note-taking-tools-silent-recording-and-consent-problem)).

This is the most useful legal finding for you. A self-hosted tool with no vendor retention and
no training removes the strongest fact in the Otter case, which is a genuine selling point. The
Granola case shows that it does not remove the notice problem, and that an invisible local
recorder is itself a liability.

### Does not keeping the audio avoid this?

Only partly. The plan of transcribing live and never storing the voice is a good design, but
Granola already works that way and was still sued. Its documentation says audio is
"temporarily cached during the meeting for transcription only. Once transcription is complete,
the audio is deleted" ([Granola FAQ](https://docs.granola.ai/help-center/consent-security-privacy/security-privacy-data-faqs)),
and the complaint treats the real-time transcription itself as interception
([Barnes & Thornburg](https://btlaw.com/en/insights/alerts/2026/what-the-granola-class-action-means-for-companies-building-and-deploying-conversation-capture-tools)).
Wiretap and recording laws protect the content of a conversation, and a transcript is the
content, so capturing it without notice falls under the same laws whether or not an audio file
survives. In Germany, commentators treat even a temporarily stored transcript as a recording.

Where not keeping audio does help:

- **Voiceprints.** The biometric risk comes from the speaker embeddings used to separate voices,
  not from the audio file. Keeping embeddings in memory for one meeting and discarding them, with
  nothing that links a voice to a named person, avoids the stored speaker-recognition problem in
  the Fireflies case. Whether even transient embeddings count as "collecting" a voiceprint under
  BIPA is untested.
- **Data minimisation,** which GDPR and DPDP both favour, and a smaller breach surface.
- **Less stored evidence,** although transcripts are still discoverable.

What it costs:

- The transcript becomes the only record and it contains errors, so a disputed quote cannot be
  checked against the audio. For lawyers this cuts both ways.
- Old meetings cannot be re-transcribed with a better model later.
- Speaker separation and transcription still need the audio briefly, so the accurate promise is
  "no audio stored at rest", held only in memory or encrypted temporary storage until processing
  finishes, not "audio never exists".

This means "no stored audio, no persistent voiceprints" is worth keeping as a headline feature,
while the visible indicator and participant notice are still required. What made Granola a
target was the marketing line "Other people in the room won't know it's there", not its storage.

### Lawyers specifically

The bar guidance points the same way. ABA Formal Opinion 512 requires lawyers to understand how
an AI tool handles client data ([ABA, Jul 2024](https://www.americanbar.org/news/abanews/aba-news-archives/2024/07/aba-issues-first-ethics-guidance-ai-tools/)).
The New York City Bar's
[Formal Opinion 2025-6](https://www.nycbar.org/reports/formal-opinion-2025-6-ethical-issues-affecting-use-of-ai-to-record-transcribe-and-summarize-conversations-with-clients/)
(Dec 2025) says lawyers must get informed client consent and must not secretly record, and
[Formal Opinion 2026-2](https://www.nycbar.org/reports/formal-opinion-2026-2-ethical-use-of-ai-for-recording-transcribing-and-summarizing-non-client-conversations/)
extends this to non-client conversations. The UK SRA warned in August 2026 that putting client
data into AI tools can permanently waive privilege ([SRA](https://www.sra.org.uk/solicitors/guidance/misuse-ai/)).
In February 2026 a US court held that a defendant's exchanges with a consumer AI tool were not
privileged, partly because the tool's privacy policy allowed training
([Debevoise](https://www.debevoise.com/insights/publications/2026/02/update-judge-rakoff-issues-written-opinion-that-ai)).
I found no Bar Council of India guidance on AI notetakers.

There is a catch that cuts against the product. A queryable history is discoverable in
litigation, and failing to preserve it under a legal hold risks sanctions
([Cahill, Jun 2026](https://static.cahill.com/docs/CahillNXT%20Alert%20-%20A.I%20Note%20Takers%20in%20Corporate%20Meetings%20Privilege,%20Discovery,%20and%20Governanace%20Considerations.pdf)).
A perfect memory of every meeting is useful for recall, but it is also a store of evidence. This
means lawyers will want short default retention, holds that override deletion, and the ability
to not record certain meetings at all, as much as they want good summaries.

### Voiceprints and emotion scoring

Recognising people by voice across meetings is the riskiest feature legally. Voiceprints are
biometric identifiers under Illinois BIPA, special-category data under GDPR, and the EU AI Act
treats voiceprint matching against a database as high-risk
([EU AI Act Service Desk](https://ai-act-service-desk.ec.europa.eu/en/biometrics)). The safe
default is anonymous labels within one meeting ("Speaker 1"), with named voice enrolment as a
separate opt-in feature that has written consent and a deletion schedule.

The EU AI Act has banned emotion recognition in the workplace since February 2025, with fines up
to 7 percent of turnover ([FPF](https://fpf.org/blog/red-lines-under-eu-ai-act-unpacking-the-prohibition-of-emotion-recognition-in-the-workplace-and-education-institutions/)).
Engagement or sentiment scoring from voice tone is squarely inside it, so the product should not
have it at all.

### What self-hosting fixes and what it does not

| Reduced by self-hosting | Not reduced by self-hosting |
|---|---|
| Being treated as a third-party eavesdropper (vendor holds nothing) | Consent and notice to every participant |
| The privilege argument about disclosure to a vendor (untested in court) | BIPA and GDPR duties if voiceprints are stored |
| Vendor breach risk and cross-border transfer | Discoverability of stored transcripts, legal hold |
| HIPAA business-associate status, if the vendor has no support access | EU AI Act duties (labelling AI output, the bans) |
| Most of the vendor's certification burden | Platform bot restrictions |

## 6. Technical feasibility

### Capture

This is where the landscape changed most in 2026, and it favours on-device capture.

- **Zoom:** since March 2026, a bot joining meetings outside your own account needs a
  Marketplace-reviewed app and a token from a signed-in user who stays in the meeting
  ([Zoom OBF FAQ](https://developers.zoom.us/docs/meeting-sdk/obf-faq/)). The alternative, RTMS,
  streams audio to your server without a bot, but the media still goes through Zoom's cloud.
- **Teams:** media bots must run on Windows Server in Azure, and on-prem is allowed only for
  testing ([Microsoft Learn](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/calls-and-meetings/requirements-considerations-application-hosted-media-bots)).
  Microsoft now says these bots are "not recommended for AI agent scenarios". Separately, Teams
  has been sending unregistered bots to a "suspected threats" lobby since earlier in 2026, and an
  admin policy to block them outright is rolling out from late August to October 2026, off by
  default ([UC Today](https://uctoday.com/microsoft-teams-to-block-external-bots-automatically-as-ai-notetaker-crackdown-hardens)).
  So a truly on-prem Teams bot is not supported.
- **Google Meet:** there is no official bot API. Bots are headless browsers joining as guests,
  and since March 2026 Meet sends suspected bots to a lobby that denies them by default unless
  the host admits them ([UC Today](https://www.uctoday.com/security-compliance-risk/google-meet-launches-update-to-better-screen-suspicious-bots/)).
- **On-device:** macOS has Core Audio process taps (14.2 and later) that capture a single app
  such as Zoom without a virtual driver ([Apple](https://developer.apple.com/documentation/CoreAudio/capturing-system-audio-with-core-audio-taps)).
  Windows has per-process loopback. Linux has the PulseAudio or PipeWire monitor, which this repo
  already uses.

On-device capture also handles the case bots cannot: in-person meetings. For a lawyer meeting a
client in their office, that is most meetings. Google added an in-person mode to Gemini notes
in August 2026 ([Workspace Updates](https://workspaceupdates.googleblog.com/2026/08/take-notes-with-me-for-in-person-meetings-is-now-available.html)),
which suggests the demand is real.

The cost of on-device capture is speaker identity. A bot gets per-participant audio or at least
active-speaker events, so it knows who is talking. A local recorder gets two channels: the
user's microphone and one mix of everyone else. The user is labelled for free, but everyone
else has to be separated blind.

### Speech

Transcription is in good shape. This repo's benchmark shows `small` at 3.1% WER, and newer open
models (Parakeet, Canary, Granite Speech, Qwen3-ASR) lead the Open ASR Leaderboard at around 5 to
6 percent average WER across harder sets
([MarkTechPost, Jul 2026](https://www.marktechpost.com/2026/07/23/best-open-speech-recognition-asr-models-in-2026-wer-languages-latency-and-license-compared/)).
One known risk is Whisper inventing whole phrases during long silences, which a 2024 study found
in about 1 percent of transcriptions ([Careless Whisper](https://arxiv.org/abs/2402.08021)). The
VAD gating already in this repo is the standard defence.

Speaker separation is the weak point. The best open model licensed for commercial use,
pyannote community-1, has a diarization error rate of about 20 percent on the AMI meeting corpus
([pyannote](https://github.com/pyannote/pyannote-audio)). The better research model, DiariZen,
is non-commercial. NVIDIA's streaming Sortformer is fast but capped at 4 speakers. So on mixed
local audio, roughly one word in five may go to the wrong speaker in a hard meeting, and for a
decision trace that attributes positions to people, that matters.

Indian languages are a real opening. Open models now cover Hindi (NVIDIA Nemotron 3.5 streaming
reports 6.81% WER on FLEURS Hindi, [HF](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b))
and all 22 scheduled languages (AI4Bharat IndicConformer). But I found no credible published
numbers for Hinglish code-switching. The newly released Indic DiarBench (Sarvam and AI4Bharat,
August 2026; 108 hours, 81 of them meetings, with code-mixed transcripts) is the right place to
measure this before choosing a model ([Sarvam](https://www.sarvam.ai/blogs/indic-diarbench)).

### Understanding

Open models that run locally are good enough for summaries. On an 8 GB laptop GPU, a model like
Qwen3.5-9B or Gemma 4 12B at 4-bit quantisation fits, but not at the same time as Whisper
large-v3, which this repo measured at about 5.1 GB. So on a laptop it has to run after the
meeting, one step at a time. A single 80 GB server GPU can run a 100B-class mixture-of-experts
model.

The important number is how often these systems make things up. A June 2026 study of meeting
assistants found grounding failures in 5.2 percent of answers for a frontier model and 15.3
percent for a smaller one ([arXiv 2608.20392](https://arxiv.org/html/2608.20392)). The failure
types are what worry me for this product: 13 percent were overstating how final a decision was,
16 percent were attributing something to the wrong speaker, 10 percent were invented action
items, and 9 percent got the order of events wrong. Those are the core of a decision trace, and
local models will do worse than the frontier one.

### Memory and decision tracing

The approach that looks most reliable is structured rather than free-form. Each decision becomes
a record with a status (proposed, tentative, agreed, reversed), rationale, alternatives, owner,
the meeting it came from, the exact transcript timestamps it rests on, and a "supersedes" link to
the earlier version of the same decision. Extraction runs with constrained JSON output, and a
verifier pass rejects any field that does not point to a real span in the transcript. Postgres
with pgvector is enough to store it, and "trace decision X" becomes a walk along the supersedes
chain, with each step showing the words it came from.

Graph approaches like Graphiti model this well in principle, because they keep both when a fact
was true and when it was recorded, and mark facts superseded rather than deleting them
([arXiv 2501.13956](https://arxiv.org/abs/2501.13956)). But Graphiti's own README warns that
small models often fail its schema, and a systematic comparison found plain retrieval with
reranking beats graph retrieval on fact lookup, while graphs only win on multi-hop and temporal
questions ([arXiv 2502.11371](https://arxiv.org/html/2502.11371v3)). This suggests starting with
the simple SQL model and only moving to a graph if the questions demand it.

The hard problem is linking decisions across meetings. The same decision is phrased differently
each time, it drifts, and it is often never explicitly stated as decided. I found no modern open
benchmark for tracking decisions across meetings, which means you would have to build your own
evaluation set. That is also a potential contribution in itself.

### Hardware

- **Single device:** an 8 GB GPU laptop with 32 GB RAM can run the whole pipeline after the
  meeting. I have not measured end-to-end time, so any claim about minutes per meeting would be
  a guess.
- **Server for about 100 concurrent meetings:** roughly 2 to 3 GPUs plus CPU nodes for the bot
  containers **[estimate, arithmetic on published throughput]**. The surprise is that speaker
  separation, not transcription, is the bottleneck at scale. pyannote takes about 34 seconds per
  hour of audio on an H100, so 100 meetings an hour occupy a whole H100 just for diarization,
  whereas bots with per-participant streams avoid most of that.

## 7. Who to sell to first

This is judgement rather than evidence, and it needs testing with interviews before any build.

**A concrete lead: aeronautical engineering.** The idea came from someone at an aeronautical
engineering company who says the company is looking for exactly this tool. One person's interest
is a strong lead rather than proven demand, but the fit may be better than law:

- **Decision traceability is already required.** AS9100, the aerospace quality standard, requires
  design reviews, verification and resulting actions to be documented, with the records retained
  as objective evidence for auditors (clause 8.3.4;
  [ISA Registrar](https://isaregistrar.com/design-and-development-control-clause-8-3-4-of-iso-9001-as9100d-standard/)).
  A tool that links each decision to the discussion behind it matches work engineers already do
  by hand.
- **Networks are often air-gapped** because of defence and export-controlled work, so cloud tools
  are not allowed at all and "nothing leaves" is a requirement rather than a preference. This
  should be confirmed for this company.
- **Platform bot restrictions matter less,** because the device agent does not depend on bots,
  and the company already wants to move off Teams.

The next step is a design-partner conversation with specific questions: which meetings (design
reviews, change boards, supplier calls, in person or online); which platforms, now and after the
move off Teams; whether the network is air-gapped; which languages come up; what they use today;
who would approve the purchase and from which budget; and what "trace a decision" means in their
workflow. The last answer matters most, because it decides what gets built first. A fuller list
of ten questions from the second round of research is in section 9. It should also
be agreed up front that their data never leaves their site, including for testing, so the
evaluation set is built from public meetings such as AMI and not from theirs.

The legal-sector case below still holds, and may be the second market.


**Avoid:** general notetakers for knowledge workers (crowded, and bundled free by the platforms),
sales call intelligence (Gong passed $500M ARR, [Gong](https://www.gong.io/press/gong-growth-accelerates-past-55-yoy-arr-tops-500m)),
a single-user local notetaker as a standalone product (Meetily and Anarlog are free), and
generic enterprise search (Glean).

**Most promising: Indian law firms and in-house legal and compliance teams, especially in
banking and financial services.** The reasoning:

- For lawyers, confidentiality is a professional duty rather than a preference, which is the
  segment where the "interest but no budget" problem is weakest.
- Many client meetings happen in person, which on-device capture handles and bots cannot.
- DPDP from May 2027, SEBI and RBI data-location rules, and the courts' caution about cloud AI
  push the data to stay in India.
- Decision-makers are small groups of partners, so sales cycles should be shorter than
  government.
- No legal-specific product combines on-prem storage, matter-based memory and Indian-language
  accuracy.
- ILTA's 2026 survey lists meeting notes and summaries among the top AI use cases at law firms
  ([eDiscovery Today, Sep 2026](https://ediscoverytoday.com/2026/09/14/ilta-2026-technology-survey-results-released-legal-technology-trends/)).

The weakness of this choice is that I found no credible data on how much Indian law firms spend
on AI, and no BCI guidance on notetakers. Fifteen to twenty conversations with partners and
in-house counsel would answer whether they would pay, what they would pay, and whether
"decision trace" is what they want, or whether they mostly want matter-filed notes and time
records.

**Second option: an AI notetaker for EU sovereign stacks.** The German and Swiss public-sector
openDesk suite uses Jitsi and Element, and has no native AI notetaker
([Cybernews](https://cybernews.com/tech/opendesk-private-sector/)). That is a clear gap, but it
means selling into EU public procurement from India, which is slow.

Government and defence are good for positioning but a poor first market for a small team,
because procurement is slow and I found no active tenders.

## 8. Enterprise deployment design

This section came out of later discussion, and it changes the shape of the product more than
anything in the research. "Local" here means local to the enterprise: a server inside the
company, linked to agents on employees' devices and in meeting rooms, rather than everything
running on one laptop.

### Server plus device agents

The device agent is deliberately thin. It captures audio, detects speech, encrypts it and sends
it over the internal network to the company's server. Transcription, speaker separation, the
language model and the decision store all run on the server, on a GPU pool shared by everyone.
That removes the laptop limits from section 6 entirely: an 8 GB laptop no longer has to hold a
speech model and a language model at the same time, because it holds neither.

The bigger gain is that **when every participant runs the agent, each device captures its own
user's microphone**. The server then receives one channel per person, already labelled by the
logged-in identity. This means:

- **Speaker separation mostly disappears.** Who spoke is known from whose microphone it was, not
  inferred from the sound of the voice.
- **Speakers are named without voiceprints.** The name comes from the login, so the biometric
  risk in section 5 does not arise for internal meetings.
- **Accuracy improves,** because each channel is one close microphone rather than a room mix.

Round two of the research qualified this (section 9). Close microphones improve the signal but
do not by themselves remove attribution errors: pyannote on AMI scores 18.8% DER on the headset
mix against 22.4% on a distant microphone, a gap of only 3.6 points
([HF model card](https://huggingface.co/pyannote/speaker-diarization-3.1)). What removes
attribution error is using the channel itself as the label, and that only works once bleed is
suppressed. Several limits follow:

- **Names from login only cover people running the agent.** A remote participant without it,
  such as a supplier, reaches the server only inside the meeting app's output, which is one mix
  of every remote voice. That mix still needs blind separation and naming after the meeting, and
  several laptops in the same room all hear the same remote mix, so the server has to
  deduplicate it.
- **Bleed in a shared room is research-grade, not solved.** Picking the dominant channel for
  each stretch of speech works when one person talks, but fails during overlap and when people
  sit close together. Microsoft's ad hoc array work and the CHiME-8 NOTSOFAR challenge show
  multi-device fusion roughly halving error, but with heavy research systems
  ([MSR](https://www.microsoft.com/en-us/research/blog/bring-your-phones-to-the-conference-table-creating-ad-hoc-microphone-arrays-from-personal-devices/);
  [arXiv 2409.02041](https://arxiv.org/abs/2409.02041)).
- **Clock alignment needs more than time sync.** Each device's audio clock runs at a slightly
  different rate, so streams drift apart during a meeting. The server has to estimate that drift
  continuously from the audio rather than rely on timestamps alone
  ([arXiv 2105.13743](https://arxiv.org/pdf/2105.13743)).
- **Echo cancellation has to be done by the agent.** Teams cancels echo only on its own capture
  path, so an agent opening the microphone separately hears the far-end audio from laptop
  speakers. The agent should run its own echo cancellation using Teams' output on the same device
  as the reference.
- **Teams mutes the second laptop in a room.** Teams detects nearby devices and mutes later
  joiners to prevent howling
  ([Microsoft](https://techcommunity.microsoft.com/t5/microsoft-teams-public-preview/now-in-public-preview-ultrasound-howling-detection-in-teams/td-p/3752205)),
  while the agent may still capture that laptop's microphone. Users must be able to see that the
  agent is capturing even when Teams shows them as muted, or this becomes a consent problem.

### When not everyone has their own microphone

This will be common: a design review around one conference-room speakerphone, people without
laptops, a guest dialling in. The system should use per-person channels where they exist and
fall back where they do not, in this order:

1. **A room device.** A microphone array in each meeting room, connected to the server. Arrays
   can estimate the direction a voice comes from, which makes separating speakers in a room far
   easier than with a single laptop microphone. Rooms are fixed, so this is a one-time
   installation per room.
2. **Mixed audio with blind speaker separation** ("Speaker 1", "Speaker 2"). This is the roughly
   80 percent accurate case from section 6, so it is the weakest option, but it always works.
3. **Naming without voiceprints.** The calendar invite narrows who could be speaking to a handful
   of people, and after the meeting the organiser confirms the labels ("Speaker 2 said this, is
   that Ravi?"). The name comes from a person, not a stored voice, so the biometric risk stays
   out. It costs about thirty seconds per meeting.
4. **Mixing both.** If three people share a speakerphone while two remote people run the agent,
   the two are identified by their own microphones and only the room audio needs separating.
5. **Flagging uncertainty.** When the probe (below) sees one mixed channel, several speakers and
   a lot of overlap, it marks the meeting as "speaker attribution uncertain", and decisions show
   who said what with a confidence flag instead of as fact.

### Meeting platforms, and moving away from Teams

The company in question wants to reduce its dependence on Teams, and in particular does not want
its transcripts produced or processed outside the organisation, while still running Teams during
the move. The design handles this as follows.

**Teams' own transcription is never used.** Importing Teams transcripts through Microsoft's API
would be a shortcut, but those transcripts are produced in Microsoft's cloud, which is exactly
what the company wants to avoid. Instead, the device agent captures the Teams audio on the
employee's machine (the app's output plus the microphone) and sends it only to the company's
server. No bot joins, so Teams' 2026 bot blocking does not matter either.

**What this does not change:** while meetings still happen on Teams, the call audio itself
travels through Microsoft's servers, because that is how Teams delivers a call. The tool adds no
new outside processing, but it cannot remove Microsoft from the call path. The accurate claim is
"the transcript and everything built from it never leave your servers", not "your Teams meetings
are private". This should be said plainly to the customer.

**Admin settings that go with it.** The company's Teams admin should turn off Teams' built-in
recording, transcription, intelligent recap and Copilot in meetings, and live captions for
sensitive meetings. Otherwise Microsoft can produce its own transcript in parallel, and the
promise breaks on Microsoft's side even though ours is clean.

**End-to-end encrypted Teams meetings still work.** Teams Premium offers end-to-end encryption
for meetings, and in that mode Microsoft's recording, live captions and transcription are not
available because the service cannot decrypt the media
([Microsoft Learn](https://learn.microsoft.com/en-us/microsoftteams/end-to-end-encrypted-meetings)).
The device agent captures at the endpoint after decryption, so the most sensitive Teams meetings
can run fully encrypted and still get a transcript made in-house.

**A self-hosted platform is the best case.** Once the company moves to a platform it runs
itself, both the platform and our server are in-house, so nothing leaves at all. It also gives
the best input, because the server can take each participant's audio directly from the media
server, already separated and named:

- **LiveKit** agents run server-side, subscribe to participants' audio tracks, and tag
  transcriptions with the participant's identity
  ([LiveKit docs](https://docs.livekit.io/agents/multimodality/text/)).
- **LiveKit track egress** can also stream a single participant's audio to a WebSocket as
  48 kHz PCM, with mute events ([LiveKit egress](https://docs.livekit.io/home/egress/track/)).
  This is the cleanest per-person, named input of any platform.
- **Jitsi** deprecated its Jigasi transcription component in July 2026. In the new design the
  media server sends each participant's audio, tagged per source, straight to a transcription
  service over a WebSocket, and that service can be a self-hosted model so no audio leaves the
  organisation ([Jitsi blog, 14 Jul 2026](https://jitsi.org/blog/a-new-architecture-for-transcription-and-more/)).
  Jitsi's Skynet service already runs faster-whisper ([Skynet](https://github.com/jitsi/skynet)).
- **BigBlueButton** is weaker. The official live-transcription plugin for version 3 uses the
  browser's own speech recognition, which is no use for server-side capture
  ([plugin](https://github.com/bigbluebutton/bbb-plugin-live-transcription)). A university
  project transcribes each participant separately with local models, but was only tested on
  version 2.2 ([bbb-live-subtitles](https://github.com/uhh-lt/bbb-live-subtitles)).
- **Mattermost Calls and Nextcloud Talk** transcribe on-prem already, which makes them both
  integration targets and competitors (section 9).

None of these is subject to the bot restrictions Zoom, Meet and Teams added in 2026, because the
company owns the platform. This turns the migration into a selling point: the meeting memory
stays the same whichever platform is in use, and gets more accurate as the company moves to its
own.

The server therefore accepts audio from three kinds of source (device agents on any platform or
in person, room devices, and direct integration with a self-hosted platform), merges them onto
one timeline, uses per-person channels where they exist and blind separation where they do not.

### Controlling what gets transcribed

Transcripts should exist only when policy allows it, the people present were told, and nobody
paused it. There are four layers of control:

1. **Before the meeting.** Company policy decides which meetings can be transcribed, and
   meetings marked sensitive (export-controlled programmes, HR, legal) are blocked outright. The
   calendar invite says the meeting will be transcribed, so objections can be raised before it
   starts, and the organiser can switch it off.
2. **During the meeting.** Every participant sees a pause button, and pausing stops capture on
   every device, not only their own. If someone joins and objects, the meeting can continue with
   no transcript at all.
3. **One person objects, the others want notes.**
   - If that person is on their own device with the agent, their microphone is simply not
     captured. Their words never reach the server.
   - If they are in a shared room or on a mixed recording, leaving out only their words means the
     system has to work out which words were theirs, which requires processing the audio briefly.
     Their parts can then be deleted before anything is stored, but their words do pass through
     the server for a moment. If that is not acceptable, the only true option is to pause while
     they speak or not transcribe the meeting. The product should say this plainly.
4. **After the meeting.** Transcripts are deleted automatically after a retention period the
   company sets, unless the company deliberately places a legal hold. Anyone can ask for their
   own contributions to be removed, which DPDP and GDPR both provide for and which a self-hosted
   server can honour immediately. Every pause and deletion is written to the audit log.

For internal meetings, notice plus company policy is the usual basis, while external
participants (suppliers, customers) are not bound by the company's policy. When an external
participant is detected, the default should be to stop or ask for explicit consent. The product
should also have no per-employee analytics such as talk-time or engagement scores, which
European works councils and the AI Act treat as employee monitoring. The exact notice wording
should be confirmed with counsel in each country of deployment.

### Screen-sharing context

For engineering meetings this could be one of the most valuable features, because design reviews
revolve around what is on screen: drawings, slides, part lists, test results. "We go with
revision C" means little without knowing what revision C looked like.

- **Snapshot only when the screen changes,** a new slide or a new drawing, so a meeting yields a
  handful of frames rather than video.
- **Read each snapshot locally,** with OCR for text such as drawing numbers, part numbers and
  slide titles, and a local vision-language model (open models in the Qwen-VL and Gemma families
  run on a server GPU) for charts and diagrams.
- **Link each snapshot to the transcript by time,** so the trace can say "decided at 14:32 while
  drawing XYZ-104 rev C was on screen", with the snapshot attached.
- **Feed on-screen terms back to speech recognition** as vocabulary hints, and match what was
  heard against the part numbers read from the screen.

Round two found that reading drawings is uneven. On engineering drawings, numbers and title-block
fields are read well (F1 around 0.93 to 0.96), while free text is weaker (F1 0.67) and symbol
counting is poor (0.40 to 0.55)
([arXiv 2510.21862](https://arxiv.org/abs/2510.21862);
[arXiv 2506.17374](https://arxiv.org/abs/2506.17374);
[arXiv 2601.04819](https://arxiv.org/abs/2601.04819)). So the realistic first use is capturing
drawing numbers, revisions and slide titles, not interpreting the drawing.

The drawback is sensitivity. A shared screen in an aerospace company may show export-controlled
drawings, which are far more sensitive than a voice. The same minimisation principle as for audio
applies: by default keep the extracted text and a reference to the source document rather than
the image, store images only where policy allows, tie retention to the programme's
classification, and extend the recording notice to say the screen is captured. Screen capture
also needs its own permission on macOS and Windows. This belongs in the second phase, but the base
version should store precise timestamps for everything so screen context can be attached later
without redesigning the store.

### The probe

The probe does two jobs, and they should be kept separate because only one of them can be
measured exactly.

**At install time, it measures the hardware.** The probe runs a small bundled set of clips with
known correct transcripts on each device and on the server, and measures speed, memory use and
word error rate for each candidate model. From that it decides what each device does itself
(capture only, or capture plus transcription), how many meetings the server can handle at once,
and which models to use. This replaces guessing from GPU memory thresholds, which the benchmark in
this repo showed to be wrong: the current thresholds send an 8 GB card to `medium` when it can run
`large-v3`. The benchmark harness in `benchmarks/` already does most of this.

**During a meeting, it estimates quality.** The true error rate of a live meeting cannot be known,
because there is no correct transcript to compare against. It can be predicted from signals that
are available:

- audio conditions from the first 30 seconds (noise level, clipping, overlap, number of speakers,
  language), and
- the model's own confidence (faster-whisper reports how sure it is of each segment and how
  likely a stretch is to be silence).

A model trained on benchmark sets (LibriSpeech, AMI, Indic DiarBench) maps these to an estimated
quality band, good, fair or poor. The product can then warn early ("poor audio, move closer to
the microphone"), highlight low-confidence stretches of the transcript, and mark any decision
whose evidence rests on low-confidence words as "needs review", which directly protects the trust
problem in decision tracing. The estimate has its own error, so the product should report how
accurate the estimate is rather than showing a precise-looking number. Over time, corrections
users make to transcripts become real ground truth, with consent and kept on the company's
server, which improves the estimate.

Round two showed this estimate is weaker than it first looked. The best published predictors of
word error without a reference reach a correlation of about 0.56 per sentence
([e-WER2, arXiv 2008.03403](https://arxiv.org/abs/2008.03403)), Whisper's confidence is poorly
calibrated in noise (10 to 20 percent of tokens are wrong at confidence above 0.7,
[arXiv 2509.07195](https://arxiv.org/abs/2509.07195)), and nobody has published how well
faster-whisper's confidence values track errors. The quality band should therefore be calibrated
on labelled meetings before users see it, or it will reassure them falsely.

### Other ways to reduce the limits

- **A custom vocabulary** per company or programme. Contextual biasing cuts errors on the
  biased words by roughly 40 to 88 percent in published work
  ([arXiv 2508.17796](https://arxiv.org/abs/2508.17796);
  [arXiv 2608.05759](https://arxiv.org/abs/2608.05759)), which helps with names, acronyms and
  programme names. Whisper's prompt is limited to 224 tokens, though, and none of this work covers
  alphanumeric part numbers, so those need correction after transcription against the company's
  parts list.
- **Meeting-room microphone arrays,** covered above.
- **A self-hosted meeting platform,** covered above, which removes speaker separation for online
  meetings.

### Making self-hosted software easy to buy and support

The pain in self-hosted software is installation, upgrades and supporting a system you cannot
see into. Each has a known fix:

1. **One installer that works offline,** with every model weight included, so it installs on a
   network with no internet. Aerospace and defence networks are often air-gapped, so this is a
   requirement.
2. **Few supported configurations:** one or two reference server specifications and two
   supported versions at a time. Most self-hosted support cost comes from supporting everything.
3. **Signed update bundles** that the admin imports, never automatic downloads.
4. **Support without access to content.** The server exports a diagnostic bundle of logs,
   resource usage and error counts, never transcripts, which the customer sends when something
   breaks.
5. **A design partner before a sales process.** One company pilots it with one team for a few
   weeks and accuracy and usefulness are measured together. Aerospace is a small,
   reference-driven industry, so one working deployment sells the next.
6. **Pricing** as an annual licence per server or per seat plus support. The pilot should be paid,
   even if the amount is small, because whether a company pays at all is the best early signal.

## 9. Research round two: what changed

The second round (27 September 2026) researched the enterprise design in section 8 against four
questions: the aerospace buyer, the capture technology, competitors for this specific design,
and the law in an employee and export-controlled setting. Several findings change the design,
and the corrections to section 8 are already made above. Two of the four research passes ran out
of search budget partway, so more items than usual rest on fetched vendor pages, and those that
could not be checked are listed in section 13.

### Competitors: the self-hosted suites are closer than the cloud tools

Round one compared against cloud notetakers. For a company leaving Teams, the real comparison is
the self-hosted collaboration suites, and two of them already do part of this on-prem.

- **Mattermost Enterprise Advanced** is the most dangerous. Call recording, transcription, live
  captions and AI call summaries on a self-hosted model are all in its Enterprise tiers, it lists
  air-gapped deployment and a Teams app for disconnected environments, and it has US Air Force
  customers ([docs](https://docs.mattermost.com/end-user-guide/collaborate/audio-and-screensharing.html);
  [pricing](https://mattermost.com/pricing/);
  [USAF](https://mattermost.com/customers/us-department-of-defense/)). Its transcriber runs
  Whisper (tiny, base or small) on CPU, and recordings are capped at 180 minutes
  ([config docs](https://docs.mattermost.com/administration-guide/configure/plugins-configuration-settings.html)).
  Its documented flow records first and transcribes afterwards, which does not meet "no audio at
  rest", and it summarises one call at a time.
- **Nextcloud Talk with Assistant** transcribes on the company's own server with Vosk models (29
  languages, of which only Telugu is Indian) and claims call summaries that highlight "important
  decisions, and action items" with local models
  ([admin manual](https://docs.nextcloud.com/server/32/admin_manual/ai/app_live_transcription.html);
  [Assistant](https://nextcloud.com/assistant/)). Community reports suggest it is rough in
  practice.
- **Microsoft now offers India data residency** for Teams and Microsoft 365 Copilot, with data
  centres in Chennai, Mumbai and Pune
  ([Microsoft Learn](https://learn.microsoft.com/en-us/microsoft-365/enterprise/m365-dr-overview)).
  If a buyer's legal team decides "processed in India by Microsoft" is enough, the case for this
  product weakens. The first lead has said it is not.
- **Indian speech companies could be assembled into a rival.** Sarvam AI offers speech
  recognition in 12 Indian languages with on-prem and air-gapped deployment, and Gnani.ai offers
  on-prem speech trained on call-centre audio ([Sarvam](https://www.sarvam.ai/);
  [Gnani](https://www.gnani.ai/)). Neither sells a meeting product today, but an integrator with
  public-sector relationships could combine one with an on-prem conferencing platform.
- **Speechmatics** is the strongest engine-level option for on-prem and air-gapped deployment,
  with 56 languages and code-switching ([Speechmatics](https://docs.speechmatics.com/)). It is a
  possible supplier rather than a competitor, although a foreign engine counts against Indian
  local-content rules (below).
- **Decision tools have not filled the gap.** Loqbooq, a decision-log product, was discontinued in
  September 2024 ([Loqbooq](https://www.loqbooq.app/)), Cloverpop is cloud decision tracking
  without meeting capture, and Microsoft's Facilitator works one meeting at a time and is not
  supported in external meetings
  ([Microsoft Learn](https://learn.microsoft.com/en-us/microsoftteams/facilitator-teams)).

What this means is that per-meeting summaries on-prem are already commodity inside these suites.
The differentiation that holds is narrower but real: capture that works across platforms during
and after a migration, speaker attribution without voiceprints, no audio at rest, first-class
consent controls, and above all the decision trace across meetings, which none of them has. The
product would become redundant if the buyer standardises on Mattermost or Nextcloud and accepts
per-meeting summaries, or if those suites add search across stored transcripts. It is therefore
worth designing the server so it can also run as an add-on to Mattermost or Nextcloud, feeding
from their calls, rather than only as a standalone system.

### The aerospace buyer

- **Auditors ask for the chain, not the document.** A typical AS9100 audit trail picks a part
  number and follows it back through the records behind it
  ([Standards Navigator, Aug 2026](https://thestandardsnavigator.com/2026/08/21/as9100-documentation-requirements/)).
  A decision trace linked to timestamps has the same shape as that question.
- **Losing design rationale is a long-documented problem.** NASA-funded work found that rejected
  options are rarely captured and the intent behind decisions "is usually lost"
  ([NASA NTRS](https://ntrs.nasa.gov/api/citations/20020010897/downloads/20020010897.pdf)), and
  Rolls-Royce built an in-house rationale editor, DRed, and trained more than 700 engineers on it
  ([Bracewell et al., 2009](https://www.sciencedirect.com/science/article/abs/pii/S0010448508001899)).
  The recurring finding is that manual capture fails because it costs engineers effort at the
  moment of work, which is exactly what capture from meetings removes. What is missing is
  commercial evidence that companies pay to solve it.
- **A transcript is not a quality record until a person approves it.** Under AS9100 and DO-178C
  the formal record remains the signed minutes, the review action log and the change-board
  decision. The product therefore needs a "controlled minutes" state: the system drafts, an
  engineer reviews and signs, and only the approved version counts as a record.
- **Feed PLM rather than compete with it.** Siemens Teamcenter and PTC Windchill both shipped AI
  assistants in 2025 and 2026, but they work on documents already in PLM, and none captures the
  meetings that produce a change request
  ([Siemens](https://blogs.sw.siemens.com/teamcenter/teamcenter-2506-copilot-genai/);
  [PTC](https://www.prnewswire.com/news-releases/ptc-launches-windchill-ai-assistant-to-simplify-how-teams-find-and-leverage-product-data-across-the-enterprise-302754742.html)).
  The strongest position is upstream: draft the change request or review action from the
  meeting, link it to the requirement and the transcript timestamp, and leave approval inside
  PLM. PTC says it plans agents for change management, so this window may narrow. Jama and
  Polarion publish REST APIs that can create items and links
  ([Jama](https://rest.jamasoftware.com/);
  [Polarion](https://developer.siemens.com/polarion/rest-api-spec.html)).
- **The defence security manual sets the environment.** India's Security Manual for Licensed
  Defence Industries 2025 requires official work on air-gapped networks, a data classification
  policy, and log integration with the Ministry of Defence's security operations centre for
  firms holding government orders or defence designs
  ([Trilegal](https://trilegal.com/knowledge_repository/trilegal-update-security-manual-for-licensed-defence-industries-2025-key-compliance-updates/)).
  The 2014 text treats any device used to record classified material as a classified document,
  requires vetting of software vendors and escorted maintenance, and allows the customer to ask
  for source code for critical applications
  ([2014 manual](https://www.ddpmod.gov.in/sites/default/files/29878d229a11b8b58dc77a35f4e33934e9601d125de4ce7796aba0d3c59387f2/24fb8c6abf3218147c2ac25f9fde9183dc5cfd202ac7140739a53b23daa02667.pdf)).
  Whether the 2025 text restricts microphones in sensitive areas could not be checked, and it
  decides whether device agents and room arrays are allowed at all.
- **Buying routes favour an Indian vendor.** Under the public procurement order, suppliers with
  at least 50 percent local content get purchase preference, and below Rs 200 crore only local
  suppliers may bid ([DPIIT](https://www.dpiit.gov.in/static/uploads/2025/07/b0b4d27d65a0fc55c918c693e9f24b2a.pdf)).
  The defence innovation scheme iDEX funds startups with grants up to Rs 1.5 crore, and up to
  Rs 25 crore under ADITI, and lists AI among its domains ([iDEX](https://idex.gov.in/)), which is
  a realistic entry path. Public-sector purchases are slow and lowest-price driven, while private
  firms buy normally but their security teams hold a veto.

### The law in an employee and export-controlled setting

- **India has a better basis than consent for internal meetings.** DPDP section 7(i) allows
  processing without consent for employment purposes, naming protection of trade secrets,
  intellectual property and classified information
  ([DPDP s.7](https://www.dpdpa.com/dpdpa2023/chapter-2/section7.html)). It only covers what
  employment needs, so any analytics on individuals would need consent, and the Act does not say
  whether an employee's deletion request beats the employer's legitimate use.
- **Foreign entities need their own settings.** In Germany a works council co-determines any
  system objectively able to monitor behaviour or performance, and the Federal Labour Court held
  that Microsoft 365 qualified ([BAG 1 ABR 20/21](https://www.bundesarbeitsgericht.de/entscheidung/1-abr-20-21/)),
  so deployment there needs a works agreement first. The UK ICO says audio recording capability
  should be switched off by default and that third parties must be told
  ([ICO](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/employment/monitoring-workers/specific-data-protection-considerations-for-different-ways-or-methods-of-monitoring-workers/)).
  New York and Delaware require acknowledged written notice of electronic monitoring
  ([NY §52-c](https://www.nysenate.gov/legislation/laws/CVR/52-C*2)). The product therefore needs
  per-entity policy, default-off where required, acknowledgement capture, and an exportable report
  of enabled features for a works council.
- **Export control needs nationality-aware access, and on-prem processing.** Under ITAR, drawings
  and design information for defence articles are technical data, and "release" includes oral
  exchanges with foreign persons
  ([22 CFR 120.33](https://www.govinfo.gov/content/pkg/CFR-2024-title22-vol1/xml/CFR-2024-title22-vol1-sec120-33.xml)).
  Under the EAR, releasing technology to a third-country national abroad counts as an export to
  that person's country ([15 CFR 734.14](https://www.ecfr.io/Title-15/Section-734.14)). A
  searchable decision trace over US-origin programmes therefore has to filter results by each
  user's nationality and authorisation, not only by role. The rule that encrypted storage and
  transfer is not an export covers transit and storage, not processing
  ([22 CFR 120.54](https://www.govinfo.gov/content/pkg/CFR-2024-title22-vol1/xml/CFR-2024-title22-vol1-sec120-54.xml)),
  so transcription and the language model must run on-prem with no outside fallback. On the
  Indian side, giving an overseas subsidiary remote access to the server can itself be a SCOMET
  export of technology ([NASSCOM](https://nasscom.in/sites/default/files/SCOMET08ITT_Booklet_NASSCOM_24072021.pdf)).
- **Retention needs separate clocks with a fixed precedence.** Content expires under privacy
  rules; approved minutes follow AS9100 and customer record rules; system and audit logs must be
  kept for at least 180 days in India under the CERT-In directions, which also require incident
  reporting within 6 hours ([Internet Society](https://www.internetsociety.org/resources/doc/2022/internet-impact-brief-india-cert-in-cybersecurity-directions-2022/));
  ITAR records are kept for 5 years ([22 CFR 122.5](https://www.govinfo.gov/content/pkg/CFR-2024-title22-vol1/xml/CFR-2024-title22-vol1-sec122-5.xml)).
  The precedence should be legal hold first, then legal or record requirements, then the default,
  with a recorded reason for every override. Logs must never contain transcript text, so the 180
  days of logs do not undo "no content at rest". When someone asks for deletion but their words
  sit in an approved record, the record should keep them anonymised rather than be deleted.
- **Support must not become a data release.** A vendor engineer viewing a customer screen is a
  release under ITAR and falls under the security manual's vetting and escort rules. Support
  should run through content-free diagnostic bundles and customer-escorted sessions, never
  unattended remote access, and the vendor should be ready to offer source-code escrow.

### Endpoint realities

- **Virtual desktops move the agent to the thin client.** In Teams' current virtual desktop
  design, call media is processed on the physical endpoint, not inside the virtual machine
  ([Microsoft Learn, Sep 2026](https://learn.microsoft.com/en-us/microsoftteams/vdi-2)). An agent
  inside the virtual machine hears nothing, so it has to run on thin clients, which are often
  locked down.
- **Macs cannot be pre-authorised.** Company device management can deny microphone and screen
  capture permission but cannot grant it in advance
  ([Apple](https://support.apple.com/guide/deployment/privacy-preferences-policy-control-payload-dep38df53c2a/web)),
  so every Mac user has to accept the prompt.
- **The endpoint cost is small.** Silero VAD takes under 1 ms per 30 ms of audio on one thread
  ([Silero](https://github.com/snakers4/silero-vad)), and on a corporate network a mutually
  authenticated gRPC stream to the server is simpler than WebRTC.

### Questions for the design partner

These replace the shorter list in section 7.

1. Which reviews would you record (PDR, CDR, change boards, internal design reviews, supplier
   calls), and which are forbidden today, by whose rule?
2. Do any programmes involve ITAR or EAR data or foreign-customer agreements, and how is
   foreign-national access controlled today?
3. What is your security manual category, do your logs go to the Ministry of Defence operations
   centre, and are microphones allowed in review rooms?
4. What is the official design-review record today, who signs it, and how long is it kept?
5. Which PLM and requirements tools and versions do you run, on-prem or hosted, and would you let
   a system draft change requests or review actions through their APIs?
6. What did your last AS9100 or customer audit find about design reviews, traceability or action
   closure?
7. Is there a written policy on cloud AI or Copilot, what triggered the move away from Teams, and
   what replaces it (Mattermost, Nextcloud, Jitsi, something else)?
8. Which languages and accents come up, how much of the talk is part and drawing numbers, and can
   you share a non-sensitive sample recording for evaluation?
9. Who holds a veto (security head, quality head, programme head), and how would you buy:
   capital purchase, tender, GeM or a direct order? Does local-content status matter?
10. Would engineers accept an agent on their laptops or thin clients, and what consent process
    would HR, legal and any union require?

## 10. What the base version should include

The base version should be the smallest thing that proves the decision record works, while
already meeting the legal floor, because retrofitting consent and retention later is harder than
building them in.

**In the base version:**

1. A company server plus thin device agents: each agent captures its own user's microphone and
   the meeting audio from any app (Teams included), with a visible recording indicator, and
   sends it only to the server. Anonymous blind separation for mixed audio, with post-meeting
   naming by the organiser. No bot yet.
2. Transcription with VAD gating, and anonymous speaker labels within each meeting. No audio
   stored at rest: audio lives in memory only until transcription and speaker separation
   finish, and speaker embeddings are discarded when the meeting ends.
3. Structured extraction of decisions and action items, each tied to transcript timestamps, with
   a verifier that drops anything unsupported. Output is a draft until a person approves it: an
   approved "controlled minutes" state is what counts as a record (section 9).
4. A decision history across meetings for one team or one matter: "show me how this decision
   changed", with every step linked to the words it came from.
5. Consent controls from section 8: policy on which meetings may be transcribed, notice in the
   invite and on every device, a pause button that stops all capture, per-person exclusion,
   a consent log, configurable retention with automatic deletion, legal hold that overrides
   deletion, removal of a person's contributions on request, and export.
6. The install-time probe, which measures each device and the server and picks models and
   capacity from measurement rather than guesswork.
7. Labelling of summaries as AI-generated.
8. No training on customer data, and no telemetry that carries content.
9. An offline installer with model weights included, and signed update bundles. All
   transcription and language-model inference on the server, with no outside fallback.
10. Classification and export-control labels per meeting and per item, and access control that
    uses each user's nationality and authorisation as well as their role, applied to search and
    to the decision trace. An option to refuse to process meetings labelled classified.
11. Separate retention clocks for content, approved records, system logs (at least 180 days in
    India, never containing transcript text) and legal hold, with a fixed precedence and a
    recorded reason for every override. Deletion requests against approved records anonymise the
    person rather than delete the record.
12. Per-entity policy for foreign subsidiaries (default off where the law expects it, notice
    acknowledgement capture, an exportable report of enabled features), and no analytics on
    individuals anywhere.
13. Validated encryption at rest and in transit, a tamper-evident audit log, and support through
    content-free diagnostic bundles and customer-escorted sessions only.

**Deliberately left out of the base version:**

- Meeting bots. They are fragile and getting harder, and they bring platform reviews.
- Named speaker recognition by voice. It is the biggest legal risk, so it comes later as an
  opt-in feature with written consent.
- Any sentiment, engagement or emotion scoring. It is banned in EU workplaces and adds nothing to
  recall.

**Later, once the base version works:** drafting change requests and review actions into PLM
and requirements tools (Teamcenter, Windchill, Polarion, Jama), linked to the transcript
timestamp; running as an add-on to Mattermost or Nextcloud calls; the in-meeting quality
estimate from the probe, once calibrated on labelled meetings;
direct integration with a self-hosted meeting platform (LiveKit or Jitsi first, since both give
per-participant audio with identity);
meeting-room microphone arrays; screen-sharing context; SSO, role-based access and one-year
audit logs; per-matter access control and privilege tagging for lawyers; optional
bots through Zoom RTMS and self-hosted Meet bots (Vexa is Apache-2.0 and could be the starting
point); Hindi and Hinglish support once measured on Indic DiarBench; and signed releases with an
SBOM, which self-hosted buyers ask for in place of the vendor's SOC 2.

## 11. Advantages, drawbacks and risks

### Advantages

1. **An unfilled gap.** Nobody ships self-hosted, platform-independent, speaker-separated
   meeting memory with decision tracing together. Cloud tools cannot go on-prem without changing
   their business, platform tools only cover their own platform, and open-source tools are
   single-user.
2. **The privacy design matches where the law is heading.** No vendor access, no training, no
   stored audio and no persistent voiceprints remove the facts at the centre of the Otter and
   Fireflies cases. "We never have your data" is true by architecture rather than by policy.
3. **Device capture suits where the platforms are going.** Zoom, Meet and Teams restricted bots
   in 2026, which hurts bot-based competitors, while device agents are unaffected and also cover
   in-person meetings.
4. **Per-person microphones in the enterprise design** largely remove speaker separation and the
   voiceprint problem for people running the agent, which were two of the biggest weaknesses of
   a single-recorder design. Remote participants without the agent still need blind separation.
5. **It fits how aerospace audits work.** Auditors follow a part number back through the records
   behind it, losing design rationale is a long-documented problem, and no PLM vendor captures
   meetings. Feeding drafts into PLM puts the product upstream of tools the buyer already owns
   rather than against them.
6. **Buyers for whom confidentiality is a duty.** Aerospace (AS9100 records, often air-gapped
   networks) and law (bar guidance on vetting AI tools) are segments where privacy becomes budget
   rather than preference.
7. **An India head start.** DPDP from May 2027 (with section 7(i) covering internal meetings
   without consent), regulator and court caution about cloud AI, improving open Hindi models,
   local-content purchase preference and the iDEX route, with no credible Indian-language product
   yet.
8. **Low running costs.** The customer pays for compute and runs the servers, so there is no GPU
   bill that grows with users.

### Drawbacks

1. **The core feature is the hardest to get right.** Meeting assistants make grounding errors in
   5 to 15 percent of answers, and the common errors (finality, attribution, order) are what
   decision tracing depends on. Small local models do worse, and there is no public benchmark, so
   one has to be built.
2. **Mixed audio remains weak.** Where there is no per-person microphone (a shared speakerphone,
   external guests), blind separation is only about 80 percent right in hard meetings. Room
   arrays and post-meeting naming reduce this but do not remove it.
3. **Consent friction is permanent.** Not storing audio does not remove the duty to notify, as
   the Granola case shows, and one objector in a shared room can only be excluded after brief
   processing or by pausing.
4. **Teams remains in the call path** until the company moves to a self-hosted platform. The tool
   can keep transcripts in-house, but cannot make Teams calls themselves private.
5. **Strong neighbours.** Mattermost Enterprise Advanced and Nextcloud already transcribe and
   summarise calls on-prem, so per-meeting summaries are commodity for a buyer that adopts either.
   Microsoft now offers India data residency for Teams and Copilot, Meetily (same city, about 31K
   GitHub stars) is heading the same way, and notetakers are being absorbed into larger
   assistants.
6. **Self-hosted software is slower to sell and harder to support,** which is why section 8 limits
   supported configurations and builds support around diagnostic bundles.
7. **Weak evidence on willingness to pay.** Sovereignty is widely rated important but rarely
   budgeted, and there is one lead so far, not a market measurement.
8. **A perfect memory is also evidence.** Stored transcripts are discoverable, so retention,
   exclusion and deletion controls are core work rather than extras.
9. **Screen context raises sensitivity sharply** in export-controlled environments, which is why it
   is deferred and minimised. Drawing reading is also uneven: numbers and title blocks are read
   well, symbols poorly.
10. **The defence environment is demanding.** Air-gapped installs, classification of the server
    and agents, nationality-aware access, vendor vetting and escorted support, and a possible ban
    on microphones in review rooms all add cost, and public-sector buying is slow.
11. **Endpoint friction.** On virtual desktops the agent must run on locked-down thin clients, and
    Mac permissions cannot be granted centrally.

### Summary

The advantages are structural: the law, the platforms and the market are moving towards this
design. The drawbacks are mostly about execution: decision-trace accuracy, mixed-audio speaker
separation, and selling self-hosted software into security-heavy environments. That is the better way round for a small team,
provided the two biggest unknowns are tested cheaply before the rest is built:

1. **Can decision tracing be made trustworthy?** Build a small evaluation set from public
   meetings. The AMI corpus already annotates decisions, which gives a starting point.
2. **Will the design partner pay for it?** A paid pilot with one team answers this far better than
   a survey.

## 12. How this repo fits

The current repo is a reasonable seed for the speech layer, but not for the product.

| Needed | In this repo now |
|---|---|
| Local capture | Linux monitor and Windows Stereo Mix; no macOS, no per-app capture |
| Device agent linked to a server | No; capture and processing currently run in one process |
| Probe (install time) | Partly: the benchmark harness measures speed, memory and WER, but is not yet a device probe |
| Probe (in meeting) | No; faster-whisper confidence values are available but unused |
| Transcription | Yes, with measured WER and VRAM (`benchmarks/RESULTS.md`) |
| Speaker separation | No |
| Structured decision extraction | No |
| Cross-meeting store and query | No |
| Consent, retention, legal hold, audit | No |
| Classification labels, nationality-aware access, approved-minutes state | No |
| Multi-user server | No |

The benchmark harness and the per-utterance results are the most reusable part, because the same
discipline (measure on a public set, report honestly) is what the decision trace will need.

## 13. What I could not verify

- Any credible survey of enterprises banning cloud notetakers.
- AI adoption or spend by Indian law firms.
- Published WER for Hinglish code-switching on open models.
- The Meet Media API's audio stream cap, and Webex bot review requirements.
- Basil for Law's and SafeScribe's on-device and air-gap claims.
- End-to-end processing time for a one-hour meeting on a laptop.
- Whether plain diarization, without persistent embeddings, counts as creating a "voiceprint"
  under BIPA. This is untested, and the Fireflies case may push towards yes.
- Anything specific about the aeronautical company: whether its networks are air-gapped, which
  platform it is moving to, and whether it would pay. These come from one conversation and need
  the design-partner questions in section 7.
- How accurate an in-meeting quality estimate can be. This has to be measured once built.
- Bleed handling between per-person microphones in a shared room. Round two found this is
  research-grade, not standard.
- Whether the 2025 defence security manual restricts microphones or recording in sensitive areas.
  Only the 2014 text could be read.
- Mattermost's speaker attribution, and whether it can transcribe without keeping a recording.
- Whether Zoho, JioMeet or Bharat VC offer on-prem meeting notes. No evidence was found for Zoho.
- Which Indian languages Speechmatics covers on-prem, and Hinglish accuracy for Sarvam and Gnani.
- Whether AS9100 retention counts as "compliance with any law" for DPDP storage limitation.
- An India-specific count of AS9100-certified organisations, and a credible size for India's
  aerospace and defence engineering services market.
