"use client";

import { useMemo, useState } from "react";
import { GitCompareArrows } from "lucide-react";
import {
  ContradictionCompareCard,
  type ContradictionViewItem,
} from "@/components/business/ContradictionCompareCard";

export function WorkspaceContradictionsList({
  items: initialItems,
}: {
  items: ContradictionViewItem[];
}) {
  const [items, setItems] = useState<ContradictionViewItem[]>(initialItems);
  const [filter, setFilter] = useState<"OPEN" | "CROSS" | "RESOLVED" | "ALL">(
    "OPEN",
  );

  const visible = useMemo(() => {
    return items.filter((item) => {
      if (filter === "OPEN") return !item.resolved;
      if (filter === "RESOLVED") return item.resolved;
      if (filter === "CROSS") return item.isCrossDocument && !item.resolved;
      return true;
    });
  }, [items, filter]);

  const openCount = items.filter((i) => !i.resolved).length;
  const crossCount = items.filter((i) => i.isCrossDocument && !i.resolved).length;
  const resolvedCount = items.filter((i) => i.resolved).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5">
        {(
          [
            ["OPEN", `Unresolved (${openCount})`],
            ["CROSS", `Cross-Document (${crossCount})`],
            ["RESOLVED", `Resolved (${resolvedCount})`],
            ["ALL", `All (${items.length})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setFilter(key)}
            className={`rounded-xl px-3 py-1.5 text-xs font-bold transition ${
              filter === key
                ? "bg-slate-900 text-white"
                : "border border-slate-300 bg-white text-slate-600 hover:bg-slate-50"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {visible.length === 0 ? (
        <div className="rounded-2xl border border-slate-300/80 bg-white p-10 text-center shadow-2xs">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-amber-400">
            <GitCompareArrows className="h-6 w-6" />
          </div>
          <h2 className="mt-4 text-base font-bold text-slate-900">
            No contradictions in this view
          </h2>
          <p className="mx-auto mt-1.5 max-w-lg text-xs leading-relaxed text-slate-600">
            Upload multiple policies or SOPs in this workspace to automatically
            surface conflicting rules across documents via the NLI Contradiction
            Engine.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {visible.map((c) => (
            <ContradictionCompareCard
              key={c.id}
              item={c}
              onStatusChange={(id, nextResolved) =>
                setItems((prev) =>
                  prev.map((row) =>
                    row.id === id ? { ...row, resolved: nextResolved } : row,
                  ),
                )
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}
