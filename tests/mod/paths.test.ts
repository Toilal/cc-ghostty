import { expect, test } from 'claude-code/testing'
import { basename, dirname, joinPath } from '../../hooks/paths'

test('basename', () => {
  expect(basename('/work/api')).toBe('api')
  expect(basename('/work/api/')).toBe('api')
  expect(basename('api')).toBe('api')
})

test('dirname', () => {
  expect(dirname('/work/api/a.py')).toBe('/work/api')
  expect(dirname('/a.py')).toBe('/')
})

test('joinPath resolves . and .. from the base', () => {
  expect(joinPath('/work/web', '../api')).toBe('/work/api')
  expect(joinPath('/work/web', './src/../a.py')).toBe('/work/web/a.py')
  expect(joinPath('/work/web', '/tmp//x/')).toBe('/tmp/x')
  expect(joinPath('/work', '../../..')).toBe('/')
})
