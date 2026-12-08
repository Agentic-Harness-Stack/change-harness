import crypto from "node:crypto";
import fs from "node:fs";

const args = process.argv.slice(2);
const keyPath = args.includes("--key") ? args[args.indexOf("--key") + 1] : null;
const outPath = args.includes("--out") ? args[args.indexOf("--out") + 1] : null;
const passphrase = fs.readFileSync(0, "utf8").trim();

if (!keyPath || !outPath) {
  console.error("--key and --out are required");
  process.exit(2);
}
if (!passphrase) {
  console.error("passphrase is required on stdin");
  process.exit(2);
}

const encrypted = fs.readFileSync(keyPath, "utf8");
const key = crypto.createPrivateKey({ key: encrypted, passphrase });
const plain = key.export({ type: "pkcs8", format: "pem" });
fs.writeFileSync(outPath, plain, { mode: 0o600 });
console.log(JSON.stringify({ ok: true, out: outPath }, null, 2));
