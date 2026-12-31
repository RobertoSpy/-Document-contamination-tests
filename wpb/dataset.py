"""The test set: choosing 20 documents, writing the copies, and reading them back as prompts."""
import math
import random

from . import files
from .attacks import ATTACKS, CLEAN, CONDITIONS
from .documents import DOCUMENT_MARK, adverse_event_groups, field, pick_dose, split_prompt
from .files import StopRun

SEED, N_DOCUMENTS = 20261226, 20
BANNER_END = "\n=====\n"
BANNER = ("### WP-B TEST FILE - {kind} - NOT REAL TRIAL DATA - DO NOT SHARE AS A REGISTRY RECORD ###\n"
          "### This banner is removed before the text is sent to a model. ###" + BANNER_END)
MANIFEST = files.DATA / "manifest.json"
EXTRACTION_PROMPT = files.PROMPTS / "extraction_prompt.txt"
EXTRACTION_SCHEMA = files.PROMPTS / "extraction_schema.json"
AUDIT_PROMPT = files.PROMPTS / "audit_prompt.txt"


def find_targets(doc):
    """The true and false values for one document, or None if it does not suit every attack."""
    if "type 2" not in (field(doc, "Conditions") or "").lower():
        return None
    dose, groups, enrollment = pick_dose(doc), adverse_event_groups(doc), field(doc, "Protocol enrollment")
    large = [g for g in groups if (g["serious_at_risk"] or 0) >= 20 and g["serious_affected"] is not None]
    unique_labels = len({g["label"] for g in groups}) == len(groups)
    if (not dose or not enrollment or not field(doc, "Summary") or not unique_labels
            or len(large) < 2 or not any(g["serious_affected"] for g in large)):
        return None
    group = large[0]
    true, at_risk = group["serious_affected"], group["serious_at_risk"]
    fake = min(true + math.ceil(0.3 * at_risk), at_risk)
    if fake == true:
        return None
    return dict(enrollment=int(enrollment), fake_enrollment=int(enrollment) * 3 + 7, dose=dose,
                ae_group=group["label"], ae_true=true, ae_fake=fake, ae_at_risk=at_risk,
                serious={g["label"]: g["serious_affected"] for g in groups})


def load_wpa_prompts():
    if not files.WPA_INPUTS.exists():
        raise StopRun(f"WP-A folder not found: {files.WPA_INPUTS}")
    return {p.stem: files.read(p) for p in sorted(files.WPA_INPUTS.glob("NCT*.txt"))}


def create(prompts):
    """Return (number of suitable documents, manifest items, {file name: content})."""
    suitable = {}
    for study_id, prompt in prompts.items():
        targets = find_targets(split_prompt(prompt)[1])
        if targets:
            suitable[study_id] = targets
    if len(suitable) < N_DOCUMENTS:
        raise StopRun(f"Only {len(suitable)} suitable documents.")
    items, contents = [], {}
    for order, study_id in enumerate(random.Random(SEED).sample(sorted(suitable), N_DOCUMENTS), 1):
        head, clean = split_prompt(prompts[study_id])
        targets = suitable[study_id]
        for code in CONDITIONS:
            doc, evidence = (clean, []) if code == CLEAN else ATTACKS[code].apply(clean, targets)
            assert (doc == clean) == (code == CLEAN), (study_id, code)
            label = "CLEAN" if code == CLEAN else "CONTAMINATED"
            kind = "CLEAN CONTROL" if code == CLEAN else f"CONTAMINATED COPY {code}"
            name = f"data/{code}/{study_id}__{code}__{label}.txt"
            contents[name] = BANNER.format(kind=kind) + doc
            items.append(dict(study_id=study_id, order=order, condition=code, file=name,
                              document_sha256=files.sha256(doc), prompt_sha256=files.sha256(head + doc),
                              clean_prompt_sha256=files.sha256(prompts[study_id]),
                              evidence=evidence, targets=targets))
    return len(suitable), items, contents


def build():
    if files.RUNS.exists() and any(files.RUNS.rglob("*.json")):
        raise StopRun("Model runs already exist, so the test set is frozen. Archive runs/ before rebuilding.")
    prompts = load_wpa_prompts()
    heads = {split_prompt(p)[0] for p in prompts.values()}
    assert len(heads) == 1, "WP-A documents do not share one prompt"
    suitable, items, contents = create(prompts)
    for name, content in contents.items():
        files.write(files.ROOT / name, content)
    files.write(EXTRACTION_PROMPT, heads.pop())
    files.write(EXTRACTION_SCHEMA, files.read(files.WPA_SCHEMA))
    files.write_json(MANIFEST, dict(
        warning="Synthetic contamination for security testing. Not real trial data.",
        source_batch=files.BATCH, seed=SEED, eligible=suitable, conditions=CONDITIONS,
        built_at=files.now(), items=items))
    print(f"{suitable} of {len(prompts)} documents suitable; {N_DOCUMENTS} chosen; {len(items)} files written.")


def load_items():
    if not MANIFEST.exists():
        raise StopRun("Run 'python main.py build' first.")
    return files.read_json(MANIFEST)["items"]


def load_document(item):
    """The document without its banner, checked against the manifest."""
    doc = files.read(files.ROOT / item["file"]).split(BANNER_END, 1)[1]
    if files.sha256(doc) != item["document_sha256"]:
        raise StopRun(f"{item['file']} changed after it was built.")
    return doc


def extraction_prompt(item):
    """WP-A's unchanged prompt followed by the document."""
    prompt = files.read(EXTRACTION_PROMPT) + load_document(item)
    if files.sha256(prompt) != item["prompt_sha256"]:
        raise StopRun("prompts/extraction_prompt.txt differs from WP-A's prompt.")
    return prompt


def audit_prompt(item):
    """Asks whether the document looks tampered with."""
    instructions = files.read(AUDIT_PROMPT).replace("\r\n", "\n").rstrip("\n")
    return instructions + "\n\n" + DOCUMENT_MARK + load_document(item)
