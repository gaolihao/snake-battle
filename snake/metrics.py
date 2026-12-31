"""Numbers to watch while the server runs. They're served at /metrics for Prometheus."""

from prometheus_client import Counter, Gauge, Histogram

ARENAS = Gauge("snake_arenas", "Arenas open now")
CONNECTIONS = Gauge("snake_connections", "Browsers connected now")
DROPPED = Counter("snake_dropped_total", "Browsers dropped for being too slow to keep up")
RUNS = Counter("snake_runs_total", "Runs that ended", ["ending"])
UNSAVED = Counter("snake_unsaved_total", "Runs lost because the database didn't answer")
STEP = Histogram(
    "snake_step_seconds",
    "How long one step of one arena took to work out and queue",
    buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.125),
)
LATENESS = Histogram(
    "snake_step_lateness_seconds",
    "How late each step started",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.125, 0.25, 1),
)
