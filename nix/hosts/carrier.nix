{ ... }:
{
  imports = [ ./common.nix ];
  robot = { enable = true; model = "carrier"; fleetId = "plant-a"; };
}
