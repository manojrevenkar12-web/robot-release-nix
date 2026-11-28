# Runbook: release to the fleet

1. Build both images: `nix build .#carrier -o result-carrier .#picker -o result-picker`.
2. Diff against the running release: `rrn closure-diff /nix/store/<running>-nixos-system-... ./result-carrier`. Note the download size and the riskiest class.
3. Push the closures to the fleet cache (signed with the fleet key; robots refuse unsigned paths).
4. Plan: `rrn rollout-plan --risk <class> --fleet <inventory>.yaml`.
5. Per wave, on each robot: `fleet-agent apply --toplevel <path> --health http://127.0.0.1:8701/healthz --window 60s`.
   - exit 0: healthy, keep going after the wave's soak;
   - exit 3: rolled back on its own — stop the rollout, open the robot's `/status`, triage;
   - exit 4: rollback failed — send a person; the robot is not safe to run missions.
6. After the last wave soaks clean, set the boot entry on every robot (`nix-env -p /nix/var/nix/profiles/system --set <path> && <path>/bin/switch-to-configuration boot`).
