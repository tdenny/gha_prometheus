import pytest
import json
import subprocess
from datetime import date, datetime
from gha_prometheus.backfill import (BackfillError,
                                     fetch_runs,
                                     main,
                                     parse_args,
                                     runs_to_openmetrics)
from prometheus_client.openmetrics.parser import text_string_to_metric_families

def unix_time(time):
    return datetime.fromisoformat(f'2025-07-21T{time}Z').timestamp()

@pytest.fixture()
def runs():
    with open('tests/payloads/workflow_runs.json', 'r') as f:
        return json.load(f)

@pytest.fixture()
def series(runs):
    """
    Map (sample name, workflow_id) to a list of (timestamp, value) tuples
    """
    document = ''.join(runs_to_openmetrics(runs, step=60))
    result = {}
    for family in text_string_to_metric_families(document):
        for sample in family.samples:
            key = (sample.name, sample.labels['workflow_id'])
            result.setdefault(key, []).append(
                (float(sample.timestamp), sample.value))
    return result

def values(samples):
    return [value for _, value in samples]

def test_counters(series):
    # Samples at 14:57 through 15:03
    assert values(series['githubactions_workflow_run_total', '1']) == \
        [0, 1, 2, 2, 3, 3, 3]
    assert values(series['githubactions_workflow_run_success_total', '1']) == \
        [0, 0, 1, 1, 1, 1, 1]
    assert values(series['githubactions_workflow_run_failure_total', '1']) == \
        [0, 0, 0, 0, 1, 1, 1]

def test_duration(series):
    samples = series['githubactions_workflow_run_duration_seconds', '1']

    assert samples[0][0] == unix_time('14:58:00')
    assert values(samples) == [60, 19, 19, 30, 30, 30]

def test_series_time_range(series):
    first_workflow = series['githubactions_workflow_run_total', '1']
    second_workflow = series['githubactions_workflow_run_total', '2']

    assert first_workflow[0] == (unix_time('14:57:00'), 0)
    assert second_workflow[0] == (unix_time('15:02:00'), 0)
    assert first_workflow[-1][0] == unix_time('15:03:00')
    assert second_workflow[-1] == (unix_time('15:03:00'), 1)

def test_target_labels(runs):
    document = ''.join(runs_to_openmetrics(runs))

    for family in text_string_to_metric_families(document):
        for sample in family.samples:
            assert sample.labels['job'] == 'gha_prometheus'
            assert sample.labels['instance'] == 'gha_prometheus:80'

def job(name, conclusion, time):
    completed_at = f'2025-07-21T{time}Z' if time else None
    return {'name': name, 'conclusion': conclusion,
            'completed_at': completed_at}

@pytest.fixture()
def job_series(runs):
    """
    Map (sample name, workflow_id, job_name) to a list of (timestamp, value)
    tuples
    """
    jobs = {
        30001: [job('Unit tests', 'success', '14:58:10'),
                job('Lint', 'skipped', '14:58:05'),
                job('Never finished', None, None)],
        30002: [job('Unit tests', 'failure', '15:00:30')],
        30004: [job('Unit tests', 'success', '15:02:45')],
    }
    runs = [{**run, 'jobs': jobs.get(run['id'], [])} for run in runs]
    document = ''.join(runs_to_openmetrics(runs, step=60))
    result = {}
    for family in text_string_to_metric_families(document):
        for sample in family.samples:
            if 'job_name' in sample.labels:
                key = (sample.name, sample.labels['workflow_id'],
                       sample.labels['job_name'])
                result.setdefault(key, []).append(
                    (float(sample.timestamp), sample.value))
    return result

def test_job_counters(job_series):
    def counts(metric):
        return values(job_series[metric, '1', 'Unit tests'])

    # Samples at 14:58 through 15:03
    assert counts('githubactions_workflow_job_total') == [0, 1, 1, 2, 2, 2]
    assert counts('githubactions_workflow_job_success_total') == \
        [0, 1, 1, 1, 1, 1]
    assert counts('githubactions_workflow_job_failure_total') == \
        [0, 0, 0, 1, 1, 1]

def test_job_series(job_series):
    total = 'githubactions_workflow_job_total'

    # Jobs are grouped by workflow and name, and need a completion time
    assert {key[1:] for key in job_series} == \
        {('1', 'Unit tests'), ('1', 'Lint'), ('2', 'Unit tests')}
    # Any conclusion counts towards the total
    assert job_series[total, '1', 'Lint'][-1] == (unix_time('15:03:00'), 1)
    assert job_series[total, '2', 'Unit tests'][0] == \
        (unix_time('15:02:00'), 0)

def test_job_name_escaping(runs):
    name = 'Test "quoted" \\ back\nslash, {braces}'
    run = {**runs[3], 'jobs': [job(name, 'success', '14:58:10')]}
    document = ''.join(runs_to_openmetrics([run]))
    names = {sample.labels['job_name']
             for family in text_string_to_metric_families(document)
             for sample in family.samples
             if 'job_name' in sample.labels}

    assert names == {name}

def test_no_completed_runs():
    assert list(runs_to_openmetrics([])) == ['# EOF\n']

