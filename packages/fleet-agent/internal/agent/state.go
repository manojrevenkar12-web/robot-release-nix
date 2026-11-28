package agent

import (
	"bufio"
	"encoding/json"
	"os"
	"path/filepath"
)

const historyFile = "history.jsonl"

// Record appends a result to the state directory's history.
func Record(dir string, r Result) error {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	f, err := os.OpenFile(filepath.Join(dir, historyFile), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		return err
	}
	defer f.Close()
	return json.NewEncoder(f).Encode(r)
}

// Last returns the most recent recorded result, or nil when there is none.
func Last(dir string) (*Result, error) {
	f, err := os.Open(filepath.Join(dir, historyFile))
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var last *Result
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		var r Result
		if err := json.Unmarshal(sc.Bytes(), &r); err == nil {
			last = &r
		}
	}
	return last, sc.Err()
}
