"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getJobs, approveJob, type Job } from "@/lib/api";
import { Briefcase, Check, X } from "lucide-react";

interface JobsPanelProps {
  userId: string;
}

export function JobsPanel({ userId }: JobsPanelProps) {
  const [jobs, setJobs] = useState<Job[]>([]);

  const load = () => getJobs(userId).then(setJobs);

  useEffect(() => {
    load();
    const interval = setInterval(load, 8000);
    return () => clearInterval(interval);
  }, [userId]);

  const handleApprove = async (jobId: number, approved: boolean) => {
    await approveJob(userId, jobId, approved);
    load();
  };

  return (
    <motion.div
      className="space-y-4 p-6"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
    >
      <div>
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
          <Briefcase className="h-4 w-4 text-muted-foreground" />
          Jobs Queue
        </h2>
        <p className="text-[12px] text-muted-foreground">
          Background tasks and approval workflow
        </p>
      </div>
      <Card>
        <CardContent className="p-0">
          <div className="overflow-auto" style={{ maxHeight: "calc(100vh - 10rem)" }}>
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 z-10 border-b bg-card">
                <tr className="text-left text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <th className="px-4 py-2.5">ID</th>
                  <th className="px-4 py-2.5">Kind</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Result</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job, i) => (
                  <motion.tr
                    key={job.id}
                    className="border-b border-border/50 last:border-0 transition-colors hover:bg-muted/30"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ delay: i * 0.02, duration: 0.3 }}
                  >
                    <td className="px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
                      #{job.id}
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge variant="outline" className="text-[10px]">
                        {job.kind}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <div
                          className={`h-1.5 w-1.5 rounded-full ${
                            job.status === "done"
                              ? "bg-green-500"
                              : job.status === "failed"
                                ? "bg-red-500"
                                : job.status === "needs_approval"
                                  ? "bg-amber-500"
                                  : "bg-muted-foreground/40"
                          }`}
                        />
                        <span className="text-[12px]">{job.status}</span>
                      </div>
                    </td>
                    <td className="max-w-xs truncate px-4 py-2.5 text-[12px] text-muted-foreground">
                      {job.result_text || "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {job.status === "needs_approval" && (
                        <div className="flex justify-end gap-1">
                          <Button
                            size="icon-xs"
                            variant="ghost"
                            onClick={() => handleApprove(job.id, true)}
                            className="hover:bg-green-500/10"
                          >
                            <Check className="h-3 w-3 text-green-600" />
                          </Button>
                          <Button
                            size="icon-xs"
                            variant="ghost"
                            onClick={() => handleApprove(job.id, false)}
                            className="hover:bg-red-500/10"
                          >
                            <X className="h-3 w-3 text-red-500" />
                          </Button>
                        </div>
                      )}
                    </td>
                  </motion.tr>
                ))}
                {jobs.length === 0 && (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-12 text-center text-muted-foreground"
                    >
                      No jobs in queue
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
