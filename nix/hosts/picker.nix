{ ... }:
{
  imports = [ ./common.nix ];
  robot = { enable = true; model = "picker"; fleetId = "dc-b"; };
}
