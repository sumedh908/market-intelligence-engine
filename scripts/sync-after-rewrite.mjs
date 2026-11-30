// post-rewrite hook: sync the API environment after a rebase, but not after `commit --amend`.
// Git passes the command that rewrote the commits ("rebase" or "amend") as the first argument.
import { execSync } from 'node:child_process';

const REBASE_COMMAND = 'rebase';
const rewriteCommand = process.argv[2];

if (rewriteCommand === REBASE_COMMAND) {
  try {
    execSync('npm run sync:api', { stdio: 'inherit' });
  } catch (error) {
    // npm and uv have already printed the cause; only pass the exit code on.
    process.exitCode = error.status ?? 1;
  }
}
