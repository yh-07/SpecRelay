# Verification evidence — implementation spec v1.2.1

Date: 2026-12-29. Implementation: `main` after merge of `impl/relay-v1`.

| Environment | Python | git | OpenSpec | Notes |
|---|---|---|---|---|
| Windows 11 Enterprise 10.0.26100 | 3.13.14 | 2.50.0.windows.2 | 2.5.0 | local |
| WSL Ubuntu | 3.12.3 | 2.43.0 | not runnable | inherited Windows shim, no Linux `node` |

Command for every suite:

```text
python -m unittest discover -s tools/relay/tests -v
```

Windows: `Ran 146 tests ... OK (skipped=2)`. WSL: `Ran 146 tests ... OK (skipped=3)`.
After the v1.4 review patch the suite is 178 tests; both platforms report
`Ran 178 tests ... OK (skipped=3)` (2026-12-29). The matrix below still names the v1.2.1 tests.
No test writes into this repository or the real user home; every test uses `tempfile`,
`RELAY_HOME` and (where time matters) `RELAY_NOW`.

## E-1 Traceability matrix

`PASS` means the named test ran and passed on that platform. `SKIP` includes the reason.
Unit rows name the class; integration rows name the exact test function.

| ID | Test function(s) | Windows | WSL |
|---|---|---|---|
| FM (SR-FMT-1/5) | `unit.test_fm.FmTests.test_scalar_and_inline_list`, `test_indented_list`, `test_empty_key_becomes_list`, `test_nested_mapping_rejected`, `test_block_scalar_rejected`, `test_anchor_rejected`, `test_duplicate_key_rejected`, `test_unclosed_frontmatter_rejected`, `test_no_frontmatter` | PASS | PASS |
| tokens | `unit.test_tokens.TokenTests.test_ascii`, `test_mixed`, `test_non_ascii_counts_one_each` | PASS | PASS |
| docs / R-id / HUMAN | `unit.test_docs.DocsTests.test_requirements_and_scenarios`, `test_requirement_statement_stops_at_heading`, `test_human_line`, `test_gate_pass`, `test_tasks_strict_parsing`, `test_split_key` | PASS | PASS |
| state | `unit.test_state.StateTests.test_ready_and_pending`, `test_claim_states`, `test_os_filter`, `test_done_unblocks_dependent`, `test_missing_packet_is_pending`, `test_blocked_from_newer_commit_wins`, `test_future_claim_uses_claim_blocked` | PASS | PASS |
| stale | `unit.test_stale.StaleTests.test_age_threshold`, `test_git_uses_commit_time`, `test_none_uses_mtime` | PASS | PASS |
| config | `unit.test_config.ConfigTests.*` (10 tests) | PASS | PASS |
| paths / fnmatchcase | `unit.test_paths.PathTests.test_match_is_case_sensitive`, `test_bad_windows_chars`, `test_case_collisions`, `test_windows_reserved`, `test_glob_prefix`, `test_scope_dirs` | PASS | PASS |
| util / atomic write | `unit.test_util.UtilTests.test_atomic_write_and_json`, `test_missing_command_raises_exit_3`, `test_relay_now_override` | PASS | PASS |
| L1/L2/L4–L10 | `unit.test_lint.LintTests.test_l1_unregistered_is_warning_and_registry_is_project_defined`, `test_no_size_budget`, `test_l2_*` (v1.4; replaced `test_l1_whitelist`, `test_l2_budget`), `test_l4_version_and_deltas`, `test_l5_task_line`, `test_l6_task_without_packet`, `test_l7_gate`, `test_l8_sections`, `test_l8_verify_required`, `test_l9_unknown_spec_ref`, `test_l10_missing_dependency_and_cycle` | PASS | PASS |
| L11/L12 | `test_l11_ready_packets_overlap`, `test_l11_disjoint_packets_are_clean`, `test_l12_missing_projects`, `test_l12_files_outside_projects`, `test_l12_files_inside_projects` | PASS | PASS |
| L13–L18 | `test_l13_knowledge_card`, `test_l14_archive_warns`, `test_l15_frontmatter`, `test_l16_claim_target`, `test_l17_backticked_path`, `test_l18_packet_literal_names` | PASS | PASS |
| L19/L20 | `test_l19_missing_human`, `test_l19_human_approvers`, `test_l20_statement_and_scenarios` | PASS | PASS |
| L21 | `test_l21_ticked_with_claim_and_missing_merge`, `test_l21_approved_merge_history` | PASS | PASS |
| I-1 | `integration.test_lock_backends.LockBackendTests.test_i1_git_branch_concurrent_and_release_keeps_branch`; parallel worktree claims in `test_parallel_claims_and_i12_from_worktree` | PASS (contention uses git-branch lock; worktree parallelism covered by I-12) | PASS |
| I-2 | `LockBackendTests.test_i2_planning_git_two_clones_concurrent` | PASS | PASS |
| I-3 | `LockBackendTests.test_i3_lockfile_concurrent_acquire` | PASS | PASS |
| I-4 | `integration.test_workflow.ScopeSubmitTests.test_scope_and_submit`, `test_forbidden_path_wins` | PASS (scope exit 1; `submit` re-check is not separately asserted) | PASS |
| I-5 | `GitWorkflowTests.test_block_release_reclaim` | PASS | PASS |
| I-6 | `integration.test_merge_kb.MergeTests.test_merge_git_worktree_happy_path`, `test_merge_none_inplace_after_code_commit` | PASS | PASS |
| I-7 | `NoneVcsTests.test_inplace_snapshot_detects_in_scope_and_out_of_scope_files`; `ScopeSubmitTests.test_scope_and_submit` | PASS (snapshot + scope exit 1; submit re-check not separately asserted) | PASS |
| I-8 | `integration.test_repo_vcs.RepoVcsTests.test_repo_start_uses_repo_stub_and_prefixes`, `test_copy_changed_files_are_projects_prefixed` | SKIP: repo-multigit execution is Linux-only | PASS |
| I-9 | `integration.test_project_resolution.ResolutionTests.test_upward_resolution`, `test_relay_project_env`, `test_registry_code_root_membership`, `test_no_project_anywhere`, `test_explicit_unknown_project` | PASS | PASS |
| I-10 | `integration.test_docs_commands.DocsCommandTests.test_i10_prune`, `test_i10_drop_requires_force_and_records_decision`, `test_bump_and_truncate`, `test_lint_clean` | PASS | PASS |
| I-11 | `integration.test_init.InitTests.test_openspec_accepts_schema_and_packets`, `test_doctor_finds_openspec_on_windows` | PASS | SKIP: openspec CLI is not installed or not runnable |
| I-12 | `GitWorkflowTests.test_parallel_claims_and_i12_from_worktree` | PASS | PASS |
| D-1 | `DocsCommandTests.test_d1_digest_count_matches_spec` | PASS | PASS |
| D-2 | `DocsCommandTests.test_d2_modified_old_and_new` | PASS | PASS |
| G-1 | `DocsCommandTests.test_g1_missing_human_is_lint_error` | PASS | PASS |
| G-2 | `DocsCommandTests.test_g2_bad_statement_is_lint_error` | PASS | PASS |
| X-1 | indirect: `LockBackendTests.test_i2_planning_git_two_clones_concurrent` (two clones) + `ConfigTests.test_registry_overrides_workspace` (absolute registry paths) | PASS (indirect; no dedicated X-1 function) | PASS (indirect) |
| X-2 | `integration.test_cli.CliTests.test_utf8_output` (name `相机—✓`) | PASS | PASS |
| X-3 | indirect: `PathTests.test_match_is_case_sensitive` + `ScopeSubmitTests.test_scope_and_submit` | PASS (indirect; no `Foo.c`/`foo.c` scope integration test) | PASS (indirect) |
| X-4 | `PathTests.test_windows_reserved`, `test_case_collisions`; `LintTests.test_l18_packet_literal_names` | PASS | PASS |
| X-5 | `integration.test_workflow.BootClaimTests.test_os_filter` | PASS | PASS |
| X-6 | `ScopeSubmitTests.test_submit_runs_only_current_platform_verify` | PASS | PASS |
| X-7 | `unit.test_lockfile.LockfileTests.test_x7_network_path`, `PathTests.test_network_path` | PASS | PASS |
| X-8 | GitHub Actions matrix (`ubuntu-latest`, `windows-latest`), run `52477615192` (commit `632a236`) | PASS | PASS |

