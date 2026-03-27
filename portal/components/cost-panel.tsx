"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getCostToday, type CostToday } from "@/lib/api";
import { DollarSign } from "lucide-react";

export function CostPanel() {
  const [cost, setCost] = useState<CostToday | null>(null);

  useEffect(() => {
    getCostToday()
      .then(setCost)
      .catch(() => {});
    const interval = setInterval(
      () =>
        getCostToday()
          .then(setCost)
          .catch(() => {}),
      15000
    );
    return () => clearInterval(interval);
  }, []);

  const total = cost?.daily_total?.cost_usd ?? 0;
  const cap = cost?.global_cap_usd ?? 5;
  const pct = cap > 0 ? (total / cap) * 100 : 0;

  return (
    <motion.div
      className="space-y-4 p-6"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
    >
      <div>
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
          <DollarSign className="h-4 w-4 text-muted-foreground" />
          Cost Overview
        </h2>
        <p className="text-[12px] text-muted-foreground">
          Daily spend and budget utilization
        </p>
      </div>

      {/* Global summary */}
      <Card>
        <CardContent className="p-5">
          <div className="space-y-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              Daily Spend
            </p>
            <div className="flex items-baseline gap-1.5">
              <span className="text-3xl font-semibold tracking-tight">
                ${total.toFixed(3)}
              </span>
              <span className="text-[13px] text-muted-foreground">
                / ${cap.toFixed(2)}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
              <motion.div
                className="h-full rounded-full bg-foreground/80"
                initial={{ width: 0 }}
                animate={{ width: `${Math.min(pct, 100)}%` }}
                transition={{
                  duration: 1,
                  ease: [0.16, 1, 0.3, 1],
                }}
              />
            </div>
            <p className="text-[11px] text-muted-foreground">
              {cost?.daily_total?.call_count ?? 0} total API calls today ·{" "}
              {pct.toFixed(1)}% of budget used
            </p>
          </div>
        </CardContent>
      </Card>

      {/* Per-agent breakdown */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-[13px] font-medium">By Agent</CardTitle>
        </CardHeader>
        <CardContent>
          {!cost || !cost.by_agent || cost.by_agent.length === 0 ? (
            <p className="py-6 text-center text-[13px] text-muted-foreground">
              No agent usage today
            </p>
          ) : (
            <div className="space-y-4">
              {cost.by_agent.map((a, i) => {
                const agentPct =
                  a.cap_usd > 0 ? (a.cost_usd / a.cap_usd) * 100 : 0;
                return (
                  <motion.div
                    key={a.agent}
                    className="space-y-1.5"
                    initial={{ opacity: 0, x: -4 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{
                      delay: i * 0.04,
                      duration: 0.3,
                      ease: [0.16, 1, 0.3, 1],
                    }}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[12px]">{a.agent}</span>
                      <span className="text-[11px] text-muted-foreground">
                        ${a.cost_usd.toFixed(3)} / ${a.cap_usd.toFixed(2)}
                      </span>
                    </div>
                    <div className="h-1 w-full overflow-hidden rounded-full bg-muted">
                      <motion.div
                        className="h-full rounded-full"
                        style={{
                          backgroundColor:
                            agentPct > 80
                              ? "var(--destructive)"
                              : "var(--foreground)",
                          opacity: agentPct > 80 ? 1 : 0.7,
                        }}
                        initial={{ width: 0 }}
                        animate={{ width: `${Math.min(agentPct, 100)}%` }}
                        transition={{
                          duration: 0.8,
                          delay: i * 0.04,
                          ease: [0.16, 1, 0.3, 1],
                        }}
                      />
                    </div>
                    <p className="text-[10px] text-muted-foreground">
                      {a.call_count} calls · {agentPct.toFixed(0)}% used
                    </p>
                  </motion.div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}
