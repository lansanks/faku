import { createServer } from "node:http";
import { createReadStream } from "node:fs";
import { stat } from "node:fs/promises";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL(".", import.meta.url));
const port = Number(process.argv[2] || 8765);
const appFiles = new Set(["/index.html", "/styles.css", "/training.js", "/app.js", "/dist/Cadence-debug.apk"]);
const types = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".webp": "image/webp",
  ".woff2": "font/woff2",
  ".svg": "image/svg+xml",
  ".apk": "application/vnd.android.package-archive",
};

const server = createServer(async (req, res) => {
  if (req.method !== "GET" && req.method !== "HEAD") {
    res.writeHead(405, { Allow: "GET, HEAD" }).end();
    return;
  }
  const path = new URL(req.url, "http://127.0.0.1").pathname.replace(/^\/$/, "/index.html");
  if (!appFiles.has(path) && !/^\/assets\/[a-z0-9-]+\.(webp|woff2|svg)$/.test(path)) {
    res.writeHead(404).end();
    return;
  }
  const target = join(root, path);
  try {
    const { size } = await stat(target);
    res.writeHead(200, { "Content-Type": types[extname(target)], "Content-Length": size, "X-Content-Type-Options": "nosniff" });
    if (req.method === "HEAD") res.end();
    else createReadStream(target).on("error", () => res.destroy()).pipe(res);
  } catch {
    res.writeHead(404).end();
  }
});

server.on("error", error => {
  console.error(`预览启动失败：${error.message}`);
  process.exitCode = 1;
});
server.listen(port, "127.0.0.1", () => {
  console.log(`Cadence 预览：http://127.0.0.1:${server.address().port}`);
});
