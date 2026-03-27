"use client";

import { cn } from "@/lib/utils";
import {
  MessageSquare,
  BarChart3,
  Briefcase,
  Shield,
  DollarSign,
  Activity,
  Clock,
  LayoutDashboard,
  Sparkles,
} from "lucide-react";

export type Page =
  | "chat"
  | "dashboard"
  | "agents"
  | "jobs"
  | "cost"
  | "policy"
  | "events"
  | "schedules";

const NAV_ITEMS: { page: Page; label: string; icon: React.ElementType }[] = [
  { page: "chat", label: "Chat", icon: MessageSquare },
  { page: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { page: "agents", label: "Agent Runs", icon: Activity },
  { page: "jobs", label: "Jobs", icon: Briefcase },
  { page: "cost", label: "Cost", icon: DollarSign },
  { page: "policy", label: "Policy Log", icon: Shield },
  { page: "events", label: "Live Events", icon: BarChart3 },
  { page: "schedules", label: "Schedules", icon: Clock },
];

interface SidebarProps {
  currentPage: Page;
  onNavigate: (page: Page) => void;
}

export function Sidebar({ currentPage, onNavigate }: SidebarProps) {
  return (
    <aside className="flex h-full w-[220px] flex-col border-r border-sidebar-border bg-sidebar">
      {/* Brand */}
      <div className="flex items-center gap-2.5 px-5 py-5">
        <div className="flex h-7 w-7 items-center justify-center rounded-md bg-foreground">
          <Sparkles className="h-3.5 w-3.5 text-background" />
        </div>
        <div className="flex flex-col">
          <span className="text-[13px] font-semibold leading-none tracking-tight">
            AI Agency
          </span>
          <span className="mt-0.5 text-[10px] leading-none text-muted-foreground">
            Control Portal
          </span>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 space-y-0.5 px-3 pt-2">
        {NAV_ITEMS.map(({ page, label, icon: Icon }) => {
          const active = currentPage === page;
          return (
            <button
              key={page}
              onClick={() => onNavigate(page)}
              className={cn(
                "group flex w-full items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13px] transition-all duration-150",
                active
                  ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                  : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-sidebar-foreground"
              )}
            >
              <Icon
                className={cn(
                  "h-[15px] w-[15px] transition-colors duration-150",
                  active ? "text-foreground" : "text-muted-foreground/70 group-hover:text-muted-foreground"
                )}
                strokeWidth={active ? 2 : 1.5}
              />
              {label}
            </button>
          );
        })}
      </nav>

      {/* Footer */}
      <div className="border-t border-sidebar-border px-5 py-3">
        <div className="flex items-center gap-2">
          <div className="h-1.5 w-1.5 rounded-full bg-green-500" />
          <span className="text-[10px] text-muted-foreground">Engine online</span>
        </div>
      </div>
    </aside>
  );
}
