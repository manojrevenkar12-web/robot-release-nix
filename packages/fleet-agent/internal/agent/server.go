package agent

import (
	"context"
	"encoding/json"
	"net/http"
	"path/filepath"
	"time"
)

// Server exposes /healthz and /status for the fleet controller.
type Server struct {
	Healthy  func(context.Context) error
	StateDir string
	Current  string // usually /run/current-system
	Booted   string // usually /run/booted-system
	Version  string
}

func (s Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		if err := s.Healthy(ctx); err != nil {
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"status": "failing", "detail": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("/status", func(w http.ResponseWriter, r *http.Request) {
		cur, _ := filepath.EvalSymlinks(s.Current)
		boot, _ := filepath.EvalSymlinks(s.Booted)
		last, _ := Last(s.StateDir)
		writeJSON(w, http.StatusOK, map[string]any{"current": cur, "booted": boot, "last_apply": last, "agent_version": s.Version})
	})
	return mux
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}
