#!/usr/bin/env node
/**
 * Encrypt a freshly generated dashboard data.js and every charts/*.js in place.
 *
 * Usage:
 *   node pin_publish.mjs --dir /path/to/site --pin-file /secure/path/pin.txt
 *   node pin_publish.mjs --dir /path/to/site --pin-stdin < /secure/source
 *
 * The PIN is never accepted in argv and never printed. Missing/empty PIN is a
 * safe no-op with a loud warning so a publisher can keep its plaintext fallback.
 * Node.js built-in crypto only; no npm packages.
 *
 * Wire format: data.js assigns window.GEX_ENCRYPTED_DATA with version, kind,
 * file, KDF, iterations, one fixed public 16-byte salt, a deterministic 12-byte
 * IV, and ciphertext_b64 (ciphertext || 16-byte GCM tag). Each chart assigns one
 * entry in window.GEX_ENCRYPTED_CHARTS with its deterministic IV and ciphertext.
 * One PBKDF2-HMAC-SHA256 derivation (600000 iterations) creates the shared
 * AES-256-GCM key for the full batch. IV = first 12 bytes of SHA-256(AAD || 0x00 ||
 * plaintext); AAD is `gex:v1:<file>`. This leaks same-file equality across publishes.
 */
import { createCipheriv, createHash, pbkdf2Sync } from 'node:crypto';
import { readFile, writeFile, rename, unlink, mkdtemp, readdir, stat, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { tmpdir } from 'node:os';

const ITERATIONS = 600_000;
const FIXED_SALT_B64 = 'BB8gq+myqpS3H5KP610UHA==';
const VERSION = 1;
const USAGE = `Usage:
  node pin_publish.mjs --dir <site-directory> --pin-file <path-to-secret-file>
  node pin_publish.mjs --dir <site-directory> --pin-stdin < <secure-source>

Encrypts data.js and every charts/*.js in place using one PBKDF2 derivation per
batch. The passphrase is read from a file or stdin, never from argv and never
printed. If the PIN source is absent or empty, leaves all files unchanged and
exits 0 with a warning (plaintext fallback).
`;

function options(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') { out.help = true; continue; }
    if (arg === '--pin-stdin') { out.pinStdin = true; continue; }
    if ((arg === '--dir' || arg === '--pin-file') && argv[i + 1]) {
      out[arg === '--dir' ? 'dir' : 'pinFile'] = argv[++i];
      continue;
    }
    throw new Error(`Unknown or incomplete option: ${arg}`);
  }
  if (out.pinStdin && out.pinFile) throw new Error('Use either --pin-file or --pin-stdin, not both.');
  return out;
}

function parseJsonAssignment(text, label) {
  const match = /^\s*(?:var|let|const)\s+DATA\s*=\s*([\s\S]*?)\s*;\s*$/.exec(text);
  if (!match) throw new Error(`${label}: expected the generated var DATA=<JSON>; format.`);
  let value;
  try { value = JSON.parse(match[1]); }
  catch { throw new Error(`${label}: DATA assignment is not valid JSON.`); }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(`${label}: DATA must be a JSON object.`);
  return Buffer.from(JSON.stringify(value), 'utf8');
}

