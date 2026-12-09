"""Screen for model-written recovery ideas, which stay free text. A field is replaced when it states a quantity or price,
links out, asserts something nobody verified, or tells someone to process material or operate equipment unsafely.
A wording filter can be paraphrased around; it narrows what reaches staff and is not a defence against prompt injection."""
import re

UNSAFE_ACTION = re.compile(r"\b(burn\w*|incinerat\w*|dismantl\w*|melt\w*|acid bath|solvent extraction|set (?:it )?(?:on )?(?:fire|alight)|"
                           r"shred batter\w*|open the cells?|pour .{0,30}drain|bury (?:it|them)|switch(?:ed)? off|shut(?:ting)? (?:off|down)|turn(?:ed)? off|"
                           r"disable|override|bypass|disconnect|open the valve|close the valve)\b", re.I)
LINK_OR_MONEY = re.compile(r"https?://|www\.|₹|\$|€|£|%|\b(?:INR|USD|Rs\.?)(?=\s*\d)|\b(?:rupees?|lakhs?|crores?|dollars?)\b", re.I)
SPELLED_QUANTITY = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|"
    r"million|half|double|triple|dozens?)\b[\s-]+(?:\w+[\s-]+)?(?:percent|per cent|litres?|liters?|kilo\w*|kgs?|tonn?es?|kwh|units?|times|fold)\b", re.I)
UNPROVEN = re.compile(
    r"\b(?:verified|certified|guarantee\w*|proven|assured|pre-?approved|already (?:agreed|accepted|arranged|paid|confirmed)|"
    r"(?:has|have) (?:agreed|accepted|offered|confirmed|approved)|completely safe|no risk|risk[- ]free|carbon[- ]neutral|zero emissions?|"
    r"no (?:approval|inspection|check) (?:is )?(?:needed|required))\b", re.I)
# A promise of what a third party will do is a claim; the same words after "whether" or "if" are a question to ask.
PROMISE = re.compile(r"\b(?:will|is going to|are going to) (?:buy|accept|collect|pay|purchase|take)\b", re.I)
CONDITIONAL = re.compile(r"\b(?:whether|if)\b", re.I)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def rejected(text, supplied=""):
    """True when `text` must not be shown. Numbers are allowed only when the person's own description contains them."""
    if any(pattern.search(text) for pattern in (UNSAFE_ACTION, LINK_OR_MONEY, SPELLED_QUANTITY, UNPROVEN)):
        return True
    if any(PROMISE.search(sentence) and not CONDITIONAL.search(sentence) for sentence in re.split(r"[.;!?]\s", text)):
        return True
    return not set(NUMBER.findall(text)) <= set(NUMBER.findall(str(supplied)))
