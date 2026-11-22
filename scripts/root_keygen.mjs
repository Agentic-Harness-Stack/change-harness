import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const value = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const keyOut = value("--key-out");
const publicOut = value("--public-out") || path.join(rootDir, "root", "trustees.public.pem");
const bits = Number(value("--bits") || 4096);
const passphrase = args.includes("--passphrase-stdin")
  ? fs.readFileSync(0, "utf8").trim()
  : process.env.ROOT_KEY_PASSPHRASE;

function fail(message) {
  console.error(message);
  process.exit(1);
}

if (!keyOut) fail("--key-out PATH is required");
if (!passphrase || passphrase.length < 16) fail("ROOT_KEY_PASSPHRASE must be set to at least 16 characters");
if (bits < 3072) fail("--bits must be at least 3072");

const privatePath = path.resolve(keyOut);
const publicPath = path.resolve(publicOut);
if (privatePath.startsWith(rootDir + path.sep)) fail("private key must be outside the repository");
if (privatePath === publicPath) fail("private and public paths must differ");
if (fs.existsSync(privatePath)) fail(`refusing to overwrite ${privatePath}`);
if (fs.existsSync(publicPath)) fail(`refusing to overwrite ${publicPath}`);

const { privateKey, publicKey } = crypto.generateKeyPairSync("rsa", {
  modulusLength: bits,
  publicExponent: 0x10001,
  privateKeyEncoding: {
    type: "pkcs8",
    format: "pem",
    cipher: "aes-256-cbc",
    passphrase,
  },
  publicKeyEncoding: { type: "spki", format: "pem" },
});

fs.mkdirSync(path.dirname(privatePath), { recursive: true, mode: 0o700 });
fs.writeFileSync(privatePath, privateKey, { mode: 0o600 });
fs.mkdirSync(path.dirname(publicPath), { recursive: true });
fs.writeFileSync(publicPath, publicKey, { mode: 0o644 });

const der = crypto.createPublicKey(publicKey).export({ type: "spki", format: "der" });
const fingerprint = crypto
  .createHash("sha256")
  .update(der)
  .digest("hex")
  .match(/.{2}/g)
  .join(":");

console.log(JSON.stringify({ private_key: privatePath, public_key: publicPath, fingerprint }, null, 2));
