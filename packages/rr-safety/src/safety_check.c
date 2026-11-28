/*
 * rr-safety-check: validate a protective-field configuration.
 *
 * The front protective field must cover the full stopping distance at
 * maximum speed: v * t_reaction + v^2 / (2 * a) + margin.
 *
 * Exit codes: 0 valid, 1 unsafe, 2 unreadable or malformed config.
 */
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct field_cfg {
  double max_speed_mps, decel_mps2, reaction_s, margin_m;
  double field_front_m, field_side_m;
  int seen;
};

enum { K_SPEED = 1, K_DECEL = 2, K_REACT = 4, K_FRONT = 8, K_SIDE = 16, K_ALL = 31 };

static int parse_line(struct field_cfg *c, char *line, int lineno) {
  char *hash = strchr(line, '#');
  if (hash) *hash = '\0';
  char key[64];
  double val;
  char rest[2];
  if (sscanf(line, " %63[a-z0-9_] = %lf %1s", key, &val, rest) == 2) {
    if (!isfinite(val) || val < 0) {
      fprintf(stderr, "line %d: %s must be a non-negative number\n", lineno, key);
      return -1;
    }
    if (!strcmp(key, "max_speed_mps")) { c->max_speed_mps = val; c->seen |= K_SPEED; }
    else if (!strcmp(key, "decel_mps2")) { c->decel_mps2 = val; c->seen |= K_DECEL; }
    else if (!strcmp(key, "reaction_s")) { c->reaction_s = val; c->seen |= K_REACT; }
    else if (!strcmp(key, "field_front_m")) { c->field_front_m = val; c->seen |= K_FRONT; }
    else if (!strcmp(key, "field_side_m")) { c->field_side_m = val; c->seen |= K_SIDE; }
    else if (!strcmp(key, "margin_m")) { c->margin_m = val; }
    else { fprintf(stderr, "line %d: unknown key '%s'\n", lineno, key); return -1; }
    return 0;
  }
  for (char *p = line; *p; p++)
    if (*p != ' ' && *p != '\t' && *p != '\n' && *p != '\r') {
      fprintf(stderr, "line %d: expected 'key = number'\n", lineno);
      return -1;
    }
  return 0;
}

int main(int argc, char **argv) {
  if (argc != 2) {
    fprintf(stderr, "usage: %s FIELD_CONFIG\n", argv[0]);
    return 2;
  }
  FILE *f = fopen(argv[1], "r");
  if (!f) {
    fprintf(stderr, "%s: %s\n", argv[1], strerror(errno));
    return 2;
  }
  struct field_cfg c = {.margin_m = 0.1};
  char line[256];
  int lineno = 0, bad = 0;
  while (fgets(line, sizeof line, f)) bad |= parse_line(&c, line, ++lineno) != 0;
  fclose(f);
  if (bad) return 2;
  if ((c.seen & K_ALL) != K_ALL) {
    fprintf(stderr, "%s: missing required keys\n", argv[1]);
    return 2;
  }
  if (c.decel_mps2 <= 0) {
    fprintf(stderr, "decel_mps2 must be > 0\n");
    return 2;
  }
  double v = c.max_speed_mps;
  double stop = v * c.reaction_s + v * v / (2.0 * c.decel_mps2) + c.margin_m;
  int unsafe = 0;
  printf("stopping distance %.3f m, front field %.3f m\n", stop, c.field_front_m);
  if (stop > c.field_front_m) {
    printf("UNSAFE: front field is %.3f m short\n", stop - c.field_front_m);
    unsafe = 1;
  }
  if (c.field_side_m < 0.1) {
    printf("UNSAFE: side field %.3f m is below 0.100 m\n", c.field_side_m);
    unsafe = 1;
  }
  if (!unsafe) printf("OK\n");
  return unsafe;
}
