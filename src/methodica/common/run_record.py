import json
import subprocess
from pathlib import Path


def git_state():
    repo = Path(__file__).parent
    try:
        commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        changes = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return commit, bool(changes)


def run_config(run_id, fwd_ret, parameters):
    git_commit, git_dirty = git_state()
    return {
        "run_id": run_id,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "data": {"sample": "fit", "start": str(fwd_ret.index[0].date()), "end": str(fwd_ret.index[-1].date()), "bars": len(fwd_ret)},
        **parameters,
    }


def save_json(run_dir, name, content):
    if run_dir is None:
        return
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / name).write_text(json.dumps(content, indent=4, ensure_ascii=False))
