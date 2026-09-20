#!/usr/bin/env python3
"""Generate an OpenMetrics file with prometheus counter data."""

import random
from datetime import datetime

# Configuration
WORKFLOW_ID = "1"
OUTPUT_FILE = "openmetrics.txt"
LINES_PER_WEEK = 604800 // 5  # One entry every 5 seconds for a week (120,960 entries)
NUM_INCREMENTS = 100
START_TIMESTAMP = int(datetime(2026, 9, 14, 12, 0, 0).timestamp())

def generate_openmetrics():
    """Generate OpenMetrics file with counter increments spread over a week."""
    # Randomly select indices where counter will increment
    increment_indices = sorted(random.sample(range(LINES_PER_WEEK), NUM_INCREMENTS))
    increment_set = set(increment_indices)

    # Generate metrics
    run_total_counter = 0
    run_success_counter = 0
    run_failure_counter = 0
    run_total_list = []
    run_success_list = []
    run_failure_list = []
    timestamp = START_TIMESTAMP

    for i in range(LINES_PER_WEEK):
        if i in increment_set:
            run_total_counter += 1

            if random.random() < 0.78:
                run_success_counter += 1
            else:
                run_failure_counter += 1

        run_total_list.append(f'githubactions_workflow_run_total{{workflow_id="{WORKFLOW_ID}"}} {run_total_counter} {timestamp}\n')
        run_success_list.append(f'githubactions_workflow_run_success_total{{workflow_id="{WORKFLOW_ID}"}} {run_success_counter} {timestamp}\n')
        run_failure_list.append(f'githubactions_workflow_run_failure_total{{workflow_id="{WORKFLOW_ID}"}} {run_failure_counter} {timestamp}\n')
        timestamp += 5

    with open(OUTPUT_FILE, 'w') as f:
        # Write header
        f.write("# HELP githubactions_workflow_run_total Number of workflow executions\n")
        f.write("# TYPE githubactions_workflow_run_total counter\n")
        f.writelines(run_total_list)

        f.write("# HELP githubactions_workflow_run_success_total Number of successful workflow runs\n")
        f.write("# TYPE githubactions_workflow_run_success_total counter\n")
        f.writelines(run_success_list)

        f.write("# HELP githubactions_workflow_run_failure_total Number of failed workflow runs\n")
        f.write("# TYPE githubactions_workflow_run_failure_total counter\n")
        f.writelines(run_failure_list)

        # Write footer
        f.write("# EOF\n")

    print(f"Generated {OUTPUT_FILE}")
    print(f"  Lines: {LINES_PER_WEEK*3:,}")
    print(f"  Increments: {NUM_INCREMENTS}")
    print(f"  Start timestamp: {START_TIMESTAMP}")
    print(f"  End timestamp: {timestamp - 5}")


if __name__ == "__main__":
    generate_openmetrics()
