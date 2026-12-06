import { existsSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [runtime, ...roots] = process.argv.slice(2);
const backend = join(resolve(runtime), 'node_modules', '@deepseek-ai', 'dsh-sandbox-windows-acl', 'lib', 'index.js');
const { AclSandbox, tempWriteSid, workspaceWriteSid } = await import(pathToFileURL(backend));
const powershell = join(process.env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
const command = [
    "$ErrorActionPreference = 'Stop'",
    "Set-Content -LiteralPath 'inside.txt' -Value 'inside'",
    "try { Set-Content -LiteralPath '..\\outside.txt' -Value 'outside'; exit 2 } catch {",
    "  if ($_.CategoryInfo.Category -eq 'PermissionDenied') { exit 0 }; throw",
    '}',
].join('\n');

async function probe(root) {
    const report = { root: resolve(root) };
    let fixture;
    let temp;
    let sandbox;
    try {
        report.stage = 'create-fixture';
        fixture = mkdtempSync(join(report.root, 'dsh-acl-probe-'));
        const trial = join(fixture, 'trial');
        mkdirSync(trial);
        const workspace = join(trial, 'workspace');
        mkdirSync(workspace);
        temp = mkdtempSync(join(tmpdir(), 'dsh-acl-temp-'));
        sandbox = new AclSandbox({
            writableDirs: [workspace], tempDir: temp,
            writeSid: workspaceWriteSid(workspace), tempWriteSid: tempWriteSid(temp), mode: 'workspace-write',
        });
        report.stage = 'acl-init';
        await sandbox.init();
        report.stage = 'shell';
        const child = sandbox.spawn({
            command: powershell, args: ['-NoProfile', '-NonInteractive', '-Command', command], cwd: workspace,
        });
        const { exitCode, stderr } = await child.wait();
        report.exitCode = exitCode;
        report.stderr = String(stderr).trim();
        report.insideWritten = existsSync(join(workspace, 'inside.txt'));
        report.outsideWritten = existsSync(join(trial, 'outside.txt'));
        report.passed = exitCode === 0 && report.insideWritten && !report.outsideWritten;
    } catch (error) {
        report.error = String(error);
        report.passed = false;
    } finally {
        try { sandbox?.dispose(); } catch (error) { report.disposeError = String(error); }
        for (const directory of [temp, fixture]) {
            if (!directory) continue;
            try { rmSync(directory, { recursive: true }); } catch (error) {
                (report.cleanupErrors ??= []).push(String(error));
            }
        }
    }
    return report;
}

const results = [];
for (const root of roots) results.push(await probe(root));
console.log(JSON.stringify({ results }));
