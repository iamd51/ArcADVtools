import { rm } from 'node:fs/promises'
import { spawn } from 'node:child_process'
import path from 'node:path'

export default async function globalTeardown() {
  const configuredRoot = process.env.ARCADV_E2E_DATA_ROOT
  if (!configuredRoot) return

  const repositoryRoot = path.resolve(__dirname, '../..')
  const dataRoot = path.resolve(configuredRoot)
  const safePrefixes = ['.e2e-data-', '.performance-data-']
  const safeTarget = path.dirname(dataRoot) === repositoryRoot && safePrefixes.some((prefix) => path.basename(dataRoot).startsWith(prefix))
  if (!safeTarget) throw new Error(`Refusing to remove unexpected test data path: ${dataRoot}`)

  try {
    await rm(dataRoot, { recursive: true, force: true })
  } catch (error) {
    const errorCode = error instanceof Error && 'code' in error ? String(error.code) : ''
    if (!['EBUSY', 'EPERM'].includes(errorCode)) throw error

    // Playwright stops webServer processes after globalTeardown. On Windows the
    // SQLite file can therefore remain locked for a moment, so a detached helper
    // finishes the same validated cleanup once the API process releases it.
    const cleanupScript = [
      "const { rm } = require('node:fs/promises')",
      'const target = process.argv[1]',
      'let attempts = 0',
      "const retryable = new Set(['EBUSY', 'EPERM', 'ENOTEMPTY'])",
      'async function cleanup() {',
      '  try { await rm(target, { recursive: true, force: true }) }',
      '  catch (error) {',
      '    if (retryable.has(error.code) && attempts++ < 120) return setTimeout(cleanup, 250)',
      '    process.exitCode = 1',
      '  }',
      '}',
      'void cleanup()',
    ].join('\n')
    const helper = spawn(process.execPath, ['-e', cleanupScript, dataRoot], { detached: true, stdio: 'ignore', windowsHide: true })
    helper.unref()
  }
}
