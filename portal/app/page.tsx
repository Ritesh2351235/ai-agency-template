"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Sidebar, type Page } from "@/components/sidebar";
import { Chat } from "@/components/chat";
import { Dashboard } from "@/components/dashboard";
import { AgentRuns } from "@/components/agent-runs";
import { JobsPanel } from "@/components/jobs-panel";
import { CostPanel } from "@/components/cost-panel";
import { PolicyLog } from "@/components/policy-log";
import { LiveEvents } from "@/components/live-events";
import { SchedulesPanel } from "@/components/schedules-panel";

const USER_ID = process.env.NEXT_PUBLIC_USER_ID || "client1";

const PAGES: Record<Page, React.ComponentType<{ userId: string }> | React.ComponentType> = {
  chat: Chat,
  dashboard: Dashboard,
  agents: AgentRuns,
  jobs: JobsPanel,
  cost: CostPanel,
  policy: PolicyLog,
  events: LiveEvents,
  schedules: SchedulesPanel,
};

export default function Home() {
  const [page, setPage] = useState<Page>("chat");

  const PageComponent = PAGES[page];
  const needsUserId = ["chat", "dashboard", "agents", "jobs", "schedules"].includes(page);

  return (
    <div className="flex h-svh overflow-hidden bg-background">
      <Sidebar currentPage={page} onNavigate={setPage} />
      <main className="relative flex-1 overflow-hidden">
        <AnimatePresence mode="wait">
          <motion.div
            key={page}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            className="h-full overflow-auto"
          >
            {needsUserId ? (
              <PageComponent userId={USER_ID} />
            ) : (
              /* @ts-expect-error — components without userId prop */
              <PageComponent />
            )}
          </motion.div>
        </AnimatePresence>
      </main>
    </div>
  );
}
