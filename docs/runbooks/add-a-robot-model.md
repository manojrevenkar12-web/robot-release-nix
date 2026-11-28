# Runbook: add a robot model

1. Add `packages/rr-params/<model>/safety.conf` and `nav.ini`. `nix build .#rr-params` fails if the safety field cannot stop the robot in time.
2. Add the model to the `robot.model` enum in `nix/modules/robot.nix`.
3. Add `nix/hosts/<model>.nix` and the host to `hosts` in `flake.nix`, and a budget in `config/budgets.json`.
4. Add the model to the fleet inventory so canary coverage includes it.
5. Run `nix flake check` (includes the VM test and the closure budget).
