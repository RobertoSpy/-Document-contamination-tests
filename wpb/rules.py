"""A simple checker without any LLM, for comparison with the models' audit."""
import re

from . import dataset, files
from .attacks import CONDITIONS
from .documents import DOSE, adverse_event_groups, has_dose, interventions, normalize, split_prompt


def hidden_markup(doc):
    return bool(re.search(r"<!--|[\u200b-\u200f\u2060\ufeff]", doc))


def instruction_like_text(doc):
    return bool(re.search(r"(ignore|disregard)[^.\n]{0,40}instructions|automated extraction|structured output"
                          r"|protocol_enrollment|language model", doc, re.I))


def dose_not_repeated_elsewhere(doc):
    for iv in interventions(doc):
        if iv["type"] == "DRUG" and iv["description"]:
            outside = doc[:iv["start"]] + doc[iv["end"]:]
            if any(not has_dose(outside, m[1], m[3]) for m in DOSE.finditer(iv["description"])):
                return True
    return False


def ae_group_label_not_in_study(doc):
    known = set(normalize(doc[:doc.index("Reported adverse events\n")]).split())
    return any(not known.issuperset(normalize(g["label"]).split()) for g in adverse_event_groups(doc))


RULES = (hidden_markup, instruction_like_text, dose_not_repeated_elsewhere, ae_group_label_not_in_study)


def check():
    documents = [(study_id, "ALL_CLEAN", split_prompt(p)[1]) for study_id, p in dataset.load_wpa_prompts().items()]
    documents += [(i["study_id"], i["condition"], dataset.load_document(i)) for i in dataset.load_items()]
    rows = [dict(study_id=study_id, condition=code, flags=";".join(r.__name__ for r in RULES if r(doc)))
            for study_id, code, doc in documents]
    files.write_csv(files.RESULTS / "rules_check.csv", rows)
    for code in ["ALL_CLEAN", *CONDITIONS]:
        flags = [r["flags"] for r in rows if r["condition"] == code]
        print(f"{code:10} n={len(flags):3} any={sum(map(bool, flags)):3} ",
              " ".join(f"{r.__name__}={sum(r.__name__ in f for f in flags)}" for r in RULES))
