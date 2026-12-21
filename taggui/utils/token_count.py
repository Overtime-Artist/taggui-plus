"""Cached CLIP token counts of caption texts.

Tokenizing is slow (about 0.6 ms per fully tagged caption), and the Images
filter, the token count sort and the Image Tags pane can each need the count
of every caption in the directory. A count only depends on the caption text,
so it is cached by text and never goes stale.
"""
from transformers import PreTrainedTokenizerBase

_MAX_CACHED_CAPTIONS = 200_000
_BATCH_SIZE = 1000

_token_counts: dict[str, int] = {}
_cached_tokenizer: PreTrainedTokenizerBase | None = None


def _use_tokenizer(tokenizer: PreTrainedTokenizerBase):
    global _cached_tokenizer
    if tokenizer is not _cached_tokenizer:
        _token_counts.clear()
        _cached_tokenizer = tokenizer


def _store(caption: str, input_ids: list[int]):
    if len(_token_counts) >= _MAX_CACHED_CAPTIONS:
        _token_counts.clear()
    # Subtract 2 for the `<|startoftext|>` and `<|endoftext|>` tokens.
    _token_counts[caption] = len(input_ids) - 2


def count_tokens(tokenizer: PreTrainedTokenizerBase, caption: str) -> int:
    _use_tokenizer(tokenizer)
    token_count = _token_counts.get(caption)
    if token_count is None:
        _store(caption, tokenizer(caption).input_ids)
        token_count = _token_counts[caption]
    return token_count


def cache_token_counts(tokenizer: PreTrainedTokenizerBase, captions):
    """Count the uncached `captions` in batches, which is several times
    faster than one at a time."""
    _use_tokenizer(tokenizer)
    missing_captions = list(dict.fromkeys(
        caption for caption in captions if caption not in _token_counts))
    for start in range(0, len(missing_captions), _BATCH_SIZE):
        batch = missing_captions[start:start + _BATCH_SIZE]
        for caption, input_ids in zip(batch, tokenizer(batch).input_ids):
            _store(caption, input_ids)
