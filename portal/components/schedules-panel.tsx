"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { getSchedules, type Schedule } from "@/lib/api";
import { Clock } from "lucide-react";

interface SchedulesPanelProps {
  userId: string;
}

export function SchedulesPanel({ userId }: SchedulesPanelProps) {
  const [schedules, setSchedules] = useState<Schedule[]>([]);

  useEffect(() => {
    getSchedules(userId)
      .then(setSchedules)
      .catch(() => {});
    const interval = setInterval(
      () =>
        getSchedules(userId)
          .then(setSchedules)
          .catch(() => {}),
      30000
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
          <Clock className="h-4 w-4 text-muted-foreground" />
          Schedules
        </h2>
        <p className="text-[12px] text-muted-foreground">
          Recurring automated tasks
        </p>
      </div>
      <Card>
        <CardContent className="p-0">
          <div className="overflow-auto" style={{ maxHeight: "calc(100vh - 10rem)" }}>
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 z-10 border-b bg-card">
                <tr className="text-left text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <th className="px-4 py-2.5">Name</th>
                  <th className="px-4 py-2.5">Cron</th>
                  <th className="px-4 py-2.5">Kind</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Created</th>
                </tr>
              </thead>
              <tbody>
                {schedules.map((s, i) => (
                  <motion.tr
                    key={s.id}
                    className="border-b border-border/50 last:border-0 transition-colors hover:bg-muted/30"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ delay: i * 0.03, duration: 0.3 }}
                  >
                    <td className="px-4 py-2.5 font-medium">{s.name}</td>
                    <td className="px-4 py-2.5">
                      <code className="rounded bg-muted px-1.5 py-0.5 text-[10px]">
                        {s.cron_expr}
                      </code>
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge variant="outline" className="text-[10px]">
                        {s.kind}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <div
                          className={`h-1.5 w-1.5 rounded-full ${
                            s.enabled ? "bg-green-500" : "bg-muted-foreground/30"
                          }`}
                        />
                        <span className="text-[12px] text-muted-foreground">
                          {s.enabled ? "Active" : "Paused"}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-right text-[11px] text-muted-foreground">
                      {new Date(s.created_at).toLocaleDateString()}
                    </td>
                  </motion.tr>
                ))}
                {schedules.length === 0 && (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-12 text-center text-muted-foreground"
                    >
                      No schedules configured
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
