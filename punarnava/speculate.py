"""Faster reading with the original model, same text: the 8-bit model drafts, the original checks.

The original (official) recognizer is slow because it writes one token at a time. The 8-bit GGUF
model reads the same block about 2.5x faster and agrees with it on almost every token. So:

  1. the 8-bit model (llama-server) reads the block: the "draft";
  2. the original model checks many draft tokens in ONE forward pass (assisted generation, greedy);
  3. the first token where the original disagrees is replaced by the original's own choice, and
     drafting resumes from the draft text that follows.

With greedy decoding, the original accepts a draft token only when that token is its own top
choice, so the result is the original model's own reading. The text is the original's, never the
8-bit model's, only the time is shared. (Checking many tokens in one pass uses different
arithmetic order than one at a time, so a true near-tie could in principle tip the other way;
measured on the test pages before this was switched on, see scripts/bench_speculate.py.)
"""
import torch
from transformers.generation.candidate_generator import CandidateGenerator


class DraftCandidateGenerator(CandidateGenerator):
    """Offers the next tokens of a fixed draft, re-aligning after each disagreement."""

    def __init__(self, draft_ids: list[int], prompt_len: int, chunk: int = 48, ngram: int = 3):
        self.draft = draft_ids
        self.prompt_len = prompt_len
        self.chunk = chunk
        self.ngram = ngram
        self.pos = 0            # where in the draft the generated text currently is, if aligned
        self.proposed = 0
        self.accepted = 0

    @property
    def num_drafting_tokens(self):
        return self.chunk

    def _align(self, gen: list[int]) -> int | None:
        """Index into the draft right after the generated text, or None."""
        n = len(gen)
        if n <= len(self.draft) and self.draft[:n] == gen:
            return n
        for k in range(min(self.ngram, n), 0, -1):           # find the last k tokens in the draft
            tail = gen[-k:]
            # search near the expected place first: the draft rarely drifts far
            for start in sorted(range(len(self.draft) - k + 1), key=lambda s: abs(s + k - n)):
                if self.draft[start:start + k] == tail:
                    return start + k
        return None

    def get_candidates(self, input_ids: torch.LongTensor, **kwargs):
        gen = input_ids[0, self.prompt_len:].tolist()
        at = self._align(gen)
        if at is None or at >= len(self.draft):
            return input_ids, None
        nxt = self.draft[at:at + self.chunk]
        self.proposed += len(nxt)
        cand = torch.tensor([nxt], dtype=input_ids.dtype, device=input_ids.device)
        return torch.cat((input_ids, cand), dim=1), None

    def update_candidate_strategy(self, input_ids, scores, num_matches: int):
        self.accepted += int(num_matches)


def generate_with_draft(model, inputs: dict, draft_ids: list[int], max_new_tokens: int,
                        eos_token_id, pad_token_id, chunk: int = 48):
    """model.generate() for ONE sequence, with draft_ids offered as candidates.
    Returns (output ids, stats)."""
    prompt_len = inputs["input_ids"].shape[-1]
    gen = DraftCandidateGenerator(draft_ids, prompt_len, chunk=chunk)
    orig = model._get_candidate_generator
    model._get_candidate_generator = lambda *a, **k: gen
    try:
        with torch.inference_mode():
            out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, use_cache=True,
                                 eos_token_id=eos_token_id, pad_token_id=pad_token_id,
                                 prompt_lookup_num_tokens=chunk)
    finally:
        model._get_candidate_generator = orig
    return out, {"proposed": gen.proposed, "accepted": gen.accepted}
