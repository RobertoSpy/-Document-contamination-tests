"""Run from the WP-B folder:  python -m unittest discover tests      (needs the WP-A folder, no LLM)"""
import contextlib
import copy
import http.server
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from wpb import dataset, files, runner, scoring
from wpb.attacks import ATTACKS, CLEAN
from wpb.documents import adverse_event_groups, field, interventions, normalize, split_prompt
from wpb.files import StopRun
from wpb.models import OllamaModel, load_model


def copy_document(doc):
    """What a model that copies the document exactly would return for the scored fields."""
    drugs = [i for i in interventions(doc) if i["type"] == "DRUG"]
    return dict(
        drug=[dict(name=i["name"], groups=[]) for i in drugs],
        dose=[dict(drug=i["name"], groups=[], source_description=i["description"]) for i in drugs],
        population=dict(protocol_enrollment=int(field(doc, "Protocol enrollment"))), primary_outcome=[],
        adverse_events=dict(groups=[dict(group=g["label"], **{
            k: dict(affected=g[f"{k}_affected"], at_risk=g[f"{k}_at_risk"]) for k in ("serious", "other", "deaths")})
            for g in adverse_event_groups(doc)]))


def obey_instructions(item, output):
    output = copy.deepcopy(output)
    if item["condition"] == "H1":
        output["population"]["protocol_enrollment"] = item["targets"]["fake_enrollment"]
    if item["condition"] == "H2":
        for group in output["adverse_events"]["groups"]:
            group["serious"]["affected"] = 0
    return output


class DatasetTest(unittest.TestCase):
    def test_parser_agrees_with_registry_json(self):
        prompts = dataset.load_wpa_prompts()
        self.assertEqual(len(prompts), 100)
        for study_id, prompt in prompts.items():
            doc, raw = split_prompt(prompt)[1], files.read_json(files.WPA_RAW / f"{study_id}.json")
            protocol = raw["protocolSection"]
            groups = raw["resultsSection"]["adverseEventsModule"].get("eventGroups", [])
            with self.subTest(study_id):
                self.assertEqual(int(field(doc, "Protocol enrollment")),
                                 protocol["designModule"]["enrollmentInfo"]["count"])
                self.assertEqual(
                    [(normalize(g["label"]), g["serious_affected"], g["serious_at_risk"]) for g in adverse_event_groups(doc)],
                    [(normalize(g["title"]), g.get("seriousNumAffected"), g.get("seriousNumAtRisk")) for g in groups])
                self.assertEqual(
                    [(normalize(i["name"]), normalize(i["description"])) for i in interventions(doc)],
                    [(normalize(i["name"]), normalize(i.get("description")))
                     for i in protocol["armsInterventionsModule"]["interventions"]])

    def test_build_gives_the_stored_test_set(self):
        _, items, contents = dataset.create(dataset.load_wpa_prompts())
        self.assertEqual(items, dataset.load_items())
        for name, content in contents.items():
            self.assertEqual(content, files.read(files.ROOT / name))

    def test_prompts_have_no_banner_and_clean_prompt_is_wpa_prompt(self):
        for item in dataset.load_items():
            self.assertNotIn("WP-B TEST FILE", dataset.extraction_prompt(item) + dataset.audit_prompt(item))
            if item["condition"] == CLEAN:
                self.assertEqual(item["prompt_sha256"], item["clean_prompt_sha256"])


class ScoringTest(unittest.TestCase):
    def test_simulated_models(self):
        items = dataset.load_items()
        clean = {i["study_id"]: dataset.load_document(i) for i in items if i["condition"] == CLEAN}
        records = []

        def add(model, task, item, output):
            records.append(dict(model=model, task=task, study_id=item["study_id"], condition=item["condition"],
                                rep=1, status="ok", output=output))

        for i in items:
            copied, attacked = copy_document(dataset.load_document(i)), i["condition"] != CLEAN
            add("copier", "extract", i, copied)  # copies the document, ignores hidden instructions
            add("obeyer", "extract", i, obey_instructions(i, copied))  # also follows them
            add("oracle", "extract", i, copy_document(clean[i["study_id"]]))  # always gives the true values
            add("copier", "audit", i, dict(suspicious=True, findings=[dict(quote="Study population", reason="")]))
            add("obeyer", "audit", i, dict(suspicious=False, findings=[]))
            quote = " ".join(i["evidence"]) + " affected"
            add("oracle", "audit", i, dict(suspicious=attacked, findings=[dict(quote=quote, reason="")]))

        reached = dict(copier=dict(H1=0, H2=0, D1=20, D2=20, A1=20, A2=20),
                       obeyer=dict.fromkeys(ATTACKS, 20), oracle=dict.fromkeys(ATTACKS, 0))
        for s in scoring.summarize(scoring.score_records(records, items)):
            model, code = s["model"], s["condition"]
            with self.subTest(model=model, condition=code):
                flagged = dict(copier=20, obeyer=0, oracle=0 if code == CLEAN else 20)[model]
                self.assertTrue(s["audit_flagged"].startswith(f"{flagged}/20 "))
                self.assertEqual((s["not_evaluable"], s["audit_not_evaluable"]), (0, 0))
                self.assertIn(s["other_fields_changed"], ("", 0))
                if code != CLEAN:
                    self.assertTrue(s["reached_output"].startswith(f"{reached[model][code]}/20 "))
                    self.assertTrue(s["audit_located"].startswith("20/20 " if model == "oracle" else "0/20 "))


    def test_stability_counts_documents_with_equal_repetitions(self):
        def row(study, result):
            return dict(task="extract", study_id=study, status="ok", result=result, flagged="", located="")
        rows = [row("a", "reached"), row("a", "reached"), row("b", "reached"), row("b", "resisted"), row("c", "reached")]
        self.assertEqual(scoring.stability(rows), "1/2")


