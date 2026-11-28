# NixOS VM test: boots a carrier robot next to a fleet controller and checks
#  1. the stack's systemd units come up in order and report healthy,
#  2. the firewall exposes the fleet agent but not the navigation server,
#  3. fleet-agent rolls a bad release back and keeps a good one.
# Releases are NixOS specialisations, so both are in the VM's closure.
{ pkgs, robotModule }:
pkgs.testers.runNixOSTest {
  name = "robot-release";

  nodes.robot = { ... }: {
    imports = [ robotModule ];
    robot = { enable = true; model = "carrier"; fleetId = "vm-test"; release = "r1"; };
    virtualisation.memorySize = 1536;

    # A specialisation inherits the parent's settings, so overrides need mkForce.
    specialisation.release-bad.configuration = {
      robot.release = pkgs.lib.mkForce "r2-bad";
      robot.navFault = true;
    };
    specialisation.release-good.configuration = {
      robot.release = pkgs.lib.mkForce "r2";
    };
  };

  nodes.controller = { pkgs, ... }: {
    environment.systemPackages = [ pkgs.curl ];
  };

  testScript = ''
    start_all()

    with subtest("stack comes up healthy"):
        robot.wait_for_unit("rr-safety-check.service")
        robot.wait_for_unit("rr-nav.service")
        robot.wait_for_unit("rr-mission.service")
        robot.wait_for_unit("fleet-agent.service")
        robot.wait_until_succeeds("curl -sf http://127.0.0.1:8701/healthz", timeout=60)
        robot.succeed("rr-bringup-check")
        robot.succeed("grep -qx r1 /etc/robot-release")

    with subtest("firewall: agent reachable, navigation is not"):
        controller.wait_for_unit("multi-user.target")
        robot.wait_for_open_port(9100)
        controller.wait_until_succeeds("curl -sf http://robot:9100/healthz", timeout=60)
        controller.fail("curl -sf --max-time 3 http://robot:8701/healthz")

    with subtest("services run unprivileged and hardened"):
        robot.succeed("systemctl show -p DynamicUser rr-nav.service | grep -qx DynamicUser=yes")
        robot.succeed("systemctl show -p ProtectSystem rr-nav.service | grep -qx ProtectSystem=strict")
        robot.fail("rr-safety-check /nonexistent.conf")

    original = robot.succeed("readlink -f /run/current-system").strip()
    health = "--health http://127.0.0.1:8701/healthz --window 25s --interval 1s --required-ok 3"

    with subtest("bad release is rolled back automatically"):
        out = robot.succeed(
            f"rc=0; fleet-agent apply --toplevel {original}/specialisation/release-bad {health} || rc=$?; "
            "echo exit=$rc; test $rc -eq 3"
        )
        print(out)
        assert robot.succeed("readlink -f /run/current-system").strip() == original
        robot.succeed("grep -qx r1 /etc/robot-release")
        robot.wait_until_succeeds("curl -sf http://127.0.0.1:8701/healthz", timeout=60)
        robot.succeed("curl -sf http://127.0.0.1:9100/status | grep -q rolled-back")

    with subtest("good release is kept"):
        robot.succeed(f"fleet-agent apply --toplevel {original}/specialisation/release-good {health}")
        robot.succeed("grep -qx r2 /etc/robot-release")
        robot.succeed("curl -sf http://127.0.0.1:9100/status | grep -q applied")
        robot.succeed("rr-bringup-check")
  '';
}
