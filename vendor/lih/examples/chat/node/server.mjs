// Synthetic fixture only: the demo user header is not authentication.
import { createServer } from "node:http";
import { DatabaseSync } from "node:sqlite";

const ENFORCE_OWNER = true;
const READS_ENABLED = true;
const notFound = { code: "not-found", message: "Chat not found" };
const index = process.argv.indexOf("--db");
if (index < 0 || !process.argv[index + 1]) throw new Error("--db is required");
const database = new DatabaseSync(process.argv[index + 1]);
const server = createServer((request, response) => {
  const match = /^\/api\/chats\/([a-z0-9-]+)\/messages$/.exec(request.url);
  let row;
  if (match && READS_ENABLED) {
    row = ENFORCE_OWNER
      ? database.prepare("SELECT messages FROM chats WHERE id = ? AND owner = ?")
          .get(match[1], request.headers["x-demo-user"] ?? "")
      : database.prepare("SELECT messages FROM chats WHERE id = ?").get(match[1]);
  }
  const body = row ? { messages: JSON.parse(row.messages) } : notFound;
  response.writeHead(row ? 200 : 404, { "Content-Type": "application/json" });
  response.end(JSON.stringify(body));
});
server.listen(0, "127.0.0.1", () => {
  console.log(JSON.stringify({ port: server.address().port }));
});
process.on("SIGTERM", () => server.close(() => {
  database.close();
  process.exit(0);
}));
