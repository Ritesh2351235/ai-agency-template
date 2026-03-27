"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  getStats,
  getCostToday,
  getAgentRuns,
  getJobs,
  type Stats,
  type CostToday,
  type AgentRun,
  type Job,
} from "@/lib/api";
import {
  DollarSign,
  MessageSquare,
  Zap,
  Clock,
  Activity,
  Briefcase,
} from "lucide-react";
import { cn } from "@/lib/utils";

interface DashboardProps {
  userId: string;
}

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06 } },
};

const fadeUp = {
  hidden: { opacity: 0, y: 8 },
  show: { opacity: 1, y: 0, transition: { duration: 0.35, ease: [0.16, 1, 0.3, 1] as const } },
};

export function Dashboard({ userId }: DashboardProps) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [cost, setCost] = useState<CostToday | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);

  useEffect(() => {
    const load = async () => {
      const [s, c, r, j] = await Promise.all([
        getStats().catch(() => null),
        getCostToday().catch(() => null),
        getAgentRuns(userId, 10).catch(() => []),
        getJobs(userId, 10).catch(() => []),
      ]);
      if (s) setStats(s);
      if (c) setCost(c);
      setRuns(r);
      setJobs(j);
    };
    load();
    const interval = setInterval(load, 15000);
    return () => clearInterval(interval);
  }, [userId]);

  return (
    <motion.div
      className="space-y-6 p-6"
      variants={stagger}
      initial="hidden"
      animate="show"
    >
      <motion.div variants={fadeUp}>
        <h2 className="text-[15px] font-semibold tracking-tight">Dashboard</h2>
        <p className="text-[12px] text-muted-foreground">Real-time system overview</p>
      </motion.div>

      {/* Stat cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            title: "Messages",
            value: stats?.total_messages ?? 0,
            icon: MessageSquare,
          },
          {
            title: "Tokens Used",
            value: stats?.total_tokens_used?.toLocaleString() ?? "0",
            icon: Zap,
          },
          {
            title: "Cost Today",
            value: `$${cost?.daily_total?.cost_usd?.toFixed(3) ?? "0.000"}`,
            sub: `of $${cost?.global_cap_usd?.toFixed(2) ?? "5.00"} cap`,
            icon: DollarSign,
          },
          {
            title: "Avg Response",
            value: `${stats?.avg_response_time_ms ?? 0}ms`,
            icon: Clock,
          },
        ].map((stat, i) => (
          <motion.div key={stat.title} variants={fadeUp}>
            <Card>
              <CardContent className="flex items-center gap-3 p-4">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-muted">
                  <stat.icon className="h-4 w-4 text-muted-foreground" />
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                    {stat.title}
                  </p>
                  <p className="text-lg font-semibold leading-tight tracking-tight">
                    {stat.value}
                  </p>
                  {stat.sub && (
                    <p className="text-[10px] text-muted-foreground">{stat.sub}</p>
                  )}
                </div>
              </CardContent>
            </Card>
          </motion.div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {/* Recent agent runs */}
        <motion.div variants={fadeUp}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-[13px] font-medium">
                <Activity className="h-3.5 w-3.5 text-muted-foreground" />
                Recent Agent Runs
              </CardTitle>
            </CardHeader>
            <CardContent>
              {runs.length === 0 ? (
                <p className="py-4 text-center text-[13px] text-muted-foreground">
                  No runs yet
                </p>
              ) : (
                <div className="space-y-2">
                  {runs.map((run) => (
                    <div
                      key={run.id}
                      className="flex items-center justify-between rounded-lg px-2 py-1.5 text-[13px] transition-colors hover:bg-muted/50"
                    >
                      <div className="flex items-center gap-2">
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {run.tool_name}
                        </Badge>
                        <span className="max-w-[180px] truncate text-muted-foreground">
                          {run.task}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusDot status={run.status} />
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {run.duration_ms}ms
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* Recent jobs */}
        <motion.div variants={fadeUp}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-[13px] font-medium">
                <Briefcase className="h-3.5 w-3.5 text-muted-foreground" />
                Recent Jobs
              </CardTitle>
            </CardHeader>
            <CardContent>
              {jobs.length === 0 ? (
                <p className="py-4 text-center text-[13px] text-muted-foreground">
                  No jobs yet
                </p>
              ) : (
                <div className="space-y-2">
                  {jobs.map((job) => (
                    <div
                      key={job.id}
                      className="flex items-center justify-between rounded-lg px-2 py-1.5 text-[13px] transition-colors hover:bg-muted/50"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] text-muted-foreground">
                          #{job.id}
                        </span>
                        <Badge variant="outline" className="text-[10px]">
                          {job.kind}
                        </Badge>
                      </div>
                      <Badge
                        variant={
                          job.status === "done"
                            ? "default"
                            : job.status === "failed"
                              ? "destructive"
                              : "secondary"
                        }
                        className="text-[10px]"
                      >
                        {job.status}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </motion.div>
      </div>

      {/* Cost by agent */}
      {cost && cost.by_agent && cost.by_agent.length > 0 && (
        <motion.div variants={fadeUp}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-[13px] font-medium">
                <DollarSign className="h-3.5 w-3.5 text-muted-foreground" />
                Cost by Agent
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-3">
                {cost.by_agent.map((a) => {
                  const pct =
                    a.cap_usd > 0 ? (a.cost_usd / a.cap_usd) * 100 : 0;
                  return (
                    <div key={a.agent} className="space-y-1">
                      <div className="flex items-center justify-between text-[12px]">
                        <span className="font-mono">{a.agent}</span>
                        <span className="text-muted-foreground">
                          ${a.cost_usd.toFixed(3)} / ${a.cap_usd.toFixed(2)}
                        </span>
                      </div>
                      <div className="h-1 w-full overflow-hidden rounded-full bg-muted">
                        <motion.div
                          className="h-full rounded-full bg-foreground/80"
                          initial={{ width: 0 }}
                          animate={{ width: `${Math.min(pct, 100)}%` }}
                          transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        </motion.div>
      )}
    </motion.div>
  );
}

function StatusDot({ status }: { status: string }) {
  return (
    <div
      className={cn(
        "h-1.5 w-1.5 rounded-full",
        status === "ok"
          ? "bg-green-500"
          : status === "error"
            ? "bg-red-500"
            : "bg-yellow-500"
      )}
    />
  );
}

