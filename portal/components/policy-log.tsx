"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { getPolicyLog, type PolicyDecision } from "@/lib/api";
import { Shield } from "lucide-react";

export function PolicyLog() {
  const [decisions, setDecisions] = useState<PolicyDecision[]>([]);

  useEffect(() => {
    getPolicyLog()
      .then(setDecisions)
      .catch(() => {});
    const interval = setInterval(
      () =>
        getPolicyLog()
          .then(setDecisions)
          .catch(() => {}),
      15000
    );
    return () => clearInterval(interval);
  }, []);

  return (
    <motion.div
      className="space-y-4 p-6"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
    >
      <div>
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
          <Shield className="h-4 w-4 text-muted-foreground" />
          Policy Log
        </h2>
        <p className="text-[12px] text-muted-foreground">
          Every tool call policy decision
        </p>
      </div>
      <Card>
        <CardContent className="p-0">
          <div className="overflow-auto" style={{ maxHeight: "calc(100vh - 10rem)" }}>
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 z-10 border-b bg-card">
                <tr className="text-left text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <th className="px-4 py-2.5">Tool</th>
                  <th className="px-4 py-2.5">Class</th>
                  <th className="px-4 py-2.5">Decision</th>
                  <th className="px-4 py-2.5">Reason</th>
                  <th className="px-4 py-2.5 text-right">Time</th>
                </tr>
              </thead>
              <tbody>
                {decisions.map((d, i) => (
                  <motion.tr
                    key={d.id}
                    className="border-b border-border/50 last:border-0 transition-colors hover:bg-muted/30"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ delay: i * 0.015, duration: 0.25 }}
                  >
                    <td className="px-4 py-2.5">
                      <Badge
                        variant="outline"
                        className="font-mono text-[10px]"
                      >
                        {d.tool_name}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`text-[11px] font-medium ${
                          d.action_class === "AUTO"
                            ? "text-green-600 dark:text-green-400"
                            : d.action_class === "BLOCKED"
                              ? "text-red-600 dark:text-red-400"
                              : "text-amber-600 dark:text-amber-400"
                        }`}
                      >
                        {d.action_class}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <div
                          className={`h-1.5 w-1.5 rounded-full ${
                            d.decision === "allow"
                              ? "bg-green-500"
                              : d.decision === "deny"
                                ? "bg-red-500"
                                : "bg-amber-500"
                          }`}
                        />
                        <span className="text-[12px]">{d.decision}</span>
                      </div>
                    </td>
                    <td className="max-w-xs truncate px-4 py-2.5 text-[12px] text-muted-foreground">
                      {d.reason || "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right text-[11px] text-muted-foreground">
                      {new Date(d.created_at).toLocaleTimeString()}
                    </td>
                  </motion.tr>
                ))}
                {decisions.length === 0 && (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-12 text-center text-muted-foreground"
                    >
                      No policy decisions logged
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}
