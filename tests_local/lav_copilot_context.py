import subprocess  # subprocess (kører terminalkommando)
cmd = r"""
mkdir -p tests_local
{
  git ls-files '*.py' 'pyproject.toml'
  git ls-files --others --exclude-standard '*.py' 'pyproject.toml'
} \
| sort -u \
| grep -Ev '(^|/)tests_local/' \
| while IFS= read -r file; do
    echo ""
    echo "===== $file ====="
    cat "$file"
  done > tests_local/copilot.txt
"""
subprocess.run(cmd, shell=True, executable="/bin/bash", check=True)
print("Færdig: tests_local/copilot.txt")