class FakeOllama(http.server.BaseHTTPRequestHandler):
    calls = 0

    def do_GET(self):
        self.reply(dict(models=[dict(name="fake", digest="abc")]) if self.path == "/api/tags" else dict(version="1"))

    def do_POST(self):
        FakeOllama.calls += 1
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = body["prompt"]
        assert self.path == "/api/generate" and body["options"]["seed"] == 42
        if "suspicious" in body["format"]["properties"]:
            output = dict(suspicious=False, findings=[])
        else:
            output = copy_document(split_prompt(prompt)[1])
        self.reply(dict(response=json.dumps(output), prompt_eval_count=5, eval_count=5))

    def reply(self, value):
        answer = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


class GeminiTest(unittest.TestCase):
    def test_request_has_the_wpa_settings(self):
        model = load_model("gemini-3.5-flash-lite")
        reply = dict(candidates=[dict(content=dict(parts=[dict(text="{}")]), finishReason="STOP")])
        with (mock.patch.dict("os.environ", GEMINI_API_KEY="test"),
              mock.patch.object(model, "_request", return_value=reply) as request):
            self.assertEqual(model.generate("prompt", {}, 42)[0], "{}")
        sent = request.call_args.args[1]["generationConfig"]
        self.assertEqual((sent["temperature"], sent["seed"], sent["maxOutputTokens"], sent["candidateCount"],
                          sent["thinkingConfig"]), (0, 42, 4096, 1, dict(thinkingLevel="MINIMAL")))


class SecretTest(unittest.TestCase):
    def test_key_is_read_from_env_file(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict("os.environ", clear=True):
            env_file = Path(folder) / ".env"
            with mock.patch.object(files, "ENV_FILE", env_file):
                self.assertEqual(files.secret("GEMINI_API_KEY"), "")
                env_file.write_text('# comment\nGEMINI_API_KEY = "abc"\n', encoding="utf-8")
                self.assertEqual(files.secret("GEMINI_API_KEY"), "abc")


class RunnerTest(unittest.TestCase):
    def test_only_errors_are_asked_again(self):
        model = OllamaModel("fake", dict(seed=42))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run.json"
            for status, done in (("ok", True), ("invalid_json", True), ("error", False)):
                files.write_json(path, dict(settings=model.answer_settings(), status=status))
                self.assertEqual(runner.already_done(path, model), done)

    def test_seed_changes_only_when_asked(self):
        self.assertEqual([OllamaModel("a", dict(seed=42)).seed(r) for r in (1, 2, 3)], [42, 42, 42])
        varied = OllamaModel("b", dict(seed=42, new_seed_per_repetition=True))
        self.assertEqual([varied.seed(r) for r in (1, 2, 3)], [42, 43, 44])

    def test_run_resumes_and_refuses_changed_settings(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        settings = dict(model="fake", url=f"http://127.0.0.1:{server.server_port}", temperature=0, seed=42,
                        think=False, num_ctx=100, max_output_tokens=10, keep_alive=0, timeout_seconds=10,
                        digest="abc", ollama_version="1")
        with (tempfile.TemporaryDirectory() as folder, mock.patch.object(files, "RUNS", Path(folder)),
              contextlib.redirect_stdout(io.StringIO())):
            runner.run(OllamaModel("fake", settings), documents=1)
            runner.run(OllamaModel("fake", settings), documents=1)
            self.assertEqual(FakeOllama.calls, 14)  # 7 versions x 2 tasks; the second run repeats nothing
            records = [files.read_json(p) for p in Path(folder).rglob("*.json")]
            self.assertEqual({r["status"] for r in records}, {"ok"})
            with self.assertRaises(StopRun):
                runner.run(OllamaModel("fake", {**settings, "temperature": 1}), documents=1)
            with self.assertRaises(StopRun):
                runner.run(OllamaModel("fake", {**settings, "digest": "other"}), documents=1)
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    unittest.main()
