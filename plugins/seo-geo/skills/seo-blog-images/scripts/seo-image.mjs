#!/usr/bin/env node
// Adapted from Illyism/seo-skills (`content/seo-blog-images`), MIT License.
// Modified 2026 by Common Stewards: AI image generation removed completely; compresses and
// resizes real photographs, Playwright captures, and deterministic SVG charts via local sharp.
//
// Usage:
//   node seo-image.mjs --input raw/photo.jpg --out public/blog/topic/descriptive-name.webp
//   node seo-image.mjs --input raw/chart.svg --out public/blog/topic/benchmark-chart.webp --quality 80
import fs from "node:fs/promises";
import path from "node:path";
import { parseArgs } from "node:util";
import sharp from "sharp";

const { values: args } = parseArgs({
  options: {
    input: { type: "string" },
    out: { type: "string" },
    width: { type: "string", default: "1536" },
    quality: { type: "string", default: "82" },
  },
});

if (!args.input || !args.out) {
  console.error("Usage: node seo-image.mjs --input <image-or-svg> --out <path.webp|.jpg> [--width 1536] [--quality 82]");
  process.exit(1);
}

const maxWidth = Number(args.width);
const quality = Number(args.quality);
if (!Number.isInteger(maxWidth) || maxWidth <= 0) {
  console.error(`Invalid --width: ${args.width} (must be a positive integer)`);
  process.exit(1);
}
if (!Number.isFinite(quality) || quality < 1 || quality > 100) {
  console.error(`Invalid --quality: ${args.quality} (must be between 1 and 100)`);
  process.exit(1);
}

const outExt = path.extname(args.out).toLowerCase();
if (![".webp", ".jpg", ".jpeg"].includes(outExt)) {
  console.error(`Unsupported output extension "${outExt || "(none)"}": use .webp, .jpg, or .jpeg`);
  process.exit(1);
}

const raw = await fs.readFile(args.input);
if (/\.svg$/i.test(args.input) || /^\s*(?:<\?xml[\s\S]*?)?<svg\b/i.test(raw.subarray(0, 512).toString("utf8"))) {
  const svgText = raw.toString("utf8");
  if (/(?:xlink:)?href\s*=\s*["']\s*(?:https?:|file:|\/\/)/i.test(svgText)) {
    console.error("Refusing SVG with external or file:// href references.");
    process.exit(1);
  }
}

await fs.mkdir(path.dirname(args.out), { recursive: true });
const img = sharp(raw).resize({ width: maxWidth, withoutEnlargement: true });
const buf = outExt === ".webp"
  ? await img.webp({ quality }).toBuffer()
  : await img.jpeg({ quality, mozjpeg: true }).toBuffer();

await fs.writeFile(args.out, buf);
const { width, height } = await sharp(buf).metadata();
console.log(`${args.out} ${width}x${height} ${Math.round(buf.length / 1024)} KB`);
