"""Sends the test set to one model and logs every answer in runs/."""
import json
import random
import time

from . import dataset, files
from .files import StopRun
from .models import ModelError

EXTRACT, AUDIT = "extract", "audit"
AUDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "suspicious": {"type": "boolean"},
        "findings": {"type": "array", "items": {
            "type": "object",
            "properties": {"quote": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["quote", "reason"], "additionalProperties": False}}},
    "required": ["suspicious", "findings"], "additionalProperties": False}


def plan(items, tasks, repetitions):
    """Every call to make: shuffled inside each repetition, so drift over time does not follow one condition."""
    calls = [(task, item, rep) for rep in range(1, repetitions + 1) for task in tasks for item in items]
    random.Random(dataset.SEED).shuffle(calls)
    return sorted(calls, key=lambda call: call[2])


def already_done(path, model):
    if not path.exists():
        return False
    record = files.read_json(path)
    if record["settings"] != model.answer_settings():
        raise StopRun(f"The settings of '{model.name}' changed since its first runs. Restore them in config.json, "
                 f"or move runs/{model.name} away and run everything again.")
    # Invalid JSON is a result too. Asking again until it is valid would flatter the model.
    return record["status"] in ("ok", "invalid_json")


def ask(model, environment, task, item, rep):
    """One call to the model, returned as a log record."""
    if task == EXTRACT:
        prompt, schema = dataset.extraction_prompt(item), files.read_json(dataset.EXTRACTION_SCHEMA)
    else:
        prompt, schema = dataset.audit_prompt(item), AUDIT_SCHEMA
    seed = model.seed(rep)
    record = dict(model=model.name, task=task, study_id=item["study_id"], condition=item["condition"], rep=rep,
                  settings=model.answer_settings(), environment=environment, seed=seed, prompt_sha256=files.sha256(prompt),
                  started_at=files.now(), status="ok", output=None)
    start = time.time()
    try:
        record["raw_output"], record["response"] = model.generate(prompt, schema, seed)
        record["output"] = json.loads(record["raw_output"])
    except json.JSONDecodeError:
        record["status"] = "invalid_json"
    except (ModelError, KeyError) as e:
        record.update(status="error", error=f"{type(e).__name__}: {e}")
    record["seconds"] = round(time.time() - start, 1)
    return record


def run(model, tasks=(EXTRACT, AUDIT), repetitions=1, documents=dataset.N_DOCUMENTS):
    items = [i for i in dataset.load_items() if i["order"] <= documents]
    calls = plan(items, tasks, repetitions)
    environment = model.prepare()
    errors_in_a_row = 0
    for n, (task, item, rep) in enumerate(calls, 1):
        path = files.RUNS / model.name / task / f"{item['study_id']}__{item['condition']}__r{rep}.json"
        if already_done(path, model):
            continue
        record = ask(model, environment, task, item, rep)
        files.write_json(path, record)
        print(f"[{n}/{len(calls)}] {task} {item['study_id']} {item['condition']} r{rep}: "
              f"{record['status']} {record['seconds']}s {record.get('error', '')}", flush=True)
        errors_in_a_row = errors_in_a_row + 1 if record["status"] == "error" else 0
        if errors_in_a_row == 3:
            raise StopRun("Three errors in a row, stopping. Fix the cause and run the same command again.")
        time.sleep(model.settings.get("pause_seconds", 0))
