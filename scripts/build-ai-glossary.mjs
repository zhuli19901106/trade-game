/**
 * Generate the backend AI glossary index from src/lib/glossary.ts so the AI
 * assistant and MCP clients can search the same 72 concepts as the UI.
 * Run via `npm run build:ai-glossary` (also invoked by build:installer).
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { createServer } from 'vite';

const root = process.cwd();
const server = await createServer({
  root,
  appType: 'custom',
  logLevel: 'silent',
  server: { middlewareMode: true },
});
try {
  const mod = await server.ssrLoadModule('/src/lib/glossary.ts');
  const entries = (mod.GLOSSARY_ENTRIES || []).map((entry) => ({
    id: entry.id,
    term: entry.term,
    category: entry.category,
    short: entry.short,
    detail: entry.detail || [],
    formula: entry.formula || null,
    source: entry.source || null,
    caveats: entry.caveats || [],
    related: entry.related || [],
    docSlug: entry.docSlug || null,
    docTitle: entry.docTitle || null,
  }));
  const target = path.join(root, 'backend', 'tradegame_backend', 'ai', 'glossary_index.json');
  mkdirSync(path.dirname(target), { recursive: true });
  writeFileSync(
    target,
    JSON.stringify(
      {
        version: 1,
        generated_at: new Date().toISOString(),
        count: entries.length,
        categories: mod.GLOSSARY_CATEGORIES || [],
        entries,
      },
      null,
      2,
    ) + '\n',
    'utf-8',
  );
  console.log(`[build-ai-glossary] wrote ${entries.length} entries -> ${path.relative(root, target)}`);
} finally {
  await server.close();
}
