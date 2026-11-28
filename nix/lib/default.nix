# Pure monorepo helpers. Builtins only, no nixpkgs: the same code runs in the
# flake, in the lib tests and in the tiny fixture flake the Python tests use.
let
  kinds = [ "python" "go" "c" "data" "script" ];
  riskClasses = [ "safety" "nav" "perception" "platform" "data" "tooling" ];

  hasSuffix = suffix: s:
    let
      ls = builtins.stringLength s;
      lx = builtins.stringLength suffix;
    in
    ls >= lx && builtins.substring (ls - lx) lx s == suffix;

  elem = builtins.elem;

  # Files that never change what a package builds. Editing them must not
  # change the derivation hash, otherwise every README fix rebuilds the fleet.
  ignoredNames = [ "meta.json" "docs" "result" "__pycache__" ".pytest_cache" ".gitignore" "CHANGELOG.md" ];

  keepPath = path: type:
    let
      name = baseNameOf (toString path);
    in
    !(elem name ignoredNames)
    && !(type == "regular" && hasSuffix ".md" name)
    && !(type == "symlink" && name == "result");

  # Source of one package, filtered and named after the package. Only files
  # under its own directory are inputs, so a change elsewhere in the monorepo
  # leaves this derivation's hash alone.
  filteredSrc = name: dir:
    builtins.path {
      path = dir;
      name = "${name}-src";
      filter = keepPath;
    };

  # Like filteredSrc, but also drops the named top-level directories, e.g.
  # [ "tests" ] so editing a test does not rebuild the package or anything
  # that depends on it; the tests are built as their own derivation.
  filteredSrcWithout = name: dir: exclude:
    let
      prefix = toString dir + "/";
      top = p: builtins.head (builtins.split "/" (builtins.substring (builtins.stringLength prefix) 100000 (toString p)));
    in
    builtins.path {
      path = dir;
      name = "${name}-src";
      filter = p: t: keepPath p t && !(elem (top p) exclude);
    };

  readMeta = root: name:
    let
      dir = root + "/${name}";
      meta = builtins.fromJSON (builtins.readFile (dir + "/meta.json"));
    in
    meta // { inherit dir; deps = meta.deps or [ ]; owners = meta.owners or [ ]; };

  discover = root:
    let
      entries = builtins.readDir root;
      names = builtins.filter
        (n: entries.${n} == "directory" && builtins.pathExists (root + "/${n}/meta.json"))
        (builtins.attrNames entries);
    in
    builtins.listToAttrs (map (n: { name = n; value = readMeta root n; }) names);

  # Problems in the package graph, as messages. Empty list means valid.
  problems = metas:
    let
      names = builtins.attrNames metas;
      perPackage = n:
        let
          m = metas.${n};
          missing = builtins.filter (d: !(metas ? ${d})) m.deps;
          pyDepsNotPy = builtins.filter
            (d: metas ? ${d} && m.kind == "python" && metas.${d}.kind != "python")
            m.deps;
        in
        (if m.name != n then [ "${n}: meta.json name is '${m.name}'" ] else [ ])
        ++ (if !(elem m.kind kinds) then [ "${n}: unknown kind '${m.kind}'" ] else [ ])
        ++ (if !(elem (m.risk or "") riskClasses) then [ "${n}: unknown risk class '${m.risk or ""}'" ] else [ ])
        ++ (if m.owners == [ ] then [ "${n}: no owners" ] else [ ])
        ++ (if !(m ? version) then [ "${n}: no version" ] else [ ])
        ++ map (d: "${n}: depends on unknown package '${d}'") missing
        ++ map (d: "${n}: python package cannot depend on non-python '${d}'") pyDepsNotPy;
    in
    builtins.concatLists (map perPackage names) ++ cycleProblems metas;

  # Depth-first topological order. Throws nothing; cycles are reported by
  # cycleProblems so the caller gets every problem at once.
  topoOrder = metas:
    let
      visit = acc: n:
        if elem n acc.done || elem n acc.stack then acc
        else
          let
            inner = builtins.foldl' visit (acc // { stack = acc.stack ++ [ n ]; })
              (builtins.filter (d: metas ? ${d}) metas.${n}.deps);
          in
          inner // { stack = acc.stack; done = inner.done ++ [ n ]; };
    in
    (builtins.foldl' visit { done = [ ]; stack = [ ]; } (builtins.attrNames metas)).done;

  cycleProblems = metas:
    let
      reaches = start:
        let
          go = seen: n:
            if elem n seen then seen
            else builtins.foldl' go (seen ++ [ n ]) (builtins.filter (d: metas ? ${d}) metas.${n}.deps);
        in
        builtins.foldl' go [ ] (builtins.filter (d: metas ? ${d}) metas.${start}.deps);
    in
    map (n: "${n}: dependency cycle") (builtins.filter (n: elem n (reaches n)) (builtins.attrNames metas));

  # Every package that depends on `name`, directly or transitively.
  dependents = metas: name:
    let
      direct = n: builtins.filter (m: elem n metas.${m}.deps) (builtins.attrNames metas);
      go = seen: n:
        builtins.foldl' (s: m: if elem m s then s else go (s ++ [ m ]) m) seen (direct n);
    in
    go [ ] name;

  assertValid = metas:
    let ps = problems metas;
    in if ps == [ ] then metas else throw ("invalid monorepo:\n  " + builtins.concatStringsSep "\n  " ps);
in
{
  inherit kinds riskClasses keepPath filteredSrc filteredSrcWithout discover problems topoOrder dependents assertValid hasSuffix;

  # Python module name of a package: rr-nav -> rr_nav.
  moduleName = name: builtins.replaceStrings [ "-" ] [ "_" ] name;
}
