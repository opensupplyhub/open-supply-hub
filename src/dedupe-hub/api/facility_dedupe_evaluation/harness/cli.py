"""
python -m facility_dedupe_evaluation --help

See harness/README.md for usage.
"""
import argparse
import logging
import os
import sys
from datetime import datetime, timezone
from typing import List, Optional

from facility_dedupe_evaluation.adapters import ADAPTERS
from facility_dedupe_evaluation.harness.dataset import (
    load_dataset,
)
from facility_dedupe_evaluation.harness.report import (
    write_report,
)
from facility_dedupe_evaluation.harness.runner import (
    BASELINE_CONFIG_PATH,
    BASELINE_SPEC,
    DEFAULT_SEEDS,
    MatcherSpec,
    evaluate,
    load_config_file,
)

# src/dedupe-hub/api: the directory that holds this tool next to `app/`.
_SOURCE_ROOT = os.path.realpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 2))


def _git_root(start: str) -> Optional[str]:
    path = start
    while True:
        if os.path.exists(os.path.join(path, '.git')):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _inside(path: str, root: str) -> bool:
    return os.path.commonpath([path, root]) == root


REPORTS_DIR_NAME = 'facility-dedupe-evaluation-reports'


def repo_root() -> str:
    """The repository root, or the dedupe-hub source root when the
    repository is not visible (inside the api-app container only
    src/dedupe-hub/api is mounted)."""
    return _git_root(_SOURCE_ROOT) or _SOURCE_ROOT


def default_out_dir(now: Optional[datetime] = None) -> str:
    """A new directory for this run, in a reports directory that sits next
    to the repository: <parent of repo>/facility-dedupe-evaluation-reports/
    <UTC timestamp>."""
    now = now or datetime.now(timezone.utc)
    return os.path.join(os.path.dirname(repo_root()), REPORTS_DIR_NAME,
                        now.strftime('%Y%m%dT%H%M%SZ'))


def check_out_dir(out_dir: str) -> str:
    """Reports go outside the repository so they are never committed."""
    out = os.path.realpath(out_dir)
    roots = [r for r in (_SOURCE_ROOT, _git_root(_SOURCE_ROOT)) if r]
    for root in roots:
        if _inside(out, root):
            raise SystemExit(
                f'--out {out_dir} is inside {root}. Write reports outside '
                'the repository.')
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m facility_dedupe_evaluation',
        description='Evaluate a facility dedupe matcher against the '
                    'Gazetteer baseline (and legacy, when the dataset has '
                    'legacy confidence) on seeded, facility-grouped '
                    'splits.')
    parser.add_argument('--dataset', required=True,
                        help='path to the labeled pairs file')
    parser.add_argument('--adapter', default='canonical_csv',
                        choices=sorted(ADAPTERS),
                        help='how to read the dataset (default: '
                             'canonical_csv)')
    parser.add_argument('--matcher', required=True,
                        help='candidate matcher as package.module:ClassName')
    parser.add_argument('--matcher-config',
                        help='JSON config file for the candidate matcher')
    parser.add_argument('--baseline', default=BASELINE_SPEC,
                        help='baseline matcher (default: the Gazetteer '
                             'matcher)')
    parser.add_argument('--baseline-config', default=BASELINE_CONFIG_PATH,
                        help='JSON config for the baseline (default: '
                             'matchers/gazetteer/baseline.json)')
    parser.add_argument('--seeds', type=int, nargs='+',
                        default=list(DEFAULT_SEEDS),
                        help='split seeds (default: %(default)s)')
    parser.add_argument('--out',
                        help='output directory, outside the repository '
                             '(default: a new timestamped directory in '
                             f'../{REPORTS_DIR_NAME}/ next to the '
                             'repository)')
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format='%(levelname)s %(name)s: %(message)s')
    out = check_out_dir(args.out or default_out_dir())
    dataset = load_dataset(args.dataset, ADAPTERS[args.adapter])
    results = evaluate(
        dataset,
        candidate=MatcherSpec(args.matcher,
                              load_config_file(args.matcher_config)),
        baseline=MatcherSpec(args.baseline,
                             load_config_file(args.baseline_config)),
        seeds=args.seeds)
    paths = write_report(results, out)
    for path in paths.values():
        print(path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