@pytest.fixture()
def gh(monkeypatch):
    """
    Replace gh with a fake which records commands and returns a canned result
    """
    class FakeGh:
        commands = []
        returncode = 0
        stdout = ''
        stderr = ''
        # Maps a run id to the completion times of its jobs
        job_times = {}

        def respond_with(self, *pages, total=None):
            if total is None:
                total = sum(len(page) for page in pages)
            self.stdout = json.dumps(
                [{'total_count': total, 'workflow_runs': page}
                 for page in pages])

        def run(self, command, **kwargs):
            self.commands.append(command)
            stdout = self.stdout
            if '/jobs?' in command[-1]:
                run_id = int(command[-1].split('/')[-2])
                jobs = [{'name': 'Tests', 'conclusion': 'success',
                         'completed_at': time}
                        for time in self.job_times.get(run_id, [])]
                stdout = json.dumps([{'total_count': len(jobs), 'jobs': jobs}])
            return subprocess.CompletedProcess(
                command, self.returncode, stdout, self.stderr)

    fake = FakeGh()
    fake.commands = []
    fake.job_times = {}
    monkeypatch.setattr(subprocess, 'run', fake.run)
    return fake

def test_fetch_runs_combines_pages(gh, runs):
    gh.respond_with(runs[:2], runs[2:])

    # Completed runs also gain their jobs, of which there are none here
    expected = [{**run, 'jobs': []} if run['status'] == 'completed' else run
                for run in runs]

    assert fetch_runs(date(2025, 7, 1), 'owner/name') == expected
    assert gh.commands[0][-1] == \
        'repos/owner/name/actions/runs?per_page=100&created=%3E%3D2025-07-01'

def test_fetch_runs_completion_time_from_jobs(gh, runs):
    gh.respond_with(runs)
    gh.job_times = {30001: ['2025-07-21T14:58:15Z',
                            None,
                            '2025-07-21T14:58:10Z']}
    fetched = {run['id']: run for run in fetch_runs(date(2025, 7, 1))}

    assert fetched[30001]['completed_at'] == '2025-07-21T14:58:15Z'
    # Without job times there is nothing to add
    assert 'completed_at' not in fetched[30002]
    # Jobs are not requested for the run still in progress
    assert not any('/30003/' in command[-1] for command in gh.commands)

def test_fetch_runs_keeps_jobs(gh, runs):
    gh.respond_with(runs)
    gh.job_times = {30001: ['2025-07-21T14:58:15Z', None]}
    fetched = {run['id']: run for run in fetch_runs(date(2025, 7, 1))}

    assert [job['completed_at'] for job in fetched[30001]['jobs']] == \
        ['2025-07-21T14:58:15Z', None]
    assert 'jobs' not in fetched[30003]

def test_completed_at_overrides_updated_at(runs):
    run = {**runs[3],
           'updated_at': '2025-12-01T00:00:00Z',
           'completed_at': '2025-07-21T14:58:15Z'}
    document = ''.join(runs_to_openmetrics([run]))
    samples = [sample
               for family in text_string_to_metric_families(document)
               for sample in family.samples]

    assert max(float(s.timestamp) for s in samples) == unix_time('14:59:00')
    assert samples[-1].value == 15

def test_fetch_runs_current_repo(gh):
    gh.respond_with([])
    fetch_runs(date(2025, 7, 1))

    assert gh.commands[0][-1].startswith('repos/{owner}/{repo}/')

def test_fetch_runs_warns_when_truncated(gh, runs, capsys):
    gh.respond_with(runs, total=2000)
    fetch_runs(date(2025, 7, 1))

    assert 'returned 5 of 2000 runs' in capsys.readouterr().err

@pytest.mark.parametrize('returncode,stderr,message', [
    (4, '', 'gh auth login'),
    (1, 'gh: Not Found (HTTP 404)', 'Repository not found'),
    (1, 'gh: API rate limit exceeded (HTTP 403)', 'rate limit reached'),
    (1, 'something else', 'gh failed: something else'),
])
def test_fetch_runs_errors(gh, returncode, stderr, message):
    gh.returncode = returncode
    gh.stderr = stderr

    with pytest.raises(BackfillError, match=message):
        fetch_runs(date(2025, 7, 1))

def test_fetch_runs_gh_not_installed(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, 'run', missing)

    with pytest.raises(BackfillError, match='not installed'):
        fetch_runs(date(2025, 7, 1))

def test_main_writes_file(gh, runs, tmp_path, capsys):
    gh.respond_with(runs)
    output = tmp_path / 'openmetrics.txt'

    assert main(['--output', str(output)]) == 0
    assert output.read_text() == ''.join(runs_to_openmetrics(runs))
    assert 'Completed runs: 4' in capsys.readouterr().out

def test_main_no_completed_runs(gh, tmp_path, capsys):
    gh.respond_with([])
    output = tmp_path / 'openmetrics.txt'

    assert main(['--output', str(output)]) == 1
    assert not output.exists()
    assert 'no completed runs' in capsys.readouterr().err

@pytest.mark.parametrize('arguments', [
    ['--step', '0'],
    ['--step', '300'],
    ['--since', 'yesterday'],
])
def test_invalid_arguments(arguments):
    with pytest.raises(SystemExit):
        parse_args(arguments)
