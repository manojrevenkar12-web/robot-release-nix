# A monorepo flake without nixpkgs: same nix/lib, trivial /bin/sh builders.
# The affected-set tests evaluate it with the real nix command.
{
  outputs = { self }:
    let
      lib = import ./nix/lib;
      metas = lib.assertValid (lib.discover ./packages);
      mk = name: m: builtins.derivation {
        inherit name;
        system = "x86_64-linux";
        builder = "/bin/sh";
        args = [ "-c" "echo built > $out" ];
        src = lib.filteredSrc name m.dir;
        deps = map (d: drvs.${d}) m.deps;
      };
      drvs = builtins.mapAttrs mk metas;
    in
    {
      legacyPackages.x86_64-linux = {
        rrDrvPaths = builtins.mapAttrs (_: d: d.drvPath) drvs;
        hostDrvPaths = { };
        rrMeta = builtins.mapAttrs (_: m: { inherit (m) kind version risk owners deps; }) metas;
      };
    };
}
