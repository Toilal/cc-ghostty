import { expect, test } from 'claude-code/testing'
import { bashTargets, toolTargets } from '../../hooks/bash-targets'
import { lex } from '../../hooks/shell'

/** A command line, and the places it writes as written (`.` where it starts). */
const ROWS: [string, string[]][] = [
  ['cd /w/other && git commit -m x', ['/w/other']],
  ['cd ../other && git commit -m x', ['../other']],
  ['rm -rf /w/other/src', ['/w/other/src']],
  ['echo x > /w/other/f', ['/w/other/f']],
  ['cd /w/other; git add .', ['/w/other']],
  ['cd "/w/my repo" && git add .', ['/w/my repo']],
  ['npm --prefix /w/other install', ['/w/other']],
  ['echo start\ncd /w/other && git commit -m x', ['/w/other']],
  ['cd /w/other && git log > /tmp/out', ['/tmp/out']],
  ['cd /w/other && git stash list', []],
  ['git commit -m "fix; cd /w/other is broken"', ['.']],
  ['cd /w/other && git status && cd - && git commit -m x', ['.']],
  ['cd /w/other && npm test -- --fix-nothing', []],

  ['git -C ../other -C sub add .', ['../other/sub']],
  ["git -C '/w/other' push", ['/w/other']],
  ['git stash', ['.']],
  ['git tag', []],
  ['git tag -l "v*"', []],
  ['git tag v1.0', ['.']],
  ['git branch -a', []],
  ['git branch --contains HEAD', []],
  ['git branch topic', ['.']],
  ['git branch -D topic', ['.']],
  ['git worktree list', []],
  ['git worktree add ../wt', ['.']],
  ['(cd /w/other && npm install) && git add .', ['/w/other', '.']],
  ['echo "$(cd /w/other && git commit -m x)"', ['/w/other']],
  ['x=$(cd /w/other && git rev-parse HEAD) && git tag "$x"', ['.']],
  ['echo $(cd /w/other && touch f)', ['/w/other/f']],
  ['pushd /w/other && git pull && popd && git push', ['/w/other', '.']],
  ['sed -i s/a/b/ x.py y.py', ['x.py', 'y.py']],
  ["sed -i.bak -e 's/a/b/' x.py", ['x.py']],
  ["sed 's/a/b/' x.py > y.py", ['y.py']],
  ["perl -pi -e 's/a/b/' /w/other/x", ['/w/other/x']],
  ['cp a.txt /w/other/b.txt', ['/w/other/b.txt']],
  ['cp -t /w/other a b', ['/w/other']],
  ['mv /w/other/a /w/other/b', ['/w/other/a', '/w/other/b']],
  ['chmod +x /w/other/run.sh', ['/w/other/run.sh']],
  ['mkdir -p -m 755 /w/other/dir', ['/w/other/dir']],
  ['ls | tee /w/other/list', ['/w/other/list']],
  ['make 2>&1 > build.log', ['build.log']],
  ['make 2> /w/other/err &> /dev/null', ['/w/other/err']],
  ['cat <<EOF > /w/other/notes\nrm -rf /\nEOF\ngit status', ['/w/other/notes']],
  ['rm "$TARGET"/x', []],
  ['cd "$HOME/x" && rm y', []],
  ['cd $DIR; rm /w/other/z', ['/w/other/z']],
  ['rm `cat list`', []],
  ['FOO=1 sudo rm /w/other/x', ['/w/other/x']],
  ['uv --directory /w/other sync', ['/w/other']],
  ['yarn --cwd /w/other', ['/w/other']],
  ['pnpm -C /w/other add zod', ['/w/other']],
  ['go -C /w/other mod tidy', ['/w/other']],
  ['go mod download', []],
  ['ruff format /w/other/src', ['/w/other/src']],
  ['ruff check --fix', ['.']],
  ['npm run lint -- --fix', ['.']],
  ['gh pr create --title x', ['.']],
  ['gh pr list', []],
  ['cd /w/other # && git commit\ngit status', []],
  ['grep -r "rm -rf" .', []],
  ['git log --oneline | head', []],
  ['git status', []],
  ['grep -rn "--watch" src', []],

  ['cd /work/api && timeout 120 npm install', ['/work/api']],
  ['timeout 60 git -C /work/api push', ['/work/api']],
  ['sudo -u deploy rm -rf /work/api/build', ['/work/api/build']],
  ['nice -n 10 git -C /work/api push', ['/work/api']],
  ['env -C /work/api git commit -am x', ['/work/api']],
  ['cd /work/api && uv run ruff format', ['/work/api']],
  ['echo "$(cd /work/api && git commit -am x)"', ['/work/api']],
  ['git --git-dir=/work/api/.git --work-tree=/work/api commit -am x', ['/work/api']],
  ['cd -- /work/api && git commit', ['/work/api']],

  ['timeout 60 rm /w/other/x', ['/w/other/x']],
  ['timeout -k 5 -s KILL 60 rm /w/other/x', ['/w/other/x']],
  ['timeout --signal=INT 60 rm /w/other/x', ['/w/other/x']],
  ['timeout 60 npm test', []],
  ['timeout "$T" rm /w/other/x', ['/w/other/x']],
  ['sudo rm /w/other/x', ['/w/other/x']],
  ['sudo -u deploy -- rm /w/other/x', ['/w/other/x']],
  ['sudo -D /w/other npm install', ['/w/other']],
  ['nice git -C /w/other push', ['/w/other']],
  ['nice -n 10 make', []],
  ['stdbuf -oL git -C /w/other pull', ['/w/other']],
  ['stdbuf -o L -e L git -C /w/other pull', ['/w/other']],
  ['env -u BAR FOO=1 rm /w/other/x', ['/w/other/x']],
  ['env --chdir=/w/other npm install', ['/w/other']],
  ['env -C /w/other git commit -m x && git commit -m y', ['/w/other', '.']],
  ['cd /w && env -C other git commit -m x', ['/w/other']],
  ['env -C "$DIR" git commit -m x', []],
  ['FOO=$BAR rm /w/other/x', ['/w/other/x']],
  ['find . -name "*.orig" | xargs -n 1 rm -f /w/other/x', ['/w/other/x']],
  ['nohup time -p rm /w/other/x', ['/w/other/x']],
  ['command rm /w/other/x', ['/w/other/x']],
  ['command -v rm /w/other/x', []],
  ['builtin cd /w/other && git add .', ['/w/other']],
  ['$WRAPPER rm /w/other/x', []],

  ['uv run pytest', []],
  ['uv run --with rich ruff format src', ['src']],
  ['uv run -w rich ruff format src', ['src']],
  ['uv run --directory /w/other ruff format', ['/w/other']],
  ['uv --directory /w/other run ruff check --fix', ['/w/other']],
  ['uvx ruff format /w/other/src', ['/w/other/src']],
  ['cd /w/other && poetry run black .', ['/w/other']],
  ['poetry -C /w/other run ruff format', ['/w/other']],
  ['pnpm -C /w/other exec prettier --write src', ['/w/other/src']],
  ['npx prettier --write /w/other/src', ['/w/other/src']],
  ['npx --yes -p prettier prettier --check /w/other/src', []],
  ['sudo -u deploy timeout 60 uv run --directory /w/other ruff format', ['/w/other']],

  ['echo "$(date)"', []],
  ['echo "$(cd /w/other)" && git commit -m x', ['.']],
  ['echo "$(echo "$(cd /w/other && git add .)")"', ['/w/other']],
  ['echo "`cd /w/other && git add .`"', ['/w/other']],
  ['x=`cd /w/other && touch f`', ['/w/other/f']],
  ['echo "a `echo \\"b\\" > /w/other/f` c"', ['/w/other/f']],
  ['echo "\\$(rm /w/other/x)" "\\`rm /w/other/y\\`"', []],
  ["echo '$(rm /w/other/x)'", []],
  ['echo "$(rm /w/other/x)" > "$(dirname /w/other/y)/z"', ['/w/other/x']],
  ['echo "$(echo "a b" > /w/other/f)" && rm /w/other/g', ['/w/other/f', '/w/other/g']],
  ['echo "costs 5$" > /w/other/f', ['/w/other/f']],
  ['git commit -m "$(cat <<\'EOF\'\nfix: say "npm run dev" && rm -rf /w/other\nEOF\n)"', ['.']],
  ['echo "$(cat <<EOF\nrm /w/other/a "\nEOF\n)" > /w/other/b', ['/w/other/b']],
  ['x=$(cat <<EOF\n)\nEOF\n) && rm /w/other/a', ['/w/other/a']],

  ['git --git-dir /w/other/.git commit -m x', ['.', '/w/other']],
  ['git --work-tree=/w/other checkout .', ['/w/other', '.']],
  ['git -C /w/other --git-dir=.git --work-tree=. add .', ['/w/other']],
  ['git --git-dir=/srv/other.git push', ['.', '/srv/other.git']],
  ['git --git-dir=/w/other/.git log', []],
  ['git --git-dir="$REPO/.git" commit -m x', []],
  ['git -c user.name=x -C /w/other commit -m x', ['/w/other']],

  ['cd -P -- /w/other && git add .', ['/w/other']],
  ['cd -- && git add .', ['~']],
  ['cd /w/other && cd -- - && git add .', ['.']],
]

