import { expect, test } from 'claude-code/testing'
import { bashTargets, toolTargets } from '../../hooks/bash-targets'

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
  ['echo "$(cd /w/other && git commit -m x)"', []],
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

test('never throws', () => {
  for (const command of ['(', ')', '$(', '`', '"', "'", '\\', '>', '<<', 'cd', 'git -C', '(((cd x', 'a ) b ) c', '${', '$((']) {
    expect(() => bashTargets(command)).not.toThrow()
  }
})

test('toolTargets: a file tool writes its path, Bash what its command writes', () => {
  expect(toolTargets({ tool: 'Edit', file_path: '/w/other/a.py' })).toEqual(['/w/other/a.py'])
  expect(toolTargets({ tool: 'NotebookEdit', notebook_path: 'n.ipynb' })).toEqual(['n.ipynb'])
  expect(toolTargets({ tool: 'Bash', command: 'rm -rf /w/other/src' })).toEqual(['/w/other/src'])
  expect(toolTargets({ tool: 'Bash', command: 'git log' })).toEqual([])
  expect(toolTargets({ tool: 'Bash' })).toEqual([])
})
