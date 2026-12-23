import { createHash } from "node:crypto";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const dist = resolve(import.meta.dirname, "../backend/game/admin/dist");
const notice = resolve(dist, "THIRD_PARTY_NOTICES.txt");
writeFileSync(notice, readFileSync(notice, "utf8").replaceAll("\r\n", "\n"));
const assets = readdirSync(resolve(dist, "assets")).map(name => `assets/${name}`);
const files = ["index.html", "THIRD_PARTY_NOTICES.txt", ...assets];
const manifest = Object.fromEntries(files.map(name => [
  name, createHash("sha256").update(readFileSync(resolve(dist, name))).digest("hex"),
]));
writeFileSync(resolve(dist, "checksums.json"), JSON.stringify(manifest, null, 2) + "\n");
