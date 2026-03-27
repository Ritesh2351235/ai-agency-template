"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { motion, AnimatePresence } from "motion/react";
import { Button } from "@/components/ui/button";
import { ArrowUp, Bot, Loader2, Square } from "lucide-react";
import { streamChat, getHistory, type Message } from "@/lib/api";
import { cn } from "@/lib/utils";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface ChatProps {
  userId: string;
}

export function Chat({ userId }: ChatProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [activeAgent, setActiveAgent] = useState<string | null>(null);
  const [isLoadingHistory, setIsLoadingHistory] = useState(true);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const shouldAutoScroll = useRef(true);
  const abortRef = useRef<AbortController | null>(null);

  // Load history
  useEffect(() => {
    getHistory(userId)
      .then(setMessages)
      .finally(() => setIsLoadingHistory(false));
  }, [userId]);

  // Auto-scroll
  useLayoutEffect(() => {
    if (shouldAutoScroll.current && scrollContainerRef.current) {
      const el = scrollContainerRef.current;
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, streamingText]);

  // Handle scroll to detect user scroll-up
  const handleScroll = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const isNearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    shouldAutoScroll.current = isNearBottom;
  }, []);

  // Auto-resize textarea
  const resizeTextarea = useCallback(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
  }, []);

  const handleSend = useCallback(async () => {
    const text = input.trim();
    if (!text || isStreaming) return;

    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
    shouldAutoScroll.current = true;

    const userMsg: Message = { role: "user", content: text };
    setMessages((prev) => [...prev, userMsg]);
    setIsStreaming(true);
    setStreamingText("");
    setActiveAgent(null);

    try {
      await streamChat(text, userId, (event) => {
        const type = event.type as string;
        if (type === "text") {
          setStreamingText(event.content as string);
        } else if (type === "agent_start") {
          setActiveAgent(event.agent as string);
        } else if (type === "agent_done") {
          setActiveAgent(null);
        }
        if (type === "done") {
          const reply = (event.reply as string) || "";
          if (reply) {
            setMessages((prev) => [
              ...prev,
              { role: "assistant", content: reply },
            ]);
          }
          setStreamingText("");
          setActiveAgent(null);
          setIsStreaming(false);
        }
      });
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "Something went wrong. Please try again.",
        },
      ]);
      setIsStreaming(false);
      setStreamingText("");
      setActiveAgent(null);
    }
    textareaRef.current?.focus();
  }, [input, isStreaming, userId]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        handleSend();
      }
    },
    [handleSend]
  );

  return (
    <div className="flex h-full flex-col">
      {/* Messages area */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto"
      >
        <div className="mx-auto max-w-[680px] px-4 py-6">
          {/* Empty state */}
          {isLoadingHistory ? (
            <div className="flex items-center justify-center pt-32">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground/50" />
            </div>
          ) : messages.length === 0 && !isStreaming ? (
            <motion.div
              initial={{ opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
              className="flex flex-col items-center gap-3 pt-28 text-center"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-muted">
                <Bot className="h-5 w-5 text-muted-foreground" />
              </div>
              <div>
                <h3 className="text-[15px] font-medium">How can I help?</h3>
                <p className="mt-1 text-[13px] text-muted-foreground">
                  Ask anything — I can research, draft emails, manage tasks, and more.
                </p>
              </div>
            </motion.div>
          ) : (
            <div className="space-y-5">
              <AnimatePresence initial={false}>
                {messages.map((msg, i) => (
                  <motion.div
                    key={`msg-${i}`}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{
                      duration: 0.3,
                      ease: [0.16, 1, 0.3, 1],
                    }}
                  >
                    <MessageRow message={msg} />
                  </motion.div>
                ))}
              </AnimatePresence>

              {/* Streaming response */}
              {isStreaming && (
                <motion.div
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.25 }}
                >
                  {/* Agent activity indicator */}
                  {activeAgent && (
                    <div className="mb-3 flex items-center gap-2 pl-10">
                      <div className="flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1">
                        <Loader2 className="h-3 w-3 animate-spin text-muted-foreground" />
                        <span className="text-[11px] text-muted-foreground">
                          Running {activeAgent}
                        </span>
                      </div>
                    </div>
                  )}

                  {streamingText ? (
                    <MessageRow
                      message={{ role: "assistant", content: streamingText }}
                      isStreaming
                    />
                  ) : !activeAgent ? (
                    <div className="flex gap-3 pl-10">
                      <ThinkingDots />
                    </div>
                  ) : null}
                </motion.div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Input area */}
      <div className="border-t border-border/60 bg-background">
        <div className="mx-auto max-w-[680px] px-4 pb-4 pt-3">
          <div
            className={cn(
              "relative flex items-end rounded-2xl border bg-card shadow-sm transition-shadow duration-200",
              "focus-within:shadow-md focus-within:border-border"
            )}
          >
            <textarea
              ref={textareaRef}
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                resizeTextarea();
              }}
              onKeyDown={handleKeyDown}
              placeholder="Message AI Agency..."
              disabled={isStreaming}
              rows={1}
              className={cn(
                "flex-1 resize-none bg-transparent px-4 py-3 text-[14px] leading-relaxed",
                "placeholder:text-muted-foreground/50 focus:outline-none",
                "disabled:opacity-50 max-h-40"
              )}
            />
            <div className="flex items-center gap-1 p-2">
              {isStreaming ? (
                <Button
                  size="icon"
                  variant="ghost"
                  className="h-8 w-8 rounded-xl"
                  onClick={() => abortRef.current?.abort()}
                >
                  <Square className="h-3.5 w-3.5" />
                </Button>
              ) : (
                <Button
                  size="icon"
                  className={cn(
                    "h-8 w-8 rounded-xl transition-all duration-200",
                    input.trim()
                      ? "bg-foreground text-background hover:bg-foreground/90"
                      : "bg-muted text-muted-foreground"
                  )}
                  disabled={!input.trim()}
                  onClick={handleSend}
                >
                  <ArrowUp className="h-4 w-4" strokeWidth={2.5} />
                </Button>
              )}
            </div>
          </div>
          <p className="mt-2 text-center text-[10px] text-muted-foreground/60">
            AI can make mistakes. Review important information.
          </p>
        </div>
      </div>
    </div>
  );
}

/* ── Message row ──────────────────────────────────── */

function MessageRow({
  message,
  isStreaming = false,
}: {
  message: Message;
  isStreaming?: boolean;
}) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-muted px-4 py-2.5">
          <p className="text-[14px] leading-relaxed whitespace-pre-wrap">
            {message.content}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-3">
      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-muted">
        <Bot className="h-3.5 w-3.5 text-muted-foreground" />
      </div>
      <div
        className={cn(
          "min-w-0 flex-1 text-[14px] leading-[1.7]",
          isStreaming && "streaming-cursor"
        )}
      >
        <div className="prose prose-sm prose-neutral dark:prose-invert max-w-none chat-markdown">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {message.content}
          </ReactMarkdown>
        </div>
      </div>
    </div>
  );
}

/* ── Thinking animation ───────────────────────────── */

function ThinkingDots() {
  return (
    <div className="flex items-center gap-1 py-1">
      {[0, 1, 2].map((i) => (
        <motion.div
          key={i}
          className="h-1.5 w-1.5 rounded-full bg-muted-foreground/40"
          animate={{ opacity: [0.3, 1, 0.3] }}
          transition={{
            duration: 1.2,
            repeat: Infinity,
            delay: i * 0.2,
            ease: "easeInOut",
          }}
        />
      ))}
    </div>
  );
}