Skipped tests, exact reasons:

- Windows, 2 skips: `test_repo_start_uses_repo_stub_and_prefixes`,
  `test_copy_changed_files_are_projects_prefixed` — `repo-multigit execution is Linux-only`.
- WSL, 3 skips: `test_openspec_accepts_schema_and_packets`,
  `test_doctor_finds_openspec_on_windows` — `openspec CLI is not installed or not runnable`;
  `test_windows_rejects_repo_multigit` — `Windows-only SR-VCS-7 guard`.

X-8 history: the first GitHub Actions run (`52471854400`) passed ubuntu and failed windows
on two inplace assertions that compared an 8.3 short temp path (`RUNNER~1`) with a resolved
path (`runneradmin`). The fix compares `cr.resolve()`; runs `52477254984` and `52477615192`
then passed both jobs. The latter run includes this evidence pack; the follow-up line edits
below change documentation only.

## E-2 I-2: real pre-receive hook or S-6 fallback

I-2 installs a real `pre-receive` hook in the local bare remote:
`#!/bin/sh` + `sleep 1`, `chmod 0o755`. If the initial push fails, the test removes the hook
and emits `S-6 fallback: pre-receive hook is not executable; using the serialized race
simulation`.

Observed on both platforms: **no regression warning, real hook used, no S-6 fallback**.

