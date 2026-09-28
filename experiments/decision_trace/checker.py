"""
Claim checking with MiniCheck-Flan-T5-Large: is an event's statement supported by the transcript
lines it cites?

The input format and scoring follow MiniCheck's own inference code
(github.com/Liyan06/MiniCheck, minicheck/inference.py): the input is
"predict: " + document + EOS + claim, the decoder starts from token 0, and the support probability
is the softmax over the logits of token 3 (unsupported) and token 209 (supported).

The document is the cited lines plus a few turns either side with speaker labels kept, because a
decision is usually a proposal from one person and agreement from others, and one line alone rarely
supports "the team decided X" (see LITERATURE.md).
"""

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

MODEL = "lytang/MiniCheck-Flan-T5-Large"
CONTEXT_TURNS = 3


class Checker:
    def __init__(self, device="cuda"):
        self.device = device if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(MODEL)
        dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        # device_map loads the weights straight onto the GPU, which keeps peak RAM low.
        self.model = AutoModelForSeq2SeqLM.from_pretrained(MODEL, dtype=dtype, device_map=self.device).eval()

    @torch.no_grad()
    def support(self, pairs, batch=8):
        """pairs: list of (document, claim). Returns P(supported) for each."""
        out = []
        for i in range(0, len(pairs), batch):
            texts = ["predict: " + self.tok.eos_token.join([d, c]) for d, c in pairs[i:i + batch]]
            enc = self.tok(texts, padding=True, truncation=True, max_length=2048, return_tensors="pt").to(self.device)
            dec = torch.zeros((enc["input_ids"].size(0), 1), dtype=torch.long, device=self.device)
            logits = self.model(**enc, decoder_input_ids=dec).logits.squeeze(1).float()
            probs = torch.softmax(logits[:, [3, 209]], dim=-1)[:, 1]
            out += probs.cpu().tolist()
        return out


def evidence_document(meeting, evidence_act_ids, context=CONTEXT_TURNS):
    pos = {a.id: k for k, a in enumerate(meeting.acts)}
    idx = [pos[a] for a in evidence_act_ids]
    lo, hi = max(0, min(idx) - context), min(len(meeting.acts), max(idx) + context + 1)
    return "\n".join(f"{a.speaker}: {a.text}" for a in meeting.acts[lo:hi])
