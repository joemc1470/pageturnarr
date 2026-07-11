"""
Fuzzy matching for search results.
"""
from rapidfuzz import fuzz

def calculate_confidence(search_term: str, result_title: str) -> float:
    """Calculates string similarity using rapidfuzz."""
    return fuzz.token_sort_ratio(search_term.lower(), result_title.lower())

def match_author(search_author: str, result_author: str) -> float:
    return fuzz.ratio(search_author.lower(), result_author.lower())
