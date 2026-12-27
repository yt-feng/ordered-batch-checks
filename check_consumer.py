"""Owner-dispatched downstream compatibility check for ordered_batch.

There is no user-supplied command. Both consumer and fixture commits are
pinned. The consumer owns the fixtures, assertions, and encrypted report.
The only permitted write is a fast-forward to its private report branch.
"""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def git_auth(base, remote):
    """Limit authentication to commands using the specified HTTPS endpoint."""
    token = os.environ.pop("CONSUMER_TOKEN").strip()
    if not token or any(c.isspace() for c in token):
        raise ValueError
    basic = base64.b64encode(("x-access-token:" + token).encode("ascii")).decode("ascii")
    return dict(base, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="4",
                GIT_CONFIG_KEY_0=f"http.{remote}.extraheader",
                GIT_CONFIG_VALUE_0="Authorization: Basic " + basic,
                GIT_CONFIG_KEY_1="http.followRedirects", GIT_CONFIG_VALUE_1="false",
                GIT_CONFIG_KEY_2="credential.helper", GIT_CONFIG_VALUE_2="",
                GIT_CONFIG_KEY_3="core.hooksPath", GIT_CONFIG_VALUE_3="/dev/null",
                GIT_ALLOW_PROTOCOL="https", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")


def main(root, verify_only=False):
    if (os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or
        os.environ["GITHUB_REF"] != "refs/heads/main" or
        os.environ["GITHUB_REPOSITORY_OWNER"] != os.environ["GITHUB_ACTOR"] or
        os.environ["GITHUB_RUN_ATTEMPT"] != "1"):
        raise ValueError
    os.umask(0o077)
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    if verify_only:
        name = os.environ.pop("CONSUMER_NAME")
    else:
        config = json.loads(os.environ.pop("SETTINGS"))
        fixture = os.environ.pop("FIXTURE")
        name = config["name"]
    if name in (".", "..") or not re.fullmatch(r"[a-zA-Z0-9-]+", owner) or not re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
        raise ValueError
    remote = "https://github.com/" + owner + "/" + name + ".git"
    base = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    git_env = git_auth(base, remote)

    def run(cwd, env, *args, timeout=120):
        subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

    if verify_only:
        run(root, base, "git", "init", "-q")
        run(root, git_env, "git", "fetch", "-q", "--no-tags", "--depth=1", remote, "refs/heads/main")
        run(root, git_env, "git", "push", "--dry-run", "-q", remote, "FETCH_HEAD:refs/heads/main")
        print("Private access check completed", flush=True)
        return 0

    if not all(re.fullmatch("[0-9a-f]{40}", config[k]) for k in ("code","data","library","reports")):
        raise ValueError
    if not re.fullmatch("[a-z0-9-]+", config["branch"]) or not re.fullmatch(r"[a-z_]+/[a-z_]+", config["path"]):
        raise ValueError
    if config["library"] != os.environ["GITHUB_SHA"]:
        raise ValueError

    def checkout(label):
        dest = root / label
        dest.mkdir()
        run(dest, base, "git", "init", "-q")
        run(dest, git_env, "git", "fetch", "-q", "--depth=1", remote, config[label])
        run(dest, base, "git", "checkout", "-q", "--detach", config[label])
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
    run(reports, base, "git", "add", "--", config["path"])
    run(reports, base, "git", "-c", "user.name=Regression CI", "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit",
        "-qm", "Keep verified encrypted test record")
    run(reports, git_env, "git", "push", "-q", remote, "HEAD:refs/heads/"+config["branch"])
    return test.returncode

if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as folder:
            if sys.argv[1:] not in ([], ["--verify-access"]):
                raise ValueError
            result = main(Path(folder), verify_only=bool(sys.argv[1:]))
    except Exception:
        sys.exit("Compatibility check could not complete")
    sys.exit(result)

