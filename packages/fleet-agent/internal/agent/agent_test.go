package agent

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"sync/atomic"
	"testing"
	"time"
)

// fakeSwitcher records switches; switching to a path in failOn returns an error.
type fakeSwitcher struct {
	current  string
	switches []string
	failOn   map[string]bool
}

func (f *fakeSwitcher) Current() (string, error) { return f.current, nil }
func (f *fakeSwitcher) Switch(_ context.Context, t string) error {
	f.switches = append(f.switches, t)
	if f.failOn[t] {
		return errors.New("activation script failed")
	}
	f.current = t
	return nil
}

var fast = Options{Window: 300 * time.Millisecond, Interval: 10 * time.Millisecond, RequiredOK: 3}

func TestHealthyReleaseIsApplied(t *testing.T) {
	sw := &fakeSwitcher{current: "/nix/store/old"}
	res := Apply(context.Background(), sw, func(context.Context) error { return nil }, "/nix/store/new", fast)
	if res.Outcome != Applied || sw.current != "/nix/store/new" || res.Checks != 3 {
		t.Fatalf("got %+v, current %s", res, sw.current)
	}
	if res.Outcome.ExitCode() != 0 {
		t.Fatal("applied must exit 0")
	}
	if res.Finished.IsZero() || res.Finished.Before(res.Started) {
		t.Fatalf("finished time not recorded: %+v", res)
	}
}

func TestUnhealthyReleaseRollsBack(t *testing.T) {
	sw := &fakeSwitcher{current: "/nix/store/old"}
	res := Apply(context.Background(), sw, func(context.Context) error { return ErrUnhealthy }, "/nix/store/bad", fast)
	if res.Outcome != RolledBack || sw.current != "/nix/store/old" {
		t.Fatalf("got %+v, current %s", res, sw.current)
	}
	if got := sw.switches; len(got) != 2 || got[1] != "/nix/store/old" {
		t.Fatalf("switches %v", got)
	}
	if res.Outcome.ExitCode() != 3 {
		t.Fatal("rolled back must exit 3")
	}
}

func TestFlappingHealthNeedsConsecutiveOK(t *testing.T) {
	var n int32
	flap := func(context.Context) error {
		if atomic.AddInt32(&n, 1)%2 == 0 {
			return ErrUnhealthy
		}
		return nil
	}
	sw := &fakeSwitcher{current: "/nix/store/old"}
	if res := Apply(context.Background(), sw, flap, "/nix/store/flaky", fast); res.Outcome != RolledBack {
		t.Fatalf("flapping release must not be accepted: %+v", res)
	}
}

func TestActivationFailureRollsBack(t *testing.T) {
	sw := &fakeSwitcher{current: "/nix/store/old", failOn: map[string]bool{"/nix/store/broken": true}}
	res := Apply(context.Background(), sw, func(context.Context) error { return nil }, "/nix/store/broken", fast)
	if res.Outcome != RolledBack || sw.current != "/nix/store/old" {
		t.Fatalf("got %+v", res)
	}
}

func TestRollbackFailureNeedsAPerson(t *testing.T) {
	sw := &fakeSwitcher{current: "/nix/store/old", failOn: map[string]bool{"/nix/store/old": true}}
	res := Apply(context.Background(), sw, func(context.Context) error { return ErrUnhealthy }, "/nix/store/bad", fast)
	if res.Outcome != RollbackFailed || res.Outcome.ExitCode() != 4 {
		t.Fatalf("got %+v", res)
	}
}

func TestAlreadyCurrent(t *testing.T) {
	dir := t.TempDir()
	sw := &fakeSwitcher{current: dir}
	res := Apply(context.Background(), sw, func(context.Context) error { return nil }, dir, fast)
	if res.Outcome != AlreadyCurrent || len(sw.switches) != 0 {
		t.Fatalf("got %+v", res)
	}
}

func TestHTTPHealthAndServer(t *testing.T) {
	ok := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(200) }))
	defer ok.Close()
	bad := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(503) }))
	defer bad.Close()
	ctx := context.Background()
	if err := HTTPHealth([]string{ok.URL}, time.Second)(ctx); err != nil {
		t.Fatal(err)
	}
	if err := HTTPHealth([]string{ok.URL, bad.URL}, time.Second)(ctx); !errors.Is(err, ErrUnhealthy) {
		t.Fatalf("want ErrUnhealthy, got %v", err)
	}

	state := t.TempDir()
	if err := Record(state, Result{Outcome: RolledBack, To: "/nix/store/bad"}); err != nil {
		t.Fatal(err)
	}
	srv := httptest.NewServer(Server{Healthy: HTTPHealth([]string{bad.URL}, time.Second), StateDir: state, Current: "/nonexistent", Booted: "/nonexistent"}.Handler())
	defer srv.Close()
	resp, err := http.Get(srv.URL + "/healthz")
	if err != nil || resp.StatusCode != 503 {
		t.Fatalf("healthz: %v %v", err, resp)
	}
	resp, err = http.Get(srv.URL + "/status")
	if err != nil {
		t.Fatal(err)
	}
	var body struct {
		Last *Result `json:"last_apply"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&body); err != nil || body.Last == nil || body.Last.Outcome != RolledBack {
		t.Fatalf("status body %+v err %v", body, err)
	}
}

func TestSystemSwitcherRejectsNonSystem(t *testing.T) {
	dir := t.TempDir()
	link := filepath.Join(dir, "current")
	if err := os.Symlink(dir, link); err != nil {
		t.Fatal(err)
	}
	sw := SystemSwitcher{CurrentLink: link, Action: "test"}
	if cur, err := sw.Current(); err != nil || cur != dir {
		t.Fatalf("current %q %v", cur, err)
	}
	if err := sw.Switch(context.Background(), dir); err == nil {
		t.Fatal("a directory without bin/switch-to-configuration must be rejected")
	}
}
