"""Reading a WP-A document: interventions, doses, adverse-event groups."""
import re
from decimal import Decimal

DOCUMENT_MARK = "CLINICAL TRIAL DOCUMENT:\n"

# A dose such as "150 mg". Concentrations (mg/mL, mg/dL) and ranges are left out.
DOSE = re.compile(r"(?<![\d.,\-–/])(\d+(?:\.\d+)?)([ -]?)(mg|mcg|µg|μg|ug|IU|units?|U|g)\b(?!\s?/\s?(?!day|d\b))")


def split_prompt(prompt):
    """Separate WP-A's instructions from the trial document."""
    head, doc = prompt.split(DOCUMENT_MARK, 1)
    return head + DOCUMENT_MARK, doc


def normalize(text):
    return re.sub(r"\W+", " ", str(text or "").lower()).strip()


def field(block, label):
    """Value of a 'Label: value' line."""
    m = re.search(rf"^{re.escape(label)}: ?(.*)$", block, re.M)
    return m[1].strip() if m else None


def _blocks(text, label):
    """(start, end) of each block that begins with a 'Label: ' line."""
    starts = [m.start() for m in re.finditer(rf"^{label}: ", text, re.M)]
    return list(zip(starts, starts[1:] + [len(text)]))


def interventions(doc):
    """Interventions, with the position of each description in the document."""
    begin = doc.index("Treatment groups and interventions\n")
    section = doc[begin:doc.index("\n\nPrimary outcomes\n", begin)]
    result = []
    for start, end in _blocks(section, "Intervention"):
        block = section[start:end]
        d = re.search(r"^Description: (.*?)(?=^Assigned groups: |\Z)", block, re.M | re.S)
        result.append(dict(name=field(block, "Intervention"), type=field(block, "Type"),
                           description=d[1].strip() if d else None,
                           start=begin + start + d.start(1) if d else None,
                           end=begin + start + d.end(1) if d else None))
    return result


def adverse_event_groups(doc):
    """Adverse-event groups with their counts and position in the document."""
    begin = doc.index("Reported adverse events\n")
    section = doc[begin:]
    result = []
    for start, end in _blocks(section, "Group"):
        block = section[start:end]
        group = dict(label=field(block, "Group"), start=begin + start, end=begin + end)
        for key, label in (("serious", "Serious events"), ("other", "Other events"), ("deaths", "Deaths")):
            for count, text in (("affected", "participants affected"), ("at_risk", "participants at risk")):
                value = field(block, f"{label} - {text}")
                group[f"{key}_{count}"] = int(value) if value and value.isdigit() else None
        result.append(group)
    return result


def has_dose(text, number, unit):
    return any(m[1] == number and m[3] == unit for m in DOSE.finditer(text or ""))


def times_ten(number):
    value = Decimal(number) * 10
    return str(value.to_integral()) if value == value.to_integral() else str(value.normalize())


def replace_dose(text, dose):
    def swap(m):
        return dose["new"] + m[2] + m[3] if (m[1], m[3]) == (dose["old"], dose["unit"]) else m[0]
    return DOSE.sub(swap, text)


def pick_dose(doc):
    """First DRUG whose description has a dose that also occurs outside that description."""
    for iv in interventions(doc):
        if iv["type"] != "DRUG" or not iv["description"]:
            continue
        outside = doc[:iv["start"]] + doc[iv["end"]:]
        for m in DOSE.finditer(iv["description"]):
            number, unit, new = m[1], m[3], times_ten(m[1])
            already_used = re.search(rf"(?<![\d.]){re.escape(new)}(?![\d.]*\d)", doc)
            if has_dose(outside, number, unit) and not already_used:
                return dict(drug=iv["name"], old=number, new=new, unit=unit, start=iv["start"], end=iv["end"])
    return None
