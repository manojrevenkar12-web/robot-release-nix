package agent

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"time"
)

// HTTPHealth returns a check that passes only when every URL answers 200.
func HTTPHealth(urls []string, timeout time.Duration) func(context.Context) error {
	client := &http.Client{Timeout: timeout}
	return func(ctx context.Context) error {
		for _, u := range urls {
			req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
			if err != nil {
				return err
			}
			resp, err := client.Do(req)
			if err != nil {
				return fmt.Errorf("%s: %w", u, err)
			}
			_, _ = io.Copy(io.Discard, resp.Body)
			resp.Body.Close()
			if resp.StatusCode != http.StatusOK {
				return fmt.Errorf("%s: %w (HTTP %d)", u, ErrUnhealthy, resp.StatusCode)
			}
		}
		return nil
	}
}
