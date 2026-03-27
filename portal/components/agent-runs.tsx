"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { getAgentRuns, type AgentRun } from "@/lib/api";
import { Activity } from "lucide-react";

interface AgentRunsProps {
  userId: string;
}

export function AgentRuns({ userId }: AgentRunsProps) {
  const [runs, setRuns] = useState<AgentRun[]>([]);

  useEffect(() => {
    getAgentRuns(userId).then(setRuns);
    const interval = setInterval(
      () => getAgentRuns(userId).then(setRuns),
      10000
    );
    return () => clearInterval(interval);
  }, [userId]);

  return (
    <motion.div
      className="space-y-4 p-6"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
    >
      <div>
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
          <Activity className="h-4 w-4 text-muted-foreground" />
          Agent Runs
        </h2>
        <p className="text-[12px] text-muted-foreground">
          Execution history across all agents
        </p>
      </div>
      <Card>
        <CardContent className="p-0">
          <div className="overflow-auto" style={{ maxHeight: "calc(100vh - 10rem)" }}>
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 z-10 border-b bg-card">
                <tr className="text-left text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <th className="px-4 py-2.5">Agent</th>
                  <th className="px-4 py-2.5">Task</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Duration</th>
                  <th className="px-4 py-2.5 text-right">Time</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run, i) => (
                  <motion.tr
                    key={run.id}
                    className="border-b border-border/50 last:border-0 transition-colors hover:bg-muted/30"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ delay: i * 0.02, duration: 0.3 }}
                  >
                    <td className="px-4 py-2.5">
                      <Badge
                        variant="outline"
                        className="font-mono text-[10px]"
                      >
                        {run.tool_name}
                      </Badge>
                    </td>
                    <td className="max-w-xs truncate px-4 py-2.5 text-muted-foreground">
                      {run.task}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <div
                          className={`h-1.5 w-1.5 rounded-full ${
                            run.status === "ok"
                              ? "bg-green-500"
                              : "bg-red-500"
                          }`}
                        />
                        <span className="text-[12px] text-muted-foreground">
                          {run.status}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-[11px] text-muted-foreground">
                      {run.duration_ms.toLocaleString()}ms
                    </td>
                    <td className="px-4 py-2.5 text-right text-[11px] text-muted-foreground">
                      {new Date(run.created_at).toLocaleTimeString()}
                    </td>
                  </motion.tr>
                ))}
                {runs.length === 0 && (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-12 text-center text-muted-foreground"
                    >
                      No agent runs yet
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
