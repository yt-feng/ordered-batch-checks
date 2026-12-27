"""Owner-dispatched downstream compatibility check for ordered_batch.

There is no user-supplied command. Both consumer and fixture commits are
pinned. The consumer owns the fixtures, assertions, and encrypted report.
The only permitted write is a fast-forward to its private report branch.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

def main(root):
    if (os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or
        os.environ["GITHUB_REF"] != "refs/heads/main" or
        os.environ["GITHUB_REPOSITORY_OWNER"] != os.environ["GITHUB_ACTOR"] or
        os.environ["GITHUB_RUN_ATTEMPT"] != "1"):
        raise ValueError
    os.umask(0o077)
    config = json.loads(os.environ.pop("SETTINGS"))
    fixture = os.environ.pop("FIXTURE")
    key = root / "key"
    key.write_text(os.environ.pop("HOST_KEY").strip() + "\n")
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", config["name"]):
        raise ValueError
    if not all(re.fullmatch("[0-9a-f]{40}", config[k]) for k in ("code","data","library","reports")):
        raise ValueError
    if not re.fullmatch("[a-z0-9-]+", config["branch"]) or not re.fullmatch(r"[a-z_]+/[a-z_]+", config["path"]):
        raise ValueError
    if config["library"] != os.environ["GITHUB_SHA"]:
        raise ValueError
    remote = "git@github.com:" + owner + "/" + config["name"] + ".git"
    known = root / "known_hosts"
    with urlopen("https://api.github.com/meta", timeout=20) as response:
        keys = json.loads(response.read(4000000))["ssh_keys"]
    known.write_text("".join("github.com " + k + "\n" for k in keys))
    base = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    git_env = dict(base, GIT_SSH_COMMAND=f"ssh -i {key} -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={known}")
    def run(cwd, env, *args, timeout=120):
        subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    def checkout(label):
        dest = root / label
        dest.mkdir()
        run(dest, git_env, "git", "init", "-q")
        run(dest, git_env, "git", "fetch", "-q", "--depth=1", remote, config[label])
        run(dest, git_env, "git", "checkout", "-q", "--detach", config[label])
        return dest
    print("Checking pinned revisions", flush=True)
    code = checkout("code")
    checkout("data")
    reports = checkout("reports")
    print("Installing consumer dependencies", flush=True)
    run(code, base, sys.executable, "-m", "pip", "install", "-r", "requirements-ci.txt", timeout=240)
    suite = dict(base, PYTHONPATH=str(Path.cwd()), RUNNER_TEMP=str(root),
                 GITHUB_ACTIONS="true", GITHUB_RUN_ID=os.environ["GITHUB_RUN_ID"],
                 LIBRARY_REVISION=config["library"], CONSUMER_REVISION=config["code"], SETTINGS=json.dumps(config), FIXTURE=fixture)
    print("Running downstream assertions", flush=True)
    test = subprocess.run([sys.executable, "tests/check_ordered_batch.py"], cwd=code, env=suite,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2520)
    print("Checking encrypted report", flush=True)
    run(code, suite, sys.executable, "tests/check_report.py")
    run(reports, git_env, "git", "add", "--", config["path"])
    run(reports, git_env, "git", "-c", "user.name=Regression CI", "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit",
        "-qm", "Keep verified encrypted test record")
    run(reports, git_env, "git", "push", "-q", remote, "HEAD:refs/heads/"+config["branch"])
    return test.returncode

if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as folder:
            result = main(Path(folder))
    except Exception:
        sys.exit("Compatibility check could not complete")
    sys.exit(result)

