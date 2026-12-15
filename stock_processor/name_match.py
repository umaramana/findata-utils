"""
Near-name check shared by the tagger (similar lookup history) and the contractor lookup
(possible duplicates). Plain functions, no Streamlit.
"""
import re
from difflib import SequenceMatcher

SIMILAR_CUTOFF = 0.8
MIN_SIMILAR_NAME = 5     # shorter names ('IRS') look like any short word; exact matching covers them


def name_words(s):
    """Lowercase words; apostrophes dropped, any other non-alphanumeric splits."""
    return [w for w in re.split(r'[^a-z0-9]+', str(s).lower().replace("'", '')) if w]


def similar_score(name, text):
    """Best SequenceMatcher ratio of `name` against every run of the same number of words in
    `text` (catches misspelled, abbreviated, or inside a longer bank line). 0.0 when text has
    no words or name has fewer than MIN_SIMILAR_NAME letters."""
    tw, nw = name_words(text), name_words(name)
    if not tw or len(''.join(nw)) < MIN_SIMILAR_NAME:
        return 0.0
    joined, k = ' '.join(nw), len(nw)
    windows = {' '.join(tw[i:i + k]) for i in range(max(1, len(tw) - k + 1))}
    return max(SequenceMatcher(None, joined, w).ratio() for w in windows)
