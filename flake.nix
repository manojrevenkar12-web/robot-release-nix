{
  description = "Nix build and release platform for a mobile-robot fleet";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      inherit (pkgs) lib;

      monorepo = import ./nix/lib;
      built = import ./nix/packages.nix { inherit pkgs monorepo; root = ./.; };
      rr = built.packages;

      robotModule = import ./nix/modules/robot.nix { inherit rr; };
      budgets = builtins.fromJSON (builtins.readFile ./config/budgets.json);

      mkRobot = host: nixpkgs.lib.nixosSystem {
        inherit system;
        modules = [ robotModule ./nix/hosts/${host}.nix ];
      };
      hosts = lib.genAttrs [ "carrier" "picker" ] mkRobot;
      toplevel = host: hosts.${host}.config.system.build.toplevel;

      # Python tooling (rrn): affected-set, closure diff, rollout planner,
      # build-failure triage and the simulation lab.
      rrn = pkgs.python3Packages.buildPythonApplication {
        pname = "rrn";
        version = "0.4.0";
        pyproject = true;
        src = lib.fileset.toSource {
          root = ./.;
          fileset = lib.fileset.unions [ ./pyproject.toml ./src ];
        };
        build-system = [ pkgs.python3Packages.setuptools ];
        dependencies = with pkgs.python3Packages; [ pyyaml numpy ];
        pythonImportsCheck = [ "rrn" ];
      };

      fleetAgentImage = pkgs.dockerTools.buildLayeredImage {
        name = "fleet-agent";
        tag = rr.fleet-agent.version;
        contents = [ rr.fleet-agent pkgs.cacert ];
        config = {
          Entrypoint = [ "${rr.fleet-agent}/bin/fleet-agent" ];
          Cmd = [ "serve" "--listen" ":9100" "--state" "/tmp/fleet-agent" ];
          ExposedPorts."9100/tcp" = { };
          User = "65534:65534";
        };
      };

      libTests = pkgs.runCommand "monorepo-lib-tests" { } ''
        failures='${builtins.toJSON (import ./nix/lib/tests.nix)}'
        echo "nix/lib failing tests: $failures"
        [ "$failures" = "[]" ] && touch $out
      '';
    in
    {
      lib = monorepo;
      nixosModules.robot = robotModule;
      nixosConfigurations = hosts;

      packages.${system} = rr // {
        inherit rrn;
        fleet-agent-image = fleetAgentImage;
        carrier = toplevel "carrier";
        picker = toplevel "picker";
        default = rrn;
      };

      # What CI diffs between two commits to decide what to build.
      legacyPackages.${system} = {
        rrDrvPaths = builtins.mapAttrs (_: p: p.drvPath) rr;
        rrTestDrvPaths = builtins.mapAttrs (_: t: t.drvPath) built.tests;
        hostDrvPaths = lib.genAttrs [ "carrier" "picker" ] (h: (toplevel h).drvPath);
        rrMeta = builtins.mapAttrs (_: m: { inherit (m) kind version risk owners deps; }) built.metas;
      };

      checks.${system} = rr // built.tests // {
        lib-tests = libTests;
        inherit rrn;
        robot-vm = import ./nix/tests/robot-vm.nix { inherit pkgs robotModule; };
        closure-budget-carrier = import ./nix/checks/closure-budget.nix {
          inherit pkgs; name = "carrier"; toplevel = toplevel "carrier"; budgetMiB = budgets.carrier;
        };
        closure-budget-picker = import ./nix/checks/closure-budget.nix {
          inherit pkgs; name = "picker"; toplevel = toplevel "picker"; budgetMiB = budgets.picker;
        };
      };

      devShells.${system}.default = pkgs.mkShell {
        packages = [
          rrn
          pkgs.go
          pkgs.gnumake
          pkgs.gcc
          pkgs.shellcheck
          pkgs.ruff
          (pkgs.python3.withPackages (ps: [ ps.pytest ps.pyyaml ps.numpy ]))
        ];
      };

      formatter.${system} = pkgs.nixfmt;
    };
}
