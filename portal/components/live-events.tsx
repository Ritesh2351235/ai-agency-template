"use client";

import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "motion/react";
import { Card, CardContent } from "@/components/ui/card";
import {
  getRecentEvents,
  subscribeAgentEvents,
  type AgentEvent,
} from "@/lib/api";
import { BarChart3 } from "lucide-react";

const TYPE_COLORS: Record<string, string> = {
  round_start: "text-muted-foreground",
  tool_call: "text-blue-600 dark:text-blue-400",
  tool_result: "text-green-600 dark:text-green-400",
  agent_start: "text-purple-600 dark:text-purple-400",
  agent_done: "text-green-600 dark:text-green-400",
  handoff: "text-amber-600 dark:text-amber-400",
  thinking: "text-muted-foreground",
  error: "text-red-600 dark:text-red-400",
};

export function LiveEvents() {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getRecentEvents(100)
      .then(setEvents)
      .catch(() => {});

    const es = subscribeAgentEvents((event) => {
      setEvents((prev) => [...prev.slice(-199), event]);
    });

    return () => es.close();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events]);

  return (
    <motion.div
      className="space-y-4 p-6"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
    >
      <div>
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
          <BarChart3 className="h-4 w-4 text-muted-foreground" />
          Live Events
          {events.length > 0 && (
            <span className="ml-1 rounded-full bg-muted px-2 py-0.5 text-[10px] font-normal text-muted-foreground">
              {events.length}
            </span>
          )}
        </h2>
        <p className="text-[12px] text-muted-foreground">
          Real-time agent execution stream
        </p>
      </div>
      <Card>
        <CardContent className="p-0">
          <div
            className="overflow-auto font-mono text-[11px]"
            style={{ maxHeight: "calc(100vh - 10rem)" }}
          >
            {events.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 text-muted-foreground">
                <div className="mb-2 flex gap-1">
                  {[0, 1, 2].map((i) => (
                    <motion.div
                      key={i}
                      className="h-1 w-1 rounded-full bg-muted-foreground/30"
                      animate={{ opacity: [0.3, 1, 0.3] }}
                      transition={{
                        duration: 1.5,
                        repeat: Infinity,
                        delay: i * 0.2,
                      }}
                    />
                  ))}
                </div>
                <p className="text-[12px] font-sans">
                  Waiting for events...
                </p>
              </div>
            ) : (
              <div className="divide-y divide-border/30">
                <AnimatePresence initial={false}>
                  {events.map((evt, i) => (
                    <motion.div
                      key={`${evt.timestamp}-${i}`}
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: "auto" }}
                      transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
                      className="flex items-baseline gap-3 px-4 py-1.5 hover:bg-muted/30"
                    >
                      <span className="shrink-0 text-muted-foreground/50">
                        {new Date(evt.timestamp * 1000).toLocaleTimeString(
                          "en-US",
                          { hour12: false }
                        )}
                      </span>
                      <span
                        className={`shrink-0 w-[90px] ${TYPE_COLORS[evt.event_type] ?? "text-muted-foreground"}`}
                      >
                        {evt.event_type}
                      </span>
                      {evt.agent_name && (
                        <span className="shrink-0 text-foreground/70">
                          {evt.agent_name}
                        </span>
                      )}
                      {evt.tool_name && (
                        <span className="shrink-0 text-foreground/50">
                          {evt.tool_name}
                        </span>
                      )}
                      <span className="min-w-0 truncate text-muted-foreground">
                        {evt.detail}
                      </span>
                      {evt.duration_ms > 0 && (
                        <span className="ml-auto shrink-0 text-muted-foreground/50">
                          {evt.duration_ms}ms
                        </span>
                      )}
                    </motion.div>
                  ))}
                </AnimatePresence>
                <div ref={bottomRef} />
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}
