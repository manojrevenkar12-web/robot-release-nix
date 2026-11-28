# Unit tests for nix/lib. Evaluates to the list of failing test names, so
# `nix eval --file nix/lib/tests.nix` prints [] when everything passes.
let
  lib = import ./default.nix;

  m = name: kind: deps: {
    inherit name kind deps;
    version = "1.0.0";
    risk = "nav";
    owners = [ "@team" ];
  };

  graph = {
    msgs = m "msgs" "python" [ ];
    geometry = m "geometry" "python" [ "msgs" ];
    planner = m "planner" "python" [ "geometry" "msgs" ];
    nav = m "nav" "python" [ "planner" ];
    params = m "params" "data" [ ];
    bringup = m "bringup" "script" [ "nav" "params" ];
  };

  indexOf = x: xs:
    let go = i: if i >= builtins.length xs then -1 else if builtins.elemAt xs i == x then i else go (i + 1);
    in go 0;

  before = order: a: b: indexOf a order < indexOf b order;
  order = lib.topoOrder graph;
  sorted = xs: builtins.sort builtins.lessThan xs;

  src = dir: "${lib.filteredSrc "x" dir}";

  tests = {
    validGraphHasNoProblems = lib.problems graph == [ ];

    topoOrderPutsDepsFirst =
      builtins.length order == 6
      && before order "msgs" "geometry"
      && before order "geometry" "planner"
      && before order "planner" "nav"
      && before order "nav" "bringup"
      && before order "params" "bringup";

    dependentsAreTransitive = sorted (lib.dependents graph "geometry") == [ "bringup" "nav" "planner" ];
    leafHasNoDependents = lib.dependents graph "bringup" == [ ];

    missingDepReported =
      lib.problems (graph // { nav = m "nav" "python" [ "planner" "ghost" ]; })
      == [ "nav: depends on unknown package 'ghost'" ];

    pythonCannotDependOnData =
      lib.problems (graph // { nav = m "nav" "python" [ "params" ]; })
      == [ "nav: python package cannot depend on non-python 'params'" ];

    cycleReported =
      sorted (lib.problems (graph // { msgs = m "msgs" "python" [ "nav" ]; }))
      == [ "geometry: dependency cycle" "msgs: dependency cycle" "nav: dependency cycle" "planner: dependency cycle" ];

    unknownKindAndNoOwners =
      lib.problems { a = (m "a" "rust" [ ]) // { owners = [ ]; }; }
      == [ "a: unknown kind 'rust'" "a: no owners" ];

    # The point of source filtering: docs, README and owner edits keep the
    # same store path; a real source edit does not.
    docsEditKeepsSourceHash = src ./test-fixtures/base == src ./test-fixtures/docs-edit;
    srcEditChangesSourceHash = src ./test-fixtures/base != src ./test-fixtures/src-edit;

    # With tests split out, a test-only edit keeps the build source.
    testEditKeepsBuildSource =
      "${lib.filteredSrcWithout "x" ./test-fixtures/base [ "tests" ]}"
      == "${lib.filteredSrcWithout "x" ./test-fixtures/tests-edit [ "tests" ]}";
    testEditChangesFullSource = src ./test-fixtures/base != src ./test-fixtures/tests-edit;

    moduleName = lib.moduleName "rr-nav" == "rr_nav";
    mdFilesIgnored = !(lib.keepPath /x/NOTES.md "regular") && lib.keepPath /x/notes.txt "regular";
  };
in
builtins.filter (name: !tests.${name}) (builtins.attrNames tests)
