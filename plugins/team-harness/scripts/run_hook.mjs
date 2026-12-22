#!/usr/bin/env node
/**
 * Cross-platform Node.js bootstrap for team-harness and Antigravity hooks.
 *
 * Scans PATH in memory for a real Python 3.9+ binary (skipping Microsoft Store
 * WindowsApps stubs), spawns the target Python script once with stdin piped,
 * and applies scoped fail-closed fallback if Python is missing or the guard
 * process exits non-zero / crashes (`deny` when STEWARDS_FAIL_CLOSED=1, --agy,
 * noAccessPaths, allowedLanes, or invalid guard.json is active; otherwise read
 * tools fail open with a stderr warning, interactive mutating/MCP tools emit
 * `ask`, and non-interactive or unparseable mutating calls emit `deny`).
 */
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const SCRIPTS_DIR = path.dirname(__filename);
const READ_ONLY_TOOLS = new Set(["Read", "Glob", "Grep", "LS"]);
const INTERACTIVE_PERMISSION_MODES = new Set(["default", "plan", "auto", "acceptEdits", ""]);

function parseArgs(argv) {
  let mode = "pre-tool-use";
  let isAgy = false;
  let scriptOverride = "";
  let modeSet = false;

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--agy") {
      isAgy = true;
    } else if (arg === "--script" && i + 1 < argv.length) {
      scriptOverride = argv[i + 1];
      i += 1;
    } else if (arg.startsWith("--script=")) {
      scriptOverride = arg.slice("--script=".length);
    } else if (!arg.startsWith("-") && !modeSet) {
      mode = arg;
      modeSet = true;
    }
  }

  let targetScript = scriptOverride;
  if (!targetScript) {
    if (mode === "session-start") {
      targetScript = "check_python_env.py";
    } else if (isAgy) {
      targetScript = "agy_guard.py";
    } else {
      targetScript = "guard_actions.py";
    }
  }
  const resolvedScript = path.isAbsolute(targetScript)
    ? targetScript
    : path.join(SCRIPTS_DIR, targetScript);

  return { mode, isAgy, resolvedScript };
}

function isWindowsAppsStub(candidatePath) {
  return candidatePath.replace(/\//g, "\\").toLowerCase().includes("\\windowsapps\\");
}

function findPythonCandidates() {
  const isWin = process.platform === "win32";
  const names = isWin ? ["python.exe", "python3.exe"] : ["python3", "python"];
  const pathDirs = (process.env.PATH || "")
    .split(path.delimiter)
    .map((d) => d.trim().replace(/^"+|"+$/g, ""))
    .filter(Boolean);

  const fallbacks = isWin
    ? [
        process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "Programs", "Python", "Python313", "python.exe"),
        process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "Programs", "Python", "Python312", "python.exe"),
        process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "Programs", "Python", "Python311", "python.exe"),
        "C:\\Python313\\python.exe",
        "C:\\Python312\\python.exe",
      ].filter(Boolean)
    : ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"];

  const seen = new Set();
  const candidates = [];

  for (const dir of pathDirs) {
    for (const name of names) {
      const full = path.join(dir, name);
      const key = isWin ? full.toLowerCase() : full;
      if (seen.has(key) || isWindowsAppsStub(full)) continue;
      if (existsSync(full)) {
        seen.add(key);
        candidates.push(full);
      }
    }
  }

  // Only consult standard fallback paths when PATH itself contains no valid Python
  // (keeps PATH-stripped missing-Python tests deterministic).
  if (candidates.length === 0 && process.env.TEAM_HARNESS_NO_PYTHON_FALLBACK !== "1") {
    for (const full of fallbacks) {
      const key = isWin ? full.toLowerCase() : full;
      if (seen.has(key) || isWindowsAppsStub(full)) continue;
      if (existsSync(full)) {
        seen.add(key);
        candidates.push(full);
      }
    }
  }

  return candidates;
}

function defaultConfigDir() {
  return process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), ".claude");
}

function hasStrictIsolationConfig(configDir = defaultConfigDir()) {
  if (process.env.STEWARDS_FAIL_CLOSED === "1") {
    return true;
  }
  const guardPath = path.join(configDir, "guard.json");
  if (!existsSync(guardPath)) {
    return false;
  }
  try {
    const raw = readFileSync(guardPath, "utf8");
    const data = JSON.parse(raw);
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      return true;
    }
    if (
      Object.prototype.hasOwnProperty.call(data, "noAccessPaths") &&
      (!Array.isArray(data.noAccessPaths) || data.noAccessPaths.length > 0)
    ) {
      return true;
    }
    if (Object.prototype.hasOwnProperty.call(data, "allowedLanes")) {
      return true;
    }
    return false;
  } catch {
    return true;
  }
}

function emitPreToolUse(decision, reason) {
  process.stdout.write(
    `${JSON.stringify({
      hookSpecificOutput: {
        hookEventName: "PreToolUse",
        permissionDecision: decision,
        permissionDecisionReason: reason,
      },
    })}\n`,
  );
}

