"use client";

import { useState } from "react";
import { Columns2, FileCode2, Rows3 } from "lucide-react";
import { Button } from "@/components/ui/button";

interface DiffLine {
  type: "context" | "remove" | "add";
  oldLine: number | null;
  newLine: number | null;
  text: string;
}

function computeLineDiff(before: string, after: string): {
  lines: DiffLine[];
  additions: number;
  deletions: number;
} {
  const beforeLines = before.split("\n");
  const afterLines = after.split("\n");
  const m = beforeLines.length;
  const n = afterLines.length;

  // Simple LCS table for accurate line-level GitHub-style diffs on small config blocks.
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      if (beforeLines[i] === afterLines[j]) {
        dp[i][j] = 1 + dp[i + 1][j + 1];
      } else {
        dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
  }

  const lines: DiffLine[] = [];
  let i = 0;
  let j = 0;
  let oldNum = 1;
  let newNum = 1;
  let additions = 0;
  let deletions = 0;

  while (i < m && j < n) {
    if (beforeLines[i] === afterLines[j]) {
      lines.push({
        type: "context",
        oldLine: oldNum++,
        newLine: newNum++,
        text: beforeLines[i],
      });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      lines.push({
        type: "remove",
        oldLine: oldNum++,
        newLine: null,
        text: beforeLines[i],
      });
      deletions++;
      i++;
    } else {
      lines.push({
        type: "add",
        oldLine: null,
        newLine: newNum++,
        text: afterLines[j],
      });
      additions++;
      j++;
    }
  }

  while (i < m) {
    lines.push({
      type: "remove",
      oldLine: oldNum++,
      newLine: null,
      text: beforeLines[i++],
    });
    deletions++;
  }

  while (j < n) {
    lines.push({
      type: "add",
      oldLine: null,
      newLine: newNum++,
      text: afterLines[j++],
    });
    additions++;
  }

  return { lines, additions, deletions };
}

export function GitHubDiffView({
  filePath,
  before,
  after,
}: {
  filePath: string;
  before: string;
  after: string;
}) {
  const [mode, setMode] = useState<"unified" | "split">("unified");
  const { lines, additions, deletions } = computeLineDiff(before, after);

  const beforeLines = before.split("\n");
  const afterLines = after.split("\n");

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-background/70">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/50 px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <FileCode2 className="size-3.5 text-muted-foreground" aria-hidden="true" />
          <span className="font-mono text-[11px] font-medium text-foreground">
            {filePath}
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-[11px] tabular-nums">
            <span className="font-semibold text-status-verified">+{additions}</span>
            <span className="font-semibold text-status-critical">-{deletions}</span>
          </span>
        </div>

        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant={mode === "unified" ? "secondary" : "ghost"}
            size="xs"
            onClick={() => setMode("unified")}
            className="gap-1 text-[11px]"
          >
            <Rows3 className="size-3" aria-hidden="true" />
            Unified
          </Button>
          <Button
            type="button"
            variant={mode === "split" ? "secondary" : "ghost"}
            size="xs"
            onClick={() => setMode("split")}
            className="gap-1 text-[11px]"
          >
            <Columns2 className="size-3" aria-hidden="true" />
            Split
          </Button>
        </div>
      </div>

      {mode === "unified" ? (
        <div className="overflow-x-auto font-mono text-xs leading-6">
          <table className="w-full border-collapse">
            <tbody>
              {lines.map((line, idx) => {
                const rowClass =
                  line.type === "remove"
                    ? "bg-status-critical/10 text-foreground"
                    : line.type === "add"
                      ? "bg-status-verified/10 text-foreground"
                      : "text-muted-foreground";
                const gutterClass =
                  line.type === "remove"
                    ? "bg-status-critical/15 text-status-critical"
                    : line.type === "add"
                      ? "bg-status-verified/15 text-status-verified"
                      : "text-muted-foreground/60";
                const sign =
                  line.type === "remove" ? "-" : line.type === "add" ? "+" : " ";

                return (
                  <tr key={idx} className={rowClass}>
                    <td
                      className={`w-9 select-none border-r border-border/50 px-2 text-right text-[11px] tabular-nums ${gutterClass}`}
                    >
                      {line.oldLine ?? ""}
                    </td>
                    <td
                      className={`w-9 select-none border-r border-border/50 px-2 text-right text-[11px] tabular-nums ${gutterClass}`}
                    >
                      {line.newLine ?? ""}
                    </td>
                    <td
                      className={`w-6 select-none text-center font-semibold ${gutterClass}`}
                    >
                      {sign}
                    </td>
                    <td className="px-3 whitespace-pre">{line.text}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid divide-y divide-border md:grid-cols-2 md:divide-x md:divide-y-0">
          <div className="overflow-x-auto font-mono text-xs leading-6">
            <table className="w-full border-collapse">
              <tbody>
                {beforeLines.map((text, idx) => {
                  const removed = lines.some(
                    (l) => l.type === "remove" && l.oldLine === idx + 1
                  );
                  return (
                    <tr
                      key={idx}
                      className={
                        removed ? "bg-status-critical/10 text-foreground" : "text-muted-foreground"
                      }
                    >
                      <td
                        className={`w-9 select-none border-r border-border/50 px-2 text-right text-[11px] tabular-nums ${
                          removed
                            ? "bg-status-critical/15 text-status-critical"
                            : "text-muted-foreground/60"
                        }`}
                      >
                        {idx + 1}
                      </td>
                      <td
                        className={`w-6 select-none text-center font-semibold ${
                          removed ? "bg-status-critical/15 text-status-critical" : ""
                        }`}
                      >
                        {removed ? "-" : " "}
                      </td>
                      <td className="px-3 whitespace-pre">{text}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="overflow-x-auto font-mono text-xs leading-6">
            <table className="w-full border-collapse">
              <tbody>
                {afterLines.map((text, idx) => {
                  const added = lines.some(
                    (l) => l.type === "add" && l.newLine === idx + 1
                  );
                  return (
                    <tr
                      key={idx}
                      className={
                        added ? "bg-status-verified/10 text-foreground" : "text-muted-foreground"
                      }
                    >
                      <td
                        className={`w-9 select-none border-r border-border/50 px-2 text-right text-[11px] tabular-nums ${
                          added
                            ? "bg-status-verified/15 text-status-verified"
                            : "text-muted-foreground/60"
                        }`}
                      >
                        {idx + 1}
                      </td>
                      <td
                        className={`w-6 select-none text-center font-semibold ${
                          added ? "bg-status-verified/15 text-status-verified" : ""
                        }`}
                      >
                        {added ? "+" : " "}
                      </td>
                      <td className="px-3 whitespace-pre">{text}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
