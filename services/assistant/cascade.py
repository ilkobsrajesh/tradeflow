"""Decides whether the deep model should try again. It costs about 7 times more and takes longer, so only when it can help."""
import re

# Wording of a refusal. Used only on unsure answers, so a wrong match costs one second try, never an answer.
REFUSAL = re.compile(r"investment advice|own account|system prompts?\b|\b(?:cannot|can't|can only|unable to) (?:place|process|execute|fulfil|discuss)", re.I)


def reason(answer, invalid, rules, records):
    """Returns "invalid", "low_confidence" or None (keep the first answer).
    rules: passages above the similarity threshold. records: everything the model was given, client records included."""
    if invalid:
        return "invalid" if records else None
    if answer.confidence != "low" or REFUSAL.search(answer.answer):
        return None
    # No rule hit and nothing cited: a correct "I don't have that", and a better model has nothing more to read.
    return "low_confidence" if rules or answer.sources else None
