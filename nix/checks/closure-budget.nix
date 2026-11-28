# Fails when a robot's system closure grows past its budget in
# config/budgets.json. Robots update over site Wi-Fi, so size is a feature.
{ pkgs, name, toplevel, budgetMiB }:
pkgs.runCommand "closure-budget-${name}"
  {
    info = pkgs.closureInfo { rootPaths = [ toplevel ]; };
    inherit budgetMiB;
  }
  ''
    bytes=$(cat "$info/total-nar-size")
    mib=$(( bytes / 1024 / 1024 ))
    paths=$(wc -l < "$info/store-paths")
    echo "${name}: closure $mib MiB in $paths store paths (budget $budgetMiB MiB)"
    if [ "$mib" -gt "$budgetMiB" ]; then
      echo "${name}: closure is $(( mib - budgetMiB )) MiB over budget" >&2
      exit 1
    fi
    printf '{"host": "%s", "closure_mib": %d, "store_paths": %d, "budget_mib": %d}\n' \
      "${name}" "$mib" "$paths" "$budgetMiB" > $out
  ''
