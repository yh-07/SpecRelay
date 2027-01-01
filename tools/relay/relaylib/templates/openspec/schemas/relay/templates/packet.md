---
id: T-01
title: <title>
spec_refs: []
depends_on: []
os: []
projects: []
files_allowed: []
files_forbidden: []
verify: []
verify_linux: []
verify_windows: []
verify_timeout: 1800
tier: low            # high only with tier_reason (models.yaml tier_reasons)
tier_reason: ""
---
# T-01 <title>

## Goal
## Context
<inline, minimal; executor reads nothing else>
## Contract
<exact signatures / structs / constants / error codes / ownership>
## Steps
1.
## Do not
- Edit files outside files_allowed, change interfaces not in Contract, or write docs.
## Acceptance
- [ ] R-<AREA>-<NNN>: <checkable statement>
## Verify
Run every command in `verify` plus the current platform's `verify_<os>`; all must pass.
## If blocked
Run `relay block <change>/<T-id> --note "<question>"` and STOP.
