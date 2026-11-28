# Builds every package under packages/ from its meta.json. One builder per
# kind; each package's source is filtered to its own directory, so a commit
# only changes the derivations it really touches.
{ pkgs, monorepo, root }:
let
  inherit (pkgs) lib;
  metas = monorepo.assertValid (monorepo.discover (root + "/packages"));
  py = pkgs.python3Packages;

  build = name: meta:
    let
      src = monorepo.filteredSrc name meta.dir;
      deps = map (d: self.${d}) meta.deps;
      common = {
        pname = name;
        inherit (meta) version;
        inherit src;
        meta = {
          description = meta.description or name;
          # Owners travel with the derivation so CI and the triage agent can
          # route a failure without reading the repository.
          longDescription = "owners: " + lib.concatStringsSep " " meta.owners;
        };
        passthru = { rr = { inherit (meta) owners risk kind deps; }; };
      };
    in
    {
      # Python: the package is built without its tests; the tests are a
      # separate derivation (passthru.tests, also a flake check). Editing a
      # test re-runs that package's tests only, not every dependent build.
      python =
        let
          pkg = py.buildPythonPackage (common // {
            src = monorepo.filteredSrcWithout name meta.dir [ "tests" ];
            pyproject = true;
            build-system = [ py.setuptools ];
            dependencies = deps;
            doCheck = false;
            pythonImportsCheck = [ (monorepo.moduleName name) ];
            passthru = common.passthru // { tests = tests; };
          });
          tests = pkgs.runCommand "${name}-tests-${meta.version}"
            {
              nativeBuildInputs = [ (py.python.withPackages (_: [ pkg py.pytest ])) ];
              src = monorepo.filteredSrc "${name}-tests" (meta.dir + "/tests");
            }
            ''
              cp -r "$src" tests
              chmod -R u+w tests
              python -m pytest -q -p no:cacheprovider tests
              touch $out
            '';
        in
        pkg;

      go = pkgs.buildGoModule (common // {
        vendorHash = null;
        ldflags = [ "-s" "-w" "-X main.version=${meta.version}" ];
      });

      c = pkgs.stdenv.mkDerivation (common // {
        makeFlags = [ "PREFIX=$(out)" ];
        doCheck = true;
        checkTarget = "check";
      });

      # Data bundles are validated at build time by their deps (rr-params runs
      # rr-safety-check on every safety.conf), so an unsafe field never ships.
      data = pkgs.stdenvNoCC.mkDerivation (common // {
        nativeBuildInputs = deps;
        dontConfigure = true;
        buildPhase = ''
          runHook preBuild
          for conf in */safety.conf; do
            [ -e "$conf" ] || continue
            echo "validating $conf"
            rr-safety-check "$conf"
          done
          runHook postBuild
        '';
        installPhase = ''
          runHook preInstall
          mkdir -p $out/share/${name}
          cp -r . $out/share/${name}/
          runHook postInstall
        '';
      });

      script = pkgs.stdenvNoCC.mkDerivation (common // {
        nativeBuildInputs = [ pkgs.makeWrapper ];
        dontConfigure = true;
        dontBuild = true;
        doCheck = true;
        checkPhase = ''
          runHook preCheck
          for f in bin/*; do bash -n "$f"; done
          runHook postCheck
        '';
        installPhase = ''
          runHook preInstall
          for f in bin/*; do
            install -Dm755 "$f" "$out/bin/$(basename "$f")"
            wrapProgram "$out/bin/$(basename "$f")" \
              --prefix PATH : ${lib.makeBinPath ([ pkgs.coreutils pkgs.curl ] ++ deps)}
          done
          runHook postInstall
        '';
      });
    }.${meta.kind};

  self = builtins.mapAttrs build metas;
in
{
  packages = self;
  # Test derivations of packages that split them out, keyed "<name>-tests".
  tests = lib.mapAttrs' (n: p: lib.nameValuePair "${n}-tests" p.tests)
    (lib.filterAttrs (_: p: p ? tests) self);
  inherit metas;
}