for (const [command, targets] of ROWS) {
  test(`bashTargets(${JSON.stringify(command)})`, () => {
    expect(bashTargets(command)).toEqual(targets)
  })
}

test('an unbalanced quote gives what was read', () => {
  expect(bashTargets('rm /w/other/a && echo "unterminated > x')).toEqual(['/w/other/a'])
  expect(bashTargets("cd /w/other && git add . && echo 'oops")).toEqual(['/w/other'])
})

const BROKEN = [
  '(', ')', '$(', '`', '"', "'", '\\', '>', '<<', 'cd', 'git -C', '(((cd x', 'a ) b ) c', '${', '$((',
  '"$(', '"`', '"${', '"$((', '"$', '`\\', '"`\\', '"$(cat <<EOF', '"$(cat <<EOF\n', '$(`"$(', '<(', '"$(")',
  'cd --', 'git --git-dir', 'git --git-dir=', 'git --work-tree', 'timeout', 'timeout 5', 'nice -n', 'env -C', 'sudo -u',
  'uv run', 'uv run --directory', 'command -v', 'constructor x', 'toString',
  '('.repeat(20_000), '$('.repeat(20_000), '"$('.repeat(20_000), '$(`'.repeat(20_000), 'echo ' + '`'.repeat(20_001),
]