function emitFailClosed(mode, isAgy, reason, stdinBuf = Buffer.alloc(0)) {
  if (mode === "session-start") {
    process.stdout.write(`WARNING (team-harness SessionStart check):\n  - ${reason}\n`);
    return;
  }
  if (isAgy) {
    process.stdout.write(`${JSON.stringify({ decision: "deny", reason })}\n`);
    return;
  }
  if (hasStrictIsolationConfig()) {
    emitPreToolUse("deny", reason);
    return;
  }

  process.stderr.write(`team-harness guard warning (fallback): ${reason}\n`);
  let event = null;
  try {
    const raw = stdinBuf.toString("utf8").trim();
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        event = parsed;
      }
    }
  } catch {
    event = null;
  }

  if (!event) {
    emitPreToolUse("deny", reason);
    return;
  }

  const toolName = String(event.tool_name || "");
  if (READ_ONLY_TOOLS.has(toolName)) {
    return;
  }

  const permMode = String(event.permission_mode || "").trim();
  if (INTERACTIVE_PERMISSION_MODES.has(permMode)) {
    emitPreToolUse("ask", `Guard fallback (${reason}). Approve only if you asked for this action.`);
  } else {
    emitPreToolUse("deny", `Blocked (non-interactive permission_mode='${permMode}'): ${reason}`);
  }
}

function readStdin() {
  if (process.stdin.isTTY) {
    return Promise.resolve(Buffer.alloc(0));
  }
  return new Promise((resolve) => {
    const chunks = [];
    process.stdin.on("data", (chunk) => chunks.push(chunk));
    process.stdin.on("end", () => resolve(Buffer.concat(chunks)));
    process.stdin.on("error", () => resolve(Buffer.alloc(0)));
  });
}

function runPython(pythonBin, scriptPath, stdinBuf) {
  return new Promise((resolve) => {
    const child = spawn(pythonBin, [scriptPath], {
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    const outChunks = [];
    const errChunks = [];
    let spawnErr = null;

    child.stdout.on("data", (c) => outChunks.push(c));
    child.stderr.on("data", (c) => errChunks.push(c));
    child.on("error", (err) => {
      spawnErr = err;
    });
    child.on("close", (code) => {
      resolve({
        code: spawnErr ? -1 : (code ?? 1),
        spawnErr,
        stdout: Buffer.concat(outChunks).toString("utf8"),
        stderr: Buffer.concat(errChunks).toString("utf8"),
      });
    });

    child.stdin.on("error", () => {});
    if (stdinBuf.length > 0) {
      child.stdin.write(stdinBuf);
    }
    child.stdin.end();
  });
}

async function main() {
  const { mode, isAgy, resolvedScript } = parseArgs(process.argv.slice(2));
  const stdinBuf = await readStdin();

  if (!existsSync(resolvedScript)) {
    emitFailClosed(
      mode,
      isAgy,
      `Blocked (fail-closed): guard script not found at ${resolvedScript}.`,
      stdinBuf,
    );
    process.exit(0);
  }

  const candidates = findPythonCandidates();
  if (candidates.length === 0) {
    emitFailClosed(
      mode,
      isAgy,
      "Blocked (fail-closed): Python 3.9+ is missing from PATH or resolves only to a Windows Store stub, so team-harness safety checks cannot run. Install Python 3.12+ and disable the WindowsApps python.exe alias.",
      stdinBuf,
    );
    process.exit(0);
  }

  let lastResult = null;
  for (const py of candidates) {
    const res = await runPython(py, resolvedScript, stdinBuf);
    lastResult = res;
    // Exit code 9009 on Windows indicates an unconfigured Windows Store execution alias
    if (res.spawnErr || res.code === 9009) {
      continue;
    }
    break;
  }

  if (!lastResult || lastResult.spawnErr || lastResult.code !== 0) {
    const detail = lastResult?.spawnErr
      ? lastResult.spawnErr.message
      : `exit code ${lastResult?.code ?? "unknown"}`;
    emitFailClosed(
      mode,
      isAgy,
      `Blocked (fail-closed): team-harness safety guard failed (${detail}).`,
      stdinBuf,
    );
    process.exit(0);
  }

  if (lastResult.stderr) {
    process.stderr.write(lastResult.stderr);
  }

  if (mode === "session-start") {
    if (lastResult.stdout) {
      process.stdout.write(lastResult.stdout);
    }
    process.exit(0);
  }

  const trimmed = lastResult.stdout.trim();
  if (isAgy) {
    if (!trimmed) {
      emitFailClosed(mode, true, "Blocked (fail-closed): Antigravity guard produced empty output.", stdinBuf);
      process.exit(0);
    }
    try {
      JSON.parse(trimmed);
      process.stdout.write(`${trimmed}\n`);
    } catch {
      emitFailClosed(mode, true, "Blocked (fail-closed): Antigravity guard returned invalid JSON.", stdinBuf);
    }
    process.exit(0);
  }

  if (trimmed) {
    try {
      JSON.parse(trimmed);
      process.stdout.write(`${trimmed}\n`);
    } catch {
      emitFailClosed(mode, false, "Blocked (fail-closed): PreToolUse guard returned invalid JSON.", stdinBuf);
    }
  }
  process.exit(0);
}

main();
