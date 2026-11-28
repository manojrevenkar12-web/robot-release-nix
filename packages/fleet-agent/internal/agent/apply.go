// Package agent applies a NixOS release on a robot and rolls back when the
// robot does not become healthy inside the soak window.
package agent

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"time"
)

// Outcome of one apply.
type Outcome string

const (
	Applied        Outcome = "applied"
	AlreadyCurrent Outcome = "already-current"
	RolledBack     Outcome = "rolled-back"
	RollbackFailed Outcome = "rollback-failed"
)

// ExitCode maps an outcome to the process exit code used by callers and CI.
func (o Outcome) ExitCode() int {
	switch o {
	case Applied, AlreadyCurrent:
		return 0
	case RolledBack:
		return 3
	default:
		return 4
	}
}

// Switcher activates NixOS system closures.
type Switcher interface {
	Current() (string, error)
	Switch(ctx context.Context, toplevel string) error
}

// SystemSwitcher uses /run/current-system and switch-to-configuration.
type SystemSwitcher struct {
	CurrentLink string // usually /run/current-system
	Action      string // "test" keeps the boot entry untouched
}

func (s SystemSwitcher) Current() (string, error) {
	return filepath.EvalSymlinks(s.CurrentLink)
}

func (s SystemSwitcher) Switch(ctx context.Context, toplevel string) error {
	bin := filepath.Join(toplevel, "bin", "switch-to-configuration")
	if _, err := os.Stat(bin); err != nil {
		return fmt.Errorf("%s is not a NixOS system: %w", toplevel, err)
	}
	cmd := exec.CommandContext(ctx, bin, s.Action)
	cmd.Stdout, cmd.Stderr = os.Stderr, os.Stderr
	return cmd.Run()
}

// Options for Apply.
type Options struct {
	Window     time.Duration // how long the release may take to become healthy
	Interval   time.Duration // time between health checks
	RequiredOK int           // consecutive healthy checks needed to accept
}

// Result is written to the agent's state directory after every apply.
type Result struct {
	Outcome  Outcome   `json:"outcome"`
	From     string    `json:"from"`
	To       string    `json:"to"`
	Checks   int       `json:"checks"`
	Reason   string    `json:"reason,omitempty"`
	Started  time.Time `json:"started"`
	Finished time.Time `json:"finished"`
}

// Apply switches to target, soaks it against the health check and rolls back
// to the previous system if it never reaches RequiredOK healthy checks in a row.
func Apply(ctx context.Context, sw Switcher, healthy func(context.Context) error, target string, opt Options) Result {
	res := apply(ctx, sw, healthy, target, opt)
	res.Finished = time.Now().UTC()
	return res
}

func apply(ctx context.Context, sw Switcher, healthy func(context.Context) error, target string, opt Options) Result {
	res := Result{To: target, Started: time.Now().UTC()}
	if opt.RequiredOK < 1 {
		opt.RequiredOK = 1
	}
	prev, err := sw.Current()
	if err != nil {
		res.Outcome, res.Reason = RollbackFailed, "cannot read current system: "+err.Error()
		return res
	}
	res.From = prev
	if resolved, err := filepath.EvalSymlinks(target); err == nil && resolved == prev {
		res.Outcome = AlreadyCurrent
		return res
	}

	rollback := func(reason string) Result {
		res.Reason = reason
		if err := sw.Switch(ctx, prev); err != nil {
			res.Outcome = RollbackFailed
			res.Reason += "; rollback failed: " + err.Error()
			return res
		}
		res.Outcome = RolledBack
		return res
	}

	if err := sw.Switch(ctx, target); err != nil {
		return rollback("activation failed: " + err.Error())
	}

	deadline := time.Now().Add(opt.Window)
	streak := 0
	var lastErr error
	for time.Now().Before(deadline) {
		res.Checks++
		if lastErr = healthy(ctx); lastErr == nil {
			streak++
			if streak >= opt.RequiredOK {
				res.Outcome = Applied
				return res
			}
		} else {
			streak = 0
		}
		select {
		case <-ctx.Done():
			return rollback("cancelled: " + ctx.Err().Error())
		case <-time.After(opt.Interval):
		}
	}
	reason := fmt.Sprintf("not healthy within %s", opt.Window)
	if lastErr != nil {
		reason += ": " + lastErr.Error()
	}
	return rollback(reason)
}

// ErrUnhealthy is returned by health checks for a non-200 answer.
var ErrUnhealthy = errors.New("unhealthy")
