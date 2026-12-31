// Words on a command line of the user's shell.
//
// Flow Review types commands into a terminal: the recorder, an assistant. A
// terminal is a shell, and each shell reads quotes, `$`, `%`, `,` and
// backslashes its own way. These functions write an argument so that the
// program receives it as it is. `tests/js/shell_command.test.js` gives the
// result to every shell found on the machine, as a terminal would.
//
// No dependency on VS Code: the caller passes the shell (`vscode.env.shell`).
'use strict';

/** Which family a shell belongs to, from its path: 'powershell' (Windows PowerShell 5), 'pwsh', 'cmd' or 'posix'. */
function kindOf(shell) {
  const name = String(shell || '').replace(/\\/g, '/').split('/').pop().toLowerCase().replace(/\.exe$/, '');
  if (/^pwsh/.test(name)) return 'pwsh';
  if (/^powershell/.test(name)) return 'powershell';
  if (name === 'cmd') return 'cmd';
  if (/^(bash|zsh|sh|dash|ksh|fish)$/.test(name)) return 'posix';
  // not known (no terminal yet, a remote host): what the platform starts by default takes double quotes
  return process.platform === 'win32' ? 'cmd' : 'posix';
}

// Read the same by every shell without quotes. Not in it, on purpose: `@` (PowerShell: splatting),
// `,` (PowerShell: a list, handed on as two words), `%` (cmd: a variable), `~`, `*`, `?`.
const PLAIN = /^[A-Za-z0-9_+=:./-]+$/;

/**
 * The backslashes that the program's own reading of its command line would take away, doubled.
 * On Windows a program gets one string and splits it itself: `\"` is a quote, and backslashes
 * in front of a quote count as pairs. Elsewhere in the word they are just backslashes.
 */
function forWindowsProgram(arg, closing) {
  let out = arg.replace(/(\\*)"/g, (m, slashes) => slashes + slashes + '\\"');
  if (closing) out = out.replace(/(\\+)$/, (m) => m + m); // the closing quote must not be taken for an escaped one
  return out;
}

/**
 * One argument for cmd. cmd hands the line to the program as it is, after two things of its own:
 * it replaces `%NAME%`, quoted or not, and outside quotes it reads `&`, `|`, `<`, `>`, `^`.
 * So every piece goes in quotes, a quote inside is written `""` (cmd then still counts quotes in
 * pairs, and the program reads one quote), and a `%` is written outside the quotes with a caret:
 * `^%`. At a prompt, a name that ends in a caret is no variable, so nothing is replaced, and the
 * caret is taken away before the program starts. (In a batch file this would not hold.)
 */
function forCmd(arg) {
  if (arg === '') return '""';
  // cmd reads a line: at a line break the command ends, and what follows is run as the next one.
  // No quoting keeps such a word together, so it is not written at all.
  if (/[\r\n]/.test(arg)) throw new Error('A word with a line break in it cannot be typed into cmd: ' + JSON.stringify(arg.slice(0, 60)));
  return arg
    .split('%')
    .map((piece) => (piece === '' || PLAIN.test(piece) ? piece : inQuotes(piece)))
    .join('^%');
}

/**
 * A word between quotes that are written here, a quote inside as `""`: the program reads one
 * word, and whoever counts the quotes finds an odd number of them in front of every space.
 */
function inQuotes(piece) {
  return '"' + piece.replace(/(\\*)"/g, (m, slashes) => slashes + slashes + '""').replace(/(\\+)$/, (m) => m + m) + '"';
}

/** One argument, written for a shell of this kind. */
function quote(arg, kind) {
  arg = String(arg);
  if (arg !== '' && PLAIN.test(arg)) return arg;
  if (kind === 'posix') {
    // double quotes read better and are enough for a path or a sentence; anything the shell would
    // still look into goes in single quotes, where nothing is special
    if (!/["$`\\!\r\n]/.test(arg)) return '"' + arg + '"';
    // Git Bash drops carriage returns on its input. Have the shell put them in the word.
    return "'" + arg.replace(/'/g, "'\\''").replace(/\r/g, "'\"$(printf '\\r')\"'") + "'";
  }
  if (kind === 'cmd') return forCmd(arg);
  // PowerShell. Windows PowerShell 5 builds the program's command line carelessly: it adds quotes
  // around a word with a space and escapes nothing, so that is done here. PowerShell 7.3 and
  // later escape for the program themselves.
  const old = kind === 'powershell';
  if (old && arg === '') return "'\"\"'"; // it drops an empty word; this hands the program a pair of quotes
  // It adds its quotes only when a space stands outside its own count of the quotes in the word:
  // `x" y "z` it hands on bare, and the program reads three words. A word with both a quote and a
  // space is therefore given its quotes here, so that it adds none.
  const word = !old ? arg : /"/.test(arg) && /\s/.test(arg) ? inQuotes(arg) : forWindowsProgram(arg, /\s/.test(arg));
  // A physical line break leaves PowerShell waiting for more input. Put it in the
  // argument with PowerShell's escapes, protecting the other special characters first.
  if (/[\r\n]/.test(word)) return '"' + word.replace(/["$`]/g, '`$&').replace(/\r/g, '`r').replace(/\n/g, '`n') + '"';
  if (!/["$`]/.test(word)) return '"' + word + '"';
  return "'" + word.replace(/'/g, "''") + "'";
}

/** A whole command: the program and its arguments, as this shell wants them typed. */
function line(program, args, kind) {
  let head = quote(program, kind);
  // PowerShell takes a quoted first word for a string, not for a program to start
  if ((kind === 'powershell' || kind === 'pwsh') && head !== String(program)) head = '& ' + head;
  return [head].concat((args || []).map((a) => quote(a, kind))).join(' ');
}

module.exports = { kindOf, quote, line, PLAIN };