Additional marker check (same hook shape, outside the test): the hook wrote a marker file on
push.

```text
Windows: WINDOWS_HOOK=RAN marker=ran
WSL:     WSL_HOOK=RAN marker=ran
```

I-2 also relies on the remote rejecting a non-fast-forward push; the hook only widens the
race window. Both mechanisms were present.

## E-3 X-7: real UNC/mount or mocked detection

X-7 is **detection-only, not a real network mount**.

- Windows: `test_x7_network_path` constructs the synthetic UNC path
  `\\server\share\relay`; `paths.is_network_path` returns true from the `\\` prefix.
- WSL: the same test still passes through the early `value.startswith("\\\\")` branch.
  No NFS/CIFS/SMB share is mounted, so the `/proc/mounts` fstype branch is **not exercised**.
- `test_network_path` checks a UNC path is true and the current working directory is false.

No claim is made that a real SMB/NFS share was tested.

## E-4 Scale benchmark (NFR-2)

Fixture: 100 active changes × 10 packets = 1000 packets. Every task is unchecked (READY),
no claims, all documents valid. `relay lint` on the fixture: `0 error(s), 0 warning(s)`.
One git commit exists, so L21 history is available.

Method: wall clock around the CLI process, one warm-up followed by measured runs.
Windows used 3 measured runs; WSL boot/digest used 2. Fixture is outside this repository.

| Command | Windows median (min–max) | WSL median (min–max) | NFR-2 (< 2 s) |
|---|---|---|---|
| `relay boot --role architect` | 1.166 s (0.973–1.349) | 8.396 s (7.296–9.497) | Windows PASS, WSL FAIL |
| `relay board` | 30.710 s (28.793–36.343) | not completed; killed at 13 m 23 s | FAIL |
| `relay lint` | 32.037 s (30.402–34.684) | not run (same L11 path) | FAIL on Windows |
| `relay digest --all` | 0.447 s (0.416–0.454) | 2.894 s (2.830–2.958) | Windows PASS, WSL FAIL |

**Result: NFR-2 is not met.** On Windows, `board` and `lint` exceed 2 s by a wide margin;
on WSL even `boot` and `digest` exceed it. `board` runs the full `Linter` only to collect
L11 findings. L11 compares every pair of READY packets and re-expands `files_allowed` globs
for each pair: 1000 packets produce 499,500 pairs. `lint` runs L11 as well. The WSL numbers
are on `/mnt/c` (9p mount); `board` on WSL did not finish and was killed, so no timing is
claimed for it. No performance change was made in this review (no new features); this is
recorded as an open evidence finding.

### E-4b After the L11 index / packet cache change (2026-12-29)

Same fixture shape (100 changes × 10 packets), Linux native filesystem, Python 3.12, one run each
after warm-up. L11 now builds file/prefix indexes instead of comparing 499,500 pairs, `board` runs
only L11, packets are parsed once per process. `unit.test_usage_perf.L11IndexTests` checks the
indexed result equals the pairwise result on randomized inputs.

| Command | Linux native | NFR-2 (< 2 s) |
|---|---|---|
| `relay boot --role architect` | 0.36 s | PASS |
| `relay board` | 0.59 s | PASS |
| `relay lint` | 1.19 s | PASS |
| `relay digest --all` | 0.21 s | PASS |
| `relay scan-docs` | 0.84 s | — |

Not re-measured on Windows or WSL `/mnt/c`; 9p/SMB filesystems remain slower.

## E-5 End-to-end transcript

`docs/e2e-transcript.md` is a verbatim transcript of a fresh temporary run on 2026-12-29.
It includes the full `relay boot` output for:

- architect (unbound),
- reviewer,
- integrator,
- executor unbound,
- executor bound after `claim` (run from the task worktree with `--project demo`).

The run also covers `init`, OpenSpec change creation, lint, digest, two simultaneous claims,
submit, two merges, archive, prune, final lint (`0 error(s), 0 warning(s)`) and doctor
(`0 failure(s), 11 check(s)`).