test('never throws', () => {
  for (const command of BROKEN) {
    expect(() => bashTargets(command)).not.toThrow()
  }
})

test('the lexer never throws, however deep the substitutions', () => {
  for (const command of BROKEN) {
    expect(() => lex(command, 0, false)).not.toThrow()
  }
})

test('substitutions nested past the limit are left unread, what stands around them is read', () => {
  const nested = (depth: number) => `${'echo "$('.repeat(depth)}rm /w/other/x${')"'.repeat(depth)} && rm /w/other/y`

  expect(bashTargets(nested(30))).toEqual(['/w/other/x', '/w/other/y'])
  expect(bashTargets(nested(40))).toEqual(['/w/other/y'])
})

test('toolTargets: a file tool writes its path, Bash what its command writes', () => {
  expect(toolTargets({ tool: 'Edit', file_path: '/w/other/a.py' })).toEqual(['/w/other/a.py'])
  expect(toolTargets({ tool: 'NotebookEdit', notebook_path: 'n.ipynb' })).toEqual(['n.ipynb'])
  expect(toolTargets({ tool: 'Bash', command: 'rm -rf /w/other/src' })).toEqual(['/w/other/src'])
  expect(toolTargets({ tool: 'Bash', command: 'git log' })).toEqual([])
  expect(toolTargets({ tool: 'Bash' })).toEqual([])
})
