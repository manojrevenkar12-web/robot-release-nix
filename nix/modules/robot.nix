# NixOS module for one robot. The flake passes in the monorepo packages:
#   imports = [ (import ./nix/modules/robot.nix { rr = self.packages.${system}; }) ];
{ rr }:
{ config, lib, pkgs, ... }:
let
  cfg = config.robot;
  params = "${rr.rr-params}/share/rr-params/${cfg.model}";

  # Shared hardening for the stack's long-running services.
  hardened = {
    DynamicUser = true;
    NoNewPrivileges = true;
    ProtectSystem = "strict";
    ProtectHome = true;
    PrivateTmp = true;
    PrivateDevices = true;
    ProtectKernelTunables = true;
    ProtectKernelModules = true;
    ProtectControlGroups = true;
    RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" ];
    RestrictNamespaces = true;
    LockPersonality = true;
    MemoryDenyWriteExecute = true;
    SystemCallArchitectures = "native";
    CapabilityBoundingSet = "";
  };
in
{
  options.robot = {
    enable = lib.mkEnableOption "the robot software stack";

    model = lib.mkOption {
      type = lib.types.enum [ "carrier" "picker" ];
      description = "Robot model; selects the safety-field and navigation parameters.";
    };

    fleetId = lib.mkOption {
      type = lib.types.strMatching "[a-z0-9-]+";
      default = "dev";
      description = "Fleet (customer site) this robot belongs to.";
    };

    release = lib.mkOption {
      type = lib.types.str;
      default = "dev";
      description = "Release name written to /etc/robot-release.";
    };

    navFault = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Inject a navigation fault. Only for rollout tests: it makes /healthz fail like a bad release.";
    };

    agentPort = lib.mkOption {
      type = lib.types.port;
      default = 9100;
      description = "Port of the fleet agent, the only port open to the site network.";
    };

    navPort = lib.mkOption {
      type = lib.types.port;
      default = 8701;
      description = "Port of the navigation server. Bound to localhost only.";
    };

    cache = {
      url = lib.mkOption {
        type = lib.types.str;
        default = "https://cache.fleet.example.internal";
        description = "Fleet binary cache robots pull releases from.";
      };
      publicKey = lib.mkOption {
        type = lib.types.str;
        default = "fleet-cache.robot-release-nix-1:lqb41cLzjsMEPkBNy3vhX5XTJDwEB1LwyZHr+6DJAB0=";
        description = "Signing key of the fleet cache. Unsigned paths are refused.";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    # Weaker than mkDefault: hosts and the NixOS test harness name the machine.
    networking.hostName = lib.mkOverride 1100 "robot-${cfg.model}";
    networking.useNetworkd = true;
    systemd.network.wait-online.anyInterface = true;
    networking.firewall = {
      enable = true;
      allowedTCPPorts = [ cfg.agentPort 22 ];
      logRefusedConnections = false;
    };

    services.openssh = {
      enable = true;
      settings = {
        PasswordAuthentication = false;
        KbdInteractiveAuthentication = false;
        PermitRootLogin = "prohibit-password";
      };
    };

    # Robots are appliances: small journal, tmpfs /tmp, immutable store,
    # and only signed paths from the fleet cache.
    services.journald.extraConfig = ''
      SystemMaxUse=256M
      MaxRetentionSec=14day
    '';
    boot.tmp.useTmpfs = true;
    nix.settings = {
      experimental-features = [ "nix-command" "flakes" ];
      substituters = [ cfg.cache.url ];
      trusted-public-keys = [ cfg.cache.publicKey ];
      require-sigs = true;
    };
    nix.gc = {
      automatic = true;
      dates = "weekly";
      options = "--delete-older-than 30d";
    };

    environment.etc."robot-release".text = "${cfg.release}\n";
    environment.etc."robot/model".text = "${cfg.model}\n";
    environment.systemPackages = [ rr.rr-bringup rr.fleet-agent rr.rr-safety pkgs.curl ];

    systemd.services.rr-safety-check = {
      description = "Validate the protective-field configuration before the robot may move";
      wantedBy = [ "multi-user.target" ];
      before = [ "rr-nav.service" ];
      serviceConfig = hardened // {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = "${rr.rr-safety}/bin/rr-safety-check ${params}/safety.conf";
      };
    };

    systemd.services.rr-nav = {
      description = "Robot navigation server";
      wantedBy = [ "multi-user.target" ];
      requires = [ "rr-safety-check.service" ];
      after = [ "rr-safety-check.service" "network.target" ];
      environment = lib.optionalAttrs cfg.navFault { RR_NAV_FAULT = "1"; };
      serviceConfig = hardened // {
        ExecStart = "${rr.rr-nav}/bin/rr-nav serve --host 127.0.0.1 --port ${toString cfg.navPort} --params ${params}/nav.ini";
        Restart = "on-failure";
        RestartSec = "2s";
        MemoryMax = "512M";
      };
    };

    systemd.services.rr-mission = {
      description = "Mission queue; holds missions while navigation is unhealthy";
      wantedBy = [ "multi-user.target" ];
      wants = [ "rr-nav.service" ];
      after = [ "rr-nav.service" ];
      serviceConfig = hardened // {
        ExecStart = "${rr.rr-mission}/bin/rr-mission serve --nav-url http://127.0.0.1:${toString cfg.navPort}/healthz --interval 5";
        Restart = "always";
        RestartSec = "2s";
      };
    };

    systemd.services.fleet-agent = {
      description = "Fleet agent: health and release status for the fleet controller";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = hardened // {
        ExecStart = "${rr.fleet-agent}/bin/fleet-agent serve --listen 0.0.0.0:${toString cfg.agentPort} --state /var/lib/fleet-agent --health http://127.0.0.1:${toString cfg.navPort}/healthz";
        StateDirectory = "fleet-agent";
        Restart = "always";
        RestartSec = "2s";
      };
    };
  };
}
