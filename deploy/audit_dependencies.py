"""Dependency advisory check in a disposable container; no report secrets."""
import json
import subprocess
import sys

subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'pip-audit'], check=True)
result = subprocess.run([sys.executable, '-m', 'pip_audit', '-r', '/src/api/requirements.txt', '--format', 'json', '--progress-spinner', 'off'], capture_output=True, text=True)
if result.returncode not in (0, 1):
    print(result.stderr)
    raise SystemExit(result.returncode)
report = json.loads(result.stdout)
for dependency in report['dependencies']:
    if dependency.get('vulns'):
        print(dependency['name'], dependency['version'], json.dumps([
            {'id': v['id'], 'fix_versions': v['fix_versions']}
            for v in dependency['vulns']
        ]))
print('Vulnerable packages:', sum(bool(d.get('vulns')) for d in report['dependencies']))
