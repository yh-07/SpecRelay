from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, state
from relaylib.util import current_os
from support import (
    RELAY_PY,
    add_change,
    capability_spec,
    design_text,
    git,
    init_repo,
    make_planning_root,
    packet_text,
    parse_json,
    run_relay,
    write_config,
    write_text,
)


def task_list(*ids: str) -> list[tuple[str, str, bool]]:
    return [(task_id, f"Do {task_id}", False) for task_id in ids]


def packets_for(*ids: str) -> dict[str, str]:
    return {
        task_id: packet_text(task_id, f"Do {task_id}", files=[f"src/{task_id.lower()}.c"])
        for task_id in ids
    }


class WorkflowBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"

    def make_project(
        self,
        *,
        vcs: str = "none",
        isolation: str = "inplace",
        tasks: list[tuple[str, str, bool]] | None = None,
        packets: dict[str, str] | None = None,
        human: bool = True,
        subdir: str = "project",
    ) -> Path:
        root = self.base / subdir
        pr = make_planning_root(root, vcs=vcs, isolation=isolation, commit=False)
        if vcs == "git":
            raw = config.default_config("demo")
            raw["workspace"]["vcs"] = vcs
            raw["workspace"]["isolation"] = isolation
            raw["workspace"]["code_root"] = "../code"
            write_config(pr, raw)
            code = root / "code"
            write_text(code / "src" / "keep.c", "keep\n")
            init_repo(code)
        write_text(pr / "docs" / "DESIGN.md", design_text())
        write_text(pr / "openspec" / "specs" / "broker" / "spec.md", capability_spec())
        items = task_list("T-01") if tasks is None else tasks
        add_change(pr, tasks=items, packets=packets if packets is not None else packets_for(*[i[0] for i in items]), human=human)
        init_repo(pr)
        return pr

    def claim(self, pr: Path, *extra: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return run_relay(["claim", *extra], pr, self.home, extra_env=env)

    def claim_json(self, pr: Path, *extra: str, env: dict[str, str] | None = None) -> dict:
        result = self.claim(pr, *extra, "--json", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return parse_json(result)

    def read_claim(self, pr: Path, key: str) -> dict:
        path = pr / "claims" / (key.replace("/", "__") + ".json")
        return json.loads(path.read_text(encoding="utf-8"))


class BootClaimTests(WorkflowBase):
    def test_boot_unbound_and_bound(self) -> None:
        pr = self.make_project()
        boot = run_relay(["boot", "--role", "executor"], pr, self.home)
        self.assertEqual(boot.returncode, 0, boot.stderr)
        self.assertIn("NO TASK BOUND", boot.stdout)
        self.assertIn("ready here: 1", boot.stdout)

        payload = self.claim_json(pr, "--task", "T-01")
        self.assertEqual(payload["key"], "add-x/T-01")
        workdir = Path(payload["workdir"])
        self.assertEqual(workdir, pr.resolve())
        claim = self.read_claim(pr, "add-x/T-01")
        for key in ("agent", "host", "os", "claimed_at", "workdir", "isolation"):
            self.assertTrue(claim[key], key)
        self.assertEqual(claim["os"], current_os())
        self.assertEqual(claim["branch"], "")
        self.assertTrue((pr / "snapshots" / "add-x__T-01.json").is_file())

        bound = run_relay(["boot", "--role", "executor"], pr, self.home)
        self.assertEqual(bound.returncode, 0, bound.stderr)
        self.assertIn("[executor, bound]", bound.stdout)
        self.assertIn("TASK=add-x/T-01", bound.stdout)
        self.assertIn("status=CLAIMED", bound.stdout)

        board = run_relay(["board", "--json"], pr, self.home)
        self.assertEqual(board.returncode, 0, board.stderr)
        data = parse_json(board)
        statuses = {item["key"]: item["status"] for item in data["states"]}
        self.assertEqual(statuses["add-x/T-01"], state.CLAIMED)

    def test_claim_skips_pending_and_human_blocked(self) -> None:
        pr = self.make_project(tasks=[("T-01", "A", False), ("T-02", "B", False)],
                               packets={
                                   "T-01": packet_text("T-01", "A", files=["src/a.c"]),
                                   "T-02": packet_text("T-02", "B", depends_on=["T-01"], files=["src/b.c"]),
                               })
        pending = self.claim(pr, "--task", "T-02")
        self.assertEqual(pending.returncode, 1)
        self.assertIn("waiting for T-01", pending.stderr)

        human_pr = self.make_project(human=False, subdir="human")
        blocked = self.claim(human_pr)
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("waiting for human approval", blocked.stderr)
        boot = run_relay(["boot", "--role", "architect"], human_pr, self.home)
        self.assertIn("AWAITING-HUMAN 1", boot.stdout)

    def test_inplace_serial_only(self) -> None:
        pr = self.make_project(tasks=task_list("T-01", "T-02"), packets=packets_for("T-01", "T-02"))
        first = self.claim(pr, "--task", "T-01")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.claim(pr, "--task", "T-02")
        self.assertEqual(second.returncode, 1)
        self.assertIn("inplace isolation: serial only", second.stderr)

    def test_release_requires_owner_or_force(self) -> None:
        pr = self.make_project()
        first = self.claim(pr, env={"RELAY_AGENT": "alice"})
        self.assertEqual(first.returncode, 0, first.stderr)
        denied = run_relay(["release", "add-x/T-01"], pr, self.home, extra_env={"RELAY_AGENT": "bob"})
        self.assertEqual(denied.returncode, 1)
        self.assertIn("--force", denied.stderr)
        forced = run_relay(
            ["release", "add-x/T-01", "--force"], pr, self.home, extra_env={"RELAY_AGENT": "bob"}
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertFalse((pr / "claims" / "add-x__T-01.json").exists())

    def test_os_filter(self) -> None:
        other = "linux" if current_os() != "linux" else "windows"
        pr = self.make_project(
            packets={"T-01": packet_text("T-01", "A", files=["src/a.c"], os_list=[other])}
        )
        result = self.claim(pr)
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not include", result.stderr)


class ScopeSubmitTests(WorkflowBase):
    def test_scope_and_submit(self) -> None:
        pr = self.make_project()
        self.claim_json(pr)
        write_text(pr / "src" / "t-01.c", "code\n")
        ok = run_relay(["scope", "add-x/T-01"], pr, self.home)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        write_text(pr / "src" / "other.txt", "nope\n")
        bad = run_relay(["scope", "add-x/T-01"], pr, self.home)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("not allowed: src/other.txt", bad.stdout)
        (pr / "src" / "other.txt").unlink()

        submitted = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(submitted.returncode, 0, submitted.stderr)
        self.assertTrue(self.read_claim(pr, "add-x/T-01")["submitted_at"])
        board = parse_json(run_relay(["board", "--json"], pr, self.home))
        statuses = {item["key"]: item["status"] for item in board["states"]}
        self.assertEqual(statuses["add-x/T-01"], state.SUBMITTED)

    def test_verify_failure_does_not_submit(self) -> None:
        text = packet_text("T-01", "A", files=["src/a.c"], verify=["exit 1"])
        pr = self.make_project(packets={"T-01": text})
        self.claim_json(pr)
        write_text(pr / "src" / "t-01.c", "code\n")
        result = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("verify failed", result.stderr)
        self.assertEqual(self.read_claim(pr, "add-x/T-01")["submitted_at"], "")

    def test_submit_runs_only_current_platform_verify(self) -> None:
        platform = current_os()
        other = "linux" if platform != "linux" else "windows"
        base = packet_text("T-01", "A", files=["src/t-01.c"])
        block = (
            "verify:\n  - echo generic\n"
            f"verify_{platform}:\n  - echo platform-ok\n"
            f"verify_{other}:\n  - exit 1\n"
        )
        text = base.replace("verify:\n  - echo ok\n", block)
        pr = self.make_project(packets={"T-01": text})
        self.claim_json(pr)
        write_text(pr / "src" / "t-01.c", "code\n")
        result = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_forbidden_path_wins(self) -> None:
        text = packet_text("T-01", "A", files=["src/*.c"], forbidden=["src/secret.c"])
        pr = self.make_project(packets={"T-01": text})
        self.claim_json(pr)
        write_text(pr / "src" / "secret.c", "secret\n")
        result = run_relay(["scope", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("forbidden: src/secret.c", result.stdout)


class GitWorkflowTests(WorkflowBase):
    def test_block_release_reclaim(self) -> None:
        pr = self.make_project(vcs="git", isolation="worktree")
        env = {"RELAY_AGENT": "tester"}
        payload = self.claim_json(pr, env=env)
        workdir = Path(payload["workdir"])
        self.assertTrue(workdir.is_dir())

        blocked = run_relay(
            ["block", "add-x/T-01", "--note", "which API?"], pr, self.home, extra_env=env
        )
        self.assertEqual(blocked.returncode, 0, blocked.stderr)
        self.assertEqual(self.read_claim(pr, "add-x/T-01")["blocked"], "which API?")
        self.assertEqual(git(["log", "-1", "--format=%s"], workdir).stdout.strip(), "BLOCKED: which API?")
        board = run_relay(["board"], pr, self.home, extra_env=env)
        self.assertIn("BLOCKED", board.stdout)
        self.assertIn("which API?", board.stdout)

        released = run_relay(["release", "add-x/T-01"], pr, self.home, extra_env=env)
        self.assertEqual(released.returncode, 0, released.stderr)
        self.assertFalse(workdir.exists())

        again = self.claim_json(pr, env=env)
        statuses = {item["key"]: item["status"] for item in again["states"]}
        self.assertEqual(statuses["add-x/T-01"], state.CLAIMED)
        self.assertEqual(self.read_claim(pr, "add-x/T-01")["blocked"], "")

    def test_git_submit_requires_commit_prefix(self) -> None:
        pr = self.make_project(vcs="git", isolation="worktree")
        payload = self.claim_json(pr)
        workdir = Path(payload["workdir"])
        write_text(workdir / "src" / "t-01.c", "code\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", "wrong message"], workdir)
        bad = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("must start with", bad.stderr)

        git(["commit", "--amend", "-m", "add-x/T-01: Do T-01"], workdir)
        ok = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_parallel_claims_and_i12_from_worktree(self) -> None:
        ids = ("T-01", "T-02", "T-03")
        pr = self.make_project(vcs="git", isolation="worktree", tasks=task_list(*ids), packets=packets_for(*ids))
        registered = run_relay(
            [
                "register", "demo",
                "--planning-root", str(pr),
                "--code-root", str(pr.parent / "code"),
                "--worktree-base", str(pr.parent / "wt"),
            ],
            pr,
            self.home,
        )
        self.assertEqual(registered.returncode, 0, registered.stderr)

        env = dict(os.environ)
        env["RELAY_HOME"] = str(self.home)
        env.pop("RELAY_PROJECT", None)
        procs = [
            subprocess.Popen(
                [sys.executable, str(RELAY_PY), "claim", "--task", task_id],
                cwd=str(pr),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            for task_id in ("T-01", "T-02")
        ]
        results = [proc.communicate(timeout=180) for proc in procs]
        for proc, (out, err) in zip(procs, results):
            self.assertEqual(proc.returncode, 0, out + err)

        claims = {path.stem for path in (pr / "claims").glob("*.json")}
        self.assertEqual(claims, {"add-x__T-01", "add-x__T-02"})
        workdirs = {
            json.loads((pr / "claims" / name).read_text(encoding="utf-8"))["workdir"]
            for name in ("add-x__T-01.json", "add-x__T-02.json")
        }
        self.assertEqual(len(workdirs), 2)

        first_workdir = Path(self.read_claim(pr, "add-x/T-01")["workdir"])
        board = run_relay(["board", "--project", "demo", "--json"], first_workdir, self.home)
        self.assertEqual(board.returncode, 0, board.stderr)
        statuses = {item["key"]: item["status"] for item in parse_json(board)["states"]}
        self.assertEqual(statuses["add-x/T-01"], state.CLAIMED)
        self.assertEqual(statuses["add-x/T-02"], state.CLAIMED)

        third = run_relay(["claim", "--task", "T-03", "--project", "demo"], first_workdir, self.home)
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertTrue((pr / "claims" / "add-x__T-03.json").is_file())
        self.assertNotEqual(
            Path(self.read_claim(pr, "add-x/T-03")["workdir"]),
            first_workdir,
        )


if __name__ == "__main__":
    unittest.main()
