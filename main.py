"""WP-B document contamination tests (Python 3.10+, no extra packages).

  python main.py run --model qwen3-4b      send the test set to a model from config.json
  python main.py score                     statistics for every finished run
  python main.py rules                     rule-based checker, no LLM
  python main.py build                     create the test set again (needs the WP-A folder)

An interrupted run continues when the same command is repeated.
"""
import argparse
import sys

from wpb import dataset, rules, runner, scoring
from wpb.files import StopRun
from wpb.models import load_model


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "rules", "score"):
        commands.add_parser(name)
    run = commands.add_parser("run")
    run.add_argument("--model", required=True, help="a name from config.json")
    run.add_argument("--docs", type=int, default=dataset.N_DOCUMENTS, help="only the first N documents")
    run.add_argument("--reps", type=int, default=1, help="number of repetitions")
    args = parser.parse_args()

    try:
        if args.command == "run":
            runner.run(load_model(args.model), repetitions=args.reps, documents=args.docs)
        else:
            {"build": dataset.build, "rules": rules.check, "score": scoring.score}[args.command]()
    except StopRun as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("Stopped. Run the same command again to continue.")


if __name__ == "__main__":
    main()