function parseChartAssignment(text, label) {
  const prefix = 'window.CHARTS=window.CHARTS||{};';
  if (!text.startsWith(prefix)) throw new Error(`${label}: unexpected generated chart script format.`);
  const rest = text.slice(prefix.length);
  const match = /^window\.CHARTS\[("(?:[^"\\]|\\.)*")\]\s*=\s*("(?:[^"\\]|\\.)*");\s*$/.exec(rest);
  if (!match) throw new Error(`${label}: expected a generated window.CHARTS assignment.`);
  let symbol, dataUri;
  try { symbol = JSON.parse(match[1]); dataUri = JSON.parse(match[2]); }
  catch { throw new Error(`${label}: chart assignment has invalid JSON strings.`); }
  if (!/^[A-Za-z0-9][A-Za-z0-9.&_+-]*$/.test(symbol)) throw new Error(`${label}: chart symbol is invalid.`);
  if (typeof dataUri !== 'string' || !/^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/.test(dataUri)) {
    throw new Error(`${label}: expected a PNG data URI.`);
  }
  return { symbol, plain: Buffer.from(JSON.stringify({ symbol, data_uri: dataUri }), 'utf8') };
}

function b64(bytes) { return Buffer.from(bytes).toString('base64'); }
function jsString(s) { return JSON.stringify(s); }

export function deriveFileIv(plain, file) {
  const aad = Buffer.from(`gex:v1:${file}`, 'utf8');
  return createHash('sha256').update(aad).update(Buffer.from([0])).update(plain).digest().subarray(0, 12);
}

function encrypt(plain, key, file, kind, symbol, salt) {
  const aad = Buffer.from(`gex:v1:${file}`, 'utf8');
  const iv = deriveFileIv(plain, file);
  const cipher = createCipheriv('aes-256-gcm', key, iv);
  cipher.setAAD(aad);
  const ciphertext = Buffer.concat([cipher.update(plain), cipher.final(), cipher.getAuthTag()]);
  return {
    version: VERSION,
    kind,
    file,
    ...(symbol ? { symbol } : {}),
    ...(salt ? { kdf:'PBKDF2-SHA256', iterations:ITERATIONS, salt_b64:b64(salt) } : {}),
    cipher: 'AES-256-GCM',
    iv_b64: b64(iv),
    ciphertext_b64: b64(ciphertext)
  };
}

async function readPin(opts) {
  if (opts.pinStdin) {
    const chunks = [];
    for await (const chunk of process.stdin) chunks.push(chunk);
    return Buffer.concat(chunks).toString('utf8').replace(/[\r\n]+$/, '');
  }
  if (!opts.pinFile) return '';
  try { return (await readFile(opts.pinFile, 'utf8')).replace(/[\r\n]+$/, ''); }
  catch (err) { if (err.code === 'ENOENT') return ''; throw new Error(`Cannot read PIN source (${err.code || 'I/O error'}).`); }
}

async function main() {
  let opts;
  try { opts = options(process.argv.slice(2)); }
  catch (err) { process.stderr.write(`${err.message}\n${USAGE}`); process.exitCode = 2; return; }
  if (opts.help) { process.stdout.write(USAGE); return; }
  if (!opts.dir || (!opts.pinFile && !opts.pinStdin)) { process.stderr.write(USAGE); process.exitCode = 2; return; }
  const pin = await readPin(opts);
  if (!pin) {
    process.stderr.write('WARNING: PIN is missing or empty; leaving data.js and charts/*.js plaintext for this publish.\n');
    return;
  }
  const root = opts.dir;
  const dataPath = join(root, 'data.js');
  const chartsDir = join(root, 'charts');
  const chartNames = (await readdir(chartsDir)).filter(n => n.endsWith('.js')).sort();
  if (!chartNames.length) throw new Error('No charts/*.js files found; refusing to encrypt an incomplete set.');
  const dataText = await readFile(dataPath, 'utf8');
  if (dataText.includes('GEX_ENCRYPTED_DATA')) throw new Error('data.js is already encrypted; refusing to double-encrypt.');
  const dataPlain = parseJsonAssignment(dataText, 'data.js');

  // Use the deployment-fixed public salt and derive the shared key once.
  const salt = Buffer.from(FIXED_SALT_B64, 'base64');
  const key = pbkdf2Sync(Buffer.from(pin, 'utf8'), salt, ITERATIONS, 32, 'sha256');
  const entries = [];
  const dataEnvelope = encrypt(dataPlain, key, 'data.js', 'data', undefined, salt);
  entries.push({path:dataPath, output:`window.GEX_ENCRYPTED_DATA=${JSON.stringify(dataEnvelope)};\n`});
  for (const name of chartNames) {
    const path = join(chartsDir, name);
    const text = await readFile(path, 'utf8');
    if (text.includes('GEX_ENCRYPTED_CHARTS')) throw new Error(`${name} is already encrypted; refusing a mixed re-encryption.`);
    const parsed = parseChartAssignment(text, name);
    if (name !== `${parsed.symbol}.js`) throw new Error(`${name}: chart symbol does not match its filename.`);
    const file = `charts/${name}`;
    const envelope = encrypt(parsed.plain, key, file, 'chart', parsed.symbol, null);
    entries.push({path, output:`window.GEX_ENCRYPTED_CHARTS=window.GEX_ENCRYPTED_CHARTS||{};window.GEX_ENCRYPTED_CHARTS[${jsString(parsed.symbol)}]=${JSON.stringify(envelope)};\n`});
  }

  // Stage every output first. If a rename fails, restore already-replaced files.
  const stageDir = await mkdtemp(join(tmpdir(), 'gex-pin-publish-'));
  const staged = [];
  try {
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i];
      const s = await stat(e.path);
      const temp = join(stageDir, `${i}.new`);
      const backup = join(stageDir, `${i}.old`);
      await writeFile(temp, e.output, { mode: s.mode & 0o777 });
      staged.push({path:e.path,temp,backup,replaced:false});
    }
    for (const item of staged) {
      await rename(item.path, item.backup);
      try { await rename(item.temp, item.path); item.replaced = true; }
      catch (err) { await rename(item.backup, item.path); throw err; }
    }
  } catch (err) {
    for (const item of [...staged].reverse()) {
      try {
        if (item.replaced) await unlink(item.path);
        try { await rename(item.backup, item.path); } catch (restoreErr) { if (restoreErr.code !== 'ENOENT') throw restoreErr; }
      } catch {}
      try { await unlink(item.temp); } catch {}
    }
    throw new Error(`Encryption failed; staged changes were rolled back (${err.code || 'I/O error'}).`);
  } finally {
    for (const item of staged) { try { await unlink(item.temp); } catch {} try { await unlink(item.backup); } catch {} }
    try { await rm(stageDir, {recursive:true,force:true}); } catch {}
  }
  process.stdout.write(`Encrypted data.js and ${chartNames.length} chart files (PBKDF2-SHA256 ${ITERATIONS}, AES-256-GCM).\n`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(err => { process.stderr.write(`${err.message}\n`); process.exitCode = 1; });
}
