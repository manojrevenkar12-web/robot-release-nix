// fleet-agent runs on every robot.
//
//	fleet-agent serve --listen :9100 --health http://127.0.0.1:8701/healthz
//	fleet-agent apply --toplevel /nix/store/...-nixos-system --health URL --window 60s
//
// apply exits 0 when the release is healthy, 3 when it was rolled back and
// 4 when the rollback itself failed (the robot needs a person).
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/manojrevenkar12-web/robot-release-nix/packages/fleet-agent/internal/agent"
)

var version = "dev"

type urlList []string

func (u *urlList) String() string     { return strings.Join(*u, ",") }
func (u *urlList) Set(v string) error { *u = append(*u, v); return nil }

func main() {
	if len(os.Args) < 2 {
		usage()
	}
	switch os.Args[1] {
	case "serve":
		os.Exit(serve(os.Args[2:]))
	case "apply":
		os.Exit(apply(os.Args[2:]))
	case "version":
		fmt.Println(version)
	default:
		usage()
	}
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: fleet-agent serve|apply|version [flags]")
	os.Exit(2)
}

func serve(args []string) int {
	fs := flag.NewFlagSet("serve", flag.ExitOnError)
	listen := fs.String("listen", ":9100", "address to listen on")
	state := fs.String("state", "/var/lib/fleet-agent", "state directory")
	var health urlList
	fs.Var(&health, "health", "health URL that must answer 200 (repeatable)")
	_ = fs.Parse(args)
	srv := agent.Server{
		Healthy:  agent.HTTPHealth(health, 3*time.Second),
		StateDir: *state,
		Current:  "/run/current-system",
		Booted:   "/run/booted-system",
		Version:  version,
	}
	log.Printf("fleet-agent %s listening on %s", version, *listen)
	if err := http.ListenAndServe(*listen, srv.Handler()); err != nil {
		log.Print(err)
		return 1
	}
	return 0
}

func apply(args []string) int {
	fs := flag.NewFlagSet("apply", flag.ExitOnError)
	toplevel := fs.String("toplevel", "", "NixOS system closure to activate")
	window := fs.Duration("window", 60*time.Second, "soak window")
	interval := fs.Duration("interval", 2*time.Second, "time between health checks")
	required := fs.Int("required-ok", 3, "consecutive healthy checks to accept the release")
	state := fs.String("state", "/var/lib/fleet-agent", "state directory")
	var health urlList
	fs.Var(&health, "health", "health URL that must answer 200 (repeatable)")
	_ = fs.Parse(args)
	if *toplevel == "" || len(health) == 0 {
		fmt.Fprintln(os.Stderr, "apply needs --toplevel and at least one --health")
		return 2
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	sw := agent.SystemSwitcher{CurrentLink: "/run/current-system", Action: "test"}
	res := agent.Apply(ctx, sw, agent.HTTPHealth(health, 3*time.Second), *toplevel, agent.Options{
		Window: *window, Interval: *interval, RequiredOK: *required,
	})
	if err := agent.Record(*state, res); err != nil {
		log.Printf("could not record result: %v", err)
	}
	_ = json.NewEncoder(os.Stdout).Encode(res)
	return res.Outcome.ExitCode()
}
