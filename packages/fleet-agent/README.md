# fleet-agent

On-robot agent: health endpoint and NixOS release apply with automatic rollback.

```
fleet-agent apply --toplevel /nix/store/...-nixos-system-... --health http://127.0.0.1:8701/healthz --window 60s
```

Exit codes: 0 applied, 3 rolled back, 4 rollback failed (send a person).
